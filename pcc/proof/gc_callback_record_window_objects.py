"""Derive the captured-object identity list across the actual released window.

Admitted mutator writes preserve the private raw record block. Source
record-state writes (zero and dropped observations) leave all object
words unchanged. Thus rereading the same physical record array at the
next cut cannot introduce a different original held object.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi
from pcc.proof.prelude import Eq,List,Maybe
from pcc.proof.collection import Edge
from pcc.proof.heap_safety import Heap
from pcc.proof.world_stop import World
from pcc.proof.world_sight import Sight
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement
from pcc.proof.gc_registry_source_history import Registry
from pcc.proof.gc_raw_ordinary_lifecycle import JointObservation
from pcc.proof.gc_mixed_callback_window import Window
from pcc.proof.gc_callback_private_block_frame import WindowApart,callback_private_word
from pcc.proof.gc_callback_record_identity_words import Objects,Change,after,frame_objects,state_history,same_objects
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import original_objects
from pcc.proof.collector_batch import length


def after_window_objects(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        window:Window[w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out],
        b:Nat,i:Nat,items:List[Maybe[Nat]],prior:Objects[r.memory,b,i,items],
        apart:WindowApart(w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out,window,b),
        changes:List[Change])->Objects[after(final.memory,b,changes),b,i,items]:
    framed=frame_objects(r.memory,final.memory,b,i,items,prior,
        lambda o:callback_private_word(w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out,window,b,o,apart))
    return state_history(final.memory,b,i,items,framed,changes)


def original_record_words(w:World,s:Sight,h:Heap,r:Registry,edges:List[Edge],cells:CellTable,
        initial:JointObservation[h,r,edges],agreement:CellAgreement(h,r.memory,cells),
        end:World,seen:Sight,j:Heap,final:Registry,last:List[Edge],out:CellTable,
        window:Window[w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out],
        b:Nat,items:List[Maybe[Nat]],prior:Objects[r.memory,b,0,items],
        apart:WindowApart(w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out,window,b),
        changes:List[Change],records:List[Record],
        reread:Objects[after(final.memory,b,changes),b,0,original_objects(records)],
        count:Eq[length(original_objects(records)),length(items)])->Eq[original_objects(records),items]:
    carried=after_window_objects(w,s,h,r,edges,cells,initial,agreement,end,seen,j,final,last,out,window,b,0,items,prior,apart,changes)
    return same_objects(after(final.memory,b,changes),b,0,original_objects(records),items,reread,carried,count)
