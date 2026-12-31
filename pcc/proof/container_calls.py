"""Forward a selected container member to its exact storage (3.3.8).

Only the immutable builtin lookup on the storage can be elided. Its
receiver, the method and the argument objects have already been selected.
The operations below are list.append, list.extend, set.add and set.update.
Their kernels are 1 through 4. List and set clear are 5 and 6. The trace
retains argument identities and order. Its interpreter includes mutations,
iteration, hashing and termination on the first exception.

`initialized` covers the checked one-iterable initializer, and
`rooted_constructor` the call of a class that inherits it. A frozen
receiver, wrong arity or any keyword takes the original call. Selection
of user overrides remains the outer caller's job.
"""

from __future__ import annotations

from pcc.proof.lists import append, append_assoc, append_nil, length, length_append
from pcc.proof.prelude import And, Both, Eq, Refl, absurd, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, linear, rewrite


def bound(is_set: Bool, bulk: Bool, args: list[Nat]) -> list[tuple[Nat, list[Nat]]]:
    if is_set:
        method = 4 if bulk else 3
    else:
        method = 2 if bulk else 1
    return [(method, args)]


def kernel(is_set: Bool, bulk: Bool, args: list[Nat]) -> list[tuple[Nat, list[Nat]]]:
    if is_set and bulk:
        return [(4, args)]
    match args:
        case [value]:
            if is_set:
                return [(3, [value])]
            if bulk:
                return [(2, [value])]
            return [(1, [value])]
        case _:
            return bound(is_set, bulk, args)


def same_call(is_set: Bool, bulk: Bool, args: list[Nat]) -> Eq[
    kernel(is_set, bulk, args), bound(is_set, bulk, args)
]:
    match is_set, bulk:
        case (True, True):
            return Refl()
        case (True, False):
            match args:
                case []:
                    return Refl()
                case [_]:
                    return Refl()
                case [_, _, *_]:
                    return Refl()
        case (False, _):
            match args:
                case []:
                    return Refl()
                case [_]:
                    match bulk:
                        case True:
                            return Refl()
                        case False:
                            return Refl()
                case [_, _, *_]:
                    return Refl()


def initialized(is_set: Bool, value: Nat) -> list[tuple[Nat, list[Nat]]]:
    clear = 6 if is_set else 5
    return [(clear, []), *kernel(is_set, True, [value])]


def same_initialization(is_set: Bool, value: Nat,
                        run: Fn[list[tuple[Nat, list[Nat]]], list[Nat]]) -> Eq[
    run(initialized(is_set, value)),
    run([(6 if is_set else 5, []), *bound(is_set, True, [value])])
]:
    return rewrite(same_call(is_set, True, [value]), Refl())


# Construction starts after argument evaluation. The class was looked at
# before, and inherits both methods of a mutable container. Event 7
# allocates it with an empty container. An empty result means failure. Event 8
# selects the initializer on the new instance. Its decision can depend on
# that instance. Event 9 invokes a replacement with both original
# identities. The subsequent storage events operate on the new container.
#
# The runtime asks again only when some class has changed since it looked,
# and it does not clear the container that nobody has seen. `kept`: a class
# that has not changed still inherits. `quiet`: a selection by itself is not
# observable. `fresh`: neither is a clear of a new container.


def packed_constructor(is_set: Bool, cls: Nat, args: list[Nat], made: list[Nat],
                       inherited: Fn[Nat, Bool]) -> list[tuple[Nat, list[Nat]]]:
    match made:
        case []:
            return [(7, [cls])]
        case [obj, *_]:
            resolve = (8, [obj])
            if inherited(obj):
                clear = 6 if is_set else 5
                return [(7, [cls]), resolve, (clear, []), *bound(is_set, True, args)]
            return [(7, [cls]), resolve, (9, [obj, *args])]


def rooted_constructor(is_set: Bool, cls: Nat, value: Nat, made: list[Nat], changed: Bool,
                       inherited: Fn[Nat, Bool]) -> list[tuple[Nat, list[Nat]]]:
    allocate = (7, [cls])
    match made:
        case []:
            return [allocate]
        case [obj, *_]:
            if inherited(obj) or not changed:
                return [allocate, *kernel(is_set, True, [value])]
            return [allocate, (9, [obj, value])]


def same_constructor(is_set: Bool, cls: Nat, value: Nat, made: list[Nat], changed: Bool,
                     inherited: Fn[Nat, Bool],
                     observe: Fn[list[tuple[Nat, list[Nat]]], list[Nat]],
                     kept: Pi[Nat, lambda obj: Eq[inherited(obj) or changed, True]],
                     quiet: Pi[Nat, lambda obj: Pi[list[tuple[Nat, list[Nat]]], lambda rest: Eq[
                         observe([(7, [cls]), (8, [obj]), *rest]), observe([(7, [cls]), *rest])]]],
                     fresh: Pi[list[tuple[Nat, list[Nat]]], lambda rest: Eq[
                         observe([(7, [cls]), (6 if is_set else 5, []), *rest]), observe([(7, [cls]), *rest])]]) -> Eq[
    observe(packed_constructor(is_set, cls, [value], made, inherited)),
    observe(rooted_constructor(is_set, cls, value, made, changed, inherited))
]:
    match made:
        case []:
            return Refl()
        case [obj, *_]:
            still: Eq[inherited(obj) or changed, True] = kept(obj)
            match inherited(obj), changed:
                case (True, _):
                    called: list[tuple[Nat, list[Nat]]] = bound(is_set, True, [value])
                    return rewrite(same_call(is_set, True, [value]), trans(
                        quiet(obj)([(6 if is_set else 5, []), *called]), fresh(called)))
                case (False, True):
                    return quiet(obj)([(9, [obj, value])])
                case (False, False):
                    return absurd(linear(still))


# The list kernel copies from the finite original span while holding the
# pair of lists. A receiver passed as its own argument uses that span
# even if it overrides iteration. An unrelated source keeps its iterator.


def copy_span(out: list[Nat], original: list[Nat]) -> list[Nat]:
    match original:
        case []:
            return out
        case [item, *later]:
            return copy_span(append(out, [item]), later)


def copy_order(out: list[Nat], original: list[Nat]) -> Eq[
    copy_span(out, original), append(out, original)
]:
    match original:
        case []:
            return sym(append_nil(out))
        case [item, *later]:
            return trans(copy_order(append(out, [item]), later), append_assoc(out, [item], later))


def extend_source(alias: Bool, storage: list[Nat], iteration: list[Nat]) -> list[Nat]:
    if alias:
        return copy_span(storage, storage)
    return append(storage, iteration)


def self_extension(storage: list[Nat], iteration: list[Nat]) -> And[
    Eq[extend_source(True, storage, iteration), append(storage, storage)],
    Eq[length(extend_source(True, storage, iteration)), length(storage) + length(storage)]
]:
    order = copy_order(storage, storage)
    return Both(order, rewrite(order, length_append(storage, storage)))


def other_extension(storage: list[Nat], iteration: list[Nat]) -> Eq[
    extend_source(False, storage, iteration), append(storage, iteration)
]:
    return Refl()
