"""An admitted reachable actual weak target cannot be cleared by the late walk.

The noncandidate node owner/bit and active collecting word are the actual
physical evidence. Every selected late target write preserves those
node words; a row still pointing to this identity therefore gets query0.
This proves preservation of an initially matching weakref target word
across the full actual query/store stream (not only one branch).
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Int,Bool,Data,nonneg,impossible,rewrite
from pcc.proof.prelude import Eq,Refl,Inl,Inr,trans,sym,cong
from pcc.proof.memory import World,Memory,Ptr,Global,At,Link,Null,Count,State,Flags,Done,cell,same_ptr,Out
from pcc.proof.collector_refinement import Layout,Indexed,one_if,look
from pcc.proof.collector_ground import node_is_node
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.root_transfer import put_away
from pcc.proof.late_weakref_source import clear_target
from pcc.proof.late_weakref import WeakCells,WeakEnd,WeakCell,node_apart,one_preserves
from pcc.proof.gc_weak_candidate_query import weak_bit,actual_candidate_word
from pcc.proof.gc_weak_candidate_query_source import weak_candidate_query
from pcc.proof.gc_late_candidate_rows import Queries,QueriesEnd,QueryRow,global_unwritten,zero_answer


class MissTarget[w:World,k:Layout,m:Memory,collecting:Nat,v:Nat](Data):pass


@dataclass(frozen=True)
class TargetMissing[w:World,k:Layout,m:Memory,collecting:Nat,v:Nat](MissTarget[w,k,m,collecting,v]):
    index:Indexed[w,k]
    known:Eq[k.tracked(v),True]
    active:Int
    collecting_word:Eq[cell(m,Global(collecting),0),Count(active)]
    running:Eq[active==nonneg(0),False]
    flags:Flags
    owner:Eq[m.heap(k.node(v))(0),Link(At(v,0))]
    state:Eq[m.heap(k.node(v))(16),State(flags)]
    unarmed:Eq[weak_bit(flags),False]


def target_miss(w:World,k:Layout,m:Memory,collecting:Nat,v:Nat,physical:MissTarget[w,k,m,collecting,v])->Eq[
        weak_candidate_query(w,m,Global(collecting),At(v,0)),Done(m,nonneg(0))]:
    match physical:
        case TargetMissing(index,known,active,word,running,flags,owner,state,no):return trans(
            actual_candidate_word(w,m,k,Global(collecting),active,v,flags,index,known,word,running,owner,state),
            cong(lambda bit:Done(m,one_if(bit)),no))


def miss_after_row(w:World,k:Layout,m:Memory,collecting:Nat,v:Nat,physical:MissTarget[w,k,m,collecting,v],wr:Nat,hit:Bool,
        outside:Eq[k.is_node(wr),False])->MissTarget[w,k,clear_target(m,wr,hit),collecting,v]:
    match physical:
        case TargetMissing(index,known,active,word,running,flags,owner,state,no):
            apart=node_apart(k,k.node(v),wr,node_is_node(index,v,known),outside)
            return TargetMissing(index,known,active,trans(global_unwritten(m,wr,hit,collecting),word),running,flags,
                trans(one_preserves(m,wr,hit,k.node(v),0,apart),owner),trans(one_preserves(m,wr,hit,k.node(v),16,apart),state),no)


def answer_false(m:Memory,hit:Bool,observed:Eq[Done(m,one_if(hit)),Done(m,nonneg(0))])->Eq[hit,False]:
    match hit:
        case False:return Refl()
        case True:
            clash:Eq[False,True]=cong(zero_answer,observed)
            return impossible(clash)


def matching_miss(w:World,k:Layout,m:Memory,collecting:Nat,v:Nat,physical:MissTarget[w,k,m,collecting,v],target:Ptr,hit:Bool,
        same:Eq[Link(target),Link(At(v,0))],observed:Eq[weak_candidate_query(w,m,Global(collecting),target),Done(m,one_if(hit))])->Eq[hit,False]:
    match same:
        case Refl():return answer_false(m,hit,trans(sym(observed),target_miss(w,k,m,collecting,v,physical)))


def other_target_word(m:Memory,row:Nat,wr:Nat,hit:Bool,v:Nat,prior:Eq[m.heap(wr)(16),Link(At(v,0))],
        distinct:Eq[wr==row,False])->Eq[clear_target(m,row,hit).heap(wr)(16),Link(At(v,0))]:
    match hit:
        case False:return prior
        case True:return trans(put_away(m,row,16,Link(Null()),wr,16,rewrite(distinct,Refl())),prior)


def actual_late_keeps_reachable(w:World,k:Layout,collecting:Nat,rows:list[Nat],m:Memory,end:Memory,h:Queries[w,collecting,rows,m,end],
        outside:WeakCells[k,rows],v:Nat,physical:MissTarget[w,k,m,collecting,v],wr:Nat,prior:Eq[m.heap(wr)(16),Link(At(v,0))])->Eq[
            end.heap(wr)(16),Link(At(v,0))]:
    match rows,h,outside:
        case [],QueriesEnd(),WeakEnd():return prior
        case [row,*rest],QueryRow(value,hit,word,observed,more),WeakCell(not_node,tail):
            after=clear_target(m,row,hit)
            protected=miss_after_row(w,k,m,collecting,v,physical,row,hit,not_node)
            match look(wr==row):
                case Inr(other):return actual_late_keeps_reachable(w,k,collecting,rest,after,end,more,tail,v,protected,wr,
                    other_target_word(m,row,wr,hit,v,prior,other))
                case Inl(same):
                    match nat_eq_true(wr,row,same):
                        case Refl():
                            no=matching_miss(w,k,m,collecting,v,physical,value,hit,trans(sym(word),prior),observed)
                            kept:Eq[after.heap(wr)(16),Link(At(v,0))]=rewrite(no,prior)
                            return actual_late_keeps_reachable(w,k,collecting,rest,after,end,more,tail,v,protected,wr,kept)
