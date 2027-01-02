"""Read how the code generator hands out the operand cells of a function.

``python -m pcc.proof.extract_operand_cells`` reads the stack of cells in
``operand_cells.py`` and prints ``pcc/proof/operand_cells_source.py``. A test
repeats this. The conditions and the values that a method stores are read from
the source, so another one gives another program to prove. Any other change of
these methods is refused. ``_new_slot_call_root`` must take its cell from the
stack or put the new one there, which is the other half of the protocol.

This translator is trusted.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.proof.source_shape import Unsupported, bare, body, definition, places, spelled

CODEGEN = Path(__file__).resolve().parents[1] / "frontends/python/codegen"
CELLS = CODEGEN / "operand_cells.py"
CALLS = CODEGEN / "call_object_lowering.py"

#: The methods that move the cursor or say that an owner ended.
TAKE = """
index = self.cursor
if index >= len(self.cells):
    return None
self.ended[index] = PLACE_taken
self.cursor = index + 1
return self.cells[index]
"""
ADD = """
self.places[id(slot)] = len(self.cells)
self.cells.append(slot)
self.ended.append(PLACE_new)
self.cursor = len(self.cells)
"""
NOTE_END = """
index = self.places.get(id(slot), -1)
if index >= 0:
    self.ended[index] = PLACE_ended
"""
GIVE_BACK = """
cursor = self.cursor
while PLACE_gives:
    cursor -= 1
self.cursor = cursor
"""
END_STATEMENT = """
for index in range(self.cursor - 1, start - 1, -1):
    if PLACE_leaves:
        del self.cells[index]
        del self.ended[index]
        self.places = {id(slot): place for place, slot in enumerate(self.cells)}
self.cursor = start
"""
#: A new operand has the next cell of the stack, or the new cell that it makes goes there.
ASKS = """
cells = operand_cells(self) if lifo else None
if cells is not None:
    slot = cells.take()
    if slot is not None:
        check_reused_cell(self, slot)
        self._emit_current_gc_frame_enter_lifo(self._gc_one_slot_frame_map(), slot)
        return slot
"""
PUTS = """
if cells is not None:
    cells.add(slot)
return slot
"""
WORDS = {
    "cursor > start": "start < cursor",
    "cursor >= start": "start <= cursor",
    "self.ended[cursor - 1]": "ended(cursor - 1)",
    "self.cells[cursor - 1] is not result": "not cursor - 1 == result",
    "self.ended[index]": "ended",
}
STATE = {"cells", "ended", "cursor", "places"}


def only_here(calls):
    """Nobody else writes the stack."""
    for path in sorted(CODEGEN.glob("*.py")):
        if path.name == CELLS.name:
            continue
        for node in ast.walk(ast.parse((calls if path.name == CALLS.name else path).read_text("utf-8"))):
            if (isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del)) and node.attr in STATE
                    and ast.unparse(node.value) == "cells"):
                raise Unsupported(f"{path.name} writes {ast.unparse(node)}")


def translate(cells=CELLS, calls=CALLS):
    stack = definition(ast.parse(Path(cells).read_text("utf-8")), "OperandCells")
    found = {}
    for name, text in (("take", TAKE), ("add", ADD), ("note_end", NOTE_END), ("give_back", GIVE_BACK)):
        found.update(places(body(definition(stack, name)), text, name))
    leave = body(definition(stack, "end_statement"))
    roots, rest = leave[:2], leave[2:]
    if any(isinstance(node, ast.Attribute) and node.attr in STATE for part in roots for node in ast.walk(part)):
        raise Unsupported("end_statement: the container roots change the stack")
    found.update(places(rest, END_STATEMENT, "end_statement"))
    new = body(definition(ast.parse(Path(calls).read_text("utf-8")), "CallObjectLoweringMixin", "_new_slot_call_root"))
    asks = [ast.unparse(node) for node in new].index(ast.unparse(ast.parse(ASKS).body[0]))
    places(new[asks:asks + 2], ASKS, "_new_slot_call_root")
    places(new[-2:], PUTS, "_new_slot_call_root")
    only_here(calls)
    return TEXT.format(**{name: bare(spelled(node, WORDS, name)) for name, node in found.items()})


TEXT = '''"""The stack of operand cells, read from the code generator.

Written by ``python -m pcc.proof.extract_operand_cells``. Do not edit: change
the code generator and write it again.

``ended`` says of each cell whether an end was written for the owner that it
has. ``cursor`` is the first cell that no operand has.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Fn, Nat


def when_taken() -> Bool:
    return {taken}


def when_new() -> Bool:
    return {new}


def when_ended() -> Bool:
    return {ended}


def give_back(ended: Fn[Nat, Bool], start: Nat, result: Nat, cursor: Nat) -> Nat:
    """``result`` is the index of the cell that has the value, or none of them."""
    match cursor:
        case 0:
            return 0
        case _:
            if {gives}:
                return give_back(ended, start, result, cursor - 1)
            return cursor


def leaves(ended: Bool) -> Bool:
    """Whether a cell leaves the stack when its statement is over."""
    return {leaves}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
