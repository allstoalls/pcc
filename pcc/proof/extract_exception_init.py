"""Read what the ``__init__`` of the builtin exception classes does with the arguments of a call, and with a tuple of them.

``python -m pcc.proof.extract_exception_init`` reads ``pcc_inherited_init_call``
and ``_exception_init_roots`` with the ``_exception_init_call`` and the
``pcc_exception_keep`` that they run, and the functions that an ordinary call
runs, the ``_exception_init_call`` of ``py_class_members.py`` with
``py_exc_init``, and prints ``pcc/proof/exception_init_source.py``. A test
repeats this. ``ways.py`` goes through the functions; the tables below belong to
what is trusted.

Known here: there is memory for a tuple, and a slot of an argument is filled;
the short way returns before it does anything when it is not. An object that
keeps an exception state is an exception, and one whose members are those of a
builtin exception class is an instance of that class. BaseException has no
members but its own, and the keywords that the short way gets as NULL are none.
That a number is that of its class is a test of its own.
"""
from __future__ import annotations

import ast
import copy
import sys

from pcc.proof.ways import RUNTIME, Part, Unsupported, Ways, events, functions_of, statements, written

QUICK = "pcc_inherited_init_call"
OWN = "py_inherited_members.py"
#: The one argument of a call that has not two, as pcc_exception_keep gets it.
ONE = "load_ptr(values, 0) if count != 0 else null()"
#: What pcc_exception_keep adds to the flags, with and without a tuple.
TUPLE, SINGLE = ("PY_FLAG_EXC_ARGS_TUPLE if 1 != 0 else 0", "PY_FLAG_EXC_ARGS_TUPLE if 0 != 0 else 0")
#: The tuple of a call that has the receiver in it too when that is not given.
WHOLE = "KeepShifted() if within else KeepAll()"
VALUES = {ONE: ("KeepNone() if none else KeepOne()", SINGLE, "Single()"), "args": (WHOLE, TUPLE, "Several()"), "made": ("KeepAll()", TUPLE, "Several()")}
FAMILY = "number - _OF_EXCEPTION"


class Renamed(ast.NodeTransformer):
    def __init__(self, old, new):
        self.old, self.new = old, new

    def visit_Name(self, node):
        return ast.copy_location(ast.Name(self.new if node.id == self.old else node.id, node.ctx), node)


def renamed(function, old, new, parameter=False):
    """The function with another name for a local, or for the ``parameter`` that it assigns to."""
    if any(isinstance(node, ast.Name) and node.id == new for node in ast.walk(function)):
        raise Unsupported(f"{function.name}: {new}")
    function = copy.deepcopy(function)
    body = [Renamed(old, new).visit(node) for node in statements(function)]
    function.body = ast.parse(f"{new} = {old}").body + body if parameter else body
    return function


def quick(functions, start):
    """The short way, from the operands of a call with a tuple or from the roots of its arguments."""
    asks, happens, quiet = {}, {}, []
    for value, (kept, bit, mark) in VALUES.items():
        if start != QUICK and value == "args":
            continue
        asks[bit] = bit == TUPLE
        asks[f"ptr_eq(old, {value}) != 0 and flags & PY_FLAG_EXC_ARGS_TUPLE == ({bit})"] = "settled"
        happens[f"py_incref({value})"] = "Hold()"
        happens[f"store_ptr(state, 24, {value})"] = kept
        happens[f"store_i32(state, 12, flags & ~PY_FLAG_EXC_ARGS_TUPLE | ({bit}))"] = mark
        happens[f"pcc_gc_store_ptr_plan_commit_locked(plan, state, ptr_add(state, 24), {value})"] = f"Hold(), {kept}"
    family = "family"
    if start == QUICK:
        family = FAMILY
        asks |= {
            "_tag_of(method) != PY_TYPE_FUNC": "(not initializer)",
            "ptr_is_null(descriptor) != 0 or load_i64(descriptor, _DESCRIPTOR_FORMALS) != _MEMBER_FORMALS": "(not initializer)",
            "number >= _OF_EXCEPTION": True, "ptr_is_null(args)": "(not tupled)", "ptr_is_null(receiver)": "within",
            "_exception_init_given: count == 0": "empty", "_tag_of(keywords) != PY_TYPE_DICT or py_dict_len(keywords) == 0": "(not named)",
            "ptr_is_null(keywords)": "(not named)",
        }
        happens |= {
            f"status = py_exc_init(receiver, {FAMILY}, args, null())": "InitShifted() if within else Init()",
            f"status = py_exc_init(receiver, {FAMILY}, args, keywords)": "InitShifted() if within else InitNamed() if named else Init()",
            f"status = py_exc_init(receiver, {FAMILY}, made, keywords)": "InitNamed() if named else Init()",
        }
        quiet += [
            "descriptor = load_ptr(method, _FUNC_VECTOR_DESCRIPTOR_OFFSET)", "number: int = load_i64(descriptor, _DESCRIPTOR_OPERATION)",
            "count: int = 0", "values = null()", "count = py_tuple_len(args)", "values = ptr_add(args, PYTUPLEOBJECT_ITEMS_OFFSET)",
            # The receiver is the first value of the tuple, and the arguments are the next ones.
            "receiver = load_ptr(values, 0)", "values = ptr_add(values, C_POINTER_SIZE)", "count = count - 1",
        ]
    else:
        quiet += [
            "values = stack_alloc(_EXCEPTION_VALUES * C_POINTER_SIZE)", "index: int = 0",
        ]
        # The values of the slots, in their order. There is place for so many.
        happens[
            "while index < count:\n    value = load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0)\n    if ptr_is_null(value) != 0:\n"
            "        return 1\n    store_ptr(values, index * C_POINTER_SIZE, value)\n    index = index + 1"
        ] = Part("[Overrun()] if many else []")
    return Ways(functions, asks | {
        "count > _EXCEPTION_VALUES": "many", "ptr_is_null(py_exc_state(receiver))": "stateless", "ptr_is_null(null())": True,
        f"{family} == 0": "plain", "count < 2": "few", f"py_exc_member_family(receiver) != {family}": "(not kin)", "ptr_is_null(made)": False,
        "status": "failed", "ptr_is_null(state)": "stateless", "ptr_eq(state, receiver)": "itself", "pcc_gc_counts_alone()": "alone",
        "flags & (PY_FLAG_EXC_UNICODE_PAYLOAD | PY_FLAG_EXC_OS_PAYLOAD)": "(unicode or system)",
        "load_i32(state, 12) & (PY_FLAG_EXC_UNICODE_PAYLOAD | PY_FLAG_EXC_OS_PAYLOAD)": "(unicode or system)",
    }, happens | {
        f"status = py_exc_init(receiver, {family}, made, null())": "Init()",
        "atomic_rmw_i32('or', state, 12, PY_FLAG_EXC_ARGS_TUPLE, 'relaxed')": "Several()",
        "atomic_rmw_i32('and', state, 12, ~PY_FLAG_EXC_ARGS_TUPLE, 'relaxed')": "Single()",
        # A plan that has stored nothing lets nothing go.
        "py_decref(old)": "LetGo()", "pcc_gc_store_ptr_plan_finish(plan)": Part("[] if unicode or system else [LetGo()]"),
    }, quiet=(
        *quiet, "made = null()", "made = py_tuple_new(0) if count == 0 else py_tuple_of_values(values, count, 0)",
        "if ptr_is_null(made) == 0:\n    py_decref(made)",
        "state = py_exc_state(receiver)", "flags: int = load_i32(state, 12)", "old = load_ptr(state, 24)", "plan = stack_alloc(128)",
        "pcc_gc_store_ptr_plan_init(plan, null(), pcc_gc_backend())", "pcc_py_gc_minor_graph_lock()", "pcc_py_gc_minor_graph_unlock()",
    ), into=("_exception_init_given", "_exception_init_call", "pcc_exception_keep"), stops={"return status": (-1, "Raise()")},
        follows=("args", "keywords", "given", "kept", "status"), substitutions=(ONE, TUPLE, SINGLE, FAMILY, "null()"))


ORDINARY = "_ordinary_exception_init_call"
GIVEN = "load_ptr(given, _EXC_INIT_RECEIVER * C_POINTER_SIZE)", "cstr('args')", "load_ptr(given, _EXC_INIT_ARGS * C_POINTER_SIZE)"
ARGUMENTS = "load_ptr(slots, 0)", "load_ptr(slots, C_POINTER_SIZE)", "load_ptr(slots, 2 * C_POINTER_SIZE)"
STATUS = f"py_exc_init({ARGUMENTS[0]}, tag, {ARGUMENTS[1]}, {ARGUMENTS[2]})"
CALL = {
    "asks": {"_exception_receiver(slots, 0, tag, cstr('__init__'))": "fits", "py_err_occurred()": True},
    "quiet": ("slots = stack_alloc(3 * C_POINTER_SIZE)", "_object_call_args(args, slots)", "_object_call_release(slots)"),
    "answers": ("null()", "_object_new_ref(global_load_ptr('py_None'))"),
    "stops": {"return null()": (0, "Raise()")},
}


def own(functions):
    """The ordinary call for a class with members of its own: ``py_exc_init`` is one event."""
    return Ways(functions, CALL["asks"] | {"status": "failed"}, {f"status: int = {STATUS}": "InitNamed() if named else Init()"},
                quiet=CALL["quiet"], stops=CALL["stops"], follows=("result",), substitutions=CALL["answers"])


def plain(functions):
    """The ordinary call for BaseException."""
    items = "load_ptr(owned, _SET_ARGS_TUPLE)", "load_ptr(owned, _SET_ARGS_ITEM)"
    loads = "pcc_gc_load_ptr(null(), ptr_add(owned, _SET_ARGS_ITEM))", "pcc_gc_load_ptr(null(), ptr_add(owned, _SET_ARGS_TUPLE))"
    record = f"0, {GIVEN[2]})"
    return Ways(functions, CALL["asks"] | {
        "tag == 14": False, "tag >= 58": False, "tag == 20 or tag == 6 or tag == 10": False,
        "ptr_is_null(_exc_first_argument_member(tag))": True,
        # No keyword is one of BaseException's.
        f"_exc_check_keywords(tag, _obj_type_name_cstr({ARGUMENTS[0]}), {ARGUMENTS[2]})": "named",
        "_exc_init_slots: rc": False, "py_exc_state_setattr: rc": False,
        "member == 0": False, f"ptr_is_null({GIVEN[2]})": False, "member == 1 or member == 2": False, "member == 3": False, "member == 4": False,
        "rc >= 0 and ptr_is_null(state) != 0": False, "member == 5": True, "ptr_eq(state, load_ptr(roots, 0))": "itself",
        "flags & PY_FLAG_EXC_UNICODE_PAYLOAD": "unicode", "flags & PY_FLAG_EXC_OS_PAYLOAD": "system",
        "_type_of(pcc_gc_load_ptr(null(), source)) == PY_TYPE_TUPLE": True, f"ptr_is_null({items[1]})": False,
        "count == 1": "(few and not none)", "count > 1": "(not few)",
    }, {
        "_exc_keep_members(state, py_exc_member_family(state))": "Members()",
        "pcc_gc_store_ptr_plan_commit_locked(plan, state, ptr_add(state, 24), null())": "Hold(), KeepNone()",
        f"pcc_gc_store_ptr_plan_commit_locked(plan, state, ptr_add(state, 24), {loads[0]})": "Hold(), KeepOne()",
        f"pcc_gc_store_ptr_plan_commit_locked(plan, state, ptr_add(state, 24), {loads[1]})": "Hold(), KeepAll()",
        "atomic_rmw_i32('or', state, 12, PY_FLAG_EXC_ARGS_TUPLE, 'relaxed')": "Several()",
        "atomic_rmw_i32('and', state, 12, ~PY_FLAG_EXC_ARGS_TUPLE, 'relaxed')": "Single()", "pcc_gc_store_ptr_plan_finish(plan)": "LetGo()",
    }, quiet=(
        *CALL["quiet"], "given = stack_alloc(_EXC_INIT_SLOT_COUNT * C_POINTER_SIZE)",
        *(f"store_ptr(given, _EXC_INIT_{name} * C_POINTER_SIZE, {value})" for name, value in zip(("RECEIVER", "ARGS", "KWARGS"), ARGUMENTS, strict=True)),
        "pcc_gc_frame_enter(global_addr('pcc_exc_init_borrowed_map'), given)", "pcc_gc_frame_leave(given)",
        "rc: int = py_exc_state_ensure_slot(ptr_add(given, _EXC_INIT_RECEIVER * C_POINTER_SIZE))",
        f"member: int = _exc_state_member({GIVEN[1]})", "none = global_load_ptr('py_None')", "roots = stack_alloc(2 * C_POINTER_SIZE)",
        f"store_ptr(roots, 0, {GIVEN[0]})", f"store_ptr(roots, C_POINTER_SIZE, {GIVEN[2]})",
        "pcc_gc_frame_enter(global_addr('pcc_exc_state_setattr_borrowed_map'), roots)", "pcc_gc_frame_leave(roots)",
        "rc: int = py_exc_state_ensure_slot(roots)", "state = py_exc_state(load_ptr(roots, 0))", "v = load_ptr(roots, C_POINTER_SIZE)",
        # Only a cause or a context that is None is NULL.
        f"value = {GIVEN[2]}", "if ptr_eq(value, none) != 0:\n    value = null()",
        "flags: int = load_i32(state, 12)", "borrowed = stack_alloc(16)", "store_ptr(borrowed, 0, state)", f"store_ptr(borrowed, 8, {GIVEN[2]})",
        "pcc_gc_frame_enter(global_addr('pcc_unicode_borrowed_map'), borrowed)", "owned = stack_alloc(64)", "memset(owned, 0, 64)",
        "pcc_gc_frame_enter(global_addr('pcc_unicode_owned_map'), owned)", "source = ptr_add(borrowed, 8)",
        "pcc_py_gc_minor_graph_lock()", "pcc_py_gc_minor_graph_unlock()",
        "pcc_gc_store_root(ptr_add(owned, _SET_ARGS_TUPLE), pcc_gc_load_ptr(null(), source))",
        "count: int = 0", f"count = py_tuple_len({items[0]})", f"store_ptr(owned, _SET_ARGS_ITEM, py_tuple_get({items[0]}, 0))",
        "plan = stack_alloc(128)", "pcc_gc_store_ptr_plan_init(plan, null(), pcc_gc_backend())", "error = pcc_gc_load_ptr(null(), borrowed)",
        "_unicode_finish(borrowed, owned, 0)",
    ), into=("py_exc_init", "_exc_init_slots", "py_exc_state_setattr", "py_exc_set_args"), stops=CALL["stops"] | {
        "py_exc_init: return -1": (-1, None), f"return py_unicode_error_set_field(state, {record}": (0, "Record()"),
        f"return py_os_error_set_field(state, {record}": (0, "Record()"),
    }, follows=("result", "ok", "replacement"), substitutions=(*ARGUMENTS, *GIVEN, *loads, *CALL["answers"]))


EVENTS = (
    ("Hold", "The new value has a count."), ("KeepNone", "The exception keeps no argument."), ("KeepOne", "It keeps the one argument."),
    ("KeepAll", "It keeps the tuple of the arguments."), ("KeepShifted", "It keeps a tuple with the receiver in it."),
    ("Single", "Its flag says that what it keeps is no tuple of arguments."), ("Several", "Its flag says that it is one."),
    ("LetGo", "What it kept before loses its count."), ("Record", "The record that it has gets the arguments."),
    ("Members", "Its members get the values that they have from the earlier arguments."),
    ("Init", "``py_exc_init`` with the arguments."), ("InitNamed", "``py_exc_init`` with the arguments and the keywords."),
    ("InitShifted", "``py_exc_init`` with a tuple that has the receiver in it."),
    ("Overrun", "More arguments are written than there is place for."), ("Raise", "The exception goes on. Without it the answer is None."),
)
ORDER = (
    "initializer", "tupled", "within", "empty", "named", "many", "stateless", "plain", "few", "none", "kin", "itself", "alone", "unicode", "system",
    "settled", "fits", "failed",
)
FILES = {
    OWN: (QUICK, "_exception_init_given", "_exception_init_roots", "_exception_init_call"), "py_exc_objects.py": ("_exception_keep", "py_exc_set_args"),
    "py_obj_ops_dispatch.py": ("py_exc_init", "_exc_init_slots", "py_exc_state_setattr"), "py_class_members.py": ("_exception_init_call",),
}


def translate(root=RUNTIME):
    functions = {}
    for file, names in FILES.items():
        found = functions_of(root, file)
        for name in names:
            functions[ORDINARY if file == "py_class_members.py" else name] = found[name]
    functions["pcc_exception_keep"] = functions["_exception_keep"]
    # It puts the tuple that it makes for the one that it did not get.
    functions["_exception_init_call"] = renamed(functions["_exception_init_call"], "args", "given", parameter=True)
    functions["py_exc_init"] = renamed(functions["py_exc_init"], "slots", "given")
    called = {"0": "True", "_object_new_ref(global_load_ptr('py_None'))": "True"}
    short = {"1": "False", "-1": "True", "_answer_none(result_slot)": "True"}
    parts = [HEADER, events(EVENTS)]
    for title, about, ways, name, results in (
        ("quick", f"``{QUICK}``.", quick(functions, QUICK), QUICK, short),
        ("quick_roots", "``_exception_init_roots``.", quick(functions, "_exception_init_roots"), "_exception_init_roots", short),
        ("plain_called", "``BaseException.__init__`` with a tuple of its arguments.", plain(functions), ORDINARY, called),
        ("own_called", "The ``__init__`` of a class with members of its own, with a tuple of its arguments.", own(functions), ORDINARY, called),
    ):
        parts.append(written(title, about, ways.write(name, results), ORDER))
        ways.nothing_left()
    return "".join(parts)


HEADER = '''"""What the ``__init__`` of a builtin exception class does with the arguments of a call, and with a tuple of them, translated from its source.

Written by ``python -m pcc.proof.extract_exception_init``. Do not edit: change
the runtime and write it again. ``initializer`` says that the method is such an
``__init__``, ``plain`` that it is BaseException's. ``tupled`` says that the call
has a tuple, ``within`` that the receiver is its first value, ``empty`` that
there is none, ``named`` that there are keywords, ``many`` that there are more
arguments than the short way takes, ``few`` that there are not two and ``none``
that there is none. ``stateless`` says that the receiver keeps no exception
state, ``itself`` that it is that state, ``kin`` that its members are those of
the class, ``fits`` that it is an instance of the class, and ``unicode`` and
``system`` that a record of such an error keeps the arguments. ``alone`` says
that no other thread runs, ``settled`` that the exception keeps this argument
already, and ``failed`` that ``py_exc_init`` raises. Each function answers whether
it has made the call, with what it did.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
