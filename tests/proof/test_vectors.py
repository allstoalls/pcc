"""Run and check the length-indexed prelude, including rejected programs."""

import pytest

from pcc.proof.session import CheckError, Session


def test_constructor_family_base_is_executable():
    from pcc.proof.runtime import Data, Nat, suc

    class Slots[n: Nat](Data):
        pass

    class More[n: Nat](Slots[suc(n)]):
        pass

    assert issubclass(More, Slots)
    assert suc(1 << 80) == (1 << 80) + 1
    with pytest.raises(TypeError):
        suc("not a natural")


def test_lookup_and_update_are_total_at_every_in_range_index():
    from pcc.proof.vectors import FZero, FSucc, VNil, VCons, lookup, update

    tokens = [object() for _ in range(8)]
    values = VNil()
    for token in reversed(tokens):
        values = VCons(token, values)
    i = FZero()
    for position, token in enumerate(tokens):
        assert lookup(values, i) is token
        replacement = object()
        result = update(values, i, replacement)
        j = FZero()
        for index, old in enumerate(tokens):
            assert lookup(result, j) is (replacement if position == index else old)
            assert lookup(values, j) is old
            j = FSucc(j)
        i = FSucc(i)


PRELUDE = """from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat
from pcc.proof.vectors import Fin, FZero, FSucc, Vec, VNil, VCons, lookup, update, read_after_update
"""


def test_kernel_checks_a_generic_update_and_a_concrete_read():
    Session().check_source("sample", PRELUDE + """
def second() -> Eq[lookup(VCons(12, VCons(31, VNil())), FSucc(FZero())), 31]:
    return Refl()

def set_second() -> Eq[lookup(update(VCons(1, VCons(2, VNil())), FSucc(FZero()), 3), FSucc(FZero())), 3]:
    return read_after_update(VCons(1, VCons(2, VNil())), FSucc(FZero()), 3)
""")


@pytest.mark.parametrize("body", (
    "def absent() -> Fin[0]:\n    return FZero()",
    "def past_end() -> Nat:\n    return lookup(VCons(1, VNil()), FSucc(FZero()))",
    "def wrong_type() -> Vec[Nat, 1]:\n    return update(VCons(1, VNil()), FZero(), False)",
    "def stale() -> Eq[lookup(update(VCons(1, VNil()), FZero(), 2), FZero()), 1]:\n    return Refl()",
))
def test_invalid_slot_access_is_rejected(body):
    with pytest.raises(CheckError) as caught:
        Session().check_source("invalid", PRELUDE + "\n" + body + "\n")
    assert caught.value.path == "<source>" and caught.value.line > 4


def test_candidate_decision_must_read_the_updated_root_bitmap():
    from pathlib import Path
    from pcc.proof import root_slots
    from pcc.proof.prelude import Refl
    from pcc.proof.vectors import FZero, FSucc, VNil, VCons

    source = Path(root_slots.__file__).read_text(encoding="utf-8")
    Session().check_source("registered", source)
    roots = VCons(False, VCons(False, VNil()))
    assert root_slots.keep_published(roots, FSucc(FZero()), True, 1, 1, False, False) == Refl()
    old = source.replace("lookup(update(roots, slot, True), slot)", "lookup(roots, slot)")
    with pytest.raises(CheckError) as rejected:
        Session().check_source("stale", old)
    assert rejected.value.line >= source.count("\n", 0, source.index("return current_root(")) + 1
