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
    "freestanding_gc_cycle_collector.py": {
        "_collect": "8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8",
        "_settle_value_only_clear": "277f448f9c22c9a936891ae7696a349c0075af234418aeaa6ea4c0b95c15da8e",
        "_mark_cext_survivor": "14d79ea6c5da8f86fbcef31f2a63b48170628fe78a701181754738009be953cd",
        "_release_survivor": "8947a08fc70f16b1535c364a7c43041527a3aadac93f2f12c53e143aca79dc97",
    },
    "freestanding_gc_sweep_slots.py": {
        "pcc_gc_cycle_direct_dispose_tag": "2954fc9e5b7c3a5f721d107177a8714acf0e69c66b8e3bc4752a278650c02898",
        "pcc_gc_cycle_clear_slot": "236d6d7346065a18417de128a3b6c9ec7cfaafb8f83d5fd745d642c2369c8f81",
    },
    "py_capi_cext_runtime.py": {
        # A deallocator may keep the body or queue the object. A queued object
        # leaves the watch at 0, so its hold is not counted as completed here.
        "pcc_capi_dealloc_cext_object": "80a9e1e9d5fcf9f96caa85d1b97eec5ab92c037d7f73e63b9adf586b072423cf",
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
    collector = ast.parse((root / "freestanding_gc_cycle_collector.py").read_text())
    for name, sig in (
        ("pcc_capi_cext_release_hold", "(c_ptr,), c_int64"),
        ("pcc_gc_cycle_direct_dispose_tag", "(c_int64,), c_int64"),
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

The source shares one direct-disposal predicate: class/Thread/extension targets
give back every cleared counted edge. C-extension nodes do not enter the
forced-zero path. Each keeps the real original collector hold, remains
a counted object, and enters the ordinary survivor array. For a still
unreachable registry-proven extension, the same index gets a private
one-byte marker, allocated lazily and zero initialized. A selected Thread
uses the same marker and its separate typed release watch; the following
extension-specific watch projection applies only to the C-extension arm. The marker is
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
