"""Read how a process with one thread takes, appends, replaces and pops an item of a list, on the short way and on the long one.

``python -m pcc.proof.extract_lone_list`` reads ``pcc_list_item_alone``,
``pcc_list_append_alone``, ``pcc_list_store_alone`` and ``pcc_list_pop_alone``
of ``py_list.py``, what they stand for, and the callers that ask them first. It prints
``pcc/proof/lone_list_source.py``. A test repeats this. ``ways.py`` goes through
the functions; the tables below belong to what is trusted.

Known here: the process has one thread, the collector is GC0 with plain
settings, no switch of the collector waits, the log is off, and a list is as
long as it says. ``Set`` is one event on both ways: the place owns the new item
and lets go of the old one. On the short way that is ``pcc_gc_store_alone``, for
which ``lone_store.py`` stands, on the long one a store plan, whose finish lets
go of the old item once the list is unlocked.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.extract_lone_store import ORDINARY
from pcc.proof.ways import RUNTIME, Unsupported, Ways, events, functions_of, statements, without, written

FILES = (
    "py_list.py", "py_obj.py", "freestanding_gc_root_operations.py", "py_iter.py", "py_obj_ops_dispatch.py", "py_int_core.py",
    "py_list_native_entry.py", "py_protocol_runtime.py",
)
LENGTH = "load_i64(lst, PYLISTOBJECT_LENGTH_OFFSET)"
#: Where an item is: a place from the end counts from the length.
PLACES = {
    "i < 0": "negative", f"i + {LENGTH} < 0": "before", f"i >= {LENGTH}": "after",
    # It is below 0 before the length is added.
    f"i + {LENGTH} >= {LENGTH}": False,
}
FLAG = "load_i32({}, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_DEALLOCATING"
SHORT_LIST = {
    "pcc_gc_counts_alone()": True, "ptr_is_null(lst)": "(not address)", "is_tagged_int(lst)": "(not address)",
    "load_i32(lst, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_LIST": "listed", FLAG.format("lst"): "leaving",
}
#: ``pcc_gc_hold_alone``.
SHORT_HOLD = {ORDINARY.format("tag"): "ordinary", "flags & PY_FLAG_GC_DEALLOCATING": "dying", "flags & PY_FLAG_IMMORTAL": "lasting", "count <= 0": "dead"}
SHORT_READS = (
    "tag: int = load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET)", "flags: int = load_i32(item, PYOBJECTHEADER_FLAGS_OFFSET)",
    "count: int = load_i64(item, PYOBJECTHEADER_REFCOUNT_OFFSET)",
)
SHORT_UP = {"store_i64(item, PYOBJECTHEADER_REFCOUNT_OFFSET, count + 1)": "Up()"}
#: ``pcc_gc_init_admitted_ptr_locked`` in a process with one thread, where the exchange succeeds.
LONG_HOLD = {
    "ptr_is_null(value)": "(not some)", "is_tagged_int(value)": "small", ORDINARY.format("tag"): "ordinary", "flags & PY_FLAG_GC_DEALLOCATING": "dying",
    "flags & PY_FLAG_IMMORTAL": "lasting", "references <= 0": "dead", "references == 9223372036854775807": False,
    "atomic_cas_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, references, references + 1, 'relaxed', 'relaxed') != references": ("(not True)", "Up()"),
}
LONG_READS = (
    "tag: i64 = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)", "flags: i64 = load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET)",
    "references: i64 = atomic_load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, 'relaxed')",
)
PLAIN = {
    "atomic_load_i64(global_addr('pcc_gc_foreign_lease_active'), 0, 'acquire') < 0": False,
    "load_i32(global_addr('pcc_gc_refcount_atomic'), 0) == 0": False, "load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0)": False,
}


SHORT_HOLDS = ("_is_list_alone", "pcc_gc_hold_alone")
LONG_HOLDS = ("_container_fast_admitted", "_append_mode_admitted_locked", "_normalize_index", "pcc_gc_try_init_ptr_locked", "pcc_gc_init_admitted_ptr_locked")


def item(functions):
    """``pcc_list_item_alone``, and ``_list_get_gc0``, with which each read of an item goes on after it."""
    short = Ways(functions, {
        **SHORT_LIST, **PLACES, "is_tagged_int(item)": "small", "ptr_is_null(item)": "(not some)", **SHORT_HOLD,
    }, SHORT_UP, quiet=(
        "item = load_ptr(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), i * C_POINTER_SIZE)",
        f"item = load_ptr(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), (i + {LENGTH}) * C_POINTER_SIZE)", *SHORT_READS,
    ), into=SHORT_HOLDS, follows=("i", "length"), substitutions=(LENGTH, f"i + {LENGTH}"))
    cell = ("ptr_is_null(cell)", "ptr_is_null(source)", "ptr_eq(cell, source)")
    long = Ways(functions, {
        **PLAIN, "load_i32(global_addr('pcc_gc_refcount_atomic'), 0)": True, FLAG.format("lst"): "leaving", **PLACES, "-1 < 0": True, "raising": "raising",
        **dict.fromkeys(cell, False), **LONG_HOLD,
    }, {"py_raise_owned(py_exc_new(5, cstr('list index out of range')))": "Raise()"}, quiet=(
        "store_i64(taken, 0, 0)", "store_i64(taken, 0, 1)", "_list_lock(lst)", "_list_unlock(lst)", "cell = stack_alloc(8)", "store_ptr(cell, 0, null())",
        "source = ptr_add(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), i * C_POINTER_SIZE)",
        f"source = ptr_add(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), (i + {LENGTH}) * C_POINTER_SIZE)",
        "value = load_ptr(source, 0)", "store_ptr(cell, 0, value)", *LONG_READS,
    ), into=LONG_HOLDS, follows=("i",), substitutions=(LENGTH, f"i + {LENGTH}"))
    return short, long


def append_item(functions):
    """``pcc_list_append_alone``, and ``_append_existing_capacity_gc0``, with which an append goes on after it."""
    short = Ways(functions, {
        **SHORT_LIST, "ptr_is_null(item)": "(not some)", "length >= load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET)": "full",
        "is_tagged_int(item)": "small", **SHORT_HOLD,
    }, {
        **SHORT_UP, "store_ptr(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), length * C_POINTER_SIZE, item)": "Put()",
        "store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)": "Longer()",
    }, quiet=(f"length: int = {LENGTH}", *SHORT_READS), into=SHORT_HOLDS)
    place = "ptr_add(items, length * C_POINTER_SIZE)"
    long = Ways(functions, {
        **PLAIN, "_list_is_sane(lst, -101)": True, FLAG.format("lst"): "leaving", "length >= capacity": "full",
        f"ptr_is_null({place})": False, "ptr_is_null(item_slot)": False, f"ptr_eq({place}, item_slot)": False, **LONG_HOLD,
    }, {f"store_ptr({place}, 0, value)": "Put()", "store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)": "Longer()"}, quiet=(
        "locked = load_ptr(list_slot, 0)", "_list_lock(locked)", "_list_unlock(locked)", "lst = load_ptr(list_slot, 0)", f"length: int = {LENGTH}",
        "capacity: int = load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET)", "items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)",
        "value = load_ptr(item_slot, 0)", *LONG_READS,
    ), into=LONG_HOLDS, substitutions=(place,), stops={"full_items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)": (0, "Grow()")})
    return short, long


def append_taken(functions):
    """``pcc_list_append_take``, which goes on with the append and lets go of the item."""
    return Ways(functions, {
        "ptr_is_null(item)": "(not some)", **SHORT_LIST, "length < load_i64(lst, PYLISTOBJECT_CAPACITY_OFFSET)": "(not full)",
    }, {
        "store_ptr(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), length * C_POINTER_SIZE, item)": "Put()",
        "store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, length + 1)": "Longer()", "py_list_append(lst, item)": "Appended()", "py_decref(item)": "Down()",
    }, quiet=(f"length: int = {LENGTH}",), into=("_is_list_alone",))


def entry(functions, name, body, holds):
    """An entry of ``py_list_native_entry.py`` without its short way, and what it goes into."""
    inner = f"pcc_list_body_{name}"
    return {**functions, name: without_first(functions[name]), inner: body}, (inner, *holds)


#: What an entry does for the frames of a collector that moves objects.
FRAME = ("inputs = stack_alloc({} * 8)", "store_ptr(inputs, 0 * 8, lst)", "lst = load_ptr(inputs, 0 * 8)", "locked = load_ptr(list_slot, 0)",
         "_list_lock(locked)", "_list_unlock(locked)", "lst = load_ptr(list_slot, 0)", "list_slot = stack_alloc(8)", "store_ptr(list_slot, 0, lst)",
         "items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)")


def framed(inputs):
    return tuple(text.format(inputs) for text in FRAME)


def store_item(functions, entries):
    """``pcc_list_store_alone``, and ``py_list_setitem`` after it."""
    short = Ways(functions, {
        "ptr_is_null(item)": "(not some)", **SHORT_LIST, **PLACES,
        **{f"pcc_gc_store_alone(ptr_add(load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET), {place} * C_POINTER_SIZE), item)": ("counted", "Set()")
           for place in ("i", f"(i + {LENGTH})")},
    }, {}, into=("_is_list_alone",), follows=("i", "length"), substitutions=(LENGTH, f"i + {LENGTH}"))
    name = "py_list_setitem"
    functions, into = entry({**functions, **entries}, name, functions[f"_native_body_{name}"], ("_list_set_item_transaction", "_normalize_index"))
    long = Ways(functions, {
        "load_i32(global_addr('pcc_gc_config_initialized'), 0)": True, "_ptr_is_list(lst)": True, "_list_type_ok(lst, -104)": True,
        "_list_shape_ok(lst, -104)": True, f"{LENGTH} < 0": False, **PLACES, "-1 < 0": True, "-1": True, "committed == 0": False,
    }, {
        **{f"committed: int = pcc_gc_store_ptr_plan_commit_locked(store_plan, lst, ptr_add(items, {place} * 8), item)": "Set()" for place in ("i", f"(i + {LENGTH})")},
        "py_raise_owned(py_exc_new(5, cstr('list assignment index out of range')))": "Raise()",
    }, quiet=(
        *framed(2), "store_ptr(inputs, 1 * 8, item)", "item = load_ptr(inputs, 1 * 8)", "item_slot = stack_alloc(8)", "store_ptr(item_slot, 0, item)",
        "item = load_ptr(item_slot, 0)", "backend: int = pcc_gc_backend()", "store_plan = stack_alloc(128)",
        "pcc_gc_store_ptr_plan_init(store_plan, load_ptr(list_slot, 0), backend)", "pcc_gc_store_ptr_plan_finish(store_plan)",
    ), into=into, follows=("i", "idx", "length"), substitutions=(LENGTH, f"i + {LENGTH}", "-1"))
    return short, long


def pop_item(functions, entries):
    """``pcc_list_pop_alone``, and ``py_list_pop`` after it."""
    places = ("i", f"(i + {LENGTH})")
    inner = {f"{place} < {LENGTH} - 1": "inner" for place in ("i", f"i + {LENGTH}")}
    shorter = {f"store_i64(lst, PYLISTOBJECT_LENGTH_OFFSET, {LENGTH} - 1)": "Shorter()"}
    after = [(f"{place} + 1", f"{LENGTH} - {place} - 1") for place in places]
    after[1] = (f"i + {LENGTH} + 1", after[1][1])
    short = Ways(functions, {**SHORT_LIST, **PLACES, "ptr_is_null(item)": "(not some)", **inner}, {
        **{f"memmove(ptr_add(items, {place} * C_POINTER_SIZE), ptr_add(items, ({next}) * C_POINTER_SIZE), ({rest}) * C_POINTER_SIZE)": "Close()"
           for place, (next, rest) in zip(places, after, strict=True)}, **shorter,
    }, quiet=("items = load_ptr(lst, PYLISTOBJECT_ITEMS_OFFSET)", *(f"item = load_ptr(items, {place} * C_POINTER_SIZE)" for place in places)),
        into=("_is_list_alone",), follows=("i", "length"), substitutions=(LENGTH, f"i + {LENGTH}"))
    name = "py_list_pop"
    functions, into = entry({**functions, **entries}, name, functions[f"_native_body_{name}"], ("_normalize_index",))
    long = Ways(functions, {
        "load_i32(global_addr('pcc_gc_config_initialized'), 0)": True, "_list_type_ok(lst, -120)": True, "ptr_is_null(result_handle)": False,
        "_list_shape_ok(lst, -120)": True, **PLACES, "-1 < 0": True, **inner, f"{LENGTH} == 0": "empty",
    }, {
        **{f"memmove(ptr_add(items, {place} * 8), ptr_add(items, ({next}) * 8), ({rest}) * 8)": "Close()"
           for place, (next, rest) in zip(places, after, strict=True)}, **shorter, "py_raise_owned(py_exc_new(5, message))": "Raise()",
    }, quiet=(
        *framed(1), "native_frame_bytes: int = 40", "native_range_capacity: int = 8", "native_ranges_bytes: int = 128", "pcc_thread_no_park_enter()",
        "frame = stack_alloc(40)", "memset(frame, 0, native_frame_bytes)", "ranges = stack_alloc(128)",
        "pcc_gc_native_frame_enter(frame, ranges, native_range_capacity)", "pcc_thread_no_park_exit()", "pcc_gc_native_frame_leave(frame)",
        "result_slot = stack_alloc(8)", "store_ptr(result_slot, 0, null())", "result_handle = pcc_gc_native_root_bind_range(result_slot, 1)",
        "pcc_gc_native_root_unbind(result_handle)", "message = cstr('pop index out of range')", "message = cstr('pop from empty list')",
        *(f"v = pcc_gc_load_ptr(lst, ptr_add(items, {place} * 8))" for place in places), "store_ptr(result_slot, 0, v)",
    ), into=into, follows=("i", "idx", "length"), substitutions=(LENGTH, f"i + {LENGTH}", "load_ptr(result_slot, 0)"))
    return short, long


#: What a function asks before it goes on as it did, by its name.
FIRST = {
    "py_list_setitem": "if pcc_list_store_alone(lst, i, item) != 0:\n    return 0",
    "py_list_pop": "popped = pcc_list_pop_alone(lst, i)\nif ptr_is_null(popped) == 0:\n    return popped",
    "py_obj_assign_subscript": "if is_tagged_int(key) != 0 and pcc_list_store_alone(o, untag_int(key), value) != 0:\n    return 0",
    "py_list_append": "if pcc_list_append_alone(lst, item) != 0:\n    return",
    **{name: "item = pcc_list_item_alone(lst, i)\nif ptr_is_null(item) == 0:\n    return item" for name in ("py_list_get", "py_list_getitem", "py_list_loop_item")},
    "py_obj_private_for_next": """
if index >= 0:
    listed = pcc_list_item_alone(load_ptr(owner_slot, 0), index)
    if ptr_is_null(listed) == 0:
        store_i64(cursor, 0, index + 1)
        return listed""",
    "py_obj_subscript": """
if is_tagged_int(k) != 0:
    item = pcc_list_item_alone(o, untag_int(k))
    if ptr_is_null(item) == 0:
        return item""",
}


def without_first(function):
    for node in ast.parse(FIRST[function.name]).body:
        function = without(function, ast.unparse(node))
    return function


def goes_on(functions, name, body, raising=None):
    """That an entry of ``py_list_native_entry.py`` goes on with the read or the append of this proof, for a list."""
    step = "_append_existing_capacity_gc0(cells, ptr_add(cells, 8))" if raising is None else f"_list_get_gc0(lst, i, {raising}, taken)"
    asks = {"load_i32(global_addr('pcc_gc_config_initialized'), 0)": True}
    quiet = ["store_ptr(inputs, 0 * 8, lst)", "lst = load_ptr(inputs, 0 * 8)"]
    if raising is None:
        asks.update({"ptr_is_null(lst)": False, "ptr_is_null(item)": False, "appended > 0": True})
        quiet += ["inputs = stack_alloc(2 * 8)", "store_ptr(inputs, 1 * 8, item)", "item = load_ptr(inputs, 1 * 8)", "cells = stack_alloc(16)",
                  "store_ptr(cells, 0, lst)", "store_ptr(cells, 8, item)", f"appended: int = {step}"]
    else:
        asks.update({("_ptr_is_list(lst)" if name == "py_list_loop_item" else "_list_type_ok(lst, -103)"): True, "load_i64(taken, 0)": True})
        quiet += ["inputs = stack_alloc(1 * 8)", "taken = stack_alloc(8)", f"fast = {step}"]
    inner = f"pcc_list_body_{name}"
    ways = Ways({name: without_first(functions[name]), inner: body}, asks, {}, quiet=quiet, into=(inner,))
    if ways.write(name, {"None": "True", "fast": "True"}) != "Both(True, [])":
        raise Unsupported(name)
    ways.nothing_left()


def loop_step(functions):
    """``py_obj_private_for_next`` for a place in a list, up to what follows its short way and from there."""
    name, reads = "py_obj_private_for_next", ("index: int = load_i64(cursor, 0)",)
    short = Ways(functions, {"index >= 0": True, "ptr_is_null(listed)": "(not taken)"}, {"store_i64(cursor, 0, index + 1)": "Next()"}, quiet=(
        *reads, "listed = pcc_list_item_alone(load_ptr(owner_slot, 0), index)",
    ), stops={"current = pcc_gc_load_ptr(null(), owner_slot)": ("declined", None)})
    long = Ways({name: without_first(functions[name])}, {
        "index < 0": False, "ptr_is_null(current)": False, "_type_of(current) == PY_TYPE_BYTES": False, "_type_of(current) == PY_TYPE_TUPLE": False,
        "_type_of(current) != PY_TYPE_LIST": "(not listed)",
        "load_i32(global_addr('pcc_gc_list_container_mode'), 0)": True, "index >= length": "after",
        # py_list_get has the same item as the short way.
        "ptr_is_null(item)": False,
    }, {"store_i64(cursor, 0, index + 1)": "Next()", "_iter_exhausted(1)": "End()"}, quiet=(
        *reads, "current = pcc_gc_load_ptr(null(), owner_slot)", "length: int = py_list_len(current)", "item = py_list_get(current, index)",
    ), stops={"iterator = _iter_new(current)": "Other()"})
    return short, long


def subscript(functions):
    """``py_obj_subscript`` for a small integer, up to what follows its short way and from there."""
    name = "py_obj_subscript"
    short = Ways(functions, {"is_tagged_int(k)": True, "ptr_is_null(item)": "(not taken)"}, {}, quiet=("item = pcc_list_item_alone(o, untag_int(k))",), stops={
        "out = py_obj_getitem(o, k)": ("declined", None),
    })
    # A slice is no small integer, so this asks for nothing.
    sequence = ast.unparse(ast.parse(" or ".join(f"tag == PY_TYPE_{kind}" for kind in ("LIST", "TUPLE", "STR", "BYTES", "BYTEARRAY"))))
    long = Ways({**functions, name: without_first(functions[name])}, {
        "ptr_is_null(o)": False, "ptr_is_null(k)": False, "pcc_capi_is_cext_type_tag(tag)": False, "tag == PY_TYPE_LIST": "listed",
        sequence: "sequence", "_key_is_slice(k)": False, "is_tagged_int(k)": True,
        "ptr_is_null(py_list_get(o, untag_int(k)))": False, "ptr_is_null(None)": True,
        # A caller of this has no error waiting.
        "py_err_occurred()": False,
    }, {"_subscript_raise_missing(o, k)": "Raise()"}, quiet=("tag: int = _type_of(o)", "pcc_diagnostics_runtime_log_event_code(7, 1, tag, _type_of(k), o)"), into=(
        "py_obj_getitem", "py_sequence_index_i64", "py_int_value_i64",
    ), substitutions=("cstr('list indices must be integers or slices, not ')", "cstr('')"),
        stops={"if tag == PY_TYPE_TUPLE:": "Other()"})
    return short, long


def assign_subscript(functions):
    """``py_obj_assign_subscript`` for a small integer: its short way, and the ordinary one for a list, which is ``py_list_setitem``."""
    name = "py_obj_assign_subscript"
    short = Ways(functions, {"is_tagged_int(key)": True, "pcc_list_store_alone(o, untag_int(key), value)": "taken"}, {}, stops={
        "status: int = py_obj_setitem(o, key, value)": ("declined", None),
    })
    stored = "py_list_setitem(o, untag_int(key), value)"
    long = Ways({**functions, name: without_first(functions[name])}, {
        "ptr_is_null(o)": False, "ptr_is_null(key)": False, "pcc_capi_is_cext_type_tag(tag)": False, "tag == PY_TYPE_LIST": "listed",
        "_key_is_slice(key)": False, "is_tagged_int(key)": True, "py_err_occurred()": False, f"{stored} < 0": False,
        "tag == PY_TYPE_BYTEARRAY": "bytes",
    }, {}, quiet=("tag: int = _type_of(o)", "pcc_diagnostics_runtime_log_event_code(7, 3, tag, _type_of(key), o)"), into=(
        "py_obj_setitem", "py_sequence_index_i64", "py_int_value_i64",
    ), substitutions=("cstr('list indices must be integers or slices, not ')", "cstr('')", stored),
        stops={"if tag == PY_TYPE_DICT:": (0, "Other()")})
    return short, long


ITEM_QUESTIONS = ("address", "listed", "leaving", "negative", "before", "after", "raising", "full", "some", "small", "ordinary", "dying", "lasting", "dead", "counted", "inner", "empty")
CALLER_QUESTIONS = ("taken", "listed", "after", "sequence", "bytes")


def translate(root=RUNTIME):
    lists, objects, roots, loops, operations, integers, entries, protocols = (functions_of(root, name) for name in FILES)
    here = {
        **lists, "pcc_gc_hold_alone": objects["pcc_gc_hold_alone"],
        **{name: roots[name] for name in ("pcc_gc_try_init_ptr_locked", "pcc_gc_init_admitted_ptr_locked")},
    }
    for name, raising in (("py_list_append", None), ("py_list_get", 0), ("py_list_getitem", 1), ("py_list_loop_item", 0)):
        goes_on(entries, name, lists[f"_native_body_{name}"], raising)
    text, no = HEADER, {"0": "False", "null()": "False", "None": "False", "'declined'": "False"}
    asked = {
        "py_obj_subscript": operations["py_obj_subscript"], "py_obj_getitem": operations["py_obj_getitem"],
        "py_sequence_index_i64": protocols["py_sequence_index_i64"], "py_int_value_i64": integers["py_int_value_i64"],
    }
    assigned = {**asked, **{name: operations[name] for name in ("py_obj_assign_subscript", "py_obj_setitem")}}
    from_entries = {name: entries[name] for name in ("py_list_setitem", "py_list_pop")}
    for (short, long), (name, first, yes), (title, function, about, answer), questions in (
        (item(here), ("item_alone", "pcc_list_item_alone", "item"), ("item", "_list_get_gc0", "The read of an item under the lock of the list", "load_ptr(cell, 0)"), ITEM_QUESTIONS),
        (append_item(here), ("append_alone", "pcc_list_append_alone", "1"), ("append_item", "_append_existing_capacity_gc0", "The append under the lock of the list", "1"), ITEM_QUESTIONS),
        (loop_step(loops), ("step_alone", "py_obj_private_for_next", "listed"), ("step", "py_obj_private_for_next", "The step of a loop from there", "item"), CALLER_QUESTIONS),
        (subscript(asked), ("subscript_alone", "py_obj_subscript", "item"), ("subscript", "py_obj_subscript", "A subscript from there", "py_list_get(o, untag_int(k))"), CALLER_QUESTIONS),
        (store_item(here, from_entries), ("store_alone", "pcc_list_store_alone", "1"), ("store_item", "py_list_setitem", "The assignment to a place under the lock of the list", "0"), ITEM_QUESTIONS),
        (pop_item(here, from_entries), ("pop_alone", "pcc_list_pop_alone", "item"), ("pop_item", "py_list_pop", "The pop under the lock of the list", "load_ptr(result_slot, 0)"), ITEM_QUESTIONS),
        (assign_subscript(assigned), ("assign_alone", "py_obj_assign_subscript", "0"), ("assign", "py_obj_assign_subscript", "The assignment to a subscript from there", "py_list_setitem(o, untag_int(key), value)"), CALLER_QUESTIONS),
    ):
        text += written(name, f"``{first}``" + (" up to where the ordinary way begins." if first == function else "."), short.write(first, {**no, yes: "True"}), questions)
        text += written(title, f"{about}: ``{function}``.", long.write(function, {**no, "-1": "False", answer: "True"}), questions)
        short.nothing_left()
        long.nothing_left()
    taken = append_taken(here)
    text += written("append_take", "``pcc_list_append_take``.", taken.write("pcc_list_append_take", {"None": "True"}), ITEM_QUESTIONS)
    taken.nothing_left()
    return text


HEADER = '''"""How a process with one thread reads, appends, replaces and pops an item of a list, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_list``. Do not edit: change the
runtime and write it again. The process has one thread and GC0 with plain
settings, no switch of the collector waits, the log is off and a list is as long
as it says. A function answers whether it has the item or the append is done,
with the list of what it did. The questions:

``address``: the list is neither NULL nor an immediate; ``listed``: it is a list;
``leaving``: it is being deallocated; ``negative``: the place counts from the end;
``before`` and ``after``: it is before the first item, after the last;
``raising``: the caller wants an exception for that; ``full``: the list has no
room; ``some``: the item is not NULL; ``small``: it is an immediate; ``ordinary``:
its type is one that is counted here; ``dying``, ``lasting``, ``dead``: it is being
deallocated, is immortal, has no reference. Of a caller: ``taken``: the short way
had an item; ``sequence``: the object is a builtin sequence. ``counted``:
``pcc_gc_store_alone`` takes the value; ``inner``: the place is not the last;
``empty``: the list has no item; ``bytes``: the object is a bytearray.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
''' + events((
    ("Up", "The count of the item is one more."), ("Put", "The place after the last item has it."), ("Longer", "The list has one item more."),
    ("Grow", "The items get another place."), ("Raise", "IndexError is raised."), ("Next", "The loop goes on with the next place."),
    ("End", "The loop is over."), ("Other", "Something else decides."), ("Set", "The place has the new item, and the old one is let go."),
    ("Close", "The items after the place come one place down."), ("Shorter", "The list has one item less."),
    ("Appended", "``py_list_append`` has appended the item, which the list then holds too."), ("Down", "The count of the item is one less."),
))


if __name__ == "__main__":
    sys.stdout.write(translate())
