"""Read how the only thread of a process tells the collector of an object and takes it back, on the short way and on the long one.

``python -m pcc.proof.extract_lone_tracking`` reads ``py_gc_track`` and
``py_gc_untrack`` in ``freestanding_gc_tracking.py`` with what they call, and
who stores the two words that the only thread reads in the place of its own,
and prints ``pcc/proof/lone_tracking_source.py``. A test repeats this.
``ways.py`` goes through the functions; the tables below belong to what is trusted.

Known here: the process has one thread, and the object is neither NULL nor a
number in the word itself. It is not the empty tuple either: that one never
dies and is never on the list, so each way does nothing with it.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import RUNTIME, Unsupported, Ways, events, functions_of, written

TRACKING, ALLOCATOR = FILES = ("freestanding_gc_tracking.py", "freestanding_allocator.py")
ALONE = "load_i32(global_addr('pcc_counts_alone'), 0)"
YOUNG = "atomic_load_i32(global_addr('pcc_gc_tracking_young_bit'), 0, 'acquire')"
OBJECT = {"ptr_is_null(obj)": False, "is_tagged_int(obj)": False, ALONE: True}
ADMITTED = {
    "ptr_eq(obj, global_addr('pcc_empty_tuple_storage'))": False,
    # A thread with a log has a record, and the only one always has.
    "ptr_is_null(global_load_ptr('pcc_tls_young_log_chunk')) != 0 and pcc_current_thread_id() == 0": False,
}
#: The short ways.
QUICK = {"ptr_is_null(log)": "(not known)", "load_i32(global_addr('pcc_gc_tracking_materialized'), 0)": "built"}
ADDS = {
    "flags & (_TRACKED | _IMMORTAL)": "(tracked or immortal)", "used < _YOUNG_CHUNK_CAPACITY": "room",
    "used & _ALONE_BATCH_LAST != _ALONE_BATCH_LAST": "(not last)",
}
DROPS = {
    "load_i32(global_addr('pcc_gc_full_view_active'), 0)": "viewed", "flags & _TRACKED": "tracked",
    "flags & _YOUNG": "young", "ptr_eq(last, obj)": "(two and newest)", "ptr_is_null(last)": "(not two)",
    "ptr_eq(load_ptr(end, _YOUNG_CHUNK_ITEMS - 16), obj)": "second",
}
COUNT = "store_i32(global_addr('py_gc_tracked_count'), 0, tracked)"
LENGTH = "store_i64(chunk, _YOUNG_CHUNK_USED, used)"
PLACES = (
    "log = global_load_ptr('pcc_alone_young_log')", "chunk = load_ptr(log, _YOUNG_CHUNK_OWNER_CURRENT)",
    "used: i64 = load_i64(chunk, _YOUNG_CHUNK_USED)", "flags: i64 = load_i32(obj, 12)",
)


def short_ways(functions):
    track = Ways(functions, {**OBJECT, **QUICK, **ADDS}, {
        "store_i32(obj, 12, flags)": "Flag()", COUNT: "Up()", "store_ptr(place, _YOUNG_CHUNK_ITEMS, obj)": "Write()",
    }, quiet=(
        *PLACES, "flags = flags | (_TRACKED | _YOUNG)", "tracked: i64 = load_i32(global_addr('py_gc_tracked_count'), 0) + 1",
        # The length of the log, which Write has made.
        "place = ptr_add(chunk, used * 8)", "used = used + 1", LENGTH,
    ), stops={"_track_shared(obj)": ("declined", None)})
    untrack = Ways(functions, {**OBJECT, **QUICK, **DROPS}, {
        "store_i32(obj, 12, flags)": "Clear()", COUNT: "Down()",
        "store_ptr(end, _YOUNG_CHUNK_ITEMS - 16, last)": "Over()", LENGTH: "Shorter()",
    }, quiet=(
        *PLACES, "end = ptr_add(chunk, used * 8)", "last = null()", "if used >= 2:\n    last = load_ptr(end, _YOUNG_CHUNK_ITEMS - 8)",
        "used = used - 1", "flags = flags - _TRACKED", "tracked: i64 = load_i32(global_addr('py_gc_tracked_count'), 0) - 1",
    ), stops={"_untrack_shared(obj)": ("declined", None)})
    return track, untrack


def long_ways(functions):
    asks = {
        **ADMITTED, "_flag_only_tracking()": "(not built)", "pending < 64 and pending > -64": "(not full)",
        "pending > 0": "rising",
    }
    counted = {
        "pending: i64 = load_i32(slot, 0) + 1": "OwnUp()", "pending: i64 = load_i32(slot, 0) + -1": "OwnDown()",
        "total: i64 = atomic_rmw_i32('add', global_addr('py_gc_tracked_count'), 0, pending, 'acq_rel') + pending": "Publish()",
        "_tracked_growth(total)": "Ask()",
    }
    # The sum goes back to the word of the thread, or all of it to the shared one: OwnUp, OwnDown and Publish.
    quiet = ("slot = global_addr('pcc_tls_tracked_delta')", "store_i32(slot, 0, pending)", "store_i32(slot, 0, 0)")
    track = Ways(functions, {
        # Each new object is young while there is a log: check_young.
        **asks, ALONE: True, YOUNG: True,
        "ptr_is_null(log)": "(not known)", "used & _ALONE_BATCH_LAST == _ALONE_BATCH_LAST": "last",
        "previous & (_TRACKED | _IMMORTAL)": "(tracked or immortal)", "ptr_is_null(first)": "(not known)", "used < _YOUNG_CHUNK_CAPACITY": "room",
    }, {
        **{key: event for key, event in counted.items() if event != "OwnDown()"},
        "_tracked_growth(load_i32(global_addr('py_gc_tracked_count'), 0))": "Ask()",
        f"previous: i64 = _track_flags_if_mortal(obj, _TRACKED | {YOUNG})": "Flag()",
        "store_ptr(chunk, _YOUNG_CHUNK_ITEMS + used * 8, obj)": "Write()",
    }, quiet=(
        *quiet, "log = global_load_ptr('pcc_tls_young_log_chunk')",
        # The next object finds the log at once: one_log.
        "global_store_ptr('pcc_alone_young_log', log)",
        "used: i64 = load_i64(load_ptr(log, _YOUNG_CHUNK_OWNER_CURRENT), _YOUNG_CHUNK_USED)",
        "first = global_load_ptr('pcc_tls_young_log_chunk')", "chunk = first", "chunk = load_ptr(first, _YOUNG_CHUNK_OWNER_CURRENT)",
        "used: i64 = load_i64(chunk, _YOUNG_CHUNK_USED)", "store_i64(chunk, _YOUNG_CHUNK_USED, used + 1)",
    ), into=("_tracked_count_note", "_young_log_note"), stops={
        "merged: i64 = _tracked_table_owned_by_current()": "Node()", "_young_log_pace_full()": "Chunk()", "fresh = _young_log_allocate()": "Chunk()",
    })
    untrack = Ways(functions, {
        **asks, "atomic_load_i32(global_addr('pcc_gc_full_view_active'), 0, 'acquire')": "viewed", "previous & _TRACKED": "tracked",
        "young": True, "previous & young": "young",
    }, {
        **{key: event for key, event in counted.items() if event != "OwnUp()"},
        "previous: i64 = atomic_rmw_i32('and', obj, 12, ~_TRACKED, 'acq_rel')": "Clear()", "_young_log_forget(obj)": "Forget()",
    }, quiet=(*quiet, f"young: i64 = {YOUNG}"), into=("_tracked_count_note",), substitutions=("-1",),
        stops={"merged: i64 = _tracked_table_owned_by_current()": "Node()"})
    return track, untrack


def constants(root, file):
    with open(f"{root}/{file}", encoding="utf-8") as source:
        body = ast.parse(source.read()).body
    return {ast.unparse(node.target if isinstance(node, ast.AnnAssign) else node.targets[0]): node.value.value
            for node in body if isinstance(node, (ast.Assign, ast.AnnAssign)) and isinstance(node.value, ast.Constant)}


def check_young(root, functions):
    """There is a log only where each new object is young, with this bit, and the collector was fixed."""
    asked = "if load_i32(global_addr('pcc_gc_tracking_young_bit'), 0) != 0:"
    stored = [ast.unparse(node) for function in functions.values() for node in ast.walk(function)
              if isinstance(node, ast.Call) and "pcc_gc_tracking_young_bit" in ast.unparse(node) and "store" in ast.unparse(node.func)]
    notes = [name for name, function in functions.items() if "_young_log_note(obj)" in ast.unparse(function) and name != "_young_log_note"]
    bit = constants(root, TRACKING)["_YOUNG"]
    if stored != [f"atomic_store_i32(global_addr('pcc_gc_tracking_young_bit'), 0, {bit}, 'release')"]:
        raise Unsupported(f"the bit of a young object: {stored}")
    for name in notes:
        before = ast.unparse(functions[name]).split("_young_log_note(obj)")[0].rstrip().splitlines()[-1].strip()
        if before not in (f"if {YOUNG} != 0:", asked):
            raise Unsupported(f"{name} begins a log: {before}")


#: What happens to a thread's own word and to the one for the only thread, by what is stored there.
STORED = {("own", "null()"): "Ends()", ("own", "state"): "Begins()", ("own", "fresh"): "Begins()", ("word", "null()"): "Forgets()"}


def keepers(functions, own, word):
    """What each function stores in the two words, in its order."""
    found = {}
    for name, function in functions.items():
        steps, loaded = [], {f"global_load_ptr({own!r})"}
        for node in ast.walk(function):
            if isinstance(node, ast.Assign) and ast.unparse(node.value) in loaded:
                loaded.add(ast.unparse(node.targets[0]))
        calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and ast.unparse(node.func) == "global_store_ptr"]
        for call in sorted(calls, key=lambda node: node.lineno):
            which = {own: "own", word: "word"}.get(ast.literal_eval(call.args[0]))
            if which is None:
                continue
            value = ast.unparse(call.args[1])
            step = "Learns()" if which == "word" and value in loaded else STORED.get((which, value))
            if step is None:
                raise Unsupported(f"{name}: {ast.unparse(call)}")
            steps.append(step)
        if steps:
            found[name] = steps
    return found


def lists(title, about, found):
    lines = "".join(f"        [{', '.join(steps)}],  # {name}\n" for name, steps in found.items())
    return f'\n\ndef {title}() -> list[list[Step]]:\n    """{about}"""\n    return [\n{lines}    ]\n'


QUESTIONS = ("known", "built", "viewed", "tracked", "immortal", "young", "room", "last", "two", "newest", "second", "full", "rising")


def translate(root=RUNTIME):
    tracking, allocator = (functions_of(root, file) for file in FILES)
    check_young(root, tracking)
    if constants(root, TRACKING)["_ALONE_BATCH_LAST"] != 63:
        raise Unsupported("never_late is about 64 objects")
    answers = {"None": "True", "'declined'": "False"}
    text = HEADER
    for pair, suffix, about in ((short_ways(tracking), "_alone", "``{}`` up to ``{}``, where the long way begins."),
                                (long_ways(tracking), "", "``{1}``, where ``{0}`` goes on.")):
        for ways, name, long in zip(pair, ("track", "untrack"), ("_track_shared", "_untrack_shared"), strict=True):
            source = f"py_gc_{name}" if suffix else long
            text += written(f"{name}{suffix}", about.format(f"py_gc_{name}", long), ways.write(source, answers), QUESTIONS)
            ways.nothing_left()
    return text + lists(
        "logs", "The functions that store ``pcc_tls_young_log_chunk`` or ``pcc_alone_young_log``.",
        keepers(tracking, "pcc_tls_young_log_chunk", "pcc_alone_young_log"),
    ) + lists(
        "magazines", "The functions that store ``pcc_allocator_object_magazine`` or ``pcc_allocator_alone_magazine``.",
        keepers(allocator, "pcc_allocator_object_magazine", "pcc_allocator_alone_magazine"),
    )


HEADER = '''"""How the only thread tells the collector of an object and takes it back, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_tracking``. Do not edit: change
the runtime and write it again. A function answers whether it did its work,
with the list of what it did. The questions:

``known``: the thread has a log, and the word for the only thread has it too;
``built``: the collector has nodes for the objects at the moment; ``viewed``:
or those of a full collection in parts; ``tracked``, ``immortal``, ``young``:
the flags of the object; ``room``: one more entry fits in the current chunk of
the log; ``last``: that one makes its length a multiple of 64; ``two``: the
chunk has two entries or more; ``newest``, ``second``: the last entry is the
object, or the one before it; ``full``: 64 changes of the count wait in the
word of the thread; ``rising``: they are new objects.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
''' + events((
    ("Flag", "The object has the flags of a young object that the collector knows."), ("Clear", "It does not have the first of them any more."),
    ("Up", "The shared count has one more."), ("Down", "The shared count has one less."),
    ("OwnUp", "The changes that the thread has not published have one more."), ("OwnDown", "They have one less."),
    ("Publish", "They are added to the shared count."), ("Ask", "The thread asks whether a collection is due."),
    ("Write", "The object is the last entry of the current chunk of the log."), ("Over", "The last entry is stored over the one before it."),
    ("Shorter", "The last entry is dropped."), ("Forget", "``_young_log_forget`` takes the object out of the log, if it is one of the last four entries."),
    ("Chunk", "The log goes on in another chunk, or is given up."), ("Node", "The node of the object is made or taken away."),
)) + '''

class Step(Data):
    """A store of the thread's own word, or of the one for the only thread."""


@dataclass(frozen=True)
class Begins(Step):
    """Its own word, which had nothing, has what the thread has made."""


@dataclass(frozen=True)
class Ends(Step):
    """Its own word has nothing."""


@dataclass(frozen=True)
class Learns(Step):
    """The other has what its own word has."""


@dataclass(frozen=True)
class Forgets(Step):
    """The other has nothing."""
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
