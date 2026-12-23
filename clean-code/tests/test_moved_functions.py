import unittest

from clean_code.check import run_checks
from clean_code.context import CheckContext, CheckOptions
from clean_code.git import Revisions
from tests.repo import ScratchRepository
from tests.test_ratchet import csharp_class, csharp_method, python_function

LENGTH = "clean-code/function-length"
PARAMETERS = "clean-code/too-many-parameters"
FLAG = "clean-code/flag-argument"
FUNCTION_RULES = {LENGTH, PARAMETERS, FLAG, "clean-code/output-argument", "ruff/PLR0913", "ruff/PLR0915", "ruff/C901", "eslint/max-params"}
WIDE_SIGNATURE = "private static int Handle(int a, int b, int c, int d, bool force, out int left)"
WIDE_TYPESCRIPT = "export function wide(a: number, b: number, c: number, d: number, e: number) {\n  return b;\n}\n"
WIDE_PYTHON = "def wide(a, b, c, d, e):\n    return b\n"
KEEP = csharp_method("void Keep()", 2)


class MovedFunctions(unittest.TestCase):
    """A function that left its file for another keeps its baseline; every other new function has none."""

    def findings(self, base: dict[str, str], head: dict[str, str | None], options: CheckOptions = CheckOptions()) -> list:
        scratch = ScratchRepository()
        self.addCleanup(scratch.close)
        base_revision = scratch.commit(base)
        head_revision = scratch.commit(head)
        found = run_checks(CheckContext(scratch.repository, Revisions(base_revision, head_revision), options))
        return [finding for finding in found if finding.rule.key in FUNCTION_RULES]

    def keys(self, base: dict[str, str], head: dict[str, str | None]) -> set[str]:
        return {finding.rule.key for finding in self.findings(base, head)}

    def test_an_unchanged_function_moved_to_a_new_file_is_not_reported(self):
        moved = csharp_method(WIDE_SIGNATURE, 60)
        base = {"src/Worker.cs": csharp_class(KEEP, moved)}
        self.assertEqual(self.findings(base, {"src/Worker.cs": csharp_class(KEEP), "src/Worker.Handle.cs": csharp_class(moved)}), [])

    def test_an_unchanged_function_moved_to_an_existing_file_is_not_reported(self):
        moved = csharp_method(WIDE_SIGNATURE, 60)
        base = {"src/Worker.cs": csharp_class(KEEP, moved), "src/Other.cs": csharp_class(csharp_method("void Other()", 3))}
        head = {"src/Worker.cs": csharp_class(KEEP), "src/Other.cs": csharp_class(csharp_method("void Other()", 3), moved)}
        self.assertEqual(self.findings(base, head), [])

    def test_functions_of_a_deleted_file_split_over_several_files_are_not_reported(self):
        methods = [csharp_method(WIDE_SIGNATURE.replace("Handle", name), length) for name, length in (("Read", 60), ("Write", 75))]
        head = {"src/Worker.cs": None, "src/Reader.cs": csharp_class(KEEP, methods[0]), "src/Writer.cs": csharp_class(KEEP, methods[1])}
        self.assertEqual(self.findings({"src/Worker.cs": csharp_class(*methods)}, head), [])

    def test_a_changed_modifier_or_small_edit_keeps_the_baseline(self):
        moved = csharp_method(WIDE_SIGNATURE, 60)
        edited = moved.replace("private", "internal").replace("Step3()", "StepThree()")
        head = {"src/Worker.cs": csharp_class(KEEP), "src/Worker.Handle.cs": csharp_class(edited)}
        self.assertEqual(self.findings({"src/Worker.cs": csharp_class(KEEP, moved)}, head), [])

    def test_a_one_line_function_with_a_changed_modifier_keeps_the_baseline(self):
        moved = "    private static int Sum(int a, int b, int c, int d) => a + b + c + d;\n"
        head = {"src/Worker.cs": csharp_class(KEEP), "src/Sums.cs": csharp_class(moved.replace("private", "internal"))}
        self.assertEqual(self.findings({"src/Worker.cs": csharp_class(KEEP, moved)}, head), [])

    def test_each_moved_overload_continues_its_own_baseline(self):
        short, long = csharp_method("void Process(string text)", 37), csharp_method("void Process(int count)", 78)
        base = {"src/Worker.cs": csharp_class(KEEP, short, long)}
        self.assertEqual(self.findings(base, {"src/Worker.cs": csharp_class(KEEP), "src/Process.cs": csharp_class(long, short)}), [])
        grown = csharp_method("void Process(string text)", 41)
        head = {"src/Worker.cs": csharp_class(KEEP), "src/Process.cs": csharp_class(long, grown)}
        self.assertEqual(self.keys(base, head), {LENGTH})

    def test_a_moved_function_that_got_worse_is_reported(self):
        base = {"src/Worker.cs": csharp_class(KEEP, csharp_method("void Handle(int a, int b, int c, int d)", 60))}
        worse = {
            LENGTH: csharp_method("void Handle(int a, int b, int c, int d)", 75),
            PARAMETERS: csharp_method("void Handle(int a, int b, int c, int d, int e)", 60),
            FLAG: csharp_method("void Handle(int a, int b, int c, bool d)", 60),
        }
        for rule, method in worse.items():
            with self.subTest(rule):
                head = {"src/Worker.cs": csharp_class(KEEP), "src/Handle.cs": csharp_class(method)}
                self.assertEqual(self.keys(base, head), {rule})

    def test_a_moved_function_that_newly_passes_the_length_budget_is_reported(self):
        base = {"src/Worker.cs": csharp_class(KEEP, csharp_method("void Handle()", 36))}
        head = {"src/Worker.cs": csharp_class(KEEP), "src/Handle.cs": csharp_class(csharp_method("void Handle()", 40))}
        self.assertEqual(self.keys(base, head), {LENGTH})

    def test_a_new_bad_function_next_to_a_moved_one_is_reported(self):
        moved = csharp_method(WIDE_SIGNATURE, 60)
        fresh = "    void Fresh(int a, int b, int c, int d)\n    {\n        Launch();\n    }\n"
        found = self.findings({"src/Worker.cs": csharp_class(KEEP, moved)},
                              {"src/Worker.cs": csharp_class(KEEP), "src/Handle.cs": csharp_class(moved, fresh)})
        self.assertEqual([(finding.rule.key, finding.message.split()[0]) for finding in found], [(PARAMETERS, "Fresh")])

    def test_a_copy_of_a_function_that_stays_is_new(self):
        moved = csharp_method(WIDE_SIGNATURE, 60)
        base = {"src/Worker.cs": csharp_class(KEEP, moved)}
        touched = csharp_class(KEEP.replace("Step0", "StepZero"), moved)
        for worker in (base["src/Worker.cs"], touched):
            with self.subTest(touched=worker is touched):
                self.assertTrue({LENGTH, PARAMETERS, FLAG} <= self.keys(base, {"src/Worker.cs": worker, "src/Copy.cs": csharp_class(moved)}))

    def test_only_one_of_two_copies_continues_the_function_that_left(self):
        moved = csharp_method(WIDE_SIGNATURE, 60)
        head = {"src/Worker.cs": csharp_class(KEEP), "src/A.cs": csharp_class(moved), "src/B.cs": csharp_class(moved)}
        found = self.findings({"src/Worker.cs": csharp_class(KEEP, moved)}, head)
        self.assertEqual(len([finding for finding in found if finding.rule.key == LENGTH]), 1)

    def test_a_different_function_does_not_inherit_from_a_removed_one_of_the_same_name(self):
        removed = csharp_method("void Handle(int a, int b, int c, int d)", 60)
        fresh = "    void Handle(int a, int b, int c, int d)\n    {\n" + "".join(f"        queue.Enqueue(items[{i}]);\n" for i in range(60)) + "    }\n"
        head = {"src/Worker.cs": csharp_class(KEEP), "src/Queue.cs": csharp_class(fresh)}
        self.assertEqual(self.keys({"src/Worker.cs": csharp_class(KEEP, removed)}, head), {LENGTH, PARAMETERS})

    def test_a_function_that_stays_edited_keeps_its_baseline_from_a_copy_elsewhere(self):
        original = csharp_method(WIDE_SIGNATURE, 60)
        base = {"src/Worker.cs": csharp_class(KEEP, original)}
        head = {"src/Worker.cs": csharp_class(KEEP, original.replace("Step3()", "StepThree()")), "src/Copy.cs": csharp_class(original)}
        self.assertEqual({finding.location.path for finding in self.findings(base, head)}, {"src/Copy.cs"})

    def test_a_moved_function_with_another_name_is_new(self):
        removed = csharp_method("void Handle(int a, int b, int c, int d)", 60)
        head = {"src/Worker.cs": csharp_class(KEEP), "src/Other.cs": csharp_class(removed.replace("Handle", "Publish"))}
        self.assertEqual(self.keys({"src/Worker.cs": csharp_class(KEEP, removed)}, head), {LENGTH, PARAMETERS})

    def test_a_function_leaving_an_excluded_file_is_new(self):
        moved = csharp_method(WIDE_SIGNATURE, 60)
        unrelated = csharp_method("void Unrelated()", 200).replace("Step", "Unrelated")
        base = {"legacy/Worker.cs": csharp_class(unrelated, moved)}
        found = self.findings(base, {"legacy/Worker.cs": None, "src/Worker.cs": csharp_class(moved)}, CheckOptions(excludes=("legacy/**",)))
        self.assertIn(LENGTH, {finding.rule.key for finding in found})

    def test_linter_findings_follow_a_moved_python_or_typescript_function(self):
        base = {"src/a.py": "keep = 1\n" + python_function("legacy", 68) + WIDE_PYTHON, "src/a.ts": "export const keep = 1;\n" + WIDE_TYPESCRIPT}
        head = {"src/a.py": "keep = 1\n", "src/b.py": python_function("legacy", 68) + WIDE_PYTHON,
                "src/a.ts": None, "src/b.ts": WIDE_TYPESCRIPT}
        self.assertEqual(self.findings(base, head), [])

    def test_linter_findings_of_a_moved_function_that_got_worse_are_reported(self):
        base = {"src/a.py": "keep = 1\n" + WIDE_PYTHON, "src/a.ts": "export const keep = 1;\n" + WIDE_TYPESCRIPT}
        head = {"src/a.py": "keep = 1\n", "src/b.py": WIDE_PYTHON.replace("e)", "e, f)"),
                "src/a.ts": "export const keep = 1;\n", "src/b.ts": WIDE_TYPESCRIPT.replace("e: number", "e: number, f: number")}
        self.assertEqual(self.keys(base, head), {"ruff/PLR0913", "eslint/max-params"})


if __name__ == "__main__":
    unittest.main()
