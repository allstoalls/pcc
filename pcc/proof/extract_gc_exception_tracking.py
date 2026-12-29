"""Bind successful EXC construction to the existing ordinary tracking cut."""
from pathlib import Path
import ast
import sys

from pcc.proof import extract_gc_private_scan, extract_ordinary_func_tracking
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = extract_gc_private_scan.ROOT


def translate(root=ROOT):
    root=Path(root)
    # Pins cover all four constructor callers, initial class and message
    # stores, success/failure exits, tracking, the markable slot visitor,
    # and the existing exception/iterator stop-admission cut.
    extract_gc_private_scan.translate(root)
    tree=ast.parse((root/"py_obj.py").read_text())
    validate_bindings(tree,{"pcc_gc_publish_initialized":("function","pcc_gc_publish_initialized")})
    noop=function(tree,"pcc_gc_publish_initialized")
    if normalized(noop.body[-1])!=normalized(ast.parse("return").body[0]) or len(noop.body)!=1:
        raise ValueError("unsupported exception publication hook")
    exc=ast.parse((root/"py_exc_objects.py").read_text())
    finish=function(exc,"_exc_construct_finish")
    # Check the linkage order as well as the whole-body binding. Count
    # publication happens while the return owner is still registered.
    route=[normalized(node) for node in finish.body]
    wanted=[normalized(node) for node in ast.parse("""
if complete != 0:
    pcc_gc_publish_initialized(pcc_gc_load_ptr(null(), owned))
    py_gc_track(pcc_gc_load_ptr(null(), owned))
pcc_gc_store_root(ptr_add(owned, 8), null())
if complete == 0:
    pcc_gc_store_root(owned, null())
pcc_gc_frame_leave(owned)
pcc_gc_frame_leave(borrowed)
if complete == 0:
    return null()
return pcc_gc_take_slot(owned)
""").body]
    if route[-len(wanted):]!=wanted:
        raise ValueError("unsupported EXC tracking/return order")
    from pcc.proof import ordinary_func_tracking_source
    existing=Path(ordinary_func_tracking_source.__file__).read_text()
    # The current, source-bound flag-mode child does not inspect a FUNC
    # tag; it checks a valid non-image heap object and old tracking word.
    if extract_ordinary_func_tracking.translate(tracking=root/"freestanding_gc_tracking.py")!=existing:
        raise ValueError("ordinary tracking projection changed")
    return '''"""Registration effect of actual exception constructor finish.

The owner is the initialized, still-rooted result on success. We project
only the registration call, not the surrounding diagnostics/root operations.
The ordinary existing-log, positive-young, fresh-header, exclusive carrier
premises are identical to the previously checked tracking child.
"""
from __future__ import annotations
from pcc.proof.memory import Done, Memory, Out, Ptr, World
from pcc.proof.ordinary_func_tracking_source import ordinary_positive_func_track
from pcc.proof.prelude import Tt, Unit
from pcc.proof.runtime import Bool

def exception_finish_registration(w:World,m:Memory,obj:Ptr,complete:Bool)->Out[Unit]:
    return ordinary_positive_func_track(w,m,obj) if complete else Done(m,Tt())
'''


if __name__=="__main__":
    sys.stdout.write(translate())
