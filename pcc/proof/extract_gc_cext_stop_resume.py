"""Bind stopped-only extension traversal to its preserved incremental cursors."""
import ast,hashlib,sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

SOURCE=Path(extract.RUNTIME)/"freestanding_gc_cycle_incremental.py"
PINS={
"_scan":"5cb39f74410fa69270a055aa8611f26d710dcbb0c930318dc62ae3851ac4fcc9",
"_scan_requires_stop":"4b99c3e4babbfe38f610d5f75577a08a3135be13de1a934384092938dba5857c",
"_subtract":"cc280dde1ddb4f6c656cec693972113e184886c7688ec64e2d814c12273537af",
"_group":"bb81ec4335dca018509b886c92cf3cb6442ea6cba46c550590b79eba0373dce4",
"_mark":"0a1320775daf947ccfcea37f1b3f0edc64414f18c5f7b59e584ea82a1caf35a5",
"_advance":"350d4fc3c6efddf2d9553b2a20ac883fecce40764be27bf98235ec69b025c52f",
"_concurrent_batch":"b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2",
"_stop":"c4f79411f619abf9a4bb981ec7948c9d967d1faa238df7de3a764ced104cb991",
"_subtract_value":"b69491b12869a2e168e96afdb047dbef5e240346038500a3db3c82ba269dd157",
"_mark_value":"466d0029decca3a56089876c5efb63c282224528a415c82b882a990e34a1e651",
"_group_value":"f5d3e0c098f6202ea3602b26c8fcbb656e3910bcea7d0d022c1877f62fe2dfee",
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
    worker=function(tree,"pcc_gc_cycle_full_worker_main")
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
