"""The only thread tells the collector of an object and takes it back as on the long way: the runtime against the proof."""

from __future__ import annotations

import ast
import functools
import itertools
import random
from pathlib import Path

import pytest

from pcc.proof import extract_lone_tracking, lone_tracking, lone_tracking_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(lone_tracking_source.__file__).parent
TRACKING, ALLOCATOR = NAMES = extract_lone_tracking.FILES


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
    assert (PROOF / "lone_tracking_source.py").read_text("utf-8") == extract_lone_tracking.translate(), (
        "run python -m pcc.proof.extract_lone_tracking > pcc/proof/lone_tracking_source.py and repair the proof"
    )


def checked_with(source):
    session = Session()
    session._check_source("<lone_tracking_source>", "pcc.proof.lone_tracking_source", source)
    session._check_source(str(PROOF / "lone_tracking.py"), "pcc.proof.lone_tracking", (PROOF / "lone_tracking.py").read_text("utf-8"))
    return session


#: What the theorems say, read from the outside.
CLAIMS = '''
from pcc.proof.arithmetic import both, le_refl
from pcc.proof.lone_tracking import Dropped, Has, Left, Told, after, each_keeps, never_late, one_log, one_magazine, until_it_asks
from pcc.proof.lone_tracking_source import Clear, Down, Flag, Over, Shorter, Up, Write, logs, magazines, track_alone
from pcc.proof.prelude import Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat


def a_new_one(up: Nat, down: Nat, log: list[Nat]) -> Eq[
    after([Flag(), Up(), Write()], 7, Has(False, False, up, down, 3, 4, log)), Has(True, True, up + 1, down, 3, 4, [7, *log]),
]:
    return Refl()


def the_steps() -> Eq[track_alone(True, False, False, False, True, False), Both(True, [Flag(), Up(), Write()])]:
    return Refl()


def the_last_but_one() -> Eq[
    after([Over(), Shorter(), Clear(), Down()], 7, Has(True, True, 9, 2, 0, 0, [8, 7, 6])), Has(False, True, 9, 3, 0, 0, [8, 6]),
]:
    return Refl()


def at_most_63_more(start: Nat) -> Eq[until_it_asks(start, start, 0, [Told(), Dropped(), Told(), Left(), Told()]), True]:
    return never_late(start, start, 0, [Told(), Dropped(), Told(), Left(), Told()], both(le_refl(start), Refl()))


def the_words(own: Bool) -> Eq[each_keeps(logs(), own), True]:
    return one_log(own)


def the_other_words(own: Bool) -> Eq[each_keeps(magazines(), own), True]:
    return one_magazine(own)
'''


def test_the_proof_checks_with_the_translation():
    checked_with(extract_lone_tracking.translate())


def test_what_the_theorems_say():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("name", "function", "old", "new"), [
    # The collector would not know the object, or not as a young one.
    (TRACKING, "py_gc_track", "flags | (_TRACKED | _YOUNG)", "flags | _TRACKED"),
    (TRACKING, "py_gc_track", "                store_i32(obj, 12, flags)\n", ""),
    (TRACKING, "py_gc_track", "                store_ptr(place, _YOUNG_CHUNK_ITEMS, obj)\n", ""),
    (TRACKING, "py_gc_track", "                store_i64(chunk, _YOUNG_CHUNK_USED, used)\n", ""),
    # It would count it twice, or one that it has or that never dies.
    (TRACKING, "py_gc_track", "0) + 1\n", "0) + 2\n"),
    (TRACKING, "py_gc_track", "(flags & (_TRACKED | _IMMORTAL)) == 0 and ", ""),
    (TRACKING, "py_gc_track", "(flags & (_TRACKED | _IMMORTAL)) == 0", "(flags & _TRACKED) == 0"),
    # The entry would be behind the end of the chunk, or the object in no node while the collector works with nodes.
    (TRACKING, "py_gc_track", " and used < _YOUNG_CHUNK_CAPACITY", ""),
    (TRACKING, "py_gc_track", " and load_i32(global_addr(\"pcc_gc_tracking_materialized\"), 0) == 0", ""),
    (TRACKING, "py_gc_untrack", "\n                and load_i32(global_addr(\"pcc_gc_full_view_active\"), 0) == 0", ""),
    # No collection would be due any more.
    (TRACKING, "py_gc_track", "\n                    and (used & _ALONE_BATCH_LAST) != _ALONE_BATCH_LAST", ""),
    (TRACKING, "_track_shared", "                _tracked_growth(load_i32(global_addr(\"py_gc_tracked_count\"), 0))\n", "                pass\n"),
    # The log would lose another object, or keep this one.
    (TRACKING, "py_gc_untrack", "                    store_ptr(end, _YOUNG_CHUNK_ITEMS - 16, last)\n", ""),
    (TRACKING, "py_gc_untrack", "                store_i64(chunk, _YOUNG_CHUNK_USED, used)\n", ""),
    (TRACKING, "py_gc_untrack", "if used >= 2:", "if used >= 1:"),
    (TRACKING, "py_gc_untrack", "            if (flags & _YOUNG) != 0:\n", "            if (flags & _TRACKED) != 0:\n"),
    (TRACKING, "py_gc_untrack", "            store_i32(global_addr(\"py_gc_tracked_count\"), 0, tracked)\n", ""),
    # With more threads the steps are not enough.
    (TRACKING, "py_gc_track", "if load_i32(global_addr(\"pcc_counts_alone\"), 0) != 0:", "if True:"),
    # The word would have the log of a thread that has ended.
    (TRACKING, "_young_log_thread_exit", "    global_store_ptr(\"pcc_alone_young_log\", null())\n", ""),
    (ALLOCATOR, "pcc_allocator_thread_cache_drain", "    global_store_ptr(\"pcc_allocator_alone_magazine\", null())\n", ""),
    # A log without the bit of a young object.
    (TRACKING, "pcc_gc_tracking_enter_flag_mode", "0, 131072,", "0, 65536,"),
])
def test_another_way_is_refused(tmp_path, name, function, old, new):
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_lone_tracking.translate(runtime_with(tmp_path, name, function, old, new)))


def test_only_the_short_ways_read_the_words_for_the_only_thread():
    """Each of them has asked before whether the process has one thread."""
    readers = {}
    for name in NAMES:
        for item in ast.parse((Path(RUNTIME) / name).read_text("utf-8")).body:
            if isinstance(item, ast.FunctionDef):
                for node in ast.walk(item):
                    if isinstance(node, ast.Call) and ast.unparse(node) in (
                            "global_load_ptr('pcc_alone_young_log')", "global_load_ptr('pcc_allocator_alone_magazine')"):
                        readers.setdefault(item.name, item)
    assert set(readers) == {"py_gc_track", "py_gc_untrack", "pcc_allocator_alloc_live_alone", "pcc_allocator_free_small_alone"}
    for name in ("py_gc_track", "py_gc_untrack"):
        questions = [item for item in readers[name].body if isinstance(item, ast.If)]
        assert ast.unparse(questions[2].test) == "load_i32(global_addr('pcc_counts_alone'), 0) != 0"
        assert sum("pcc_alone_young_log" in ast.unparse(item) for item in readers[name].body) == 1


# -- both ways over the same bytes ------------------------------------------------------

WORDS = {name: (at + 1) << 12 for at, name in enumerate((
    "pcc_counts_alone", "pcc_alone_young_log", "pcc_tls_young_log_chunk", "pcc_gc_tracking_materialized", "pcc_gc_full_view_active",
    "py_gc_tracked_count", "pcc_tls_tracked_delta", "pcc_gc_tracking_flag_mode", "pcc_gc_tracking_young_bit", "pcc_empty_tuple_storage",
))}
CHUNK, OBJECTS = 1 << 20, 1 << 24


@functools.cache
def tracking():
    """The functions of both ways, and the constants of their file."""
    tree = ast.parse((Path(RUNTIME) / TRACKING).read_text("utf-8"))
    wanted = {"py_gc_track", "py_gc_untrack", "_track_shared", "_untrack_shared", "_track_flags_if_mortal", "_tracked_count_note", "_young_log_note",
              "_young_log_forget", "_flag_only_tracking"}
    chosen = [item for item in tree.body if isinstance(item, ast.FunctionDef) and item.name in wanted
              or isinstance(item, (ast.Assign, ast.AnnAssign)) and isinstance(item.value, ast.Constant)]
    return compile(ast.Module(chosen, []), TRACKING, "exec")


def runtime_over(words):
    """The functions of the runtime as Python, over a table of bytes."""
    def load(size):
        return lambda at, offset: int.from_bytes(bytes(words.get(at + offset + n, 0) for n in range(size)), "little", signed=True)

    def store(size):
        def put(at, offset, value):
            for n, byte in enumerate((value % (1 << 8 * size)).to_bytes(size, "little")):
                words[at + offset + n] = byte
        return put

    def add(kind, at, offset, value, *_):
        before = run["load_i32"](at, offset)
        run["store_i32"](at, offset, {"add": before + value, "and": before & value, "or": before | value}[kind])
        return before

    def swap(at, offset, expected, value, *_):
        before = run["load_i32"](at, offset)
        if before == expected:
            run["store_i32"](at, offset, value)
        return before

    asked = []
    run = {
        "load_i64": load(8), "load_ptr": load(8), "load_i32": load(4), "store_i64": store(8), "store_ptr": store(8), "store_i32": store(4),
        "atomic_load_i32": lambda at, offset, _: load(4)(at, offset), "atomic_rmw_i32": add, "atomic_cas_i32": swap,
        "global_addr": WORDS.__getitem__, "global_load_ptr": lambda name: load(8)(WORDS[name], 0),
        "global_store_ptr": lambda name, value: store(8)(WORDS[name], 0, value), "null": lambda: 0, "ptr_is_null": lambda at: int(at == 0),
        "ptr_eq": lambda a, b: int(a == b), "ptr_add": lambda a, b: a + b, "is_tagged_int": lambda at: at & 1, "i64": int, "c_ptr": int,
        "c_abi_export": lambda name: lambda function: function, "pcc_current_thread_id": lambda: 1, "asked": asked,
    }
    exec(tracking(), run)
    run["_tracked_growth"] = asked.append
    return run


def world(log, flags, waiting=0):
    """One thread whose log has these objects, of which each has these flags."""
    words = {}
    run = runtime_over(words)
    for name, value in (("pcc_counts_alone", 1), ("pcc_gc_tracking_flag_mode", 1), ("pcc_gc_tracking_young_bit", run["_YOUNG"]),
                        ("py_gc_tracked_count", 500), ("pcc_tls_tracked_delta", waiting)):
        run["store_i32"](WORDS[name], 0, value)
    run["global_store_ptr"]("pcc_tls_young_log_chunk", CHUNK)
    run["global_store_ptr"]("pcc_alone_young_log", CHUNK)
    run["store_ptr"](CHUNK, run["_YOUNG_CHUNK_OWNER_CURRENT"], CHUNK)
    run["store_i64"](CHUNK, run["_YOUNG_CHUNK_USED"], len(log))
    for at, thing in enumerate(log):
        run["store_ptr"](CHUNK, run["_YOUNG_CHUNK_ITEMS"] + 8 * at, thing)
    for thing, has in flags.items():
        run["store_i32"](thing, 12, has)
    return run


def left(run, things):
    """The flags, the sum of the two counts and the log from its last entry on."""
    used = run["load_i64"](CHUNK, run["_YOUNG_CHUNK_USED"])
    return (
        {thing: run["load_i32"](thing, 12) for thing in things},
        run["load_i32"](WORDS["py_gc_tracked_count"], 0) + run["load_i32"](WORDS["pcc_tls_tracked_delta"], 0),
        [run["load_ptr"](CHUNK, run["_YOUNG_CHUNK_ITEMS"] + 8 * at) for at in reversed(range(used))],
    )


@pytest.mark.parametrize("waiting", (0, 63, -63))
def test_both_ways_leave_the_same(waiting):
    """For each log of up to six objects, each place of the object in it and each of its flags."""
    numbers = runtime_over({})
    tracked, immortal, young = numbers["_TRACKED"], numbers["_IMMORTAL"], numbers["_YOUNG"]
    for length, place, flags in itertools.product(range(7), range(7), (0, tracked, immortal, tracked | young, young, tracked | immortal)):
        log = [OBJECTS + 64 * n for n in range(length)]
        thing = log[place] if place < length else OBJECTS + 64 * 99
        has = {one: tracked | young for one in log} | {thing: flags}
        for short, long in (("py_gc_track", "_track_shared"), ("py_gc_untrack", "_untrack_shared")):
            quick, whole = world(log, has, waiting), world(log, has, waiting)
            quick[short](thing)
            whole[long](thing)
            assert left(quick, has) == left(whole, has)
            if short == "py_gc_untrack" and flags == tracked | young:
                assert left(quick, has)[2] == lone_tracking.forgotten(thing, log[::-1])


def test_a_program_leaves_the_same_and_asks_in_time():
    """A thousand objects that come and go: after each step the same on both ways, and a question before 64 objects more."""
    chance = random.Random(7)
    quick, whole = world([], {}), world([], {})
    things, count, asked_at = [], 0, 0
    for step in range(1000):
        if things and chance.random() < 0.4:
            thing = things.pop(-1 if chance.random() < 0.7 else chance.randrange(len(things)))
            quick["py_gc_untrack"](thing)
            whole["_untrack_shared"](thing)
            count -= 1
        else:
            thing = OBJECTS + 64 * step
            things.append(thing)
            before = len(quick["asked"])
            quick["py_gc_track"](thing)
            whole["_track_shared"](thing)
            count += 1
            if len(quick["asked"]) > before:
                asked_at = count
        assert count - asked_at <= 64
        assert left(quick, things) == left(whole, things)
    assert quick["asked"]
