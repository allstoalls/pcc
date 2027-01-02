"""Read over which instructions the functional layer takes back a count.

``CountedObjects.release`` writes no code when the block has retained the value
before and only read since: ``take_back`` removes that ``retain``. Run
``python -m pcc.proof.extract_taken_back`` to print
``pcc/proof/taken_back_source.py``. A test repeats this. The translator knows
which instructions of PCC IR only read, and it goes through the instructions of
the calls that may stand in between, which it lets the source emit.

This translator is trusted.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

from pcc.ir import objects
from pcc.ir.compat import ir
from pcc.ir.functional import primitives
from pcc.ir.functional.runtime import FunctionalRuntime
from pcc.ir.managed import I64
from pcc.proof.source_shape import Unsupported, body, definition, places

SOURCE = Path(objects.__file__)

#: Instructions without an effect on memory. A call and a store are none of them.
READERS = frozenset((
    "icmp", "fcmp", "and", "or", "xor", "add", "sub", "mul", "shl", "lshr", "ashr", "zext", "sext", "trunc", "ptrtoint", "inttoptr",
    "bitcast", "getelementptr", "load", "select", "phi",
))
GUARD = """
if not isinstance(value, ir.Constant) and not self.take_back(builder.block, value):
    builder.call(self.helper("release", ir.VoidType(), [I64], emit), [value])
"""
TAKE_BACK = """
retain = f"@{self.prefix}retain(i64 "
harmless = PLACE_harmless
records = block._instrs
for index in range(len(records) - 1, max(-1, len(records) - PLACE_window), -1):
    name, text = records[index].opname, records[index].text
    if name == "call":
        if f"{retain}{value})" in text:
            del records[index], block._text_lines[index]
            return True
        if not any(item in text for item in harmless):
            return False
    elif name not in READS:
        return False
return False
"""


def helpers():
    """The instructions of each helper that may stand in between, by its name."""
    module = ir.Module("taken_back")
    runtime = FunctionalRuntime(module, "counted.", None, None)
    program = ir.Function(module, ir.FunctionType(ir.VoidType(), [I64, I64]), "program")
    builder = ir.IRBuilder(program.append_basic_block("entry"))
    primitives.has_tag(runtime, builder, *program.args)
    builder.ret_void()
    return {"has_tag": [item.opname for block in runtime.helpers["has_tag"].blocks for item in block.instructions]}


def translate(source=SOURCE, emitted=helpers):
    tree = ast.parse(Path(source).read_text("utf-8"))
    places(body(definition(tree, "CountedObjects", "release"))[-1:], GUARD, "release")
    found = places(body(definition(tree, "CountedObjects", "take_back")), TAKE_BACK, "take_back")
    reads = [node.value for node in tree.body if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "READS"]
    if len(reads) != 1 or not isinstance(reads[0], ast.Call) or ast.unparse(reads[0].func) != "frozenset":
        raise Unsupported("READS")
    unknown = set(ast.literal_eval(reads[0].args[0])) - READERS
    if unknown:
        raise Unsupported("take_back passes over " + ", ".join(sorted(unknown)))
    steps = []
    for item in found["harmless"].elts:
        text = ast.unparse(item)
        if text == "retain":
            steps.append("one_more")
            continue
        name = text.removeprefix("f'@{self.prefix}").removesuffix("('")
        if set(emitted().get(name, ["call"])) - READERS - {"br", "cbranch", "ret", "switch"}:
            raise Unsupported(f"take_back passes over a call of {text}")
        steps.append("only_read")
    return HEADER + "\n\n".join(CASES[step] for step in dict.fromkeys(["only_read", *steps])) + AFTER.format(
        cases="".join(DOES[step] for step in dict.fromkeys(["only_read", *steps])))


HEADER = '''"""What may stand between a ``retain`` and the release that takes it back.

Written by ``python -m pcc.proof.extract_taken_back``. Do not edit: change the
compiler and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.heap_safety import Acquire, Heap, perform
from pcc.proof.runtime import Data, Nat


class Between(Data):
    pass


'''
CASES = {
    "only_read": '''@dataclass(frozen=True)
class Reads(Between):
    """An instruction, or a call of a helper, that changes no memory."""
''',
    "one_more": '''@dataclass(frozen=True)
class RetainsToo(Between):
    """Another ``retain``, maybe of the same object."""
    v: Nat
''',
}
DOES = {
    "only_read": "        case Reads():\n            return h\n",
    "one_more": "        case RetainsToo(v):\n            return perform(h, Acquire(v))\n",
}
AFTER = '''

def does(h: Heap, step: Between) -> Heap:
    match step:
{cases}'''


if __name__ == "__main__":
    sys.stdout.write(translate())
