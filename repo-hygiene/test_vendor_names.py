import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location("vendor_names", Path(__file__).with_name("vendor_names.py"))
vendor_names = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vendor_names)

# Invented names keep real ones out of this file.
FAKE = frozenset(map(vendor_names.digest, ("acmemap", "acme portal")))


def git(repo, *arguments):
    return subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.test",
                           *arguments], capture_output=True, check=True, text=True).stdout.strip()


class VendorNameTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(mock.patch.object(vendor_names, "REFUSED", FAKE))
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory()))
        git(self.repo, "init", "-q")
        self.write(".github/hygiene.json", json.dumps({
            "roots": ["docs/"], "vendor_names": {"docs/source/": "Documents a source format"}}))
        self.write("docs/old.md", "Works with AcmeMap.\nPlain line.\n")
        self.base = self.commit()

    def write(self, path, text):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def commit(self):
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "change")
        return git(self.repo, "rev-parse", "HEAD")

    def findings(self):
        return vendor_names.file_findings(self.repo, self.base, self.commit())

    def test_new_prose_mention_is_reported_with_its_line(self):
        self.write("docs/new.md", "# Guide\n\nMove off the Acme Portal today.\n")
        self.assertEqual(self.findings(), ['"docs/new.md" line 3'])

    def test_existing_mentions_may_stay_move_or_be_renamed(self):
        (self.repo / "docs/old.md").unlink()
        self.write("docs/moved.md", "Plain line.\nWorks with AcmeMap.\n")
        self.assertEqual(self.findings(), [])

    def test_repeating_an_existing_mention_is_new(self):
        self.write("docs/old.md", "Works with AcmeMap.\nPlain line.\nWorks with AcmeMap.\n")
        self.assertEqual(self.findings(), ['"docs/old.md" line 3'])

    def test_identifiers_addresses_and_media_types_are_not_prose(self):
        self.write("docs/new.md", "Send `acmemap` as `f`.\n\n```\nacmemap\n```\n"
                   "[spec](https://acmemap.example/spec) uses application/vnd.acmemap+json and AcmeMapPoint.\n")
        self.write("docs/new.html", '<a class="acmemap" href="/acmemap">Guide</a><script>acmemap()</script>')
        self.assertEqual(self.findings(), [])

    def test_link_text_and_visible_attributes_are_prose(self):
        self.write("docs/new.md", "[AcmeMap spec](https://example.test)\n")
        self.write("docs/new.html", '<img alt="AcmeMap screen" src="a.png">')
        self.assertEqual(len(self.findings()), 2)

    def test_file_name_is_checked(self):
        self.write("docs/from-acmemap.md", "Import guide.\n")
        self.assertEqual(self.findings(), ["the name of an added or renamed file"])

    def test_code_changelogs_and_excepted_paths_are_skipped(self):
        for path in ("src/app.py", "CHANGELOG.md", "docs/source/format.md"):
            self.write(path, "AcmeMap\n")
        self.assertEqual(self.findings(), [])

    def test_exception_without_a_reason_is_rejected(self):
        self.write(".github/hygiene.json", json.dumps({"vendor_names": {"docs/": " "}}))
        with self.assertRaises(ValueError):
            vendor_names.allowed_paths(self.repo, self.commit())

    def event(self, **changes):
        pull = {"title": "docs: tidy", "body": "Plain.", "user": {"type": "User"},
                "head": {"ref": "docs/tidy", "repo": {"full_name": "honua-io/demo"}}, **changes}
        return {"repository": {"full_name": "honua-io/demo", "private": False}, "pull_request": pull}

    def test_title_branch_and_description_are_checked(self):
        event = self.event(title="docs: AcmeMap guide", body="One.\nThe Acme Portal.",
                           head={"ref": "docs/acmemap", "repo": None})
        self.assertEqual(vendor_names.text_findings(event), [
            "pull request title", "pull request branch", "pull request description line 2"])

    def test_bots_and_publisher_branches_skip_the_text_check(self):
        self.assertEqual(vendor_names.text_findings(self.event(title="AcmeMap", user={"type": "Bot"})), [])
        head = {"ref": "dependabot/npm/acmemap", "repo": {"full_name": "honua-io/demo"}}
        self.assertEqual(vendor_names.text_findings(self.event(title="AcmeMap", head=head)), [])
        head["repo"] = {"full_name": "someone/demo"}
        self.assertEqual(len(vendor_names.text_findings(self.event(title="AcmeMap", head=head))), 2)

    def test_private_repositories_are_not_checked(self):
        event = self.event(title="AcmeMap")
        event["repository"]["private"] = True
        path = self.repo / "event.json"
        path.write_text(json.dumps(event), encoding="utf-8")
        arguments = mock.Mock(event=path, repo=self.repo, base=self.base, head=self.base)
        self.assertEqual(vendor_names.check(arguments), 0)


if __name__ == "__main__":
    unittest.main()
