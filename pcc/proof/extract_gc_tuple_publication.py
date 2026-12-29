"""Bind tuple membership to the actual nonrecursive owner classification."""
from pathlib import Path
import ast
import sys

from pcc.proof import extract_gc_exception_tracking, extract_gc_private_scan

ROOT=extract_gc_private_scan.ROOT


def translate(root=ROOT):
    root=Path(root)
    # Also checks the actual generic tracking child, private tuple
    # construction and public setter, class and function scan admission.
    extract_gc_exception_tracking.translate(root)
    tree=ast.parse((root/"py_abi_constants.py").read_text())
    actual={n.targets[0].id:n.value.value for n in tree.body
            if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)
            and isinstance(n.value,ast.Constant)}
    expected={"PY_TYPE_STR":4,"PY_TYPE_LIST":5,"PY_TYPE_DICT":6,
              "PY_TYPE_TUPLE":7,"PY_TYPE_SET":8,"PY_TYPE_FUNC":9,
              "PY_TYPE_CLASS":10,"PY_TYPE_INSTANCE":11,"PY_TYPE_EXC":12,
              "PY_TYPE_FILE":13,"PY_TYPE_ITER":14,"PY_TYPE_GEN":15,
              "PY_TYPE_MEMORYVIEW":19,"PY_TYPE_COROUTINE":20,"PY_TYPE_WEAKREF":21,
              "PY_TYPE_THREAD":27,"PY_TYPE_TASK":28,"PY_TYPE_CONTINUATION":29,
              "PY_TYPE_VIRTUAL_THREAD":30,"PY_TYPE_VTHREAD_CHANNEL":31,
              "PY_TYPE_DESCRIBED_LAYOUT":35,"PY_TYPE_USER":100}
    if any(actual.get(k)!=v for k,v in expected.items()):
        raise ValueError("changed tuple owner tag ABI")
    return '''"""Projection of actual tuple membership and scan admission.

Inputs denote valid nonnull managed, non-tagged objects with valid
headers and nonnegative tuple lengths. A nonempty nested tuple is
conservatively an owner regardless of its contents; no capped recursion
or racing reads of its item words remain in the eligibility predicate.
A first eligible input registers the tuple; later stores retain the
tracked state. The actual ordinary tracking child's separate exclusive,
fresh-header and in-room log premises remain explicit in its proof.
This is a membership projection, not an arbitrary mutator alias proof.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.memory import Done,Memory,Out,Ptr,World
from pcc.proof.ordinary_func_tracking_source import ordinary_positive_func_track
from pcc.proof.prelude import Tt,Unit

def tuple_child_eligible(tag:Nat,length:Nat)->Bool:
    return tag>=100 or tag==5 or tag==6 or tag==8 or tag==9 or tag==10 or tag==11 or tag==12 or tag==13 or tag==14 or tag==15 or tag==19 or tag==20 or tag==21 or tag==27 or tag==28 or tag==29 or tag==30 or tag==31 or tag==35 or (tag==7 and length>0)

def tuple_membership(prior:Bool,tag:Nat,length:Nat)->Bool:
    return prior or tuple_child_eligible(tag,length)

def tuple_registration(w:World,m:Memory,obj:Ptr,prior:Bool,tag:Nat,length:Nat)->Out[Unit]:
    return ordinary_positive_func_track(w,m,obj) if not prior and tuple_child_eligible(tag,length) else Done(m,Tt())

def nested_membership(depth:Nat)->Bool:
    match depth:
        case 0:
            return True
        case _:
            return tuple_membership(False,7,1) and nested_membership(depth-1)
'''


if __name__=="__main__":
    sys.stdout.write(translate())
