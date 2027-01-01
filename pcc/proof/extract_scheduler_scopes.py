"""Check all scheduler/raw-queue lease scopes and explicit IO transfers."""
import ast
import copy
import hashlib
from pathlib import Path
import sys

from pcc.proof import extract_no_park_lexical as lexical
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT = lexical.ROOT
VTHREAD = "py_virtual_thread_runtime.py"
IO = "py_asyncio_io_runtime.py"
TAKE = {"_scheduler_lock", "py_virtual_thread_io_resource_operation_begin",
        "py_virtual_thread_io_resource_close_begin"}
GIVE = {"_scheduler_unlock", "_raw_queue_unlock", "py_virtual_thread_io_resource_operation_end"}
NAMES = TAKE | GIVE | {"_raw_queue_lock"}
TRANSFERS = {
    "py_virtual_thread_io_resource_operation_begin",
    "py_virtual_thread_io_resource_close_begin",
    "py_virtual_thread_io_resource_operation_end",
}
HASHES = {
    "_scheduler_lock": "49e7b154b171326778f6533311913b2f81ba262754c46624bec05b961a9e2c54",
    "_scheduler_unlock": "e0d21530d70098159ac16ae5275353a68b016902dcd522b74ea1b1082a11fd7b",
    "_raw_queue_lock": "68cd5f7fff6ce1093a9d7a395a754d3fcf3f9e845a41aa6e16916d286555f750",
    "_raw_queue_unlock": "3fade74f5a993b81f04b3a014ffd082533a4701cede6c1cba27d714d7a92fde2",
}


KERNEL = {
    "pcc_mutex_lock": "96edf2fc1f1b07e6d3caf2d511641a68a699853c990de43872fd0582876f97ac",
    "pcc_mutex_unlock": "9c645b363a772afeec2e5068b9bcf66dff995f92cd244fbd6903e7e95dd56cf4",
    "pcc_thread_scheduler_lock_acquired": "73c4c5ac5bda742e8a8742705b37d6e95752d17dfd24963c7bc7cc5a9bfa241a",
    "pcc_thread_scheduler_lock_released": "b1d77c5577ecb670176e31d1c6dd665f9d8e524a5e92f89549c048fef2755ee0",
    "pcc_cond_timedwait_ms": "cc11e5bfbb4bb93a061d70855e70e613ed239604a45a37a7a4fc925afc9d9a1f",
    "_enter_exited": "475b050a3aa9c482c355c297654d1ba5263b21b895d9ec49c8b68ea04a4b6f8d",
    "_leave_exited": "c5fbd930b9080fa1ede7e99c3e8969d1713bccd802bf0150546455f66686ec47",
    "_suspend_permitted": "3daf67dffc513af1a5728552e8ff51f63512309500968e2342ab461cd75ed43d",
}


def is_take(n):
    return isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in TAKE


def event(t):
    return ast.Expr(value=ast.Call(func=ast.Name(id=lexical.ENTER if t else lexical.EXIT,
                                                ctx=ast.Load()), args=[], keywords=[]))


class RemoveDirectLease(ast.NodeTransformer):
    def visit_Expr(self, s):
        if lexical.direct(s.value):
            return ast.Pass()
        return self.generic_visit(s)


class Rewrite(ast.NodeTransformer):
    def __init__(self, transfer=False):
        self.transfer = transfer

    def visit_If(self, s):
        test = s.test
        if any(is_take(n) for n in ast.walk(test)):
            cmp = test.values[-1] if isinstance(test, ast.BoolOp) else test
            if (not isinstance(cmp, ast.Compare) or not is_take(cmp.left)
                    or len(cmp.ops) != 1 or ast.unparse(cmp.comparators[0]) != "0"
                    or sum(is_take(n) for n in ast.walk(test)) != 1):
                raise ValueError("unsupported status guard: " + ast.unparse(test))
            success = isinstance(cmp.ops[0], ast.Eq)
            if not success and not isinstance(cmp.ops[0], ast.NotEq):
                raise ValueError("unsupported status comparison")
            if isinstance(test, ast.BoolOp) and not (
                    isinstance(test.op, ast.And) and success or
                    isinstance(test.op, ast.Or) and not success):
                raise ValueError("ambiguous status guard")
            # A failed acquisition or earlier short-circuit owns no token.
            # The success-only branch consumes the returned lease.
            s.test = ast.Name(id="unknown_status_condition", ctx=ast.Load())
            (s.body if success else s.orelse).insert(0, event(True))
        return self.generic_visit(s)

    def visit_Expr(self, s):
        c = s.value
        if isinstance(c, ast.Call) and isinstance(c.func, ast.Name):
            if c.func.id in GIVE | {"_raw_queue_lock"}:
                return event(c.func.id == "_raw_queue_lock")
        return self.generic_visit(s)

    def visit_Return(self, s):
        if self.transfer and ast.unparse(s.value) == "0":
            # This is not a runtime unlock: it closes the callee's lexical
            # ownership by moving exactly one lease to the successful caller.
            return [event(False), s]
        if self.transfer and ast.unparse(s.value) != "-1":
            raise ValueError("unsupported IO transfer status")
        return self.generic_visit(s)


def translate(root=ROOT):
    root = Path(root)
    tree = ast.parse((root / VTHREAD).read_text())
    validate_bindings(tree, {n: ("function", n) for n in HASHES | {n: "" for n in TRANSFERS}})
    for name, wanted in HASHES.items():
        if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != wanted:
            raise ValueError("unsupported scheduler lease primitive: " + name)
    kernel = ast.parse((root / "freestanding_thread_kernel_pthread.py").read_text())
    validate_bindings(kernel, {n: ("function", n) for n in KERNEL})
    for name,wanted in KERNEL.items():
        if hashlib.sha256(normalized(function(kernel,name)).encode()).hexdigest()!=wanted:
            raise ValueError("unsupported scheduler wait/source effect: "+name)
    wait = function(tree, "_carrier_wait_locked")
    if hashlib.sha256(normalized(wait).encode()).hexdigest()!="05b1c9d7ee2b0d709254102418631c341fb87cdbc9973f37dc5b4729c757c52d":
        raise ValueError("unsupported carrier wait")
    all_paths = set()
    lock_paths = set()
    scopes = []
    for path in sorted(root.glob("*.py")):
        source = ast.parse(path.read_text())
        for f in source.body:
            if not isinstance(f, ast.FunctionDef):
                continue
            parents = {n:p for p in ast.walk(f) for n in ast.iter_child_nodes(p)}
            for n in ast.walk(f):
                if isinstance(n, ast.Name) and n.id in NAMES:
                    if not isinstance(parents[n], ast.Call) or parents[n].func is not n:
                        raise ValueError("aliased scheduler ownership effect")
            calls = [c for c in ast.walk(f) if isinstance(c, ast.Call) and
                     isinstance(c.func, ast.Name) and c.func.id in NAMES]
            if not calls:
                continue
            if path.name not in (VTHREAD, IO):
                raise ValueError("new scheduler lease consumer: " + f.name)
            digest = hashlib.sha256(normalized(f).encode()).hexdigest()
            raw = [c for c in calls if c.func.id in ("_raw_queue_lock", "_raw_queue_unlock")]
            if raw:
                keys = {ast.unparse(c.args[0]) for c in raw if len(c.args) == 1 and not c.keywords}
                if len(keys) != 1 or not all(len(c.args) == 1 and not c.keywords for c in raw):
                    raise ValueError("different raw queue keys")
                key = next(iter(keys))
                stores = [n for n in ast.walk(f) if isinstance(n, ast.Name) and
                          n.id == key and isinstance(n.ctx, ast.Store)]
                if len(stores) != 1 or stores[0].lineno >= min(c.lineno for c in raw):
                    raise ValueError("mutable raw queue key")
            transfer = f.name in TRANSFERS
            if raw and any(c.func.id in TAKE | {"_scheduler_unlock", "py_virtual_thread_io_resource_operation_end"}
                           for c in calls):
                raise ValueError("new mixed direct physical locks: " + f.name)

            def analyze(local_only):
                current = copy.deepcopy(f)
                if local_only:
                    current = RemoveDirectLease().visit(current)
                changed = Rewrite(transfer and f.name != "py_virtual_thread_io_resource_operation_end").visit(current)
                if any(isinstance(c,ast.Call) and isinstance(c.func,ast.Name) and c.func.id in NAMES
                       for c in ast.walk(changed)):
                    raise ValueError("unprojected scheduler effect: " + f.name)
                if f.name == "py_virtual_thread_io_resource_operation_end":
                    changed.body.insert(0, event(True))
                if f.name == "_ready_node_take":
                    # Argument remains immutable and the acquire and release
                    # both use precisely the same caller-lock condition.
                    if any(isinstance(n,ast.Name) and n.id=="scheduler_locked" and isinstance(n.ctx,ast.Store)
                           for n in ast.walk(changed)):
                        raise ValueError("mutated scheduler ownership parameter")
                    paths = lexical.analyse(changed, {"scheduler_locked == 0": False}) | lexical.analyse(changed, {"scheduler_locked == 0": True})
                else:
                    paths = lexical.analyse(changed)
                if any(lexical.depth(events) != final for events,final in paths):
                    raise ValueError("unbalanced scheduler/queue path: " + f.name)
                return paths

            paths = analyze(False)
            physical = analyze(True)
            for events, _ in physical:
                if any(lexical.depth(events[:i]) not in (0,1) for i in range(len(events)+1)):
                    raise ValueError("recursive or unowned physical lock: " + f.name)
            all_paths |= paths
            lock_paths |= physical
            scopes.append((path.name,f.name,digest,len(paths),"transfer" if transfer else "balanced"))
    if {n for _,n,_,_,kind in scopes if kind=="transfer"} != TRANSFERS:
        raise ValueError("missing IO transfer")
    # Verify actual extern ABI names, not aliases which happen to have
    # the same local spelling.
    io_tree = ast.parse((root / IO).read_text())
    for name in TRANSFERS:
        matches = [s for s in io_tree.body if isinstance(s,ast.Assign)
                   and any(isinstance(t,ast.Name) and t.id == name for t in s.targets)]
        args = {"py_virtual_thread_io_resource_operation_begin": "(c_int64, c_int64), c_int64",
                "py_virtual_thread_io_resource_close_begin": "(c_int64,), c_int64",
                "py_virtual_thread_io_resource_operation_end": "(), c_void"}[name]
        expected = ast.parse(f'{name} = extern("{name}", {args})').body[0]
        if len(matches)!=1 or normalized(matches[0])!=normalized(expected):
            raise ValueError("wrong scheduler transfer binding: " + name)
    manifest = "\n".join(f"# {file}:{name}: {kind}, {n} paths, {digest}"
                         for file,name,digest,n,kind in scopes)
    rows = ",\n        ".join(f"({list(events)!r}, {end})" for events,end in sorted(all_paths))
    physical_rows = ",\n        ".join(f"({list(events)!r}, {end})" for events,end in sorted(lock_paths))
    return '''"""Actual successful scheduler and raw-queue ownership paths.

True is one acquired local lease, False is one consumed lease. The three
IO ownership-transfer functions include a synthetic token move at their
successful return or entry, not an extra runtime lock/unlock. All six
ordinary IO consumers separately balance that token with the actual end
call. Repeated immutable scheduler_locked conditions are correlated;
failure and short-circuit branches never acquire a lease. Loops preserve
the entering depth, even where a nonblocking syscall may retry EINTR.
A second projection removes the *ordinary* direct no-park events so a
scheduler/queue unlock cannot consume a caller-supplied no-park level,
and a physical mutex may not be recursively acquired. The actual
scheduler-lock bit independently bars suspension. The timed carrier wait
keeps the no-park depth, so _enter_exited returns 0 and it remains counted
as running; this bounds the nominal timeout request, not scheduling delay.
"""
from __future__ import annotations

from pcc.proof.runtime import Nat, Bool

''' + manifest + "\n\n" + f"""def scheduler_paths() -> list[tuple[list[Bool],Nat]]:
    return [
        {rows}
    ]


def physical_paths() -> list[tuple[list[Bool],Nat]]:
    return [
        {physical_rows}
    ]


def may_enter_exited(registered: Bool,depth: Nat) -> Bool:
    return registered and depth==0


def carrier_timeout_ms() -> Nat:
    return 1
"""


if __name__ == "__main__":
    sys.stdout.write(translate())
