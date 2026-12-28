"""Read when jump threading may send an edge past a block whose values are used further on.

``python -m pcc.proof.extract_behind_successor`` reads ``behind`` and what
goes with it in ``pcc/ir/optimization/jump_thread.py`` and prints
``pcc/proof/behind_successor_source.py``. A test repeats this.

This translator is trusted. The predecessors of a block are ``self.preds``;
a block that is not there has none. The loop of ``behind`` is the recursion
of the translation, with what is left of its range as ``steps``.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.ways import Unsupported

SOURCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ir", "optimization", "jump_thread.py")
#: The whole of ``behind`` after its docstring.
BEHIND = """
for _step in range(_CHAIN):
    if place == successor:
        return True
    before = self.preds.get(place, [])
    if place == block or len(before) != 1:
        return False
    place = before[0]
return False
"""
#: Statements that have to be there once, each in the method named before it.
WANTED = {
    "successor_with_uses": (
        "if self.uses_confined(block, defined, set(successors)):\n    return ''",
        "if self.preds[successor] == [block.name] and self.used_behind(block, defined, successor):\n    return successor",
    ),
    "used_behind": (
        "if not self.behind(home, block.name, successor):\n    return False",
        "if value == '%' + name and label != block.name and (not self.behind(label, block.name, successor)):\n    return False",
    ),
    "thread": (
        "if true_target == false_target or block.name in (true_target, false_target):\n    return []",
        "used_in = self.successor_with_uses(block, defined, [true_target, false_target])",
        "if used_in is None:\n    return []",
        "target_name = true_target if decision else false_target",
        "if target is None or target_name == used_in or pred_name in self.preds[target_name]:\n    continue",
        "self.retarget(pred, block.name, target_name)",
    ),
}


def translate(source=SOURCE):
    with open(source, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), "jump_thread.py")
    methods = {}
    for item in ast.walk(tree):
        if isinstance(item, ast.FunctionDef):
            if item.name in methods and item.name in ("behind", *WANTED):
                raise Unsupported(f"{item.name} is there twice")
            methods[item.name] = item
    body = methods["behind"].body[1:]
    if [ast.unparse(node) for node in body] != [ast.unparse(node) for node in ast.parse(BEHIND).body]:
        raise Unsupported("behind")
    if [item.arg for item in methods["behind"].args.args] != ["self", "place", "block", "successor"]:
        raise Unsupported("the arguments of behind")
    for name, wanted in WANTED.items():
        there = [ast.unparse(node) for node in ast.walk(methods[name]) if isinstance(node, ast.stmt)]
        for statement in wanted:
            if there.count(statement) != 1:
                raise Unsupported(f"{name}: {statement}")
    chain = [ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "_CHAIN"]
    if len(chain) != 1 or not isinstance(chain[0], int):
        raise Unsupported("the length of a chain")
    return TEXT.replace("CHAIN", str(chain[0]))


TEXT = '''"""When an edge may go past a block whose values are used further on, as jump threading decides it.

Written by ``python -m pcc.proof.extract_behind_successor``. Do not edit:
change the pass and write it again. A block is a number.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Nat


class Names(Data):
    """Some blocks."""


@dataclass(frozen=True)
class NoName(Names):
    """None."""


@dataclass(frozen=True)
class Name(Names):
    first: Nat
    others: Names


class Blocks(Data):
    """The blocks of a function, each with its predecessors."""


@dataclass(frozen=True)
class NoBlock(Blocks):
    """No more."""


@dataclass(frozen=True)
class Block(Blocks):
    name: Nat
    before: Names
    rest: Blocks


def before(blocks: Blocks, place: Nat) -> Names:
    match blocks:
        case NoBlock():
            return NoName()
        case Block(name, names, rest):
            return names if name == place else before(rest, place)


def alone(names: Names) -> Bool:
    """Whether there is one."""
    match names:
        case NoName():
            return False
        case Name(_, others):
            match others:
                case NoName():
                    return True
                case Name(_, _):
                    return False


def first(names: Names) -> Nat:
    match names:
        case NoName():
            return 0
        case Name(one, _):
            return one


def behind(blocks: Blocks, place: Nat, block: Nat, successor: Nat, steps: Nat) -> Bool:
    match steps:
        case 0:
            return False
        case _:
            return True if place == successor else (
                False if place == block else alone(before(blocks, place)) and behind(blocks, first(before(blocks, place)), block, successor, steps - 1)
            )


def is_behind(blocks: Blocks, place: Nat, block: Nat, successor: Nat) -> Bool:
    """What the pass asks of each place where a value of ``block`` is used."""
    return behind(blocks, place, block, successor, CHAIN)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
