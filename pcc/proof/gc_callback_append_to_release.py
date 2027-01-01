"""Compose actual survivor append with the subsequent physical release.

The combined release array is produced by the observed source append
run, and the exact physical count/header observation is carried over
that append and record free. Thus the release theorem receives the
Named and pre-release Owed contracts from the same resulting memory,
rather than independent witnesses. The disposal-to-pre-release count
correspondence and ordinary release effect admission remain explicit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Bool,nonneg,suc
from pcc.proof.prelude import Eq,Refl,And,Both,List,Unit
from pcc.proof.memory import Memory,Out,At,Done,is_gone
from pcc.proof.collection import Edge,inside
from pcc.proof.collector_dispose import Deal,Retired,after,doomed,remains,twice_less
from pcc.proof.collector_settle import Once,left_of
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_clear import refs_to
from pcc.proof.collector_free import Named
from pcc.proof.collector_finish import All,Owed,Owes,size_of
from pcc.proof.collector_disposal_source import collect_release
from pcc.proof.collector_batch import length
from pcc.proof.heap_safety import Heap
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_raw_live_identity import ObjectLive
from pcc.proof.gc_registry_source_history import Registry,Image,RegistryHistory
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.managed_registry_heap import retired_memory
from pcc.proof.gc_callback_release_suffix import ActualVerdicts
from pcc.proof.callback_hold_ownership_source import Record,outcomes
from pcc.proof.callback_hold_ownership import owners,consumed,dropped,releases
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects
from pcc.proof.callback_append_release_source import append_records
from pcc.proof.gc_callback_append_run import Run
from pcc.proof.gc_callback_append_actual_suffix import dropped_items,actual_combined_array
from pcc.proof.gc_callback_append_frame import append_observed
from pcc.proof.gc_actual_callback_post_release import PostRelease,actual_callback_post_release,final_model
from pcc.proof.prelude import cong,trans
from pcc.proof.memory import Count


def actual_appended_release(d:Deal,records:List[Record],verdicts:ActualVerdicts[d.j.freed,records],
        same:Eq[d.items,revalidated_objects(records)],normal_out:Out[Unit],
        retired:Retired[d.j,d.g,d.items,after(d),normal_out],
        original_once:Once(original_objects(records)),current_once:Once(d.items),
        less:Pi[Nat,lambda u:Fn[Eq[d.j.freed(u),True],Eq[doomed(d,u),True]]],
        none:Pi[Nat,lambda u:Eq[inside(lambda q:listed(q,d.items),d.others,u),0]],
        credits:Pi[Nat,lambda q:Fn[Eq[1<=refs_to(q,dropped(outcomes(records))),True],Eq[1<=after(d).owners(q),True]]],
        h:Heap,r:Registry,edges:List[Edge],b:Nat,count:Nat,end:Memory,final:Nat,
        run:Run[r.memory,b,count,0,d.j.bag,size_of(left_of(d.j.freed,revalidated_objects(records))),
            dropped_items(records),end,final],
        prefix:Named[r.memory,d.j.bag,0,0,left_of(d.j.freed,revalidated_objects(records))],
        apart:Eq[d.j.bag==b,False],record_live:Eq[is_gone(end.heap(b)(0)),False],
        prior:JointObservation[h,r,edges],cells:CellTable,agreement:CellAgreement(h,r.memory,cells),
        objects:Fn[Nat,Bool],live_objects:ObjectLive(h,r.memory,objects),
        counted_apart:Pi[Nat,lambda q:Fn[Eq[h.live(q),True],And[Eq[q==d.j.bag,False],Eq[q==b,False]]]],
        resident_apart:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],And[
            Eq[r.block_of(r.read(q))==d.j.bag,False],Eq[r.block_of(r.read(q))==b,False]]]],
        cell_apart:Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],And[Eq[cells.block(q)==d.j.bag,False],Eq[cells.block(q)==b,False]]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[objects(q),True],And[Eq[q==d.j.bag,False],Eq[q==b,False]]]],
        counts:Pi[Nat,lambda q:Fn[Eq[remains(d.j.s.thing,d.j.freed,q),True],Eq[h.counts(q),twice_less(d)(q)]]],
        remaining:Pi[Nat,lambda q:Fn[Eq[remains(d.j.s.thing,d.j.freed,q),True],Eq[h.live(q),True]]],
        spare:Nat,live:All(lambda v:remains(d.j.s.thing,d.j.freed,v),releases(outcomes(records))),
        no_bag:Eq[remains(d.j.s.thing,d.j.freed,d.j.bag),False],
        held:Pi[Nat,lambda v:Eq[refs_to(v,owners(records))<=twice_less(d)(v)+refs_to(v,consumed(outcomes(records))),True]])->And[
            Eq[append_records(length(dropped_items(records)),r.memory,At(b,0),count,d.j.bag,
                size_of(left_of(d.j.freed,revalidated_objects(records)))),Done(retired_memory(end,b),final)],
            And[RegistryHistory[r,Image(retired_memory(end,b),r.block_of,r.read)],
                PostRelease[lambda v:remains(d.j.s.thing,d.j.freed,v),final_model(d,records),
                    collect_release(spare+suc(size_of(releases(outcomes(records)))),d.j.s.w,retired_memory(end,b),
                        nonneg(size_of(releases(outcomes(records)))),At(d.j.bag,0))]]]:
    index=size_of(left_of(d.j.freed,revalidated_objects(records)))
    appended=actual_combined_array(r.memory,b,count,d.j.bag,index,records,end,final,d.j.freed,verdicts,run,prefix,Refl(),apart,record_live)
    observed=append_observed(h,r,edges,b,count,d.j.bag,index,dropped_items(records),end,final,run,prior,cells,agreement,
        objects,live_objects,counted_apart,resident_apart,cell_apart,object_apart)
    base=retired_memory(end,b)
    owed:Owed[lambda v:remains(d.j.s.thing,d.j.freed,v),base,twice_less(d),base]=Owes(
        lambda q:lambda yes:trans(observed.left.heap.words(q)(remaining(q)(yes)),cong(lambda n:Count(nonneg(n)),counts(q)(yes))),
        lambda q:lambda o:lambda _:Refl(),lambda _:Refl(),Refl())
    return Both(appended.left,Both(observed.right.left,actual_callback_post_release(d,records,verdicts,same,normal_out,retired,
        original_once,current_once,less,none,credits,base,base,spare,appended.right,live,owed,no_bag,held)))
