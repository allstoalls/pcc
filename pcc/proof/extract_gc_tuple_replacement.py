"""Source-bound counted-owner projection for a private GC0 tuple store."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract_gc_private_scan
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=extract_gc_private_scan.ROOT
PINS={
    'py_capi_core_runtime.py': {'pcc_capi_refcnt': '1414caf9f5031e872e8a22888bff0baa7014da18abcd9b150861b8188d675e45'},
    'py_capi_collections_runtime.py': {'_is_exact_type': 'fca65c1e757e63c789f0e9266bafd5593ac4f737f9ac8c5052fca995d5bea995'},
    'py_capi_type_runtime.py': {'pcc_capi_type_to_value': 'd189bd00e6743f61c2a072af7fbf9ba4df0306bfecd7ba50b69b117868e5b75c'},
}


def translate(root=ROOT):
    root=Path(root)
    extract_gc_private_scan.translate(root)
    for file,pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in pins})
        for name,wanted in pins.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported tuple replacement source: "+name)
    return '''"""Actual GC0 tuple replacement event projection.

Assumes initialized backend0, a private live tuple and an ordinary
counted value that maps to itself at the C-API adapter. The replaced slot
may be empty, alias the incoming owner, or own another ordinary value.
Retaining new precedes publication, tracking precedes the displaced
owner's release, and the caller is consumed once; rejected calls consume
the supplied owner without a slot write. Tagged/NULL/immortal counts are
not modeled as ordinary owners. This projection does not establish the
full C extension lifetime or concurrent publication protocol.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Data,suc
from pcc.proof.prelude import monus,And,Both


def publish_new(count:Nat)->Nat:
    return suc(count)

def retire_old(count:Nat,occupied:Bool)->Nat:
    return monus(count,1) if occupied else count

def steal_caller(count:Nat)->Nat:
    return monus(count,1)

def replace_distinct(old:Nat,new:Nat)->And[Nat,Nat]:
    return Both(retire_old(old,True),steal_caller(publish_new(new)))

def replace_alias(count:Nat)->Nat:
    return steal_caller(retire_old(publish_new(count),True))

def fill_empty(new:Nat)->Nat:
    return steal_caller(retire_old(publish_new(new),False))

def reject(old:Nat,new:Nat)->And[Nat,Nat]:
    return Both(old,steal_caller(new))
'''


if __name__=="__main__":
    sys.stdout.write(translate())
