"""Read where the runtime keeps the one word that every short way of one thread asks first.

``python -m pcc.proof.extract_counts_word`` reads every file of the runtime and
prints ``pcc/proof/counts_word_source.py``: the word's value as
``publish_counts_alone`` computes it, and whether it and the words that it
stands for are written where the moves of ``counts_word.py`` say. A test
repeats this.

This translator is trusted. It knows a write by the name of the word in a
store, and a place that lets another thread in by the store of -1 to
``pcc_sole_thread`` (``extract_sole_thread.py``, ``extract_darwin_threads.py``).
Between the store of a setting and the call that publishes it nothing
may stand but the other word that is published from the same settings.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.extract_one_runs import ONE, WORD as THREADS, ZERO
from pcc.proof.extract_sole_thread import RUNTIME, WORD as FIRST, says, without_text

WORD = "pcc_counts_alone"
READ = f"load_i32(global_addr('{WORD}'), 0)"
#: Each question of the word, in this order, and its name in the model.
PARTS = {
    "load_i32(global_addr('pcc_one_runs'), 0) != 0": "one",
    "load_i32(global_addr('pcc_gc_refcount_atomic'), 0) != 0": "counted",
    "load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0": "quiet",
    "load_i32(global_addr('pcc_debug_runtime_enabled_cache'), 0) == 0": "unchecked",
}
PUBLISH = ("freestanding_runtime_debug.py", "publish_counts_alone")
#: Where a thread is started, on Linux and on macOS.
STARTS = (("freestanding_linux_threads.py", "pthread_create"), ("freestanding_darwin_posix.py", "pcc_os_thread_create"))
#: Where 1 is written: at the entry of a Linux process, and by the main of a Python program on macOS.
ENTRY = "freestanding_c_linux_start.py"
#: The start of a program for a WebAssembly engine, which has one thread by design.
ENGINE = "freestanding_wasm64_start.py"
ALONE = ("freestanding_runtime_debug.py", "pcc_process_alone")
OFF = f"store_i32(global_addr('{WORD}'), 0, 0)"
ASK = ("py_obj.py", "pcc_gc_counts_alone")
OTHER_WORD = "_publish_store_root_plain()"
#: The one place that gives each setting its value: its file, its function, the last store, and what follows it.
SETTINGS = {
    "pcc_gc_refcount_atomic": (
        "freestanding_gc_public_collection.py", "store_i32(global_addr('pcc_gc_refcount_atomic'), 0, refcount_atomic)", ["pcc_publish_counts_alone()"], 0,
    ),
    "pcc_diagnostics_runtime_log_fast_state": (
        "py_runtime_log.py", "atomic_store_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0, {}, 'release')",
        [OTHER_WORD, "pcc_publish_counts_alone()"], -1,
    ),
    "pcc_debug_runtime_enabled_cache": (
        "freestanding_runtime_debug.py", "store_i32(global_addr('pcc_debug_runtime_enabled_cache'), 0, value)", [OTHER_WORD, "publish_counts_alone()"], -1,
    ),
}
LOG = "pcc_diagnostics_runtime_log_fast_state"
READS = ("load_i32", "atomic_load_i32")
WRITES = ("store_i32", "atomic_store_i32", "define_global_i32")


class Unsupported(Exception):
    pass


def trees_of(root):
    """The files that name one of the words."""
    trees = {}
    for name in sorted(os.listdir(root)):
        if name.endswith(".py"):
            with open(os.path.join(root, name), encoding="utf-8") as handle:
                text = handle.read()
            if any(word in text for word in (WORD, THREADS, FIRST, *SETTINGS)):
                trees[name] = ast.parse(text, name)
    return trees


def body_of(trees, place):
    name, function = place
    for node in trees[name].body if name in trees else ():
        if isinstance(node, ast.FunctionDef) and node.name == function:
            return [ast.unparse(line) for line in without_text(node.body)]
    raise Unsupported(function)


def blocks(tree):
    for node in ast.walk(tree):
        for field in ("body", "orelse"):
            block = getattr(node, field, None)
            if isinstance(block, list) and block and isinstance(block[0], ast.stmt):
                yield [ast.unparse(line) for line in block]


def written(trees, word):
    """The calls that write the word, with their files. Any mention that neither reads nor writes it is refused."""
    found = []
    for name, tree in trees.items():
        mentions = sum(isinstance(node, ast.Constant) and node.value == word for node in ast.walk(tree))
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and node.args and names(node.args[0], word)]
        reads = sum(ast.unparse(node.func) in READS for node in calls)
        writes = [ast.unparse(node) for node in calls if ast.unparse(node.func) in WRITES]
        if mentions != reads + len(writes):
            raise Unsupported(f"{name}: {word}")
        found += [(name, text) for text in writes]
    return sorted(found)


def names(argument, word):
    return ast.unparse(argument) in (f"global_addr('{word}')", f"'{word}'")


def value_of(trees):
    """What ``publish_counts_alone`` stores."""
    lines = body_of(trees, PUBLISH)
    test = ast.parse(lines[1]).body[0] if len(lines) == 3 else None
    if (lines[:1] != ["alone = 0"] or not isinstance(test, ast.If) or [ast.unparse(line) for line in test.body] != ["alone = 1"] or test.orelse
            or lines[2] != f"store_i32(global_addr('{WORD}'), 0, alone)" or not isinstance(test.test, ast.BoolOp) or not isinstance(test.test.op, ast.And)):
        raise Unsupported(PUBLISH[1])
    asked = []
    for part in test.test.values:
        if ast.unparse(part) not in PARTS:
            raise Unsupported(ast.unparse(part))
        asked.append(PARTS[ast.unparse(part)])
    return " and ".join(asked)


def set_then_published(trees, word):
    """The value of a setting is stored once and published with nothing between, and nobody else writes it."""
    name, store, then, first = SETTINGS[word]
    values = [store] if "{}" not in store else [store.format(value) for value in (0, 1)]
    writes = [(name, f"define_global_i32('{word}', {first})")] if word != "pcc_gc_refcount_atomic" else [("freestanding_gc_state.py", f"define_global_i32('{word}', {first})")]
    writes += [(name, value) for value in values]
    if word == LOG:
        writes.append((name, values[0]))  # quiet while it reads its settings
    if written(trees, word) != sorted(writes):
        return False
    for block in blocks(trees[name]):
        for index, line in enumerate(block):
            if line == values[0] and word != LOG and block[index + 1:index + 1 + len(then)] != then:
                return False
            if word == LOG and line.startswith("if mask == 0:") and (
                    line != f"if mask == 0:\n    {values[0]}\nelse:\n    {values[1]}" or block[index + 1:index + 1 + len(then)] != then):
                return False
    return word != LOG or sum(line.startswith("if mask == 0:") for block in blocks(trees[name]) for line in block) == 1


def off_before_a_thread(trees):
    """Whether the word is 0 before every store that says that another thread may come, and each start has one."""
    places = [(block, index) for tree in trees.values() for block in blocks(tree) for index, line in enumerate(block) if line == says(-1)]
    stores = sum(ast.unparse(node) == says(-1) for tree in trees.values() for node in ast.walk(tree) if isinstance(node, ast.Call))
    return (
        len(places) == stores and all(index > 1 and block[index - 2:index] == [OFF, ZERO] for block, index in places)
        and all(says(-1) in body_of(trees, start) for start in STARTS)
    )


def one_is_said(trees):
    """Whether 1 is written where nothing has run, or the word is published at once."""
    places = [(name, block[index + 1:]) for name, tree in trees.items() for block in blocks(tree) for index, line in enumerate(block) if line == says(1)]
    return sorted(name for name, _ in places) == sorted((ENTRY, ENGINE, ALONE[0])) and all(
        then[:1] == [ONE] and (name in (ENTRY, ENGINE) or then[1:] == ["publish_counts_alone()"]) for name, then in places)


def nobody_else(trees):
    """Whether the word gets another value than 0 from ``publish_counts_alone`` alone."""
    rest = [place for place in written(trees, WORD) if place[1] != OFF]
    return rest == sorted([
        ("freestanding_process_threads.py", f"define_global_i32('{WORD}', 0)"), (PUBLISH[0], f"store_i32(global_addr('{WORD}'), 0, alone)"),
    ]) and body_of(trees, ASK) == [f"return {READ}"]


def translate(root=RUNTIME):
    trees = trees_of(root)
    parts = [HEADER.format(value_of(trees))]
    for title, text, value in (
        ("settings_are_published", "Each setting is stored once, and published before anything else runs.", all(set_then_published(trees, word) for word in SETTINGS)),
        ("off_before_a_thread", "The word is 0 before any place says that another thread may come.", off_before_a_thread(trees)),
        ("one_is_said", "The process has one thread at its entry, or its main says so and publishes the word.", one_is_said(trees)),
        ("nobody_else_writes", "Every other write of the word is a 0, and pcc_gc_counts_alone gives it.", nobody_else(trees)),
    ):
        parts.append(f'\n\ndef {title}() -> Bool:\n    """{text}"""\n    return {value}\n')
    return "".join(parts)


HEADER = '''"""The one word that every short way of one thread asks first, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_counts_word``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool


def published(one: Bool, counted: Bool, quiet: Bool, unchecked: Bool) -> Bool:
    """``publish_counts_alone``. ``one``: the process has one thread; ``counted``: no count is
    probed; ``quiet``: the log is off; ``unchecked``: the debug checks are off."""
    return {}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
