"""The table of names below a package has what a scan of all names found.

``_imp._names_below`` goes through the linked names once and adds the last part
of each to the list of its package. A scan for one package kept the last part of
the names that have this package, in their order. ``table_has_the_scan``: both
give the same list, for any names, any package, and any way to tell the package
and the last part of a name. The tests compare that way, ``rpartition`` against
``startswith`` and a slice, for every short name.

A table is a function from the package to its list here, and a package that has
no list is one with the empty list, as ``_below.get(package, ())`` answers.
"""
from __future__ import annotations

from pcc.proof.lists import append, append_assoc, append_nil, kept, mapped
from pcc.proof.prelude import Eq, Refl, sym, trans
from pcc.proof.runtime import Fn, Nat, Type


def put[A: Type](table: Fn[Nat, list[A]], package: Nat, last: A) -> Fn[Nat, list[A]]:
    """``below[package].append(last)``, or the new list."""
    return lambda p: append(table(p), [last]) if package == p else table(p)


def filled[N: Type, A: Type](names: list[N], package: Fn[N, Nat], last: Fn[N, A], table: Fn[Nat, list[A]]) -> Fn[Nat, list[A]]:
    """The table after the loop of ``_names_below``."""
    match names:
        case []:
            return table
        case [name, *rest]:
            return filled(rest, package, last, put(table, package(name), last(name)))


def scanned[N: Type, A: Type](names: list[N], package: Fn[N, Nat], last: Fn[N, A], p: Nat) -> list[A]:
    """The scan of all names for one package."""
    return mapped(kept(names, lambda name: package(name) == p), last)


def goes_on[N: Type, A: Type](
    name: N, rest: list[N], package: Fn[N, Nat], last: Fn[N, A], table: Fn[Nat, list[A]], p: Nat,
) -> Eq[
    append(put(table, package(name), last(name))(p), scanned(rest, package, last, p)),
    append(table(p), scanned([name, *rest], package, last, p)),
]:
    if package(name) == p:
        return append_assoc(table(p), [last(name)], scanned(rest, package, last, p))
    return Refl()


def every_step[N: Type, A: Type](
    names: list[N], package: Fn[N, Nat], last: Fn[N, A], table: Fn[Nat, list[A]], p: Nat,
) -> Eq[filled(names, package, last, table)(p), append(table(p), scanned(names, package, last, p))]:
    match names:
        case []:
            return sym(append_nil(table(p)))
        case [name, *rest]:
            return trans(
                every_step(rest, package, last, put(table, package(name), last(name)), p),
                goes_on(name, rest, package, last, table, p),
            )


def table_has_the_scan[N: Type, A: Type](names: list[N], package: Fn[N, Nat], last: Fn[N, A], p: Nat) -> Eq[
    filled(names, package, last, lambda _: [])(p), scanned(names, package, last, p)
]:
    return every_step(names, package, last, lambda _: [], p)
