"""Bind tag-zero weakref admission to the actual type-object registry check.

A valid non-null live target is a premise. The singleton None and tagged
immediates are refused, even though tag zero is also the type-token
header. This projection does not decide liveness after registration or
prove arbitrary C extension reference storage.
"""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={
    "py_weakref.py":{
        "_weakref_target_refused":"f149630700f7bd1517a48b473b7ac286a487f8ab4f31c11b30127e99bdca4686",
        "_incref_unless_dying":"3e01c5acfe1c7767c1db6ab9fdc1d3b3da3819b325cf37f07d2f7565596c7cb0",
    },
    "py_capi_type_runtime.py":{
        "_is_type_object":"e97d123b7a35bc2b36d4dec32bfcc7d46d3fc57d157892d0fa6ffbc79edee6d5",
        "pcc_capi_is_type_object_value":"8c18241ef25d80cb411c4bfe31371e96dfe9bddfc4abfd68df04453a259aa9d6",
    },
}


def translate(root=ROOT):
    root=Path(root)
    for filename,pins in PINS.items():
        tree=ast.parse((root/filename).read_text())
        expected={n:("function",n) for n in pins}
        if filename=="py_weakref.py":
            n="pcc_capi_is_type_object_value"
            expected[n]=("other",n)
            want=normalized(ast.parse(f'{n} = extern("{n}", (c_ptr,), c_int64)').body[0])
            if sum(normalized(s)==want for s in tree.body)!=1:
                raise ValueError("changed type registry query")
            expected.update({x:("pcc.unsafe",x) for x in ("load_i32","global_load_ptr","ptr_eq","is_tagged_int","atomic_cas_i64","atomic_load_i64")})
        validate_bindings(tree,expected)
        for name,wanted in pins.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported type weakref admission source: "+name)
    tree=ast.parse((root/"py_abi_constants.py").read_text())
    for name,value in (("PY_TYPE_NONE",0),("PY_FLAG_IMMORTAL",1)):
        wanted=normalized(ast.parse(f"{name} = {value}").body[0])
        if sum(normalized(s)==wanted for s in tree.body)!=1:
            raise ValueError("changed type or immortal flag: "+name)
    return '''"""Source-bound tag-zero weakref acceptance for live type objects."""
from __future__ import annotations
from pcc.proof.runtime import Bool


def is_type(null:Bool,tagged:Bool,static:Bool,compiled:Bool,registered:Bool)->Bool:
    return not (null or tagged) and (static or compiled or registered)


def admits_zero_tag(tagged:Bool,none:Bool,static:Bool,compiled:Bool,registered:Bool)->Bool:
    return not tagged and not none and is_type(False,tagged,static,compiled,registered)
'''
if __name__=="__main__":sys.stdout.write(translate())
