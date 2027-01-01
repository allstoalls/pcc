"""Bind an owned-slot clear to the selected checked terminal FIFO route.""" 
from pathlib import Path
import ast
import hashlib
from pcc.proof import extract
from pcc.proof import extract_deferred_drop_scope as deferred
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
FILES={
    "freestanding_gc_sweep_slots.py":{
        "pcc_gc_cycle_clear_slot":"236d6d7346065a18417de128a3b6c9ec7cfaafb8f83d5fd745d642c2369c8f81",
        "pcc_gc_cycle_direct_dispose_tag":"2954fc9e5b7c3a5f721d107177a8714acf0e69c66b8e3bc4752a278650c02898",
    },
    "py_obj.py":{
        "py_decref":"51f7a205d81ec3ebca91800cead175b4bb50f75bc4cde0456036b5372c0f9e91",
        "_py_decref_checked_tail":"6afe39b6c654ad9c1891595678130e5b2456ad0836165293a45e7ba0980ec700",
        "_defer_collector_last_owner":"3a99d813b4f29d09e2704507513c276173dd284e6ee78f0a730b343aac3175e0",
    },
}


def translate(root=ROOT):
    root=Path(root)
    for filename,expected in FILES.items():
        tree=ast.parse((root/filename).read_text())
        validate_bindings(tree,{name:("function",name) for name in expected})
        for name,wanted in expected.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported deferred clear route: "+name)
    slots=ast.parse((root/"freestanding_gc_sweep_slots.py").read_text())
    decl=ast.parse('py_decref = extern("py_decref", (c_ptr,), c_void)').body[0]
    if sum(normalized(node)==normalized(decl) for node in slots.body)!=1:
        raise ValueError("changed owned-slot debit ABI")
    deferred.translate(root)
    return '"""Selected actual owned-slot clear and deferred last-owner branch.\n\nPremises: role=1, a valid managed target, no direct disposal bypass,\ncounts_alone false, actual last count=1, accepted checked terminal gate,\nstopped world and private scope open, successful raw allocation. This\nbranch does not cover the quiet single-thread leaf fast path.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Nat\nfrom pcc.proof.prelude import Unit\nfrom pcc.proof.memory import World,Memory,Out,At,Null,Link,bind,load_ptr,store\nfrom pcc.proof.deferred_queue_words_source import append_record\n\n\ndef clear_then_enqueue(w:World,m:Memory,b:Nat,o:Nat,pending:Nat)->Out[Unit]:\n    # Source branch specialization: role is owned, the original word names\n    # a managed object, the direct-dispose bypass is false, and the checked\n    # stopped last-drop gate succeeds. The old pointer is loaded before\n    # the slot is cleared, exactly as pcc_gc_cycle_clear_slot does.\n    return bind(load_ptr(m,At(b,o),0),lambda image:lambda old:\n        bind(store(image,At(b,o),0,Link(Null())),lambda cleared:lambda _:\n            append_record(w,cleared,At(pending,0),old)))\n\n\n'
