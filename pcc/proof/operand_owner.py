"""An operand of a call stays alive until the call returns.

The name an operand was read from holds one counted reference while it is
bound to the object. ``steps`` lists what later operands and the callee bind
the name to: True for the same object, False for anything else. ``shared``
says that the name is a module global, ``callee`` that the operation runs user
code, ``active`` that a later operand can, and ``stores`` that a later operand
contains an assignment expression for the name.

The compiler takes a reference exactly when ``owns`` says so. Either the call
then has its own, or nothing can rebind the name. After the call it gives that
one reference back, so every other count is what the program made it. The
functions of a descriptor in py_class.py and the special methods that
py_class_special.py calls directly always hold their operands:
``held_operand``.

An operation that only reads its operands takes those of a private local from
the local's own slot when ``stays`` says so, without a reference of its own and
without a release: ``read_where_it_stands``.

A list or tuple display holds an item that it only borrows when ``holds_item``
says so: a later item can run code, and the item is not that of a private
local that no later item binds. ``item_lives``: it is there when the display
is made.

An assignment expression can bind a name to a value that the slot only
borrows. ``slot_owns_what_its_flag_says``: the slot has given up the reference
to its old object unless both are the same object, and the flag says which.
A slot that always owns its value has no flag: it takes a reference to the new
object before it gives up the old one (pcc/proof/owned_cells.py).

That the counts are those of the runtime, that no other thread rebinds the
name meanwhile, and that raw addresses have no count are premises. That the
compiler gives the cell of an operand to no other one while it has its object
is ``operand_cells.py``.
"""
from __future__ import annotations

from pcc.proof.operand_owner_source import kept, owns, stays
from pcc.proof.prelude import Eq, Refl, band, bor, cong, decided, monus, sym, trans
from pcc.proof.runtime import Bool, Nat, impossible, linear, rewrite


def one(flag: Bool) -> Nat:
    if flag:
        return 1
    return 0


def references(others: Nat, bound: Bool, held: Bool) -> Nat:
    return (others + one(bound)) + one(held)


def after(steps: list[Bool], bound: Bool) -> Bool:
    match steps:
        case []:
            return bound
        case [names_it, *rest]:
            return after(rest, names_it)


def quiet(steps: list[Bool]) -> Bool:
    match steps:
        case []:
            return True
        case [_, *_]:
            return False


def can_rebind(shared: Bool, callee: Bool, active: Bool, stores: Bool) -> Bool:
    """User code reaches a global; only an assignment expression a local."""
    return bor(band(shared, bor(callee, active)), stores)


def covered(
    shared: Bool, callee: Bool, active: Bool, stores: Bool,
    runs: Eq[bor(not stores, active), True], unowned: Eq[owns(shared, callee, active, stores), False],
) -> Eq[can_rebind(shared, callee, active, stores), False]:
    """What the rule leaves borrowed has a name that nothing rebinds.

    ``runs``: an operand with an assignment expression is one that runs code.
    """
    match shared:
        case False:
            return unowned
        case True:
            match callee:
                case True:
                    return impossible(unowned)
                case False:
                    match active:
                        case True:
                            return impossible(unowned)
                        case False:
                            match stores:
                                case True:
                                    return impossible(runs)
                                case False:
                                    return Refl()


def still(steps: list[Bool], none: Eq[quiet(steps), True]) -> Eq[after(steps, True), True]:
    match steps:
        case []:
            return Refl()
        case [_, *_]:
            return impossible(none)


def held_operand(others: Nat, bound: Bool) -> Eq[1 <= references(others, bound, True), True]:
    """A call that holds its operand keeps it, whatever happens to the name."""
    return linear()


def operand_lives(
    shared: Bool, callee: Bool, active: Bool, stores: Bool, others: Nat, steps: list[Bool],
    runs: Eq[bor(not stores, active), True],
    allowed: Eq[bor(can_rebind(shared, callee, active, stores), quiet(steps)), True],
) -> Eq[1 <= references(others, after(steps, True), owns(shared, callee, active, stores)), True]:
    """``allowed``: the name is rebound only where user code can do it."""
    return decided(owns(shared, callee, active, stores),
        lambda yes: rewrite(yes, held_operand(others, after(steps, True))),
        lambda no: rewrite(no, rewrite(still(steps, trans(
            cong(lambda can: bor(can, quiet(steps)), sym(covered(shared, callee, active, stores, runs, no))),
            allowed)), linear())))


def read_where_it_stands(
    callee: Bool, active: Bool, stores: Bool, others: Nat, steps: list[Bool],
    runs: Eq[bor(not stores, active), True], reads: Eq[stays(stores), True],
    allowed: Eq[bor(can_rebind(False, callee, active, stores), quiet(steps)), True],
) -> Eq[1 <= references(others, after(steps, True), False), True]:
    """The slot of a private local holds the object until the operation ends."""
    match stores:
        case True:
            return impossible(reads)
        case False:
            return operand_lives(False, callee, active, False, others, steps, runs, allowed)


def holds_item(active: Bool, stands: Bool) -> Bool:
    return band(active, not stands)


def item_lives(
    active: Bool, stands: Bool, others: Nat, steps: list[Bool],
    allowed: Eq[bor(holds_item(active, stands), quiet(steps)), True],
) -> Eq[1 <= references(others, after(steps, True), holds_item(active, stands)), True]:
    """``allowed``: what an item was read from changes only where a later one runs code."""
    return decided(holds_item(active, stands),
        lambda yes: rewrite(yes, held_operand(others, after(steps, True))),
        lambda no: rewrite(no, rewrite(still(steps, trans(
            cong(lambda can: bor(can, quiet(steps)), sym(no)), allowed)), linear())))


def call_leaves_the_count(others: Nat, bound: Bool, held: Bool) -> Eq[
    monus(references(others, bound, held), one(held)), others + one(bound)
]:
    """The release after the call takes back the reference it took, no other."""
    match held:
        case True:
            return Refl()
        case False:
            return Refl()


def given_up(owned: Bool, same: Bool) -> Bool:
    """The release empties the slot when it owns an object that does not stay."""
    return band(owned, not same)


def slot_owns_what_its_flag_says(others: Nat, owned: Bool, same: Bool) -> Eq[
    monus(others + one(owned), one(given_up(owned, same))), others + one(kept(owned, same))
]:
    """``others`` are the references to the old object that are not the slot's."""
    match owned:
        case True:
            match same:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case False:
            return Refl()
