"""Read how the runtime makes a machine number of an object that need not be one.

``python -m pcc.proof.extract_checked_float`` reads ``py_float_to_f64_checked``
of ``py_obj_stubs.py`` and prints ``pcc/proof/checked_float_source.py``. A test
repeats this. ``ways.py`` goes through the function; the tables below belong to
what is trusted. A digest covers ``_unbox_expected_scalar`` of the code
generator, which asks for an error only after a zero and gives the reference to
the object back before that. After a change there, review it and run
``python -m pcc.proof.extract_checked_float --locks``.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.extract_keyword_words import digest
from pcc.proof.ways import RUNTIME, Unsupported, Ways, functions_of, written

FILE, NAME = "py_obj_stubs.py", "py_float_to_f64_checked"
CODEGEN = os.path.join(os.path.dirname(os.path.dirname(RUNTIME)), "frontends", "python", "codegen")
LOCKS = {
    "_unbox_expected_scalar": "2e10e817c3d405a9f7c38a81caab034e6ea4f85864e28a857a6d222a9bd17d71",
}
ASKS = {
    "ptr_is_null(o)": "none", "is_tagged_int(o)": "small",
    "tag == PY_TYPE_FLOAT": "real", "tag != PY_TYPE_INT": "(not whole)", "tag != PY_TYPE_BOOL": "(not truth)",
    "ptr_is_null(py_number_payload(o))": "(not within)", "ptr_is_null(pcc_capi_cext_type_for_object(o))": "(not foreign)",
    "py_err_occurred()": "failed",
}
HAPPENS = {
    "py_raise_type_named_error(cstr('must be real number, not '), o, cstr(''))": "Raise()",
    "value: float = py_float_to_f64(o)": "Convert()",
}
ANSWERS = {"0.0": "Zero()", "float(untag_int(o))": "Own()", "load_f64(o, 16)": "Own()", "value": "Converted()"}


def locks(codegen=CODEGEN):
    with open(os.path.join(codegen, "attr_load_lowering.py"), encoding="utf-8") as source:
        nodes = [node for node in ast.walk(ast.parse(source.read())) if isinstance(node, ast.FunctionDef) and node.name in LOCKS]
    if len(nodes) != len(LOCKS):
        raise Unsupported("attr_load_lowering.py")
    return {node.name: digest(node) for node in nodes}


def translate(root=RUNTIME, codegen=CODEGEN):
    for name, found in locks(codegen).items():
        if found != LOCKS[name]:
            raise Unsupported(f"{name}: review it, then run this module with --locks")
    ways = Ways(functions_of(root, FILE), ASKS, HAPPENS, quiet=("tag: int = load_i32(o, 8)",))
    text = HEADER + written(
        "checked", f"``{NAME}``.", ways.write(NAME, ANSWERS),
        ("none", "small", "real", "whole", "truth", "within", "foreign", "failed"),
    )
    ways.nothing_left()
    return text.replace("And[Bool, ", "And[Number, ")


HEADER = '''"""How the runtime makes a machine number of an object that need not be one, translated from its source.

Written by ``python -m pcc.proof.extract_checked_float``. Do not edit: change
the runtime and write it again. ``none``: there is no object, since what should
have made it failed; ``small``: a small int; ``real``, ``whole``, ``truth``: a
float, another int, a bool; ``within``: an instance that has one of these as
its value; ``foreign``: an object of a C type; ``failed``: an error is pending
after the conversion.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Number(Data):
    pass


@dataclass(frozen=True)
class Zero(Number):
    pass


@dataclass(frozen=True)
class Own(Number):
    """What the object itself holds."""


@dataclass(frozen=True)
class Converted(Number):
    """What the conversion gave."""


class Event(Data):
    pass


@dataclass(frozen=True)
class Raise(Event):
    """TypeError: the object is no number."""


@dataclass(frozen=True)
class Convert(Event):
    """``py_float_to_f64``: an int that is too large and a C type that refuses raise here."""
'''


if __name__ == "__main__":
    if "--locks" in sys.argv[1:]:
        for name, value in locks().items():
            print(f'    "{name}": "{value}",')
    else:
        sys.stdout.write(translate())
