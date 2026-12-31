"""Keep commercial GIS vendor and product names out of public prose and pull request text."""

import argparse
from collections import Counter
import hashlib
import html
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys


POLICY_PATH = ".github/hygiene.json"
PROSE_SUFFIXES = {".md", ".mdx", ".html", ".htm", ".rst", ".adoc", ".txt"}
# Changelogs repeat merged pull request titles, which this check has already read.
GENERATED = re.compile(r"(?:^|/)(?:CHANGELOG\.md|llms[^/]*\.txt)$")
PUBLISHER_BRANCHES = ("automation/", "dependabot/", "renovate/", "release-please--")
ADVICE = ("names a commercial GIS vendor or product. Say what it does (GIS server, hosted portal, "
          "field app) or name the open specification (GeoServices REST). Put a required "
          "identifier in code formatting.")
# Digests of lower-case words and word pairs, so this repository does not print the names it
# refuses. Print one with: python3 -I vendor_names.py digest "<name>"
REFUSED = frozenset({
    "0d6e070f2adb3027", "0e6582c691e4dcfe", "1b89d004dc8d8396", "2db043924f610636",
    "3481f5b672cd4c28", "365307dd8e48dd11", "3c684c16d1d68db8", "401a1dfd48ac3f48",
    "4b905f7603ede033", "4dfba60169936036", "51143396bfc38e8a", "5bced4a49149b587",
    "653eac173e66849f", "776c6760172d9e97", "789bd3b0ba15db15", "84938591713c0559",
    "86be06dbf8aeb1ba", "90326528a893685a", "958bb0ec236d4450", "9e07999a38ee121f",
    "a4d1927cf9733f61", "a75c0838e8467bc0", "b6551d554a88c381", "bf4d0eeb65d57f44",
    "c94665182cc3adf2", "c950a2f51d55a541", "d9cb993b187a52bd", "dd398e83d6b8525d",
    "dead16ef6a1a7d8d", "e4a281627ea54467", "e7a3568aa87f50bf", "ebde553c48df2e08",
    "edffad0ccb6cc7cb", "ee4c4c82b3ca9d7a", "f424cfc174bdd9a2", "f577060eba024252",
    "f785da63b041eae5",
})
NOT_PROSE = [
    re.compile(r"<!--.*?-->", re.DOTALL),
    re.compile(r"<(script|style|code|pre)\b.*?</\1\s*>", re.DOTALL | re.IGNORECASE),
    re.compile(r"(?ms)^[ \t>]*(`{3,}|~{3,})[^\n]*\n.*?(?:^[ \t>]*\1[^\n]*$|\Z)"),
    re.compile(r"(?<!`)(`+)(?!`)(?:(?!\n[ \t]*\n).)*?(?<!`)\1(?!`)", re.DOTALL),
    re.compile(r"\bhttps?://[^\s<>\"')\]]+", re.IGNORECASE),
    re.compile(r"\bapplication/[\w.+-]+", re.IGNORECASE),
    re.compile(r"\]\([^)\s]*"),
    re.compile(r"(?i)\b(?:href|src|class|id|for|name)\s*=\s*(\"[^\"]*\"|'[^']*')"),
]


def digest(phrase):
    return hashlib.sha256(phrase.lower().encode()).hexdigest()[:16]


def blank(match):
    """Drop the match but keep its line breaks, so line numbers stay correct."""
    return " " + "\n" * match.group(0).count("\n")


def prose(text):
    for pattern in NOT_PROSE:
        text = pattern.sub(blank, text)
    return html.unescape(text)


def has_name(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    pairs = [f"{first} {second}" for first, second in zip(words, words[1:])]
    return any(digest(phrase) in REFUSED for phrase in (*words, *pairs))


def named_lines(text):
    """Return (line number, stripped line) for each prose line that holds a refused name."""
    return [(number, line.strip()) for number, line in enumerate(prose(text).splitlines(), 1)
            if has_name(line)]


def new_lines(base_text, head_text):
    """Return numbers of named lines in the head that the base does not already hold."""
    known = Counter(line for _, line in named_lines(base_text))
    added = []
    for number, line in named_lines(head_text):
        if known[line]:
            known[line] -= 1
        else:
            added.append(number)
    return added


def git_text(repo, *arguments):
    result = subprocess.run(["git", "-C", str(repo), *arguments], capture_output=True, check=True)
    return result.stdout.decode("utf-8", errors="replace")


def changed_files(repo, base, head):
    """Return (base path or None, head path) pairs for added, changed and renamed prose files."""
    globs = [f":(icase,glob)**/*{suffix}" for suffix in sorted(PROSE_SUFFIXES)]
    fields = git_text(repo, "diff", "--no-ext-diff", "--find-renames", "--name-status",
                      "--diff-filter=AMR", "-z", base, head, "--", *globs).split("\0")[:-1]
    pairs = []
    while fields:
        status, path = fields.pop(0), fields.pop(0)
        head_path = fields.pop(0) if status.startswith("R") else path
        pairs.append((None if status == "A" else path, head_path))
    return [pair for pair in pairs if not GENERATED.search(pair[1])]


def allowed_paths(repo, base):
    """Read path exceptions and their reasons from the trusted base revision."""
    allowed = json.loads(git_text(repo, "show", f"{base}:{POLICY_PATH}")).get("vendor_names", {})
    if not isinstance(allowed, dict) or not all(
            isinstance(reason, str) and reason.strip() for reason in allowed.values()):
        raise ValueError("vendor_names exceptions must be paths with reasons")
    return allowed


def is_allowed(path, allowed):
    return any(path == entry or (entry.endswith("/") and path.startswith(entry)) for entry in allowed)


def file_findings(repo, base, head):
    allowed = allowed_paths(repo, base)
    findings = []
    for base_path, head_path in changed_files(repo, base, head):
        if is_allowed(head_path, allowed):
            continue
        if base_path != head_path and has_name(str(PurePosixPath(head_path).name)):
            findings.append("the name of an added or renamed file")
        before = git_text(repo, "show", f"{base}:{base_path}") if base_path else ""
        after = git_text(repo, "show", f"{head}:{head_path}")
        findings.extend(f"{json.dumps(head_path)} line {number}" for number in new_lines(before, after))
    return findings


def text_findings(event):
    """Check the title, description and branch that a person wrote."""
    pull = event["pull_request"]
    branch = pull["head"]["ref"]
    same_repository = (pull["head"].get("repo") or {}).get("full_name") == event["repository"]["full_name"]
    if pull["user"]["type"] == "Bot" or (same_repository and branch.startswith(PUBLISHER_BRANCHES)):
        return []
    findings = [f"pull request {label}" for label, text in (("title", pull["title"]), ("branch", branch))
                if has_name(prose(text))]
    lines = named_lines(pull.get("body") or "")
    return findings + [f"pull request description line {number}" for number, _ in lines]


def check(arguments):
    event = json.loads(arguments.event.read_text(encoding="utf-8")) if arguments.event else None
    if event and event["repository"]["private"]:
        print("Vendor names: private repository, not checked.")
        return 0
    findings = text_findings(event) if event else []
    findings += file_findings(arguments.repo, arguments.base, arguments.head)
    for place in findings:
        print(f"{place}: {ADVICE}")
    print(f"Vendor names: {len(findings)} new mention(s).")
    return int(bool(findings))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    policy = commands.add_parser("check")
    policy.add_argument("--repo", type=Path, default=Path.cwd())
    policy.add_argument("--base", required=True)
    policy.add_argument("--head", default="HEAD")
    policy.add_argument("--event", type=Path, help="Trusted GitHub pull_request event payload.")
    printer = commands.add_parser("digest")
    printer.add_argument("name")
    arguments = parser.parse_args()
    if arguments.command == "digest":
        print(digest(arguments.name))
        return 0
    try:
        return check(arguments)
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as error:
        print(f"Vendor name check could not evaluate the PR: {type(error).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
