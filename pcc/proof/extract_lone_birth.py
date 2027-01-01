"""Read what an allocation does in a process with one thread, on the short way and on the long one.

``python -m pcc.proof.extract_lone_birth`` reads ``pcc_gc_alloc`` with what it
calls in ``freestanding_allocator.py`` and prints
``pcc/proof/lone_birth_source.py``. A test repeats this. ``ways.py`` goes
through the functions; the tables below belong to what is trusted.

Known here: the process has one thread, the collector is GC0 with plain
settings and fixed, the log is off, the size is at least 16 and no table waits to be freed.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import (
    RUNTIME, Unsupported, Ways, assigned, events, functions_of, laid, statements, without, written,
)

FILES = ("py_obj.py", "freestanding_allocator.py")
LOG = "load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0)"
FROZEN = "load_i32(global_addr('pcc_gc_backend_frozen'), 0)"
RETIRED = "ptr_is_null(global_load_ptr('pcc_py_gc_index_retired_tables'))"
#: The short way, which ``pcc_gc_alloc`` asks first. The proofs about the way after it leave it out.
#: It finds the cache in a word that ``pcc_allocator_find_alone_magazine`` sets once the collector is fixed.
SHORT = """
if pcc_gc_counts_alone() != 0 and ptr_is_null(global_load_ptr("pcc_py_gc_index_retired_tables")) != 0:
    fresh = pcc_allocator_alloc_live_alone(size, type_tag, flags)
    if ptr_is_null(fresh) == 0:
        return fresh
"""
#: The two marks of a cell that comes from a page of objects.
ORIGIN = {"origin == COMPACT_OBJECT_MARKER": "compact", "origin != -1": False}
KNOWN = {"size < 16": False, "type_tag == PY_TYPE_DESCRIBED_LAYOUT": False}
HEADER_OF = {
    "store_i32(cell, PYOBJECTHEADER_TYPE_TAG_OFFSET, type_tag)": "Kind()", "store_i32(cell, PYOBJECTHEADER_FLAGS_OFFSET, flags)": "Flags()",
    "store_i64(cell, PYOBJECTHEADER_REFCOUNT_OFFSET, 1)": "One()",
}


def place(functions, name="pcc_allocator_alloc_live_alone"):
    """The statements of the short way that choose the list of the cache."""
    body = statements(functions[name])
    start = next(index for index, item in enumerate(body) if ast.unparse(item).startswith("place"))
    return body[start:start + 2]


def zeros(functions):
    """The statement of the short way that clears the cell after the header."""
    (found,) = (item for item in statements(functions["pcc_allocator_alloc_live_alone"]) if ast.unparse(item).startswith("if size > 16:"))
    return found


def cleared(statement):
    """Up to where the cell is clear, as an expression of ``n``: two more words where the size is above ``at``, from 16 on."""
    at, ends = 16, []
    while True:
        first, second, *rest = map(ast.unparse, statement.body)
        if statement.orelse or ast.unparse(statement.test) != f"size > {at}" or [first, second] != [
                f"store_i64(cell, {at}, 0)", f"store_i64(cell, {at + 8}, 0)"]:
            raise Unsupported(ast.unparse(statement))
        ends, at = [*ends, at], at + 16
        if len(rest) != 1:
            break
        statement = statement.body[2]
    if rest != [f"offset: i64 = {at}", "while offset < size:\n    store_i64(cell, offset, 0)\n    store_i64(cell, offset + 8, 0)\n    offset = offset + 16"]:
        raise Unsupported(rest)
    text = "128"
    for end in reversed([*ends, *range(at, 128, 16)]):
        text = f"({end} if n <= {end} else {text})"
    return text


def birth(functions):
    """``pcc_gc_alloc`` with its short way, and as if it had none."""
    short = Ways(functions, {
        **KNOWN, **ORIGIN, "pcc_gc_counts_alone()": True, RETIRED: True,
        "size > 128": "(not small)", "ptr_is_null(magazine)": "(not magazine)", "ptr_is_null(load_ptr(magazine, MAGAZINE_TRACE))": "(not traced)",
        "ptr_is_null(cell)": "(not filled)", "ptr_is_null(null())": True, "origin != COMPACT_OBJECT_MARKER": "(not compact)",
    }, {
        "store_ptr(list_of_cells, OBJECT_MAGAZINE_HEADS, following)": "Take()", "store_i64(list_of_cells, OBJECT_MAGAZINE_COUNTS, left)": "Fewer()",
        "store_i64(cell, GRANULE_REQUESTED_SIZE_OFFSET, size)": "Size()",
        # The other word of _magazine_account is below.
        "store_i64(magazine, MAGAZINE_STAT_USABLE, in_use)": "Account()", "store_i64(magazine, MAGAZINE_STAT_OBJECT_ALLOCATIONS, allocations)": "Count()",
        # The header, which is written next, is the first 16 bytes. all_cleared and zeros_fit are about the rest.
        ast.unparse(zeros(functions)): "Zeros()",
        "store_i64(cell, 0, 1)": "One()", "store_i32(cell, 8, type_tag)": "Kind()", "store_i32(cell, 12, flags)": "Flags()",
        "store_i64(cell, COMPACT_STATE_OFFSET, GC_STATE_LIVE)": "LiveAtMinus8()", "store_i64(cell, GRANULE_STATE_OFFSET, GC_STATE_LIVE)": "LiveAtMinus48()",
        "store_i64(global_addr('pcc_allocator_exact_object_cache'), cache_slot, cell_bits)": "Near()",
        "store_i64(global_addr('pcc_allocator_legacy_exact_object_cache'), cache_slot & 2040, cell_bits)": "Legacy()",
    }, quiet=(
        "magazine = global_load_ptr('pcc_allocator_alone_magazine')", "list_of_cells = ptr_add(magazine, place)",
        "cell = load_ptr(list_of_cells, OBJECT_MAGAZINE_HEADS)", "following = load_ptr(cell, 0)",
        "left: i64 = load_i64(list_of_cells, OBJECT_MAGAZINE_COUNTS) - 1",
        "requested: i64 = load_i64(magazine, MAGAZINE_STAT_REQUESTED) + size", "store_i64(magazine, MAGAZINE_STAT_REQUESTED, requested)",
        "in_use: i64 = load_i64(magazine, MAGAZINE_STAT_USABLE) + load_i64(cell, GRANULE_USABLE_SIZE_OFFSET)",
        "allocations: i64 = load_i64(magazine, MAGAZINE_STAT_OBJECT_ALLOCATIONS) + 1",
        "origin: i64 = load_i64(cell, GRANULE_MAPPING_SIZE_OFFSET)", "cell_bits: i64 = ptr_diff(cell, null())",
        "cache_slot: i64 = ((logical_shift_right_i64(cell_bits, 4) ^ logical_shift_right_i64(cell_bits, 12)) & 8191) * 8",
        # place_of and place_as_before are about these.
        *(ast.unparse(statement) for statement in place(functions)),
    ), into=("pcc_allocator_alloc_live_alone",), stops={"pcc_gc_alloc: pcc_thread_safepoint()": ("declined", None)})
    whole = Ways({**functions, "pcc_gc_alloc": without(functions["pcc_gc_alloc"], SHORT)}, {
        **KNOWN, "pcc_gc_counts_alone()": True, LOG: False, f"atomic_{FROZEN[:-1]}, 'acquire')": True, RETIRED: True,
        "load_i32(global_addr('pcc_debug_runtime_enabled_cache'), 0)": False,
        "size < 0": False, "usable != 0": True, "ptr_is_null(magazine)": False, "ptr_is_null(cell)": False,
        "load_i64(cell, GRANULE_MAPPING_SIZE_OFFSET) == COMPACT_OBJECT_MARKER": "compact", "ptr_is_null(trace)": "(not traced)",
        "usable == 48": "wide", "usable == 80": "wide", **ORIGIN,
        "observed != GC_STATE_RESERVED": False,
    }, {
        "store_ptr(magazine, head_offset, load_ptr(cell, 0))": "Take()",
        "store_i64(magazine, count_offset, load_i64(magazine, count_offset) - 1)": "Fewer()",
        "store_i64(cell, GRANULE_REQUESTED_SIZE_OFFSET, size)": "Size()", "_magazine_account(magazine, size, usable)": "Account()",
        "atomic_store_i64(magazine, MAGAZINE_STAT_OBJECT_ALLOCATIONS, load_i64(magazine, MAGAZINE_STAT_OBJECT_ALLOCATIONS) + 1, 'relaxed')": "Count()",
        "_trace_block(trace, cell, size)": "Trace()", "memset(cell, 0, size)": "Zeros()", **HEADER_OF,
        **{f"observed: i64 = atomic_cas_i64(cell, {place}, GC_STATE_RESERVED, GC_STATE_LIVE, 'release', 'relaxed')": live
           for place, live in (("COMPACT_STATE_OFFSET", "LiveAtMinus8()"), ("GRANULE_STATE_OFFSET", "LiveAtMinus48()"))},
        "atomic_store_i64(global_addr('pcc_allocator_exact_object_cache'), cache_slot, published_bits, 'relaxed')": "Near()",
        "atomic_store_i64(global_addr('pcc_allocator_legacy_exact_object_cache'), cache_slot & 2040, published_bits, 'relaxed')": "Legacy()",
    }, quiet=(
        # With one thread nothing waits for it to poll, and the settings were read.
        "pcc_thread_safepoint()", "pcc_gc_note_alloc(size)",
        # The next object finds the cache at once: one_magazine in lone_tracking.py.
        "pcc_allocator_find_alone_magazine()",
        "magazine = _object_magazine_current()", "index: i64 = _object_magazine_class(usable)", "head_offset: i64 = OBJECT_MAGAZINE_HEADS + index * 8",
        "usable: i64 = pcc_allocator_object_size_class(size)", "usable = load_i64(cell, GRANULE_USABLE_SIZE_OFFSET)",
        "count_offset: i64 = OBJECT_MAGAZINE_COUNTS + index * 8", "cell = load_ptr(magazine, head_offset)",
        # The poison of a free cell, which is under the header.
        "store_i64(cell, 8, 0)", "trace = load_ptr(magazine, MAGAZINE_TRACE)", "origin: i64 = load_i64(cell, GRANULE_MAPPING_SIZE_OFFSET)",
        # RESERVED, which is overwritten by LIVE before anybody reads it.
        "atomic_store_i64(cell, COMPACT_STATE_OFFSET, GC_STATE_RESERVED, 'release')",
        "atomic_store_i64(cell, GRANULE_STATE_OFFSET, GC_STATE_RESERVED, 'release')", "published_bits: i64 = ptr_diff(cell, null())",
        "cache_slot: i64 = ((logical_shift_right_i64(published_bits, 4) ^ logical_shift_right_i64(published_bits, 12)) & 8191) * 8",
    ), into=("pcc_allocator_alloc_object", "_object_magazine_take", "pcc_allocator_object_publish_fresh"), follows=("state_offset", "compact"))
    return short, whole


def chosen(body, over, value=None, *, destination=None):
    """The number that a chain of comparisons with ``over`` returns or assigns, as an expression of ``n``."""
    if not body:
        if value is None:
            raise Unsupported("no number")
        return value
    head, rest = body[0], body[1:]
    if (isinstance(head, ast.If) and isinstance(head.test, ast.Compare)
            and ast.unparse(head.test.left) == over and len(head.test.ops) == 1):
        operation, bound = head.test.ops[0], head.test.comparators[0]
        test = {ast.LtE: "n <= {}", ast.Gt: "not n <= {}", ast.Eq: "n == {}"}.get(type(operation))
        if test and isinstance(bound, ast.Constant) and type(bound.value) is int:
            left = chosen(head.body + rest, over, value, destination=destination)
            right = chosen(head.orelse + rest, over, value, destination=destination)
            return f"({left} if {test.format(bound.value)} else {right})"
    if (isinstance(head, (ast.Assign, ast.AnnAssign, ast.Return))
            and isinstance(head.value, ast.Constant) and type(head.value.value) is int):
        number = str(head.value.value)
        if destination is None and isinstance(head, ast.Return):
            return number
        if destination is not None and assigned(head) == destination:
            return chosen(rest, over, number, destination=destination)
    raise Unsupported(ast.unparse(head))


def number(title, about, text):
    return f'\n\ndef {title}(n: Nat) -> Nat:\n    """{about}"""\n    return {laid(ast.parse(text, mode="eval").body, 4)}\n'


def small_limit(root):
    """The constant that the quick way back compares the length of a list with."""
    with open(f"{root}/{FILES[1]}", encoding="utf-8") as source:
        (found,) = (node.value.value for node in ast.parse(source.read()).body
                    if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "OBJECT_MAGAZINE_SMALL_LIMIT")
    return found


QUESTIONS = ("small", "magazine", "traced", "filled", "compact")


def translate(root=RUNTIME):
    functions = functions_of(root, *FILES)
    short, whole = birth(functions)
    text = HEADER + written(
        "born_alone", "``pcc_gc_alloc`` up to ``pcc_thread_safepoint``, where the long way begins.",
        short.write("pcc_gc_alloc", {"cell": "True", "'declined'": "False"}), QUESTIONS,
    ) + written(
        "born", "``pcc_gc_alloc`` from there, for a size that has a list and a cell in the thread's cache.",
        whole.write("pcc_gc_alloc", {"cell": "True", "None": "False"}), QUESTIONS,
    )
    for ways in (short, whole):
        ways.nothing_left()
    return text + number(
        "place", "The list of the cache in ``pcc_allocator_alloc_live_alone``, as its offset, for a size.",
        chosen(place(functions), "size", destination="place"),
    ) + number(
        "place_back", "The list that ``pcc_allocator_free_small_alone`` gives a cell to, as its offset, for the bytes of the cell.",
        chosen(place(functions, "pcc_allocator_free_small_alone"), "usable", destination="place"),
    ) + number(
        "most", "``_object_magazine_limit`` up to 128 bytes, the length at which a list gives cells to the other threads. Above that, where it divides, 0.",
        chosen(statements(functions["_object_magazine_limit"])[:1], "usable", "0"),
    ) + f"\n\ndef most_small() -> Nat:\n    \"\"\"``OBJECT_MAGAZINE_SMALL_LIMIT``, where ``pcc_allocator_free_small_alone`` stops.\"\"\"\n    return {small_limit(root)}\n" + number(
        "cleared", "Up to where ``pcc_allocator_alloc_live_alone`` clears the cell, for a size. The header is the first 16 bytes.",
        cleared(zeros(functions)),
    ) + number(
        "size_class", "``pcc_allocator_object_size_class``.", chosen(statements(functions["pcc_allocator_object_size_class"]), "size"),
    ) + number(
        "magazine_class", "``_object_magazine_class``. The offset of its list is 8 times that.", chosen(statements(functions["_object_magazine_class"]), "usable"),
    )


HEADER = '''"""What an allocation does in a process with one thread, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_birth``. Do not edit: change the
runtime and write it again. The process has one thread and GC0 with plain
settings, which were read, the log is off and no table waits to be freed. A
function answers whether there is an object, with the list of what was done.
RESERVED, which the long way writes into the word of a cell before LIVE, is
left out: nobody reads it between. The questions:

``small``: at most 128 bytes; ``magazine``: the thread has a cache of cells,
which the word for the only thread has too;
``traced``: allocations are traced; ``filled``: the list for the size has a
cell; ``compact``: which of the two layouts the cell has.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data, Nat
''' + events((
    ("Take", "The first cell of the list is taken off."), ("Fewer", "The list has one less."), ("Size", "The cell keeps the size that was asked for."),
    ("Account", "The bytes are added to the counts."), ("Count", "One more object was made."), ("Trace", "The allocation is traced."),
    ("Zeros", "The cell is cleared."), ("One", "The count of the object is 1."), ("Kind", "The object has its type."), ("Flags", "It has its flags."),
    ("LiveAtMinus8", "The word of a compact cell says that it is in use."), ("LiveAtMinus48", "That of another cell does."),
    ("Near", "The cache of exact objects knows the address."), ("Legacy", "The one for the other layout does."),
))


if __name__ == "__main__":
    sys.stdout.write(translate())
