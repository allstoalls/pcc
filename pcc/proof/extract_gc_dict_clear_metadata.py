"""Pin the actual dictionary metadata reset branch and its caller."""
import ast
import hashlib
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof import extract_gc_list_tuple_clear_metadata

ROOT=Path(extract.RUNTIME)


def translate(root=ROOT):
    root=Path(root)
    extract_gc_list_tuple_clear_metadata.translate(root)
    module=ast.parse((root/'freestanding_gc_sweep_slots.py').read_text())
    validate_bindings(module,{'PY_TYPE_DICT':('pcc.runtime.py.py_abi_constants','PY_TYPE_DICT'),
        **{n:('pcc.unsafe',n) for n in ('load_i64','load_ptr','store_i64','ptr_is_null')}})
    body=function(module,'pcc_gc_clear_container_metadata').body
    if hashlib.sha256(normalized(body[1]).encode()).hexdigest()!=FINGERPRINT:
        raise ValueError('changed actual dictionary metadata branch')
    constant=normalized(ast.parse('_DICT_NO_TABLES = 1').body[0])
    if sum(normalized(node)==constant for node in module.body)!=1:
        raise ValueError('changed no-tables sentinel')
    constants=ast.parse((root/'py_abi_constants.py').read_text())
    if sum(normalized(node)==normalized(ast.parse('PY_TYPE_DICT = 6').body[0]) for node in constants.body)!=1:
        raise ValueError('changed dict metadata tag')
    return SOURCE


FINGERPRINT='532be5f9bd1a7a1f48c7a4c2233f129ec69dba48de324431c2422b8ce7c97541'

SOURCE='"""Actual dictionary metadata reset, after a handled clear visit.\n\nOffsets use allocation identity plus displacement: entries can point\ninside the same backing as indices. The natural loop lengths are the\nnonnegative parts of the actual signed used/capacity loads. The selected\nbacking route here is canonical At, not NULL or a tagged value.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Nat,Int,nonneg,negsuc\nfrom pcc.proof.prelude import Unit,Tt\nfrom pcc.proof.memory import Memory,Ptr,At,Count,Out,Done,Fault,store,bind,is_null,load_ptr,load_i64\nfrom pcc.proof.integer import pos\n\n\ndef reset_counts(m:Memory,b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int)->Out[Unit]:\n    match n:\n        case 0:return Done(m,Tt())\n        case _:\n            return bind(store(m,At(b,0),start+i*stride,Count(value)),lambda mid:lambda _:reset_counts(mid,b,start,stride,i+1,n-1,value))\n\n\ndef dict_reset_entries(m:Memory,obj:Nat,e:Ptr)->Out[Unit]:\n    match e:\n        case At(b,start):\n            return bind(load_i64(m,At(obj,0),48),lambda now:lambda used:reset_counts(now,b,start,24,0,pos(used),nonneg(0)))\n        case _:\n            return Done(m,Tt()) if is_null(e) else Fault()\n\n\ndef dict_reset_indices(m:Memory,obj:Nat,e:Ptr)->Out[Unit]:\n    match e:\n        case At(b,start):\n            return bind(load_i64(m,At(obj,0),24),lambda now:lambda capacity:reset_counts(now,b,start,8,0,pos(capacity),negsuc(0)))\n        case _:\n            return Done(m,Tt()) if is_null(e) else Fault()\n\n\ndef dict_reset_lengths(m:Memory,obj:Nat)->Out[Unit]:\n    return bind(store(m,At(obj,0),16,Count(nonneg(0))),lambda mid:lambda _:store(mid,At(obj,0),48,Count(nonneg(0))))\n\n\ndef dict_after_entries(m:Memory,obj:Nat)->Out[Unit]:\n    return bind(load_ptr(m,At(obj,0),32),lambda now:lambda indices:\n        bind(dict_reset_indices(now,obj,indices),lambda mid:lambda _:dict_reset_lengths(mid,obj)))\n\n\ndef dict_clear_metadata(m:Memory,obj:Nat)->Out[Unit]:\n    return bind(load_i64(m,At(obj,0),24),lambda now:lambda capacity:\n        Done(now,Tt()) if capacity==nonneg(1) else\n        bind(load_ptr(now,At(obj,0),40),lambda mid:lambda entries:\n            bind(dict_reset_entries(mid,obj,entries),lambda after:lambda _:dict_after_entries(after,obj))))\n'

if __name__=='__main__':print(translate(),end='')
