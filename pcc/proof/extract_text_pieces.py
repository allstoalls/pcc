"""Read which bytes of a str are compared with a short literal.

``python -m pcc.proof.extract_text_pieces`` reads ``text_pieces`` and the
places that use it in ``pcc/frontends/python/codegen/text_test_lowering.py``
and prints ``pcc/proof/text_pieces_source.py``. A test repeats this.

This translator is trusted, and so is that a load of ``size`` bytes agrees
with the number made of the same bytes of the literal exactly when each byte
does.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.ways import Unsupported

SOURCE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontends", "python", "codegen", "text_test_lowering.py")
#: ``text_pieces`` after its docstring.
PIECES = """
size = 8 if count >= 8 else 4 if count >= 4 else 2 if count >= 2 else 1
if count == size:
    return [(0, size)]
return [(0, size), (count - size, size)]
"""
#: Statements of ``_emit_text_test_exits`` that have to be there once.
WANTED = (
    "place = ir.Constant(_I64, PYSTROBJECT_DATA_OFFSET + at)",
    "back = ir.Constant(_I64, PYSTROBJECT_DATA_OFFSET + at - len(data))",
    "place = self.builder.add(length, back, name=self._fresh('text.test.end'))",
    "piece = ir.IntType(8 * size)",
    "for byte in reversed(data[at:at + size]):\n    word = word * 256 + byte",
    "if data[at + size - 1] >= 128:\n    word -= 1 << 8 * size",
    "same = '!=' if kind == '!=' else '=='",
    "answer = self.builder.icmp_signed('>=' if kind in ('startswith', 'endswith') else same, length, count, name=self._fresh('text.test.long'))",
    "answer = self.builder.icmp_signed(same, load_field(self, value, place, piece, 'text.test.piece'), ir.Constant(piece, word), "
    "name=self._fresh('text.test.agrees'))",
)


def translate(source=SOURCE):
    with open(source, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), "text_test_lowering.py")
    functions = {item.name: item for item in ast.walk(tree) if isinstance(item, ast.FunctionDef)}
    body = functions["text_pieces"].body[1:]
    if [ast.unparse(node) for node in body] != [ast.unparse(node) for node in ast.parse(PIECES).body]:
        raise Unsupported("text_pieces")
    there = [ast.unparse(node) for node in ast.walk(functions["_emit_text_test_exits"]) if isinstance(node, ast.stmt)]
    for statement in WANTED:
        if there.count(statement) != 1:
            raise Unsupported(statement)
    limits = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "TEXT_TEST_LIMIT"]
    if len(limits) != 1 or not isinstance(limits[0], int):
        raise Unsupported("the longest literal")
    return TEXT.replace("LIMIT", str(limits[0]))


TEXT = '''"""Which bytes a test of a str against a short literal loads.

Written by ``python -m pcc.proof.extract_text_pieces``. Do not edit: change
the code generator and write it again.
"""
from __future__ import annotations

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Nat


def size_of(count: Nat) -> Nat:
    """How many bytes each load reads."""
    return 8 if 8 <= count else (4 if 4 <= count else (2 if 2 <= count else 1))


def single(count: Nat) -> Bool:
    """Whether one load reads them all; else there are two."""
    return count == size_of(count)


def second_place(count: Nat) -> Nat:
    return monus(count, size_of(count))


def taken(count: Nat) -> Bool:
    """Literals that are compared like this."""
    return 1 <= count and count <= LIMIT
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
