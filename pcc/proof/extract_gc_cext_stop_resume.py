"""Bind stopped-only extension traversal to its preserved incremental cursors."""
import ast,hashlib,sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

SOURCE=Path(extract.RUNTIME)/"freestanding_gc_backend0_incremental.py"
PINS={
"_scan":"6b58cc6d3913e7b25cf60f557663b96ee395d3503d28e1cd49c27c3f25c6da1b",
"_scan_requires_stop":"ffe1528f4ad971a51b24c68f252ae2c6d632f5fe10d186b32eb6500a00e6127a",
"_subtract":"26291cce9adca97f884e50b86e7dacfdab5799ec465b7877c22012552a614579",
"_group":"365410e2c7d3db7af9ad831e2ce55e8c916b41568cf4752b42c3f0f5fc1c9e1c",
"_mark":"8b31707228289f2064a05731df15b6ec1b5de3f081efed8c5149a3fea00fd026",
"_advance":"32fec243db7498d6f38438d435ab5c462c50c386ad7e53c34b3f209a245cbbc0",
"_concurrent_batch":"977104aa55c4fd4a51cd7d471a40cdcb68b3db9e79b05dd6a1bf008545c6563b",
"_stop":"8706f888b12ab68399054a32c662f3c5238760cd5f6c704b356f24f7ed4b720a",
"_subtract_value":"f8d5ad2eb13b7dd85d92b7d7540fa18a9ec696959e39867a549e68d3ecc8fdcb",
"_mark_value":"183efb2fdedf5c83fe4814d694763cebe6c24dd0a26e9b7acca520c12f16c6e4",
"_group_value":"907d7edef9906bbbc0f3efaecb32285a8ac76305df0cef1c2898e5930b050285",
}
def translate(source=SOURCE):
    tree=ast.parse(Path(source).read_text())
    validate_bindings(tree,{n:("function",n) for n in PINS})
    for n,h in PINS.items():
        if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=h:
            raise ValueError("unsupported extension stop resume: "+n)
    for n,v in (("_SLOT_DONE",-1),("_SLOT_NEEDS_STOP",-2),("_PASS_NEEDS_STOP",2)):
        decl=[x for x in tree.body if isinstance(x,ast.AnnAssign) and ast.unparse(x.target)==n]
        if len(decl)!=1 or ast.literal_eval(decl[0].value)!=v:raise ValueError("unsupported sentinel")
    worker=function(tree,"pcc_gc_backend0_full_worker_main")
    if not any(isinstance(n,ast.If) and ast.unparse(n.test)=="outcome == 3"
        and [ast.unparse(x) for x in n.body]==["_stop(0)","waited = 0"] for n in ast.walk(worker)):
        raise ValueError("unsupported worker handoff")
    return '''"""Source-bound stable extension traversal handoff.
Concurrent scanning releases temporary ownership without consuming a slot.
The stopped turn retries the same identity and cursor; mark retains its gray
node. Only the stopped branch calls the extension visitor. The exact young
verdict still controls disposal. Mutator churn, aborts, opaque traversal
cost and rendezvous latency are separate parameters.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data,Nat

class ScanResult(Data):
    pass

@dataclass(frozen=True)
class NeedStop(ScanResult):
    pass

@dataclass(frozen=True)
class Done(ScanResult):
    pass

def extension_scan(concurrent: Bool,live: Bool) -> ScanResult:
    return NeedStop() if concurrent and live else Done()

def next_index(index:Nat,result:ScanResult)->Nat:
    match result:
        case NeedStop():
            return index
        case Done():
            return index+1

def next_ordinal(ordinal:Nat,result:ScanResult)->Nat:
    match result:
        case NeedStop():
            return ordinal
        case Done():
            return 0

def gray_after(gray:Nat,result:ScanResult)->Nat:
    match result:
        case NeedStop():
            return gray
        case Done():
            return 0

def stable_requests(extensions:Nat,phases:Nat)->Nat:
    return extensions*phases
'''
if __name__=="__main__":
    sys.stdout.write(translate())
