import os
import time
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
        self.assertIn("grew from 39 to 43", self.findings(base, head)[0].message)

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

    def test_anonymous_functions_and_constructors_continue_only_an_identical_one(self):
        printer, mailer = typescript_class("Printer", "queue"), typescript_class("Mailer", "store")
        cases = {"callback": ({FLAG}, "items.forEach((item, force: boolean) => { log(item); });\n", "orders.forEach((order, silent: boolean) => { log(order); });\n"),
                 "constructor": ({FLAG, "eslint/max-params"}, mailer, printer)}
        for name, (reported, before, after) in cases.items():
            with self.subTest(name):
                self.assertEqual(self.keys({"src/old.ts": before}, {"src/old.ts": None, "src/new.ts": after}), reported)
                self.assertEqual(self.keys({"src/old.ts": before}, {"src/old.ts": None, "src/new.ts": "export const n = 1;\n" + before}), set())

    def test_unrelated_test_suites_do_not_inherit_from_a_deleted_one(self):
        head = {"t/slug.test.ts": None, "t/tax.test.ts": suite_of("computeTax", 15)}
        self.assertEqual(self.keys({"t/slug.test.ts": suite_of("slugify", 15)}, head), {LENGTH})

    def test_a_copy_is_new_when_the_file_it_came_from_cannot_be_read(self):
        method = csharp_method(WIDE_SIGNATURE, 60)
        unreadable = {"unterminated": csharp_class(KEEP, method) + 'var text = """;\n', "not UTF-8": b"\xff\xfe" + csharp_class(method).encode()}
        for name, content in unreadable.items():
            with self.subTest(name):
                head = {"src/Worker.cs": content, "src/Copy.cs": csharp_class(method)}
                self.assertLessEqual({LENGTH, PARAMETERS}, self.keys({"src/Worker.cs": csharp_class(KEEP, method)}, head))

    def test_a_replacement_in_the_same_file_is_not_a_move(self):
        base = csharp_class(calls("void Process(Alpha a, int b, int c, bool d)", "Register"), calls("void Process(Beta a, int b, int c, bool d)", "Unsubscribe"))
        head = csharp_class(calls("void Process(Gamma a, int b, int c, bool e)", "Recalculate"))
        self.assertEqual(self.keys({"src/Worker.cs": base}, {"src/Worker.cs": head}), {PARAMETERS, FLAG})

    def test_a_function_that_stays_keeps_its_baseline_when_its_twin_moves(self):
        stays, moves = (csharp_method(f"void {name}(int a, int b, int c, int d)", 60) for name in ("Bar", "Foo"))
        for name, methods in {"first": (stays, moves), "last": (moves, stays)}.items():
            with self.subTest(name):
                head = {"src/Worker.cs": csharp_class(stays.replace("void", "static void")), "src/Foo.cs": csharp_class(moves)}
                self.assertEqual(self.findings({"src/Worker.cs": csharp_class(*methods)}, head), [])

    def test_one_base_function_is_the_baseline_of_one_function_only(self):
        parameters = "(int a, int b, int c, int d, bool force)"
        alpha, beta, fresh = ([f"{word}{n}();" for n in range(60)] for word in ("Alpha", "Beta", "Fresh"))
        base = {"src/Worker.cs": csharp_class(body_of("void Foo" + parameters, alpha), body_of("void Bar" + parameters, beta))}
        head = {"src/Worker.cs": csharp_class(body_of("void Baz" + parameters, alpha[:45] + beta[:20]), body_of("void Qux" + parameters, beta[45:] + fresh[:45])),
                "src/Copy.cs": csharp_class(body_of("void Foo" + parameters, alpha))}
        self.assertEqual({finding.message.split()[0] for finding in self.findings(base, head)} & {"Baz", "Foo"}, set())
        self.assertEqual(self.keys(base, head), {LENGTH, PARAMETERS, FLAG})

    def test_a_function_moved_to_where_another_was_removed_is_not_reported(self):
        moved = csharp_method(WIDE_SIGNATURE, 60)
        base = {"src/Worker.cs": csharp_class(KEEP, moved), "src/Other.cs": csharp_class(csharp_method("void Tiny()", 1))}
        self.assertEqual(self.findings(base, {"src/Worker.cs": csharp_class(KEEP), "src/Other.cs": csharp_class(moved)}), [])

    def test_a_function_that_moved_in_is_not_paired_again_with_a_similar_one_that_was_removed(self):
        moved = csharp_method("void Handle()", 60)
        for previous, copies, reported in ((39, {}, []), (58, {"src/Copy.cs": csharp_class(moved)}, ["Handle"])):
            with self.subTest(previous):
                base = {"src/Worker.cs": csharp_class(KEEP, moved), "src/Other.cs": csharp_class(KEEP, csharp_method("void Previous()", previous))}
                head = {"src/Worker.cs": csharp_class(KEEP), "src/Other.cs": csharp_class(KEEP, moved)} | copies
                self.assertEqual([finding.message.split()[0] for finding in self.findings(base, head)], reported)

    def test_an_edited_move_keeps_its_baseline_when_a_new_function_takes_its_place(self):
        moved = csharp_method("void Handle()", 60)
        head = {"src/Worker.cs": csharp_class(KEEP, csharp_method("void Other()", 3).replace("Step", "Launch")),
                "src/Handle.cs": csharp_class(moved.replace("Step7()", "StepSeven()"))}
        self.assertEqual(self.findings({"src/Worker.cs": csharp_class(KEEP, moved)}, head), [])

    def test_a_function_renamed_in_place_keeps_its_baseline_from_a_copy_under_the_old_name(self):
        handle = "    def handle(self, a, flag: bool):\n" + "".join(f"        step{n}()\n" for n in range(58))
        for name, copied in {"identical": handle, "edited": handle.replace("step3()", "step_three()")}.items():
            with self.subTest(name):
                head = {"src/a.py": "class Renamed:\n" + handle, "src/b.py": "class Worker:\n" + copied}
                found = self.findings({"src/a.py": "class Worker:\n" + handle}, head)
                self.assertEqual({finding.location.path for finding in found}, {"src/b.py"})

    def test_a_function_renamed_in_place_keeps_its_baseline_from_a_similar_one_elsewhere(self):
        method = csharp_method("void Handle()", 60)
        head = {"src/Worker.cs": csharp_class(KEEP, method.replace("Handle", "Process")), "src/Other.cs": csharp_class(csharp_method("void Handle()", 34))}
        self.assertEqual(self.findings({"src/Worker.cs": csharp_class(KEEP, method)}, head), [])

    def test_a_third_file_with_the_new_name_does_not_undo_a_rename_in_place(self):
        method = csharp_method("void Handle()", 60)
        base = {"src/Worker.cs": csharp_class(KEEP, method), "src/Small.cs": csharp_class(calls("void Process()", "Launch"))}
        head = {"src/Worker.cs": csharp_class(KEEP, method.replace("Handle", "Process")), "src/Other.cs": csharp_class(csharp_method("void Handle()", 34)),
                "src/Small.cs": csharp_class(calls("void Process()", "Launch"), KEEP)}
        self.assertEqual(self.findings(base, head), [])
        handle = "    def handle(self, a, flag: bool):\n" + "".join(f"        step{n}()\n" for n in range(58))
        short = "class Renamed:\n    def handle(self, a, flag: bool):\n        begin()\n"
        head = {"src/a.py": "class Renamed:\n" + handle, "src/b.py": "class Worker:\n" + handle, "src/c.py": "x = 1\n"}
        self.assertEqual({finding.location.path for finding in self.findings({"src/a.py": "class Worker:\n" + handle, "src/c.py": short}, head)}, {"src/b.py"})

    def test_a_short_function_with_a_common_name_continues_only_an_identical_one(self):
        dispose = "    protected virtual void Dispose(bool disposing)\n    {\n        if (disposing) { _stream.Dispose(); }\n    }\n"
        head = {"src/Reader.cs": None, "src/Socket.cs": csharp_class(calls("void Connect(int a)", "Register"), dispose.replace("_stream", "_socket"))}
        self.assertEqual(self.keys({"src/Reader.cs": csharp_class(KEEP, dispose)}, head), {FLAG})

    def test_a_deleted_file_with_a_name_that_is_not_utf8_is_read(self):
        path = os.fsdecode(b"src/caf\xe9.cs")
        moved = csharp_method(WIDE_SIGNATURE, 60)
        self.assertEqual(self.findings({path: csharp_class(KEEP, moved)}, {path: None, "src/Cafe.cs": csharp_class(KEEP, moved)}), [])
        script = os.fsdecode(b"src/caf\xe9.ts")
        self.assertEqual(self.findings({script: WIDE_TYPESCRIPT, "src/a.ts": "export const a = 1;\n"}, {script: None, "src/a.ts": "export const a = 2;\n"}), [])

    def test_a_renamed_file_may_take_a_deleted_file_as_its_folder(self):
        base = {"src/a.ts": WIDE_TYPESCRIPT, "src/x.ts": "export const z = 3;\n" * 9}
        self.assertEqual(self.findings(base, {"src/a.ts": None, "src/x.ts": None, "src/a.ts/x.ts": "export const z = 3;\n" * 9}), [])

    def test_many_functions_of_one_name_are_compared_within_the_job_limit(self):
        def files(folder: str, start: int) -> dict[str, str]:
            return {f"{folder}/F{file}.cs": csharp_class(*(repetitive_method(f"Handle{name}", start + file) for name in range(8))) for file in range(40)}
        base, head = files("src/old", 0), files("src/new", 40)
        started = time.monotonic()
        self.findings(base, head | dict.fromkeys(base))
        self.assertLess(time.monotonic() - started, 100)

    def test_large_moves_are_compared_within_the_job_limit(self):
        lines = 1_200
        moved = csharp_method("void Handle()", lines).replace("();", "(first, second, third);")
        base = {"src/Worker.cs": csharp_class(KEEP, moved), "t/a.test.ts": suite_of("read", 400)}
        head = {"src/Worker.cs": csharp_class(KEEP), "src/Handle.cs": csharp_class(moved.replace("Step7(", "StepSeven(")),
                "t/a.test.ts": None, "t/sub/b.test.ts": suite_of("write", 400)}
        started = time.monotonic()
        self.assertEqual({finding.location.path for finding in self.findings(base, head)}, {"t/sub/b.test.ts"})
        self.assertLess(time.monotonic() - started, 60)


def typescript_class(name: str, dependency: str) -> str:
    return f"export class {name} {{\n  constructor(private readonly http: HttpClient, {dependency}: Queue, log: Log, silent: boolean) {{}}\n}}\n"


def body_of(signature: str, statements: list[str]) -> str:
    return f"    {signature}\n    {{\n" + "".join(f"        {statement}\n" for statement in statements) + "    }\n"


def repetitive_method(name: str, seed: int) -> str:
    return body_of(f"void {name}()", [f"_store.Put(item{(n * 7 + seed) % 11}, value{(n + seed) % 5}, token);" for n in range(96)])


def suite_of(subject: str, cases: int) -> str:
    body = "".join(f"  it('{subject} {n}', () => {{\n    const result = {subject}({n});\n    expect(result).toBe({n});\n  }});\n" for n in range(cases))
    return f"describe('{subject}', () => {{\n{body}}});\n"


def calls(signature: str, method: str) -> str:
    """A method that shares no whole line, not even a brace, with one that makes other calls."""
    receivers = [(method + "abcdefgh")[n % 5:n % 5 + 6] for n in range(14)]
    return f"    {signature} {{\n" + "".join(f"        {name}{n}.{method}(a, b, c, d);\n" for n, name in enumerate(receivers)) + f"    }} // {method}\n"


if __name__ == "__main__":
    unittest.main()
