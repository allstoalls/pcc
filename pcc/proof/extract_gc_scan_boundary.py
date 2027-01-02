"""Bind the full-cycle entry, lifetime hold, stripe and visitor dispatch."""
import ast
import hashlib
import re
import sys
from pathlib import Path

from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_gc_cext_stop_resume import translate as resume
from pcc.proof.extract_graph_lease import translate as graph_lease
from pcc.proof.extract_collection_overlap import translate as overlap
from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS

ROOT = Path(extract.RUNTIME)
PINS = {
    "freestanding_gc_cycle_incremental.py": {
        "_scan": "f38e0d9422473dab7977aadec49e255e2a1537d730cb70501d1e26386b9393a4",
        "_hold": "8b10767435d65b07d06988209fd92af542a7edb7d5162e1fa55f86b27809df8f",
        "_release": "c3f577513dc14e7decc6ff96ab4739ea857361c513d763b4c80def1968e6fa75",
        "_stop": "c4f79411f619abf9a4bb981ec7948c9d967d1faa238df7de3a764ced104cb991",
        "_concurrent_batch": "b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2",
        "_advance": "350d4fc3c6efddf2d9553b2a20ac883fecce40764be27bf98235ec69b025c52f",
        "_scan_requires_stop": "4b99c3e4babbfe38f610d5f75577a08a3135be13de1a934384092938dba5857c",
        "_worker_start": "4471ecac0196676b235f295b76ce1546685a3ad97b0d1454b17909673c1ff6f0",
    },
    "freestanding_thread_kernel_pthread.py": {
        "pcc_container_lock": "fe1228c968f9aafb734b925dae150af92561be81b263f97e71b7037f2e7d80f3",
        "pcc_container_unlock": "f8409ebb2cd0445c3da1689544d9716a4b7681e780a6afcfc09aeeabb3e92c86",
    },
    "freestanding_runtime_high_substrate.py": {
        "pcc_py_gc_minor_graph_lock": "e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8",
        "pcc_py_gc_minor_graph_unlock": "7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16",
    },
    "freestanding_gc_object_slots.py": {
        "_has_no_pointer_slots": "3d3f8b4f7190daf3e0aa656de04aabe21a4f7a18bcaed649e7f1898776cea7ca",
        "pcc_gc_visit_object_slots_slice": "deafba0b66a9e880bb11c7b09f512830d5de8f1bee6f3d5479736b7b0fb221b5",
    },
    "py_capi_type_runtime.py": {
        "pcc_capi_is_cext_type_tag": "72729bbc8a38a38e34081b8b45a5c1f59b09228ed257a13e81d157fd2d7dfe7b",
    },
    "freestanding_gc_described_layout.py": {
        "pcc_gc_described_visit_slots_slice": "81eb124efc3f46b942cdfa55cd06e6dc96e0185ad75c181a989a4346713c5751",
        "_visit_counted_slots": "72347b62f9db5ed82c10095369f8d3e89117264fcaa823bb4bacf9672ecb96a1",
    },
}

# Exhaustive named ABI roster. 100 and 104/65536 are range markers, not
# evidence that every tag in the respective ranges is a live allocated type.
ROSTER = dict(zip(
    ("none bool int float str list dict tuple set func class instance exc file iter gen "
     "complex bytes bytearray memoryview coroutine weakref thread_lock thread_rlock "
     "thread_event thread_condition thread_semaphore thread task continuation virtual_thread "
     "vthread_channel cpy_handle ellipsis notimplemented described_layout managed_buffer").split(),
    range(37),
))
ROSTER.update(user=100, property=101, classmethod=102, staticmethod=103,
              user_class_start=104, valuebox=200, cext_tag_base=65536)


def translate(root=ROOT):
    root = Path(root)
    trees = {}
    for file, pins in PINS.items():
        tree = ast.parse((root / file).read_text())
        validate_bindings(tree, {name: ("function", name) for name in pins})
        for name, wanted in pins.items():
            if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != wanted:
                raise ValueError("unsupported scan boundary: " + name)
        trees[file] = tree
    source_tags = {}
    for node in ast.parse((root / "py_abi_constants.py").read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name.startswith("PY_TYPE_"):
                source_tags[name[8:].lower()] = ast.literal_eval(node.value)
    header = (root.parent / "include" / "py_runtime.h").read_text()
    header_tags = {name.lower(): int(value, 0) for name, value in
                   re.findall(r"\bPY_TYPE_([A-Z_]+)\s*=\s*(0x[0-9a-fA-F]+|\d+)\b", header)}
    generated = {key[len("object.type."):]: value for key, value in ABI_CONSTANTS.items()
                 if key.startswith("object.type.")}
    if source_tags != ROSTER or generated != ROSTER or header_tags != ROSTER:
        raise ValueError("unaccounted runtime type roster")
    if ABI_CONSTANTS["object.list.generator_frame_flag"] != 4194304:
        raise ValueError("unexpected private-frame flag")
    resume(root / "freestanding_gc_cycle_incremental.py")
    graph_lease(root)
    overlap(root)
    cycle = trees["freestanding_gc_cycle_incremental.py"]
    for callee, expected in {
        "_scan": {"_subtract", "_mark", "_group"},
        "_advance": {"_stop", "_concurrent_batch"},
        "_concurrent_batch": {"pcc_gc_cycle_full_worker_main"},
        "_stop": {"pcc_gc_cycle_full_worker_main", "pcc_gc_cycle_full_begin", "pcc_gc_cycle_full_step"},
    }.items():
        actual = {node.name for node in cycle.body if isinstance(node, ast.FunctionDef)
                  and any(isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                          and call.func.id == callee for call in ast.walk(node))}
        if actual != expected:
            raise ValueError("unaccounted direct scan entry: " + callee)
    # Derive the actual finite stripe predicate from the guarded lock call.
    scan = function(trees["freestanding_gc_cycle_incremental.py"], "_scan")
    stripe = next(node.test for node in ast.walk(scan)
                  if isinstance(node, ast.If) and any(
                      ast.unparse(stmt) == "pcc_container_lock(obj)" for stmt in node.body))
    def part(expr):
        if not isinstance(expr, ast.Compare) or len(expr.ops) != 1 or ast.unparse(expr.left) != "tag":
            raise ValueError("unsupported stripe guard")
        name = expr.comparators[0]
        if not isinstance(name, ast.Call) or ast.unparse(name.func) != "abi_constant":
            raise ValueError("unsupported stripe guard")
        op = {ast.Eq: "==", ast.GtE: ">="}[type(expr.ops[0])]
        return f"tag {op} {ABI_CONSTANTS[name.args[0].value]}"
    if not isinstance(stripe, ast.BoolOp) or not isinstance(stripe.op, ast.Or):
        raise ValueError("unsupported stripe guard")
    condition = " or ".join(part(expr) for expr in stripe.values)
    return '''"""Source-bound incremental scan protocol, not a proof of all writers.

Route 0: no visit; 1: request the stopped turn; 2: graph-locked visit;
3: graph and object stripe; 4: stopped visit. A live hold is 1 (counted)
or 2 (immortal). Callers have acquired the real graph/world lease and
excluded a materialized exact collection; the stipulated held value is
the result of the actual shard-locked admission. Unknown/malformed
objects are not proved valid by the route; this is a control projection. The route below is the pre-alias
admission; a raw writable instance dict has an additional post-stripe
admission in gc_instance_dict_alias_source.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat
from pcc.proof.prelude import List, Cons, Nil, monus
from pcc.proof.gc_private_scan_source import requires_stop

def stripe(tag: Nat) -> Bool:
    return ''' + condition + '''

def route(tag: Nat, frame: Bool, cext: Bool, concurrent: Bool,
          present: Bool, held: Nat) -> Nat:
    if not present:
        return 0
    if not concurrent:
        return 4
    if held == 0:
        return 0
    if requires_stop(tag,frame,cext):
        return 1
    return 3 if stripe(tag) else 2

def visits(r: Nat) -> Bool:
    return r == 2 or r == 3 or r == 4

def takes_stripe(r: Nat) -> Bool:
    return r == 3

def releases(r: Nat, held: Nat) -> Nat:
    # The stopped and null paths never acquire a concurrent reference.
    return 1 if (r == 1 or r == 2 or r == 3) and held == 1 else 0

def opaque_fallback(r: Nat, handled: Bool) -> Bool:
    return r == 4 and not handled

def stripe_enter(word: Nat) -> Nat:
    return word + 9007199254740992 + 1

def stripe_exit(word: Nat) -> Nat:
    return monus(monus(word,9007199254740992),1)

def routes(tags: List[Nat], frame: Bool, cext: Bool, expected: Nat) -> Bool:
    match tags:
        case Nil():
            return True
        case Cons(tag, rest):
            return route(tag,frame,cext,True,True,1) == expected and routes(rest,frame,cext,expected)
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
