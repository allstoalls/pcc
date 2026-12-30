"""Resolve the owner once for a fresh wrapper of an ordinary bound method.

Fields describe the ordered default assignment and dictionary update
operations. An observation represents the result of a read, including a
missing member or an error. Identical ordered observations let the shared
copy loop stop at the same error. Zero denotes the final __wrapped__ write.
Only stock methods forwarding all of these fields to one stable function
are in the domain. No assumption about equality of the two identities.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Fn, Nat, rewrite


def per_field(method: Nat, fields: list[Nat], owner: Fn[Nat, Nat],
              read: Fn[Nat, Nat, Nat]) -> list[tuple[Nat, Nat]]:
    match fields:
        case []:
            return [(0, method)]
        case [field, *tail]:
            value = read(owner(method))(field)
            return [(field, value), *per_field(method, tail, owner, read)]


def resolved(method: Nat, source: Nat, fields: list[Nat],
             read: Fn[Nat, Nat, Nat]) -> list[tuple[Nat, Nat]]:
    match fields:
        case []:
            return [(0, method)]
        case [field, *tail]:
            value = read(source)(field)
            return [(field, value), *resolved(method, source, tail, read)]


def same_observations(method: Nat, fields: list[Nat], owner: Fn[Nat, Nat],
                      read: Fn[Nat, Nat, Nat]) -> Eq[
    resolved(method, owner(method), fields, read), per_field(method, fields, owner, read)
]:
    match fields:
        case []:
            return Refl()
        case [field, *tail]:
            return rewrite(same_observations(method, tail, owner, read), Refl())
