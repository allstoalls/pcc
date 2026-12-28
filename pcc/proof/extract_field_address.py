"""Read which addresses instsimplify takes for not null.

``python -m pcc.proof.extract_field_address`` reads ``_FIELDS`` and the test in
``_addresses_in_objects`` from ``pcc/ir/optimization/instsimplify.py`` and
prints ``pcc/proof/field_address_source.py``. A test repeats this.

This translator is trusted. It checks that an address counts only when it is
a stack slot or lies ``0 < offset < _FIELDS`` bytes behind a pointer.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1] / "ir/optimization/instsimplify.py"
WANTED = """
names: set[str] = set()
for line in fn_text.splitlines():
    if "alloca " in line:
        slot = _STACK_SLOT_RE.match(line)
        if slot is not None:
            names.add(slot.group("result"))
    elif "getelementptr " in line:
        field = _FIELD_ADDRESS_RE.match(line)
        if field is not None and 0 < int(field.group("offset")) < _FIELDS:
            names.add(field.group("result"))
return names
"""


class Unsupported(ValueError):
    pass


def translate(text: str | None = None) -> str:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8") if text is None else text)
    limit = [node.value for node in tree.body if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "_FIELDS"]
    if len(limit) != 1 or ast.unparse(limit[0]) != "1 << 32":
        raise Unsupported("_FIELDS")
    found = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_addresses_in_objects"]
    if len(found) != 1 or [ast.dump(node) for node in found[0].body[1:]] != [ast.dump(node) for node in ast.parse(WANTED).body]:
        raise Unsupported("_addresses_in_objects")
    return TEXT


TEXT = '''"""The addresses that are not null, translated from the optimizer's source.

Written by ``python -m pcc.proof.extract_field_address``. Do not edit: change the
optimizer and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def of_a_field(offset: Nat) -> Bool:
    """Whether a constant offset behind a pointer is taken for that of a field."""
    return 0 < offset and offset < 4294967296
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
