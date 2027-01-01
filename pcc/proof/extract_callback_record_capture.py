"""Translate successful callback-record capture over the source memory."""
from pathlib import Path
import sys
from pcc.proof.extract_callback_hold_ownership import SOURCE,translate as check_source

def translate(source=SOURCE):
    # This existing source gate checks the complete function body, layout,
    # primitive bindings and enclosing collection protocol.
    check_source(source)
    return '''"""Successful callback-record capture loop, from pinned collector source.

Allocation success and bounds are explicit; the runtime aborts if the
nonempty record allocation fails. A row reads the candidate node, then
that node's current object, and writes exactly the two private words.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, nonneg, suc
from pcc.proof.prelude import Tt, Unit
from pcc.proof.memory import Memory, Ptr, Out, Done, Fault, Unfinished, At, Null, Link, Count, bind, load_ptr, store, is_null

def capture_object(m:Memory,node:Ptr)->Out[Ptr]:
    return Done(m,Null()) if is_null(node) else load_ptr(m,node,0)

def capture_row(m:Memory,array:Ptr,records:Nat,i:Nat)->Out[Unit]:
    return bind(load_ptr(m,array,i*8),lambda m:lambda node:
        bind(capture_object(m,node),lambda m:lambda obj:
            bind(store(m,At(records,i*16),0,Link(obj)),lambda m:lambda _:
                store(m,At(records,i*16+8),0,Count(nonneg(0))))))

def capture_loop(fuel:Nat,m:Memory,array:Ptr,records:Nat,count:Nat,i:Nat)->Out[Unit]:
    match fuel:
        case 0:return Unfinished() if i<count else Done(m,Tt())
        case _:
            if i<count:
                return bind(capture_row(m,array,records,i),lambda m:lambda _:
                    capture_loop(fuel-1,m,array,records,count,suc(i)))
            return Done(m,Tt())
'''

if __name__ == '__main__':
    sys.stdout.write(translate(Path(sys.argv[1])) if len(sys.argv)>1 else translate())
