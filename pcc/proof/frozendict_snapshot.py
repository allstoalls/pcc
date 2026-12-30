"""An ordered shallow snapshot with a fresh backing owner.

Each row is the ID of a key/value pair, not just the hash of a key.
The update operation sees a fresh empty table and the same ordered
contents as the constructor. The two methods share the update kernel.
"""
from __future__ import annotations

from pcc.proof.lists import append
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat, rewrite


def visible(owner: Nat, rows: list[Nat]) -> list[Nat]:
    return [owner, 0, *rows]


def choose(builtin: Bool, exact: Bool, no_keywords: Bool, owner: Nat,
           rows: list[Nat], protocol: list[Nat]) -> list[Nat]:
    if builtin and exact and no_keywords:
        return visible(owner, rows)
    return protocol


def preserve_snapshot(owner: Nat, rows: list[Nat], protocol: list[Nat]) -> Eq[
    choose(True, True, True, owner, rows, protocol), visible(owner, append([], rows))
]:
    return Refl()


def store(source: Nat, copy: Nat, rows: list[Nat], changed: list[Nat]) -> list[Nat]:
    if source == copy:
        return changed
    return rows


def source_write(source: Nat, copy: Nat, rows: list[Nat], changed: list[Nat],
                 separate: Eq[source == copy, False]) -> Eq[
    visible(copy, store(source, copy, rows, changed)), visible(copy, rows)
]:
    return rewrite(separate, Refl())


def subclass(exact: Bool, private: Nat, rows: list[Nat], original: list[Nat]) -> Eq[
    choose(False, exact, True, private, rows, original), original
]:
    return Refl()


def mapping(private: Nat, rows: list[Nat], original: list[Nat]) -> Eq[
    choose(True, False, True, private, rows, original), original
]:
    return Refl()


def keywords(private: Nat, rows: list[Nat], original: list[Nat]) -> Eq[
    choose(True, True, False, private, rows, original), original
]:
    return Refl()
