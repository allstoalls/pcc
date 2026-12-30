"""Project the default lookup of attr_load onto a presence test.

The privately owned managed marker has its own identity. No Python value holds
that identity. This includes false values and the ordinary None object.
Lookup errors take the existing exception path and do not supply a value.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.lists import same, same_true
from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Bool, Fn, Nat, rewrite


def probe(answer: Nat, default: Nat) -> Bool:
    if answer == default:
        return False
    return True


def present(value: Nat, marker: Nat, distinct: Eq[value == marker, False]) -> Eq[
    probe(value, marker), True
]:
    return rewrite(distinct, Refl())


def absent(marker: Nat) -> Eq[probe(marker, marker), False]:
    return rewrite(nat_eq_refl(marker), Refl())


def field_read(lookup: Fn[list[Nat], Nat], field: list[Nat], text: list[Nat], match_name: Bool) -> Nat:
    if match_name:
        return lookup(field)
    return lookup(text)


def same_probe(lookup: Fn[list[Nat], Nat], field: list[Nat], text: list[Nat],
               match_name: Bool, checked: Eq[same(field, text), match_name]) -> Eq[
    field_read(lookup, field, text, match_name), lookup(text)
]:
    match match_name:
        case True:
            return cong(lookup, same_true(field, text, checked))
        case False:
            return Refl()
