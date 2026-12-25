"""Bundle policy and weekly exception accounting for trusted PR metadata."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import subprocess
import sys


PAGE_SIZE = 100
SEARCH_LIMIT = 1000
READ_SECONDS = 15
REFERENCE = r"(?:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)?#[1-9][0-9]*(?![A-Za-z0-9_])"
ISSUE_URL = re.compile(
    r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/"
    r"([1-9][0-9]*)(?![A-Za-z0-9_])", re.IGNORECASE,
)
CLOSING = re.compile(
    rf"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+"
    rf"({REFERENCE}(?:(?:\s*,\s*(?:and\s+)?|\s+and\s+){REFERENCE})*)",
    re.IGNORECASE,
)
EXCEPTION = re.compile(
    r"^bundle-exception:[ \t]*(?:trunk-red|security-tracker|main-named|blocking-red)"
    r"[ \t]*(?:[:—–]| - )[ \t]*\S[^\r\n]*$", re.IGNORECASE | re.MULTILINE,
)
# Automated publishers (generated-file regeneration, re-pins, dependency bots,
# Release Please) open PRs that close no ticket. Bot accounts are exempt by type;
# a publisher that opens PRs with a user token is recognized by these branch
# prefixes, and only when the head branch lives in the base repository.
PUBLISHER_BRANCHES = ("automation/", "dependabot/", "renovate/", "release-please--")
LANE = re.compile(r"^lane:\s*(s-[a-z0-9-]+)\s*$", re.IGNORECASE | re.MULTILINE)
RULE = ("Bundle rule: close at least one issue. As guidance, one PR is one area with 1 to 5 fixes "
        "and at most about 600 changed lines of product code. Without an issue, apply bundle-exception with "
        "a one-line 'Bundle-exception: trunk-red|security-tracker|main-named|blocking-red — reason' "
        "in the body. The label without one of those reasons always fails. "
        "Bot authors and same-repository publisher branches "
        f"({', '.join(PUBLISHER_BRANCHES)}) are exempt.")


def prose(body):
    """Exclude quoted examples from policy metadata."""
    text = re.sub(r"<!--.*?-->", "", body or "", flags=re.DOTALL)
    text = re.sub(r"(?ms)^ {0,3}(`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}\1[^\n]*$|\Z)", "", text)
    text = re.sub(r"(?<!`)(`+)(?!`)[\s\S]*?(?<!`)\1(?!`)", "", text)
    return "\n".join(line for line in text.splitlines() if not line.startswith(("    ", "\t")) and not line.lstrip().startswith(">"))


def closed_issues(body, repository):
    references = set()
    text = ISSUE_URL.sub(r"\1#\2", prose(body))
    for match in CLOSING.finditer(text):
        for reference in re.findall(REFERENCE, match.group(1)):
            owner, number = reference.rsplit("#", 1)
            references.add(((owner or repository).lower(), int(number)))
    return references


def labelled(pr):
    return "bundle-exception" in {label["name"] for label in pr.get("labels", [])}


def has_exception(pr):
    return labelled(pr) and bool(EXCEPTION.search(prose(pr.get("body"))))


def publisher_branch(pr, repository):
    head = pr.get("head") or {}
    same_repository = ((head.get("repo") or {}).get("full_name") or "").lower() == repository.lower()
    return same_repository and str(head.get("ref") or "").startswith(PUBLISHER_BRANCHES)


def decision(pr, repository):
    if pr.get("user", {}).get("type") == "Bot":
        return True, "bot author"
    if publisher_branch(pr, repository):
        return True, f"publisher branch {pr['head']['ref']}"
    if labelled(pr) and not has_exception(pr):
        return False, f"bundle-exception label without a permitted reason. {RULE}"
    issues = len(closed_issues(pr.get("body"), repository))
    if issues:
        return True, f"{issues} distinct closing references"
    if has_exception(pr):
        return True, "documented bundle-exception"
    return False, f"no closing reference. {RULE}"


def read_pull_request(repository, number):
    result = subprocess.run(
        ["gh", "api", "--hostname", "github.com", f"repos/{repository}/pulls/{number}"],
        capture_output=True, text=True, check=True, timeout=READ_SECONDS,
    )
    pr = json.loads(result.stdout)
    if pr["number"] != number or not isinstance(pr["labels"], list) or not isinstance(pr["user"], dict):
        raise ValueError("the response does not describe the pull request")
    return pr


def current_pull_request(event):
    """The pull request as it is now: the event keeps the labels and text of the moment it was sent."""
    saved, repository = event["pull_request"], event["repository"]["full_name"]
    try:
        return read_pull_request(repository, saved["number"])
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        answer = (getattr(error, "stderr", None) or "").strip().splitlines()
        detail = f"{type(error).__name__}: {answer[0]}" if answer else type(error).__name__
        print(f"Bundle policy: cannot read the current pull request ({detail}); using the event's copy.")
        return saved


def check(arguments):
    event = json.loads(arguments.event.read_text())
    pr = current_pull_request(event)
    repository = event["repository"]["full_name"]
    passed, reason = decision(pr, repository)
    print(f"Bundle policy: {'PASS' if passed else 'FAIL'} — {reason}")
    return int(not passed)


def search_page(query, page):
    result = subprocess.run(
        ["gh", "api", "--method", "GET", "search/issues", "-f", f"q={query}",
         "-f", f"per_page={PAGE_SIZE}", "-f", f"page={page}"],
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)


def weekly_exceptions(since):
    query = f"org:honua-io is:pr is:merged label:bundle-exception merged:>={since}"
    items = []
    page = 1
    while True:
        result = search_page(query, page)
        if result.get("incomplete_results") or result["total_count"] > SEARCH_LIMIT:
            raise ValueError("exception search incomplete; narrow the reporting window")
        items.extend(result["items"])
        if len(items) >= result["total_count"]:
            return items
        if not result["items"]:
            raise ValueError("exception search ended before total_count")
        page += 1


def summary_text(items, since):
    counts = Counter()
    invalid = 0
    for item in items:
        match = LANE.search(prose(item.get("body")))
        lane = match.group(1).lower() if match else "unattributed (add Lane: s-name to PR body)"
        counts[lane] += 1
        invalid += int(not has_exception(item))
    rows = [f"Bundle exceptions merged since {since} (UTC)", "", "| Lane | PRs |",
            "| --- | ---: |"]
    rows.extend(f"| {lane} | {count} |" for lane, count in sorted(counts.items()))
    rows.extend(["", f"Total labelled PRs: {len(items)}; missing valid reason: {invalid}.",
                 "Counts reflect current labels and bodies on merged PRs; removed labels are absent."])
    return "\n".join(rows) + "\n"


def summary(arguments):
    since = arguments.since or (datetime.now(timezone.utc) - timedelta(days=7)).date().isoformat()
    datetime.strptime(since, "%Y-%m-%d")
    print(summary_text(weekly_exceptions(since), since), end="")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    policy = commands.add_parser("check")
    policy.add_argument("--event", type=Path, required=True)
    report = commands.add_parser("summary")
    report.add_argument("--since", help="First UTC merge date (YYYY-MM-DD); defaults to seven days ago.")
    arguments = parser.parse_args()
    try:
        return check(arguments) if arguments.command == "check" else summary(arguments)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"Bundle policy could not evaluate: {type(error).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
