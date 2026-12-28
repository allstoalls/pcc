"""Read the one comparison that asks whether an integer is from one number to another.

``python -m pcc.proof.extract_range_test`` reads ``comparison`` of
``pcc/ir/optimization/integer_ranges.py`` and prints
``pcc/proof/range_test_source.py``. A test repeats this.

This translator is trusted. It wants the four questions in their order and
writes what each answer means. An integer and the numbers are counted from the
least integer of the type, so that they are from 0 to ``size - 1`` and a signed
comparison is one of these numbers. A difference of two integers as an unsigned
number is the same difference of these numbers.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.ways import Unsupported

FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ir", "optimization")
SOURCE = "integer_ranges.py"
#: Each question of the function, and what it is of the counted numbers.
ASKS = {"low == high": "low == high", "low == least": "low == 0", "high == most": "high + 1 == size"}
MEANS = {
    "(0, 'eq', low)": "x == low", "(0, 'sle', high)": "x <= high", "(0, 'sge', low)": "low <= x",
    "(low, 'ult', high - low + 1)": "(x + monus(size, low)) % size < monus(high, low) + 1",
}


def translate(folder=FOLDER):
    with open(os.path.join(folder, SOURCE), encoding="utf-8") as handle:
        functions = {item.name: item for item in ast.parse(handle.read(), SOURCE).body if isinstance(item, ast.FunctionDef)}
    body = functions["comparison"].body[1:]
    if ast.unparse(body[0]) != "least, most = bounds(width)" or ast.unparse(functions["bounds"].body[-1]) != "return (-(1 << width - 1), (1 << width - 1) - 1)":
        raise Unsupported("the bounds")
    *cases, last = body[1:]
    text = ""
    for case in cases:
        if not isinstance(case, ast.If) or case.orelse or len(case.body) != 1 or not isinstance(case.body[0], ast.Return):
            raise Unsupported(ast.unparse(case))
        text += f"        {found(MEANS, case.body[0].value)} if {found(ASKS, case.test)}\n        else "
    if not isinstance(last, ast.Return):
        raise Unsupported(ast.unparse(last))
    text = text.replace("else         ", "else ")
    return HEAD + f"    return (\n{text}{found(MEANS, last.value)}\n    )\n"


def found(table, node):
    text = ast.unparse(node)
    if text not in table:
        raise Unsupported(text)
    return table[text]


HEAD = '''"""The comparison that asks whether an integer is from one number to another, as the optimizer writes it.

Written by ``python -m pcc.proof.extract_range_test``. Do not edit: change the
optimizer and write it again. All are counted from the least integer of a type
that has ``size`` of them.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, monus
from pcc.proof.runtime import Bool, Nat


def asks(size: Nat, positive: Eq[0 < size, True], x: Nat, low: Nat, high: Nat) -> Bool:
    """What the comparison answers."""
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
