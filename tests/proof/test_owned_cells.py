"""The cell of a name needs no flag: the theorems, and the code generator against their model."""

from __future__ import annotations

from types import SimpleNamespace

from pcc.frontends.python.codegen import ownership_lowering as codegen
from pcc.proof.session import Session

#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.owned_cells import (
    Cell, Cells, Program, bound_after, bound_is_not_null, cell_after, empty_all, emptied_before, has_value,
    one_exit, same_releases, with_flag, with_value, without_flag,
)
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def without_the_flag_the_same_is_released(program: Program, cell: Nat) -> Eq[
        with_flag(program, cell, has_value(cell)), without_flag(program, cell)]:
    return same_releases(program, cell)


def a_name_has_a_value_while_its_cell_is_not_null(program: Program, cell: Nat) -> Eq[
        bound_after(program, has_value(cell)), has_value(cell_after(program, cell))]:
    return bound_is_not_null(program, cell)


def one_way_out_serves_all(cells: Cells) -> Eq[empty_all(with_value(cells)), empty_all(cells)]:
    return one_exit(cells)


def an_empty_cell_is_none(cells: Cells) -> Eq[empty_all(Cell(0, cells)), empty_all(cells)]:
    return emptied_before(cells)
'''


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


class Host(codegen.OwnershipLoweringMixin):
    """Records what the code generator does with the cell of a name."""

    def __init__(self):
        self.done = []
        self.current_function = SimpleNamespace(name="f")
        self.builder = SimpleNamespace(
            _direct_indexed_no_text=True,
            call=lambda callee, arguments, name="": self.done.append((callee, *arguments)),
            store=lambda value, place: self.done.append(("store", value, place)),
            load=lambda place, name="": self.done.append(("load", place)),
        )
        self.runtime = {name: name for name in ("pcc_gc_store_root", "pcc_gc_retain", "pcc_gc_release")}
        self._owned_local_flag_allocas = {}

    def _as_gc_ptr(self, value, *, name=""):
        return value

    def _fresh(self, name):
        return name


def test_a_cell_that_owns_its_value_has_no_flag():
    """What the function does before another value and at its end is without_flag's let_go."""
    host = Host()
    codegen.note_owned_cell(host, codegen.ALWAYS_OWNED)
    assert host.done == []
    host._emit_release_owned_slot_if_flagged("x", "cell", codegen.ALWAYS_OWNED)
    assert [(callee, cell, str(value)) for callee, cell, value in host.done] == [("pcc_gc_store_root", "cell", "null")]
