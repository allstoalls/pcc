"""Read where the runtime says how many threads the process has.

``python -m pcc.proof.extract_sole_thread`` reads every file of the runtime
and prints ``pcc/proof/sole_thread_source.py``: whether the word
``pcc_sole_thread`` is written where the moves of ``sole_thread.py`` say. A
test repeats this.

This translator is trusted. It knows a write by the name of the word in a
store and a new thread by the spawn routine. Foreign code comes with the
library loader. It has no spawn routine, so it starts a thread through a
function of the C library, and that is the program's own when the loader
refuses every other library. ``pcc/backend/linux_c_library.py`` has the names
that a library finds there.
"""
from __future__ import annotations

import ast
import os
import sys

PACKAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNTIME = os.path.join(PACKAGE, "runtime", "py")
PUBLISHED = os.path.join(PACKAGE, "backend", "linux_c_library.py")
WORD = "pcc_sole_thread"
OWNER = "freestanding_process_threads.py"
#: Where 1 is written for a program on macOS.
ALONE = ("freestanding_runtime_debug.py", "pcc_process_alone")
ENTRY = ("freestanding_c_linux_start.py", "pcc_c_linux_start")
#: The start of a program for a WebAssembly engine.
ENGINE = ("freestanding_wasm64_start.py", "pcc_wasm64_start")
START = ("freestanding_linux_threads.py", "pthread_create")
LOADER = "freestanding_linux_static_loader.py"
SPAWN = "pcc_linux_thread_spawn"
#: The C library's functions that make a thread, or let the caller make one.
SPAWNERS = frozenset("""
    pthread_create thrd_create clone __clone __clone2 clone3 syscall timer_create mq_notify getaddrinfo_a
    aio_read aio_write aio_fsync lio_listio aio_read64 aio_write64 aio_fsync64 lio_listio64
""".split())
READS = f"load_i32(global_addr('{WORD}'), 0)"


def says(value):
    return f"store_i32(global_addr('{WORD}'), 0, {value})"


#: What may run before the entry writes the word: the thread pointer is needed for any other code.
BEFORE = ["if pcc_linux_initial_tls_setup(initial_stack) != 0:\n    process_exit(71)"]


def plain(statement):
    return ast.unparse(statement)


def without_text(body):
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        return body[1:]
    return body


def says_first(body, call):
    """Whether each ``call`` in ``body`` has the word's store as an earlier statement of the same block."""
    said = False
    found = 0
    for statement in body:
        if plain(statement) == says(-1):
            said = True
        elif any(isinstance(node, ast.Call) and plain(node.func) == call for node in ast.walk(statement)):
            found += 1
            if not said:
                return False
    return found > 0


#: A library that needs another one is not loaded. The names are those of the C library and its loader.
OTHERS = ["libc.so.6", "libm.so.6", "libdl.so.2", "libpthread.so.0", "ld-linux-aarch64.so.1"]
IS_C_LIBRARY = " or ".join(f"_same(name, cstr('{name}'))" for name in OTHERS)
IS_C_LIBRARY = f"if {IS_C_LIBRARY}:\n    return 1\nreturn 0"
NEEDED = "load_i64(int_to_ptr(position), 0) == 1"
REFUSED = "not _is_c_library(int_to_ptr(base + strings + value))"


def loads_no_other_library(tree):
    """Whether the loader ends with a refusal at a needed library that is not the C library."""
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    if not {"_is_c_library", "_link"} <= functions.keys():
        return False
    known = "\n".join(plain(statement) for statement in without_text(functions["_is_c_library"].body))
    refusals = [
        inner for node in ast.walk(functions["_link"]) if isinstance(node, ast.If) and plain(node.test) == NEEDED
        for inner in node.body if isinstance(inner, ast.If) and plain(inner.test) == REFUSED
    ]
    return known == IS_C_LIBRARY and len(refusals) == 1 and plain(refusals[0].body[0]).startswith("return _fail(")


def published_names(path):
    """The names of the C library that a shared library gets from the program."""
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), path)
    names = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and all(plain(target).endswith("_NAMES") for target in node.targets):
            names.update(ast.literal_eval(node.value.func.value).split())
    return names


def runs_alone(value):
    """The store that says whether only one thread runs (extract_one_runs.py)."""
    return f"store_i32(global_addr('pcc_one_runs'), 0, {value})"


def translate(root=RUNTIME, published=PUBLISHED):
    trees = {}
    for name in sorted(os.listdir(root)):
        if name.endswith(".py"):
            with open(os.path.join(root, name), encoding="utf-8") as handle:
                trees[name] = ast.parse(handle.read(), name)

    def body(place):
        name, function = place
        for node in trees[name].body:
            if isinstance(node, ast.FunctionDef) and node.name == function:
                return without_text(node.body)
        return []

    entry = [plain(statement) for statement in body(ENTRY)]
    first = says(1) in entry and entry[:entry.index(says(1))] == BEFORE
    spawns = {
        name: [target.id for node in tree.body if isinstance(node, ast.Assign) and SPAWN in plain(node.value) for target in node.targets]
        for name, tree in trees.items()
    }
    spawner = spawns.pop(START[0])
    start = len(spawner) == 1 and not any(spawns.values()) and says_first(body(START), spawner[0])
    uses = sum(plain(node.func) == spawner[0] for node in ast.walk(trees[START[0]]) if isinstance(node, ast.Call)) if spawner else 0
    foreign = loads_no_other_library(trees[LOADER]) and published_names(published) & SPAWNERS == {START[1]}
    # Each authorized site accounts for one occurrence. Counting every
    # matching store in a file would permit another function to reset the
    # word to 1 after a thread has started. A program on macOS says it in
    # another way (extract_darwin_threads.py): its entry writes 1 over 0
    # alone, and here the word is never 0.
    entered = f"if load_i32(global_addr('{WORD}'), 0) == 0:\n    {says(1)}\n    {runs_alone(1)}\n    publish_counts_alone()"
    owner = [plain(item) for item in without_text(trees[OWNER].body)] if OWNER in trees else []
    # A wasm64 program has one thread by design, and its start says so before
    # anything else runs.
    engine = [plain(item) for item in body(ENGINE)] if ENGINE[0] in trees else [says(1)]
    required = {
        ENTRY[0]: [says(1)],
        START[0]: [says(-1)],
        OWNER: [f"define_global_i32('{WORD}', 0)", says(-1)],
        ALONE[0]: [READS, says(1)],
        ENGINE[0]: [says(1)],
    }
    others = (
        uses == 1 and engine[:1] == [says(1)] and required.keys() <= trees.keys() and [plain(item) for item in body(ALONE)] == [entered]
        and owner.count(f"define_global_i32('{WORD}', 0)") == 1
    )
    for name, tree in trees.items():
        mentions = sum(isinstance(node, ast.Constant) and node.value == WORD for node in ast.walk(tree))
        calls = [plain(node) for node in ast.walk(tree) if isinstance(node, ast.Call)]
        if name in required:
            others = others and mentions == len(required[name]) and all(calls.count(site) == required[name].count(site) for site in required[name])
        else:
            others = others and mentions == calls.count(READS) + calls.count(says(-1))
    parts = [HEADER]
    for title, text, value in (
        ("entry_says_one_before_all", "The process entry writes 1 before any code but the thread pointer's.", first),
        ("start_says_more_first", "The one place that starts a thread has written -1.", start),
        ("foreign_code_starts_them_there", "A loaded library has no function that starts a thread but that place's.", foreign),
        ("nobody_else_writes", "The runtime writes no 1 over another value elsewhere.", others),
    ):
        parts.append(f'\n\ndef {title}() -> Bool:\n    """{text}"""\n    return {value}\n')
    return "".join(parts)


HEADER = '''"""Where the runtime says how many threads the process has.

Written by ``python -m pcc.proof.extract_sole_thread``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
