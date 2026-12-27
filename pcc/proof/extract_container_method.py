"""Read what a call of a bound container method does with the roots of its arguments, and with a tuple of them.

``python -m pcc.proof.extract_container_method`` reads
``pcc_container_method_call_roots`` and the two entries that a call with a tuple
takes, all of ``py_obj_ops_dispatch.py``, and prints
``pcc/proof/container_method_source.py``. A test repeats this. ``ways.py`` goes
through the functions; the tables below belong to what is trusted.

Known here: the leases of the ordinary way succeed, as they do for a slot that
is not NULL, the tuple holds the values of the roots in their order, and the
number of arguments is one that the method takes, which the table of the
runtime says.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import RUNTIME, Unsupported, Ways, events, functions_of, statements, written

FILE = "py_obj_ops_dispatch.py"
QUICK = "pcc_container_method_call_roots"
#: The operations that the short way has: with one argument, and with one or two.
ADD, GET, PUT = 41, 1, 5
ENTRY = """
borrowed = stack_alloc(_BOUND_METHOD_INPUT_COUNT * C_POINTER_SIZE)
store_ptr(borrowed, _BOUND_METHOD_INPUT0 * C_POINTER_SIZE, captures)
store_ptr(borrowed, _BOUND_METHOD_INPUT1 * C_POINTER_SIZE, args)
slots = stack_alloc(_BOUND_METHOD_SLOT_COUNT * C_POINTER_SIZE)
tokens = stack_alloc(_BOUND_METHOD_SLOT_COUNT * C_POINTER_SIZE)
status: int = _bound_method_begin(borrowed, slots, tokens)
if status == 0:
    status = _bound_method_body(slots, tokens)
return _bound_method_finish(borrowed, slots, tokens, status)
"""
LIST, METHOD = "_BOUND_LIST_{} * C_POINTER_SIZE", "_BOUND_METHOD_{} * C_POINTER_SIZE"


def place(of, name):
    return f"ptr_add(slots, {of.format(name)})"


def value(of, name):
    return f"load_ptr(slots, {of.format(name)})"


def quick(functions):
    receiver, first = "load_ptr(receiver, 0)", "load_ptr(load_ptr(sources, 0), 0)"
    return Ways(functions, {
        "ptr_is_null(method)": "(not function)", "is_tagged_int(method)": "(not function)", "load_i32(method, 8) != PY_TYPE_FUNC": "(not function)", "count < 1": "none",
        "ptr_eq(entry, function_addr('pcc_list_append_bound_entry'))": "appends", "ptr_eq(entry, function_addr('pcc_container_bound_method_entry'))": "bound",
        "count != 1": "(not one)", "count == 1": "one", "count <= 2": "few", f"operation == {ADD}": "adds", f"operation == {GET}": "gets", f"operation == {PUT}": "puts",
        "py_err_occurred()": "failed", "status != 0": "failed",
    }, {
        f"py_list_append({receiver}, {first})": "Append()", f"py_set_add({receiver}, {first})": "Add()",
        "absent = global_addr('py_None')": "Default()", "absent = load_ptr(sources, C_POINTER_SIZE)": "Second()",
        "status = py_dict_get_default_slots(receiver, load_ptr(sources, 0), absent, result_slot)": "Get()",
        "status = py_dict_setdefault_slots(receiver, load_ptr(sources, 0), absent, result_slot)": "Put()",
        "store_ptr(result_slot, 0, value)": "Nothing()",
    }, quiet=(
        "entry = load_ptr(method, 56)", "receiver = ptr_add(load_ptr(method, 64), PYTUPLEOBJECT_ITEMS_OFFSET)",
        "operation: int = py_int_value_i64(load_ptr(receiver, C_POINTER_SIZE))", "status: int = 0", "value = global_load_ptr('py_None')", "py_incref(value)",
    ), stops={"return -1": (0, "Raise()")})


def appended(functions):
    """``_py_list_append_bound_entry`` for one argument."""
    return Ways(functions, {"status == 0": True, "nargs != 1": False, "py_err_occurred()": "failed"}, {
        f"py_list_append({value(LIST, 'VALUE')}, {value(LIST, 'ITEM')})": "Append()", f"store_ptr(slots, {LIST.format('RESULT')}, value)": "Nothing()", "status = -1": "Raise()",
    }, quiet=(
        *(f"{name} = stack_alloc(_BOUND_LIST_{size}_COUNT * C_POINTER_SIZE)" for name, size in (("borrowed", "INPUT"), ("slots", "SLOT"), ("tokens", "SLOT"))),
        *(f"store_ptr(borrowed, {LIST.format(at)}, {name})" for at, name in (("INPUT0", "captures"), ("INPUT1", "args"))),
        "status: int = _bound_list_begin(borrowed, slots, tokens)", f"nargs: int = py_tuple_len({value(LIST, 'INPUT1')})",
        # The list is the first capture of the method, and the item is the first argument.
        f"store_ptr(slots, {LIST.format('VALUE')}, py_tuple_get({value(LIST, 'INPUT0')}, 0))", f"store_ptr(slots, {LIST.format('ITEM')}, py_tuple_get({value(LIST, 'INPUT1')}, 0))",
        *(f"status = _bound_list_adopt(slots, tokens, _BOUND_LIST_{name})" for name in ("VALUE", "ITEM", "RESULT")),
        "value = global_load_ptr('py_None')", "py_incref(value)",
    ))


class Numbered(ast.NodeTransformer):
    """Puts the number of the operation for its name."""

    def __init__(self, operation):
        self.operation = operation

    def visit_Name(self, node):
        known = {"operation": self.operation, "_BOUND_METHOD_FUNCTION_GET": 39}
        return ast.Constant(known[node.id]) if isinstance(node.ctx, ast.Load) and node.id in known else node


def takes(functions, operation):
    """The least and the greatest number of arguments of an operation, as the table of the runtime has them."""
    name, space = "_bound_method_arity", {"_BOUND_METHOD_FUNCTION_GET": 39}
    exec(compile(ast.Module([functions[name]], []), FILE, "exec"), space)  # noqa: S102
    return divmod(space[name](operation) % 100, 10)


def called(functions, operation):
    """``_bound_method_body`` for this operation and a number of arguments that it takes."""
    if "\n".join(ast.unparse(node) for node in statements(functions["_py_bound_method_entry"])) != ENTRY.strip():
        raise Unsupported("_py_bound_method_entry")
    if takes(functions, operation) != ((1, 1) if operation == ADD else (1, 2)):
        raise Unsupported(f"the number of arguments of operation {operation}")
    body = Numbered(operation).visit(ast.parse(ast.unparse(functions["_bound_method_body"])).body[0])
    roots = ", ".join(place(METHOD, name) for name in ("RECEIVER", "ARG0", "ARG1", "RESULT"))
    asks = {
        "arity < 0": False, "nargs < minimum or nargs > maximum": False, "nargs >= 1": True, "nargs >= 2": "(not one)" if operation != ADD else False, "nargs >= 3": False,
        **{f"_bound_method_adopt(slots, tokens, _BOUND_METHOD_{name}) != 0": False for name in ("RECEIVER", "ARG0", *(("ARG1",) if operation != ADD else ()))},
        **({"py_err_occurred()": "failed", "returns_none": True} if operation == ADD else {"status != 0": "failed"}),
    }
    happens = {
        "py_set_add(receiver, argument)": "Add()", f"store_ptr(slots, {METHOD.format('RESULT')}, result)": "Nothing()",
    } if operation == ADD else {
        f"store_ptr(slots, {METHOD.format('ARG1')}, none)": "Default()", f"store_ptr(slots, {METHOD.format('ARG1')}, py_tuple_get(args, 1))": "Second()",
        **({f"status = py_dict_get_default_slots({roots})": "Get()"} if operation == GET else {f"status = py_dict_setdefault_slots({roots})": "Put()"}),
    }
    return Ways({"_bound_method_body": body}, asks, happens, quiet=(
        f"captures = {value(METHOD, 'INPUT0')}", "operation: int = py_int_value_i64(load_ptr(captures, PYTUPLEOBJECT_ITEMS_OFFSET + C_POINTER_SIZE))",
        f"args = {value(METHOD, 'INPUT1')}", "nargs: int = 0",
        "if ptr_is_null(args) == 0 and is_tagged_int(args) == 0:\n    if load_i32(args, 8) == PY_TYPE_TUPLE:\n        nargs = py_tuple_len(args)",
        f"arity: int = _bound_method_arity({operation})", "kind: int = unsigned_div_i64(arity, 100)", "minimum: int = unsigned_div_i64(arity, 10) - kind * 10",
        "maximum: int = arity - unsigned_div_i64(arity, 10) * 10",
        # The container is the first capture of the method, and the arguments are those of the tuple.
        f"store_ptr(slots, {METHOD.format('RECEIVER')}, py_tuple_get(captures, 0))", f"store_ptr(slots, {METHOD.format('ARG0')}, py_tuple_get(args, 0))",
        f"receiver = {value(METHOD, 'RECEIVER')}", f"argument = {value(METHOD, 'ARG0')}", "result = null()", "returns_none: int = 0",
        *(("returns_none = 1", "result = global_load_ptr('py_None')", "py_incref(result)") if operation == ADD
          else ("status: int = 0", "none = global_load_ptr('py_None')", "py_incref(none)")),
    ), stops={"return -1": (0, "Raise()")})


EVENTS = (
    ("Append", "The item is put at the end of the list."), ("Add", "The value is added to the set."),
    ("Default", "The default is None."), ("Second", "The default is the second argument."),
    ("Get", "The dict is asked for the key, with the default."), ("Put", "The dict is asked for the key, and has the default for it if it lacks it."),
    ("Nothing", "The answer is None."), ("Raise", "The exception of the operation goes on."),
)
ORDER = ("function", "none", "appends", "bound", "adds", "gets", "puts", "one", "few", "failed")


def translate(root=RUNTIME):
    functions = functions_of(root, FILE)
    result = "_bound_method_adopt(slots, tokens, _BOUND_METHOD_RESULT)"
    parts = [HEADER, events(EVENTS)]
    for title, about, ways, name, results in (
        ("quick", f"``{QUICK}``.", quick(functions), QUICK, {"1": "False", "0": "True", "i64(pcc_gc_publish_owned_root(result_slot))": "True"}),
        ("append_called", "``list.append`` with a tuple of one argument.", appended(functions), "_py_list_append_bound_entry", {"_bound_list_finish(borrowed, slots, tokens, status)": "True"}),
        ("add_called", "``set.add`` with a tuple of one argument.", called(functions, ADD), "_bound_method_body", {"0": "True", result: "True"}),
        ("get_called", "``dict.get`` with a tuple of one or two arguments.", called(functions, GET), "_bound_method_body", {"0": "True", result: "True"}),
        ("setdefault_called", "``dict.setdefault`` with a tuple of one or two arguments.", called(functions, PUT), "_bound_method_body", {"0": "True", result: "True"}),
    ):
        parts.append(written(title, about, ways.write(name, results), ORDER))
        ways.nothing_left()
    return "".join(parts)


HEADER = '''"""What a call of a bound container method does with the roots of its arguments, and with a tuple of them, translated from its source.

Written by ``python -m pcc.proof.extract_container_method``. Do not edit: change
the runtime and write it again. ``one`` says that there is one argument, ``few``
that there are one or two, and ``failed`` that the operation raises. Each function
answers whether it has made the call, with what it did.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
