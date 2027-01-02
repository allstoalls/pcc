"""No independent hit oracle in the selected actual late target stream.

For each physical row, observe the actual loaded target and exact primary
query. A fixed armed tracked object stays armed across all these target
writes, because weakref blocks and its collector node are disjoint. Its
matching target word must therefore be cleared. Diagnostic and linked
roster completeness are separate source-frame obligations.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Int,Bool,Fn,Pi,Data,nonneg,impossible,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,Unit,Tt,Inl,Inr,trans,sym,cong,subst
from pcc.proof.memory import World,Memory,Ptr,Global,At,Link,Null,Tagged,Count,State,Flags,Out,Done,cell,same_ptr
from pcc.proof.collector_refinement import Layout,Indexed,reads_ptr,step,look,one_if
from pcc.proof.collector_ground import node_is_node
from pcc.proof.arithmetic import band_left,band_right,nat_eq_true
from pcc.proof.root_transfer import stores_link
from pcc.proof.late_weakref_source import clear_target
from pcc.proof.late_weakref import WeakCells,WeakEnd,WeakCell,node_apart,one_preserves
from pcc.proof.gc_weak_candidate_query import weak_bit,actual_hit_selected
from pcc.proof.gc_weak_candidate_query_source import weak_candidate_query
from pcc.proof.gc_late_candidate_rows_source import late_target_row,late_target_rows
from pcc.proof.gc_final_weak_target_absent import mentions,points_at,target_pointer,just_cleared,keep_absent,TerminalAbsent


# Actual query and store result, including a current physical target word.
def zero_answer(out:Out[Int])->Bool:
    match out:
        case Done(_,answer):return answer==nonneg(0)
        case _:return False


def actual_late_row(w:World,m:Memory,collecting:Nat,wr:Nat,target:Ptr,hit:Bool,word:Eq[m.heap(wr)(16),Link(target)],
        query:Eq[weak_candidate_query(w,m,Global(collecting),target),Done(m,one_if(hit))])->Eq[
            late_target_row(w,m,collecting,wr),Done(clear_target(m,wr,hit),Tt())]:
    match target,hit:
        case Null(),False:return step(reads_ptr(m,At(wr,0),16,target,word),Refl())
        case Tagged(_),False:return step(reads_ptr(m,At(wr,0),16,target,word),Refl())
        case Null(),True:
            clash:Eq[True,False]=cong(zero_answer,query)
            return impossible(clash)
        case Tagged(_),True:
            clash:Eq[True,False]=cong(zero_answer,query)
            return impossible(clash)
        case At(_,_),False:return step(reads_ptr(m,At(wr,0),16,target,word),step(query,Refl()))
        case Global(_),False:return step(reads_ptr(m,At(wr,0),16,target,word),step(query,Refl()))
        case At(_,_),True:return step(reads_ptr(m,At(wr,0),16,target,word),step(query,stores_link(m,At(wr,16),target,Null(),word)))
        case Global(_),True:return step(reads_ptr(m,At(wr,0),16,target,word),step(query,stores_link(m,At(wr,16),target,Null(),word)))


class Queries[w:World,collecting:Nat,rows:list[Nat],m:Memory,end:Memory](Data):pass


@dataclass(frozen=True)
class QueriesEnd[w:World,collecting:Nat,m:Memory](Queries[w,collecting,[],m,m]):pass


@dataclass(frozen=True)
class QueryRow[w:World,collecting:Nat,wr:Nat,rest:list[Nat],m:Memory,end:Memory](Queries[w,collecting,[wr,*rest],m,end]):
    target:Ptr
    hit:Bool
    word:Eq[m.heap(wr)(16),Link(target)]
    result:Eq[weak_candidate_query(w,m,Global(collecting),target),Done(m,one_if(hit))]
    more:Queries[w,collecting,rest,clear_target(m,wr,hit),end]


def query_rows_run(w:World,collecting:Nat,rows:list[Nat],m:Memory,end:Memory,h:Queries[w,collecting,rows,m,end])->Eq[
        late_target_rows(w,m,collecting,rows),Done(end,Tt())]:
    match rows,h:
        case [],QueriesEnd():return Refl()
        case [wr,*rest],QueryRow(target,hit,word,result,more):return step(actual_late_row(w,m,collecting,wr,target,hit,word,result),
            query_rows_run(w,collecting,rest,clear_target(m,wr,hit),end,more))


class ArmedTarget[w:World,k:Layout,m:Memory,collecting:Nat,v:Nat](Data):pass


@dataclass(frozen=True)
class TargetArmed[w:World,k:Layout,m:Memory,collecting:Nat,v:Nat](ArmedTarget[w,k,m,collecting,v]):
    index:Indexed[w,k]
    known:Eq[k.tracked(v),True]
    active:Int
    collecting_word:Eq[cell(m,Global(collecting),0),Count(active)]
    running:Eq[active==nonneg(0),False]
    flags:Flags
    owner:Eq[m.heap(k.node(v))(0),Link(At(v,0))]
    state:Eq[m.heap(k.node(v))(16),State(flags)]
    marked:Eq[weak_bit(flags),True]


def target_hit(w:World,k:Layout,m:Memory,collecting:Nat,v:Nat,candidate:ArmedTarget[w,k,m,collecting,v])->Eq[
        weak_candidate_query(w,m,Global(collecting),At(v,0)),Done(m,nonneg(1))]:
    match candidate:
        case TargetArmed(index,known,active,word,running,flags,owner,state,marked):return actual_hit_selected(w,m,k,Global(collecting),active,v,flags,
            index,known,word,running,owner,state,marked)


def global_unwritten(m:Memory,wr:Nat,hit:Bool,c:Nat)->Eq[cell(clear_target(m,wr,hit),Global(c),0),cell(m,Global(c),0)]:
    match hit:
        case False:return Refl()
        case True:return Refl()


def armed_after_row(w:World,k:Layout,m:Memory,collecting:Nat,v:Nat,candidate:ArmedTarget[w,k,m,collecting,v],wr:Nat,hit:Bool,
        outside:Eq[k.is_node(wr),False])->ArmedTarget[w,k,clear_target(m,wr,hit),collecting,v]:
    match candidate:
        case TargetArmed(index,known,active,word,running,flags,owner,state,marked):
            apart=node_apart(k,k.node(v),wr,node_is_node(index,v,known),outside)
            return TargetArmed(index,known,active,trans(global_unwritten(m,wr,hit,collecting),word),running,flags,
                trans(one_preserves(m,wr,hit,k.node(v),0,apart),owner),
                trans(one_preserves(m,wr,hit,k.node(v),16,apart),state),marked)


def target_pointer_equal(p:Ptr,v:Nat,yes:Eq[same_ptr(p,At(v,0)),True])->Eq[p,At(v,0)]:
    match p:
        case Null():return impossible(yes)
        case Tagged(_):return impossible(yes)
        case Global(_):return impossible(yes)
        case At(b,o):
            same_o=nat_eq_true(o,0,band_left(o==0,b==v,yes))
            same_b=nat_eq_true(b,v,band_right(o==0,b==v,yes))
            match same_b,same_o:
                case Refl(),Refl():return Refl()


def one_answer(bit:Bool,m:Memory,same:Eq[Done(m,one_if(bit)),Done(m,nonneg(1))])->Eq[bit,True]:
    match bit:
        case True:return Refl()
        case False:
            clash:Eq[True,False]=cong(zero_answer,same)
            return impossible(clash)


def actual_hit_at(w:World,k:Layout,m:Memory,collecting:Nat,v:Nat,candidate:ArmedTarget[w,k,m,collecting,v],wr:Nat,target:Ptr,hit:Bool,
        word:Eq[m.heap(wr)(16),Link(target)],query:Eq[weak_candidate_query(w,m,Global(collecting),target),Done(m,one_if(hit))],
        points:Eq[points_at(m,wr,v),True])->Eq[hit,True]:
    matched=trans(sym(cong(lambda c:same_ptr(target_pointer(c),At(v,0)),word)),points)
    same=target_pointer_equal(target,v,matched)
    return one_answer(hit,m,trans(sym(query),trans(cong(lambda p:weak_candidate_query(w,m,Global(collecting),p),same),
        target_hit(w,k,m,collecting,v,candidate))))


def query_rows_keep_absent(w:World,collecting:Nat,rows:list[Nat],m:Memory,end:Memory,h:Queries[w,collecting,rows,m,end],wr:Nat,v:Nat,
        no:Eq[points_at(m,wr,v),False])->Eq[points_at(end,wr,v),False]:
    match rows,h:
        case [],QueriesEnd():return no
        case [row,*rest],QueryRow(_,hit,_,_,more):return query_rows_keep_absent(w,collecting,rest,clear_target(m,row,hit),end,more,wr,v,
            keep_absent(m,row,wr,v,hit,no))


def actual_late_absent(w:World,k:Layout,collecting:Nat,rows:list[Nat],m:Memory,end:Memory,h:Queries[w,collecting,rows,m,end],
        physical:WeakCells[k,rows],v:Nat,candidate:ArmedTarget[w,k,m,collecting,v],wr:Nat,member:Eq[mentions(rows,wr),True])->Eq[
            points_at(end,wr,v),False]:
    match rows,h,physical:
        case [],QueriesEnd(),WeakEnd():return impossible(member)
        case [row,*rest],QueryRow(target,hit,word,query,more),WeakCell(outside,tail):
            after=clear_target(m,row,hit)
            match look(points_at(m,wr,v)):
                case Inr(no):return query_rows_keep_absent(w,collecting,rest,after,end,more,wr,v,keep_absent(m,row,wr,v,hit,no))
                case Inl(yes):
                    match look(wr==row):
                        case Inl(same):
                            match nat_eq_true(wr,row,same):
                                case Refl():return query_rows_keep_absent(w,collecting,rest,after,end,more,wr,v,
                                    just_cleared(m,wr,v,hit,actual_hit_at(w,k,m,collecting,v,candidate,wr,target,hit,word,query,yes)))
                        case Inr(other):
                            tail_member:Eq[mentions([row,*rest],wr),mentions(rest,wr)]=rewrite(other,Refl())
                            rest_member:Eq[mentions(rest,wr),True]=trans(sym(tail_member),member)
                            return actual_late_absent(w,k,collecting,rest,after,end,more,tail,v,
                                armed_after_row(w,k,m,collecting,v,candidate,row,hit,outside),wr,rest_member)


def actual_queries_target_absence(w:World,k:Layout,collecting:Nat,rows:list[Nat],m:Memory,end:Memory,h:Queries[w,collecting,rows,m,end],
        physical:WeakCells[k,rows],v:Nat,candidate:ArmedTarget[w,k,m,collecting,v])->And[
            Eq[late_target_rows(w,m,collecting,rows),Done(end,Tt())],TerminalAbsent(end,rows,v)]:
    return Both(query_rows_run(w,collecting,rows,m,end,h),lambda wr:lambda member:actual_late_absent(w,k,collecting,rows,m,end,h,physical,v,candidate,wr,member))


# The exact actual query history itself supplies the node frame consumed by
# the rechecked Ready theorem. Only genuinely auxiliary restore/diagnostics
# still carry their explicit physical frames.
from pcc.proof.memory import Cell,bind
from pcc.proof.late_weakref import Late,LateDone


def query_rows_node_frame(w:World,k:Layout,collecting:Nat,rows:list[Nat],m:Memory,end:Memory,h:Queries[w,collecting,rows,m,end],
        physical:WeakCells[k,rows],b:Nat,o:Nat,known:Eq[k.is_node(b),True])->Eq[end.heap(b)(o),m.heap(b)(o)]:
    match rows,h,physical:
        case [],QueriesEnd(),WeakEnd():return Refl()
        case [row,*rest],QueryRow(_,hit,_,_,more),WeakCell(outside,tail):return trans(
            query_rows_node_frame(w,k,collecting,rest,clear_target(m,row,hit),end,more,tail,b,o,known),
            one_preserves(m,row,hit,b,o,node_apart(k,b,row,known,outside)))


def late_query_program(w:World,m:Memory,collecting:Nat,rows:list[Nat],aux:Fn[Memory,Out[Unit]])->Out[Unit]:
    return bind(late_target_rows(w,m,collecting,rows),lambda after:lambda _:aux(after))


def actual_late_queries(w:World,k:Layout,collecting:Nat,rows:list[Nat],start:Memory,cleared:Memory,after:Memory,
        history:Queries[w,collecting,rows,start,cleared],physical:WeakCells[k,rows],aux:Fn[Memory,Out[Unit]],
        observed:Eq[aux(cleared),Done(after,Tt())],frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[k.is_node(b),True],Eq[after.heap(b)(o),cleared.heap(b)(o)]]]])->Late[
            k,start,late_query_program(w,start,collecting,rows,aux)]:
    ending=step(query_rows_run(w,collecting,rows,start,cleared,history),observed)
    return LateDone(after,ending,lambda b:lambda o:lambda known:trans(frame(b)(o)(known),
        query_rows_node_frame(w,k,collecting,rows,start,cleared,history,physical,b,o,known)))


# Observe the actual NULL-ended next chain, not a guessed row list. Each
# target store is at 16, and cannot change any physical next link at 40.
from pcc.proof.runtime import suc
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_late_candidate_rows_source import late_target_walk


class ChainWords[m:Memory,head:Ptr,rows:list[Nat]](Data):pass


@dataclass(frozen=True)
class ChainNull[m:Memory](ChainWords[m,Null(),[]]):pass


@dataclass(frozen=True)
class ChainWord[m:Memory,wr:Nat,rows:list[Nat]](ChainWords[m,At(wr,0),[wr,*rows]]):
    following:Ptr
    word:Eq[m.heap(wr)(40),Link(following)]
    tail:ChainWords[m,following,rows]


def chain_length(rows:list[Nat])->Nat:
    match rows:
        case []:return 0
        case [_,*tail]:return suc(chain_length(tail))


def next_unwritten(m:Memory,wr:Nat,hit:Bool,q:Nat)->Eq[clear_target(m,wr,hit).heap(q)(40),m.heap(q)(40)]:
    match hit:
        case False:return Refl()
        case True:return Refl()


def chain_after_target(m:Memory,head:Ptr,rows:list[Nat],chain:ChainWords[m,head,rows],wr:Nat,hit:Bool)->ChainWords[
        clear_target(m,wr,hit),head,rows]:
    match rows,chain:
        case [],ChainNull():return ChainNull()
        case [q,*rest],ChainWord(following,word,tail):return ChainWord(following,trans(next_unwritten(m,wr,hit,q),word),
            chain_after_target(m,following,rest,tail,wr,hit))


def actual_late_walk(w:World,collecting:Nat,rows:list[Nat],head:Ptr,m:Memory,end:Memory,h:Queries[w,collecting,rows,m,end],
        chain:ChainWords[m,head,rows],spare:Nat)->Eq[late_target_walk(spare+suc(chain_length(rows)),w,m,collecting,head),Done(end,Tt())]:
    match rows,h,chain:
        case [],QueriesEnd(),ChainNull():return Refl()
        case [wr,*rest],QueryRow(target,hit,word,result,more),ChainWord(following,next_word,tail):
            after=clear_target(m,wr,hit)
            next:Eq[after.heap(wr)(40),Link(following)]=trans(next_unwritten(m,wr,hit,wr),next_word)
            return step(actual_late_row(w,m,collecting,wr,target,hit,word,result),step(reads_ptr(after,At(wr,0),40,following,next),
                actual_late_walk(w,collecting,rest,following,after,end,more,chain_after_target(m,following,rest,tail,wr,hit),spare)))


def actual_late_walk_absent(w:World,k:Layout,collecting:Nat,rows:list[Nat],head:Ptr,m:Memory,end:Memory,h:Queries[w,collecting,rows,m,end],
        chain:ChainWords[m,head,rows],physical:WeakCells[k,rows],v:Nat,candidate:ArmedTarget[w,k,m,collecting,v],spare:Nat)->And[
            Eq[late_target_walk(spare+suc(chain_length(rows)),w,m,collecting,head),Done(end,Tt())],TerminalAbsent(end,rows,v)]:
    return Both(actual_late_walk(w,collecting,rows,head,m,end,h,chain,spare),actual_queries_target_absence(w,k,collecting,rows,m,end,h,physical,v,candidate).right)


# The physical head comes from the source's actual late-head global word.
# The auxiliary action covers the source tail-out/diagnostics/restore/close
# operations (with an observed ending and all required node frames).
from pcc.proof.memory import load_ptr,as_ptr


def late_walk_program(w:World,m:Memory,collecting:Nat,late_head:Nat,fuel:Nat,aux:Fn[Memory,Out[Unit]])->Out[Unit]:
    return bind(load_ptr(m,Global(late_head),0),lambda image:lambda head:
        bind(late_target_walk(fuel,w,image,collecting,head),lambda after:lambda _:aux(after)))


def actual_late_walk_frame(w:World,k:Layout,collecting:Nat,late_head:Nat,rows:list[Nat],start:Memory,head:Ptr,cleared:Memory,after:Memory,
        head_word:Eq[cell(start,Global(late_head),0),Link(head)],chain:ChainWords[start,head,rows],history:Queries[w,collecting,rows,start,cleared],
        physical:WeakCells[k,rows],spare:Nat,aux:Fn[Memory,Out[Unit]],observed:Eq[aux(cleared),Done(after,Tt())],
        frame:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[k.is_node(b),True],Eq[after.heap(b)(o),cleared.heap(b)(o)]]]])->Late[
            k,start,late_walk_program(w,start,collecting,late_head,spare+suc(chain_length(rows)),aux)]:
    lookup:Eq[load_ptr(start,Global(late_head),0),Done(start,head)]=cong(lambda word:as_ptr(start,word),head_word)
    ended=step(lookup,step(actual_late_walk(w,collecting,rows,head,start,cleared,history,chain,spare),observed))
    return LateDone(after,ended,lambda b:lambda o:lambda known:trans(frame(b)(o)(known),
        query_rows_node_frame(w,k,collecting,rows,start,cleared,history,physical,b,o,known)))
