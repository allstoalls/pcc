"""Use the real disposal decision instead of a caller-supplied verdict annotation.

The combined release array is produced by the observed source append
run, and the exact physical count/header observation is carried over
that append and record free. Thus the release theorem receives the
Named and pre-release Owed contracts from the same resulting memory,
rather than independent witnesses. The disposal-to-pre-release count
correspondence and ordinary release effect admission remain explicit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Bool,nonneg,suc,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,List,Unit,subst,sym
from pcc.proof.memory import Memory,Out,At,Done,is_gone
from pcc.proof.collection import Edge,inside
from pcc.proof.collector_dispose import Deal,Ready,Retired,after,doomed,remains,twice_less,run_of,not_true_left,not_true_right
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


from pcc.proof.gc_disposal_pre_release import BeforeRelease,actual_prefix
from pcc.proof.gc_disposal_pre_release_model import pre_release_model,pre_release_count
from pcc.proof.gc_callback_append_to_release import actual_appended_release
from pcc.proof.collector_refinement import and_left_false


from pcc.proof.gc_callback_prefix_to_append import append_actual_prefix
from pcc.proof.gc_callback_actual_verdict_annotation import annotated,actual_verdicts,same_original,same_revalidated,same_dropped


def append_certified_decisions(d:Deal,ready:Ready[d],pre:BeforeRelease[d],records:List[Record],
        same:Eq[d.items,revalidated_objects(records)],
        original_once:Once(original_objects(records)),
        credits:Pi[Nat,lambda q:Fn[Eq[1<=refs_to(q,dropped(outcomes(annotated(d.j.freed,records)))),True],Eq[1<=after(d).owners(q),True]]],
        r:Registry,edges:List[Edge],b:Nat,count:Nat,end:Memory,final:Nat,same_memory:Eq[r.memory,pre.memory],
        run:Run[r.memory,b,count,0,d.j.bag,size_of(left_of(d.j.freed,revalidated_objects(records))),
            dropped_items(records),end,final],
        apart:Eq[d.j.bag==b,False],record_live:Eq[is_gone(end.heap(b)(0)),False],
        prior:JointObservation[pre_release_model(d),r,edges],cells:CellTable,agreement:CellAgreement(pre_release_model(d),r.memory,cells),
        objects:Fn[Nat,Bool],live_objects:ObjectLive(pre_release_model(d),r.memory,objects),
        counted_apart:Pi[Nat,lambda q:Fn[Eq[pre_release_model(d).live(q),True],And[Eq[q==d.j.bag,False],Eq[q==b,False]]]],
        resident_apart:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],And[
            Eq[r.block_of(r.read(q))==d.j.bag,False],Eq[r.block_of(r.read(q))==b,False]]]],
        cell_apart:Pi[Nat,lambda q:Fn[Eq[cells.known(q),True],And[Eq[cells.block(q)==d.j.bag,False],Eq[cells.block(q)==b,False]]]],
        object_apart:Pi[Nat,lambda q:Fn[Eq[objects(q),True],And[Eq[q==d.j.bag,False],Eq[q==b,False]]]],
        thing_live:Pi[Nat,lambda q:Fn[Eq[d.j.s.thing(q),True],Eq[d.live(q),True]]],
        spare:Nat,live:All(lambda v:remains(d.j.s.thing,d.j.freed,v),releases(outcomes(annotated(d.j.freed,records)))),
        held:Pi[Nat,lambda v:Eq[refs_to(v,owners(annotated(d.j.freed,records)))<=twice_less(d)(v)+refs_to(v,consumed(outcomes(annotated(d.j.freed,records)))),True]])->And[
            Eq[append_records(length(dropped_items(records)),r.memory,At(b,0),count,d.j.bag,
                size_of(left_of(d.j.freed,revalidated_objects(records)))),Done(retired_memory(end,b),final)],
            And[RegistryHistory[r,Image(retired_memory(end,b),r.block_of,r.read)],
                PostRelease[lambda v:remains(d.j.s.thing,d.j.freed,v),final_model(d,annotated(d.j.freed,records)),
                    collect_release(spare+suc(size_of(releases(outcomes(annotated(d.j.freed,records))))),d.j.s.w,retired_memory(end,b),
                        nonneg(size_of(releases(outcomes(annotated(d.j.freed,records))))),At(d.j.bag,0))]]]:
    marked=annotated(d.j.freed,records)
    captured=subst(lambda items:Once(items),sym(same_original(d.j.freed,records)),original_once)
    retained=trans(same,sym(same_revalidated(d.j.freed,records)))
    old_index=size_of(left_of(d.j.freed,revalidated_objects(records)))
    index_eq=cong(lambda rows:size_of(left_of(d.j.freed,rows)),sym(same_revalidated(d.j.freed,records)))
    rows_eq=sym(same_dropped(d.j.freed,records))
    with_rows=subst(lambda rows:Run[r.memory,b,count,0,d.j.bag,old_index,rows,end,final],rows_eq,run)
    with_index=subst(lambda i:Run[r.memory,b,count,0,d.j.bag,i,dropped_items(marked),end,final],index_eq,with_rows)
    result=append_actual_prefix(d,ready,pre,marked,actual_verdicts(d.j.freed,records),retained,captured,credits,
        r,edges,b,count,end,final,same_memory,with_index,apart,record_live,prior,cells,agreement,objects,live_objects,
        counted_apart,resident_apart,cell_apart,object_apart,thing_live,spare,live,held)
    same_run=cong(lambda rows:append_records(length(rows),r.memory,At(b,0),count,d.j.bag,
        size_of(left_of(d.j.freed,revalidated_objects(marked)))),same_dropped(d.j.freed,records))
    same_position=cong(lambda rows:append_records(length(dropped_items(records)),r.memory,At(b,0),count,d.j.bag,
        size_of(left_of(d.j.freed,rows))),same_revalidated(d.j.freed,records))
    return Both(trans(sym(trans(same_run,same_position)),result.left),result.right)
