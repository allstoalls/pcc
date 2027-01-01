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
    ("freestanding_gc_cycle_incremental.py", "_find"): ("809ec3b4c9966e956bdfc5537a57fb80c70090811567df1ee2f291facf6f0153", "shard", None),
    ("freestanding_gc_cycle_incremental.py", "_hold"): ("8b10767435d65b07d06988209fd92af542a7edb7d5162e1fa55f86b27809df8f", "shard", None),
    ("freestanding_gc_cycle_incremental.py", "_build"): ("0c9247cbf1e2fd34a55528b36342f81f109d8c24d72b700acb5d946939219d3d", "shard", None),
    ("freestanding_gc_cycle_incremental.py", "_rooted"): ("e0f600e9e00db2480e05da0bb940401f6bd5182447857a95d6551f56aabdfb5f", "shard", "concurrent != 0"),
    ("freestanding_gc_cycle_incremental.py", "_sweep"): ("b593a74b6698fb9793888d509e52fbc24851dbcfd8c0065c3ce9cebef705f1b2", "shard", None),
    ("freestanding_gc_tracking.py", "_track_shared"): ("6a76bde430abdc59095c5aec6950325cb2731348f9dcd2756e5ec87a46a7b763", "index", "merged == 0"),
    ("freestanding_gc_tracking.py", "_untrack_shared"): ("66df55f9fe77218d2854d2aa2c51125be2760f99e474537f91d992067ea3c9d2", "index", "merged == 0"),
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
        if file.name == "freestanding_gc_cycle_incremental.py":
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
