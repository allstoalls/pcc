"""Read who may start a collection from the runtime's collector.

``python -m pcc.proof.extract_collection_entry`` reads ``_collect`` of
``freestanding_gc_backend0_collector.py`` and prints
``pcc/proof/collection_entry_source.py``: what a thread that has just stopped
the world does with the word ``py_gc_collecting``, and whether the word is
written where the moves of ``collection_entry.py`` say. A test repeats this.

This translator is trusted. It knows the word by its name or by the one local
name that holds its address, a stop by the runtime's routine for it, and the
finalizers' time by the pair that gives the world back and takes it again.
"""
from __future__ import annotations

import ast
import os
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
SOURCE = "freestanding_gc_backend0_collector.py"
WORD = "py_gc_collecting"
SLOT = f"collecting_slot = global_addr('{WORD}')"
READ = "load_i32(collecting_slot, 0) != 0"
STOPPED = [
    "stw: i64 = pcc_stop_the_world()",
    "while stw != 0:\n    pcc_thread_safepoint()\n    stw = pcc_stop_the_world()",
]
GIVES_WAY = f"if {READ}:\n    pcc_resume_world()\n    return 0"
BEGINS = "store_i32(collecting_slot, 0, 1)"
ENDS = "store_i32(collecting_slot, 0, 0)"
RESUME = "pcc_resume_world()"
TIME = "collection_stw_start: i64 = pcc_platform_monotonic_us()"
OPENS = "depth: i64 = pcc_thread_world_release_held()"
CLOSES = "pcc_thread_world_reacquire_held(depth)"


def plain(statement):
    return ast.unparse(statement)


def blocks(body):
    yield body
    for statement in body:
        for name in ("body", "orelse", "finalbody"):
            inner = getattr(statement, name, None)
            if inner:
                yield from blocks(inner)


def ends_before_the_world_runs(body):
    """Each store of 0 is followed in its block by the resume, with no return, stop or store of 1 between."""
    found = 0
    for block in blocks(body):
        texts = [plain(statement) for statement in block]
        for place, text in enumerate(texts):
            if text != ENDS:
                continue
            found += 1
            rest = texts[place + 1:]
            if RESUME not in rest:
                return False
            between = rest[:rest.index(RESUME)]
            if any(mark in line for line in between for mark in ("return", "pcc_stop_the_world", "collecting_slot", "world_release")):
                return False
    return found > 0


def translate(root=RUNTIME):
    trees = {}
    for name in sorted(os.listdir(root)):
        if name.endswith(".py"):
            with open(os.path.join(root, name), encoding="utf-8") as handle:
                trees[name] = ast.parse(handle.read(), name)
    collect = next(node for node in trees[SOURCE].body if isinstance(node, ast.FunctionDef) and node.name == "_collect")
    body = collect.body
    if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
        body = body[1:]
    texts = [plain(statement) for statement in body]
    stopped = texts.index(STOPPED[1]) if STOPPED[1] in texts else -1
    stops_first = stopped > 0 and texts[stopped - 1] == STOPPED[0] and texts[:stopped - 1] == [SLOT, f"if {READ}:\n    return 0"]
    begin = texts.index(BEGINS) if texts.count(BEGINS) == 1 else -1
    gives_way = stopped >= 0 and texts[stopped + 1:stopped + 2] == [GIVES_WAY]
    after = texts[stopped + 1 + gives_way:begin] if begin > stopped >= 0 else ["?"]
    begins_stopped = stops_first and after == [TIME, "pcc_gc_reclaim_retired_index_tables()", "pcc_gc_default_table_lock()"]
    source = ast.unparse(collect)
    one_window = source.count(OPENS) == 1 and source.count(CLOSES) == 1 and source.count("world_release") == 1
    window = source[source.find(OPENS):source.find(CLOSES)]
    quiet_window = one_window and "collecting_slot" not in window and WORD not in window
    marks = [
        plain(node) for node in ast.walk(collect)
        if isinstance(node, (ast.Compare, ast.Call, ast.Assign)) and "collecting_slot" in plain(node) and len(plain(node)) < 60
    ]
    known = {SLOT, READ, "load_i32(collecting_slot, 0)", BEGINS, ENDS}
    ends = ends_before_the_world_runs(body) and set(marks) <= known
    others = True
    for name, tree in trees.items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or f"'{WORD}'" not in plain(node):
                continue
            text = plain(node)
            reads = text in (f"global_addr('{WORD}')", f"load_i32(global_addr('{WORD}'), 0)")
            others = others and (reads or text == f"define_global_i32('{WORD}', 0)")
        for node in ast.walk(tree):
            stores = isinstance(node, ast.Call) and plain(node.func).startswith(("store", "atomic_store", "atomic_rmw", "atomic_cas"))
            if stores and f"'{WORD}'" in plain(node):
                others = False
        if name != SOURCE and any(
            isinstance(node, ast.Assign) and plain(node.value) == f"global_addr('{WORD}')" for node in ast.walk(tree)
        ):
            others = False
    parts = [HEADER, ENTERS.format(answer="not collecting" if gives_way else "True")]
    for title, text, value in (
        ("begins_with_the_world_stopped", "The word becomes 1 in the stop that the thread has just made.", begins_stopped),
        ("keeps_it_while_finalizers_run", "The world runs once within a collection, and the word is not written then.", quiet_window),
        ("ends_before_the_world_runs", "The word becomes 0 in the stop that ends the collection.", ends),
        ("nobody_else_writes", "No other function of the runtime writes the word.", others),
    ):
        parts.append(f'\n\ndef {title}() -> Bool:\n    """{text}"""\n    return {value}\n')
    return "".join(parts)


HEADER = '''"""Who may start a collection, read from the runtime.

Written by ``python -m pcc.proof.extract_collection_entry``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool
'''

ENTERS = '''

def enters(collecting: Bool) -> Bool:
    """Whether a thread that has stopped the world goes on with its collection."""
    return {answer}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
