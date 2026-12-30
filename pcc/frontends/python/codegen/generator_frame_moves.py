"""How a resumed generator body takes its locals out of its frame and puts them back.

The frame of a suspended generator owns the locals and operands of its body,
and the slots of a running one do. ``py_gen_frame_take`` and
``py_gen_frame_move`` give one owner at a time to the other side. In compiled
code without a text form the body asks ``py_gen_frame_cells`` once and then
moves all of them itself. ``pcc/proof/frame_moves.py``: the cells and the slots
end as one call for each of them leaves them, and each owner is in one place.
"""
from __future__ import annotations

from pcc.frontends.python.codegen.ownership_lowering import ALWAYS_OWNED, cell_is_owned, note_owned_cell
from pcc.ir.compat import ir

_I1 = ir.IntType(1)
_I64 = ir.IntType(64)
_CSTR = ir.IntType(8).as_pointer()
_NULL = ir.Constant(_CSTR, None)
_ZERO = ir.Constant(_I64, 0)
_NOT_OWNED = ir.Constant(_I1, 0)


def moves_itself(host) -> bool:
    return host.builder._direct_indexed_no_text and host._generator_frame_helper("get").name == "py_gen_frame_get"


def emit_frame_cells(host, frame, count: int):
    """The cells of ``frame`` when it is an inline frame with ``count`` of them, else NULL."""
    return host.builder.call(host.runtime["py_gen_frame_cells"], [frame, ir.Constant(_I64, count)], name=host._fresh("gen.cells"))


def _cell(host, cells, index: int):
    place = host.builder.gep(cells, [ir.Constant(_I64, index * 8)], name=host._fresh("gen.cell"))
    return host.builder.bitcast(place, _CSTR.as_pointer(), name=host._fresh("gen.cell.ptr"))


def _is_there(host, cells):
    return host.builder.icmp_unsigned("!=", cells, _NULL, name=host._fresh("gen.cells.there"))


def emit_frame_takes(host, frame, cells, places) -> None:
    """Move the owners out of the frame cells into the slots that ``places`` names, which own nothing."""
    builder, fn = host.builder, host.current_function
    fast = fn.append_basic_block(host._fresh("gen.take.cells"))
    slow = host._append_unlikely_block("gen.take.calls")
    done = fn.append_basic_block(host._fresh("gen.taken"))
    builder.cbranch(_is_there(host, cells), fast, slow)
    builder.position_at_end(fast)
    for index, slot in places:
        cell = _cell(host, cells, index)
        value = builder.load(cell, name=host._fresh("gen.taken.value"))
        builder.store(value, slot)
        builder.store(_NULL, cell)
    builder.branch(done)
    builder.position_at_end(slow)
    for index, slot in places:
        builder.store(host._generator_frame_take(frame, index, host._fresh("gen.taken.value")), slot)
    builder.branch(done)
    builder.position_at_end(done)


def emit_frame_moves(host, frame, plan) -> None:
    """Move the owners in the slots of ``plan`` into their frame cells, which are empty as the resumption left them.

    A slot whose flag is not set borrows its value unless it has none. Then,
    and where a cell still has something, each entry goes by itself.
    """
    builder, fn = host.builder, host.current_function
    look = fn.append_basic_block(host._fresh("gen.save.look"))
    move = fn.append_basic_block(host._fresh("gen.save.cells"))
    slow = host._append_unlikely_block("gen.save.calls")
    done = fn.append_basic_block(host._fresh("gen.saved"))
    cells = emit_frame_cells(host, frame, 1 + max([index for index, _slot, _flag in plan]))
    builder.cbranch(_is_there(host, cells), look, slow)
    builder.position_at_end(look)
    held = _ZERO
    places = []
    for index, _slot, _flag in plan:
        cell = _cell(host, cells, index)
        places.append(cell)
        bits = builder.ptrtoint(builder.load(cell, name=host._fresh("gen.cell.held")), _I64, name=host._fresh("gen.cell.bits"))
        held = bits if held is _ZERO else builder.or_(held, bits, name=host._fresh("gen.cells.held"))
    empty = builder.icmp_unsigned("==", held, _ZERO, name=host._fresh("gen.cells.empty"))
    for _index, slot, flag in plan:
        if flag is ALWAYS_OWNED:
            continue
        asked = fn.append_basic_block(host._fresh("gen.save.asked"))
        lent = fn.append_basic_block(host._fresh("gen.save.lent"))
        if empty is not None:
            owns = fn.append_basic_block(host._fresh("gen.save.owns"))
            builder.cbranch(empty, owns, slow)
            builder.position_at_end(owns)
            empty = None
        builder.cbranch(builder.load(flag, name=host._fresh("gen.save.owned")), asked, lent)
        builder.position_at_end(lent)
        value = builder.load(slot, name=host._fresh("gen.save.lent.value"))
        builder.cbranch(builder.icmp_unsigned("==", value, _NULL, name=host._fresh("gen.save.none")), asked, slow)
        builder.position_at_end(asked)
    if empty is None:
        builder.branch(move)
    else:
        builder.cbranch(empty, move, slow)
    builder.position_at_end(move)
    for (_index, slot, flag), cell in zip(plan, places):
        builder.store(builder.load(slot, name=host._fresh("gen.save")), cell)
        builder.store(_NULL, slot)
        note_owned_cell(host, flag, _NOT_OWNED)
    builder.branch(done)
    builder.position_at_end(slow)
    for index, slot, flag in plan:
        emit_frame_move(host, frame, index, slot, flag)
    builder.branch(done)
    builder.position_at_end(done)


def emit_frame_move(host, frame, index: int, slot, flag) -> None:
    """Move one owned local into its cell by the runtime's call.

    The activation cleanup that follows would release it; a retained copy
    plus that release would be the same.
    """
    owned = host.builder.zext(cell_is_owned(host, flag, "gen.save.owned"), _I64, name=host._fresh("gen.save.owned.i64"))
    host.builder.call(host.runtime["py_gen_frame_move"], [frame, ir.Constant(_I64, index), host._as_gc_ptr(slot), owned])
    note_owned_cell(host, flag, _NOT_OWNED)
