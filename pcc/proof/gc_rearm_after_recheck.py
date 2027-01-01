"""Build the corrected early rearm witnesses from the actual recheck frame.

The raw candidate array and the current node-owner words survive the
translated marker: it touches node scratch offsets, not the array or
header counts. Revalidation records at the input give exact array rows.
The post-recheck base is used, not the later weakref/disposal snapshot.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,suc,nonneg
from pcc.proof.prelude import Eq,Refl,And,Both,List,Nil,Cons,Maybe,Just,Nothing,trans,subst
from pcc.proof.memory import Memory,Cell,Flags,Count,Link,At
from pcc.proof.collector_dispose import Deal
from pcc.proof.collector_plan import Job,Duty
from pcc.proof.collector_hold import Spread,SpreadEnd,SpreadBlank,SpreadObject
from pcc.proof.collector_ground import Kept
from pcc.proof.collector_refinement import scratch_word,and_false,and_left_false
from pcc.proof.collector_end_to_end import rearm_site,rearm_initial_memory,source_recheck,RecheckInput
from pcc.proof.collector_runtime import Roots
from pcc.proof.gc_disposal_revalidated_plan import StableRows,StableEnd,StableBlank,StableObject,RecordsWords,rows_from_records
from pcc.proof.callback_hold_ownership_source import Record
from pcc.proof.gc_revalidated_batch_once import revalidated_objects
from pcc.proof.runtime import Int


def early_job(d:Deal,m:Memory)->Job:
    return Duty(rearm_site(d,m),d.j.kind,d.j.desk,d.j.bag,d.j.start,d.j.cleared,d.j.freed,d.j.bases)


def preserved_rows(d:Deal,initial:Memory,m:Memory,i:Nat,items:List[Maybe[Nat]],
        rows:StableRows[early_job(d,initial),i,items],
        desk_bound:Eq[d.j.desk<initial.next,True],desk_not_node:Eq[d.j.s.k.is_node(d.j.desk),False],
        node_bound:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[d.j.s.k.node(v)<initial.next,True]]],
        frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[b<initial.next,True],
            Eq[d.j.s.k.is_node(b) and scratch_word(o),False],Eq[m.heap(b)(o),initial.heap(b)(o)]]]])->Spread[
        rearm_site(d,m),d.j.desk,d.j.start,i,items]:
    match items,rows:
        case Nil(),StableEnd():return SpreadEnd()
        case Cons(Nothing(),rest),StableBlank(word,more):
            return SpreadBlank(trans(frame(d.j.desk)(d.j.start+i*8)(desk_bound)(
                and_left_false(d.j.s.k.is_node(d.j.desk),scratch_word(d.j.start+i*8),desk_not_node)),word),
                preserved_rows(d,initial,m,suc(i),rest,more,desk_bound,desk_not_node,node_bound,frame))
        case Cons(Just(v),rest),StableObject(known,word,owner,more):
            return SpreadObject(known,trans(frame(d.j.desk)(d.j.start+i*8)(desk_bound)(
                and_left_false(d.j.s.k.is_node(d.j.desk),scratch_word(d.j.start+i*8),desk_not_node)),word),
                trans(frame(d.j.s.k.node(v))(0)(node_bound(v)(known))(and_false(d.j.s.k.is_node(d.j.s.k.node(v)))),owner),
                preserved_rows(d,initial,m,suc(i),rest,more,desk_bound,desk_not_node,node_bound,frame))


def recheck_ready(d:Deal,initial:Memory,flags:Fn[Nat,Flags],own:Fn[Nat,Flags],roots:Roots,left:Fn[Nat,Int],every:List[Nat],
        snapshot:RecheckInput[d,initial,flags,own,roots,left,every],records:List[Record],
        actual:RecordsWords[early_job(d,initial),0,records],same:Eq[revalidated_objects(records),d.items],
        desk_bound:Eq[d.j.desk<initial.next,True],
        node_bound:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[d.j.s.k.node(v)<initial.next,True]]],
        object_bound:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[v<initial.next,True]]],
        object_not_node:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[d.j.s.k.is_node(v),False]]],
        counts:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[initial.heap(v)(0),Count(nonneg(d.counts(v)))]]])->And[
        Kept[rearm_site(d,source_recheck(d,initial,flags,own,roots,left,every,snapshot).after),
            source_recheck(d,initial,flags,own,roots,left,every,snapshot).g,d.counts,
            source_recheck(d,initial,flags,own,roots,left,every,snapshot).after],
        Spread[rearm_site(d,source_recheck(d,initial,flags,own,roots,left,every,snapshot).after),d.j.desk,d.j.start,0,d.items]]:
    verdict=source_recheck(d,initial,flags,own,roots,left,every,snapshot)
    cells=preserved_rows(d,initial,verdict.after,0,revalidated_objects(records),rows_from_records(early_job(d,initial),0,records,actual),
        desk_bound,snapshot.apart,node_bound,verdict.kept_)
    counted:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[verdict.after.heap(v)(0),Count(nonneg(d.counts(v)))]]]=(lambda v:lambda live:
        trans(verdict.kept_(v)(0)(object_bound(v)(live))(and_left_false(d.j.s.k.is_node(v),False,object_not_node(v)(live))),counts(v)(live)))
    return Both(rearm_initial_memory(d,verdict.after,verdict.g,verdict.states,counted),
        subst(lambda xs:Spread[rearm_site(d,verdict.after),d.j.desk,d.j.start,0,xs],same,cells))
