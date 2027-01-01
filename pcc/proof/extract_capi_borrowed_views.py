"""Bind the new caller-owned buffer and weak-reference output cuts."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=Path(extract.RUNTIME)
PINS={
    ("py_capi_buffer_runtime.py","PyMemoryView_FromBuffer"):"ad034e9709485a3b06b37daf9bcbea8a016436cf1725e0142a66810758ec0a55",
    ("py_capi_buffer_runtime.py","_view_of_record"):"e337772426b277e1a8167e5b9c5d3b90fe9a5376bad0c565ae4427bb3e6ce39f",
    ("py_capi_buffer_runtime.py","_adopt_internal_view_lease"):"7ed371220bd91f54e9f45e365f8ed929556103ca6045ef4f55b47cff181c3eee",
    ("py_capi_buffer_runtime.py","_is_view"):"7b08816fe283b8e09b9bd694aa6a8e0ec98862cb117aa47fca8e5aeb90fcd6cc",
    ("py_capi_misc_runtime.py","PyBuffer_Release"):"b82ff7852a35740630902d57197e41f1672fb9b71795aef9165ba4fd76ac3713",
    ("py_weakref_type.py","_referent_new"):"970896b3b8f1afe7dd5067643c2d23baec1c58c4da62987c80d3c7a2a1e91b6c",
    ("py_weakref_type.py","PyWeakref_GetRef"):"3d19f69bcb6c93d9045d2c9f1ae5ec62015fa2cec48138768fbc1c08abf1ee09",
    ("py_weakref_type.py","PyWeakref_GetObject"):"c30f5e01ede17f00f50b8cc6da0e785b28e1051fb307d0b92242b12c0c3459d7",
}


def translate(root=ROOT):
    root=Path(root)
    for (file,name),wanted in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name)})
        if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
            raise ValueError("unsupported caller-owned C API source: "+name)
    return '''"""Source ownership cuts for caller-owned Py_buffer and GetRef.

The private copied record starts with neither exporter credit nor
internal lease. The base stores the record's empty exporter word; null
owner causes lease adoption and PyBuffer_Release to return. The caller
keeps the memory and its lease. A successful GetRef publishes its
already promoted counted reference; error/expired leave output null.
The legacy borrowed result requires a caller lifetime, not that credit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,nonneg,Data
from pcc.proof.prelude import Maybe,Just,Nothing
from pcc.proof.memory import Memory,At,Link,Null,put
from dataclasses import dataclass

def caller_record(m:Memory,b:Nat)->Memory:
    return put(put(m,At(b,8),0,Link(Null())),At(b,72),0,Link(Null()))

def caller_base(m:Memory,b:Nat)->Memory:
    return put(m,At(b,16),0,Link(Null()))

class Promotion(Data):pass

@dataclass(frozen=True)
class Error(Promotion):pass

@dataclass(frozen=True)
class Expired(Promotion):pass

@dataclass(frozen=True)
class Promoted(Promotion):
    value:Nat

def status(p:Promotion)->Int:
    match p:
        case Error():return nonneg(0)-nonneg(1)
        case Expired():return nonneg(0)
        case Promoted(_):return nonneg(1)

def output(p:Promotion)->Maybe[Nat]:
    match p:
        case Promoted(v):return Just(v)
        case _:return Nothing()
'''


if __name__=="__main__":
    sys.stdout.write(translate())
