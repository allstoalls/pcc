"""Read where the stores go that fill a constant number of bytes on x86-64.

``python -m pcc.proof.extract_filled_bytes`` reads ``_store_place`` and
``_filled`` from ``pcc/backend/self_backend_x86_mir_emit.py`` and prints
``pcc/proof/filled_bytes_source.py``. A test repeats this.

This translator is trusted. The functions must have the statements below. That
``movups`` stores 16 bytes from its address on, and ``xorps`` of a register
with itself makes them zero, is what the instructions mean.
"""
from __future__ import annotations

import ast
from pathlib import Path
import sys

SOURCE = Path(__file__).resolve().parents[1] / "backend/self_backend_x86_mir_emit.py"
WANTED = {
    "_store_place": """
return filled if filled + 16 <= count else count - 16
""",
    "_filled": """
if byte & 255 or count < 16:
    return x64._fill_address_with_byte("r11", count, byte)
lines = ["  xorps xmm0, xmm0"]
filled = 0
while filled < count:
    place = _store_place(filled, count)
    lines.append(f"  movups XMMWORD PTR [r11 + {place}], xmm0")
    filled = place + 16
return lines
""",
}


class Unsupported(ValueError):
    pass


def translate(text: str | None = None) -> str:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8") if text is None else text)
    for name, wanted in WANTED.items():
        found = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name]
        if len(found) != 1:
            raise Unsupported(name)
        body = found[0].body[1:] if ast.get_docstring(found[0]) else found[0].body
        if [ast.dump(node) for node in body] != [ast.dump(node) for node in ast.parse(wanted).body]:
            raise Unsupported(name)
    return TEXT


TEXT = '''"""The stores that fill a constant number of bytes, translated from the backend's source.

Written by ``python -m pcc.proof.extract_filled_bytes``. Do not edit: change the
backend and write it again.
"""
from __future__ import annotations

from pcc.proof.prelude import monus
from pcc.proof.runtime import Bool, Nat


def store_place(filled: Nat, count: Nat) -> Nat:
    """Where the next store of 16 bytes goes."""
    return filled if filled + 16 <= count else monus(count, 16)


def stored(turns: Nat, filled: Nat, count: Nat, byte: Nat) -> Bool:
    """Whether one of the next ``turns`` stores writes this byte."""
    match turns:
        case 0:
            return False
        case _:
            if filled < count:
                if store_place(filled, count) <= byte and byte < store_place(filled, count) + 16:
                    return True
                return stored(turns - 1, store_place(filled, count) + 16, count, byte)
            return False
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
