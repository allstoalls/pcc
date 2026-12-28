"""Read what an import statement gives for a module that has run.

``python -m pcc.proof.extract_import_known`` reads
``py_compiled_module_import_by_name`` and ``py_linked_module_import`` of
``py_compiled_module_runtime.py`` and what they ask, and prints
``pcc/proof/import_known_source.py``. A test repeats this.

This translator is trusted. It knows the conditions and statements below by
their text. Where a function goes on to run a module or to ask a finder, or
does something else, the translation says ``Other``, and nothing is proved of
an import that comes there.
"""
from __future__ import annotations

import ast
import os
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
SOURCE = "py_compiled_module_runtime.py"
MODULES = "py_module_attrs_runtime.py"

#: The questions, for a name that is not empty. ``entry`` is what sys.modules has for it.
ATOMS = {
    "ptr_is_null(node)": "(not linked)",
    "atomic_load_i64(node, _INIT_COMPLETE, 'acquire') != 0": "complete",
    "atomic_load_i64(node, _INIT_COMPLETE, 'acquire') == 0": "(not complete)",
    "load_i32(node, _INIT_COMPONENT) == 0": "(not component)",
    "pcc_gc_counts_alone() != 0": "alone",
    "py_import_system_started() == 0": "(not started)",
    "_is_support_module(name)": "support",
    "pcc_sys_modules_value_alone(name, load_i64(node, _INIT_LENGTH), load_i64(node, _INIT_HASH), module_slot) != 0": "is_module(entry)",
    "_settled_alone(load_ptr(module_slot, 0))": "settled",
    "load_i64(node, _INIT_OWNER) != 0": "owned",
    "ptr_is_null(name)": "False",
    "load_i8(name, 0) != 0": "True",
}
#: The entry that is not given back is let go: nothing has happened then.
QUIET = {"py_decref(load_ptr(module_slot, 0))", "node = _lookup_init_node(name)", "module_slot = stack_alloc(C_POINTER_SIZE)", "node = _linked_module_node(name)"}
RESULTS = {"return load_ptr(module_slot, 0)": "Same()", "return py_linked_module_import(name)": "linked_import(linked, complete, entry)"}
#: The import runs a parent package here, which can do anything.
PARENTS = "if py_compiled_module_ensure_parent_packages(name) != 0:\n    return null()"
#: py_linked_module_import gives a module, or NULL: then another way is taken.
LINKED = "module = py_linked_module_import(name)"
TAKEN = "not ptr_is_null(module) or py_err_occurred() != 0 or ptr_is_null(name) or (load_i8(name, 0) == 0) or (py_linked_module_state(cstr('_imp')) == 0)"
#: How py_linked_module_import starts: sys.modules answers for a module that has run, and None there is an error.
CACHED = """
if not ptr_is_null(node) and atomic_load_i64(node, _INIT_COMPLETE, 'acquire') != 0:
    store_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE, py_sys_modules_import_cached(name))
    if not ptr_is_null(load_ptr(slots, _MI_OUTPUT * C_POINTER_SIZE)) or py_err_occurred() != 0:
        return py_sys_modules_owner_finish(slots)
    _reopen_import(node)
"""
IMPORT_CACHED = """
value = py_sys_modules_find(module_name)
if not ptr_is_null(value) and ptr_eq(value, global_load_ptr('py_None')):
    py_decref(value)
    _sys_modules_none_error(module_name)
    return null()
return value
"""
#: The end of an import by the import system: an entry of sys.modules counts, unless importlib is still running the module.
SYSTEM = """
slots = stack_alloc(_MI_COUNT * C_POINTER_SIZE)
memset(slots, _MI_TEMP * C_POINTER_SIZE, 48)
pcc_gc_frame_enter(global_addr('pcc_compiled_module_frame_map'), slots)
output = ptr_add(slots, _MI_OUTPUT * C_POINTER_SIZE)
store_ptr(output, 0, py_sys_modules_import_cached(name))
if py_err_occurred() == 0 and (ptr_is_null(load_ptr(output, 0)) or _is_initializing(load_ptr(output, 0), slots)):
    py_sys_modules_owner_drop(slots, _MI_OUTPUT)
    store_ptr(slots, _MI_AUX * C_POINTER_SIZE, py_str_new(name, strlen(name)))
    store_ptr(slots, _MI_CREATOR * C_POINTER_SIZE, py_module_attr_get(_import_system(), cstr('find_and_load')))
    store_ptr(slots, _MI_TEMP * C_POINTER_SIZE, py_tuple_new(1))
    if not ptr_is_null(load_ptr(slots, _MI_AUX * C_POINTER_SIZE)) and (not ptr_is_null(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE))) and (not ptr_is_null(load_ptr(slots, _MI_TEMP * C_POINTER_SIZE))):
        py_tuple_set_item(load_ptr(slots, _MI_TEMP * C_POINTER_SIZE), 0, load_ptr(slots, _MI_AUX * C_POINTER_SIZE))
        store_ptr(output, 0, py_obj_call(load_ptr(slots, _MI_CREATOR * C_POINTER_SIZE), load_ptr(slots, _MI_TEMP * C_POINTER_SIZE), null()))
return py_sys_modules_owner_finish(slots)
"""
INITIALIZING = """
aux = ptr_add(slots, _MI_AUX * C_POINTER_SIZE)
temp = ptr_add(slots, _MI_TEMP * C_POINTER_SIZE)
running: int = 0
store_ptr(aux, 0, py_obj_getattr_maybe(module, cstr('__spec__')))
if not ptr_is_null(load_ptr(aux, 0)) and (not ptr_eq(load_ptr(aux, 0), global_load_ptr('py_None'))):
    store_ptr(temp, 0, py_obj_getattr_with_default(load_ptr(aux, 0), global_load_ptr('py_False'), cstr('_initializing')))
    if not ptr_is_null(load_ptr(temp, 0)):
        running = py_obj_truthy(load_ptr(temp, 0))
        py_sys_modules_owner_drop(slots, _MI_TEMP)
py_sys_modules_owner_drop(slots, _MI_AUX)
py_clear_exception()
return running > 0
"""
#: What the quick look knows of that, from the records of the two attributes (``attr_load.py``).
SETTLED = """
spec = pcc_class_attr_load_alone(module, cstr('__spec__'), null(), null())
if ptr_is_null(spec):
    return False
settled: bool = ptr_eq(spec, global_load_ptr('py_None'))
if not settled:
    running = pcc_class_attr_load_alone(spec, cstr('_initializing'), null(), global_load_ptr('py_False'))
    settled = ptr_eq(running, global_load_ptr('py_False'))
    py_decref(running)
py_decref(spec)
return settled
"""
VALUE_ALONE = """
modules = global_load_ptr('pcc_sys_modules_cache')
if ptr_is_null(modules):
    return 0
if pcc_dict_name_value_alone(modules, name, length, h, result_slot) <= 0:
    return 0
if ptr_eq(load_ptr(result_slot, 0), global_load_ptr('py_None')):
    return 0
return 1
"""


class Unsupported(Exception):
    pass


def functions_of(root, name):
    with open(os.path.join(root, name), encoding="utf-8") as handle:
        return {item.name: item for item in ast.parse(handle.read(), name).body if isinstance(item, ast.FunctionDef)}


def statements(function):
    body = function.body
    return body[1:] if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) else body


def wants(function, text):
    if "\n".join(ast.unparse(line) for line in statements(function)) != text.strip("\n"):
        raise Unsupported(function.name)


def condition(node):
    text = ast.unparse(node)
    if text in ATOMS:
        return ATOMS[text]
    if isinstance(node, ast.BoolOp):
        word = " and " if isinstance(node.op, ast.And) else " or "
        return "(" + word.join(condition(value) for value in node.values) + ")"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return f"(not {condition(node.operand)})"
    raise Unsupported(text)


def outcome(body, last="Other()"):
    if not body:
        return last
    head, rest = body[0], body[1:]
    text = ast.unparse(head)
    if text in QUIET:
        return outcome(rest, last)
    if text in RESULTS:
        return RESULTS[text]
    if "\n".join(map(ast.unparse, body)) == SYSTEM.strip("\n"):
        return "system_import(entry, running)"
    if text == PARENTS:
        return "Other()"
    if text == LINKED:
        if ast.unparse(rest[0].test) != TAKEN or ast.unparse(rest[0].body[0]) != "return module":
            raise Unsupported(ast.unparse(rest[0]))
        return RESULTS["return py_linked_module_import(name)"]
    if isinstance(head, ast.If) and not head.orelse:
        try:
            test = condition(head.test)
        except Unsupported:
            return "Other()"
        after = outcome(rest, last)
        return f"({outcome(head.body, after)} if {test} else {after})"
    return "Other()"


def translate(root=RUNTIME):
    here, modules = functions_of(root, SOURCE), functions_of(root, MODULES)
    wants(modules["py_sys_modules_import_cached"], IMPORT_CACHED)
    wants(modules["pcc_sys_modules_value_alone"], VALUE_ALONE)
    wants(here["_is_initializing"], INITIALIZING)
    wants(here["_settled_alone"], SETTLED)
    start = statements(here["py_linked_module_import"])[3]
    if ast.unparse(start.test) != "not ptr_is_null(name) and load_i8(name, 0) != 0" or ast.unparse(start.body[1]) != CACHED.strip("\n"):
        raise Unsupported("py_linked_module_import")
    body = statements(here["py_compiled_module_import_by_name"])
    # The quick look is the first question; what follows is the import as it was.
    if ast.unparse(body[0]) != "node = _lookup_init_node(name)" or not isinstance(body[1], ast.If):
        raise Unsupported("py_compiled_module_import_by_name")
    return HEADER.format(quick=outcome(body[1:2], "Nothing()"), whole=outcome(body[2:]))


HEADER = '''"""What an import statement gives for a module that has run, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_import_known``. Do not edit: change the
runtime and write it again. ``linked`` says that the program has the module,
``complete`` that its code has run, ``started`` that the program has an import
system with finders, ``support`` that the name is one of pcc's own, ``component``
that the module belongs to the library, and ``entry`` is what sys.modules has.
``owned``: a thread is
running its code now; ``running``: importlib is still running the module, which its spec says;
``settled``: the quick look could read there that it is not.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data


class Entry(Data):
    pass


@dataclass(frozen=True)
class Module(Entry):
    pass


@dataclass(frozen=True)
class NoneThere(Entry):
    """The program stored None: the import fails."""


@dataclass(frozen=True)
class Missing(Entry):
    pass


class Import(Data):
    pass


@dataclass(frozen=True)
class Same(Import):
    """The entry of sys.modules, with one more reference."""


@dataclass(frozen=True)
class Nothing(Import):
    """The quick look has no answer and has done nothing."""


@dataclass(frozen=True)
class Other(Import):
    """Code of a module or of the import system runs, or an error is raised."""


def is_module(entry: Entry) -> Bool:
    match entry:
        case Module():
            return True
        case _:
            return False


def linked_import(linked: Bool, complete: Bool, entry: Entry) -> Import:
    """``py_linked_module_import``."""
    return Same() if (linked and complete) and is_module(entry) else Other()


def system_import(entry: Entry, running: Bool) -> Import:
    """The import by the import system, which gives an entry of sys.modules that is not still running."""
    return Same() if is_module(entry) and (not running) else Other()


def quick(alone: Bool, linked: Bool, complete: Bool, component: Bool, started: Bool, support: Bool, settled: Bool, entry: Entry) -> Import:
    """The first question of ``py_compiled_module_import_by_name``."""
    return {quick}


def whole(linked: Bool, complete: Bool, component: Bool, started: Bool, support: Bool, owned: Bool, running: Bool, entry: Entry) -> Import:
    """The rest of it."""
    return {whole}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
