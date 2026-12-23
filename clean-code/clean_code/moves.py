"""Pairs functions that moved to another file: a head function new to its file continues a base function gone from its own.

An identical function of the same name is a move wherever it lands; its access modifiers may change. An edited one
needs a name that identifies it, enough words to recognise it by, and mostly the same phrases.
"""

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from itertools import product

from .lexing import Language, language_of
from .tokens import Function

MINIMUM_SHARED_PHRASES = 0.7
MINIMUM_SHARED_PHRASES_OF_A_RENAME = 0.9
MINIMUM_WORDS = 30
MAXIMUM_COMPARISONS = 20_000
UNIDENTIFYING_NAMES = frozenset({"<anonymous>", "constructor"})
WORD = re.compile(r"\w+")
ACCESS_MODIFIER = re.compile(r"\b(?:export|internal|private|protected|public)\s+")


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


def renamed_in_place(in_place: Pairs, head_texts: Texts, base_texts: Texts) -> Pairs:
    """The pairs whose function stayed: untouched, or with a new name that no base function in question had."""
    base_names = {base.function.name for base in base_texts}
    renamed: Pairs = {}
    for head, base in in_place.items():
        if head not in head_texts or base not in base_texts:
            continue
        share = _shared(_phrases(head_texts[head]), _phrases(base_texts[base]))
        is_new_name = head.function.name not in base_names
        if head_texts[head] == base_texts[base] or (is_new_name and share >= MINIMUM_SHARED_PHRASES_OF_A_RENAME):
            renamed[head] = base
    return renamed


def pair_moves(head_texts: Texts, base_texts: Texts) -> Pairs:
    identical = _pair_identical(head_texts, base_texts)
    taken = set(identical.values())
    arrived = {head: text for head, text in head_texts.items() if head not in identical}
    departed = {base: text for base, text in base_texts.items() if base not in taken}
    return identical | _pair_edited(arrived, departed)


def _pair_identical(head_texts: Texts, base_texts: Texts) -> Pairs:
    departed: dict[tuple, list[LocatedFunction]] = {}
    for base, text in base_texts.items():
        departed.setdefault((base.language_and_name, ACCESS_MODIFIER.sub("", text)), []).append(base)
    pairs: Pairs = {}
    for head, text in head_texts.items():
        same = departed.get((head.language_and_name, ACCESS_MODIFIER.sub("", text)), [])
        match = next((base for base in same if base.path != head.path), None)
        if match is not None:
            same.remove(match)
            pairs[head] = match
    return pairs


def _pair_edited(head_texts: Texts, base_texts: Texts) -> Pairs:
    pairs: Pairs = {}
    taken: set[LocatedFunction] = set()
    for _, head, base in sorted(_similar_moves(head_texts, base_texts), key=lambda entry: entry[0], reverse=True):
        if head not in pairs and base not in taken:
            pairs[head] = base
            taken.add(base)
    return pairs


def _similar_moves(head_texts: Texts, base_texts: Texts) -> Iterator[tuple[float, LocatedFunction, LocatedFunction]]:
    head_phrases, base_phrases = _phrases_of_each(head_texts), _phrases_of_each(base_texts)
    for head, base in _same_name_in_two_files(list(head_phrases), list(base_phrases)):
        share = _shared(head_phrases[head], base_phrases[base])
        if share >= MINIMUM_SHARED_PHRASES:
            yield share, head, base


def _same_name_in_two_files(heads: list[LocatedFunction], bases: list[LocatedFunction]) -> Iterator[tuple[LocatedFunction, LocatedFunction]]:
    """Rarest names first. Names left over at the comparison limit are not compared, so their functions count as new."""
    named_heads, named_bases = _by_name(heads), _by_name(bases)
    remaining = MAXIMUM_COMPARISONS
    for name in sorted(named_heads.keys() & named_bases.keys(), key=lambda name: len(named_heads[name]) * len(named_bases[name])):
        remaining -= len(named_heads[name]) * len(named_bases[name])
        if remaining < 0:
            return
        yield from ((head, base) for head, base in product(named_heads[name], named_bases[name]) if head.path != base.path)


def _by_name(functions: list[LocatedFunction]) -> dict[tuple, list[LocatedFunction]]:
    named: dict[tuple, list[LocatedFunction]] = {}
    for located in functions:
        named.setdefault(located.language_and_name, []).append(located)
    return named


def _phrases_of_each(texts: Texts) -> dict[LocatedFunction, Counter]:
    """Every run of three words of each function that an edited copy could be recognised by."""
    return {located: _phrases(text) for located, text in texts.items()
            if located.function.name not in UNIDENTIFYING_NAMES and len(WORD.findall(text)) >= MINIMUM_WORDS}


def _phrases(text: str) -> Counter:
    words = WORD.findall(text)
    return Counter(zip(words, words[1:], words[2:]))


def _shared(head_phrases: Counter, base_phrases: Counter) -> float:
    total = head_phrases.total() + base_phrases.total()
    return 2 * (head_phrases & base_phrases).total() / total if total else 0.0
