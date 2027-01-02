"""Actual disabled weak clear diagnostics do not change the memory image."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,nonneg
from pcc.proof.prelude import Eq,Refl,Tt,cong
from pcc.proof.memory import Memory,Ptr,Global,Count,Done,cell,as_count,load_number
from pcc.proof.collector_refinement import step
from pcc.proof.gc_weak_diagnostic_off_source import diagnostic_fast_off,weak_clear_diagnostic_off


def actual_fast_off(m:Memory,fast_state:Nat,word:Eq[cell(m,Global(fast_state),0),Count(nonneg(0))])->Eq[
        diagnostic_fast_off(m,fast_state),Done(m,Tt())]:
    read:Eq[load_number(m,Global(fast_state),0),Done(m,nonneg(0))]=cong(lambda c:as_count(m,c),word)
    return step(read,Refl())


def actual_weak_diagnostic_off(m:Memory,target:Ptr,fast_state:Nat,tag:Int,tag_word:Eq[cell(m,target,8),Count(tag)],
        word:Eq[cell(m,Global(fast_state),0),Count(nonneg(0))])->Eq[weak_clear_diagnostic_off(m,target,fast_state),Done(m,Tt())]:
    read:Eq[load_number(m,target,8),Done(m,tag)]=cong(lambda c:as_count(m,c),tag_word)
    return step(read,actual_fast_off(m,fast_state,word))


# The actual source hit logging branch is now integrated, not a free
# memory-equivalence step. The caller supplies only the actual readable
# object tag and currently disabled fast-state global word.
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Fn,Data,suc,impossible
from pcc.proof.prelude import Unit,sym,trans
from pcc.proof.memory import World,At,Null,Tagged,Link,Out
from pcc.proof.collector_refinement import reads_ptr,one_if
from pcc.proof.root_transfer import stores_link
from pcc.proof.gc_weak_candidate_query_source import weak_candidate_query
from pcc.proof.gc_late_candidate_rows import Queries,QueryRow,QueriesEnd,ChainWords,ChainNull,ChainWord,chain_length,global_unwritten,zero_answer,next_unwritten,chain_after_target,actual_late_row
from pcc.proof.gc_late_candidate_rows_source import late_target_row
from pcc.proof.late_weakref_source import clear_target
from pcc.proof.gc_weak_diagnostic_off_source import late_row_diag_off,late_walk_diag_off


def row_diag_off(w:World,m:Memory,collecting:Nat,fast_state:Nat,wr:Nat,target:Ptr,hit:Bool,word:Eq[m.heap(wr)(16),Link(target)],
        query:Eq[weak_candidate_query(w,m,Global(collecting),target),Done(m,one_if(hit))],tag:Int,
        tag_if_hit:Fn[Eq[hit,True],Eq[cell(clear_target(m,wr,hit),target,8),Count(tag)]],
        fast:Eq[cell(m,Global(fast_state),0),Count(nonneg(0))])->Eq[late_row_diag_off(w,m,collecting,fast_state,At(wr,0)),Done(clear_target(m,wr,hit),Tt())]:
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
        case At(_,_),True:return step(reads_ptr(m,At(wr,0),16,target,word),step(query,step(stores_link(m,At(wr,16),target,Null(),word),
            actual_weak_diagnostic_off(clear_target(m,wr,True),target,fast_state,tag,tag_if_hit(Refl()),trans(global_unwritten(m,wr,True,fast_state),fast)))))
        case Global(_),True:return step(reads_ptr(m,At(wr,0),16,target,word),step(query,step(stores_link(m,At(wr,16),target,Null(),word),
            actual_weak_diagnostic_off(clear_target(m,wr,True),target,fast_state,tag,tag_if_hit(Refl()),trans(global_unwritten(m,wr,True,fast_state),fast)))))


def projected_row_identical(w:World,m:Memory,collecting:Nat,fast_state:Nat,wr:Nat,target:Ptr,hit:Bool,word:Eq[m.heap(wr)(16),Link(target)],
        query:Eq[weak_candidate_query(w,m,Global(collecting),target),Done(m,one_if(hit))],tag:Int,
        tag_if_hit:Fn[Eq[hit,True],Eq[cell(clear_target(m,wr,hit),target,8),Count(tag)]],
        fast:Eq[cell(m,Global(fast_state),0),Count(nonneg(0))])->Eq[late_row_diag_off(w,m,collecting,fast_state,At(wr,0)),late_target_row(w,m,collecting,wr)]:
    return trans(row_diag_off(w,m,collecting,fast_state,wr,target,hit,word,query,tag,tag_if_hit,fast),sym(actual_late_row(w,m,collecting,wr,target,hit,word,query)))


class DiagQueries[w:World,collecting:Nat,rows:list[Nat],m:Memory,end:Memory](Data):pass


@dataclass(frozen=True)
class DiagEnd[w:World,collecting:Nat,m:Memory](DiagQueries[w,collecting,[],m,m]):pass


@dataclass(frozen=True)
class DiagRow[w:World,collecting:Nat,wr:Nat,rest:list[Nat],m:Memory,end:Memory](DiagQueries[w,collecting,[wr,*rest],m,end]):
    target:Ptr
    hit:Bool
    word:Eq[m.heap(wr)(16),Link(target)]
    query:Eq[weak_candidate_query(w,m,Global(collecting),target),Done(m,one_if(hit))]
    tag:Int
    readable:Fn[Eq[hit,True],Eq[cell(clear_target(m,wr,hit),target,8),Count(tag)]]
    more:DiagQueries[w,collecting,rest,clear_target(m,wr,hit),end]


def erase_diagnostics(w:World,collecting:Nat,rows:list[Nat],m:Memory,end:Memory,h:DiagQueries[w,collecting,rows,m,end])->Queries[w,collecting,rows,m,end]:
    match rows,h:
        case [],DiagEnd():return QueriesEnd()
        case [wr,*rest],DiagRow(target,hit,word,query,_,_,more):return QueryRow(target,hit,word,query,
            erase_diagnostics(w,collecting,rest,clear_target(m,wr,hit),end,more))


def actual_late_walk_diag_off(w:World,collecting:Nat,fast_state:Nat,rows:list[Nat],head:Ptr,m:Memory,end:Memory,
        h:DiagQueries[w,collecting,rows,m,end],chain:ChainWords[m,head,rows],
        fast:Eq[cell(m,Global(fast_state),0),Count(nonneg(0))],spare:Nat)->Eq[
            late_walk_diag_off(spare+suc(chain_length(rows)),w,m,collecting,fast_state,head),Done(end,Tt())]:
    match rows,h,chain:
        case [],DiagEnd(),ChainNull():return Refl()
        case [wr,*rest],DiagRow(target,hit,word,query,tag,readable,more),ChainWord(following,next_word,tail):
            after=clear_target(m,wr,hit)
            return step(row_diag_off(w,m,collecting,fast_state,wr,target,hit,word,query,tag,readable,fast),
                step(reads_ptr(after,At(wr,0),40,following,trans(next_unwritten(m,wr,hit,wr),next_word)),
                    actual_late_walk_diag_off(w,collecting,fast_state,rest,following,after,end,more,chain_after_target(m,following,rest,tail,wr,hit),
                        trans(global_unwritten(m,wr,hit,fast_state),fast),spare)))


from pcc.proof.gc_late_candidate_rows import actual_late_walk
from pcc.proof.gc_late_candidate_rows_source import late_target_walk


def diagnostic_projection_identical(w:World,collecting:Nat,fast_state:Nat,rows:list[Nat],head:Ptr,m:Memory,end:Memory,
        h:DiagQueries[w,collecting,rows,m,end],chain:ChainWords[m,head,rows],
        fast:Eq[cell(m,Global(fast_state),0),Count(nonneg(0))],spare:Nat)->Eq[
            late_walk_diag_off(spare+suc(chain_length(rows)),w,m,collecting,fast_state,head),
            late_target_walk(spare+suc(chain_length(rows)),w,m,collecting,head)]:
    return trans(actual_late_walk_diag_off(w,collecting,fast_state,rows,head,m,end,h,chain,fast,spare),
        sym(actual_late_walk(w,collecting,rows,head,m,end,erase_diagnostics(w,collecting,rows,m,end,h),chain,spare)))
