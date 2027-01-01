"""Bind raw writable instance-dict alias publication and scanner admission.

The address is returned only after sticky exposure is published under
the same container stripe that protects the scanner. The scanner reads
the flag *after* acquiring the stripe, returns it, drops its counted
hold and requests a stopped turn before any visit.
"""
import ast
import hashlib
from pathlib import Path
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={
    "py_class.py":{"_materialized_dict_slot":"50812e8d23257fcbe21614e986d1a3338ad2f96e4510e46e2bef73c457806229"},
    "py_capi_cext_runtime.py":{"_PyObject_GetDictPtr":"e8189c7961f438ad86357b44bcc54a9942f4ab3170a3203bedff6005dfb7b876"},
    "freestanding_gc_cycle_incremental.py":{"_scan":"f38e0d9422473dab7977aadec49e255e2a1537d730cb70501d1e26386b9393a4"},
}


def translate(root=ROOT):
    root=Path(root)
    for filename,pins in PINS.items():
        tree=ast.parse((root/filename).read_text())
        expected={name:("function",name) for name in pins}
        if filename!="py_capi_cext_runtime.py":
            expected["PY_FLAG_INSTANCE_DICT_EXPOSED"]=("pcc.runtime.py.py_abi_constants","PY_FLAG_INSTANCE_DICT_EXPOSED")
            for n in ("pcc_container_lock","pcc_container_unlock"):
                expected[n]=("other",n)
                want=normalized(ast.parse(f'{n} = extern("{n}", (c_ptr,), c_void)').body[0])
                if sum(normalized(s)==want for s in tree.body)!=1:
                    raise ValueError("changed container stripe binding: "+n)
        if filename=="py_capi_cext_runtime.py":
            n="pcc_class_materialized_dict_slot"
            expected[n]=("other",n)
            want=normalized(ast.parse(f'{n} = extern("{n}", (c_ptr,), c_ptr)').body[0])
            if sum(normalized(s)==want for s in tree.body)!=1:
                raise ValueError("changed raw dictionary slot binding")
        elif filename=="py_class.py":
            expected["atomic_rmw_i32"]=("pcc.unsafe","atomic_rmw_i32")
        else:
            expected["atomic_load_i32"]=("pcc.unsafe","atomic_load_i32")
        validate_bindings(tree,expected)
        for name,wanted in pins.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported dict alias source: "+name)
    tree=ast.parse((root/"py_abi_constants.py").read_text())
    for name,n in (("PY_FLAG_INSTANCE_DICT_EXPOSED",536870912),("PY_TYPE_INSTANCE",11),
                   ("PY_TYPE_USER_CLASS_START",104),("PY_TYPE_CEXT_TAG_BASE",65536)):
        want=normalized(ast.parse(f"{name} = {n}").body[0])
        if sum(normalized(s)==want for s in tree.body)!=1:
            raise ValueError("changed dict alias type or flag: "+name)
    return '''"""Admitted scan-stripe/alias events and post-lock route refinement.

The sticky flag is type-specific. An exposure publication cannot take
the stripe during the scanner visit. No raw address escapes before
publication. An admitted raw address is valid only while its owner is
live and respecting the C API thread attachment contract.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Nat,Data

class State(Data):pass

@dataclass(frozen=True)
class S(State):
    exposed:Bool
    escaped:Bool
    visiting:Bool

class Event(Data):pass

@dataclass(frozen=True)
class Publish(Event):pass

@dataclass(frozen=True)
class Escape(Event):pass

@dataclass(frozen=True)
class Scan(Event):pass

@dataclass(frozen=True)
class Finish(Event):pass

def step(s:State,event:Event)->State:
    match s:
        case S(p,a,v):
            match event:
                case Publish():return s if v else S(True,a,False)
                case Escape():return S(p,True,v) if p else s
                case Scan():return s if p else S(p,a,True)
                case Finish():return S(p,a,False)

def instance_tag(tag:Nat)->Bool:
    return tag==11 or (104<=tag and tag<65536)

def after_lock(old_route:Nat,tag:Nat,exposed:Bool)->Nat:
    return 5 if old_route==3 and instance_tag(tag) and exposed else old_route

def visits_alias(route:Nat)->Bool:
    return route==2 or route==3 or route==4

def stripe_alias(route:Nat)->Bool:
    return route==3 or route==5

def release_alias(route:Nat,held:Nat)->Nat:
    return 1 if (route==1 or route==2 or route==3 or route==5) and held==1 else 0

def requests_alias(route:Nat)->Bool:
    return route==1 or route==5
'''

if __name__=="__main__":sys.stdout.write(translate())
