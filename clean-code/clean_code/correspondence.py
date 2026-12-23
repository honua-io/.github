"""Pairs each head function with at most one base function, and each base function with at most one head function.

In order: shared unchanged lines that each function owns directly (not through a nested function), then a unique
same name, then similar text. Across files, a head function with no counterpart in its own file continues a base
function that left its file when both have the same name and similar text. A head function left unpaired is new; of a
function split in two, only one half continues it.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher

from .git import FileChange
from .lexing import Language, language_of
from .tokens import Function

MINIMUM_SIMILARITY = 0.75
WORD_OR_SYMBOL = re.compile(r"\w+|[^\w\s]")


@dataclass(frozen=True)
class LocatedFunction:
    """A function and the file it is in. A base file the PR renamed goes by its head path."""

    path: str
    function: Function

    @property
    def language_and_name(self) -> tuple[Language | None, str]:
        return language_of(self.path), self.function.name


Pairs = dict[LocatedFunction, LocatedFunction]


@dataclass(frozen=True)
class FileFunctions:
    functions: list[Function]
    lines: list[str]

    def owned_lines(self, function: Function) -> set[int]:
        """The function's lines that no function nested inside it claims."""
        nested = [other for other in self.functions if other != function and function.start <= other.start
                  and other.end <= function.end and (other.start, other.end) != (function.start, function.end)]
        claimed = {line for other in nested for line in range(other.start, other.end + 1)}
        return set(range(function.start, function.end + 1)) - claimed

    def text(self, function: Function) -> str:
        return "\n".join(line.strip() for line in self.lines[function.start - 1:function.end])


def pair_functions(change: FileChange, head: FileFunctions, base: FileFunctions) -> dict[Function, Function]:
    pairs: dict[Function, Function] = {}
    _assign(pairs, _unchanged_line_scores(change, head, base))
    _assign(pairs, _unique_name_scores(head, base, pairs))
    _assign(pairs, _similarity_scores(head, base, pairs))
    return pairs


def pair_moved_functions(in_file: Pairs, head_texts: dict[LocatedFunction, str], base_texts: dict[LocatedFunction, str]) -> Pairs:
    """The in-file pairs, plus head functions new to their file paired with base functions gone from theirs.

    An identical same-name copy elsewhere outranks an in-file counterpart of another name, which then counts as new.
    """
    arrived = {head: text for head, text in head_texts.items() if head not in in_file}
    kept = {base for head, base in in_file.items() if head.function.name == base.function.name}
    moved: Pairs = {}
    _assign(moved, _same_name_scores(arrived, _without(base_texts, kept), _identity))
    in_place = {head: base for head, base in in_file.items() if base not in set(moved.values())}
    departed = _without(base_texts, {*in_file.values(), *moved.values()})
    _assign(moved, _same_name_scores(_without(arrived, set(moved)), departed, _word_similarity))
    return in_place | moved


def _without(texts: dict[LocatedFunction, str], excluded: set[LocatedFunction]) -> dict[LocatedFunction, str]:
    return {located: text for located, text in texts.items() if located not in excluded}


def _same_name_scores(head_texts: dict[LocatedFunction, str], base_texts: dict[LocatedFunction, str],
                      similarity: Callable[[str, str], float]):
    bases: dict[tuple[Language | None, str], list[LocatedFunction]] = {}
    for base in base_texts:
        bases.setdefault(base.language_and_name, []).append(base)
    for head, head_text in head_texts.items():
        for base in bases.get(head.language_and_name, []):
            score = similarity(head_text, base_texts[base])
            if score >= MINIMUM_SIMILARITY:
                yield score, head, base


def _identity(head_text: str, base_text: str) -> float:
    return float(head_text == base_text)


def _word_similarity(head_text: str, base_text: str) -> float:
    matcher = SequenceMatcher(None, WORD_OR_SYMBOL.findall(head_text), WORD_OR_SYMBOL.findall(base_text), autojunk=False)
    return matcher.ratio() if matcher.quick_ratio() >= MINIMUM_SIMILARITY else 0.0


def _assign(pairs: dict, scored: Iterator[tuple]) -> None:
    """Greedy one-to-one assignment, best score first, skipping functions already paired."""
    taken = set(pairs.values())
    for _, head_function, base_function in sorted(scored, key=lambda entry: entry[0], reverse=True):
        if head_function not in pairs and base_function not in taken:
            pairs[head_function] = base_function
            taken.add(base_function)


def _unchanged_line_scores(change: FileChange, head: FileFunctions, base: FileFunctions):
    base_owned = {function: base.owned_lines(function) for function in base.functions}
    for head_function in head.functions:
        images = {change.line_map.base_line(line) for line in head.owned_lines(head_function)} - {None}
        for base_function, owned in base_owned.items():
            if shared := len(images & owned):
                yield shared, head_function, base_function


def _unique_name_scores(head: FileFunctions, base: FileFunctions, pairs: dict[Function, Function]):
    free_base = [function for function in base.functions if function not in set(pairs.values())]
    for head_function in head.functions:
        same_name = [function for function in free_base if function.name == head_function.name]
        if head_function not in pairs and len(same_name) == 1:
            yield 1.0, head_function, same_name[0]


def _similarity_scores(head: FileFunctions, base: FileFunctions, pairs: dict[Function, Function]):
    free_base = [function for function in base.functions if function not in set(pairs.values())]
    for head_function in (function for function in head.functions if function not in pairs):
        for base_function in free_base:
            ratio = SequenceMatcher(None, head.text(head_function), base.text(base_function)).ratio()
            if ratio >= MINIMUM_SIMILARITY:
                yield ratio, head_function, base_function


def enclosing_function(line: int, functions: list[Function]) -> Function | None:
    containing = [function for function in functions if function.start <= line <= function.end]
    return min(containing, key=lambda function: function.length, default=None)
