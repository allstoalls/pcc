"""One actual full-build admission for a stable mapped track epoch.

Under a stable side-word mapping and the GC table/world ownership,
any number of duplicate build attempts leave the same physical node
and block count. A successful untrack-side removal clears the word;
a later tracking epoch may admit again while the earlier full-view
node remains allocated. General histories still need epoch coverage,
the hash fallback and the exact track/untrack linearization.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.prelude import Eq,Refl,And,Both,Unit,Tt,trans
from pcc.proof.memory import Memory,Out,At,Link,Count,Null,Done,bind,cell,put,same_ptr
from pcc.proof.collector_refinement import step
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.incremental_admission_source import actual_admit_after_fields
from pcc.proof.incremental_admission import admitted,actual_first_admission,actual_duplicate_admission
from pcc.proof.primary_side_index import published,find_inserted_side
from pcc.proof.borrowed_rollback import actual_remove_exact
from pcc.proof.borrowed_rollback_source import actual_side_remove


def retry(m:Memory,obj:Nat,b:Nat,o:Nat,block:Nat,used:Nat,scratches:list[Nat])->Out[Unit]:
    match scratches:
        case []:return Done(m,Tt())
        case [scratch,*rest]:
            return bind(actual_admit_after_fields(m,At(obj,0),At(scratch,0),At(b,o),At(block,0),used),
                lambda next:lambda _:retry(next,obj,b,o,block,used,rest))


def occupied_retries(m:Memory,obj:Nat,b:Nat,o:Nat,block:Nat,used:Nat,scratches:list[Nat],existing:Nat,
        occupied:Eq[cell(m,At(b,o),0),Link(At(existing,0))])->Eq[retry(m,obj,b,o,block,used,scratches),Done(m,Tt())]:
    match scratches:
        case []:return Refl()
        case [scratch,*rest]:
            return step(actual_duplicate_admission(m,obj,scratch,b,o,block,used,existing,occupied),
                        occupied_retries(m,obj,b,o,block,used,rest,existing,occupied))


def after_word(m:Memory,node:Nat,b:Nat,o:Nat,block:Nat,used:Nat,
        back:Eq[same_ptr(At(b,o),At(block,8)),False])->Eq[cell(admitted(m,node,b,o,block,used),At(b,o),0),Link(At(node,0))]:
    return trans(put_away(published(m,b,o,node),block,8,Count(nonneg(used)+nonneg(1)),b,o,back),
                 put_here(m,b,o,Link(At(node,0))))


def first_then_retries(m:Memory,obj:Nat,node:Nat,b:Nat,o:Nat,block:Nat,used:Nat,scratches:list[Nat],
        empty:Eq[cell(m,At(b,o),0),Link(Null())],count:Eq[cell(m,At(block,0),8),Count(nonneg(used))],
        forward:Eq[same_ptr(At(block,8),At(b,o)),False],back:Eq[same_ptr(At(b,o),At(block,8)),False])->Eq[
        bind(actual_admit_after_fields(m,At(obj,0),At(node,0),At(b,o),At(block,0),used),
            lambda next:lambda _:retry(next,obj,b,o,block,used+1,scratches)),
        Done(admitted(m,node,b,o,block,used),Tt())]:
    return step(actual_first_admission(m,obj,node,b,o,block,used,empty,count,forward),
        occupied_retries(admitted(m,node,b,o,block,used),obj,b,o,block,used+1,scratches,node,
            after_word(m,node,b,o,block,used,back)))


def removed(m:Memory,b:Nat,o:Nat)->Memory:
    return put(m,At(b,o),0,Link(Null()))


def next_epoch(m:Memory,obj:Nat,old:Nat,node:Nat,b:Nat,o:Nat,block:Nat,used:Nat,
        occupied:Eq[cell(m,At(b,o),0),Link(At(old,0))],count:Eq[cell(m,At(block,0),8),Count(nonneg(used))],
        forward:Eq[same_ptr(At(block,8),At(b,o)),False])->Eq[
        bind(actual_side_remove(m,At(b,o)),lambda next:lambda _:actual_admit_after_fields(
            next,At(obj,0),At(node,0),At(b,o),At(block,0),used)),
        Done(admitted(removed(m,b,o),node,b,o,block,used),Tt())]:
    return step(actual_remove_exact(m,b,o,old,occupied),
        actual_first_admission(removed(m,b,o),obj,node,b,o,block,used,put_here(m,b,o,Link(Null())),
            trans(put_away(m,b,o,Link(Null()),block,8,forward),count),forward))
