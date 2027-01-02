"""How ``str.replace`` finds and writes: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path
import random

import pytest

from pcc.proof import extract_text_replace, text_replace_source
from pcc.proof.session import CheckError, Session
from pcc.proof.text_replace import both_there, walk
from pcc.proof.text_replace_source import count, first, pieces, seek
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(text_replace_source.__file__).parent

#: The theorems as they are to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.lists import append, length
from pcc.proof.prelude import And, Both, Eq, Refl, monus
from pcc.proof.runtime import Bool, Fn, Nat, nonneg, rewrite, suc
from pcc.proof.text_replace import as_byte_by_byte, both_there, found_first, its_size, left_behind, never_turned_away, one_round_less, second_pass, walk
from pcc.proof.text_replace_source import copy, count, first, pieces, seek, turned_away


def the_pieces_are_the_walk(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, size: Nat, whole: Eq[size <= size, True]) -> Eq[
        walk(text, new, hit, w, size, left, 0, size), pieces(text, new, hit, w, left, 0, size)]:
    return as_byte_by_byte(text, new, hit, w, size, left, 0, size, whole)


def the_walk_takes_a_match(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, fuel: Nat, left: Nat, at: Nat, size: Nat,
                           fits: Eq[suc(w) <= suc(size), True], here: Eq[hit(at), True]) -> Eq[
        walk(text, new, hit, w, suc(fuel), suc(left), at, suc(size)), append(new, walk(text, new, hit, w, fuel, left, at + suc(w), monus(suc(size), suc(w))))]:
    return rewrite(fits, rewrite(here, Refl()))


def the_walk_keeps_a_byte(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, fuel: Nat, left: Nat, at: Nat, size: Nat,
                          other: Eq[hit(at), False], fits: Eq[suc(w) <= suc(size), True]) -> Eq[
        walk(text, new, hit, w, suc(fuel), suc(left), at, suc(size)), [text(at), *walk(text, new, hit, w, fuel, suc(left), at + 1, size)]]:
    return rewrite(fits, rewrite(other, Refl()))


def as_many_as_were_counted(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat) -> Eq[
        pieces(text, new, hit, w, count(hit, w, left, at, size), at, size), pieces(text, new, hit, w, left, at, size)]:
    return second_pass(text, new, hit, w, left, at, size)


def they_fill_the_size(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat) -> Eq[
        length(pieces(text, new, hit, w, left, at, size)) + count(hit, w, left, at, size) * suc(w), size + count(hit, w, left, at, size) * length(new)]:
    return its_size(text, new, hit, w, left, at, size)


def no_limit(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat, enough: Eq[size <= left, True]) -> Eq[
        pieces(text, new, hit, w, suc(left), at, size), pieces(text, new, hit, w, left, at, size)]:
    return one_round_less(text, new, hit, w, left, at, size, enough)


def the_first_place(letter: Fn[Nat, Bool], rest: Fn[Nat, Bool], at: Nat, places: Nat, whole: Eq[places <= places, True]) -> Eq[
        seek(letter, rest, places, at, places), first(both_there(letter, rest), at, places)]:
    return found_first(letter, rest, places, at, places, whole)


def every_search_has_good_bounds(size: Nat, w: Nat, k: Nat, yes: Eq[k < monus(size, w), True]) -> And[
        Eq[turned_away(0, nonneg(size), nonneg(suc(w)), 1), False], Eq[nonneg(size) - nonneg(k + suc(w)), nonneg(monus(size, k + suc(w)))]]:
    return Both(never_turned_away(size, w), left_behind(size, w, k, yes))
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "text_replace_source.py").read_text("utf-8") == extract_text_replace.translate(), (
        "run python -m pcc.proof.extract_text_replace > pcc/proof/text_replace_source.py and repair the proof"
    )


def test_the_theorems_say_that_replace_is_the_walk():
    Session()._check_source("<claim>", "claim", CLAIM)


def test_the_walk_is_that_of_the_language():
    chance = random.Random(5)
    for _ in range(600):
        text = "".join(chance.choice("ab") for _ in range(chance.randrange(12)))
        old = "".join(chance.choice("ab") for _ in range(chance.randrange(1, 4)))
        new = "".join(chance.choice("xy") for _ in range(chance.randrange(4)))
        left = chance.choice([0, 1, 2, len(text)])
        codes, w = [ord(c) for c in text], len(old) - 1

        def byte(at):
            return codes[at]

        def hit(at):
            return text.startswith(old, at)

        wanted = [ord(c) for c in text.replace(old, new, left)]
        news = [ord(c) for c in new]
        assert walk(byte, news, hit, w, len(text), left, 0, len(text)) == wanted
        assert pieces(byte, news, hit, w, count(hit, w, left, 0, len(text)), 0, len(text)) == wanted
        places = max(len(text) - w, 0)

        def letter(at):
            return text[at] == old[0]

        assert seek(letter, hit, places, 0, places) == first(both_there(letter, hit), 0, places) == (text.find(old) if old in text else places)


@pytest.mark.parametrize(("old", "new"), [
    ("monus(size, first(hit, at, monus(size, w)) + suc(w)))))\n            return copy", "monus(size, first(hit, at, monus(size, w)) + w))))\n            return copy"),
    ("if first(hit, at, monus(size, w)) < monus(size, w):\n                return append", "if first(hit, at, size) < monus(size, w):\n                return append"),
    ("suc(at + first(letter, at, places)), monus", "suc(suc(at + first(letter, at, places))), monus"),
    ("start < 0 or start > size", "start < 0 or start >= size"),
])
def test_other_loops_are_not_proved(old, new):
    source = (PROOF / "text_replace_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<text_replace_source>", "pcc.proof.text_replace_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "text_replace.py"), "pcc.proof.text_replace", (PROOF / "text_replace.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("        write = write + found + new_len\n", "        write = write + found\n"),
    ("pcc_memchr(ptr_add(hay, at), first, last - at + 1)", "pcc_memchr(ptr_add(hay, at), first, last - at)"),
    ("return _find(hay, n, part, m, 0, 1)", "return _find(hay, n, part, m, 0, 2)"),
    ("if start < 0 or start > size or width < 0 or (step != 1 and step != 2):", "if start < 0 or start > size or width < 0 or step != 2:"),
])
def test_another_runtime_is_not_read(tmp_path, old, new):
    changed = 0
    for name in (extract_text_replace.SOURCE, extract_text_replace.SEARCH):
        text = (Path(RUNTIME) / name).read_text("utf-8")
        changed += text.count(old)
        (tmp_path / name).write_text(text.replace(old, new), "utf-8")
    assert changed == 1
    with pytest.raises(Unsupported):
        extract_text_replace.translate(tmp_path)
