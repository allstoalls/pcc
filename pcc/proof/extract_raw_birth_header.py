"""Bind the successful fresh ordinary raw allocation header publication."""
import ast
import sys
from pathlib import Path
from pcc.proof import extract, extract_raw_alloc_rollback
from pcc.proof.extract_root_transfer import validate_bindings

ROOT=Path(extract.RUNTIME)


def translate(root=ROOT):
    root=Path(root)
    extract_raw_alloc_rollback.translate(root)
    tree=ast.parse((root/"py_obj.py").read_text())
    validate_bindings(tree,{"store_i64":("pcc.unsafe","store_i64"),
                           "memset":("pcc.unsafe","memset"),
                           "PYOBJECTHEADER_REFCOUNT_OFFSET":("pcc.runtime.py.py_abi_constants","PYOBJECTHEADER_REFCOUNT_OFFSET")})
    abi=ast.parse((root/"py_abi_constants.py").read_text())
    if sum(ast.unparse(n)=="PYOBJECTHEADER_REFCOUNT_OFFSET = 0" for n in abi.body)!=1:
        raise ValueError("changed fresh allocation count offset")
    return '''"""Successful ordinary raw allocation's projected count word.

Fresh raw storage is private while the runtime zeroes and initializes
the header. Only successful raw registration publishes the identity.
The projected memory describes allocation identity and count word,
not payload initialization, tag layout or a failed allocation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.memory import Memory,At,Count,put
from pcc.proof.managed_registry_heap import born_memory

def birth_header(m:Memory,size:Nat)->Memory:
    return put(born_memory(m,size),At(m.next,0),0,Count(nonneg(1)))
'''


if __name__=="__main__":
    sys.stdout.write(translate())
