"""Actual selected survivor-array allocation between clear and free loops."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PIN='8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8'


def translate(root=ROOT):
    tree=ast.parse((Path(root)/'freestanding_gc_cycle_collector.py').read_text())
    validate_bindings(tree,{'_collect':('function','_collect'),
        **{n:('pcc.unsafe',n) for n in ('malloc','ptr_is_null','stack_alloc','store_ptr','null')}})
    body=function(tree,'_collect')
    allocated=normalized(ast.parse('survivors = malloc((count + 1) * 8)').body[0])
    fail=normalized(ast.parse('if ptr_is_null(survivors) != 0:\n    pcc_platform_abort()').body[0])
    stack=normalized(ast.parse('cext_pending = stack_alloc(8)').body[0])
    zero=normalized(ast.parse('store_ptr(cext_pending, 0, null())').body[0])
    found=[i for i,n in enumerate(body.body) if normalized(n)==allocated]
    if len(found)!=1:
        raise ValueError('changed survivor array size/allocation')
    i=found[0]
    if [normalized(n) for n in body.body[i+1:i+4]]!=[fail,stack,zero]:
        raise ValueError('changed survivor allocation failure/marker setup')
    if hashlib.sha256(normalized(body).encode()).hexdigest()!=PIN:
        raise ValueError('changed collector clear/allocation/free caller')
    abort=normalized(ast.parse('pcc_platform_abort = extern("pcc_platform_abort", (), c_void)').body[0])
    if sum(normalized(n)==abort for n in tree.body)!=1:
        raise ValueError('changed allocation fail-stop ABI')
    return SOURCE


SOURCE='''"""Actual selected successful allocation after clear and before free.

The source requests (count + 1) * 8 bytes; NULL fail-stops. Actual
allocation happens after all stopped referent-clears, including their
possible deferred FIFO allocations. The returned pointer is the new
allocation identity, not a presumed preexisting Ready array. The signed
size bound, successful allocation admission, and heap/registry separation
are explicit. The subsequent stack marker word is a separate operation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.memory import World,Memory,Out,Ptr,malloc


def allocate_survivors(w:World,m:Memory,count:Nat)->Out[Ptr]:
    return malloc(w,m,nonneg((count+1)*8))
'''


if __name__=='__main__':print(translate(),end='')
