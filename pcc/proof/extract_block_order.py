"""Read how the x86-64 backend puts the blocks of a function in order.

``python -m pcc.proof.extract_block_order`` reads ``ordered_blocks`` and
``_follow`` from ``pcc/backend/self_backend_x86_mir_layout.py`` and prints
``pcc/proof/block_order_source.py``. A test repeats this.

This translator is trusted. It checks that a block gets into the order at one
place only, that it is marked there and was not marked before, that nothing
else writes the marks or the order, that the first try is the first block and
that each block is tried in the end. Which block is tried when is left open:
the proof holds for every choice.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1] / "backend/self_backend_x86_mir_layout.py"
TRIES = """
order: list = []
placed = [False] * count
if count:
    _follow(blocks, 0, unlikely, seldom, placed, order)
for block in blocks:
    if not placed[block.block_id]:
        _follow(blocks, block.block_id, None, seldom, placed, order)
return order
"""
START = """
waiting = [first]
"""
PLACE = """
placed[block_id] = True
block = blocks[block_id]
order.append(block)
"""


class Unsupported(ValueError):
    pass


def require(ok, what):
    if not ok:
        raise Unsupported("unsupported order of blocks: " + what)


def written(text):
    return [ast.dump(node) for node in ast.parse(text).body]


def body(tree, name):
    found = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name]
    require(len(found) == 1, name)
    return found[0].body[1:] if ast.get_docstring(found[0]) else found[0].body


def translate(text: str | None = None) -> str:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8") if text is None else text)
    tries = [ast.dump(node) for node in body(tree, "ordered_blocks")]
    require(tries[-len(written(TRIES)):] == written(TRIES), "tries")
    follow = body(tree, "_follow")
    require(len(follow) == 2 and [ast.dump(follow[0])] == written(START), "start")
    outer = follow[1]
    require(isinstance(outer, ast.While) and ast.unparse(outer.test) == "waiting" and not outer.orelse and len(outer.body) == 2
            and ast.unparse(outer.body[0]) == "block_id = waiting.pop()", "what waits")
    inner = outer.body[1]
    require(isinstance(inner, ast.While) and ast.unparse(inner.test) == "not placed[block_id]" and not inner.orelse
            and [ast.dump(node) for node in inner.body[:3]] == written(PLACE), "place")
    for node in inner.body[3:]:
        for part in ast.walk(node):
            if isinstance(part, ast.Name) and part.id == "placed":
                require(isinstance(part.ctx, ast.Load), "marks")
            if isinstance(part, ast.Subscript) and ast.unparse(part.value) == "placed":
                require(isinstance(part.ctx, ast.Load), "marks")
            require(not (isinstance(part, ast.Name) and part.id == "order"), "order")
    return TEXT


TEXT = '''"""The order of a function's blocks, translated from the backend's source.

Written by ``python -m pcc.proof.extract_block_order``. Do not edit: change the
backend and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def placed(order: list[Nat], block: Nat) -> Bool:
    """The mark of a block: it is set where the block is put into the order."""
    match order:
        case []:
            return False
        case [last, *before]:
            return True if last == block else placed(before, block)


def put(order: list[Nat], tries: list[Nat]) -> list[Nat]:
    """The order, the last block first, after these blocks have been tried one after the other."""
    match tries:
        case []:
            return order
        case [block, *more]:
            return put(order, more) if placed(order, block) else put([block, *order], more)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
