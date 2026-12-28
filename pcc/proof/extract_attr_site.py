"""Read how a place of a compiled program keeps the record of an attribute.

``python -m pcc.proof.extract_attr_site`` checks the functions of ``py_class.py``
that take a place, the entries that a program calls and the compiler's calls of
them against the texts below, and prints ``pcc/proof/attr_site_source.py``. A
test repeats this.

This translator is trusted. ``TEXTS`` has the statements and ``MODEL`` what they
mean; any other text is refused.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.extract_attr_load import CONSTANTS, READER, RUNTIME, SOURCE, callers, functions_in, lines, module_of, numbers_in, texts
from pcc.proof.ways import Unsupported, Ways, functions_of, written

MAKER = "py_class_create.py"
DICTS = "py_dict.py"
PACKAGE = os.path.dirname(os.path.dirname(RUNTIME))
COMPILER = os.path.join("ir", "ir.py")
NAMES = os.path.join("frontends", "python", "codegen", "runtime_abi.py")
#: The entries for ``value.name``, with the function that each calls when the place does not answer.
ENTRIES = {
    "py_obj_getattr": (READER, "o, name"), "py_obj_load_method": (MAKER, "obj, name, out_self"),
    "py_obj_setattr": (READER, "o, name, v"), "py_obj_method_has_native_entry": (MAKER, "obj, name, entry"),
}

TEXTS = {
    "_attr_res_at": '''
if ptr_is_null(site) == 0 and ptr_eq(load_ptr(site, 0), cls) != 0 and load_i32(site, 8) == _class_attr_cache_epoch():
    return site
entry = _attr_res_find_any(cls, name)
if ptr_is_null(entry) != 0 or load_i32(entry, 36) & asked != asked:
    return null()
if ptr_is_null(site) == 0:
    offset: int = 0
    while offset < _ATTR_RES_HEAD_SIZE:
        store_i64(site, offset, load_i64(entry, offset))
        offset = offset + 8
return entry
''',
    "_site_knows": '''
if pcc_gc_counts_alone() == 0 or ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
    return 0
tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
    return 0
if ptr_eq(load_ptr(site, 0), load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET)) == 0:
    return 0
return 1 if load_i32(site, 8) == _class_attr_cache_epoch() else 0
''',
    "_own_value_at_place": '''
own = _instance_dict_of(o, load_ptr(site, 0))
if ptr_is_null(own) != 0 or load_i32(own, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT:
    return null()
return pcc_dict_value_at_place(own, load_ptr(site, _SITE_OWN_KEY), (load_i32(site, 36) >> 6) - 1)
''',
    "py_obj_getattr_at": '''
if _site_knows(o, site) != 0:
    if load_i32(site, 12) == _ATTR_RES_FIELD:
        field = load_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(site, 16) * C_POINTER_SIZE)
        if is_tagged_int(field) != 0 or (ptr_is_null(field) == 0 and pcc_gc_retain_alone(field) != 0):
            return field
    elif load_i32(site, 36) >= 64:
        value = _own_value_at_place(o, site)
        if ptr_is_null(value) == 0:
            return value
return pcc_obj_getattr_by_record(o, name, site)
''',
    "_nothing_own": '''
own = _instance_dict_of(o, load_ptr(site, 0))
if ptr_is_null(own) != 0:
    return 1
return pcc_dict_lacks_name(own, name, load_i32(site, 32), load_i64(site, 24))
''',
    "py_obj_load_method_at": '''
if _site_knows(o, site) != 0:
    if load_i32(site, 12) == _ATTR_RES_METHOD and _nothing_own(o, name, site) != 0:
        method = load_ptr(site, 16)
        if pcc_gc_retain_alone(method) != 0:
            {method_write}
            return method
    elif load_i32(site, 36) >= 64:
        value = _own_value_at_place(o, site)
        if ptr_is_null(value) == 0:
            {own_write}
            return value
return pcc_obj_load_method_by_record(o, name, out_self, site)
''',
}
#: Of the compiler: a call to an entry with a constant name gets bytes that no other call has.
ITS_OWN_BYTES = '''
index = module._call_sites
module._call_sites = index + 1
place = index % _CALL_SITES_PER_GLOBAL
storage = ArrayType(IntType(64), _CALL_SITES_PER_GLOBAL * CALL_SITE_BYTES // 8)
if place == 0:
    block = GlobalVariable(module, storage, '.pysites.' + str(index // _CALL_SITES_PER_GLOBAL))
    block.linkage = 'internal'
    block.initializer = Constant(storage, None)
    module._call_site_block = block
return module._call_site_block.gep([Constant(IntType(32), 0), Constant(IntType(32), place * CALL_SITE_BYTES // 8)])
'''
TWIN = "[name + '_at' for name in _SITE_KEEPERS]"
KNOWN = {
    "pcc_gc_counts_alone()": True, "ptr_is_null(o)": "(not address)", "is_tagged_int(o)": "(not address)", "tag != PY_TYPE_INSTANCE": "(not plain)",
    "tag < PY_TYPE_USER_CLASS_START": "below", "tag >= PY_TYPE_CEXT_TAG_BASE": "beyond",
    "ptr_eq(load_ptr(site, 0), load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET))": "same_class", "load_i32(site, 8) == _class_attr_cache_epoch()": "same_epoch",
}
#: Whether the instance has nothing of its own for the name: no dict, or for a method no such key in it.
NO_DICT = {"ptr_is_null(_instance_dict_of(o, load_ptr(site, 0)))": "bare"}
NOTHING_OWN = {"_nothing_own(o, name, site)": "bare"}
#: Of py_dict.py: 1 only where the probe found a free place for the name, and so no key that is equal.
LACKS_NAME = '''
if not _ptr_is_dict(d):
    return 0
insert_slot = stack_alloc(8)
if _dict_probe_fast0(d, text, 3, h, insert_slot, length) != -1:
    return 0
return 1 if load_i64(insert_slot, 0) >= 0 else 0
'''
TAG = "tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)"
QUESTIONS = ("address", "plain", "below", "beyond", "same_class", "same_epoch", "method", "same_code", "free", "bare")


def calls(tree, name):
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call) and ast.unparse(node.func) == name]


def one_name_and_one_use(package):
    """Each call has its own bytes, and an entry is called in this way only with a constant name."""
    compiler, names = module_of(package, COMPILER), module_of(package, NAMES)
    functions = functions_in(compiler)
    given = {name: calls(function, "_new_call_site") for name, function in functions.items() if calls(function, "_new_call_site")}
    asked = [ast.unparse(node.test) for name in given for node in ast.walk(functions[name]) if isinstance(node, ast.If) and calls(node, "_new_call_site")]
    keepers = next(item.value for item in names if isinstance(item, ast.Assign) and ast.unparse(item.targets[0]) == "_SITE_KEEPERS")
    return (
        lines(functions["_new_call_site"].body) == texts(ITS_OWN_BYTES)
        and lines(functions["_is_constant_operand"].body) == ["return not value._ref.startswith('%')"]
        and set(given) == {"_irbuilder_call_from_args_list", "_irbuilder_call_direct_exact_fixed"} and all(len(found) == 1 for found in given.values())
        and sum("_is_constant_operand(" in text for text in asked) == 2
        and ast.literal_eval(keepers) == ("py_obj_getattr", "py_obj_load_method", "py_obj_setattr", "py_obj_method_has_native_entry")
        and "for name in _SITE_KEEPERS:\n        funcs[name].site_twin = funcs[name + '_at']" in "\n".join(ast.unparse(item) for item in names)
        and numbers_in(compiler)["CALL_SITE_BYTES"] == numbers_in(module_of(RUNTIME, SOURCE))["_SITE_OWN_KEY"] + 8
    )


def head_is_read(functions, numbers):
    """What a lookup reads of a record is in the bytes that a place has, and the name is not."""
    size, here = numbers["_ATTR_RES_HEAD_SIZE"], ("_attr_load_at", "_class_read_alone", "pcc_class_has_native_entry_alone", "pcc_class_attr_store_alone")
    offsets = {
        node.args[1].value for name in here for node in ast.walk(functions[name])
        if isinstance(node, ast.Call) and ast.unparse(node.func) in ("load_i32", "load_i64", "load_ptr") and ast.unparse(node.args[0]) in ("entry", "record")
    }
    return size == 40 == numbers["_SITE_OWN_KEY"] and max(offsets) < size and f"ptr_add(entry, {size})" in ast.unparse(functions["_attr_res_store"])


def nobody_else(root, functions):
    """Only _attr_res_at writes a record into a place, and _own_place_note, where a dict had the name, what attr_load.py has the text of. Each entry for no place is the same function, and no function asks at the place of another."""
    for name, (home, takes) in ENTRIES.items():
        if lines(functions_of(root, home)[name].body) != [f"return pcc_{name[3:]}_by_record({takes}, null())"]:
            return False
    stores = {
        name for name, function in functions.items() for node in ast.walk(function)
        if isinstance(node, ast.Call) and node.args and ast.unparse(node.args[0]) == "site" and ast.unparse(node.func).startswith(("store_", "atomic_", "mem"))
    }
    return stores == {"_attr_res_at", "_own_place_note"} and callers(functions, "_own_place_note") == {"_attr_load_at"}


def _receiver_writes(body):
    """Read the two successful returns, including an omitted receiver store."""
    effects = (("store_ptr(out_self, 0, o)", "True"),
               ("store_ptr(out_self, 0, null())", "False"), ("", "previous"))
    template = TEXTS["py_obj_load_method_at"]
    actual = lines(body)
    for method_write, bound in effects:
        for own_write, own in effects:
            if actual == texts(template.format(method_write=method_write, own_write=own_write)):
                return bound, own
    raise Unsupported("py_obj_load_method_at")


def translate(root=RUNTIME, package=PACKAGE):
    module = module_of(root, SOURCE)
    functions, numbers = functions_in(module), numbers_in(module_of(root, CONSTANTS), module)
    for name, wanted in TEXTS.items():
        if name == "py_obj_load_method_at":
            bound_receiver, own_receiver = _receiver_writes(functions[name].body)
        elif lines(functions[name].body) != texts(wanted):
            raise Unsupported(name)
    if lines(functions_in(module_of(root, DICTS))["pcc_dict_lacks_name"].body) != texts(LACKS_NAME):
        raise Unsupported("pcc_dict_lacks_name")
    entry = Ways(functions, {
        **KNOWN, **NOTHING_OWN, "load_i32(site, 12) == _ATTR_RES_METHOD": "method", "ptr_eq(load_ptr(method, 56), entry)": "same_code", "ptr_is_null(load_ptr(method, 80))": "free",
    }, {}, quiet=(TAG, "method = load_ptr(site, 16)"), into=("_site_knows",), stops={
        "return pcc_obj_method_has_native_entry_by_record(o, name, entry, site)": ("declined", None),
    })
    store = Ways(functions, {
        **KNOWN, **NO_DICT, "pcc_gc_store_alone(ptr_add(o, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(site, 16) * C_POINTER_SIZE), value)": (True, "Put()"),
    }, {}, quiet=(TAG,), into=("_site_knows",), stops={"return pcc_obj_setattr_by_record(o, name, value, site)": ("declined", None)})
    text = MODEL.format(
        own=one_name_and_one_use(package), head=head_is_read(functions, numbers), only=nobody_else(root, functions),
        bound_receiver=bound_receiver, own_receiver=own_receiver,
    )
    text += written("entry_at", "``py_obj_method_has_native_entry_at``, up to where the record decides.", entry.write(
        "py_obj_method_has_native_entry_at", {"1": "True", "'declined'": "False"}), QUESTIONS)
    text += written("store_at", "``py_obj_setattr_at``, up to where the record decides.", store.write(
        "py_obj_setattr_at", {"0": "True", "'declined'": "False"}), QUESTIONS).replace("list[Event]", "list[Stored]")
    entry.nothing_left()
    store.nothing_left()
    return text


MODEL = '''"""How a place of a compiled program keeps the record of an attribute, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_attr_site``. Do not edit: change the
runtime and write it again. ``known``: the process has one thread, the object is
an instance and the place has the record of its class and of this epoch, which
is what ``address`` to ``same_epoch`` say for the other two entries; ``bare``: the
instance has no dict, or, for a method, a lookup in it finds nothing of that name. The questions of an entry are those of ``lone_field_source.py``.
"""
from __future__ import annotations

from pcc.proof.attr_load_source import Answer, Field, FieldValue, Function, Kind, Method, OtherKind, OwnValue, Undecided
from pcc.proof.lone_field_source import Event
from pcc.proof.lone_store_source import Event as Stored, Put
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool


def kept(same_class: Bool, same_epoch: Bool) -> Bool:
    """``_attr_res_at`` and ``_site_knows``: whether the bytes of the place answer."""
    return same_class and same_epoch


def field_at(known: Bool, kind: Kind, bound: Bool, counted: Bool) -> Answer:
    """``py_obj_getattr_at``, up to where the record decides."""
    if known:
        match kind:
            case Field():
                return FieldValue() if bound and counted else Undecided()
            case _:
                return Undecided()
    return Undecided()


def asks_own(kind: Kind, called: Bool) -> Bool:
    """``_attr_load_at``: whether a record of this kind lets the instance's own dict answer. A place notes an entry only there."""
    match kind:
        case Field():
            return False
        case Method():
            return called
        case OtherKind():
            return False
        case _:
            return True


def own_at(known: Bool, noted: Bool, there: Bool) -> Answer:
    """``py_obj_getattr_at`` and ``py_obj_load_method_at`` with ``_own_value_at_place``, where neither a field nor a method
    answers. ``there``: the noted entry of the instance's dict has the name, and its value could be counted."""
    return (OwnValue() if there else Undecided()) if known and noted else Undecided()


def receiver_after_hit(previous: Bool, class_method: Bool) -> Bool:
    """Whether out_self is set after either successful return in py_obj_load_method_at."""
    return {bound_receiver} if class_method else {own_receiver}


def method_at(known: Bool, kind: Kind, bare: Bool, counted: Bool) -> Answer:
    """``py_obj_load_method_at``, up to where the record decides."""
    if known:
        match kind:
            case Method():
                return Function() if bare and counted else Undecided()
            case _:
                return Undecided()
    return Undecided()


def a_call_has_its_own_bytes() -> Bool:
    """The compiler gives each call other bytes, and only one with a constant name."""
    return {own}


def the_head_has_what_a_lookup_reads() -> Bool:
    return {head}


def nobody_else_writes() -> Bool:
    """The bytes of a place are written only with the head of a record that the table has for this class and name, and with
    the entry in which the dict of an instance of that class had the name."""
    return {only}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
