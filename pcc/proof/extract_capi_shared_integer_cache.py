"""Bind shared integer cache publication and its counted-to-immortal cut."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_immortal_admission import translate as immortal_gate

ROOT=Path(extract.RUNTIME)
PINS={
    "py_capi_type_runtime.py":{
        "_shared_int_address":"b09aa221e0c0190d21e685779a57ed9bafb6cf69de907ac0a936af797b4ff30f",
        "pcc_capi_integer_to_value":"9b0ee6e1aca7313f3cc6dca5d0dcce36dd853f4f7f76919fdb79a6871bdf42fd",
        "pcc_capi_class_to_type":"d70c3970b85064bfb362f8db17150012601e42d88416ed2a240ee8e11898228c",
    },
    "py_int_core.py":{
        "py_bigint_room":"512c90847f1d13098d19302ac646d86ba449e0fc9a32f0808308976c22891457",
        "py_bigint_alloc":"126de4177cc234bad622adce553b1a2d994b9c03e179384bd44404b503a051fd",
        "_bigint_write_i64":"4cae113838710e195e4fc63fe3e8206ed642c999047f58cf45bf6f21c35e6968",
        "py_bigint_from_i64":"d9270e1fbff3616738972eee72788ee5f2ea734c45b4351f4b2ffa7eedb1d8fe",
        "_publish_heap_bigint":"221aca4ec64f879bfaf53b0bb3a81e54d774b30634e990ead895f0557eabddf8",
        "py_int_new_heap":"58fcc730ebf09705571f000891ff01470e81bda37fcf1d610d9d1980d030df25",
    },
    "py_obj.py":{"pcc_gc_immortalize":"883722fff051f7823d09f906a2c4ddf8b76a039576a31e959ae9b0942930615a"},
}

def translate(root=ROOT):
    root=Path(root)
    immortal_gate(root)
    for f,pins in PINS.items():
        tree=ast.parse((root/f).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,h in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=h:
                raise ValueError("unsupported shared integer source: "+n)
        if f=="py_capi_type_runtime.py":
            primitives=("atomic_cas_i64","atomic_load_i64","atomic_load_i32","ptr_to_int","int_to_ptr","global_addr","untag_int","tag_int")
            validate_bindings(tree,{n:("pcc.unsafe",n) for n in primitives})
            for n,args,ret in (("py_int_new_heap","(c_int64,)","c_ptr"),("py_decref","(c_ptr,)","c_void"),("pcc_gc_immortalize","(c_ptr,)","c_void")):
                expected=normalized(ast.parse(f'{n} = extern("{n}", {args}, {ret})').body[0])
                if sum(normalized(s)==expected for s in tree.body)!=1:
                    raise ValueError("unexpected shared integer ABI: "+n)
            expected=normalized(ast.parse('define_global_null_ptr_array("pcc_capi_shared_ints",1030)').body[0])
            if sum(normalized(s)==expected for s in tree.body)!=1:
                raise ValueError("unexpected shared integer table")
    references={}
    for f in root.glob("*.py"):
        n=sum(isinstance(x,ast.Constant) and x.value=="pcc_capi_shared_ints" for x in ast.walk(ast.parse(f.read_text())))
        if n:references[f.name]=n
    if references!={"py_capi_type_runtime.py":3}:
        raise ValueError("unaccounted shared integer table accesses")
    return '''"""Shared integer address CAS and completion.

A winning raw cache slot first owns one counted reference and is not
yet immortal. No caller returns its C address until it has set or seen
immortality. A losing allocation is still private, mortal and released
once. Its identity is distinct from the existing live cache object.
The source CAS is a strong acquire-release operation; initialization
visibility, successful registration, fresh object identity, and valid
caller ownership are the explicit admission conditions.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Data
from pcc.proof.prelude import Maybe,Nothing,Just

class Slot(Data):pass

@dataclass(frozen=True)
class Empty(Slot):pass

@dataclass(frozen=True)
class Occupied(Slot):
    obj:Nat
    permanent:Bool

class Attempt(Data):pass

@dataclass(frozen=True)
class Answer(Attempt):
    slot:Slot
    chosen:Nat
    transfer:Nat
    release:Nat

def publish(slot:Slot,candidate:Nat)->Attempt:
    match slot:
        case Empty():return Answer(Occupied(candidate,False),candidate,1,0)
        case Occupied(obj,permanent):return Answer(slot,obj,0,1)

def finish(slot:Slot)->Slot:
    match slot:
        case Empty():return slot
        case Occupied(obj,_):return Occupied(obj,True)

def returned(slot:Slot)->Maybe[Nat]:
    match slot:
        case Empty():return Nothing()
        case Occupied(obj,permanent):return Just(obj) if permanent else Nothing()

def cache_credit(slot:Slot)->Nat:
    match slot:
        case Empty():return 0
        case Occupied(_,_):return 1

def counted_credit(slot:Slot)->Nat:
    match slot:
        case Empty():return 0
        case Occupied(_,permanent):return 0 if permanent else 1
'''

if __name__=="__main__":
    sys.stdout.write(translate(Path(sys.argv[1])) if len(sys.argv)>1 else translate())
