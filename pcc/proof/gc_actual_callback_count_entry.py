"""Compose the real recheck/prefix and append-return/count-release cuts.

The prefix's ending image is the input of the actual append. The
append's own return count drives the release, as in the runtime. The
result is a Sound heap and physical header agreement at the end of the
count projection. Terminal callbacks between rows require the separate
interleaving theorem; this does not claim a frozen actual user heap.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg,suc
from pcc.proof.prelude import Eq,List,Unit,Tt,cong,trans
from pcc.proof.memory import Memory,Out,Done,At,bind
from pcc.proof.collector_dispose import Deal,remains
from pcc.proof.collector_settle import left_of
from pcc.proof.collector_finish import size_of
from pcc.proof.collector_batch import length
from pcc.proof.collector_disposal_source import collect_release
from pcc.proof.callback_append_release_source import append_records
from pcc.proof.callback_hold_ownership_source import Record,outcomes
from pcc.proof.callback_hold_ownership import releases
from pcc.proof.gc_revalidated_batch_once import revalidated_objects
from pcc.proof.gc_callback_release_suffix import ActualVerdicts
from pcc.proof.gc_callback_append_run import Run
from pcc.proof.gc_callback_append_actual_suffix import dropped_items
from pcc.proof.gc_actual_callback_post_release import PostRelease,Released,final_model
from pcc.proof.gc_callback_actual_append_release_run import append_release_run,complete_release_run
from pcc.proof.gc_rechecked_ready_prefix import Front,ReadySource,actual_rechecked_prefix,prefix_at
from pcc.proof.managed_registry_heap import retired_memory


def complete_projection(d:Deal,records:List[Record],out:Out[Unit],b:Nat,count:Nat,spare:Nat)->Out[Unit]:
    return bind(bind(out,lambda m:lambda _:prefix_at(d,m)),lambda m:lambda _:append_release_run(d,records,m,b,count,spare))


def actual_complete_count_entry(d:Deal,records:List[Record],actual:ActualVerdicts[d.j.freed,records],
        out:Out[Unit],front:Front[d,out],b:Nat,count:Nat,end:Memory,final:Nat,spare:Nat,
        run:Run[front.prefix.memory,b,count,0,d.j.bag,size_of(left_of(d.j.freed,revalidated_objects(records))),dropped_items(records),end,final],
        appended:Eq[append_records(length(dropped_items(records)),front.prefix.memory,At(b,0),count,d.j.bag,
            size_of(left_of(d.j.freed,revalidated_objects(records)))),Done(retired_memory(end,b),final)],
        post:PostRelease[lambda v:remains(d.j.s.thing,d.j.freed,v),final_model(d,records),
            collect_release(spare+suc(size_of(releases(outcomes(records)))),d.j.s.w,retired_memory(end,b),
                nonneg(size_of(releases(outcomes(records)))),At(d.j.bag,0))])->PostRelease[
            lambda v:remains(d.j.s.thing,d.j.freed,v),final_model(d,records),complete_projection(d,records,out,b,count,spare)]:
    actual_end=complete_release_run(d,records,actual,front.prefix.memory,b,count,end,final,spare,run,appended,post)
    ending:Eq[complete_projection(d,records,out,b,count,spare),Done(actual_end.image,Tt())]=trans(
        cong(lambda result:bind(result,lambda m:lambda _:append_release_run(d,records,m,b,count,spare)),front.ended),actual_end.ended)
    return Released(actual_end.image,ending,actual_end.counted,actual_end.sound)
