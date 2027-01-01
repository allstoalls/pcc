"""An object is made in a process with one thread as on the long way: the runtime against the proof."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from pcc.proof import extract_lone_birth, lone_birth_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(lone_birth_source.__file__).parent
OBJ, ALLOCATOR = NAMES = extract_lone_birth.FILES


def runtime_with(folder, name, function, old, new):
    text = (Path(RUNTIME) / name).read_text("utf-8")
    start = text.index(f"\ndef {function}(")
    end = text.find("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    for other in NAMES:
        if other != name:
            (folder / other).symlink_to(Path(RUNTIME) / other)
    (folder / name).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "lone_birth_source.py").read_text("utf-8") == extract_lone_birth.translate(), (
        "run python -m pcc.proof.extract_lone_birth > pcc/proof/lone_birth_source.py and repair the proof"
    )


def checked_with(source):
    session = Session()
    session._check_source("<lone_birth_source>", "pcc.proof.lone_birth_source", source)
    session._check_source(str(PROOF / "lone_birth.py"), "pcc.proof.lone_birth", (PROOF / "lone_birth.py").read_text("utf-8"))


def test_the_proof_checks_with_the_translation():
    checked_with(extract_lone_birth.translate())


@pytest.mark.parametrize(("name", "function", "old", "new"), [
    # 80 bytes would come from the list of 64.
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "elif size > 64:", "elif size > 80:"),
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "place = 88", "place = 16"),
    # A different assignment target or an early return cannot select a magazine.
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "place = 24", "size = 24"),
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "place = 24", "return 24"),
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "place = 88", "place = size = 88"),
    # The list would lose count, the counts of the heap too.
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "load_i64(list_of_cells, OBJECT_MAGAZINE_COUNTS) - 1", "load_i64(list_of_cells, OBJECT_MAGAZINE_COUNTS)"),
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "    store_i64(magazine, MAGAZINE_STAT_USABLE, in_use)\n", ""),
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "    store_i64(magazine, MAGAZINE_STAT_REQUESTED, requested)\n", ""),
    # The collector would read what the cell had before.
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "store_i64(cell, offset + 8, 0)", "pass"),
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "store_i64(cell, 40, 0)", "store_i64(cell, 48, 0)"),
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "if size > 48:", "if size > 56:"),
    # The word of the other layout is in the object before this one.
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "store_i64(cell, GRANULE_STATE_OFFSET, GC_STATE_LIVE)", "store_i64(cell, COMPACT_STATE_OFFSET, GC_STATE_LIVE)"),
    # A trace would miss it.
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", " or ptr_is_null(load_ptr(magazine, MAGAZINE_TRACE)) == 0", ""),
    # A cell would go to the list of another size, or to a list that is full.
    (ALLOCATOR, "pcc_allocator_free_small_alone", "place = 96", "place = 24"),
    (ALLOCATOR, "_object_magazine_limit", "return 256", "return 128"),
    # An object with two owners.
    (ALLOCATOR, "pcc_allocator_alloc_live_alone", "store_i64(cell, 0, 1)", "store_i64(cell, 0, 2)"),
    # The long way does more.
    (OBJ, "pcc_gc_alloc", "    memset(obj, 0, size)\n", ""),
])
def test_another_way_is_refused(tmp_path, name, function, old, new):
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_lone_birth.translate(runtime_with(tmp_path, name, function, old, new)))


def chosen_from(names):
    """These functions of the allocator, and its constants."""
    tree = ast.parse((Path(RUNTIME) / ALLOCATOR).read_text("utf-8"))
    functions = [item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name in names]
    return compile(ast.Module(functions, []), ALLOCATOR, "exec"), {
        target.id: ast.literal_eval(item.value) for item in tree.body if isinstance(item, ast.Assign) and isinstance(item.value, (ast.Constant, ast.UnaryOp))
        for target in item.targets if isinstance(target, ast.Name)
    }


def in_memory(words):
    """The primitives of the runtime over a table of bytes, for a function that is run as Python."""
    def load(size):
        return lambda at, offset: int.from_bytes(bytes(words.get(at + offset + n, 0) for n in range(size)), "little", signed=True)

    def store(size):
        def put(at, offset, value):
            for n, byte in enumerate((value % (1 << 8 * size)).to_bytes(size, "little")):
                words[at + offset + n] = byte
        return put

    return {
        "load_i64": load(8), "load_ptr": load(8), "store_i64": store(8), "store_ptr": store(8), "store_i32": store(4),
        "null": lambda: 0, "ptr_is_null": lambda at: int(at == 0), "ptr_diff": lambda a, b: a - b, "ptr_add": lambda a, b: a + b, "logical_shift_right_i64": lambda a, n: a >> n,
        "i64": int, "c_ptr": int, "c_abi_export": lambda name: lambda function: function,
    }


@pytest.mark.parametrize("compact", (True, False))
def test_a_cell_is_cleared_and_no_more(compact):
    """For each size: what the cell had is gone, and its neighbours keep theirs."""
    functions, values = chosen_from({"pcc_allocator_alloc_live_alone"})
    for size in range(16, 129):
        words = {}
        run = in_memory(words)
        magazine, cell, tables = 4096, 1 << 20, {"pcc_allocator_exact_object_cache": 1 << 24, "pcc_allocator_legacy_exact_object_cache": 1 << 25}
        run |= {**values, "global_load_ptr": lambda _: magazine, "global_addr": tables.get, "atomic_store_i64": lambda at, o, v, _: run["store_i64"](at, o, v)}
        exec(functions, run)
        usable = next(n for n in (16, 32, 48, 64, 80, 128) if size <= n)
        for at in range(-64, usable + 64):
            words[cell + at] = 0xAB
        run["store_ptr"](cell, 0, 0)
        run["store_i64"](cell, values["GRANULE_USABLE_SIZE_OFFSET"], usable)
        run["store_i64"](cell, values["GRANULE_MAPPING_SIZE_OFFSET"], values["COMPACT_OBJECT_MARKER"] if compact else -1)
        place = {16: 0, 32: 8, 48: 88, 64: 16, 80: 96, 128: 24}[usable]
        run["store_ptr"](magazine, place, cell)
        run["store_i64"](magazine, values["OBJECT_MAGAZINE_COUNTS"] + place, 1)
        before = dict(words)
        assert run["pcc_allocator_alloc_live_alone"](size, 7, 3) == cell
        whole = bytes(words[cell + at] for at in range(usable))
        assert whole[:16] == (1).to_bytes(8, "little") + (7).to_bytes(4, "little") + (3).to_bytes(4, "little")
        assert not any(whole[16:size])
        word = values["COMPACT_STATE_OFFSET"] if compact else values["GRANULE_STATE_OFFSET"]
        changed = {at - cell for at in words if cell - 64 <= at < cell + usable + 64 and words[at] != before[at]}
        assert changed <= {*range(usable), *range(word, word + 8), *range(values["GRANULE_REQUESTED_SIZE_OFFSET"], values["GRANULE_REQUESTED_SIZE_OFFSET"] + 8)}
        assert run["load_i64"](cell, word) == values["GC_STATE_LIVE"]
        assert run["load_i64"](magazine, values["OBJECT_MAGAZINE_COUNTS"] + place) == 0 == run["load_ptr"](magazine, place)


@pytest.mark.parametrize("usable", (16, 32, 48, 64, 80, 128))
def test_a_cell_goes_back_as_on_the_longer_way(usable):
    """The quick way leaves the same bytes as pcc_allocator_free_live_alone, or it does nothing."""
    functions, values = chosen_from({
        "pcc_allocator_free_small_alone", "pcc_allocator_free_live_alone", "_magazine_account", "_object_magazine_put", "_object_magazine_class",
        "_object_magazine_limit",
    })
    magazine, cell, near, legacy = 4096, 1 << 20, 1 << 24, 1 << 25
    place = {16: 0, 32: 8, 48: 88, 64: 16, 80: 96, 128: 24}[usable]

    def after(name, length, *changes):
        words = {}
        run = in_memory(words)
        run |= {
            **values, "global_load_ptr": lambda _: magazine, "global_addr": {
                "pcc_allocator_exact_object_cache": near, "pcc_allocator_legacy_exact_object_cache": legacy}.get,
            "atomic_store_i64": lambda at, o, v, _: run["store_i64"](at, o, v), "_granule_exact_object_span": lambda _: 0,
            "pcc_allocator_lock_acquire": lambda: None, "pcc_allocator_lock_release": lambda: None, "_object_magazine_drain_locked": lambda *_: None,
        }
        exec(functions, run)
        store = run["store_i64"]
        for at in range(-64, usable + 64):
            words[cell + at] = 0xAB
        for base, offset, value in (
            (near, ((cell >> 4 ^ cell >> 12) & 8191) * 8, cell), (cell, values["COMPACT_STATE_OFFSET"], values["GC_STATE_LIVE"]),
            (cell, values["GRANULE_USABLE_SIZE_OFFSET"], usable), (cell, values["GRANULE_REQUESTED_SIZE_OFFSET"], usable - 8),
            (magazine, place, 1 << 21), (magazine, values["OBJECT_MAGAZINE_COUNTS"] + place, length),
            (magazine, values["MAGAZINE_STAT_REQUESTED"], 9000), (magazine, values["MAGAZINE_STAT_USABLE"], 9999), *changes,
        ):
            store(base, offset, value)
        before = dict(words)
        said = run[name](cell)
        return said, {at: byte for at, byte in words.items() if byte != before.get(at, 0)}

    same = after("pcc_allocator_free_live_alone", 7)
    assert same[0] == 1 and same[1] and after("pcc_allocator_free_small_alone", 7) == same
    for length, *changes in (
        (values["OBJECT_MAGAZINE_SMALL_LIMIT"] - 1,), (7, (near, ((cell >> 4 ^ cell >> 12) & 8191) * 8, 0)),
        (7, (cell, values["COMPACT_STATE_OFFSET"], values["GC_STATE_FREE"])), (7, (cell, 8, values["FREE_LIST_POISON"])),
        (7, (cell, values["GRANULE_USABLE_SIZE_OFFSET"], 256)), (7, (magazine, values["MAGAZINE_TRACE"], 1 << 22)),
    ):
        assert after("pcc_allocator_free_small_alone", length, *changes) == (0, {})
