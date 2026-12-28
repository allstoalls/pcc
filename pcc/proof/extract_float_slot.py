"""Read how a local of the running function gets another float.

``python -m pcc.proof.extract_float_slot`` reads ``py_float_store_local`` of
``py_obj_stubs.py`` and prints ``pcc/proof/float_slot_source.py``. A test repeats
this. ``ways.py`` goes through the function; the tables below belong to what is
trusted. A digest covers what the proof takes for granted of the others: that
``py_float_update_local`` reads both numbers before it stores the result, that
the code generator passes the slot's own flag and sets it afterwards, and which
slots it takes. After a change there, review it and run this module with
``--locks``.
"""
from __future__ import annotations

import os
import sys

from pcc.proof.extract_keyword_words import digest
from pcc.proof.ways import RUNTIME, Unsupported, Ways, events, functions_of, statements, written

FILE, STORE = "py_obj_stubs.py", "py_float_store_local"
CODEGEN = os.path.join(os.path.dirname(os.path.dirname(RUNTIME)), "frontends", "python", "codegen")
LOCKS = {
    "py_float_update_local": "f9298bc806fddf351c5c2cb713b27b0bf2120bcb3d03e37ddc7ad0c9171faea0",
    "py_float_from_f64": "c7091c5e27071eb403d9122d2b1cca3d88e6781ea4de54c1202658ac949b956d",
    "_emit_owned_word": "e5d65e359dbf95c3bb5fedf737730d99e328a8e6ac5ff1fbde641887a6bd5073",
    "emit_float_tree_store": "9d3c61ddddc4a8144f42d19b1d16590be5a51fdc11bcd68392dffa5553ce3317",
    "emit_float_update": "04f1059b72733ce472cde1f2bab706f194d5a4bb442f430331bd2e3f9c7142c0",
    "_stored_local_slot": "6c9aba666f9fc1ced0121b499087e2797257b23aef654eaca5faef615cca63b1",
    "_updated_local_slot": "4350fa5fa9bf84ce58f2addea1fbdf11a02bac29a70490809fde4fadc2aa2a52",
    "_emit_float_assignment": "0f15472f653810422e89ec063c15d20bc565b5d43b9b54e1948b6101b214ad53",
}


def store(functions):
    ways = Ways(functions, {
        "owned": "owned", "ptr_is_null(held)": "(not some)", "is_tagged_int(held)": "small", "load_i32(held, 8) == PY_TYPE_FLOAT": "exact",
        "load_i32(held, 12) & PY_FLAG_IMMORTAL": "forever", "atomic_load_i64(held, 0, 'acquire') == 1": "alone", "ptr_is_null(made)": "(not made)",
    }, {"store_f64(held, 16, value)": "Write()", "store_ptr(slot, 0, made)": "Put()", "py_decref(held)": "Drop()"},
        quiet=("held = load_ptr(slot, 0)", "made = py_float_from_f64(value)"))
    return ways


def reviewed(runtime, codegen):
    """The functions around it, by the digests of their code."""
    found = {**functions_of(codegen, "float_tree_lowering.py"), **functions_of(codegen, "assignment_statement_lowering.py")}
    digests = {}
    for name in ("py_float_update_local", "py_float_from_f64"):
        digests[name] = digest(bare(functions_of(runtime, FILE)[name]))
    for name in ("_emit_owned_word", "emit_float_tree_store", "emit_float_update", "_stored_local_slot", "_updated_local_slot", "_emit_float_assignment"):
        digests[name] = digest(bare(found[name]))
    return digests


def bare(function):
    function.body = statements(function)
    return function


def translate(runtime=RUNTIME, codegen=CODEGEN):
    changed = [name for name, value in reviewed(runtime, codegen).items() if LOCKS.get(name) != value]
    if changed:
        raise Unsupported("changed since the review: " + ", ".join(changed))
    ways = store(functions_of(runtime, FILE))
    text = HEADER + written("store", f"``{STORE}``.", ways.write(STORE, {"0": "True", "-1": "False"}), QUESTIONS)
    ways.nothing_left()
    return text


QUESTIONS = ("owned", "some", "small", "exact", "forever", "alone", "made")
HEADER = '''"""How a local of the running function gets another float, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_float_slot``. Do not edit: change the
runtime and write it again. The function answers yes, or no with an error, and
the list of what it did. The questions:

``owned``: the slot has a reference to what it holds; ``some``: that is not NULL;
``small``: it is an immediate; ``exact``: its type is float; ``forever``: it is
never freed; ``alone``: its count is 1; ``made``: there is memory for another float.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
''' + events((
    ("Write", "The float that the slot holds has the new value."),
    ("Put", "The slot holds a new float with that value and the one reference to it."),
    ("Drop", "What the slot held has one reference less."),
))


if __name__ == "__main__":
    if "--locks" in sys.argv[1:]:
        for name, value in reviewed(RUNTIME, CODEGEN).items():
            print(f'    "{name}": "{value}",')
    else:
        sys.stdout.write(translate())
