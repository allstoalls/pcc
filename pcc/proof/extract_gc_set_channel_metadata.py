"""Pin actual set and virtual-channel metadata reset branches and caller."""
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
    validate_bindings(module,{
        **{n:('pcc.runtime.py.py_abi_constants',n) for n in ('PY_TYPE_SET','PY_TYPE_VTHREAD_CHANNEL')},
        **{n:('pcc.unsafe',n) for n in ('load_i64','load_ptr','store_i64','store_ptr','ptr_is_null','null')}})
    body=function(module,'pcc_gc_clear_container_metadata').body
    for i,pin in PINS.items():
        if hashlib.sha256(normalized(body[i]).encode()).hexdigest()!=pin:
            raise ValueError('changed set/channel metadata branch')
    constants=ast.parse((root/'py_abi_constants.py').read_text())
    for name,value in (('PY_TYPE_SET',8),('PY_TYPE_VTHREAD_CHANNEL',31)):
        if sum(normalized(s)==normalized(ast.parse(f'{name} = {value}').body[0]) for s in constants.body)!=1:
            raise ValueError('changed set/channel metadata tag')
    return SOURCE


PINS={2: '5369ee633a475a968478d4a7d16983598796829655a443bbab06d7fa0830a3b4', 3: '3adcaa633dcbe14f9a6c1bff143f84d42df78fdb9959bed9ef3ad622449fdffc'}

SOURCE='"""Selected actual set and virtual-channel post-visit metadata resets.\n\nThe set\'s mapped entries are canonical allocation/offset pointers. Its\nloop writes NULL to the key then zero to the hash at each capacity\nposition, including absent and dummy keys. The channel branch changes\nonly numeric metadata; it does not change capacity or an owning slot.\nThe actual signed loop count is interpreted as its nonnegative part,\nwith physical fitting source arithmetic an admission.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Nat,Int,nonneg\nfrom pcc.proof.prelude import Unit,Tt\nfrom pcc.proof.memory import Memory,Ptr,At,Null,Link,Count,Out,Done,Fault,store,bind,is_null,load_ptr,load_i64\nfrom pcc.proof.integer import pos\n\n\ndef set_reset_rows(m:Memory,b:Nat,start:Nat,i:Nat,n:Nat)->Out[Unit]:\n    match n:\n        case 0:return Done(m,Tt())\n        case _:\n            return bind(store(m,At(b,0),start+i*16+8,Link(Null())),lambda one:lambda _:\n                bind(store(one,At(b,0),start+i*16,Count(nonneg(0))),lambda two:lambda _:\n                    set_reset_rows(two,b,start,i+1,n-1)))\n\n\ndef set_reset_entries(m:Memory,obj:Nat,entries:Ptr)->Out[Unit]:\n    match entries:\n        case At(b,start):\n            return bind(load_i64(m,At(obj,0),24),lambda now:lambda capacity:set_reset_rows(now,b,start,0,pos(capacity)))\n        case _:\n            return Done(m,Tt()) if is_null(entries) else Fault()\n\n\ndef set_reset_lengths(m:Memory,obj:Nat)->Out[Unit]:\n    return bind(store(m,At(obj,0),16,Count(nonneg(0))),lambda one:lambda _:\n        store(one,At(obj,0),32,Count(nonneg(0))))\n\n\ndef set_clear_metadata(m:Memory,obj:Nat)->Out[Unit]:\n    return bind(load_ptr(m,At(obj,0),40),lambda now:lambda entries:\n        bind(set_reset_entries(now,obj,entries),lambda one:lambda _:set_reset_lengths(one,obj)))\n\n\ndef core_metadata(m:Memory,obj:Nat)->Out[Unit]:\n    return bind(store(m,At(obj,0),32,Count(nonneg(0))),lambda first:lambda _:\n        bind(store(first,At(obj,0),40,Count(nonneg(0))),lambda second:lambda _:\n            store(second,At(obj,0),48,Count(nonneg(0)))))\n\n\ndef endpoint_metadata(m:Memory,obj:Nat)->Out[Unit]:\n    return store(m,At(obj,0),32,Count(nonneg(1)))\n\n\ndef channel_clear_metadata(m:Memory,obj:Nat)->Out[Unit]:\n    return bind(load_i64(m,At(obj,0),16),lambda now:lambda kind:\n        core_metadata(now,obj) if kind==nonneg(0) else\n        endpoint_metadata(now,obj) if kind==nonneg(1) or kind==nonneg(2) else Done(now,Tt()))\n'

if __name__=='__main__':print(translate(),end='')
