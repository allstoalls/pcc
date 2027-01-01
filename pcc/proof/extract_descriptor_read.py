"""Read what ``o.name`` does where the class has a data descriptor for the name: at a place that knows it, and in the ordinary lookup.

``python -m pcc.proof.extract_descriptor_read`` reads ``_descriptor_read_at`` of
``py_class.py`` and ``pcc_obj_getattr_by_record`` of ``py_obj_ops_dispatch.py``
with the functions that this goes through, and prints
``pcc/proof/descriptor_read_source.py``. A test repeats this. ``ways.py`` goes
through the functions; the tables below belong to what is trusted.

Known here: the process has one thread, the object is an instance whose class
has the record of a data descriptor for this name, which was found by a lookup
that asked what comes before the class (``attr_site.py``), and no field has
the name. ``answers``: the descriptor has a ``__get__``, and calling it is an
event. Without one nothing runs, and both ways go on to the whole lookup.
"""
from __future__ import annotations

import ast
import copy
import os
import sys

from pcc.proof.ways import RUNTIME, Ways, events, functions_of, put, statements, written

CLASSES, READER, TUPLES, GETTER = "py_class.py", "py_obj_ops_dispatch.py", "py_tuple.py", "collections.py"
EVENTS = (
    ("Get", "``__get__`` of the descriptor, or the getter of a property, runs with the object. The descriptor is held meanwhile."),
    ("Hook", "After an AttributeError the class's ``__getattr__`` answers, if it has one."),
    ("Context", "The AttributeError gets the object and the name."),
    ("Held", "The item gets one more owner, which a small int does not need."),
    ("Raise", "IndexError."),
    ("Whole", "The lookup goes on: the descriptor has no ``__get__`` and only answers for stores."),
    ("Again", "The ordinary lookup, from its start."),
)
QUESTIONS = ("getter", "item", "answers", "gave", "hooked")
ITEM_QUESTIONS = ("holds", "small", "negative", "past", "plain", "counted")
LIBRARY = os.path.join(os.path.dirname(os.path.dirname(RUNTIME)), "stdlib")


def by_default(function):
    """The function for the callers that leave out its last argument."""
    function = copy.deepcopy(function)
    (left_out,), last = function.args.defaults, function.args.args.pop()
    function.args.defaults, function.body = [], put(function.body, {last.arg: left_out})
    return function


def read(root):
    reader, functions = functions_of(root, READER), functions_of(root, CLASSES)
    functions["_instance_getattr_default_body"] = by_default(functions["_instance_getattr_default_body"])
    return {**functions, **{name: reader[name] for name in ("pcc_obj_getattr_by_record", "_py_obj_getattr_impl")}}


def at_place(functions):
    return Ways(functions, {
        "_is_tuple_getter(load_ptr(site, 16))": "getter", "ptr_is_null(item)": "(not item)", "ptr_is_null(descriptor)": False,
        "ptr_is_null(value)": "(not gave)", "py_err_occurred()": "answers", "ptr_is_null(result)": "(not hooked)",
    }, {
        "value = _descriptor_call_get(descriptor, o, cls)": "Get()", "result = _descriptor_read_failed(o, cls, name, null(), null())": "Hook()",
        "pcc_attribute_error_context(o, name)": "Context()",
    }, quiet=(
        "item = _tuple_item_alone(o, load_ptr(site, 16))", "cls = load_ptr(site, 0)", "descriptor = _attr_res_hold(site)", "py_decref(descriptor)",
    ), stops={"return pcc_obj_getattr_by_record(o, name, site)": ("again", "Again()")})


def ordinary(functions):
    kinds = {f"kind == _ATTR_RES_{kind}": False for kind in ("FIELD", "METHOD", "CLASS_ATTR", "ABSENT", "MODULE_ABSENT")}
    return Ways(functions, {
        # What attr_load.py says of such a record.
        "pcc_obj_getattr_by_record: ptr_is_null(result)": True,
        "ptr_is_null(o)": False, "ptr_is_null(name)": False, "_cstr_is_dunder_class(name) != 0 and _answers_dunder_class(o) == 0": False, "is_tagged_int(o)": False,
        "atomic_load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0, 'relaxed')": False,
        "tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE)": True,
        "_ptr_is_instance(o)": True, "ptr_is_null(cls)": False, "member != 0": False, "_instance_exc_member(cls, name)": False,
        "_no_getattribute_known(cls)": True, "ptr_is_null(null())": True, "field_fallback_rooted != 0": False, "field_fallback_rooted == 0": True,
        "ptr_is_null(entry) != 0 or load_i32(entry, 12) == _ATTR_RES_DATA_DESCRIPTOR": True, "empty_index >= 0": False, "ptr_is_null(entry)": False,
        **kinds, "kind == _ATTR_RES_DATA_DESCRIPTOR": True, "ptr_is_null(hit_descriptor)": False, "ptr_is_null(got_hit)": "(not gave)", "py_err_occurred()": "answers",
        "ptr_is_null('hooked')": "(not hooked)", "ptr_is_null('whole')": False,
    }, {
        "got_hit = _descriptor_call_get(hit_descriptor, o, cls)": "Get()", "_attribute_error_context(o, name)": "Context()",
    }, quiet=(
        "result = pcc_class_attr_load_at(o, name, null(), null(), site)",
        'tag: int = load_i32(o, 8)',
        'cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))',
        'member: int = _builtin_member_code(cls, name)',
        'epoch: int = _class_attr_cache_epoch()',
        'field_fallback_rooted: int = 0',
        'entry = _attr_res_find_any(cls, name)',
        'empty_index: int = _lookup_field_index(cls, name)',
        'kind: int = load_i32(entry, 12)',
        'hit_descriptor = _attr_res_hold(entry)', "py_decref(hit_descriptor)",
        "_attr_res_note_asked(cls, name, epoch)",
    ), into=("_py_obj_getattr_impl", "py_instance_getattr", "_instance_getattr_default", "_instance_getattr_default_body"), substitutions=("null()", "0"), stops={
        "return _descriptor_read_failed(o, cls, name, null(), null(), 0)": ("hooked", "Hook()"),
        "outcome_epoch: int = _class_attr_cache_epoch()": ("whole", "Whole()"),
    })



def item_alone(functions):
    """``_tuple_item_alone``: the first field of a getter is its number."""
    return Ways(functions, {
        "ptr_is_null(items)": "(not holds)", "is_tagged_int(number)": "small", "index < 0": "negative", "index >= load_i64(items, PYTUPLEOBJECT_LEN_OFFSET)": "past",
        "is_tagged_int(item)": ("plain", "Held()"), "pcc_gc_retain_alone(item)": ("counted", "Held()"),
    }, {}, quiet=(
        "items = py_tuple_payload(o)", "number = load_ptr(getter, PYINSTANCEOBJECT_FIELDS_OFFSET)", "index: int = untag_int(number)",
        "item = load_ptr(items, PYTUPLEOBJECT_ITEMS_OFFSET + index * C_POINTER_SIZE)",
    ))


def item_read(root):
    """``py_tuple_getitem`` of the tuple that the object holds, with a small int that is not negative."""
    return Ways(functions_of(root, TUPLES), {
        "ptr_is_null(tuple_ptr)": False, "load_i32(tuple_ptr, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE": False, "i < 0": False, "i >= tuple_len": "past",
    }, {"py_incref(v)": "Held()", "py_raise_owned(py_exc_new(5, cstr('tuple index out of range')))": "Raise()"}, quiet=(
        "tuple_len: int = load_i64(tuple_ptr, PYTUPLEOBJECT_LEN_OFFSET)", "slot_offset: int = PYTUPLEOBJECT_ITEMS_OFFSET + i * 8",
        "v = pcc_gc_load_ptr(tuple_ptr, ptr_add(tuple_ptr, slot_offset))",
    ))


#: The class whose instances ``_is_tuple_getter`` knows, up to its other methods.
GETTER_CLASS = """
__slots__ = ('_index', '__doc__')
def __init__(self, index, doc, /):
    self._index = index
    self.__doc__ = doc
def __get__(self, instance, owner=None, /):
    if instance is None:
        return self
    if not isinstance(instance, tuple):
        raise TypeError(f"descriptor for index '{self._index}' for tuple subclasses doesn't apply to '{type(instance).__name__}' object")
    return _tuple_field(instance, self._index)
"""
IS_GETTER = """
tag: int = load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET)
if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
    return 0
return ptr_eq(load_ptr(descriptor, PYINSTANCEOBJECT_CLS_OFFSET), global_load_ptr('pcc_tuple_getter_class'))
"""


def lines(body):
    return [ast.unparse(node) for node in body]


def getters_as_modelled(root, library):
    """Only ``_tuplegetter`` of collections is marked, its ``__get__`` reads the item with its number, and nothing else marks a class."""
    with open(os.path.join(library, GETTER), encoding="utf-8") as handle:
        module = ast.parse(handle.read(), GETTER)
    (getter,) = (node for node in module.body if isinstance(node, ast.ClassDef) and node.name == "_tuplegetter")
    wanted = lines(ast.parse(GETTER_CLASS).body)
    marks = [ast.unparse(node) for node in ast.walk(module) if isinstance(node, ast.Call) and ast.unparse(node.func) == "_note_tuple_getter"]
    classes, tuples = functions_of(root, CLASSES), functions_of(root, TUPLES)
    return (
        lines(statements(getter))[:len(wanted)] == wanted and marks == ["_note_tuple_getter(_tuplegetter)"]
        and lines(statements(tuples["py_tuple_field"])) == ["return py_tuple_getitem(py_tuple_payload(value), i)"]
        and lines(statements(classes["_is_tuple_getter"])) == lines(statements_of(IS_GETTER))
        and [name for name, function in classes.items() if "global_store_ptr('pcc_tuple_getter_class'" in ast.unparse(function)] == ["py_class_note_tuple_getter"]
    )


def statements_of(text):
    """Statements of a function, which can return."""
    return ast.parse("def body():\n" + "".join(f"    {line}\n" for line in text.strip("\n").split("\n"))).body[0].body


HEAD = '''"""What reading an attribute does where the class has a data descriptor for the name, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_descriptor_read``. Do not edit: change
the runtime and write it again. The answer is whether the read has a value, the
list what happens. ``getter``: the descriptor is that of a field of a namedtuple.
``item``: ``_tuple_item_alone`` gave its item. ``answers``: the descriptor has a
``__get__``. ``gave``: that returned a value. ``hooked``: the class's
``__getattr__`` did, after an AttributeError.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
'''


def translate(root=RUNTIME, library=LIBRARY):
    functions = read(root)
    place, whole, short, long = at_place(functions), ordinary(functions), item_alone(functions), item_read(root)
    text = HEAD + events(EVENTS) + written("at_place", "``_descriptor_read_at``.", place.write(
        "_descriptor_read_at", {"item": "True", "value": "True", "result": "hooked", "'again'": "True"}), QUESTIONS)
    text += written("ordinary", "``pcc_obj_getattr_by_record``, with the functions that it goes through.", whole.write(
        "pcc_obj_getattr_by_record", {"got_hit": "True", "'hooked'": "hooked", "'whole'": "True"}), QUESTIONS)
    text += written("item_alone", "``_tuple_item_alone``: whether it gives the item with the getter's number.", short.write(
        "_tuple_item_alone", {"item": "True", "null()": "False"}), ITEM_QUESTIONS)
    text += written("item_read", "``py_tuple_getitem`` for that number, when it is a small int and not negative.", long.write(
        "py_tuple_getitem", {"v": "True", "null()": "False"}), ITEM_QUESTIONS)
    for ways in (place, whole, short, long):
        ways.nothing_left()
    return text + f'''

def getters_as_modelled() -> Bool:
    """The marked class is that of the fields of namedtuples, and its ``__get__`` is ``item_read`` for an instance of a subclass of tuple."""
    return {getters_as_modelled(root, library)}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
