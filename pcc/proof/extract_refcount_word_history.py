"""Bind completed ordinary atomic retain/drop writes to their actual headers."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
HASHES={
    "py_incref":"2535c166a24d6df7ec18d36498a689a9aa0f26f2b647ef7b6bd2e130d30e2842",
    "py_decref":"51f7a205d81ec3ebca91800cead175b4bb50f75bc4cde0456036b5372c0f9e91",
}

def translate(root=ROOT):
    root=Path(root)
    tree=ast.parse((root/"py_obj.py").read_text())
    expected={name:("pcc.unsafe",name) for name in ("atomic_load_i64","atomic_rmw_i64","atomic_cas_i64")}
    expected.update({name:("function",name) for name in HASHES})
    expected["PYOBJECTHEADER_REFCOUNT_OFFSET"]=("pcc.runtime.py.py_abi_constants","PYOBJECTHEADER_REFCOUNT_OFFSET")
    validate_bindings(tree,expected)
    for name,wanted in HASHES.items():
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
            raise ValueError("unsupported ordinary count transition source: "+name)
    abi=ast.parse((root/"py_abi_constants.py").read_text())
    bindings=[s for s in abi.body if isinstance(s,ast.Assign) and any(
        isinstance(t,ast.Name) and t.id=="PYOBJECTHEADER_REFCOUNT_OFFSET" for t in s.targets)]
    if len(bindings)!=1 or ast.unparse(bindings[0])!="PYOBJECTHEADER_REFCOUNT_OFFSET = 0":
        raise ValueError("changed reference-count word offset")
    return '''"""Completed ordinary native atomic positive-count update projections.

The source retains by one relaxed atomic RMW and drops a nonterminal
count by successful release CAS (failed CAS retries). The old observed
value is the value at that write's linearization, not a stale earlier
load. Admission (ordinary, non-immortal, valid counted owner) and
nonwrapping signed 64-bit counts are premises; checked/terminal paths
and arbitrary callback effects are not projected as one write.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg,suc
from pcc.proof.prelude import monus
from pcc.proof.memory import Memory,At,Count,put

def retained_word(m:Memory,obj:Nat,old:Nat)->Memory:
    return put(m,At(obj,0),0,Count(nonneg(suc(old))))

def dropped_word(m:Memory,obj:Nat,old:Nat)->Memory:
    return put(m,At(obj,0),0,Count(nonneg(monus(old,1))))
'''

if __name__=="__main__":
    sys.stdout.write(translate())
