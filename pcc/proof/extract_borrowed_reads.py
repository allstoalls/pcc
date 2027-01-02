"""Read how the runtime gives an object at its place without a reference, and lets a float there take a number.

``python -m pcc.proof.extract_borrowed_reads`` reads ``pcc_attr_borrow_alone``,
``pcc_field_borrow_alone`` and ``pcc_item_borrow_alone``, and the stores with
``_float_write_over`` beside them, and prints
``pcc/proof/borrowed_reads_source.py``. A test repeats this. ``ways.py`` goes
through the functions; the tables below belong to what is trusted. They name
the questions as extract_lone_field.py and extract_lone_list.py do for the
reads that count.
"""
from __future__ import annotations

import sys

from pcc.proof.extract_lone_field import BEYOND, CLASS, PLACE, SORT, TAG, UNLIKE
from pcc.proof.ways import RUNTIME, Ways, functions_of, written

FILES = ("py_class.py", "py_list.py", "py_obj_stubs.py")
NAMES = (
    "pcc_attr_borrow_alone", "pcc_field_borrow_alone", "pcc_item_borrow_alone", "_stores_are_plain",
    "pcc_attr_float_write_over", "pcc_field_float_write_over", "pcc_item_float_write_over", "pcc_float_write_over",
)
INSTANCE = {"ptr_is_null(inst)": "(not address)", "is_tagged_int(inst)": "(not address)"}
ALONE = {"pcc_gc_counts_alone()": "alone"}
FOUND = {"null()": "Nothing()"}
FIELD = {**FOUND, "load_ptr(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + place)": "There()"}
ATTRIBUTE = {**FOUND, "load_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(site, 16) * C_POINTER_SIZE)": "There()"}
ITEM = {**FOUND, "load_ptr(items, i * C_POINTER_SIZE)": "There()"}
LIST, TUPLE = "tag == PY_TYPE_LIST", "tag == PY_TYPE_TUPLE"
SAID = {"0": "No()", "1": "Yes()", "pcc_float_write_over(held, value)": "Try()"}
PLAIN = {
    "load_i32(global_addr('pcc_class_store_hooks'), 0)": "some_hook", "_class_may_hook_stores(cls)": "hooked",
}


def translate(root=RUNTIME):
    functions = {}
    for file in FILES:
        found = functions_of(root, file)
        functions.update({name: found[name] for name in NAMES if name in found})
    parts = []

    def add(name, about, function, ways, answers, questions):
        parts.append(written(name, about, ways.write(function, answers), questions))
        ways.nothing_left()

    add("attribute", "``pcc_attr_borrow_alone``.", "pcc_attr_borrow_alone", Ways(functions, {
        "_site_knows(o, site)": "knows", "_site_learns(o, name, site)": "learns",
        "load_i32(site, 12) != _ATTR_RES_FIELD": "(not field)",
    }, {}), ATTRIBUTE, ("knows", "learns", "field"))
    add("field", "``pcc_field_borrow_alone``.", "pcc_field_borrow_alone", Ways(functions, {
        **ALONE, **INSTANCE, **SORT, **BEYOND, **PLACE, UNLIKE: "unlike",
    }, {}, quiet=(TAG.format("inst"), CLASS.format("inst"), "place: int = idx * C_POINTER_SIZE")), FIELD, (
        "alone", "address", "plain", "below", "beyond", "negative", "outside", "unlike", "some_hook", "hooked"))
    add("item", "``pcc_item_borrow_alone``.", "pcc_item_borrow_alone", Ways(functions, {
        **ALONE, "ptr_is_null(box)": "(not address)", "is_tagged_int(box)": "(not address)", "is_tagged_int(index)": "number",
        "load_i32(box, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING": "leaving", LIST: "listed", TUPLE: "fixed",
        "i < 0": "negative", "pcc_item_borrow_alone: i < 0 or i >= length": "(before if negative else after)",
    }, {}, quiet=(
        TAG.format("box"), "length: int = 0", "items = null()", "length = load_i64(box, PYLISTOBJECT_LENGTH_OFFSET)",
        "items = load_ptr(box, PYLISTOBJECT_ITEMS_OFFSET)", "length = load_i64(box, PYTUPLEOBJECT_LEN_OFFSET)",
        "items = ptr_add(box, PYTUPLEOBJECT_ITEMS_OFFSET)", "i: int = untag_int(index)", "i = i + length",
    )), ITEM, ("alone", "address", "number", "leaving", "listed", "fixed", "negative", "before", "after"))
    add("plain", "``_stores_are_plain``.", "_stores_are_plain", Ways(functions, PLAIN, {}, quiet=(CLASS.format("inst"),)), {
        "0": "No()", "ptr_is_null(_instance_fields_dict(inst, cls))": "No() if dict else Yes()",
    }, ("some_hook", "hooked", "dict"))
    for name, function, owner in (("write_attribute", "pcc_attr_float_write_over", "o"), ("write_field", "pcc_field_float_write_over", "inst")):
        read = "pcc_attr_borrow_alone(o, name, site)" if owner == "o" else "pcc_field_borrow_alone(inst, idx, name)"
        add(name, f"``{function}``.", function, Ways(functions, {
            "ptr_is_null(held)": "(not there)", f"_stores_are_plain({owner})": "stores",
        }, {}, quiet=(f"held = {read}",)), SAID, ("there", "stores"))
    add("write_item", "``pcc_item_float_write_over``.", "pcc_item_float_write_over", Ways(functions, {
        "ptr_is_null(held)": "(not there)", "load_i32(box, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_LIST": "(not listed)",
    }, {}, quiet=("held = pcc_item_borrow_alone(box, index)",)), SAID, ("there", "listed"))
    add("write_over", "``pcc_float_write_over``; ``one`` when the count is that.", "pcc_float_write_over", Ways(functions, {
        "ptr_is_null(held)": "(not there)", "is_tagged_int(held)": "small", "load_i32(held, 8) != PY_TYPE_FLOAT": "(not real)",
        "load_i32(held, 12) & PY_FLAG_IMMORTAL": "lasting", "load_i64(held, 0) != 1": "(not one)",
    }, {"store_f64(held, 16, value)": "Write()"}), SAID, ("there", "small", "real", "lasting", "one"))
    return (HEADER + "".join(parts)).replace("And[Bool, ", "And[Answer, ")


HEADER = '''"""How the runtime gives an object at its place without a reference, translated from its source.

Written by ``python -m pcc.proof.extract_borrowed_reads``. Do not edit: change
the runtime and write it again. ``alone``: the process has one thread, and no
barrier; the other names are those of lone_field_source.py and
lone_list_source.py, with ``number`` for an index that is a small int and
``fixed`` for a tuple.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Answer(Data):
    pass


@dataclass(frozen=True)
class Nothing(Answer):
    """NULL: the ordinary read has to decide."""


@dataclass(frozen=True)
class There(Answer):
    """What the place holds, without a reference."""


@dataclass(frozen=True)
class No(Answer):
    pass


@dataclass(frozen=True)
class Yes(Answer):
    pass


@dataclass(frozen=True)
class Try(Answer):
    """What ``pcc_float_write_over`` says of the object there."""


class Event(Data):
    pass


@dataclass(frozen=True)
class Write(Event):
    """The float has the new number."""
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
