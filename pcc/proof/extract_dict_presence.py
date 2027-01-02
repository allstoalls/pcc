"""Read how a dict of the only thread gives a value, and how it says that it has a key.

``python -m pcc.proof.extract_dict_presence`` reads ``_dict_value_alone``,
``_dict_has_alone`` and ``py_dict_contains`` of ``py_dict.py`` and prints
``pcc/proof/dict_presence_source.py``. A test repeats this. ``ways.py`` goes
through the functions; the tables below belong to what is trusted: both
functions make the same call of the probe, and both look at the value of the
entry that it names.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import RUNTIME, Unsupported, Ways, functions_of, statements, written

FILE = "py_dict.py"
#: What the probe found, and whether an insert would have room where it ended.
PROBED = {"ix < 0": "(not entry)", "ix == -1": "absent", "load_i64(insert_slot, 0) >= 0": "room"}
VALUE = "load_ptr(load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET), ix * DICTENTRY_SIZE + DICTENTRY_VALUE_OFFSET)"
SLOT = "insert_slot = stack_alloc(8)"
PROBE = "ix: int = _dict_probe_fast0(d, key, kind, h, insert_slot, {})"
ANSWERS = {"-1": "Ask()", "0": "No()", "1": "Yes()"}
#: The question of a key whose hash runs no code of the program, and then the lookup that it was.
CONTAINS = """
if not _ptr_is_dict(d):
    return py_obj_contains(d, key) if _is_typed_receiver(d) != 0 else 0
if ptr_is_null(key) != 0:
    return 0
kind: int = _dict_fast0_key_kind(key)
if kind != 0 and pcc_gc_counts_alone() != 0:
    has: int = _dict_has_alone(d, key, kind, _dict_fast0_hash(key, kind))
    if has >= 0:
        return has
value = py_dict_get(d, key)
if ptr_is_null(value) != 0:
    return 0
py_decref(value)
return 1
"""
#: The lookup begins with the same questions and the same probe.
FIND = """
kind: int = _dict_fast0_key_kind(key)
if kind != 0:
    result_slot = stack_alloc(8)
    store_ptr(result_slot, 0, null())
    status: int = -1
    if pcc_gc_counts_alone() != 0:
        status = _dict_value_alone(d, key, kind, _dict_fast0_hash(key, kind), 0, result_slot)
"""


def translate(root=RUNTIME):
    functions = functions_of(root, FILE)
    if "\n".join(map(ast.unparse, statements(functions["py_dict_contains"]))) != CONTAINS.strip("\n"):
        raise Unsupported("py_dict_contains")
    begins = ast.unparse(ast.Module(statements(functions["_dict_find"])[:2], []))
    if not begins.startswith(FIND.strip("\n")):
        raise Unsupported("_dict_find")
    found = Ways(functions, {
        **PROBED, "ptr_is_null(value)": "(not bound)", "is_tagged_int(value)": "small",
        "pcc_gc_retain_alone(value)": ("counted", "Up()"),
    }, {}, quiet=(SLOT, PROBE.format("length"), f"value = {VALUE}", "store_ptr(result_slot, 0, value)"))
    has = Ways(functions, {**PROBED, f"ptr_is_null({VALUE})": "(not bound)"}, {}, quiet=(SLOT, PROBE.format("0")))
    text = HEADER + written(
        "found", "``_dict_value_alone``.", found.write("_dict_value_alone", ANSWERS),
        ("entry", "absent", "room", "bound", "small", "counted"),
    ) + written("has", "``_dict_has_alone``.", has.write("_dict_has_alone", ANSWERS), ("entry", "absent", "room", "bound"))
    found.nothing_left()
    has.nothing_left()
    return text.replace("And[Bool, ", "And[Answer, ")


HEADER = '''"""How a dict of the only thread gives a value and says that it has a key, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_dict_presence``. Do not edit: change
the runtime and write it again. ``entry``: the probe ends at an entry with the
key; ``absent``: it ends where the dict has none, and an insert has ``room``
there; ``bound``: the entry has a value, which is ``small`` (an immediate) or
is ``counted``: this thread can take one more reference.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Answer(Data):
    pass


@dataclass(frozen=True)
class Yes(Answer):
    pass


@dataclass(frozen=True)
class No(Answer):
    pass


@dataclass(frozen=True)
class Ask(Answer):
    """The rooted lookup has to decide."""


class Event(Data):
    pass


@dataclass(frozen=True)
class Up(Event):
    """The value has one reference more."""
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
