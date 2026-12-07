import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location("hygiene", ROOT / "check.py")
RULES = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RULES)


class PathPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = {"roots": ["src/", "tests/", "docs/", "eng/", "artifacts/", "README.md"],
                      "gate_inputs": {"eng/release/audit.v1.json": "Release gate input"}}
        cls.rules = RULES

    def test_rejects_scratch_history_outputs_and_unexpected_roots(self):
        paths = [".flow/pr-body.md", "src/tmp/note.txt", "docs/scratch/plan.md",
                 "eng/wip/probe.py", "docs/audits/check.md", "docs/archive/old.md",
                 "docs/reports/result.md", "eng/evidence/result.json", "src/fix.orig",
                 "src/fix.rej", "src/fix.bak", "docs/run-2026-11-06.md",
                 "eng/20261106/input.json", "docs/preview-2026-05.md",
                 "samples/demo.py", "surprise.py", "docs/test-report.json",
                 "src/TMP/readme.md", "docs/scratch-test/probe.md", "src/.tmp/readme.md",
                 "docs/evidence-rc/result.json", "docs/.archive/old.md",
                 "docs/.evidence/results.json", "docs/notes/2026.11.06.md",
                 "docs/2026.11.06/note.md", "src/service.cs~", "src/.service.cs.swp",
                 "src/service.cs.backup", "src/service.cs.bak.1", "src/service.cs.~1~",
                 "artifacts/run-2026-11-06/report.json"]
        for path in paths:
            with self.subTest(path=path):
                self.assertTrue(self.rules.violation(path, self.policy))

    def test_accepts_live_code_docs_tooling_outputs_and_exact_gate_inputs(self):
        for path in ("src/reports.py", "tests/test_evidence.py", "docs/guides/deploy.md",
                     "README.md", "eng/matrix.v1.json", "src/backup.py", "src/Swap.cs",
                     "eng/release/audit.v1.json"):
            with self.subTest(path=path):
                self.assertIsNone(self.rules.violation(path, self.policy))
        self.assertTrue(self.rules.violation("eng/release/audit.v2.json", self.policy))

    def test_sample_repository_can_keep_its_product(self):
        policy = {"roots": ["samples/"], "gate_inputs": {}, "samples": True}
        self.assertIsNone(self.rules.violation("samples/demo/main.py", policy))

    def test_directory_gate_inputs_are_scoped_to_literal_prefixes(self):
        policy = {"roots": ["samples/", "mcp/"],
                  "gate_input_directories": {"samples/evidence/": "Release seal input",
                                             "mcp/evals/runs/": "Release scorecard input"}}
        for path in ("samples/evidence/run-2026-11-06/receipt.json",
                     "samples/evidence/demo/runs/new-id/artifacts/receipt.json",
                     "mcp/evals/runs/new-id/report.json"):
            with self.subTest(path=path):
                self.assertIsNone(self.rules.violation(path, policy))
        for path in ("samples/evidence-other/report.json", "samples/evidence.json",
                     "samples/demo/main.py", "mcp/evals/runs-other/report.json",
                     "samples/evidence/tmp/probe.json", "samples/evidence/report.json.bak",
                     "samples/evidence/demo/artifacts/tmp/probe.json",
                     "samples/evidence/demo/artifacts/receipt.json.bak",
                     "samples/evidence/demo/test-results/receipt.json"):
            with self.subTest(path=path):
                self.assertTrue(self.rules.violation(path, policy))

    def test_artifacts_are_reserved_outside_explicit_gate_input_directories(self):
        policy = {"roots": ["artifacts/", "samples/", "mcp/", "docs/"],
                  "gate_input_directories": {"samples/evidence/": "Release seal input"}}
        for path in ("artifacts/receipt.json", "samples/artifacts/receipt.json",
                     "samples/evidence-other/artifacts/receipt.json",
                     "mcp/evals/runs/new-id/artifacts/receipt.json", "docs/artifacts/guide.md"):
            with self.subTest(path=path):
                self.assertEqual(self.rules.violation(path, policy),
                                 "run output must stay untracked under ignored artifacts/")

    def test_maintained_automation_is_not_run_output(self):
        policy = {"roots": [".github/"], "gate_inputs": {}}
        for path in (".github/workflows/notify-evidence.yml", ".github/ISSUE_TEMPLATE/bug_report.yml",
                     ".github/actions/upload-evidence/action.yml"):
            with self.subTest(path=path):
                self.assertIsNone(self.rules.violation(path, policy))
        self.assertTrue(self.rules.violation(".github/workflows/evidence/run.json", policy))
        output = ".github/workflows/audit-2026-11-06.md"
        self.assertEqual(self.rules.violation(output, policy), "date-stamped output belongs under ignored artifacts/")
        policy["gate_inputs"][output] = "Pinned contract required by the release checker"
        self.assertIsNone(self.rules.violation(output, policy))

    def test_source_modules_are_maintained_but_data_snapshots_need_exact_exceptions(self):
        for path in ("src/reports/Report.cs", "src/archive/Archive.cs", "tests/snapshots/test_report.py",
                     "src/migrations/V2026_11_06__init.sql", "src/Coverage/CoverageService.cs",
                     "src/Results/Result.cs", "tests/Results/ResultsTests.cs"):
            with self.subTest(path=path):
                self.assertIsNone(self.rules.violation(path, self.policy))
        self.assertEqual(self.rules.violation("tests/snapshots/results.json", self.policy),
                         "historical output belongs under ignored artifacts/")

    def test_live_prose_is_distinct_from_named_run_reports(self):
        for path in ("docs/security/audit-logging.md", "docs/guides/reports.md", "docs/admin/snapshots.md",
                     "docs/guides/reports.html"):
            with self.subTest(path=path):
                self.assertIsNone(self.rules.violation(path, self.policy))
        for path in ("docs/test-report.json", "docs/release-audit.md", "docs/report.md",
                     "docs/coverage-report.html", "docs/observations.md", "docs/observation.md"):
            with self.subTest(path=path):
                self.assertEqual(self.rules.violation(path, self.policy),
                                 "run output requires an exact gate-input exception")

    def test_pinned_live_pages_and_workflow_templates_remain_product_files(self):
        policy = {"roots": ["evidence-demo.html", "workflow-templates/"], "gate_inputs": {}}
        self.assertIsNone(self.rules.violation("evidence-demo.html", policy))
        self.assertIsNone(self.rules.violation("workflow-templates/dependency-audit.yml", policy))

    def test_output_roots_and_scratch_files_are_rejected_for_their_actual_reason(self):
        for path in ("artifacts/report.json", "src/coverage/home.png", "tests/test-results/home.png"):
            self.assertEqual(self.rules.violation(path, self.policy),
                             "run output must stay untracked under ignored artifacts/")
        for path in ("src/scratch.md", "docs/wip.md", "docs/tmp/notes.md"):
            self.assertEqual(self.rules.violation(path, self.policy),
                             "scratch belongs outside tracked product files")


class BackendParsingTests(unittest.TestCase):
    def test_comments_strings_and_heredocs_do_not_create_blocks(self):
        text = ('# backend "s3" {}\n/* backend "s3" {} */\n'
                'value = "backend \"s3\" {}"\n'
                'script = <<-EOF\nbackend "s3" {}\nEOF\n')
        self.assertEqual(RULES.backend_blocks(text), [])

    def test_braces_in_strings_do_not_end_a_block(self):
        text = 'terraform { backend "s3" { key = "}" options = { region = "eu" } } }'
        self.assertEqual(len(RULES.backend_blocks(text)), 1)
        self.assertIn('"}"', RULES.backend_blocks(text)[0])

    def test_unquoted_backend_labels_are_protected(self):
        blocks = RULES.backend_blocks('terraform { backend s3 { bucket = "state" } }')
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0][1], 's3')

    def test_unterminated_backend_fails_closed(self):
        with self.assertRaises(ValueError):
            RULES.backend_blocks('terraform { backend "s3" {')


class GitDiffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name)
        self.git("init", "-b", "main")
        self.write("docs/archive/old.md", "old\n")
        self.write("README.md", "hello\n")
        self.write(RULES.POLICY_PATH, json.dumps({"roots": [".github/", "docs/", "README.md"]}))
        self.base = self.commit()

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *arguments):
        return subprocess.check_output(["git", "-C", str(self.repo), *arguments],
                                       stderr=subprocess.DEVNULL, text=True).strip()

    def write(self, path, content):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Mike McDougall", "-c", "user.email=mike@honua.io",
                 "commit", "-m", "fixture")
        return self.git("rev-parse", "HEAD")

    def check(self, head="HEAD", event=None):
        return subprocess.run(["python3", "-I", str(ROOT / "check.py"), "--repo", str(self.repo),
                               "--base", self.base, "--head", head] +
                              (["--event", str(event)] if event else []),
                              capture_output=True, text=True)

    def test_owned_file_changes_and_deletions_are_rejected(self):
        paths = ["llms.txt", "docs/llms-full.txt", "CHANGELOG.md",
                 "docs/bundle-sizes.md", "api-report/client.api.md"]
        for path in paths:
            self.write(path, "original\n")
        self.base = self.commit()
        for path in paths:
            self.write(path, "modified\n")
        self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(result.stdout.count("derived file is owned"), len(paths))
        for path in paths:
            (self.repo / path).unlink()
        self.commit()
        self.assertEqual(self.check().stdout.count("derived file is owned"), len(paths))

    def test_samples_dist_changes_and_deletions_are_allowed(self):
        self.write(RULES.POLICY_PATH, json.dumps({
            "roots": [".github/", "README.md", "samples/"],
            "gate_input_directories": {"samples/dist/": "Committed sample projections."},
        }))
        self.write("samples/dist/honua-site-samples.v3.json", "{}\n")
        self.write("samples/dist/sample-ci-selection.v2.json", "{}\n")
        self.write("samples/dist/CHANGELOG.md", "original\n")
        self.base = self.commit()
        self.write("samples/dist/honua-site-samples.v3.json", "{\"updated\": true}\n")
        (self.repo / "samples/dist/sample-ci-selection.v2.json").unlink()
        self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.write("samples/dist/CHANGELOG.md", "modified\n")
        self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('"samples/dist/CHANGELOG.md": derived file is owned', result.stdout)

    def test_server_docs_index_stays_author_maintained(self):
        self.write("docs/llms.txt", "original\n")
        self.write("llms.txt", "original\n")
        self.base = self.commit()
        self.write("docs/llms.txt", "regenerated\n")
        self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.write("llms.txt", "modified\n")
        self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('"llms.txt"', result.stdout)
        self.assertNotIn("docs/llms.txt", result.stdout)

    def derived_fixture(self, subjects=None, extra_paths=(), new_paths=()):
        paths = ("llms.txt", "llms-full.txt", "docs/bundle-sizes.md",
                 "api-report/stable-api.json", "samples/dist/app.js", *extra_paths)
        self.write(RULES.POLICY_PATH, json.dumps({
            "roots": [".github/", "docs/", "README.md", "llms.txt", "llms-full.txt",
                      "api-report/", "samples/", "src/"]}))
        for path in paths:
            self.write(path, "old\n")
        self.base = self.commit()
        self.git("branch", "-m", "trunk")
        branch = "automation/derived-artifacts-43832728979-1"
        self.git("switch", "-c", branch)
        for path in (*paths, *new_paths):
            self.write(path, "generated\n")
        self.git("add", ".")
        for subject in subjects or ["chore(evidence): regenerate derived artifacts for abcdef1234567"]:
            self.git("-c", "user.name=Mike McDougall", "-c", "user.email=mike@honua.io",
                     "commit", "--allow-empty", "-m", subject)
        candidate = self.git("rev-parse", "HEAD")
        self.git("switch", "trunk")
        self.git("-c", "user.name=Mike McDougall", "-c", "user.email=mike@honua.io",
                 "merge", "--no-ff", "--no-edit", branch)
        identity = {"login": "honua-io-bot[bot]", "id": 321210756, "type": "Bot"}
        repository = {"full_name": "honua-io/honua-sdk-js"}
        return {"repository": repository, "sender": dict(identity), "pull_request": {
            "user": dict(identity), "base": {"repo": repository, "ref": "trunk", "sha": self.base},
            "head": {"repo": repository, "ref": branch, "sha": candidate}}}

    def test_generated_bot_bundle_passes_but_ordinary_pr_does_not(self):
        event = self.derived_fixture()
        self.assertEqual(self.check_event(event).returncode, 0)
        self.assertEqual(self.check().returncode, 1)
        for keys, value in [
                (("sender", "id"), 1), (("sender", "type"), "User"),
                (("pull_request", "user", "id"), 1),
                (("pull_request", "user", "login"), "lookalike[bot]"),
                (("pull_request", "head", "repo", "full_name"), "fork/honua-sdk-js"),
                (("pull_request", "base", "repo", "full_name"), "honua-io/other"),
                (("repository", "full_name"), "honua-io/other"),
                (("pull_request", "base", "ref"), "other"),
                (("pull_request", "base", "sha"), "0" * 40),
                (("pull_request", "head", "sha"), self.base),
                (("pull_request", "head", "ref"), "automation/derived-artifacts-1-1-extra"),
                (("pull_request", "head", "ref"), "automation/derived-artifacts-0-1")]:
            with self.subTest(keys=keys, value=value):
                altered = json.loads(json.dumps(event))
                target = altered
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                self.assertEqual(self.check_event(altered).returncode, 1)

    def test_generated_four_commit_producer_chain_passes(self):
        event = self.derived_fixture(subjects=[
            "chore(evidence): regenerate derived artifacts (stage) for abcdef1234567" for _ in range(4)])
        self.assertEqual(self.check_event(event).returncode, 0)

    def test_generated_chain_works_in_the_blob_filtered_bare_checkout(self):
        event = self.derived_fixture(subjects=[
            "chore(evidence): regenerate derived artifacts for abcdef1234567" for _ in range(4)])
        self.git("config", "uploadpack.allowFilter", "true")
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")
        bare = self.repo / "candidate.git"
        fetched = subprocess.run(["bash", str(ROOT / "fetch-candidate.sh"), str(bare),
                                  "file://" + str(self.repo), self.git("rev-parse", "HEAD")],
                                 capture_output=True, text=True)
        self.assertEqual(fetched.returncode, 0, fetched.stderr)
        payload = self.git("rev-parse", "HEAD:llms.txt")
        event_path = self.repo / "event.json"
        event_path.write_text(json.dumps(event))
        result = subprocess.run(["python3", "-I", str(ROOT / "check.py"), "--repo", str(bare),
                                 "--base", "FETCH_HEAD^1", "--head", "FETCH_HEAD",
                                 "--event", str(event_path)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        missing = subprocess.check_output(["git", "-C", str(bare), "rev-list", "--objects",
                                           "--missing=print", "FETCH_HEAD"], text=True)
        self.assertIn("?" + payload, missing.splitlines())

    def test_generated_exception_rejects_a_non_merge_head(self):
        event = self.derived_fixture()
        self.git("reset", "--hard", event["pull_request"]["head"]["sha"])
        self.assertEqual(self.check_event(event).returncode, 1)

    def test_generated_exception_rejects_a_merged_side_branch(self):
        event = self.derived_fixture()
        self.git("switch", "-c", "side", self.base)
        self.write("README.md", "side\n")
        self.commit()
        self.git("switch", "automation/derived-artifacts-43832728979-1")
        self.git("-c", "user.name=Mike McDougall", "-c", "user.email=mike@honua.io",
                 "merge", "--no-ff", "-m", "chore(evidence): regenerate derived artifacts for abcdef1234567", "side")
        event["pull_request"]["head"]["sha"] = self.git("rev-parse", "HEAD")
        self.git("switch", "trunk")
        self.git("reset", "--hard", self.base)
        self.git("-c", "user.name=Mike McDougall", "-c", "user.email=mike@honua.io",
                 "merge", "--no-ff", "--no-edit", "automation/derived-artifacts-43832728979-1")
        self.assertEqual(self.check_event(event).returncode, 1)

    def test_generated_five_commit_chain_fails_closed(self):
        event = self.derived_fixture(subjects=[
            "chore(evidence): regenerate derived artifacts for abcdef1234567" for _ in range(5)])
        self.assertEqual(self.check_event(event).returncode, 1)

    def test_generated_unexpected_subject_fails_closed(self):
        event = self.derived_fixture(subjects=["human update"])
        self.assertEqual(self.check_event(event).returncode, 1)

    def test_generated_bundle_with_source_change_gets_no_ownership_exception(self):
        event = self.derived_fixture(extra_paths=["src/client.ts"])
        self.assertEqual(self.check_event(event).returncode, 1)

    def test_generated_exception_is_limited_to_the_sdk_repository(self):
        event = self.derived_fixture()
        repository = {"full_name": "honua-io/other"}
        event["repository"] = repository
        for ref in ("head", "base"):
            event["pull_request"][ref]["repo"] = repository
        self.assertEqual(self.check_event(event).returncode, 1)

    def test_generated_marker_prefix_alone_is_not_a_producer_commit(self):
        event = self.derived_fixture(subjects=["chore(evidence): regenerate derived artifacts malicious"])
        self.assertEqual(self.check_event(event).returncode, 1)

    def test_generated_unknown_owned_output_is_not_allowlisted(self):
        event = self.derived_fixture(extra_paths=["api-reporting/llms-secret.txt"])
        self.assertEqual(self.check_event(event).returncode, 1)

    def test_generated_changelog_remains_owned(self):
        event = self.derived_fixture(extra_paths=["api-report/CHANGELOG.md"])
        self.assertEqual(self.check_event(event).returncode, 1)

    def test_generated_exception_retains_added_file_policy(self):
        event = self.derived_fixture(new_paths=["api-report/scratch/leak.md"])
        result = self.check_event(event)
        self.assertEqual(result.returncode, 1)
        self.assertIn("scratch belongs", result.stdout)

    def test_generated_exception_retains_backend_guard_on_existing_outputs(self):
        event = self.derived_fixture(extra_paths=["api-report/state.tf"])
        branch = event["pull_request"]["head"]["ref"]
        self.git("switch", branch)
        self.write("api-report/state.tf", 'terraform { backend "s3" { bucket = "state" } }\n')
        self.git("add", ".")
        self.git("-c", "user.name=Mike McDougall", "-c", "user.email=mike@honua.io",
                 "commit", "--amend", "--no-edit")
        event["pull_request"]["head"]["sha"] = self.git("rev-parse", "HEAD")
        self.git("switch", "trunk")
        self.git("reset", "--hard", self.base)
        self.git("-c", "user.name=Mike McDougall", "-c", "user.email=mike@honua.io",
                 "merge", "--no-ff", "--no-edit", branch)
        result = self.check_event(event)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("tracked Terraform backend blocks may not change", result.stdout)
        self.assertNotIn("derived file is owned", result.stdout)

    def release_fixture(self, extra_paths=(), new_paths=()):
        self.write("CHANGELOG.md", "original\n")
        self.write("docs/CHANGELOG.md", "original\n")
        for path in extra_paths:
            self.write(path, "original\n")
        self.base = self.commit()
        branch = "release-please--branches--main--components--sdk"
        self.git("switch", "-c", branch)
        for path in ("CHANGELOG.md", "docs/CHANGELOG.md", *extra_paths, *new_paths):
            self.write(path, "release update\n")
        candidate = self.commit()
        self.git("switch", "main")
        self.write("README.md", "advanced base\n")
        self.base = self.commit()
        self.git("-c", "user.name=Mike McDougall", "-c", "user.email=mike@honua.io",
                 "merge", "--no-ff", "--no-edit", branch)
        identity = {"login": "honua-io-bot[bot]", "id": 321210756, "type": "Bot"}
        repository = {"full_name": "honua-io/example"}
        return {"repository": repository, "sender": dict(identity), "pull_request": {
            "user": dict(identity), "base": {"repo": repository, "ref": "main"},
            "head": {"repo": repository, "ref": branch, "sha": candidate}}}

    def check_event(self, event):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "event.json"
            path.write_text(json.dumps(event))
            return self.check(event=path)

    def test_release_bots_can_update_changelogs_in_the_fetched_merge(self):
        event = self.release_fixture()
        for login, user_id in (("honua-io-bot[bot]", 321210756), ("github-actions[bot]", 41898282)):
            with self.subTest(login=login):
                identity = {"login": login, "id": user_id, "type": "Bot"}
                event["sender"] = event["pull_request"]["user"] = identity
                result = self.check_event(event)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.check().returncode, 1)

    def test_release_exception_rejects_untrusted_or_mismatched_events(self):
        event = self.release_fixture()
        changes = [
            (("pull_request", "user", "login"), "lookalike[bot]"),
            (("pull_request", "user", "id"), 1),
            (("pull_request", "user", "type"), "User"),
            (("sender", "id"), 1),
            (("sender", "type"), "User"),
            (("pull_request", "head", "repo", "full_name"), "fork/example"),
            (("pull_request", "base", "repo", "full_name"), "other/example"),
            (("repository", "full_name"), "other/example"),
            (("pull_request", "head", "sha"), self.base),
            (("pull_request", "head", "ref"), "release-please--branches--other"),
            (("pull_request", "head", "ref"), "release-please--branches--main-pretend"),
            (("pull_request", "head", "ref"), "release-please--branches--main--components--"),
            (("pull_request", "base", "ref"), "other"),
        ]
        for keys, value in changes:
            with self.subTest(keys=keys, value=value):
                altered = json.loads(json.dumps(event))
                target = altered
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                result = self.check_event(altered)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(result.stdout.count("derived file is owned"), 2)
        for incomplete in ({}, {"pull_request": {}}):
            self.assertEqual(self.check_event(incomplete).returncode, 1)
        # A non-merge commit cannot acquire the exemption using copied event metadata.
        self.git("checkout", "--detach", event["pull_request"]["head"]["sha"])
        self.assertEqual(self.check_event(event).returncode, 1)

    def repaired_release_fixture(self, paths=None, count=1):
        event = self.release_fixture()
        anchor = event["pull_request"]["head"]["sha"]
        self.git("switch", event["pull_request"]["head"]["ref"])
        for index in range(count):
            for path, content in (paths or {"docs/repair.md": "maintainer repair"}).items():
                self.write(path, content + str(index))
            self.commit()
        event["pull_request"]["head"]["sha"] = self.git("rev-parse", "HEAD")
        self.git("switch", "main")
        self.git("reset", "--hard", self.base)
        self.git("-c", "user.name=Mike McDougall", "-c", "user.email=mike@honua.io",
                 "merge", "--no-ff", "--no-edit", event["pull_request"]["head"]["ref"])
        event["sender"] = {"login": "maintainer", "id": 123, "type": "User"}
        return event, anchor

    def release_allowed(self, event):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "event.json"
            path.write_text(json.dumps(event))
            return RULES.release_changelog_allowed(self.repo, "HEAD", path)

    def test_maintainer_repair_preserves_verified_bot_changelogs(self):
        event, anchor = self.repaired_release_fixture(count=3)
        with mock.patch.object(RULES, "verified_release_commit", return_value=True) as verify:
            self.assertTrue(self.release_allowed(event))
            verify.assert_called_once_with("honua-io/example", anchor, event["pull_request"]["user"])
        with mock.patch.object(RULES, "verified_release_commit", return_value=False):
            self.assertFalse(self.release_allowed(event))

    def test_maintainer_cannot_change_changelog_using_old_bot_commit(self):
        event, anchor = self.repaired_release_fixture({"CHANGELOG.md": "manual edit"})
        with mock.patch.object(RULES, "verified_release_commit", side_effect=lambda repo, sha, user: sha == anchor):
            self.assertFalse(self.release_allowed(event))

    def test_maintainer_release_history_bound_fails_closed(self):
        event, _ = self.repaired_release_fixture(count=4)
        with mock.patch.object(RULES, "verified_release_commit", return_value=True) as verify:
            self.assertFalse(self.release_allowed(event))
            verify.assert_not_called()

    def test_maintainer_release_rejects_non_merge_or_mismatched_head(self):
        event, _ = self.repaired_release_fixture()
        with mock.patch.object(RULES, "verified_release_commit", return_value=True):
            changed = json.loads(json.dumps(event))
            changed["pull_request"]["head"]["sha"] = self.base
            self.assertFalse(self.release_allowed(changed))
            self.git("checkout", "--detach", event["pull_request"]["head"]["sha"])
            self.assertFalse(self.release_allowed(event))

    def test_maintainer_exception_keeps_other_ownership_findings(self):
        event, _ = self.repaired_release_fixture({"docs/llms-full.txt": "manual output"})
        with tempfile.TemporaryDirectory() as directory:
            event_path = Path(directory) / "event.json"
            event_path.write_text(json.dumps(event))
            argv = ["check.py", "--repo", str(self.repo), "--base", self.base,
                    "--head", "HEAD", "--event", str(event_path)]
            with mock.patch.object(RULES, "verified_release_commit", return_value=True), \
                    mock.patch("sys.argv", argv), mock.patch("builtins.print") as output:
                self.assertEqual(RULES.main(), 1)
                printed = "\n".join(str(call.args[0]) for call in output.call_args_list)
                self.assertIn('"docs/llms-full.txt": derived file is owned', printed)
                self.assertNotIn('"CHANGELOG.md":', printed)
                self.assertNotIn('"docs/CHANGELOG.md":', printed)

    def test_maintainer_exception_rejects_a_merge_in_release_history(self):
        event, _ = self.repaired_release_fixture()
        branch = event["pull_request"]["head"]["ref"]
        self.git("switch", branch)
        self.git("switch", "-c", "repair-side")
        self.write("docs/side.md", "side change")
        self.commit()
        self.git("switch", branch)
        self.write("docs/other.md", "other change")
        self.commit()
        self.git("-c", "user.name=Mike McDougall", "-c", "user.email=mike@honua.io",
                 "merge", "--no-ff", "--no-edit", "repair-side")
        event["pull_request"]["head"]["sha"] = self.git("rev-parse", "HEAD")
        self.git("switch", "main")
        self.git("reset", "--hard", self.base)
        self.git("-c", "user.name=Mike McDougall", "-c", "user.email=mike@honua.io",
                 "merge", "--no-ff", "--no-edit", branch)
        with mock.patch.object(RULES, "verified_release_commit", return_value=True) as verify:
            self.assertFalse(self.release_allowed(event))
            verify.assert_not_called()

    def test_maintainer_exception_rejects_shallow_incomplete_history(self):
        event, _ = self.repaired_release_fixture()
        shallow = self.git("rev-parse", "--git-path", "shallow")
        shallow_path = Path(shallow)
        if not shallow_path.is_absolute():
            shallow_path = self.repo / shallow_path
        shallow_path.write_text(event["pull_request"]["head"]["sha"] + "\n")
        with mock.patch.object(RULES, "verified_release_commit", return_value=True) as verify:
            self.assertFalse(self.release_allowed(event))
            verify.assert_not_called()

    def test_release_signature_and_bot_identity_are_all_required(self):
        author = {"login": "honua-io-bot[bot]", "id": 321210756, "type": "Bot"}
        sha = "a" * 40
        signed = {"sha": sha, "author": author, "committer": {
            "login": "web-flow", "id": 19864447, "type": "User"},
            "commit": {"verification": {"verified": True, "reason": "valid"}}}
        changes = [((), None), (("sha",), "b" * 40), (("author", "id"), 1),
                   (("author", "login"), "pretend[bot]"), (("author", "type"), "User"),
                   (("committer", "id"), 1), (("committer", "login"), "pretend"),
                   (("committer", "type"), "Bot"), (("commit", "verification", "verified"), False),
                   (("commit", "verification", "reason"), "unsigned")]
        for keys, value in changes:
            document = json.loads(json.dumps(signed))
            if keys:
                target = document
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
            result = subprocess.CompletedProcess([], 0, stdout=json.dumps(document).encode())
            with self.subTest(keys=keys), mock.patch.dict(RULES.os.environ, {"GH_TOKEN": "fixture"}), \
                    mock.patch.object(RULES.subprocess, "run", return_value=result) as request:
                self.assertEqual(RULES.verified_release_commit("honua-io/example", sha, author), not keys)
                args = request.call_args.args[0]
                self.assertEqual(args, ["gh", "api", "--hostname", "github.com",
                                        f"repos/honua-io/example/commits/{sha}"])

    def test_release_api_errors_and_absent_credentials_fail_closed(self):
        author = {"login": "honua-io-bot[bot]", "id": 321210756, "type": "Bot"}
        errors = [OSError("unavailable"), subprocess.CalledProcessError(403, "gh"),
                  subprocess.TimeoutExpired("gh", 30)]
        for error in errors:
            with self.subTest(error=type(error).__name__), \
                    mock.patch.dict(RULES.os.environ, {"GH_TOKEN": "fixture"}), \
                    mock.patch.object(RULES.subprocess, "run", side_effect=error):
                self.assertFalse(RULES.verified_release_commit("honua-io/example", "a" * 40, author))
        with mock.patch.dict(RULES.os.environ, {}, clear=True), \
                mock.patch.object(RULES.subprocess, "run") as request:
            self.assertFalse(RULES.verified_release_commit("honua-io/example", "a" * 40, author))
            request.assert_not_called()

    def test_release_exception_keeps_other_ownership_and_path_checks(self):
        event = self.release_fixture(("docs/llms-full.txt", "docs/bundle-sizes.md",
                                      "samples/dist/CHANGELOG.md", "api-report/CHANGELOG.md"),
                                     ("docs/archive/CHANGELOG.md",))
        result = self.check_event(event)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(result.stdout.count("derived file is owned"), 4)
        self.assertNotIn('"CHANGELOG.md":', result.stdout)
        self.assertNotIn('"docs/CHANGELOG.md":', result.stdout)
        self.assertIn('"docs/archive/CHANGELOG.md": historical output belongs under ignored artifacts/',
                      result.stdout)

    def test_terraform_resource_changes_and_backend_formatting_are_allowed(self):
        self.write("docs/state.tf", 'terraform { backend "s3" { bucket = "state" } }\nresource "x" "y" {}\n')
        self.base = self.commit()
        self.write("docs/state.tf", 'terraform { backend "s3" { # state location\n bucket="state" } }\nresource "x" "z" {}\n')
        self.commit()
        self.assertEqual(self.check().returncode, 0, self.check().stdout)

    def test_terraform_backend_changes_and_deletions_are_rejected(self):
        self.write("docs/state.tf", 'terraform { backend "s3" { bucket = "state" } }\n')
        self.base = self.commit()
        self.write("docs/state.tf", 'terraform { backend "s3" { bucket = "other" } }\n')
        self.commit()
        self.assertIn("backend blocks may not change", self.check().stdout)
        (self.repo / "docs/state.tf").unlink()
        self.commit()
        self.assertIn("backend blocks may not change", self.check().stdout)

    def test_backend_additions_are_rejected_without_a_prior_file(self):
        self.write("docs/new.tf", 'terraform { backend "s3" {} }\n')
        self.commit()
        self.assertIn("backend blocks may not change", self.check().stdout)

    def test_existing_history_modifications_and_deletions_are_allowed(self):
        self.write("docs/archive/old.md", "updated\n")
        self.commit()
        self.assertEqual(self.check().returncode, 0)
        (self.repo / "docs/archive/old.md").unlink()
        self.commit()
        self.assertEqual(self.check().returncode, 0)

    def test_rename_destination_is_added_history(self):
        self.git("mv", "README.md", "docs/archive/new.md")
        self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn('"docs/archive/new.md": historical output', result.stdout)

    def test_candidate_cannot_substitute_its_own_policy(self):
        replacement = {"roots": [".github/", "surprise.py"]}
        self.write(RULES.POLICY_PATH, json.dumps(replacement))
        self.write("surprise.py", "candidate code\n")
        self.assertIsNone(RULES.violation("surprise.py", replacement))
        self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn('"surprise.py": unexpected top-level entry', result.stdout)

    def test_path_boundaries_newlines_and_unicode_are_read_as_git_paths(self):
        for name in ("docs/receipts/check.json", "docs/audit\nreport.md", "docs/20261106/地図.md"):
            self.write(name, "result\n")
        self.commit()
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("3 violation(s)", result.stdout)

    def test_missing_revision_or_base_policy_fails_closed(self):
        self.assertEqual(self.check(head="missing").returncode, 1)
        self.git("rm", RULES.POLICY_PATH)
        self.base = self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not evaluate", result.stdout)

    def test_malformed_base_policy_fails_closed(self):
        invalid = [[], {}, {"roots": ["docs/nested/"]}, {"roots": ["../"]},
                   {"roots": [None]}, {"roots": ["docs/"], "gate_inputs": []},
                   {"roots": ["docs/"], "gate_inputs": {"docs/audit.json": ""}},
                   {"roots": ["docs/"], "gate_inputs": {"outside.json": "Gate"}},
                   {"roots": ["docs/"], "gate_inputs": {"docs/artifacts/input.json": "Gate"},
                    "gate_input_directories": None},
                   {"roots": ["docs/"], "gate_inputs": {"docs/artifacts/input.json": "Gate"},
                    "gate_input_directories": 1},
                   {"roots": ["docs/"], "samples": "false"}]
        for policy in invalid:
            with self.subTest(policy=policy):
                self.write(RULES.POLICY_PATH, json.dumps(policy))
                self.base = self.commit()
                result = self.check()
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("could not evaluate", result.stdout)

    def test_directory_gate_inputs_are_validated_and_read_from_base(self):
        policy = {"roots": [".github/", "samples/"],
                  "gate_input_directories": {"samples/evidence/": "Release seal input"}}
        self.write(RULES.POLICY_PATH, json.dumps(policy))
        self.base = self.commit()
        self.write("samples/evidence/new-run/receipt-2026-11-06.json", "gate input\n")
        self.write("samples/evidence/new-run/artifacts/seal-input.json", "bound gate input\n")
        self.commit()
        self.assertEqual(self.check().returncode, 0)
        policy["gate_input_directories"]["samples/demo/"] = "Candidate-only exception"
        self.write(RULES.POLICY_PATH, json.dumps(policy))
        self.write("samples/demo/main.py", "candidate code\n")
        self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('"samples/demo/main.py": product demonstrations', result.stdout)

    def test_exact_gate_input_rules_remain_unchanged(self):
        policy = {"roots": [".github/", "docs/", "samples/"],
                  "gate_inputs": {"docs/[id].json": "Literal gate input",
                                  "docs/{input}.json": "Literal gate input",
                                  "docs/a\\b.json": "Literal gate input"}}
        self.write(RULES.POLICY_PATH, json.dumps(policy))
        self.base = self.commit()
        loaded = RULES.load_policy(self.repo, self.base)
        for path in policy["gate_inputs"]:
            self.assertIsNone(RULES.violation(path, loaded))
        policy["gate_inputs"]["samples/demo.py"] = "Cannot bypass product sample ban"
        self.write(RULES.POLICY_PATH, json.dumps(policy))
        self.base = self.commit()
        with self.assertRaisesRegex(ValueError, "cannot override forbidden paths"):
            RULES.load_policy(self.repo, self.base)

    def test_malformed_directory_exceptions_fail_closed(self):
        invalid = [[], {"docs/evidence/": ""}, {"docs/evidence": "Input"},
                   {"docs/*/": "Input"}, {"docs/evidence?/": "Input"},
                   {"docs/[evidence]/": "Input"}, {"docs/{evidence}/": "Input"},
                   {"docs/../evidence/": "Input"}, {"outside/evidence/": "Input"},
                   {"docs/artifacts/": "Input"}, {"artifacts/": "Input"},
                   {"docs/a/": "Input", "docs/a/artifacts/": "Input"},
                   {"docs/a/": "Input", "docs/a/Artifacts/": "Input"},
                   {"docs/tmp/": "Input"},
                   {"docs/fix.bak/": "Input"}, {"docs/evidence//": "Input"}]
        for exceptions in invalid:
            with self.subTest(exceptions=exceptions):
                policy = {"roots": [".github/", "docs/", "artifacts/"],
                          "gate_input_directories": exceptions}
                self.write(RULES.POLICY_PATH, json.dumps(policy))
                self.base = self.commit()
                result = self.check()
                self.assertEqual(result.returncode, 1)
                self.assertIn("could not evaluate", result.stdout)

    def test_unicode_product_path_is_counted_and_accepted(self):
        self.write("docs/地図.md", "guide\n")
        self.commit()
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("1 added file(s), 0 violation(s)", result.stdout)

    def test_results_gate_input_is_explicit_but_artifacts_stay_reserved(self):
        policy = {"roots": [".github/", "src/", "tests/", "coverage/", "artifacts/"],
                  "gate_inputs": {"tests/results/matrix.v1.json": "Versioned release checker input"}}
        self.write(RULES.POLICY_PATH, json.dumps(policy))
        self.base = self.commit()
        loaded = RULES.load_policy(self.repo, self.base)
        self.assertIsNone(RULES.violation("tests/results/matrix.v1.json", loaded))
        for path in ("src/Results/output.json", "coverage/lcov.json", "tests/results/unpinned.json"):
            with self.subTest(path=path):
                self.assertEqual(RULES.violation(path, loaded),
                                 "run output must stay untracked under ignored artifacts/")
        policy["gate_inputs"]["artifacts/matrix.v1.json"] = "Cannot override the ignored output root"
        self.write(RULES.POLICY_PATH, json.dumps(policy))
        self.base = self.commit()
        with self.assertRaisesRegex(ValueError, "cannot override forbidden paths"):
            RULES.load_policy(self.repo, self.base)

    def test_bare_fetch_evaluates_paths_without_materializing_candidate_files(self):
        self.write("docs/archive/new.md", "candidate content\n")
        head = self.commit()
        self.git("config", "uploadpack.allowFilter", "true")
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")
        bare = self.repo / "candidate.git"
        fetched = subprocess.run(["bash", str(ROOT / "fetch-candidate.sh"), str(bare),
                                  "file://" + str(self.repo), head], capture_output=True, text=True)
        self.assertEqual(fetched.returncode, 0, fetched.stderr)
        self.assertFalse((bare / "docs").exists())
        payload = self.git("rev-parse", f"{head}:docs/archive/new.md")
        policy = self.git("rev-parse", f"{head}^1:{RULES.POLICY_PATH}")
        missing = subprocess.check_output(["git", "-C", str(bare), "rev-list", "--objects",
                                           "--missing=print", "FETCH_HEAD"], text=True)
        self.assertIn("?" + payload, missing.splitlines())
        self.assertNotIn("?" + policy, missing.splitlines())
        subprocess.run(["git", "-C", str(bare), "remote", "set-url", "origin",
                        str(self.repo / "unavailable")], check=True)
        result = subprocess.run(["python3", "-I", str(ROOT / "check.py"), "--repo", str(bare),
                                 "--base", "FETCH_HEAD^1",
                                 "--head", "FETCH_HEAD"], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("docs/archive/new.md", result.stdout)
        missing_after = subprocess.check_output(["git", "-C", str(bare), "rev-list", "--objects",
                                                 "--missing=print", "FETCH_HEAD"], text=True)
        self.assertIn("?" + payload, missing_after.splitlines())


if __name__ == "__main__":
    unittest.main()
