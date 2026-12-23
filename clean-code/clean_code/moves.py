"""Pairs functions that moved to another file: a head function new to its file continues a base function gone from its own.

An identical function of the same name is a move wherever it lands. An edited one needs a name that identifies it and
mostly the same words in the same order. When the comparison would be too large the function counts as new.
"""

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from difflib import SequenceMatcher

from .lexing import Language, language_of
from .tokens import Function

MINIMUM_SHARED_WORDS = 0.8
MAXIMUM_SAME_NAME_COMPARISONS = 2_500
MAXIMUM_WORD_COMPARISONS = 1_000_000
UNIDENTIFYING_NAMES = frozenset({"<anonymous>", "constructor"})
WORD = re.compile(r"\w+")


@dataclass(frozen=True)
class LocatedFunction:
    """A function and the file it is in. A base file the PR renamed goes by its head path."""

    path: str
    function: Function

    @property
    def language_and_name(self) -> tuple[Language | None, str]:
        return language_of(self.path), self.function.name


Pairs = dict[LocatedFunction, LocatedFunction]
Texts = dict[LocatedFunction, str]


def pair_identical_moves(head_texts: Texts, base_texts: Texts) -> Pairs:
    departed: dict[tuple, list[LocatedFunction]] = {}
    for base, text in base_texts.items():
        departed.setdefault((base.language_and_name, text), []).append(base)
    pairs: Pairs = {}
    for head, text in head_texts.items():
        same = departed.get((head.language_and_name, text), [])
        match = next((base for base in same if base.path != head.path), None)
        if match is not None:
            same.remove(match)
            pairs[head] = match
    return pairs


def pair_edited_moves(head_texts: Texts, base_texts: Texts) -> Pairs:
    pairs: Pairs = {}
    taken: set[LocatedFunction] = set()
    for _, head, base in sorted(_similar_moves(head_texts, base_texts), key=lambda entry: entry[0], reverse=True):
        if head not in pairs and base not in taken:
            pairs[head] = base
            taken.add(base)
    return pairs


def _similar_moves(head_texts: Texts, base_texts: Texts) -> Iterator[tuple[float, LocatedFunction, LocatedFunction]]:
    heads, bases = _by_name(head_texts), _by_name(base_texts)
    for key in heads.keys() & bases.keys():
        if len(heads[key]) * len(bases[key]) > MAXIMUM_SAME_NAME_COMPARISONS:
            continue
        for head in heads[key]:
            for base in bases[key]:
                share = shared_words(head_texts[head], base_texts[base]) if head.path != base.path else 0.0
                if share >= MINIMUM_SHARED_WORDS:
                    yield share, head, base


def _by_name(texts: Texts) -> dict[tuple, list[LocatedFunction]]:
    named: dict[tuple, list[LocatedFunction]] = {}
    for located in texts:
        if located.function.name not in UNIDENTIFYING_NAMES:
            named.setdefault(located.language_and_name, []).append(located)
    return named


def shared_words(head_text: str, base_text: str) -> float:
    """The share of both texts' words that sit in lines, or parts of changed lines, found in the same order in both."""
    head_words, base_words = WORD.findall(head_text), WORD.findall(base_text)
    total = len(head_words) + len(base_words)
    if not total or 2 * (Counter(head_words) & Counter(base_words)).total() / total < MINIMUM_SHARED_WORDS:
        return 0.0
    head_lines, base_lines = head_text.split("\n"), base_text.split("\n")
    shared = 0
    for tag, head_from, head_to, base_from, base_to in SequenceMatcher(None, head_lines, base_lines, autojunk=False).get_opcodes():
        changed_head = WORD.findall("\n".join(head_lines[head_from:head_to]))
        shared += len(changed_head) if tag == "equal" else _words_in_order(changed_head, WORD.findall("\n".join(base_lines[base_from:base_to])))
    return 2 * shared / total


def _words_in_order(head_words: list[str], base_words: list[str]) -> int:
    if len(head_words) * len(base_words) > MAXIMUM_WORD_COMPARISONS:
        return 0
    return sum(block.size for block in SequenceMatcher(None, head_words, base_words, autojunk=False).get_matching_blocks())
