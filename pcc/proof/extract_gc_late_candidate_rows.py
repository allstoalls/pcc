"""Bind each stopped late weak target read, lookup and conditional store."""
from pathlib import Path
from pcc.proof import extract_gc_weak_candidate_query as query

ROOT=query.ROOT


def translate(root=ROOT):
    query.translate(Path(root))
    return SOURCE


SOURCE='''"""The actual late-scan target query and conditional target write.

The NULL/tagged guard precedes the actual candidate query.
The admitted chain supplies the actual
ordered weakref addresses. Diagnostic calls and chain/restore metadata
are separate actual frames, not modeled here as arbitrary target writes.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.prelude import Unit,Tt
from pcc.proof.memory import World,Memory,Out,Global,At,Ptr,Link,Null,Done,Unfinished,bind,load_ptr,store,is_null,is_tagged
from pcc.proof.gc_weak_candidate_query_source import weak_candidate_query


def late_target_row_ptr(w:World,m:Memory,collecting:Nat,wr:Ptr)->Out[Unit]:
    return bind(load_ptr(m,wr,16),lambda image:lambda target:
        Done(image,Tt()) if is_null(target) or is_tagged(target) else
        bind(weak_candidate_query(w,image,Global(collecting),target),lambda after:lambda hit:
            Done(after,Tt()) if hit==nonneg(0) else store(after,wr,16,Link(Null()))))


def late_target_row(w:World,m:Memory,collecting:Nat,wr:Nat)->Out[Unit]:
    return late_target_row_ptr(w,m,collecting,At(wr,0))


def late_target_rows(w:World,m:Memory,collecting:Nat,rows:list[Nat])->Out[Unit]:
    match rows:
        case []:return Done(m,Tt())
        case [wr,*rest]:return bind(late_target_row(w,m,collecting,wr),lambda after:lambda _:
            late_target_rows(w,after,collecting,rest))


def late_target_walk(fuel:Nat,w:World,m:Memory,collecting:Nat,head:Ptr)->Out[Unit]:
    match fuel:
        case 0:return Unfinished()
        case _:
            return Done(m,Tt()) if is_null(head) else bind(late_target_row_ptr(w,m,collecting,head),lambda after:lambda _:
                bind(load_ptr(after,head,40),lambda image:lambda following:late_target_walk(fuel-1,w,image,collecting,following)))
'''


if __name__=='__main__':print(translate(),end='')
