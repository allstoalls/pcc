"""``gc.freeze()`` and ``gc.unfreeze()`` change who is collected and nothing else.

``nothing_is_left``: after ``gc.freeze()`` no object is tracked, except the task
objects and those of a C extension, and the ones that a stopped thread is
freeing. So no collection gives a node to what was frozen. That keeps more
objects alive and never fewer: the exact verdict is safe for any set of nodes
(``collection.py`` assumes nothing about how the batch was chosen), and a
reference from a frozen object is one from outside to it.

``still_asked`` and ``still_asked_after``: ``gc.is_tracked`` answers the same
before and after either call. ``given_back``: ``gc.unfreeze()`` makes every
frozen object tracked again. ``the_others_stay``: the objects left out keep
their flags. ``freeze_counts`` and ``unfreeze_counts``: what the runtime takes
off the count of tracked objects, or adds to it, is right.

``permanent_generation_source.py`` has the masks and the walk as the runtime has
them. Premises: the world is stopped, no collection has nodes, and the walks
give every object with the asked flags once.
"""
from __future__ import annotations

from pcc.proof.permanent_generation_source import Flags, Marks, frozen, moved, returned, thawed
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Fn, Nat, linear, rewrite


def tracked_of(flags: Flags) -> Bool:
    match flags:
        case Marks(tracked, _, _, _):
            return tracked


def dying_of(flags: Flags) -> Bool:
    match flags:
        case Marks(_, _, _, dying):
            return dying


def is_tracked(flags: Flags) -> Bool:
    """``gc.is_tracked``."""
    match flags:
        case Marks(tracked, permanent, _, _):
            return tracked or permanent


def nothing_is_left(flags: Flags, living: Eq[dying_of(flags), False]) -> Eq[tracked_of(frozen(False, flags)), False]:
    match flags:
        case Marks(tracked, permanent, young, dying):
            match tracked:
                case True:
                    return rewrite(living, Refl())
                case False:
                    return Refl()


def still_asked(apart: Bool, flags: Flags) -> Eq[is_tracked(frozen(apart, flags)), is_tracked(flags)]:
    match flags:
        case Marks(tracked, permanent, young, dying):
            match tracked:
                case True:
                    match dying:
                        case True:
                            return Refl()
                        case False:
                            match apart:
                                case True:
                                    return Refl()
                                case False:
                                    return Refl()
                case False:
                    return Refl()


def still_asked_after(apart: Bool, flags: Flags) -> Eq[is_tracked(thawed(apart, flags)), is_tracked(flags)]:
    match flags:
        case Marks(tracked, permanent, young, dying):
            match apart:
                case True:
                    match tracked:
                        case True:
                            match permanent:
                                case True:
                                    match dying:
                                        case True:
                                            return Refl()
                                        case False:
                                            return Refl()
                                case False:
                                    return Refl()
                        case False:
                            match permanent:
                                case True:
                                    match dying:
                                        case True:
                                            return Refl()
                                        case False:
                                            return Refl()
                                case False:
                                    return Refl()
                case False:
                    match tracked:
                        case True:
                            match permanent:
                                case True:
                                    match dying:
                                        case True:
                                            return Refl()
                                        case False:
                                            return Refl()
                                case False:
                                    return Refl()
                        case False:
                            match permanent:
                                case True:
                                    match dying:
                                        case True:
                                            return Refl()
                                        case False:
                                            return Refl()
                                case False:
                                    return Refl()


def given_back(flags: Flags, living: Eq[dying_of(flags), False]) -> Eq[tracked_of(thawed(False, frozen(False, flags))), is_tracked(flags)]:
    match flags:
        case Marks(tracked, permanent, young, dying):
            match tracked:
                case True:
                    return rewrite(living, Refl())
                case False:
                    match permanent:
                        case True:
                            return rewrite(living, Refl())
                        case False:
                            return Refl()


def the_others_stay(flags: Flags) -> Eq[frozen(True, flags), flags]:
    """A task object or one of a C extension."""
    match flags:
        case Marks(tracked, permanent, young, dying):
            match tracked:
                case True:
                    match dying:
                        case True:
                            return Refl()
                        case False:
                            return Refl()
                case False:
                    return Refl()


# -- the count of tracked objects --------------------------------------------

def population(flags: Fn[Nat, Flags], objects: list[Nat]) -> Nat:
    """How many of the objects are tracked."""
    match objects:
        case []:
            return 0
        case [x, *rest]:
            return (1 if tracked_of(flags(x)) else 0) + population(flags, rest)


def total(change: Fn[Nat, Nat], objects: list[Nat]) -> Nat:
    match objects:
        case []:
            return 0
        case [x, *rest]:
            return change(x) + total(change, rest)


def one_out(apart: Bool, flags: Flags) -> Eq[(1 if tracked_of(frozen(apart, flags)) else 0) + moved(apart, flags), 1 if tracked_of(flags) else 0]:
    match flags:
        case Marks(tracked, permanent, young, dying):
            match tracked:
                case True:
                    match dying:
                        case True:
                            return Refl()
                        case False:
                            match apart:
                                case True:
                                    return Refl()
                                case False:
                                    return Refl()
                case False:
                    return Refl()


def one_in(apart: Bool, flags: Flags) -> Eq[1 if tracked_of(thawed(apart, flags)) else 0, (1 if tracked_of(flags) else 0) + returned(apart, flags)]:
    match flags:
        case Marks(tracked, permanent, young, dying):
            match tracked:
                case True:
                    match permanent:
                        case True:
                            match dying:
                                case True:
                                    return Refl()
                                case False:
                                    match apart:
                                        case True:
                                            return Refl()
                                        case False:
                                            return Refl()
                        case False:
                            return Refl()
                case False:
                    match permanent:
                        case True:
                            match dying:
                                case True:
                                    return Refl()
                                case False:
                                    match apart:
                                        case True:
                                            return Refl()
                                        case False:
                                            return Refl()
                        case False:
                            return Refl()


def freeze_counts(apart: Fn[Nat, Bool], flags: Fn[Nat, Flags], objects: list[Nat]) -> Eq[
        population(lambda x: frozen(apart(x), flags(x)), objects) + total(lambda x: moved(apart(x), flags(x)), objects), population(flags, objects)]:
    match objects:
        case []:
            return Refl()
        case [x, *rest]:
            return linear(one_out(apart(x), flags(x)), freeze_counts(apart, flags, rest))


def unfreeze_counts(apart: Fn[Nat, Bool], flags: Fn[Nat, Flags], objects: list[Nat]) -> Eq[
        population(lambda x: thawed(apart(x), flags(x)), objects), population(flags, objects) + total(lambda x: returned(apart(x), flags(x)), objects)]:
    match objects:
        case []:
            return Refl()
        case [x, *rest]:
            return linear(one_in(apart(x), flags(x)), unfreeze_counts(apart, flags, rest))
