from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("bundle", ROOT / "bundle.py")
BUNDLE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUNDLE)


class BundlePolicyTests(unittest.TestCase):
    def pr(self, body="", labels=()):
        return {"body": body, "labels": [{"name": label} for label in labels],
                "user": {"login": "maintainer", "type": "User"}}

    def passes(self, pr):
        return BUNDLE.decision(pr, "honua-io/example")[0]

    def closed(self, body):
        return len(BUNDLE.closed_issues(body, "honua-io/example"))

    def test_distinct_closing_references_include_lists_and_cross_repo(self):
        bodies = ["Closes #1, #2, #3", "Fixes #1\nResolves #2\nClosed #3",
                  "Closes #1 and honua-io/other#1, and #2",
                  "closes: #1, #2\nfix #3"]
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.closed(body), 3)

    def test_repeated_references_count_once(self):
        self.assertEqual(self.closed("Closes #1, #1, honua-io/example#1"), 1)

    def test_mentions_and_examples_do_not_meet_the_rule(self):
        bodies = ["See #1, #2, #3", "```md\nCloses #1\n```",
                  "<!-- Closes #1, #2, #3 -->", "`Closes #1, #2, #3`",
                  "> Closes #1, #2, #3", "    Closes #1, #2, #3",
                  "\tCloses #1, #2, #3", "```md\nCloses #1, #2, #3", "Closes #0", "Closes #1abc, #2abc, #3abc"]
        for body in bodies:
            with self.subTest(body=body):
                self.assertFalse(self.passes(self.pr(body)))

    def test_multiline_code_spans_are_examples(self):
        for delimiter in ("`", "``"):
            with self.subTest(delimiter=delimiter):
                body = f"{delimiter}Example:\nCloses #1, #2, #3\n{delimiter}"
                self.assertFalse(self.passes(self.pr(body)))
                body = f"{delimiter}Example:\nBundle-exception: trunk-red — example\n{delimiter}"
                self.assertFalse(self.passes(self.pr(body, ["bundle-exception"])))
        self.assertFalse(self.passes(self.pr("``single ` tick\nCloses #1, #2, #3\n``")))

    def test_issue_urls_count_and_deduplicate_with_shorthand(self):
        body = "Closes https://github.com/honua-io/example/issues/1, #2, honua-io/other#3"
        self.assertEqual(self.closed(body), 3)
        body = "Closes https://github.com/honua-io/example/issues/1, #1, #2"
        self.assertEqual(self.closed(body), 2)
        body = "\n".join(f"Fixes https://github.com/Honua-io/other/issues/{n}" for n in (1, 2, 3))
        self.assertEqual(self.closed(body), 3)
        body = "Closes https://github.com/honua-io/example/issues/1abc"
        self.assertFalse(self.passes(self.pr(body)))

    def test_no_closing_reference_is_refused_at_any_size(self):
        for size in ({}, {"additions": 1000, "deletions": 1000}):
            with self.subTest(size=size):
                self.assertFalse(self.passes(self.pr("Refactor") | size))

    def test_one_or_more_issues_pass_at_any_size(self):
        for body in ("Closes #1", "Closes #1, #2", "Closes honua-io/other#1"):
            for size in ({}, {"additions": 1, "deletions": 0}, {"additions": 5000, "deletions": 5000}):
                with self.subTest(body=body, size=size):
                    self.assertTrue(self.passes(self.pr(body) | size))

    def test_exception_requires_label_permitted_category_and_reason(self):
        for category in ("trunk-red", "security-tracker", "main-named", "Main-Named", "blocking-red"):
            body = f"Lane: s-ci-gate\nBundle-exception: {category} — reason"
            with self.subTest(category=category):
                self.assertTrue(self.passes(self.pr(body, ["bundle-exception"])))
                self.assertFalse(self.passes(self.pr(body)))
        for body in ("", "Bundle-exception: ", "Bundle-exception: trunk-red",
                     "Bundle-exception: convenience — small patch",
                     "Bundle-exception:\ntrunk-red — repair",
                     "<!-- Bundle-exception: trunk-red — repair -->"):
            with self.subTest(body=body):
                self.assertFalse(self.passes(self.pr(body, ["bundle-exception"])))

    def test_revoked_categories_no_longer_pass(self):
        for category in ("blocking red", "security high",
                         "single authorized by main standing rule",
                         "two-ticket bundle authorized by main standing rule (21 Nov 15:40 HST)"):
            body = f"Closes #1\nBundle-exception: {category} — reason"
            with self.subTest(category=category):
                self.assertFalse(self.passes(self.pr(body, ["bundle-exception"])))

    def test_label_without_permitted_reason_fails_even_with_an_issue(self):
        bundled = "Closes #1"
        self.assertTrue(self.passes(self.pr(bundled)))
        self.assertFalse(self.passes(self.pr(bundled, ["bundle-exception"])))
        self.assertFalse(self.passes(self.pr(
            bundled + "\nBundle-exception: blocking red — x", ["bundle-exception"])))
        self.assertTrue(self.passes(self.pr(
            bundled + "\nBundle-exception: main-named — x", ["bundle-exception"])))
        passed, reason = BUNDLE.decision(self.pr(bundled, ["bundle-exception"]), "honua-io/example")
        self.assertIn("without a permitted reason", reason)

    def test_all_bot_authors_are_exempt_but_bot_looking_users_are_not(self):
        for login in ("release-please[bot]", "dependabot[bot]", "automation[bot]"):
            pr = self.pr()
            pr["user"] = {"login": login, "type": "Bot"}
            self.assertTrue(self.passes(pr))
            pr["user"]["type"] = "User"
            self.assertFalse(self.passes(pr))

    def test_same_repository_publisher_branches_are_exempt(self):
        for ref in ("automation/regenerate-generated-files", "automation/derived-artifacts-1-1",
                    "dependabot/nuget/x-1.0", "renovate/all", "release-please--branches--trunk"):
            with self.subTest(ref=ref):
                pr = self.pr("", ["bundle-exception"])
                pr["head"] = {"ref": ref, "repo": {"full_name": "Honua-IO/Example"}}
                passed, reason = BUNDLE.decision(pr, "honua-io/example")
                self.assertTrue(passed)
                self.assertIn("publisher branch", reason)

    def test_publisher_prefix_needs_same_repository_and_exact_prefix(self):
        cases = [("automation/regenerate-generated-files", "someone/example"),
                 ("automation/regenerate-generated-files", None),
                 ("fix/automation/regenerate", "honua-io/example"),
                 ("automation", "honua-io/example"),
                 ("release-please-x", "honua-io/example")]
        for ref, owner in cases:
            with self.subTest(ref=ref, owner=owner):
                pr = self.pr("Refactor")
                pr["head"] = {"ref": ref, "repo": {"full_name": owner} if owner else None}
                self.assertFalse(self.passes(pr))

    def test_failure_names_the_rule(self):
        passed, reason = BUNDLE.decision(self.pr(), "honua-io/example")
        self.assertFalse(passed)
        self.assertIn("Bundle rule:", reason)
        self.assertIn("close at least one issue", reason)
        self.assertIn("one area with 1 to 5 fixes", reason)
        self.assertIn("600 changed lines of product code", reason)
        self.assertIn("trunk-red|security-tracker|main-named", reason)

    def test_summary_counts_lanes_and_reports_unattributed_and_invalid(self):
        items = [self.pr("Lane: s-ci-gate\nBundle-exception: trunk-red — repair",
                         ["bundle-exception"]),
                 self.pr("Lane: s-ci-gate", ["bundle-exception"]),
                 self.pr("", ["bundle-exception"])]
        text = BUNDLE.summary_text(items, "2026-11-09")
        self.assertIn("| s-ci-gate | 2 |", text)
        self.assertIn("unattributed", text)
        self.assertIn("missing valid reason: 2", text)

    def test_summary_paginates_and_fails_closed_on_incomplete_search(self):
        pages = [{"total_count": 2, "items": [{"number": 1}]},
                 {"total_count": 2, "items": [{"number": 2}]}]
        with patch.object(BUNDLE, "search_page", side_effect=pages) as search:
            self.assertEqual(len(BUNDLE.weekly_exceptions("2026-11-09")), 2)
            self.assertEqual(search.call_count, 2)
        for result in ({"total_count": 1001}, {"incomplete_results": True},
                       {"total_count": 1, "items": []}):
            with self.subTest(result=result):
                with patch.object(BUNDLE, "search_page", return_value=result):
                    with self.assertRaises(ValueError):
                        BUNDLE.weekly_exceptions("2026-11-09")


class BundleCliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)

    def test_cli_fails_closed_with_missing_event(self):
        event = self.repo / "event.json"
        event.write_text(json.dumps({"repository": {"full_name": "honua-io/example"},
                                    "pull_request": {"body": "", "user": {"type": "User"}}}))
        command = ["python3", "-I", str(ROOT / "bundle.py"), "check", "--event", str(event)]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Bundle rule:", result.stdout)
        event.write_text("{}")
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not evaluate", result.stderr)


class CurrentPullRequestTests(unittest.TestCase):
    EXCEPTION_BODY = "Bundle-exception: trunk-red — restore the required check"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.event = Path(temp.name) / "event.json"

    def pr(self, body, labels=()):
        return {"number": 7, "body": body, "labels": [{"name": label} for label in labels],
                "user": {"login": "maintainer", "type": "User"}}

    def save_event(self, pr):
        self.event.write_text(json.dumps({"repository": {"full_name": "honua-io/example"}, "pull_request": pr}))

    def check(self, current):
        """Run the check while GitHub returns `current`, or fails with it."""
        outcome = ({"side_effect": current} if isinstance(current, Exception)
                   else {"return_value": SimpleNamespace(stdout=json.dumps(current))})
        output = io.StringIO()
        with patch.object(BUNDLE.subprocess, "run", **outcome) as self.read, redirect_stdout(output):
            code = BUNDLE.check(SimpleNamespace(event=self.event))
        return code, output.getvalue()

    def test_label_added_after_opening_passes(self):
        self.save_event(self.pr(self.EXCEPTION_BODY))
        code, output = self.check(self.pr(self.EXCEPTION_BODY, ["bundle-exception"]))
        self.assertEqual(code, 0, output)

    def test_pull_request_is_read_once_within_the_time_limit(self):
        self.save_event(self.pr("Closes #12"))
        self.check(self.pr("Closes #12"))
        self.read.assert_called_once()
        self.assertEqual(self.read.call_args.args[0][-1], "repos/honua-io/example/pulls/7")
        self.assertEqual(self.read.call_args.kwargs["timeout"], BUNDLE.READ_SECONDS)

    def test_label_removed_after_opening_fails(self):
        self.save_event(self.pr(self.EXCEPTION_BODY, ["bundle-exception"]))
        self.assertEqual(self.check(self.pr(self.EXCEPTION_BODY))[0], 1)

    def test_rerun_of_the_opening_run_follows_the_description(self):
        opened = self.pr("Closes nothing yet")
        self.save_event(opened)
        self.assertEqual(self.check(opened)[0], 1)
        self.assertEqual(self.check(self.pr("Closes #12"))[0], 0)

    def test_unreadable_state_is_logged_and_the_event_decides(self):
        refused = subprocess.CalledProcessError(1, "gh", stderr="gh: Not Found (HTTP 404)\n")
        failures = {"HTTP 404": refused, "TimeoutExpired": subprocess.TimeoutExpired("gh", BUNDLE.READ_SECONDS),
                    "FileNotFoundError": FileNotFoundError("gh")}
        for saved_body, expected in (("Closes #12", 0), ("No issue", 1)):
            self.save_event(self.pr(saved_body))
            for name, failure in failures.items():
                with self.subTest(failure=name, body=saved_body):
                    code, output = self.check(failure)
                    self.assertEqual(code, expected)
                    self.assertEqual(output.count("cannot read the current pull request"), 1)
                    self.assertIn(name, output.splitlines()[0])

    def test_answer_for_something_else_is_not_judged(self):
        self.save_event(self.pr("Closes #12"))
        for answer in ({"message": "Moved"}, [], {**self.pr(""), "number": 8}, {**self.pr(""), "labels": None}):
            with self.subTest(answer=answer):
                code, output = self.check(answer)
                self.assertEqual(code, 0)
                self.assertIn("using the event's copy", output)


class WorkflowContractTests(unittest.TestCase):
    def test_bundle_step_can_read_the_pull_request_without_a_new_permission(self):
        workflow = (ROOT.parent / ".github/workflows/repo-hygiene.yml").read_text()
        step = workflow.split("- name: Enforce the PR bundle rule", 1)[1]
        self.assertIn("GH_TOKEN: ${{ github.token }}", step)
        self.assertEqual(workflow.count("permissions:"), 1)
        self.assertIn("permissions:\n  contents: read\n\n", workflow)

    def test_bundle_remains_in_the_existing_required_job(self):
        workflow = (ROOT.parent / ".github/workflows/repo-hygiene.yml").read_text()
        self.assertEqual(workflow.count("    name: Repository hygiene"), 1)
        self.assertIn("repo-hygiene/bundle.py check", workflow)
        self.assertIn('bundle.py check\n          --event "$GITHUB_EVENT_PATH"', workflow)
        self.assertNotIn("continue-on-error", workflow)

    def test_weekly_summary_has_read_only_app_access(self):
        workflow = (ROOT.parent / ".github/workflows/repo-hygiene-weekly.yml").read_text()
        self.assertIn("permission-pull-requests: read", workflow)
        self.assertIn('tee -a "$GITHUB_STEP_SUMMARY"', workflow)
        self.assertIn("set -o pipefail", workflow)
        self.assertIn("run: node repo-hygiene/app-coverage.cjs", workflow)
        self.assertLess(workflow.index("run: node repo-hygiene/app-coverage.cjs"),
                        workflow.index("repo-hygiene/bundle.py summary"))

    def test_report_rejects_partial_suspended_or_wrong_organization_installations(self):
        script = r"""
const {requireOrganizationCoverage} = require('./repo-hygiene/app-coverage.cjs');
const assert = require('node:assert/strict');
const valid = {account: {login: 'honua-io', type: 'Organization'}, repository_selection: 'all'};
assert.doesNotThrow(() => requireOrganizationCoverage(valid));
for (const invalid of [{...valid, repository_selection: 'selected'},
  {...valid, suspended_at: '2026-11-16'},
  {...valid, account: {login: 'other', type: 'Organization'}},
  {...valid, account: {login: 'honua-io', type: 'User'}}, {}]) {
  assert.throws(() => requireOrganizationCoverage(invalid));
}
"""
        subprocess.run(["node", "-e", script], cwd=ROOT.parent, check=True)

    def test_report_verifies_installation_with_read_only_authenticated_request(self):
        script = r"""
const assert = require('node:assert/strict');
const {generateKeyPairSync} = require('node:crypto');
const {checkCoverage} = require('./repo-hygiene/app-coverage.cjs');
const {privateKey} = generateKeyPairSync('rsa', {modulusLength: 2048});
process.env.BOT_APP_PRIVATE_KEY = privateKey.export({type: 'pkcs8', format: 'pem'});
process.env.BOT_APP_ID = '123';
process.env.INSTALLATION_ID = '456';
global.fetch = async (url, options) => {
  assert.equal(url, 'https://api.github.com/app/installations/456');
  assert.equal(options.method, undefined);
  assert.match(options.headers.Authorization, /^Bearer [^.]+\.[^.]+\.[^.]+$/);
  return {ok: true, json: async () => ({account: {login: 'honua-io', type: 'Organization'},
    repository_selection: 'all'})};
};
(async () => {
  await checkCoverage();
  global.fetch = async () => ({ok: false});
  await assert.rejects(checkCoverage());
  global.fetch = async () => {throw new Error('network unavailable')};
  await assert.rejects(checkCoverage());
})().catch(() => {process.exitCode = 1});
"""
        subprocess.run(["node", "-e", script], cwd=ROOT.parent, check=True)


if __name__ == "__main__":
    unittest.main()
