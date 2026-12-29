"""Bind the C-extension counted survivor classification, marker and outcome."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof import extract_private_return as tail
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
FILES = {
    "freestanding_gc_backend0_collector.py": {
        "_collect": "fa7651b05755d703917fef93cd2efb88a1d412af3571f095691d1a985d950b90",
        "_settle_value_only_clear": "aaadb8ce0db48a45407d13dc07815ada52a43761d769bfb1a65c002bdc2c8f2f",
        "_mark_cext_survivor": "f93c7667e5e3b1c51da153f516b789242fa06fc98d081ab0a1ff4151b05706bc",
        "_release_survivor": "37f017c3413448b3ff23f59a77b35daa2eb7306a48dd83f918884dd4a718de69",
    },
    "freestanding_gc_sweep_slots.py": {
        "pcc_gc_backend0_direct_dispose_tag": "d841593ec6f3268ac76aa29f6b366f6a0b8dac2bc64e332221873afa0b483ff0",
        "pcc_gc_backend0_clear_slot": "9530080943640aead7be7f1ab1d5e372fa9bd17294c509d441c1e9abebbe73bf",
    },
    "py_capi_cext_runtime.py": {
        "pcc_capi_dealloc_cext_object": "409f3c21da51cf76cfa736e628c9803ec20b64126330bff8458d0e11fd972d81",
        "pcc_capi_cext_release_hold": "bb7ceb952d7eb7b77aaafcee829e19cee2effa6d66ea69073083d058bc8e9802",
        "_cext_terminal_result": "76abe758e67d4c83d35293a2ed355bc9b9de7a152784d9117307c943509556ae",
    },
}


def translate(root=ROOT):
    root = Path(root)
    for file, hashes in FILES.items():
        tree = ast.parse((root / file).read_text())
        validate_bindings(tree, {n: ("function", n) for n in hashes})
        for n,wanted in hashes.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest() != wanted:
                raise ValueError("unsupported C-extension hold source: "+n)
    collector = ast.parse((root / "freestanding_gc_backend0_collector.py").read_text())
    for name, sig in (
        ("pcc_capi_cext_release_hold", "(c_ptr,), c_int64"),
        ("pcc_gc_backend0_direct_dispose_tag", "(c_int64,), c_int64"),
    ):
        expected = ast.parse(f'{name} = extern("{name}", {sig})').body[0]
        matches = [n for n in collector.body if isinstance(n,ast.Assign) and
                   any(isinstance(t,ast.Name) and t.id==name for t in n.targets)]
        if len(matches)!=1 or normalized(matches[0]) != normalized(expected):
            raise ValueError("changed counted-hold ABI: "+name)
    sweep = ast.parse((root / "freestanding_gc_sweep_slots.py").read_text())
    validate_bindings(sweep, {
        "PY_TYPE_CEXT_TAG_BASE": ("pcc.runtime.py.py_abi_constants","PY_TYPE_CEXT_TAG_BASE"),
        "abi_constant": ("pcc.unsafe","abi_constant"),
    })
    api = ast.parse((root / "py_capi_cext_runtime.py").read_text())
    validate_bindings(api, {n:("pcc.unsafe",n) for n in ("define_thread_local_ptr_null",
        "global_load_ptr","global_store_ptr","stack_alloc","store_ptr","store_i64","load_ptr","load_i64")})
    watch = "pcc_capi_cext_release_watch"
    defining = [n for n in api.body if ast.unparse(n)==f"define_thread_local_ptr_null('{watch}')"]
    if len(defining)!=1:
        raise ValueError("changed extension release watch storage")
    uses = set()
    for path in root.glob("*.py"):
        for f in ast.parse(path.read_text()).body:
            if isinstance(f,ast.FunctionDef) and any(isinstance(n,ast.Constant) and n.value==watch for n in ast.walk(f)):
                uses.add((path.name,f.name))
    if uses!={("py_capi_cext_runtime.py","_cext_terminal_result"),("py_capi_cext_runtime.py","pcc_capi_cext_release_hold")}:
        raise ValueError("unexpected extension release watch consumer")
    tail.translate(root)
    return '''"""Actual C-extension hold handoff and completion accounting.

The source shares one direct-disposal predicate: class/extension targets
give back every cleared counted edge. C-extension nodes do not enter the
forced-zero path. Each keeps the real original collector hold, remains
a counted object, and enters the ordinary survivor array. For a still
unreachable registry-proven extension, the same index gets a private
one-byte marker, allocated lazily and zero initialized. The marker is
not another object owner. Index bounds are checked by the source, and
original survivors plus dropped holds fit count+1.

After the full verdict and every borrowed table/world level have ended,
the source releases exactly one actual hold. The extension outcome watch
is a new TLS-private stack record, initialized to zero and restored to its
prior pointer. Only terminal result for the exact watched object writes
its status. 0: no matching terminal completion; 1: completed; 2:
resurrected. Only a marked entry with outcome 1 increases the collection
count. Matching is by identity while the terminal call owns its result,
not by reading the address after deallocation. No zero-count object is
published into a resumed world by this collector; any other legitimate
owners can keep the object alive. A raw C pointer, arbitrary foreign
misbehavior and allocator retirement failure are separate ABI/allocator
premises, not evidence of a physical free.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool, Fn


def marked_entries(items: list[Bool]) -> Nat:
    match items:
        case []:
            return 0
        case [mark,*rest]:
            return marked_entries(rest)+(1 if mark else 0)


def selected_entries(items: list[Bool]) -> Nat:
    match items:
        case []:
            return 0
        case [_,*rest]:
            return selected_entries(rest)+1


def count_outcome(mark: Bool,status: Nat) -> Nat:
    return 1 if mark and status==1 else 0


def completed(items: list[tuple[Bool,Nat]]) -> Nat:
    match items:
        case []:
            return 0
        case [(mark,status),*rest]:
            return completed(rest)+count_outcome(mark,status)


def marked_count(items: list[tuple[Bool,Nat]]) -> Nat:
    match items:
        case []:
            return 0
        case [(mark,_),*rest]:
            return marked_count(rest)+(1 if mark else 0)


def record_result(target: Nat,actual: Nat,old: Nat,result: Nat) -> Nat:
    return result if target==actual else old


def restore_watch(previous: Nat,current: Nat) -> Nat:
    return previous


def mark_at(old: Fn[Nat,Bool],index: Nat) -> Fn[Nat,Bool]:
    return lambda i: True if i==index else old(i)


def apply_markers(items: list[Bool],start: Nat,old: Fn[Nat,Bool]) -> Fn[Nat,Bool]:
    match items:
        case []:
            return old
        case [mark,*rest]:
            return apply_markers(rest,start+1,mark_at(old,start) if mark else old)


def empty_marks() -> Fn[Nat,Bool]:
    return lambda _:False
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
