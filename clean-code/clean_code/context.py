from collections.abc import Iterable
from dataclasses import dataclass, replace
from enum import Enum
from functools import cached_property

from .correspondence import FileFunctions, pair_functions
from .git import FileChange, Repository, Revisions
from .lexing import language_of, lex_files
from .moves import LocatedFunction, Pairs, Texts, pair_moves, renamed_in_place
from .paths import GENERATED_OR_VENDORED, matches_any
from .tokens import Function, Lexed


class XmlDocPolicy(Enum):
    FORBID = "forbid"
    PUBLIC_SUMMARY = "public-summary"


@dataclass(frozen=True)
class CheckOptions:
    excludes: tuple[str, ...] = ()
    xml_docs: XmlDocPolicy = XmlDocPolicy.FORBID
    frozen: tuple[str, ...] = ()


class CheckContext:
    """The source files a PR adds or changes, read at base and head, with lazily lexed views."""

    def __init__(self, repository: Repository, revisions: Revisions, options: CheckOptions):
        self.repository = repository
        self.revisions = revisions
        self.options = options
        source_changes = [change for change in repository.changes(revisions) if self.is_source(change)]
        self.changes = [change for change in source_changes if change.status != "D" and change.head_is_regular_file]
        self.removals = [change for change in source_changes if change.base_is_regular_file and not change.head_is_regular_file]

    def is_source(self, change: FileChange) -> bool:
        excluded = matches_any(change.path, GENERATED_OR_VENDORED + self.options.excludes)
        return language_of(change.path) is not None and not excluded

    @cached_property
    def head_texts(self) -> dict[str, str]:
        """Head contents of the checked files that are readable UTF-8 text."""
        return readable_texts(self.repository, self.revisions.head, [change.path for change in self.changes])

    @cached_property
    def base_texts(self) -> dict[str, str]:
        """Base contents keyed by head path, for files that were regular source files before the PR."""
        existing = [change for change in self.changes if change.status != "A" and change.base_is_regular_file]
        by_old_path = readable_texts(self.repository, self.revisions.base, [change.old_path for change in existing])
        return {change.path: by_old_path[change.old_path] for change in existing if change.old_path in by_old_path}

    @cached_property
    def removed_texts(self) -> dict[str, str]:
        """Base contents, by base path, of the source files the PR deletes or replaces with a link."""
        return readable_texts(self.repository, self.revisions.base, [change.old_path for change in self.removals])

    @cached_property
    def lexed(self) -> dict[str, Lexed]:
        """Head files that lexed cleanly; the others are listed in unchecked."""
        return _lexed_only(self.head_texts)

    @cached_property
    def base_lexed(self) -> dict[str, Lexed]:
        """Files as they were before the PR, by head path; a file the PR removes keeps its base path."""
        return _lexed_only(self.base_texts | self.removed_texts)

    def base_counterpart(self, path: str, function: Function) -> LocatedFunction | None:
        """The base function that a head function of the file continues; None when the function is new."""
        return self._counterparts.get(LocatedFunction(path, function))

    @cached_property
    def removed_texts_with_moves(self) -> dict[str, str]:
        """The removed files that at least one head function came from."""
        origins = {base.path for base in self._counterparts.values()}
        return {path: text for path, text in self.removed_texts.items() if path in origins}

    @cached_property
    def _counterparts(self) -> Pairs:
        head_texts, base_texts = _function_texts(self.lexed, self.head_texts), self._comparable_base_functions
        in_place = self._pairs_in_place(self.changes, {})
        settled = {head: base for head, base in in_place.items() if head.function.name == base.function.name}
        settled |= renamed_in_place(in_place, _without(head_texts, settled.keys()), _without(base_texts, settled.values()))
        candidates = _without(head_texts, settled.keys())
        moves = pair_moves(_renamed_in_place_first(candidates, in_place), _without(base_texts, settled.values()))
        disturbed = {located.path for pair in moves.items() for located in pair}
        undisturbed = {head: base for head, base in in_place.items() if head.path not in disturbed}
        return undisturbed | moves | self._pairs_in_place([change for change in self.changes if change.path in disturbed], moves)

    @property
    def _comparable_base_functions(self) -> Texts:
        """Functions of a file that cannot be read at head are left out: whether they are gone is unknown."""
        known = {path: lexed for path, lexed in self.base_lexed.items() if path in self.lexed or path in self.removed_texts}
        return _function_texts(known, self.base_texts | self.removed_texts)

    def _pairs_in_place(self, changes: list[FileChange], moves: Pairs) -> Pairs:
        """Pairs within each file, passing over the functions that moved between files."""
        pairs: Pairs = {}
        for change in changes:
            head = _file_functions(self.lexed.get(change.path), self.head_texts.get(change.path, ""))
            base = _file_functions(self.base_lexed.get(change.path), self.base_texts.get(change.path, ""))
            stayed = pair_functions(change, _passing_over(head, change.path, moves.keys()), _passing_over(base, change.path, moves.values()))
            pairs |= {LocatedFunction(change.path, new): LocatedFunction(change.path, old) for new, old in stayed.items()}
        return pairs

    @cached_property
    def unchecked(self) -> list[str]:
        """Changed source files no rule saw: unreadable or unlexable at head."""
        return sorted(change.path for change in self.changes if change.path not in self.lexed)


def readable_texts(repository: Repository, revision: str, paths: list[str]) -> dict[str, str]:
    return {path: text for path, text in repository.read(revision, paths).items() if isinstance(text, str)}


def _lexed_only(texts: dict[str, str]) -> dict[str, Lexed]:
    return {path: result for path, result in lex_files(texts).items() if isinstance(result, Lexed)}


def _file_functions(lexed: Lexed | None, text: str) -> FileFunctions:
    return FileFunctions(lexed.functions if lexed else [], text.split("\n"))


def _without(texts: Texts, excluded: Iterable[LocatedFunction]) -> Texts:
    left_out = set(excluded)
    return {located: text for located, text in texts.items() if located not in left_out}


def _renamed_in_place_first(texts: Texts, in_place: Pairs) -> Texts:
    """Of two copies of one moved function, the one that also replaced another function has the first claim to it."""
    return dict(sorted(texts.items(), key=lambda entry: entry[0] not in in_place))


def _passing_over(functions: FileFunctions, path: str, moved: Iterable[LocatedFunction]) -> FileFunctions:
    return replace(functions, moved=frozenset(located.function for located in moved if located.path == path))


def _function_texts(lexed: dict[str, Lexed], texts: dict[str, str]) -> Texts:
    files = {path: _file_functions(file, texts[path]) for path, file in lexed.items()}
    return {LocatedFunction(path, function): file.text(function) for path, file in files.items() for function in file.functions}
