"""Read who changes or frees the tables of a dict, and what an empty dict has in place of its own.

``python -m pcc.proof.extract_dict_tables`` reads ``py_dict.py``, the end of a
dict in ``py_obj_dealloc.py``, the collector's clearing of one in
``freestanding_gc_sweep_slots.py`` and the count of its bytes in
``py_obj_gc.py``, and prints ``pcc/proof/dict_tables_source.py``. A test
repeats this. ``ways.py`` goes through the functions; the tables below belong
to what is trusted.

``WRITERS`` names every function of ``py_dict.py`` that stores to the tables of
a dict or to the fields that name them, or frees tables, with the reason why
the shared ones are safe from it. A function that is not there is refused.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import RUNTIME, Unsupported, Ways, events, functions_of, statements, written

DICTS, DEALLOC, SWEEP, SNAPSHOT = FILES = ("py_dict.py", "py_obj_dealloc.py", "freestanding_gc_sweep_slots.py", "py_obj_gc.py")
CAPACITY = "load_i64(d, PYDICTOBJECT_CAPACITY_OFFSET)"
USED = "load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET)"
SHARED = "_DICT_NO_TABLES"

ROOM, FOUND, WAYS, NEW = "asks for room", "changes an entry that the probe found", "its ways are below", "fills tables that no dict has yet"
WRITERS = {
    "_dict_insert_fast0": ROOM, "_dict_insert_rooted_slot": ROOM, "_dict_set_gc0_locked": ROOM, "_dict_put_run": ROOM,
    "_dict_set_fast0": FOUND, "_dict_replace_value_rooted_slot": FOUND, "_dict_del_rooted_slot": FOUND,
    "_dict_take_entry_locked": FOUND, "_dict_take_last_locked": FOUND, "_dict_mark_removed_locked": FOUND,
    "_dict_slot_set_core": FOUND,
    "_dict_first_tables": WAYS, "_rehash": WAYS, "_dict_clear_small_locked": WAYS, "py_dict_clear": WAYS, "_dict_take_tables": WAYS,
    "_dict_fill_alone": WAYS,
    "_dict_with_tables": NEW, "_dict_new_with_capacity": NEW, "_alloc_tables": NEW, "_dict_index_entries": NEW, "_dict_keep_entries": NEW,
    "_dict_value_words": NEW, "_dict_fromkeys_plain": NEW, "_dict_update_plain": NEW,
}
#: Where a store goes: the argument with its address, and the names that lead to a dict or its tables.
STORES = {
    "store_i64": 0, "store_ptr": 0, "free": 0, "memset": 0, "_memcpy": 0, "pcc_gc_try_init_ptr_locked": 0,
    "pcc_gc_store_ptr": 1, "pcc_gc_store_ptr_plan_commit_locked": 2,
}
PLACES = {
    "indices", "entries", "entry", "field", "key_field", "value_field", "old_indices", "old_entries", "new_indices", "new_entries",
    "PYDICTOBJECT_INDICES_OFFSET", "PYDICTOBJECT_ENTRIES_OFFSET", "_KEPT_INDICES",
}
FIELDS = {"PYDICTOBJECT_INDICES_OFFSET", "PYDICTOBJECT_ENTRIES_OFFSET", "PYDICTOBJECT_CAPACITY_OFFSET", "PYDICTOBJECT_ENTRIES_USED_OFFSET"}
#: The fields of a table in the cells of the probe, which are words of its caller.
NO_TABLES = {"found"}


def writes(function):
    """Whether the function stores to the tables of a dict, or frees some."""
    for node in ast.walk(function):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id not in STORES:
            continue
        place = {item.id for item in ast.walk(node.args[STORES[node.func.id]]) if isinstance(item, ast.Name)}
        field = {node.args[1].id} if len(node.args) > 1 and isinstance(node.args[1], ast.Name) else set()
        if not place & NO_TABLES and (place & PLACES or field & FIELDS):
            return True
    return False


def same_writers(functions, root):
    with open(f"{root}/{DICTS}", encoding="utf-8") as handle:
        here = [item.name for item in ast.parse(handle.read()).body if isinstance(item, ast.FunctionDef)]
    found = {name for name in here if writes(functions[name])}
    if found != set(WRITERS):
        raise Unsupported("writers of tables: " + ", ".join(sorted(found ^ set(WRITERS))))


# -- numbers -------------------------------------------------------------------


def constant(tree, name):
    (value,) = (item.value for item in tree.body if isinstance(item, ast.Assign) and ast.unparse(item.targets[0]) == name)
    return ast.literal_eval(value)


def expression(text, names):
    """A number or a question of the source, with these names for what it reads."""
    for old, new in names.items():
        text = text.replace(old, new)
    node = ast.parse(text, mode="eval").body
    left = {item.id for item in ast.walk(node) if isinstance(item, ast.Name)} - {"capacity", "used", "asked"}
    if left or any(isinstance(item, (ast.Call, ast.Attribute)) for item in ast.walk(node)):
        raise Unsupported(text)
    return ast.unparse(node)


def compared(function, left):
    """The one comparison in a function that has this on its left and is no comparison with 0."""
    found = [node for node in ast.walk(function) if isinstance(node, ast.Compare) and ast.unparse(node.left) == left
             and ast.unparse(node.comparators[0]) != "0" and not isinstance(node.ops[0], (ast.Eq, ast.NotEq))]
    if len(found) != 1:
        raise Unsupported(f"{function.name}: {left}")
    return ast.unparse(found[0])


def assigned_to(function, name):
    (value,) = (node.value for node in ast.walk(function) if isinstance(node, (ast.Assign, ast.AnnAssign))
                and ast.unparse(node.target if isinstance(node, ast.AnnAssign) else node.targets[0]) == name)
    return ast.unparse(value)


def rooms(functions):
    """When each insert finds room, by the capacity and the number of used entries."""
    limit = assigned_to(functions["_dict_put_run"], "limit")
    return {
        "_dict_insert_fast0": "not " + compared(functions["_dict_insert_fast0"], "ei").replace("ei", "used"),
        "_dict_insert_rooted_slot": compared(functions["_dict_insert_rooted_slot"], "entries_used").replace("entries_used", "used"),
        "_dict_set_gc0_locked": compared(functions["_dict_set_gc0_locked"], "used").replace(CAPACITY, "capacity"),
        "_dict_put_run": compared(functions["_dict_put_run"], "used").replace("limit", "(" + limit.replace(CAPACITY, "capacity") + ")"),
    }


def only(function, text):
    """The function returns this, and does nothing else."""
    (last,) = statements(function)
    if not isinstance(last, ast.Return):
        raise Unsupported(function.name)
    found = last.value
    if text == "place":
        if ast.unparse(found.func) != "ptr_add" or ast.unparse(found.args[0]) != "indices":
            raise Unsupported(function.name)
        return ast.unparse(found.args[1])
    if ast.unparse(found.func) != "malloc":
        raise Unsupported(function.name)
    return ast.unparse(found.args[0])


def doubled(function):
    """The capacity that a function starts with and doubles until the entries fit."""
    first, *more = (node for node in ast.walk(function) if isinstance(node, (ast.Assign, ast.AnnAssign))
                    and ast.unparse(node.target if isinstance(node, ast.AnnAssign) else node.targets[0]) == "capacity")
    if [ast.unparse(node) for node in more] != ["capacity = capacity * 2"]:
        raise Unsupported(f"{function.name}: capacity")
    return ast.literal_eval(first.value)


def declined(function):
    """When ``_rehash`` leaves the tables as they are, by the asked capacity and that of the dict."""
    (test,) = (node.test.values[0] for node in ast.walk(function) if isinstance(node, ast.If) and isinstance(node.test, ast.BoolOp)
               and isinstance(node.test.op, ast.Or) and "old_entries_used + more" in ast.unparse(node.test))
    return ast.unparse(test).replace("new_capacity", "asked").replace("old_capacity", "capacity")


def shared_words(tree, functions):
    """The words of the shared tables, and the number of used entries of a new dict."""
    (call,) = (item.value for item in tree.body if isinstance(item, ast.Expr) and isinstance(item.value, ast.Call)
               and ast.unparse(item.value.func) == "define_global_i64_array" and ast.literal_eval(item.value.args[0]) == "pcc_dict_no_tables")
    first, last = statements(functions["py_dict_new"])
    if ast.unparse(first) != "tables = global_addr('pcc_dict_no_tables')":
        raise Unsupported("py_dict_new")
    given = [ast.unparse(item) for item in last.value.args]
    if ast.unparse(last.value.func) != "_dict_with_tables" or given[:3] != ["tables", f"_tables_entries(tables, {SHARED})", SHARED]:
        raise Unsupported("py_dict_new")
    return [ast.literal_eval(item) for item in call.args[1:]], int(given[3])


# -- ways ----------------------------------------------------------------------

LOCKS = {"_dict_graph_table_lock(d)": "Lock()", "_dict_graph_table_unlock(d)": "Unlock()"}
FIRST = {
    **LOCKS, "store_ptr(d, PYDICTOBJECT_INDICES_OFFSET, indices)": "Give()", "free(indices)": "FreeNew()",
}


def first_quiet(asked):
    """What ``_dict_first_tables`` does besides, where it is asked for this capacity."""
    return (
        f"if {asked} < _FIRST_CAPACITY:\n    capacity = _FIRST_CAPACITY", f"indices = _alloc_tables({asked}, 1)", "alone: int = pcc_gc_counts_alone()",
        f"store_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET, _tables_entries(indices, {asked}))", "store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, 0)",
        f"store_i64(d, PYDICTOBJECT_CAPACITY_OFFSET, {asked})",
    )


#: Another carrier may have given it tables since the first question.
FIRST_ASKS = {f"_dict_first_tables: {CAPACITY} == {SHARED}": "still", "ptr_is_null(indices)": "(not memory)", "alone": "alone"}
QUESTIONS = ("shared", "still", "memory", "alone", "large", "unused", "small", "given")


def ways(functions):
    """Each function with the name of its checked one, what it is about, and its ways."""
    def first(asked, asks=(), stops=None):
        return Ways(functions, {**FIRST_ASKS, **dict(asks)}, FIRST, first_quiet(asked), ("_dict_first_tables",), stops, ("given",))

    yield "_dict_first_tables", "first_tables", "``_dict_first_tables``.", first("capacity")
    yield "_rehash", "rehash", "``_rehash``.", first(
        "new_capacity", {f"{CAPACITY} == {SHARED}": "shared", "ptr_is_null(d)": False, "new_capacity <= 0": False}, stops={"_rehash: owner_slot = stack_alloc(8)": (0, "Replace()")})
    yield "_dict_clear_small_locked", "clear_small", "``_dict_clear_small_locked``: whether it has emptied the dict.", Ways(
        functions, {f"capacity == {SHARED}": "shared", "capacity > _DICT_CLEAR_SMALL_CAPACITY": "large"}, {}, (f"capacity: int = {CAPACITY}",),
        stops={f"_dict_clear_small_locked: used: int = {USED}": (1, "Empty()")})
    yield "py_dict_clear", "clear", "``py_dict_clear``.", Ways(
        functions, {f"capacity == {SHARED}": "shared", "capacity > _DICT_CLEAR_SMALL_CAPACITY": "large", "_ptr_is_dict(d)": True, "-1 >= 0": False, "used == 0": "unused"},
        {"_dict_probe_lock(d, graph)": "Lock()", "_dict_probe_unlock(d, graph)": "Unlock()", "_dict_release_entries(taken, 1)": "Release()"},
        (f"capacity: int = {CAPACITY}", "taken = stack_alloc(_DICT_CLEAR_SMALL_CAPACITY * DICTENTRY_SIZE)",
         "graph: int = _dict_set_needs_graph_lock(d)", f"used: int = {USED}", "_dict_release_entries(taken, 0)"),
        ("_dict_clear_small_locked",),
        {f"_dict_clear_small_locked: used: int = {USED}": (1, "Empty()"), "py_dict_clear: indices = _alloc_tables(capacity, 0)": "Replace()"})
    yield "_dict_take_tables", "take_tables", "``_dict_take_tables``, when its caller has made tables.", Ways(
        functions, {f"old_capacity == {SHARED}": "shared", "ptr_is_null(old_indices)": False, USED + " == 0": "unused", f"old_capacity != {SHARED}": "(not shared)"},
        {**LOCKS, "store_ptr(d, PYDICTOBJECT_INDICES_OFFSET, indices)": "Give()", "free(old_indices)": "Free()"},
        ("indices = load_ptr(kept, _KEPT_INDICES * 8)", "capacity: int = load_i64(kept, _KEPT_CAPACITY * 8)", "count: int = load_i64(kept, _KEPT_COUNT * 8)",
         "old_indices = load_ptr(d, PYDICTOBJECT_INDICES_OFFSET)", f"old_capacity: int = {CAPACITY}", "generation: int = load_i64(old_indices, old_capacity * 8)",
         "store_i64(indices, capacity * 8, generation + 1)", "store_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET, load_ptr(kept, _KEPT_ENTRIES * 8))",
         "store_i64(d, PYDICTOBJECT_CAPACITY_OFFSET, capacity)", "store_i64(d, PYDICTOBJECT_ITEM_COUNT_OFFSET, count)",
         "store_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET, count)"), follows=("taken",))
    yield "_dict_fill_alone", "fill_alone", "``_dict_fill_alone``.", first(
        "8", {f"{CAPACITY} == {SHARED}": "shared", "pcc_gc_counts_alone()": True, "load_i64(source, PYDICTOBJECT_ITEM_COUNT_OFFSET) > 5": "(not small)", "-1": True,
         f"{CAPACITY} != 8": "(not given)", USED: "(not unused)"}, stops={"_dict_fill_alone: entries = load_ptr(d, PYDICTOBJECT_ENTRIES_OFFSET)": (1, "Fill()")})
    yield "py_dealloc_dict", "dealloc", "``py_dealloc_dict``.", Ways(
        functions, {f"load_i64(o, PYDICTOBJECT_CAPACITY_OFFSET) == {SHARED}": "shared"}, {"pcc_gc_free_object_memory(o)": "Object()"},
        stops={"py_dealloc_dict: entries = load_ptr(o, PYDICTOBJECT_ENTRIES_OFFSET)": "Free()"})
    yield "pcc_gc_clear_container_metadata", "collector_clears", "``pcc_gc_clear_container_metadata``, for a dict.", Ways(
        functions, {f"load_i64(obj, 24) == {SHARED}": "shared", "tag == PY_TYPE_LIST": False, "tag == PY_TYPE_TUPLE": False, "tag == PY_TYPE_DICT": True}, {},
        stops={"pcc_gc_clear_container_metadata: entries = load_ptr(obj, 40)": "Empty()"})
    yield "_dict_storage_snapshot_add", "measure", "``_dict_storage_snapshot_add``, for a dict in use.", Ways(
        functions, {f"capacity == {SHARED}": "shared", "load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT": False, "flags & PY_FLAG_GC_DEALLOCATING": False,
                    "flags & PY_FLAG_IMMORTAL": True}, {},
        ("flags: int = load_i32(obj, PYOBJECTHEADER_FLAGS_OFFSET)", "capacity: int = load_i64(obj, PYDICTOBJECT_CAPACITY_OFFSET)"),
        stops={"_dict_storage_snapshot_add: if capacity < 4 or capacity > 144115188075855872 or capacity & capacity - 1 != 0:": (0, "Measure()")})


#: What the functions return: 0, 1 and -1 by what these stand for there.
RESULTS = {"0": "True", "-1": "False", "1": "True", "None": "True"}
NOT_DONE = {"_dict_take_tables": {"0": "False"}, "_dict_fill_alone": {"0": "False"}}


def number(title, about, text, takes="capacity: Nat", gives="Nat"):
    return f'\n\ndef {title}({takes}) -> {gives}:\n    """{about}"""\n    return {text}\n'


def translate(root=RUNTIME):
    functions = functions_of(root, *FILES)
    same_writers(functions, root)
    trees = {}
    for name in FILES:
        with open(f"{root}/{name}", encoding="utf-8") as handle:
            trees[name] = ast.parse(handle.read())
    tree = trees[DICTS]
    if len({constant(trees[name], SHARED) for name in FILES}) != 1:
        raise Unsupported(SHARED)
    words, used = shared_words(tree, functions)
    shared = constant(tree, SHARED)
    index, generation, *entry = words
    sizes = {"DICTENTRY_SIZE": "24"}
    text = HEADER + number("shared_capacity", "``_DICT_NO_TABLES``.", str(shared), "") + number(
        "shared_used", "The used entries of a dict that ``py_dict_new`` makes.", str(used), "",
    ) + number("shared_size", "The words of ``pcc_dict_no_tables``, in bytes.", str(8 * len(words)), "") + number(
        "shared_index", "Its index slot.", f"nonneg({index})" if index >= 0 else f"negsuc({-index - 1})", "", "Int",
    ) + number("shared_generation", "The word after it.", str(generation), "") + number(
        "shared_entry", "Its entry: the hash, the key and the value.", str(entry), "", "list[Nat]",
    ) + number(
        "entries_at", "``_tables_entries``: where the entries start, from the index slots.",
        expression(only(functions["_tables_entries"], "place"), sizes),
    ) + number(
        "room_of", "``_tables_room``: the bytes of tables.", expression(only(functions["_tables_room"], "size"), sizes),
    ) + number(
        "first_capacity", "The capacity of the tables that ``_dict_first_tables`` gives, for the one it was asked for.",
        f"{constant(tree, '_FIRST_CAPACITY')} if asked < {constant(tree, '_FIRST_CAPACITY')} else asked", "asked: Nat",
    ) + number(
        "is_large", "Whether ``_dict_clear_small_locked`` leaves the dict to its caller.",
        f"capacity > {constant(tree, '_DICT_CLEAR_SMALL_CAPACITY')}", gives="Bool",
    )
    text += number("rehash_declines", "Whether ``_rehash`` leaves the tables as they are.", expression(declined(functions["_rehash"]), {}),
                   "asked: Nat, capacity: Nat", "Bool")
    (least,) = {doubled(functions[name]) for name in ("_dict_keep_entries", "_dict_fromkeys_plain")}
    text += number("kept_least", "The least capacity of tables that ``_dict_take_tables`` is given. It is doubled until the entries fit.", str(least), "")
    for name, question in rooms(functions).items():
        text += number("room_in" + name, f"Whether ``{name}`` finds room for an entry.", expression(question, {}), "capacity: Nat, used: Nat", "Bool")
    for name, title, about, way in ways(functions):
        text += written(title, about, way.write(name, {**RESULTS, **NOT_DONE.get(name, {})}), QUESTIONS)
        way.nothing_left()
    return text


HEADER = '''"""Who changes or frees the tables of a dict, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_dict_tables``. Do not edit: change the
runtime and write it again. A function answers whether it has done its work,
with the list of what was done. The questions:

``shared``: the dict has the capacity of those that share their tables;
``still``: it has it under the lock too;
``memory``: there is memory for new ones; ``alone``: the process has one
thread; ``large``: the dict is too large to be emptied in place; ``unused``:
it has no used entry; ``small``: the source of a copy has few entries;
``given``: the dict has tables of 8 places by now.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data, Int, Nat, negsuc, nonneg
''' + events((
    ("Lock", "The dict's lock is taken."), ("Unlock", "It is given back."), ("Give", "The dict gets new tables."),
    ("FreeNew", "New tables, which no dict has, are freed."), ("Free", "The tables that the dict had are freed."),
    ("Replace", "The dict gets new tables, and those that it had are freed."), ("Empty", "The tables are emptied where they are."),
    ("Fill", "Entries are written to the tables."), ("Measure", "The allocator is asked for the size of the tables."),
    ("Release", "The removed entries let go of what they had."), ("Object", "The dict itself is freed."),
))


if __name__ == "__main__":
    sys.stdout.write(translate())
