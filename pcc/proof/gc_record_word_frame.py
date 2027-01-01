"""Transport actual candidate row words through a physical memory frame.

The raw array and current node identity words alone determine these
RecordsWords. The source mark/rearm/resource frames may change flags,
but cannot require a fresh unconnected row witness for the same array.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,suc
from pcc.proof.prelude import Eq,List,Nil,Cons,trans
from pcc.proof.memory import Memory
from pcc.proof.collector_ground import Site
from pcc.proof.collector_plan import Job,Duty
from pcc.proof.gc_disposal_revalidated_plan import RecordsWords,RecordsEnd,RecordsEmpty,RecordsDropped,RecordsKept
from pcc.proof.callback_hold_ownership_source import Record,EmptyRecord,Captured


def frame_job(j:Job,m:Memory)->Job:
    return Duty(Site(j.s.w,j.s.k,j.s.thing,lambda b:lambda o:False,m),j.kind,j.desk,j.bag,j.start,j.cleared,j.freed,j.bases)


def transport_records(j:Job,initial:Memory,i:Nat,suffix:List[Record],first:RecordsWords[frame_job(j,initial),i,suffix],
        desk:Pi[Nat,lambda o:Eq[j.s.base.heap(j.desk)(o),initial.heap(j.desk)(o)]],
        nodes:Pi[Nat,lambda q:Fn[Eq[j.s.k.tracked(q),True],Eq[j.s.base.heap(j.s.k.node(q))(0),initial.heap(j.s.k.node(q))(0)]]])->RecordsWords[j,i,suffix]:
    match suffix,first:
        case Nil(),RecordsEnd():return RecordsEnd()
        case Cons(EmptyRecord(),rest),RecordsEmpty(word,more):
            return RecordsEmpty(trans(desk(j.start+i*8),word),transport_records(j,initial,suc(i),rest,more,desk,nodes))
        case Cons(EmptyRecord(),rest),RecordsDropped(rejected,word,more):
            return RecordsDropped(rejected,trans(desk(j.start+i*8),word),transport_records(j,initial,suc(i),rest,more,desk,nodes))
        case Cons(Captured(q,_,_,_,_,_),rest),RecordsDropped(rejected,word,more):
            return RecordsDropped(rejected,trans(desk(j.start+i*8),word),transport_records(j,initial,suc(i),rest,more,desk,nodes))
        case Cons(Captured(q,_,_,_,_,_),rest),RecordsKept(accepted,known,word,owner,more):
            return RecordsKept(accepted,known,trans(desk(j.start+i*8),word),trans(nodes(q)(known),owner),
                transport_records(j,initial,suc(i),rest,more,desk,nodes))
