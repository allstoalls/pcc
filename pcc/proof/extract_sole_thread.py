"""Read where the runtime says how many threads the process has.

``python -m pcc.proof.extract_sole_thread`` reads every file of the runtime
and prints ``pcc/proof/sole_thread_source.py``: whether the word
``pcc_sole_thread`` is written where the moves of ``sole_thread.py`` say. A
test repeats this.

This translator is trusted. It knows a write by the name of the word in a
store, a new thread by the spawn routine, and foreign code by the library
loader.
"""
from __future__ import annotations

import ast
import os
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
WORD = "pcc_sole_thread"
OWNER = "freestanding_process_threads.py"
ENTRY = ("freestanding_c_linux_start.py", "pcc_c_linux_start")
START = ("freestanding_linux_threads.py", "pthread_create")
FOREIGN = ("freestanding_linux_static_loader.py", "dlopen")
SPAWN = "pcc_linux_thread_spawn"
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


def translate(root=RUNTIME):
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
    foreign = says_first(body(FOREIGN), "_open") and sum(
        plain(node.func) == "_open" for node in ast.walk(trees[FOREIGN[0]]) if isinstance(node, ast.Call)
    ) == 1
    # Each authorized site accounts for one occurrence. Counting every
    # matching store in a file would permit another function to reset the
    # word to 1 after a thread has started.
    required = {
        ENTRY[0]: says(1),
        START[0]: says(-1),
        FOREIGN[0]: says(-1),
        OWNER: f"define_global_i32('{WORD}', 0)",
    }
    others = uses == 1 and required.keys() <= trees.keys()
    for name, tree in trees.items():
        mentions = sum(isinstance(node, ast.Constant) and node.value == WORD for node in ast.walk(tree))
        if name in required:
            matches = sum(isinstance(node, ast.Call) and plain(node) == required[name] for node in ast.walk(tree))
            others = others and mentions == 1 and matches == 1
        else:
            reads = sum(isinstance(node, ast.Call) and plain(node) == READS for node in ast.walk(tree))
            others = others and mentions == reads
    parts = [HEADER]
    for title, text, value in (
        ("entry_says_one_before_all", "The process entry writes 1 before any code but the thread pointer's.", first),
        ("start_says_more_first", "The one place that starts a thread has written -1.", start),
        ("foreign_code_says_more_first", "The library loader has written -1 before it runs foreign code.", foreign),
        ("nobody_else_writes", "The runtime only reads the word elsewhere.", others),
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
