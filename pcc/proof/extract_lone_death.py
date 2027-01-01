"""Read what happens when an object dies in a process with one thread, on the short way and on the long one.

``python -m pcc.proof.extract_lone_death`` reads the end of an object in
``py_obj.py``, ``py_obj_dealloc.py``, ``py_gc_backend.py`` and
``freestanding_allocator.py`` and prints ``pcc/proof/lone_death_source.py``.
A test repeats this. ``ways.py`` goes through the functions; the tables below
belong to what is trusted.

Known here: the process has one thread, the collector is GC0 with plain
settings, the log is off, the count of the object is 0 and its DEALLOCATING
flag is set. The object has one of the types that ``pcc_dealloc_alone`` takes.
The collector's stopped last-drop scope is inactive on the ordinary
terminal path; that separate transfer is proved in deferred_drop_scope.
"""
from __future__ import annotations

import ast
import sys

from pcc.runtime.py import py_abi_constants
from pcc.proof.ways import RUNTIME, Unsupported, Ways, events, functions_of, loop, written

FILES = ("py_obj.py", "py_obj_dealloc.py", "py_weakref.py")
MEMORY = ("py_gc_backend.py", "freestanding_allocator.py")
ITEMS = "freestanding_gc_root_operations.py"
EXTENSION = "py_capi_cext_runtime.py"
LOG = "load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0)"

#: The types without references of their own, and those that let go of their items.
LEAVES, HOLDERS = ("Str", "Int", "Float", "Bytes", "Complex"), ("Tuple", "List", "Exc", "Dict")
#: These types, by the names that the functions have for the tag.
TAGS = {
    f"{tag} == PY_TYPE_{name.upper()}": f"is_{name.lower()}(tag)"
    for tag in ("tag", "tag_dbg") for name in (*LEAVES, *HOLDERS)
}
#: ``pcc_gc_frees_unnoted``, and what ``_gc0_terminal_free_has_no_metadata`` asks.
NOTHING_NOTED = {
    "atomic_load_i64(global_addr('pcc_gc_foreign_lease_active'), 0, 'acquire') < 0": "switching",
}
ALONE = {"pcc_gc_counts_alone()": True}
NO_METADATA = {
    "load_i32(global_addr('pcc_gc_refcount_atomic'), 0)": True,
    "atomic_load_i64(o, 0, 'acquire')": False,
    "atomic_load_i32(o, 12, 'acquire') & 524288": True,
}
#: pcc_gc_granule_is_object_start answers from the caches or the descriptor of the cell, and from its lifecycle word.
LEAF = {"pcc_gc_free_terminal_leaf(o)": ("frees", "Leaf()")}
CELL = {"pcc_gc_granule_is_object_start(o) != 1": "(not (exact and live))"}


def death(functions):
    """``pcc_dealloc_alone``, and what ``_finish_dead`` does when it declines."""
    flags = {
        "flags & PY_FLAG_WEAK_REFERENCED": "weak",
        "flags & (PY_FLAG_GC_TRACKED | PY_FLAG_STR_INTERNED | PY_FLAG_STR_OFFSETS)": "(tracked or special)",
        "flags & PY_FLAG_GC_TRACKED": "tracked",
    }
    ends = {
        "store_i32(depth_slot, 0, depth + 1)": "Deeper()", "store_i32(depth_slot, 0, depth_after - 1)": "Back()", "_trash_drain()": "Drain()",
        "py_dealloc_tuple(o)": "Items()", "py_dealloc_list(o)": "Items()", "py_dealloc_dict(o)": "Items()", "py_dealloc_exc(o)": "Items()",
        "py_gc_untrack(o)": "Untrack()",
    }
    short = Ways(functions, {
        **{key: value for key, value in TAGS.items() if key.startswith("tag ==") and key[15:] != "DICT"},
        **{key.replace("==", "!="): f"(not {value})" for key, value in TAGS.items() if key[:6] == "tag ==" and key[15:] in ("TUPLE", "LIST", "EXC", "DICT")},
        **flags, **NOTHING_NOTED, **ALONE, **CELL, **LEAF, "depth > 48": "deep", "depth_after == 1": "outermost",
    }, ends, quiet=(
        "flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)", "depth_slot = global_addr('pcc_dealloc_depth')",
        "depth: int = load_i32(depth_slot, 0)", "depth_after: int = load_i32(depth_slot, 0)",
    ), into=("pcc_gc_frees_unnoted",))
    whole = Ways(functions, {
        **{key: value for key, value in TAGS.items() if key.startswith("tag_dbg")}, **NOTHING_NOTED, **NO_METADATA, **CELL, **LEAF,
        "tag_dbg == PY_TYPE_GEN": False, "tag_dbg == PY_TYPE_COROUTINE": False,
        "tag_dbg == PY_TYPE_INSTANCE": False, "tag_dbg == PY_TYPE_VALUEBOX": False, "tag_dbg >= PY_TYPE_USER_CLASS_START": False,
        "delay_instance_metadata": False,
        LOG: False,
        "ptr_is_null(global_load_ptr('py_weakref_head'))": "(not references)",
        "ptr_is_null(global_load_ptr('py_weakref_late_head'))": "(not references)",
        "is_tagged_int(o)": False,
        "load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_WEAK_REFERENCED": "weak",
        "load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & (PY_FLAG_GC_TRACKED | PY_FLAG_STR_INTERNED | PY_FLAG_STR_OFFSETS)": "(tracked or special)",
        "load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_GC_TRACKED": "tracked",
        "load_i32(global_addr('pcc_gc_config_initialized'), 0)": True,
        "ptr_is_null(o)": False,
        "depth > defer_depth": "deep", "_dealloc_should_defer(tag_dbg)": "defers", "_trash_enqueue(o, tag_dbg)": True, "depth_after == 1": "outermost",
        "tag_dbg == PY_TYPE_BYTEARRAY": False,
        "tag_dbg == PY_TYPE_DESCRIBED_LAYOUT": False,
    }, {
        **ends, "py_dealloc_int(o)": "Other()", "py_dealloc_float(o)": "Other()", "py_dealloc_str(o)": "Other()",
        "_weakref_invalidate_gc0_target(o)": "Clear()",
    }, quiet=(
        "delay_instance_metadata: int = 0", "pcc_refcount_forget(o)",
        "depth_slot = global_addr('pcc_dealloc_depth')", "depth: int = load_i32(depth_slot, 0)", "defer_depth: int = 48",
        "depth_after: int = load_i32(depth_slot, 0)",
    ), into=(
        "py_weakref_invalidate", "pcc_gc_note_object_freeing", "_gc0_terminal_free_has_no_metadata", "pcc_dealloc_with_trash", "_dealloc_dispatch",
    ), stops={
        "pcc_gc_note_object_freeing: _object_graph_lock()": "Note()",
        # A holder does not come this far. ``check_leaves`` has what follows for bytes and a complex.
        "if tag_dbg == PY_TYPE_SET:": "Other()",
    })
    return short, whole


PLAIN = " or ".join((
    "(last_tag >= PY_TYPE_NONE and last_tag < PY_TYPE_CONTINUATION)", "last_tag == PY_TYPE_CPY_HANDLE",
    "(last_tag >= PY_TYPE_USER and last_tag < PY_TYPE_CEXT_TAG_BASE)",
))
#: What the long way asks of a tag. ``check_tags``: for each tag with a yes above, the answer is no.
STRANGE = (
    "tag < PY_TYPE_NONE or (tag > PY_TYPE_MANAGED_BUFFER and tag < PY_TYPE_USER)"
    " or (tag >= PY_TYPE_CEXT_TAG_BASE and pcc_capi_is_cext_type_tag(tag) == 0)",
    "(tag == PY_TYPE_CONTINUATION or tag == PY_TYPE_VIRTUAL_THREAD or tag == PY_TYPE_VTHREAD_CHANNEL)"
    " and (flags & PY_FLAG_GC_TRACKED) == 0 and _untracked_task_object_is_known(o) == 0",
)


#: The short way of ``_py_decref_checked_tail``. The proofs about the way after it leave it out.
LAST = f"""
if pcc_gc_counts_alone() != 0 and load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) == 1:
    last_tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    last_flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
    if (last_flags & PY_FLAG_IMMORTAL) == 0 and ({PLAIN}):
        if _defer_collector_last_owner(o) != 0:
            return
        store_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, 0)
        store_i32(o, PYOBJECTHEADER_FLAGS_OFFSET, last_flags | 524288)
        if pcc_dealloc_alone(o, last_tag) == 0:
            _finish_dead(o, last_tag)
        return
"""


def at_once(functions):
    """``_end_alone`` for the last reference to an object with such a tag."""
    kept = "|".join(("PY_FLAG_IMMORTAL", "PY_FLAG_WEAK_REFERENCED", "PY_FLAG_GC_TRACKED", "PY_FLAG_STR_INTERNED", "PY_FLAG_STR_OFFSETS", "65536"))
    return Ways(functions, {
        **{f"tag == PY_TYPE_{name}": f"is_{name.lower()}(tag)" for name in map(str.upper, LEAVES)},
        "load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) == 1": True,
        ast.unparse(ast.parse(f"load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & ({kept})")): "(immortal or weak or tracked or special)",
        # The short way of a tuple or list is sequence_death.py, that of a dict dict_death.py; here they decline.
        "tag == PY_TYPE_TUPLE": "is_tuple(tag)", "tag == PY_TYPE_LIST": "is_list(tag)", "tag == PY_TYPE_DICT": "is_dict(tag)",
        **NOTHING_NOTED, **ALONE, **IN_THE_CELL, **QUICK,
    }, {
        **GIVES_BACK, **QUICKLY, "_py_decref_checked_tail(o)": "Whole()", "_end_sequence_alone(o, tag)": "Whole()", "_end_dict_alone(o)": "Whole()",
    }, quiet=(
        "tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)", *CELL_QUIET, *QUICK_QUIET,
    ), into=("_leaf_ends_alone", "pcc_gc_frees_unnoted", "pcc_allocator_free_small_alone", "pcc_allocator_free_live_alone"))


def words_of_a_free_cell(functions):
    """Whether the free cell uses the words of the count and of the flags for itself: ``Put`` and ``Poison`` store over all of them."""
    first, quick = ([ast.unparse(line) for line in functions[name].body if not isinstance(line, ast.If)]
                    for name in ("_object_magazine_put", "pcc_allocator_free_small_alone"))
    return (
        "store_ptr(cell, 0, load_ptr(state, head_offset))" in first and "store_ptr(ptr, 0, following)" in quick
        and (py_abi_constants.PYOBJECTHEADER_REFCOUNT_OFFSET, py_abi_constants.PYOBJECTHEADER_FLAGS_OFFSET) == (0, 12)
    )


def check_tags():
    """A tag that the short way takes is none of those that the long one treats in another way."""
    names = {name: value for name, value in vars(py_abi_constants).items() if name.startswith("PY_TYPE_")}
    plain, *strange = (compile(text, "tags", "eval") for text in (PLAIN, *STRANGE))
    taken = [tag for tag in range(-8, names["PY_TYPE_CEXT_TAG_BASE"] + 8) if eval(plain, names, {"last_tag": tag})]
    if not taken or any(eval(text, names, {"tag": tag}) for tag in taken for text in strange):
        raise Unsupported("tags")


def check_leaves(functions):
    """What ``_dealloc_dispatch`` does with bytes and a complex: it gives the cell to ``pcc_gc_free_object_memory``, and that is all."""
    names = {name: value for name, value in vars(py_abi_constants).items() if name.startswith("PY_TYPE_")}
    # The tag of a type of an extension is above the base: nothing is done for another.
    if [ast.unparse(line) for line in functions["pcc_capi_dealloc_cext_object"].body[1:4]] != [
        "offset = type_tag - PY_TYPE_CEXT_TAG_BASE", "count: int = atomic_load_i32(global_addr('pcc_capi_cext_type_count'), 0, 'acquire')",
        "if offset < 0 or offset >= count:\n    return 0",
    ] or [ast.unparse(line) for line in functions["py_dealloc_generic"].body] != ["pcc_gc_free_object_memory(o)"]:
        raise Unsupported("the end of a leaf")
    for name in ("PY_TYPE_BYTES", "PY_TYPE_COMPLEX"):
        for line in functions["_dealloc_dispatch"].body:
            if isinstance(line, ast.If):
                asks = {**names, "tag": names[name], "o": None, "pcc_capi_dealloc_cext_object": lambda o, tag: int(tag >= names["PY_TYPE_CEXT_TAG_BASE"])}
                if eval(compile(ast.Expression(line.test), "dispatch", "eval"), asks):
                    raise Unsupported("the end of a leaf")
            elif ast.unparse(line) != "py_dealloc_generic(o)":
                raise Unsupported("the end of a leaf")


def last_reference(functions):
    """``_py_decref_checked_tail`` for a count of 1, on its short way and on the other."""
    short = Ways(functions, {
        "load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) == 1": True, "pcc_gc_counts_alone()": True, "last_flags & PY_FLAG_IMMORTAL": "immortal",
        ast.unparse(ast.parse(PLAIN)): "plain", "pcc_dealloc_alone(o, last_tag)": ("taken", "Died()"),
        "_defer_collector_last_owner(o)": False,
    }, {
        "store_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, 0)": "Zero()", "store_i32(o, PYOBJECTHEADER_FLAGS_OFFSET, last_flags | 524288)": "Dead()",
        "_finish_dead(o, last_tag)": "Finish()",
    }, quiet=(
        "last_tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)", "last_flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)",
    ), stops={
        "if load_i32(global_addr('pcc_gc_refcount_fast'), 0) != 0 and load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0:":
            ("declined", None),
    })
    whole = Ways(functions, {
        "load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET) == 1": False, "pre_rc <= 0": False,
        "pre_rc == 1": True, "_defer_collector_last_owner(o)": False,
        "load_i32(global_addr('pcc_gc_refcount_fast'), 0)": False, "_refcount_provenance_probe_enabled()": False,
        **{ast.unparse(ast.parse(text)): False for text in STRANGE},
        "flags & PY_FLAG_IMMORTAL": "immortal", "new_rc < 0": False, "new_rc > 0": False, "new_rc": False,
        "pcc_gc_counts_alone()": True, "pcc_dealloc_alone(o, tag)": ("taken", "Died()"),
    }, {
        "atomic_rmw_i32('or', o, PYOBJECTHEADER_FLAGS_OFFSET, 524288, 'release')": "Dead()", "_finish_dead(o, tag)": "Finish()",
        "new_rc: int = pcc_refcount_decref(o)": "Zero()",
    }, quiet=("tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)", "flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)",
           "pre_rc: int = load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET)"),
        into=("_py_decref_finish_values",))
    return short, whole


def items(functions):
    """One round of the loops over what a holder lets go of, in ``pcc_gc_release_nonterminal_tail``."""
    asks = {
        "ptr_is_null(value)": "empty", "is_tagged_int(value)": "small", ast.unparse(ast.parse(PLAIN.replace("last_tag", "tag"))): "plain",
        "flags & PY_FLAG_IMMORTAL": "immortal", "flags & 524288": "dead",
    }
    quiet = (
        "value = load_ptr(slots, (remaining - 1) * 8)", "tag: i64 = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)",
        "flags: i64 = load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET)",
    )
    alone = Ways(functions, {**asks, "references <= 1": "(not shared)"}, {
        "store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, references - 1)": "Less()",
    }, quiet=(*quiet, "references: i64 = load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET)", "remaining = remaining - 1"))
    with_others = Ways(functions, {**asks, "references > 1": "shared", "observed == references": True}, {
        "observed: i64 = atomic_cas_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, references, references - 1, 'release', 'relaxed')": "Less()",
    }, quiet=(
        *quiet, "references: i64 = atomic_load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, 'relaxed')", "remaining -= 1", "scanned += 1",
    ), follows=("consumed",))
    return alone, with_others


#: What the caches, the descriptor and the prefix of a cell say. ``exact`` stands for any of the first three.
STRUCTURE = {
    "object_bits & 15": False, "object_bits == 0": False,
    "ptr_is_null(span)": "(not bound)",
    # Both layouts have a lifecycle word, and the two ways take the same one.
    "load_i64(span, SPAN_PREFIX_OFFSET) == OBJECT_PREFIX_COMPACT": False,
}
WHERE = (
    "object_bits: i64 = ptr_diff(o, null())",
    "object_slot: i64 = ((logical_shift_right_i64(object_bits, 4) ^ logical_shift_right_i64(object_bits, 12)) & 8191) * 8",
    "state_offset: i64 = COMPACT_STATE_OFFSET", "state_offset = GRANULE_STATE_OFFSET", "span = _granule_exact_object_span(o)",
)
EXACT = "(near or (legacy or bound))"
OLD_CELL = {"pcc_gc_granule_is_object_start(o) != 1": f"(not ({EXACT} and live))"}
#: The count and the flag of a dead object, as ``_free_alone`` reads them.
NO_METADATA_ALONE = {"load_i64(o, 0)": False, "load_i32(o, 12) & 524288": True}
CACHES = {
    "load_i64(global_addr('pcc_allocator_exact_object_cache'), object_slot) != object_bits": "(not near)",
    "load_i64(global_addr('pcc_allocator_legacy_exact_object_cache'), object_slot & 2040) != object_bits": "(not legacy)",
}
#: ``pcc_allocator_object_retire_live`` and ``free``. An exact object cell has one of two origins.
FREEING = {
    **STRUCTURE, "cached != object_bits": "(not near)", "legacy_cached != object_bits": "(not legacy)", "observed == GC_STATE_LIVE": "live",
    "mapping_size == COMPACT_OBJECT_MARKER": "compact", "mapping_size == -1": "(not compact)", "mapping_size <= 0": True,
    "mapping_size == RAW_SLAB_CACHE_MARKER": False, "ptr_is_null(magazine)": "(not magazine)", "ptr_is_null(trace)": "(not traced)",
    "previous != FREE_LIST_POISON": "(not poisoned)", "ptr_is_null(o)": False, "is_tagged_int(o)": False,
}
FREES = {
    "_magazine_account(magazine, 0 - requested, 0 - usable)": "Account()", "_trace_block(trace, o, -1)": "Trace()",
    "previous: i64 = atomic_rmw_i64('xchg', o, 8, FREE_LIST_POISON, 'acq_rel')": "Poison()", "_object_magazine_put(magazine, o, usable)": "Put()",
    "observed: i64 = atomic_cas_i64(o, state_offset, GC_STATE_LIVE, GC_STATE_FREE, 'release', 'relaxed')": "Retire()",
}
FREE_QUIET = (
    *WHERE, "cached: i64 = atomic_load_i64(global_addr('pcc_allocator_exact_object_cache'), object_slot, 'relaxed')",
    "legacy_cached: i64 = atomic_load_i64(global_addr('pcc_allocator_legacy_exact_object_cache'), object_slot & 2040, 'relaxed')",
    "requested: i64 = load_i64(o, GRANULE_REQUESTED_SIZE_OFFSET)", "usable: i64 = load_i64(o, GRANULE_USABLE_SIZE_OFFSET)",
    "mapping_size: i64 = load_i64(o, GRANULE_MAPPING_SIZE_OFFSET)", "magazine = null()", "magazine = _object_magazine_current()",
    "trace = load_ptr(magazine, MAGAZINE_TRACE)",
    # Retired already: the word says FREE.
    "atomic_store_i64(o, COMPACT_STATE_OFFSET, GC_STATE_FREE, 'release')", "atomic_store_i64(o, GRANULE_STATE_OFFSET, GC_STATE_FREE, 'release')",
)


#: What ``pcc_allocator_free_live_alone`` asks, does and reads.
IN_THE_CELL = {
    **STRUCTURE, **CACHES, "ptr_is_null(magazine)": "(not magazine)", "ptr_is_null(trace)": "(not traced)",
    "load_i64(o, state_offset) != GC_STATE_LIVE": "(not live)", "load_i64(o, 8) == FREE_LIST_POISON": "poisoned",
}
GIVES_BACK = {
    "store_i64(o, state_offset, GC_STATE_FREE)": "Retire()", "store_i64(o, 8, FREE_LIST_POISON)": "Poison()",
    "_magazine_account(magazine, 0 - load_i64(o, GRANULE_REQUESTED_SIZE_OFFSET), 0 - usable)": "Account()",
    "_trace_block(trace, o, -1)": "Trace()", "_object_magazine_put(magazine, o, usable)": "Put()",
}
CELL_QUIET = (
    *WHERE, "magazine = global_load_ptr('pcc_allocator_object_magazine')", "usable: i64 = load_i64(o, GRANULE_USABLE_SIZE_OFFSET)",
    "trace = load_ptr(magazine, MAGAZINE_TRACE)",
)
#: What ``pcc_allocator_free_small_alone`` asks before that. Where it declines, the other has the same questions.
#: That its list is the one of ``_object_magazine_put`` is ``back_as_before`` in lone_birth.py.
QUICK = {
    "object_bits == 0": False, "ptr_is_null(load_ptr(magazine, MAGAZINE_TRACE))": "(not traced)", "usable > 128": "large",
    "state != GC_STATE_LIVE": "(not live)", "load_i64(o, 8) == poison": "poisoned", "count >= OBJECT_MAGAZINE_SMALL_LIMIT": "full",
}
QUICKLY = {
    "store_i64(o, COMPACT_STATE_OFFSET, state - 1)": "Retire()", "store_i64(magazine, MAGAZINE_STAT_USABLE, in_use)": "Account()",
    "store_i64(o, 8, poison)": "Poison()", "store_ptr(list_of_cells, OBJECT_MAGAZINE_HEADS, o)": "Put()",
}
QUICK_QUIET = (
    "magazine = global_load_ptr('pcc_allocator_alone_magazine')", "state: i64 = load_i64(o, COMPACT_STATE_OFFSET)", "poison: i64 = FREE_LIST_POISON",
    "place: i64 = 16",
    "if usable <= 48:\n    place = 88\n    if usable <= 32:\n        place = 8\n        if usable <= 16:\n            place = 0\n"
    "elif usable > 64:\n    place = 96\n    if usable > 80:\n        place = 24",
    "list_of_cells = ptr_add(magazine, place)", "count: i64 = load_i64(list_of_cells, OBJECT_MAGAZINE_COUNTS) + 1",
    # The other words of Put and of Account.
    "store_i64(list_of_cells, OBJECT_MAGAZINE_COUNTS, count)", "following = load_ptr(list_of_cells, OBJECT_MAGAZINE_HEADS)", "store_ptr(o, 0, following)",
    "requested: i64 = load_i64(magazine, MAGAZINE_STAT_REQUESTED) - load_i64(o, GRANULE_REQUESTED_SIZE_OFFSET)",
    "store_i64(magazine, MAGAZINE_STAT_REQUESTED, requested)", "in_use: i64 = load_i64(magazine, MAGAZINE_STAT_USABLE) - usable",
)


def check_states(root):
    """One less than the word of a cell in use is the word of a free one."""
    with open(f"{root}/{MEMORY[1]}", encoding="utf-8") as source:
        words = {ast.unparse(node.targets[0]): node.value.value for node in ast.parse(source.read()).body
                 if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) in ("GC_STATE_LIVE", "GC_STATE_FREE")}
    if words["GC_STATE_FREE"] != words["GC_STATE_LIVE"] - 1:
        raise Unsupported("the words of a cell")


def memory(functions):
    """``_free_alone``, and the same frees when it declines."""
    quick = Ways(functions, {
        **NOTHING_NOTED, **ALONE, **NO_METADATA_ALONE, **IN_THE_CELL, **QUICK,
    }, {**GIVES_BACK, **QUICKLY, "py_gc_untrack(o)": "Untrack()"}, quiet=(*CELL_QUIET, *QUICK_QUIET), into=(
        "pcc_gc_frees_unnoted", "_free_alone", "pcc_allocator_free_small_alone", "pcc_allocator_free_live_alone",
    ), stops={
        # Not the only thread, or something to note: as before.
        "pcc_gc_free_dead_instance: if _gc0_terminal_free_has_no_metadata(o) == 0:": "Other()",
    })
    steps = Ways({**functions, "free": functions["pcc_free"]}, {
        **NOTHING_NOTED, **NO_METADATA, **OLD_CELL, **FREEING,
        "load_i32(global_addr('pcc_gc_config_initialized'), 0)": True, "_free_alone(o)": False, "pcc_gc_pointer_unregister(o) < 0": (True, "Other()"),
    }, FREES, quiet=FREE_QUIET, into=(
        "_gc0_terminal_free_has_no_metadata", "pcc_allocator_object_retire_live", "free",
    ), stops={
        "pcc_gc_free_object_memory: if pcc_gc_pointer_is_managed(o) == 0:": "Other()",
        "pcc_gc_note_object_freeing: _object_graph_lock()": "Note()",
        "pcc_free: pcc_allocator_lock_acquire()": "Other()", "pcc_free: pcc_allocator_account_free(requested, usable)": "Other()",
    })
    # As long as the word for the only thread has no cache, the first of the two frees nothing.
    unfound = Ways(functions, {
        **NOTHING_NOTED, **ALONE, **NO_METADATA_ALONE, **IN_THE_CELL, "pcc_allocator_free_small_alone(o)": False,
    }, GIVES_BACK, quiet=CELL_QUIET, into=("pcc_gc_frees_unnoted", "pcc_allocator_free_live_alone"))
    return quick, unfound, steps


#: The questions of the two theorems, in the order that the functions take them.
QUESTIONS = (
    "empty", "small", "immortal", "plain", "taken", "dead", "shared",
    "weak", "tracked", "special", "switching", "exact", "near", "legacy", "bound", "live", "frees", "deep", "outermost",
    "references", "defers", "compact", "magazine", "traced", "poisoned", "large", "full",
)


def translate(root=RUNTIME):
    functions = functions_of(root, *FILES, *MEMORY, ITEMS)
    short, whole = death(functions)
    quick, unfound, steps = memory(functions)
    check_tags()
    check_states(root)
    check_leaves({**functions, **functions_of(root, EXTENSION)})
    last, still = last_reference(functions)
    alone, with_others = items(functions)
    leaf = at_once(functions)
    rounds = {name: loop(functions[name]) for name in ("_release_nonterminal_alone", "pcc_gc_release_nonterminal_tail")}
    answers = {"1": "True", "0": "False"}
    text = HEADER + "".join(written(title, about, ways.write(name, results, rounds.get(name)), QUESTIONS) for title, about, ways, name, results in (
        ("last_alone", "``_py_decref_checked_tail`` for the last reference, on its short way.", last, "_py_decref_checked_tail",
         {"None": "True", "'declined'": "False"}),
        ("last", "``_py_decref_checked_tail`` for the last reference to an object with such a tag, as if it had no short way.", still,
         "_py_decref_checked_tail", {"None": "True"}),
        ("ends_alone", "``_end_alone`` for the last reference to an object with such a tag, a tuple or list where ``_end_sequence_alone`` leaves it to the long way.", leaf, "_end_alone", {"None": "True"}),
        ("dies_alone", "``pcc_dealloc_alone``.", short, "pcc_dealloc_alone", answers),
        ("dies", "``_finish_dead``, which follows where ``pcc_dealloc_alone`` declines.", whole, "_finish_dead", {"None": "True"}),
        ("item_alone", "One round of ``_release_nonterminal_alone``. No: this item is left to the caller.", alone, "_release_nonterminal_alone",
         {"None": "True", "remaining": "False"}),
        ("item", "One round of the loop in ``pcc_gc_release_nonterminal_tail``.", with_others, "pcc_gc_release_nonterminal_tail",
         {"None": "True", "'break'": "False"}),
        ("frees_alone", "``_free_alone``.", quick, "_free_alone", answers),
        ("frees_alone_unfound", "``_free_alone`` before the word for the only thread has its cache.", unfound, "_free_alone", answers),
        ("drops_alone", "``pcc_gc_free_dead_instance`` for the only thread.", quick, "pcc_gc_free_dead_instance", {**answers, "None": "False"}),
        ("notes", "``pcc_gc_note_object_freeing``.", steps, "pcc_gc_note_object_freeing", {"None": "True"}),
        ("frees_leaf", "``pcc_gc_free_terminal_leaf`` after ``_free_alone`` has declined.", steps, "pcc_gc_free_terminal_leaf", answers),
        ("frees_memory", "``pcc_gc_free_object_memory`` after ``_free_alone`` has declined.", steps, "pcc_gc_free_object_memory", {"None": "True"}),
    ))
    for ways in (last, still, leaf, short, whole, alone, with_others, quick, unfound, steps):
        ways.nothing_left()
    return text + (
        '\n\ndef written_over() -> Bool:\n    """The free cell uses the words of the count and of the flags for itself."""\n'
        f"    return {words_of_a_free_cell(functions)}\n"
    )


HEADER = '''"""What happens when an object dies in a process with one thread, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_death``. Do not edit: change the
runtime and write it again. The process has one thread and GC0 with plain
settings, the log is off, and the object is dead: its count is 0 and the flag
that says so is set. A function answers whether it did its work, with the list
of what it did. The questions:

``immortal``: the flag of an object that never dies; ``plain``: a tag of the
runtime's own types or of a class, no task and no type of an extension;
``taken``: ``pcc_dealloc_alone`` does its work. Of what a holder has in a
place: ``empty``: nothing; ``small``: an int in the word itself; ``dead``: the
flag of a dead object; ``shared``: a count above 1.
``weak``, ``tracked``: the flags of the object; ``special``: a str or an int
that the runtime keeps in a table or that has more memory of its own.
``switching``: a switch of the collector is under way.
``exact``: the address is that of a cell for objects, as one of the two caches
(``near``, ``legacy``) or the descriptor (``bound``) says; ``live``: the word
of the cell says so; ``compact``: which of the two layouts it has.
``frees``: ``pcc_gc_free_terminal_leaf`` does. ``deep``: more than 48 deaths
are open; ``defers``: this type waits for them; ``outermost``: none was open.
``references``: some weak reference was ever made. ``magazine``: the thread
has a cache of cells; ``traced``: allocations are traced; ``poisoned``: the
cell was freed before; ``large``: it has more than 128 bytes; ``full``: its
list in the cache has no room for one more.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Tag(Data):
    """The types that the short way takes."""
''' + "".join(f'''

@dataclass(frozen=True)
class {name}(Tag):
    pass
''' for name in (*LEAVES, *HOLDERS)) + "".join(f'''

def is_{name.lower()}(tag: Tag) -> Bool:
    match tag:
        case {name}():
            return True
        case _:
            return False
''' for name in (*LEAVES, *HOLDERS)) + events((
    ("Clear", "The weak references to the object are cleared."), ("Note", "The death is noted where a list asks for it."),
    ("Untrack", "The collector forgets the object."), ("Deeper", "One more death is open."), ("Back", "One less."),
    ("Items", "The object lets go of what it holds, and its memory is freed."), ("Drain", "The deaths that waited follow."),
    ("Leaf", "The memory of an object without items is freed in one step."), ("Other", "Anything else."),
    ("Retire", "The word of the cell says that it is free."), ("Account", "The bytes are taken off the counts."), ("Trace", "The free is traced."),
    ("Zero", "The count becomes 0."), ("Dead", "The flag of a dead object is set."), ("Died", "``pcc_dealloc_alone`` has done its work."),
    ("Finish", "``_finish_dead`` does it."), ("Whole", "``_py_decref_checked_tail`` does it all."), ("Less", "The count is one less."),
    ("Poison", "The cell is marked as freed."), ("Put", "The cell goes back to the cache of the thread."),
))


if __name__ == "__main__":
    sys.stdout.write(translate())
