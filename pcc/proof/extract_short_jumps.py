"""Read which jumps the x86-64 assembler makes short, and where that moves each place.

``python -m pcc.proof.extract_short_jumps`` reads ``near_jumps`` and
``Layout.at`` of ``pcc/backend/x86_64_short_jumps.py`` and prints
``pcc/proof/short_jumps_source.py``. A test repeats this.

This translator is trusted. ``given[i]`` is what the first ``i`` jumps give up,
and ``bisect_left(starts, x)`` how many start before ``x``: together they are
what the jumps before ``x`` give up, which is ``given`` below. The end of jump
``i`` has the first ``i + 1`` of them before it. A distance that may be
negative is written for a target ahead and for one behind.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.ways import Unsupported

FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "backend")
SOURCE = "x86_64_short_jumps.py"
SAVING = "ends[index] - starts[index] - SHORT_LENGTH"
#: Statements that have to be there, each in the function named before it.
WANTED = {
    "near_jumps": (
        "given = [0] * (count + 1)",
        "waiting.append((index, bisect_left(starts, targets[index])))",
        f"own = {SAVING} if reach <= index else 0",
        "away = targets[index] - ends[index] - (given[reach] - given[index + 1]) + own",
        f"if short[index]:\n    total += {SAVING}",
        "given[index] = total",
        "short[index] = 1",
    ),
    "at": ("return position - self.given[bisect_left(self.starts, position)] - self.pad_given[pads]",),
    "shorten": (f"given.append(given[-1] + {SAVING})",),
}


def translate(folder=FOLDER):
    with open(os.path.join(folder, SOURCE), encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), SOURCE)
    functions = {item.name: item for item in ast.walk(tree) if isinstance(item, ast.FunctionDef)}
    for name, wanted in WANTED.items():
        there = [ast.unparse(node) for node in ast.walk(functions[name]) if isinstance(node, ast.stmt)]
        for statement in wanted:
            if there.count(statement) != 1:
                raise Unsupported(f"{name}: {statement}")
    changed = [ast.unparse(node) for node in ast.walk(functions["near_jumps"]) if isinstance(node, ast.Assign)
               and isinstance(node.targets[0], ast.Subscript)]
    if sorted(changed) != ["given[index] = total", "short[index] = 1"]:
        raise Unsupported(f"near_jumps changes {changed}")
    chosen = [node for node in ast.walk(functions["near_jumps"]) if isinstance(node, ast.If)
              and ast.unparse(node.body[0]) == "short[index] = 1"]
    test = chosen[0].test
    if len(chosen) != 1 or not isinstance(test, ast.Compare) or len(test.ops) != 2 or not all(isinstance(op, ast.LtE) for op in test.ops):
        raise Unsupported("the test of a near jump")
    behind, middle, ahead = -ast.literal_eval(test.left), ast.unparse(test.comparators[0]), ast.literal_eval(test.comparators[1])
    length = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "SHORT_LENGTH"]
    if middle != "away" or len(length) != 1:
        raise Unsupported("the test of a near jump")
    written = [ast.unparse(node.args[0]) for node in ast.walk(functions["_cut_payload"]) if isinstance(node, ast.Call) and ast.unparse(node.func) == "append"
               and "away" in ast.unparse(node)]
    if written != ["bytes((data[limit + 1] - 16 if code == 15 else 235, away & 255))"] or length != [2]:
        raise Unsupported("the two bytes of a short jump")
    return TEXT.replace("AHEAD", str(ahead)).replace("BEHIND", str(behind)).replace("LENGTH", str(length[0]))


TEXT = '''"""Which jumps of a text section take the short form, as the assembler decides it.

Written by ``python -m pcc.proof.extract_short_jumps``. Do not edit: change the
assembler and write it again. Places are those with all jumps long.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Data, Nat


class Jumps(Data):
    """The jumps of a section in order."""


@dataclass(frozen=True)
class Done(Jumps):
    """No more."""


@dataclass(frozen=True)
class Jump(Jumps):
    start: Nat
    end: Nat
    short: Bool
    rest: Jumps


def saving(start: Nat, end: Nat) -> Nat:
    """The bytes that a jump gives up when it is short."""
    return monus(monus(end, start), LENGTH)


def given(jumps: Jumps, position: Nat) -> Nat:
    """What the short jumps that start before a position give up."""
    match jumps:
        case Done():
            return 0
        case Jump(start, end, short, rest):
            return (saving(start, end) if start < position and short else 0) + given(rest, position)


def moved(jumps: Jumps, position: Nat) -> Nat:
    """Where a position is afterwards."""
    return monus(position, given(jumps, position))


def near_ahead(jumps: Jumps, end: Nat, target: Nat) -> Bool:
    """A jump that ends at ``end`` reaches a target ahead of it with one signed byte."""
    return monus(monus(target, end), monus(given(jumps, target), given(jumps, end))) <= AHEAD


def near_behind(jumps: Jumps, end: Nat, target: Nat) -> Bool:
    """The same for a target behind it. ``jumps`` has the jump as a short one."""
    return monus(monus(end, target), monus(given(jumps, end), given(jumps, target))) <= BEHIND
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
