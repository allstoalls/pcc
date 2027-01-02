"""Connect the selected real role-2 class debit to the existing FIFO source.

The class is reloaded at byte 16 then the field is nulled, exactly before
ordinary decref in the typed terminal instance deallocator. The branch
specialized to a deferred last owner is literally the existing physical
queue append program, although it is not a role-1 visitor. The normal
nonterminal counted path is separately checked against the exact words.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg,linear,impossible
from pcc.proof.prelude import Eq,Refl,Tt,Just,trans,cong,monus
from pcc.proof.memory import Memory,World,At,Null,Link,Count,Done,bind,load_ptr,store,release,put,Field
from pcc.proof.core_slot_slices_source import instance_slot
from pcc.proof.gc_instance_class_deferred_source import class_then_enqueue,class_then_pay
from pcc.proof.gc_deferred_clear_branch_source import clear_then_enqueue
from pcc.proof.collector_refinement import reads_ptr,reads_count,stores_count,stored,step


def instance_class_role(owner:Nat)->Eq[instance_slot(owner,0),Just(Field(At(owner,16),nonneg(2)))]:return Refl()


def class_deferred_is_existing_append(w:World,m:Memory,owner:Nat,pending:Nat)->Eq[
        class_then_enqueue(w,m,owner,pending),clear_then_enqueue(w,m,owner,16,pending)]:
    return Refl()


def class_cleared(m:Memory,owner:Nat)->Memory:
    return put(m,At(owner,16),0,Link(Null()))


def class_slot_store(m:Memory,owner:Nat,v:Nat,word:Eq[m.heap(owner)(16),Link(At(v,0))])->Eq[
        store(m,At(owner,16),0,Link(Null())),Done(class_cleared(m,owner),Tt())]:
    return cong(lambda old:stored(m,At(owner,16),0,Link(Null()),old),word)


def checked_class_count(m:Memory,v:Nat,n:Nat,header:Eq[m.heap(v)(0),Count(nonneg(n))],positive:Eq[0<n,True])->Eq[
        release(m,At(v,0)),Done(put(m,At(v,0),0,Count(nonneg(monus(n,1)))),Tt())]:
    match n:
        case 0:return impossible(positive)
        case _:return step(reads_count(m,At(v,0),0,nonneg(n),header),stores_count(m,At(v,0),0,nonneg(n),nonneg(n-1),header))


def actual_class_nonterminal(m:Memory,owner:Nat,v:Nat,n:Nat,word:Eq[m.heap(owner)(16),Link(At(v,0))],
        header:Eq[m.heap(v)(0),Count(nonneg(n))],nonterminal:Eq[2<=n,True])->Eq[
            class_then_pay(m,owner),Done(put(class_cleared(m,owner),At(v,0),0,Count(nonneg(monus(n,1)))),Tt())]:
    read=cong(lambda loaded:bind(loaded,lambda image:lambda cls:
        bind(store(image,At(owner,16),0,Link(Null())),lambda out:lambda _:release(out,cls))),
        reads_ptr(m,At(owner,16),0,At(v,0),word))
    written=cong(lambda stored_:bind(stored_,lambda out:lambda _:release(out,At(v,0))),
        class_slot_store(m,owner,v,word))
    return trans(read,trans(written,checked_class_count(class_cleared(m,owner),v,n,header,linear(nonterminal))))
