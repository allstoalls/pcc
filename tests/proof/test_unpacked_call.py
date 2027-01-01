"""A call with unpacked operands gives what Python gives: the theorems, and both sources against the model."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_unpacked_call as extract
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent

#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.lists import append, length, reversed_onto
from pcc.proof.prelude import Eq, Inl, Inr, Or, Refl
from pcc.proof.runtime import Bool, Fn, Nat
from pcc.proof.unpacked_call import (
    AtOnce, Ended, Evaluates, Part, Sound, compiled, every_owner_goes_back, every_value_in_order, given, held_by, held_has_room,
    left_in_its_slot, named, places_of, python, reads, same_as_python, the_only_one_waits, unpacked,
)
from pcc.proof.unpacked_call_source import (
    Changing, Fixed, Here, Item, Keyword, Mapping, Named, Operand, Place, Single, There, counted, made_in_place, released,
    values_at_most, words_held,
)


def the_callable_finds(operands: list[Operand], keywords: list[Keyword]) -> Eq[
        reads(held_by(operands, keywords), places_of(operands, keywords)), append(given(operands), named(keywords))]:
    return every_value_in_order(operands, keywords)


def the_owners(count: Nat) -> Eq[reversed_onto(released(count), []), counted(0, count)]:
    return every_owner_goes_back(count)


def the_frame(operands: list[Operand], keywords: list[Keyword], few: Eq[length(append(given(operands), named(keywords))) <= values_at_most(), True]) -> Eq[
        length(held_by(operands, keywords)) <= words_held(), True]:
    return held_has_room(operands, keywords, few)


def the_order(parts: list[Part], sound: Sound[parts], world: Nat) -> Eq[unpacked(parts, compiled(parts, world)), python(parts, world)]:
    return same_as_python(parts, sound, world)


def the_rule(star: Bool, several: Bool, constant: Bool, quiet: Bool, left: Eq[made_in_place(star, several, constant, quiet), False]) -> Or[
        Or[Eq[star, False], Eq[several, False]], Or[Eq[constant, True], Eq[quiet, True]]]:
    return left_in_its_slot(star, several, constant, quiet, left)


def the_last(star: Bool, constant: Bool, quiet: Bool) -> Eq[made_in_place(star, False, constant, quiet), False]:
    return the_only_one_waits(star, constant, quiet)


def one_of_each() -> Eq[
    places_of([Single(4), Fixed([5, 6]), Changing([7, 8])], [Named(1, 9), Mapping([Item(2, 10)])]),
    [There(4), There(5), There(6), Here(0), Here(1), There(9), Here(2)],
]:
    return Refl()
'''


def checked_with(source):
    session = Session()
    session._check_source("<unpacked_call_source>", "pcc.proof.unpacked_call_source", source)
    session._check_source(str(PROOF / "unpacked_call.py"), "pcc.proof.unpacked_call", (PROOF / "unpacked_call.py").read_text("utf-8"))


def altered(path, function, old, new):
    text = path.read_text("utf-8")
    start = text.index(f"def {function}(")
    end = text.find("\n\n", text.index('"""', start + 1) if function.startswith("_emit") else start)
    while 0 <= end and not text[end:].lstrip("\n").startswith(("def ", "@", "class ", "    def ", "#")):
        end = text.find("\n\n", end + 2)
    body = text[start:end if end > 0 else len(text)]
    assert body.count(old) == 1, (body.count(old), old)
    return text[:start] + body.replace(old, new) + text[start + len(body):]


def test_the_translation_is_that_of_both_sources():
    assert (PROOF / "unpacked_call_source.py").read_text("utf-8") == extract.translate(), (
        "run python -m pcc.proof.extract_unpacked_call > pcc/proof/unpacked_call_source.py and repair the proof"
    )


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)
    confirm_natively(str(PROOF / "unpacked_call.py"))


@pytest.mark.parametrize(("function", "old", "new"), [
    # A value or a name in the word of another one.
    ("_unpacked_flat", "owners = owners + size", "owners = owners + 1"),
    ("_unpacked_flat", "owners = owners + 2", "owners = owners + 1"),
    ("_unpacked_flat", "store_ptr(first, 0, load_ptr(entry, DICTENTRY_VALUE_OFFSET))\n                    store_ptr(first, C_POINTER_SIZE, name)",
     "store_ptr(first, C_POINTER_SIZE, load_ptr(entry, DICTENTRY_VALUE_OFFSET))\n                    store_ptr(first, 0, name)"),
    ("_unpacked_flat", "taken = taken + 1", "taken = taken + 2"),
    # An owner too few, or for words that have none.
    ("_unpacked_flat", "            py_incref(value)\n        index = index + 1", "            py_incref(value)\n        index = index + 2"),
    ("_unpacked_release", "ptr_add(held, count * C_POINTER_SIZE)", "ptr_add(held, (count + 1) * C_POINTER_SIZE)"),
])
def test_another_runtime_has_no_proof(monkeypatch, function, old, new):
    text = altered(extract.RUNTIME, function, old, new)
    terms, locks = extract.project(text)
    # Only the terms of the model changed, except where a word is swapped with another.
    monkeypatch.setattr(extract, "LOCKS", locks)
    source = extract.translate(text)
    if "C_POINTER_SIZE, name)" in old:
        assert "[Here(owners + 1), *entry_places" in source and "[name, value, *entry_held" in source
        source = source.replace("[name, value, *entry_held", "[value, name, *entry_held")
    with pytest.raises(CheckError):
        checked_with(source)


@pytest.mark.parametrize(("function", "old", "new"), [
    # A list that another thread can change is read without a lock.
    ("_unpacked_flat", "elif ptr_is_null(items) == 0 and pcc_gc_counts_alone() != 0:", "elif ptr_is_null(items) == 0:"),
    ("_unpacked_flat", "                if given + size <= _UNPACKED_VALUES:\n", "                if given <= _UNPACKED_VALUES:\n"),
    ("_unpacked_flat", "        if is_tagged_int(value) == 0:\n            py_incref(value)\n", ""),
    ("_unpacked_flat", "if _unpacked_is_named(names, others, name) != 0:", "if _unpacked_is_named(names, 0, name) != 0:"),
    ("_unpacked_flat", "    _unpacked_release(held, owners, ptr_add(held, _UNPACKED_HELD * C_POINTER_SIZE), status)\n", ""),
    ("_unpacked_mapping", "    if pcc_gc_counts_alone() == 0:\n        return null()\n", ""),
    ("_unpacked_mapping", "and _type_of(key) != PY_TYPE_STR", "and is_tagged_int(key) != 0"),
    # The keywords after the items of the only positional operand.
    ("_unpacked_built", "sole: int = 1 if count == 1 and stars == 1 else 0", "sole: int = 0"),
    ("_unpacked_built", "status = py_call_validate_kwargs(load_ptr(keywords, 0))", "status = 0"),
    ("_unpacked_build_args", "elif py_call_require_star_iterable(value) == 0:", "else:"),
    ("py_call_hold_star", "                pcc_gc_store_root(slot, made)\n", ""),
    ("_unpacked_with_class", "    store_ptr(result_slot, 0, null())\n", ""),
])
def test_another_way_through_the_runtime_is_refused(function, old, new):
    with pytest.raises(extract.Unsupported):
        extract.translate(altered(extract.RUNTIME, function, old, new))


def test_a_frame_without_room_has_no_proof():
    text = extract.RUNTIME.read_text("utf-8")
    for old, new in (("_UNPACKED_HELD = 16", "_UNPACKED_HELD = 8"), ("_UNPACKED_HELD_WORDS = 17", "_UNPACKED_HELD_WORDS = 9"),
                     ('"pcc_unpacked_held_map", 17', '"pcc_unpacked_held_map", 9')):
        assert text.count(old) == 1
        text = text.replace(old, new)
    with pytest.raises(CheckError):
        checked_with(extract.translate(text))


@pytest.mark.parametrize(("old", "new", "refused"), [
    ("and not isinstance(operand, (StrLit, BytesLit))\n                    and not all(", "and isinstance(operand, (StrLit, BytesLit))\n                    and not all(", True),
    ("and not all(_operand_is_quiet(self, value) for value in later))", "and not any(_operand_is_quiet(self, value) for value in later))", True),
    ("hold = (star and len(positional) > 1 and", "hold = (star and", False),
    ("later = tuple(operands[index + 1:])", "later = tuple(operands[index + 2:])", True),
    ("for _, value in keywords[index + 1:]):", "for _, value in keywords[index + 2:]):", True),
    ("            if named and merges:\n                break\n", "", True),
    ("                self._emit_hold_star(source, operand.span, label)\n", "", True),
])
def test_another_rule_of_the_compiler_does_not_check(old, new, refused):
    text = altered(extract.COMPILER, "_emit_slot_call_unpacked", old, new)
    if refused:
        with pytest.raises(extract.Unsupported):
            extract.translate(compiler=text)
        return
    with pytest.raises(CheckError):
        checked_with(extract.translate(compiler=text))


def test_an_operand_that_runs_something_is_not_quiet():
    text = altered(extract.COMPILER, "_operand_is_quiet", "expr.ident in host.env and is_bound_here(host, expr)", "expr.ident in host.env")
    with pytest.raises(extract.Unsupported):
        extract.translate(compiler=text)
