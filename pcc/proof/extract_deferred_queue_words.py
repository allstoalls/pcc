"""Bind the successful FIFO allocation/link stores and detach reads to GC0."""
from pathlib import Path
import sys
from pcc.proof import extract_deferred_drop_scope

ROOT = extract_deferred_drop_scope.ROOT


def translate(root=ROOT):
    # This exact source checker pins the real defer/drain implementations,
    # allocator and last-owner gates, including the tail's order.
    extract_deferred_drop_scope.translate(Path(root))
    return '''"""Successful physical FIFO publication from the pinned collector source.

The scope/last-count/stopped-world admission and successful allocation
are separate witnesses. Each new node is raw private storage, with its
following pointer initialized NULL, then the actual object stored.
The old tail is loaded from the pending pair before linking the row.
The successful source appends without a header decrement and sets the
pending tail to the new cell, while the drain detaches both ends before
running any decref.
"""
from __future__ import annotations
from pcc.proof.runtime import nonneg
from pcc.proof.prelude import Unit,Tt
from pcc.proof.memory import Memory,World,Ptr,Out,Link,Null,Done,Fault,bind,malloc,store,load_ptr,is_null


def link_tail(m:Memory,pending:Ptr,cell:Ptr,tail:Ptr)->Out[Unit]:
    return bind(store(m,pending,0,Link(cell)) if is_null(tail) else store(m,tail,0,Link(cell)),
        lambda image:lambda _:store(image,pending,8,Link(cell)))


def write_record(m:Memory,pending:Ptr,cell:Ptr,owner:Ptr)->Out[Unit]:
    return bind(store(m,cell,0,Link(Null())),lambda image:lambda _:
        bind(store(image,cell,8,Link(owner)),lambda image:lambda _:
            bind(load_ptr(image,pending,8),lambda image:lambda tail:link_tail(image,pending,cell,tail))))


def append_record(w:World,m:Memory,pending:Ptr,owner:Ptr)->Out[Unit]:
    return bind(malloc(w,m,nonneg(16)),lambda image:lambda cell:Fault() if is_null(cell) else write_record(image,pending,cell,owner))


def detach_queue(m:Memory,pending:Ptr)->Out[Ptr]:
    return bind(load_ptr(m,pending,0),lambda image:lambda head:
        bind(store(image,pending,0,Link(Null())),lambda image:lambda _:
            bind(store(image,pending,8,Link(Null())),lambda image:lambda _:Done(image,head))))
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
