"""The real append return count drives the actual combined release run.

The prefix-to-release theorem previously returned separate append and
release equations. The source release receives the count returned by
append, not an independently chosen list length. Derive their equality
from the same physical append row trace and certified disposal verdicts,
then compose both operations in the source order.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Bool,nonneg,suc,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Unit,Tt,trans,sym,cong
from pcc.proof.memory import Memory,Out,At,Done,bind
from pcc.proof.collector_batch import length
from pcc.proof.collector_dispose import Deal,remains
from pcc.proof.collector_settle import left_of
from pcc.proof.collector_finish import size_of
from pcc.proof.collector_disposal_source import collect_release
from pcc.proof.callback_append_release_source import append_records
from pcc.proof.callback_hold_ownership_source import Record,outcomes
from pcc.proof.callback_hold_ownership import append,survivors,dropped,releases
from pcc.proof.gc_revalidated_batch_once import revalidated_objects
from pcc.proof.gc_callback_release_suffix import ActualVerdicts,real_survivors
from pcc.proof.gc_callback_append_run import Run,survivor_size,copied
from pcc.proof.gc_callback_append_actual_suffix import dropped_items,exact_dropped
from pcc.proof.gc_actual_callback_post_release import PostRelease,Released,final_model
from pcc.proof.managed_registry_heap import retired_memory


def append_size(front:List[Nat],tail:List[Nat])->Eq[size_of(append(front,tail)),size_of(front)+size_of(tail)]:
    match front:
        case Nil():return linear()
        case Cons(_,rest):return linear(append_size(rest,tail))


def returned_count(d:Deal,records:List[Record],actual:ActualVerdicts[d.j.freed,records],
        m:Memory,b:Nat,count:Nat,end:Memory,final:Nat,
        run:Run[m,b,count,0,d.j.bag,size_of(left_of(d.j.freed,revalidated_objects(records))),dropped_items(records),end,final])->Eq[
            final,size_of(releases(outcomes(records)))]:
    original=survivor_size(m,b,count,0,d.j.bag,size_of(left_of(d.j.freed,revalidated_objects(records))),
        dropped_items(records),end,final,run)
    front=real_survivors(d.j.freed,records,actual)
    tail=exact_dropped(records)
    return trans(sym(original.left),trans(cong(lambda xs:size_of(xs)+size_of(copied(dropped_items(records))),front),
        trans(cong(lambda ys:size_of(survivors(outcomes(records)))+size_of(ys),tail),
            sym(append_size(survivors(outcomes(records)),dropped(outcomes(records)))))))


def append_release_run(d:Deal,records:List[Record],m:Memory,b:Nat,count:Nat,spare:Nat)->Out[Unit]:
    return bind(append_records(length(dropped_items(records)),m,At(b,0),count,d.j.bag,
        size_of(left_of(d.j.freed,revalidated_objects(records)))),lambda next:lambda actual_count:
            collect_release(spare+suc(size_of(releases(outcomes(records)))),d.j.s.w,next,nonneg(actual_count),At(d.j.bag,0)))


def complete_release_run(d:Deal,records:List[Record],actual:ActualVerdicts[d.j.freed,records],
        m:Memory,b:Nat,count:Nat,end:Memory,final:Nat,spare:Nat,
        run:Run[m,b,count,0,d.j.bag,size_of(left_of(d.j.freed,revalidated_objects(records))),dropped_items(records),end,final],
        appended:Eq[append_records(length(dropped_items(records)),m,At(b,0),count,d.j.bag,
            size_of(left_of(d.j.freed,revalidated_objects(records)))),Done(retired_memory(end,b),final)],
        post:PostRelease[lambda v:remains(d.j.s.thing,d.j.freed,v),final_model(d,records),
            collect_release(spare+suc(size_of(releases(outcomes(records)))),d.j.s.w,retired_memory(end,b),
                nonneg(size_of(releases(outcomes(records)))),At(d.j.bag,0))])->PostRelease[
        lambda v:remains(d.j.s.thing,d.j.freed,v),final_model(d,records),append_release_run(d,records,m,b,count,spare)]:
    size=returned_count(d,records,actual,m,b,count,end,final,run)
    ending:Eq[append_release_run(d,records,m,b,count,spare),Done(post.image,Tt())]=trans(
        cong(lambda out:bind(out,lambda next:lambda actual_count:collect_release(
            spare+suc(size_of(releases(outcomes(records)))),d.j.s.w,next,nonneg(actual_count),At(d.j.bag,0))),appended),
        rewrite(size,post.ended))
    return Released(post.image,ending,post.counted,post.sound)
