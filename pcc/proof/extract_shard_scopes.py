"""Bind every actual runtime shard-lock lifetime and its immutable key."""
import ast
import hashlib
from pathlib import Path
import sys

from pcc.proof import extract_no_park_lexical as lexical
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = lexical.ROOT
LOCK = {"pcc_gc_tracked_shard_lock", "_tracked_shard_lock"}
UNLOCK = {"pcc_gc_tracked_shard_unlock", "_tracked_shard_unlock"}
NAMES = LOCK | UNLOCK
SCOPES = {
    ("freestanding_gc_backend0_incremental.py", "_find"): ("a36772691f03b72fbc190edcd677077589afb7c2cee53dee99ba7ae75717562b", "shard", None),
    ("freestanding_gc_backend0_incremental.py", "_hold"): ("08829c107504a3c95208ee552c22031a94e8d77f36f02d4ba7dc942a9eacb149", "shard", None),
    ("freestanding_gc_backend0_incremental.py", "_build"): ("4a0cab3969c1170001404c841c579a618296e9b4ed273a005ad2b0288bc16947", "shard", None),
    ("freestanding_gc_backend0_incremental.py", "_rooted"): ("361d8a98b8e8ea97e419a884cea1484d870df0496846188f69142b6c458d9f21", "shard", "concurrent != 0"),
    ("freestanding_gc_backend0_incremental.py", "_sweep"): ("67a18aaa79b741a6d08b58ea75b12b37925a5eef14d27be49177d174e059c282", "shard", None),
    ("freestanding_gc_tracking.py", "py_gc_track"): ("65dd70fe7f6ae5db9304d90bca86c5b27a28c2fcd35c1963d28d5e846cff2fbb", "index", "merged == 0"),
    ("freestanding_gc_tracking.py", "py_gc_untrack"): ("2384a1e4caa87a495995c9d1ae462ae94b66d0476837110eb60824d672a50fd1", "index", "merged == 0"),
}


class Effects(ast.NodeTransformer):
    def __init__(self, key):
        self.key = key

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id in NAMES:
            if len(node.args) != 1 or node.keywords or ast.unparse(node.args[0]) != self.key:
                raise ValueError("changed shard key")
            return ast.Call(func=ast.Name(id=lexical.ENTER if node.func.id in LOCK else lexical.EXIT,
                                         ctx=ast.Load()), args=[], keywords=[])
        return self.generic_visit(node)


def translate(root=ROOT):
    seen = set()
    paths = set()
    for file in sorted(Path(root).glob("*.py")):
        tree = ast.parse(file.read_text())
        for fn in tree.body:
            if not isinstance(fn, ast.FunctionDef):
                continue
            parents = {n:p for p in ast.walk(fn) for n in ast.iter_child_nodes(p)}
            for n in ast.walk(fn):
                if isinstance(n, ast.Name) and n.id in NAMES:
                    if not isinstance(parents[n], ast.Call) or parents[n].func is not n:
                        raise ValueError("aliased shard lock")
            calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)
                     and isinstance(n.func, ast.Name) and n.func.id in NAMES]
            if not calls:
                continue
            key = file.name, fn.name
            if key not in SCOPES:
                raise ValueError("new shard caller: " + str(key))
            digest, arg, fact = SCOPES[key]
            if hashlib.sha256(normalized(fn).encode()).hexdigest() != digest:
                raise ValueError("changed shard callsite: " + str(key))
            # Exact source includes the key definition and all writes. The
            # only reassignment in _rooted is before acquire. _build/_sweep
            # rebind only in later loop iterations after release.
            rewritten = Effects(arg).visit(fn)
            if fact is None:
                local = lexical.analyse(rewritten)
            else:
                local = lexical.analyse(rewritten, {fact: False}) | lexical.analyse(rewritten, {fact: True})
            paths |= local
            seen.add(key)
        if file.name == "freestanding_gc_tracking.py":
            validate_bindings(tree, {n: ("function", n) for n in NAMES if n.startswith("_")})
        if file.name == "freestanding_gc_backend0_incremental.py":
            for n in NAMES:
                if n.startswith("_"):
                    continue
                assignments = [x for x in tree.body if isinstance(x, ast.Assign)
                               and any(isinstance(t, ast.Name) and t.id == n for t in x.targets)]
                expected = ast.parse(f'{n} = extern("{n}", (c_int64,), c_void)').body[0]
                if len(assignments) != 1 or normalized(assignments[0]) != normalized(expected):
                    raise ValueError("changed shard ABI binding")
    if seen != set(SCOPES):
        raise ValueError("missing shard scopes")
    rows = ",\n        ".join(f"({list(events)!r}, {end})" for events,end in sorted(paths))
    doc = "\n".join("# " + file + ":" + fn for file,fn in sorted(seen))
    return '''"""Source shard scopes, true=acquire and false=release.

The actual key stays the same during each local acquisition/release.
Loops re-enter with the original local depth, and repeated immutable
merged/concurrent conditions are split consistently.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat

''' + doc + "\n\n" + f"""def shard_paths() -> list[tuple[list[Bool],Nat]]:
    return [
        {rows}
    ]
"""


if __name__ == "__main__":
    sys.stdout.write(translate())
