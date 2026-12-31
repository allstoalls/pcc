"""Read what the ``__init__`` of list, dict and set does with the slot of its argument, and with a tuple of its arguments.

``python -m pcc.proof.extract_container_init`` reads ``pcc_inherited_init_call``
with ``_init_call``, ``_container_subclass_init`` and
``_container_subclass_fill``, which it calls, and the functions that an ordinary
call runs, ``_container_init`` with ``_container_delegate`` and
``_container_mutation`` for list and set and ``_dict_update_call`` for dict, and
prints ``pcc/proof/container_init_source.py``. A test repeats this. ``ways.py``
goes through the functions; the tables below belong to what is trusted.

Known here: there is memory for the value of an instance that has none yet,
taking the items out of a list or set raises nothing, the keys of the keywords
are strings, and with those an update of a dict raises nothing. A call whose
keywords are not strings raises in both. The ordinary call has refused a
frozenset before. ``extend`` of a list with another object, ``update`` of a set and
the update of a dict from an object are the same operation whether the object is
in a slot or in the tuple of the call.
"""
from __future__ import annotations

import ast
import copy
import sys

from pcc.proof.ways import RUNTIME, Unsupported, Ways, events, functions_of, written

QUICK = "pcc_inherited_init_call"
FILES = "py_inherited_members.py", "py_class_members.py", "py_class_builtin_types.py"
#: The slot of the argument, which _init_call gets and gives to the fill.
ARGUMENT = "items if count != 0 else null()"
#: The name of the method that _container_init gives to _container_delegate, and the update of a set there.
NAME = "cstr('extend') if tag == PY_TYPE_LIST else cstr('update')"
UPDATE = "_container_update(storage, load_ptr(slots, C_POINTER_SIZE))"


def quick(functions):
    functions = {**functions, "pcc_container_subclass_init": functions["_container_subclass_init"]}
    return Ways(functions, {
        "_tag_of(method) != PY_TYPE_FUNC": "(not initializer)",
        "ptr_is_null(descriptor) != 0 or load_i64(descriptor, _DESCRIPTOR_FORMALS) != _MEMBER_FORMALS": "(not initializer)",
        "number >= _OF_FROZENSET or number % _OWNER_BLOCK != _INIT": "(not initializer)",
        "ptr_is_null(args)": False, "ptr_is_null(receiver)": "within", f"{QUICK}: count == 0": "empty", "count > 1": "(not few)",
        "_tag_of(keywords) != PY_TYPE_DICT or py_dict_len(keywords) == 0": "(not named)",
        "number < _OF_DICT": "listed", "number >= _OF_SET": "(not paired)", "number < _OF_SET": "paired",
        "tag == PY_TYPE_LIST": "listed", "tag == PY_TYPE_SET": "(not paired)", "ptr_is_null(value)": "(not own)",
        "py_list_len(value)": "holds", "py_set_len(value)": "holds", "py_set_is_frozen(value)": "frozen",
        f"ptr_is_null({ARGUMENT})": "(not one)", "ptr_is_null(keywords)": "(not named)",
        f"ptr_eq(load_ptr({ARGUMENT}, 0), receiver)": "itself",
        "index < 0": False, "py_call_validate_kwargs(keywords)": False,
        "_container_subclass_init: py_err_occurred()": "failed", "_container_subclass_fill: py_err_occurred()": "failed",
    }, {
        "py_list_clear(value)": "Clear()", "py_set_clear(value)": "Clear()", "py_list_extend(value, value)": "Twice()",
        f"py_list_extend(value, load_ptr({ARGUMENT}, 0))": "Fill()", f"py_set_update(value, load_ptr({ARGUMENT}, 0))": "Fill()",
        f"py_dict_update_object(value, load_ptr({ARGUMENT}, 0))": "Fill()", "py_dict_update_object(value, keywords)": "Names()",
    }, quiet=(
        "descriptor = load_ptr(method, _FUNC_VECTOR_DESCRIPTOR_OFFSET)", "number: int = load_i64(descriptor, _DESCRIPTOR_OPERATION)",
        "count: int = 0", "items = null()", "count = py_tuple_len(args)", "items = ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET)",
        # The receiver is the first value of the tuple, and the argument the next one.
        "receiver = load_ptr(items, 0)", "items = ptr_add(items, C_POINTER_SIZE)", "count = count - 1", "keywords = null()",
        "tag: int = PY_TYPE_LIST", "tag = PY_TYPE_DICT", "tag = PY_TYPE_SET",
        "value = py_list_payload(receiver)", "value = py_dict_payload(receiver)", "value = py_set_payload(receiver)", "index: int = 0",
        # Taking the items out raises nothing.
        "_container_subclass_init: if py_err_occurred() != 0:\n    return -1",
    ), into=("_init_call", "pcc_container_subclass_init", "_container_subclass_fill"), stops={
        "return -1 if py_err_occurred() != 0 else 1": (1, None), "_container_subclass_fill: return -1": (-1, None),
        "_container_subclass_init: return -1": (-1, None),
        "_init_call: return -1": (0, "Raise()"),
    }, substitutions=(ARGUMENT, "null()"))


def named(function, old, new):
    """The function with the ``return`` of ``old`` written as these statements, which do the same."""
    class Rewrite(ast.NodeTransformer):
        done = 0

        def visit_Return(self, node):
            if ast.unparse(node) != f"return {old}":
                return node
            self.done += 1
            return ast.parse(new).body

    function, rewrite = copy.deepcopy(function), Rewrite()
    rewrite.visit(function)
    if rewrite.done != 1:
        raise Unsupported(f"{function.name}: return {old}")
    return function


def filled(functions):
    """``_container_init`` for list and set."""
    functions = {**functions, "_container_delegate": named(
        functions["_container_delegate"], UPDATE, f"updated = {UPDATE}\nif ptr_is_null(updated) != 0:\n    return null()\nreturn updated")}
    return Ways(functions, {
        "_member_call_keywords(slots)": "named", "given > 1": "(not few)", "given == 1": "one", "count == 1": "one",
        "tag == PY_TYPE_LIST": "listed", "tag == PY_TYPE_SET": "(not listed)", "py_set_is_frozen(storage)": False,
        f"_strs_eq({NAME}, cstr('sort'))": False, f"_strs_eq({NAME}, cstr('append'))": False, f"_strs_eq({NAME}, cstr('add'))": False,
        f"_strs_eq({NAME}, cstr('extend'))": "listed", f"_strs_eq({NAME}, cstr('update'))": "(not listed)",
        "ptr_is_null(load_ptr(slots, C_POINTER_SIZE))": "(not one)",
        "_MEMBER_LIST_EXTEND == _MEMBER_LIST_APPEND": False, "_MEMBER_LIST_EXTEND == _MEMBER_LIST_EXTEND": True,
        "ptr_eq(first, load_ptr(slots, 0))": "itself",
        "_container_clear: py_err_occurred()": False, "_container_mutation: py_err_occurred()": "failed", "ptr_is_null(updated)": "failed",
    }, {
        "py_list_clear(storage)": "Clear()", "py_set_clear(storage)": "Clear()", "py_list_extend(storage, storage)": "Twice()",
        "py_list_extend(storage, first)": "Fill()", f"updated = {UPDATE}": "Fill()",
    }, quiet=(
        "given: int = _member_call_given(slots)", "tag: int = _member_tag(storage)", "count: int = _member_call_given(slots)",
        "first = _object_call_arg(slots, 0)", "py_decref(first)", "result = global_load_ptr('py_None')", "py_incref(result)",
    ), into=("_container_clear", "_container_delegate", "_container_mutation"), stops={"return null()": (0, "Raise()")}, substitutions=(NAME,))


class Refusals(ast.NodeTransformer):
    """The two refusals of ``_container_init`` make their message in several statements; only that they raise matters."""

    def visit_If(self, node):
        if ast.unparse(node.test) in ("_member_call_keywords(slots) != 0", "given > 1"):
            if not ast.unparse(node.body[-1]).startswith("return _super_raise_message(3, parts, "):
                raise Unsupported(f"_container_init: {ast.unparse(node.test)}")
            node.body = ast.parse("return null()").body
        return node


def updated(functions):
    """``_dict_update_call``, whose status is not 0 once the update from the argument has raised."""
    function = copy.deepcopy(functions["_dict_update_call"])
    status = ast.parse("if status != 0:\n    return -1\nreturn 0").body
    if ast.unparse(function.body[-1]) != "return status":
        raise Unsupported("_dict_update_call: return status")
    function.body = function.body[:-1] + status
    return Ways({"_dict_update_call": function}, {
        "given > 1": "(not few)", "ptr_is_null(storage)": False, "given == 1": "one", "status": "failed", "status == 0": "(not failed)",
        "_member_call_keywords(slots)": "named", "py_err_occurred()": False,
    }, {
        "status = _dict_update_from(storage, source, name)": "Fill()", "py_dict_update(storage, load_ptr(slots, 2 * C_POINTER_SIZE))": "Names()",
    }, quiet=(
        "given: int = _member_call_given(slots)",
        "storage = _dict_member_storage(load_ptr(slots, 0), 0 if _strs_eq(name, cstr('__init__')) != 0 else 1, name)",
        "status: int = 0", "source = _object_call_arg(slots, 0)", "py_decref(source)",
    ), stops={"return _member_range_arity(cstr('dict'), maximum_error_name, 0, 1, given, 0)": (0, "Raise()"), "return -1": (0, "Raise()")})


EVENTS = (
    ("Clear", "The items of the list or set are taken out."), ("Fill", "The items of the argument go into the container."),
    ("Twice", "The items of the list go into it once more, without its __iter__."), ("Names", "The keywords go into the dict."), ("Raise", "The exception goes on. Without it the answer is None."),
)
ORDER = ("initializer", "within", "empty", "few", "named", "listed", "paired", "own", "frozen", "holds", "one", "itself", "failed")


def translate(root=RUNTIME):
    functions = {}
    for file in FILES:
        wanted = {
            "py_inherited_members.py": (QUICK, "_init_call"), "py_class_builtin_types.py": ("_container_subclass_init", "_container_subclass_fill"),
            "py_class_members.py": ("_container_init", "_container_clear", "_container_delegate", "_container_mutation", "_dict_update_call"),
        }[file]
        found = functions_of(root, file)
        functions.update({name: found[name] for name in wanted})
    functions["_container_init"] = Refusals().visit(copy.deepcopy(functions["_container_init"]))
    parts = [HEADER, events(EVENTS)]
    for title, about, ways, name, results in (
        ("quick", f"``{QUICK}``.", quick(functions), QUICK, {"1": "False", "0": "True", "_answer_none(result_slot)": "True"}),
        ("container_called", "``list.__init__`` or ``set.__init__`` with a tuple of its arguments.", filled(functions), "_container_init",
         {"0": "True", "updated": "True", "result": "True"}),
        ("dict_called", "``dict.__init__`` with a tuple of its arguments.", updated(functions), "_dict_update_call", {"0": "True"}),
    ):
        parts.append(written(title, about, ways.write(name, results), ORDER))
        ways.nothing_left()
    return "".join(parts)


HEADER = '''"""What the ``__init__`` of list, dict and set does with the slot of its argument, and with a tuple of its arguments, translated from its source.

Written by ``python -m pcc.proof.extract_container_init``. Do not edit: change
the runtime and write it again. ``initializer`` says that the method is such an
``__init__``, ``listed`` that it is list's and ``paired`` dict's, ``within`` that
the receiver is the first value of the tuple, ``empty`` that there is none,
``few`` that one argument or none is left, ``one`` that there is one, and
``itself`` that it is the receiver.
``named`` says that there are keywords, ``own`` that the receiver is or keeps such a
container, ``frozen`` that it is a frozenset, ``holds`` that it has items, and
``failed`` that the items of the argument raise. Each function answers whether it
has made the call, with what it did.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
