"""The operand cells of a function, given back when what had them ends.

An operand stays in a cell of the frame from its evaluation to the operation
that reads it. ``_new_slot_call_root`` starts such an owner. Release, take and
the cleanup of each error edge are its only ends, and all of them leave the
cell null. So after an expression or a statement the code that follows can
have the cells that were first used inside of it: they are null on every way
there. Without that, a function has a cell for every operand in its source, and
every error edge, which empties other cells than its neighbours, has a cleanup
program of its own.

The cells are a stack. An expression or a statement gives back only cells
above the ones that were there when it started, so an owner of the code around
it keeps its cell. A cell for which no end was written inside of the expression
stays taken: what evaluated it holds it for longer.

Only the direct form of a function does this. The text form registers each cell
with the collector and keeps them apart.

PCC_CHECK_OPERAND_CELLS=1 makes a program stop where it takes a cell again that
is not null.
"""
import os

from pcc.ir.compat import ir
from pcc.frontends.python.codegen.errors import L1CodegenError

_CSTR = ir.IntType(8).as_pointer()
_CHECK_HELPER = "_pcc_operand_cell_check"


class OperandCells:
    """The cells of one function body that operands took so far."""

    def __init__(self, function, entry) -> None:
        self.function = function
        self.entry = entry
        # The cells, whether an end was written for the owner that each has,
        # and the index of each cell by its identity.
        self.cells: list = []
        self.ended: list = []
        self.places: dict = {}
        # The first cell that no operand has.
        self.cursor = 0
        # What a place is for -> the place.
        self.shared: dict = {}
        # The roots of containers under construction: those that statements
        # around this one have, in order, those left since, and those free.
        self.roots: list = []
        self.left_roots: set = set()
        self.free_roots: dict = {}

    def take(self):
        """A cell that earlier code is done with, or None."""
        index = self.cursor
        if index >= len(self.cells):
            return None
        self.ended[index] = False
        self.cursor = index + 1
        return self.cells[index]

    def add(self, slot) -> None:
        """Put the new cell ``slot`` on the stack, for the same use as take."""
        self.places[id(slot)] = len(self.cells)
        self.cells.append(slot)
        self.ended.append(False)
        self.cursor = len(self.cells)

    def note_end(self, slot) -> None:
        index = self.places.get(id(slot), -1)
        if index >= 0:
            self.ended[index] = True

    def place(self, slot) -> int:
        """The index of ``slot``, or -1 for a cell of the function itself."""
        return self.places.get(id(slot), -1)

    def give_back(self, start: int, result=None) -> None:
        """End an expression that started with ``start`` cells taken.

        ``result`` is the cell that has its value, if it is in one."""
        cursor = self.cursor
        while cursor > start and self.ended[cursor - 1] and self.cells[cursor - 1] is not result:
            cursor -= 1
        self.cursor = cursor

    def take_root(self, kind):
        """The root of a container of an earlier statement, or None."""
        free = self.free_roots.get(kind)
        return free.pop() if free else None

    def note_root(self, kind, slot) -> None:
        self.roots.append((kind, slot))

    def note_root_left(self, slot) -> None:
        self.left_roots.add(id(slot))

    def end_statement(self, start: int, roots: int) -> None:
        """End a statement that started with ``start`` cells and ``roots``
        container roots taken.

        A cell that outlives the statement belongs to what is around it, which
        does not take it from this stack: it leaves the stack. So does a root
        that the statement never left. One that it left is free only now, as
        another way through the statement may leave it later."""
        for kind, slot in self.roots[roots:]:
            if id(slot) in self.left_roots:
                self.left_roots.discard(id(slot))
                self.free_roots.setdefault(kind, []).append(slot)
        del self.roots[roots:]
        for index in range(self.cursor - 1, start - 1, -1):
            if not self.ended[index]:
                del self.cells[index]
                del self.ended[index]
                self.places = {id(slot): place for place, slot in enumerate(self.cells)}
        self.cursor = start


def operand_cells(host):
    """The operand cells of the function being lowered, or None."""
    function = host.current_function
    if (function is None or not host.builder._direct_indexed_no_text
            or getattr(host, "_freestanding_module", False)):
        return None
    cells = host._operand_cells.get(function.name)
    if (cells is None or cells.function is not function
            or cells.entry is not host._current_entry_block):
        cells = OperandCells(function, host._current_entry_block)
        host._operand_cells[function.name] = cells
    return cells


def shared_place(host, use, place_type, label: str):
    """The one place of this function for ``use``, which writes it before it
    reads it and is done with it before the next one can start."""
    cells = operand_cells(host)
    place = cells.shared.get(use) if cells is not None else None
    if place is None:
        place = host._alloca_in_entry(place_type, name=host._fresh(label))
        if cells is not None:
            cells.shared[use] = place
    return place


def call_words_array(host, count: int, label: str):
    """An array of ``count`` words for the next runtime call to read.

    The code that fills it makes the call at once, and nothing reads it after
    the call, so all calls of a function with as many words have one array."""
    return shared_place(host, count, ir.ArrayType(_CSTR, count), label)


def check_reused_cell(host, slot) -> None:
    """What holds for a cell that is about to have another owner."""
    if host._slot_call_only_reads(slot):
        raise L1CodegenError("an operand cell that is only read was given back")
    if os.environ.get("PCC_CHECK_OPERAND_CELLS", "") != "1":
        return
    helper = host.module.globals.get(_CHECK_HELPER)
    if helper is None:
        helper = _emit_check_helper(host)
    host.builder.call(helper, [host._as_gc_ptr(slot)])


def _emit_check_helper(host):
    helper = ir.Function(host.module, ir.FunctionType(ir.VoidType(), [_CSTR]), name=_CHECK_HELPER)
    helper.linkage = "internal"
    trap = host.module.globals.get("llvm.trap")
    if trap is None:
        trap = ir.Function(host.module, ir.FunctionType(ir.VoidType(), []), name="llvm.trap")
    builder = ir.IRBuilder(helper.append_basic_block(name="entry"))
    owned = helper.append_basic_block(name="owned")
    empty = helper.append_basic_block(name="empty")
    word = builder.load(builder.bitcast(helper.args[0], _CSTR.as_pointer(), name="cell"), name="word")
    builder.cbranch(builder.icmp_unsigned("==", word, ir.Constant(_CSTR, None), name="null"), empty, owned)
    builder.position_at_end(owned)
    builder.call(trap, [])
    builder.unreachable()
    builder.position_at_end(empty)
    builder.ret_void()
    return helper


class ErrorExitCells:
    """The cells that the error exit of a function empties, in its order."""

    def __init__(self) -> None:
        self.members: dict = {}
        # (place of the cell on the stack, instructions that empty it)
        self.order: list = []

    def position_for(self, place: int):
        """The index among the emptied cells and the instruction offset for a
        cell at ``place``. A later operand leaves before an earlier one, and
        every operand before what the function had first."""
        offset = 0
        for index, entry in enumerate(self.order):
            if entry[0] <= place:
                return index, offset
            offset += entry[1]
        return len(self.order), offset


__all__ = [
    "ErrorExitCells", "OperandCells", "call_words_array", "check_reused_cell", "operand_cells", "shared_place",
]
