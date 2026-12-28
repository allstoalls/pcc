"""Read which operations on an index the x86-64 back end leaves to the address.

``python -m pcc.proof.extract_address_sum`` reads ``_index_step`` of
``self_backend_x86_mir_select.py`` and the statements that put its answer into
an address, and prints ``pcc/proof/address_sum_source.py``. A test repeats this.

This translator is trusted. It runs ``_index_step`` for each shift and factor,
wants the text of its answer for a sum and a difference, and wants the
statements below in the pass. A number below 0 is written as the word that it
is on the machine.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.ways import Unsupported

BACKEND = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend")
SOURCE = "self_backend_x86_mir_select.py"
WORD = 1 << 64
SUMS = "if op == 'add' or op == 'sub':\n    return (1, number if op == 'add' else -number)"
FOLD = ["displacement += added * scale", "forms.append((left, scale * multiplier, displacement))"]
HEAD = '''"""The operations on an index that an address does by itself, as the x86-64 back end takes them.

Written by ``python -m pcc.proof.extract_address_sum``. Do not edit: change the
back end and write it again. A number of 64 bits is below 2 ** 64.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Data, Nat


def word(n: Nat) -> Nat:
    return n % {word}


class Step(Data):
    """An operation whose result is the index of an address."""


@dataclass(frozen=True)
class Sum(Step):
    """Plus a number, or minus one, which is plus the word of its negative."""

    n: Nat
'''


def translate(folder=BACKEND):
    with open(os.path.join(folder, SOURCE), encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), SOURCE)
    functions = {item.name: item for item in tree.body if isinstance(item, ast.FunctionDef)}
    step, select = functions["_index_step"], functions["select_x86_operands"]
    if SUMS not in [ast.unparse(line) for line in step.body]:
        raise Unsupported("_index_step: a sum")
    texts = [ast.unparse(node) for node in ast.walk(select) if isinstance(node, ast.stmt)]
    changed = [text for text in texts if text.startswith(("displacement +=", "displacement =", "forms.append(", "scale "))]
    if changed != FOLD:
        raise Unsupported(f"the pass: {changed}")
    module = ast.Module([*ast.parse("from __future__ import annotations").body, step], [])
    here = {"const_int_from_value": int}
    exec(compile(ast.fix_missing_locations(module), SOURCE, "exec"), here)
    answer = here["_index_step"]
    products = []
    for op in ("add", "sub", "mul", "shl", "lshr", "ashr", "and", "or", "xor", "udiv", "sdiv", "urem", "srem"):
        for number in range(-9, 73):
            said = answer(op, str(number))
            if op in ("add", "sub"):
                continue
            if said is None:
                continue
            if op == "shl" and 0 <= number < 64:
                factor = 1 << number
            elif op == "mul" and number >= 0:
                factor = number
            else:
                raise Unsupported(f"_index_step: {op} {number}")
            if said[1] != 0:
                raise Unsupported(f"_index_step: {op} {number} adds {said[1]}")
            products.append((f"{op.capitalize()}{number}", f"``{op}`` by {number}.", factor, said[0]))
    cases = lambda sums, value: (
        f"    match step:\n        case Sum(n):\n            return {sums}\n"
        + "".join(f"        case {name}():\n            return {value(factor, said)}\n" for name, _about, factor, said in products)
    )
    return HEAD.replace("{word}", str(WORD)) + "".join(
        f'\n\n@dataclass(frozen=True)\nclass {name}(Step):\n    """{about}"""\n' for name, about, _factor, _said in products
    ) + (
        '\n\ndef result(step: Step, x: Nat) -> Nat:\n    """What the operation gives."""\n' + cases("word(x + n)", lambda factor, said: f"word(x * {factor})")
        + '\n\ndef multiplier(step: Step) -> Nat:\n    """By what ``_index_step`` multiplies the scale."""\n' + cases("1", lambda factor, said: said)
        + '\n\ndef added(step: Step) -> Nat:\n    """What it adds to the index."""\n' + cases("n", lambda factor, said: 0)
        + '\n\ndef scale_after(step: Step, scale: Nat) -> Nat:\n    """``scale * multiplier``"""\n    return scale * multiplier(step)\n'
        + '\n\ndef displacement_after(step: Step, scale: Nat, displacement: Nat) -> Nat:\n    """``displacement + added * scale``"""\n'
        "    return displacement + added(step) * scale\n"
    )


if __name__ == "__main__":
    sys.stdout.write(translate())
