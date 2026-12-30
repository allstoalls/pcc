"""Enumerate every direct lexical no-park enter/exit path in runtime source.

The explicitly named transfer primitives require paired protocols rather
than a zero-depth local return. A returning ordinary function must balance
its own leases; loop continuations must preserve their entry depth. Branches
are over-approximated instead of assuming their guards. Fail-stop abort paths
are cut only at the actual abort call; they must not underflow.
"""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT = Path(extract.RUNTIME)
ENTER = "pcc_thread_no_park_enter"
EXIT = "pcc_thread_no_park_exit"
NAMES = {ENTER, EXIT}
TRANSFER = {
    ("freestanding_gc_tracking.py", "_tracked_shard_lock"),
    ("freestanding_gc_tracking.py", "_tracked_shard_unlock"),
    ("freestanding_gc_tracking.py", "pcc_gc_default_table_lock"),
    ("freestanding_gc_tracking.py", "pcc_gc_default_table_unlock"),
    ("freestanding_runtime_high_substrate.py", "pcc_py_gc_minor_graph_unlock"),
    ("freestanding_thread_kernel_pthread.py", "_graph_wait_acquire"),
    ("py_virtual_thread_runtime.py", "_scheduler_lock"),
    ("py_virtual_thread_runtime.py", "_scheduler_unlock"),
    ("py_virtual_thread_runtime.py", "_raw_queue_lock"),
    ("py_virtual_thread_runtime.py", "_raw_queue_unlock"),
}


def direct(node):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in NAMES


def no_nested(node):
    if any(direct(n) for n in ast.walk(node)):
        raise ValueError("unsupported nested no-park call: " + ast.unparse(node))


def depth(path):
    return sum(1 if event else -1 for event in path)


def add_check(checks, path, final):
    if final < 0:
        raise ValueError("source consumed a caller no-park lease")
    checks.add((path, final))


def block(statements, incoming, checks, facts):
    states = {(kind, path) for kind, path in incoming}
    for statement in statements:
        following = set()
        for kind, path in states:
            if kind != "fall":
                following.add((kind, path))
                continue
            following.update(effect(statement, path, checks, facts))
        states = following
    return states


def effect(statement, path, checks, facts):
    if isinstance(statement, ast.Expr) and direct(statement.value):
        if statement.value.args or statement.value.keywords:
            raise ValueError("unsupported no-park call arity")
        return {("fall", (*path, statement.value.func.id == ENTER))}
    if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Call) and isinstance(statement.value.func, ast.Name) and statement.value.func.id == "pcc_platform_abort":
        no_nested(statement)
        return {("abort", path)}
    if isinstance(statement, ast.If):
        no_nested(statement.test)
        key = ast.unparse(statement.test)
        if key in facts:
            return block(statement.body if facts[key] else statement.orelse, {("fall", path)}, checks, facts)
        if isinstance(statement.test, ast.Constant) and type(statement.test.value) is bool:
            return block(statement.body if statement.test.value else statement.orelse, {("fall", path)}, checks, facts)
        return block(statement.body, {("fall", path)}, checks, facts) | block(statement.orelse, {("fall", path)}, checks, facts)
    if isinstance(statement, (ast.While, ast.For)):
        if isinstance(statement, ast.While):
            no_nested(statement.test)
            never_zero = isinstance(statement.test, ast.Constant) and statement.test.value is True
        else:
            no_nested(statement.iter)
            no_nested(statement.target)
            never_zero = False
        body = block(statement.body, {("fall", path)}, checks, facts)
        output = set()
        for kind, end in body:
            if kind in ("fall", "continue"):
                # Every finite iteration returns the same local lease depth.
                # The proof checks the actual path against its entry depth.
                add_check(checks, end, depth(path))
            elif kind == "break":
                output.add(("fall", end))
            else:
                output.add((kind, end))
        if not never_zero:
            output |= block(statement.orelse, {("fall", path)}, checks, facts)
        elif statement.orelse:
            raise ValueError("unsupported while True else")
        return output
    if isinstance(statement, ast.Return):
        no_nested(statement)
        return {("return", path)}
    if isinstance(statement, ast.Break):
        return {("break", path)}
    if isinstance(statement, ast.Continue):
        return {("continue", path)}
    if isinstance(statement, (ast.Try, ast.With, ast.Match, ast.Raise)):
        raise ValueError("unsupported lexical no-park statement: " + ast.unparse(statement))
    no_nested(statement)
    return {("fall", path)}


def analyse(fn, facts=None):
    checks = set()
    for kind, path in block(fn.body, {("fall", ())}, checks, facts or {}):
        if kind in ("fall", "return"):
            add_check(checks, path, 0)
        elif kind == "abort":
            add_check(checks, path, depth(path))
        else:
            raise ValueError("unscoped loop exit")
    return checks


def translate(root=ROOT):
    checks = set()
    ordinary = []
    transfers = []
    platform = ast.parse((Path(root) / "freestanding_platform_process.py").read_text())
    actual_abort = function(platform, "pcc_platform_abort")
    if len(actual_abort.body) != 2 or ast.unparse(actual_abort.body[-1]) != "process_exit(134)":
        raise ValueError("platform abort no longer ends the process")
    for file in sorted(Path(root).glob("*.py")):
        tree = ast.parse(file.read_text())
        used = {n.func.id for n in ast.walk(tree) if direct(n)}
        if used:
            if file.name == "freestanding_thread_kernel_pthread.py":
                validate_bindings(tree, {n: ("function", n) for n in used})
            else:
                validate_bindings(tree, {
                    **{n: ("other", n) for n in used},
                    "extern": ("pcc.extern", "extern"),
                    "c_void": ("pcc.extern", "c_void"),
                })
                for name in used:
                    expected = ast.parse(f'{name} = extern("{name}", (), c_void)').body[0]
                    found = [n for n in tree.body if isinstance(n, ast.Assign) and
                             any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
                    if len(found) != 1 or normalized(found[0]) != normalized(expected):
                        raise ValueError("unsupported no-park primitive binding: " + name)
        parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
        for fn in tree.body:
            if not isinstance(fn, ast.FunctionDef):
                continue
            for node in ast.walk(fn):
                if isinstance(node, ast.Name) and node.id in NAMES:
                    parent = parents[node]
                    if not isinstance(parent, ast.Call) or parent.func is not node:
                        raise ValueError("aliased no-park effect: " + fn.name)
            if not any(direct(n) for n in ast.walk(fn)):
                continue
            key = (file.name, fn.name)
            if key in TRANSFER:
                transfers.append((key, hashlib.sha256(normalized(fn).encode()).hexdigest()))
            else:
                if key == ("py_obj.py", "pcc_gc_described_alloc_into_root"):
                    # A local immutable scalar is tested repeatedly. Treat
                    # its two values consistently, not as independent guards.
                    # No other load/store or alias of this local is allowed.
                    reads = [n for n in ast.walk(fn) if isinstance(n, ast.Name) and n.id == "small_class"]
                    own = [n for n in reads if isinstance(n.ctx, ast.Store)]
                    if len(own) != 1:
                        raise ValueError("changed described small-class binding")
                    local_parents = {c:p for p in ast.walk(fn) for c in ast.iter_child_nodes(p)}
                    declaration = local_parents[own[0]]
                    if not isinstance(declaration, ast.AnnAssign) or ast.unparse(declaration.value) != "pcc_allocator_size_class(size)":
                        raise ValueError("changed described small-class binding")
                    if any(ast.unparse(local_parents[n]) != "small_class != 0" for n in reads if isinstance(n.ctx, ast.Load)):
                        raise ValueError("changed immutable small-class uses")
                    local = analyse(fn, {"small_class != 0": False}) | analyse(fn, {"small_class != 0": True})
                else:
                    local = analyse(fn)
                ordinary.append((key, len(local)))
                checks |= local
    if {key for key, _ in transfers} != TRANSFER:
        raise ValueError("missing explicit no-park transfer contract")
    manifest = "\n".join(f"# {file}:{fn}: {n} lexical paths" for ((file, fn), n) in ordinary)
    transfers_doc = "\n".join(f"# transfer {file}:{fn}: {digest}" for ((file, fn), digest) in transfers)
    rows = ",\n        ".join(f"({list(path)!r}, {end})" for path, end in sorted(checks))
    return '''"""Actual direct no-park callsite paths.

True is one successful local enter and False one exit. Return paths
must end at zero. Loop iterations must end at their entry depth; a
fail-stop abort may retain depth but must never underflow. The described
allocation's immutable small_class test is split into the two consistent
source cases, not treated as unrelated condition occurrences. Direct
cross-function transfer primitives are recorded separately; ordinary
callee effects, exceptions that do not return normally, compiler and
platform semantics remain the corresponding composition obligations.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat

''' + manifest + "\n" + transfers_doc + "\n\n" + f"""def lexical_paths() -> list[tuple[list[Bool],Nat]]:
    return [
        {rows}
    ]
"""


if __name__ == "__main__":
    print(translate(), end="")
