"""No managed writes, callback holds or target stores on actual absent scans.

Each finite walk uses the actual physical head, target and next Link
words. It reaches NULL and cannot evaluate the matching branch. With
both physical rosters target-absent, the directory-disabled four scans
preserve the exact input memory. Lock/pending stack pair and the
possibly nonempty directory-enabled retirement remain separate.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Data,suc,rewrite
from pcc.proof.prelude import Eq,Refl,Tt,Unit,cong,sym,trans
from pcc.proof.memory import Memory,Ptr,At,Global,Link,Done,cell,load_ptr,same_ptr,as_ptr
from pcc.proof.collector_refinement import reads_ptr,step,bor_left,or_right,otherwise
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.gc_late_candidate_rows import ChainWords,ChainNull,ChainWord,chain_length
from pcc.proof.gc_final_weak_target_absent import TerminalAbsent,mentions,points_at,target_pointer
from pcc.proof.gc_terminal_absent_walk_source import absent_scan,absent_directory_disabled


class TargetWords[m:Memory,rows:list[Nat]](Data):pass


@dataclass(frozen=True)
class TargetsEnd[m:Memory](TargetWords[m,[]]):pass


@dataclass(frozen=True)
class TargetWord[m:Memory,wr:Nat,rest:list[Nat]](TargetWords[m,[wr,*rest]]):
    value:Ptr
    word:Eq[m.heap(wr)(16),Link(value)]
    more:TargetWords[m,rest]


def terminal_scan_absent(m:Memory,head:Ptr,rows:list[Nat],chain:ChainWords[m,head,rows],targets:TargetWords[m,rows],v:Nat,
        absent:TerminalAbsent(m,rows,v),spare:Nat)->Eq[absent_scan(spare+suc(chain_length(rows)),m,head,At(v,0)),Done(m,Tt())]:
    match rows,chain,targets:
        case [],ChainNull(),TargetsEnd():return Refl()
        case [wr,*rest],ChainWord(following,next_word,tail),TargetWord(value,word,more):
            member:Eq[mentions([wr,*rest],wr),True]=bor_left(wr==wr,mentions(rest,wr),nat_eq_refl(wr))
            no:Eq[same_ptr(value,At(v,0)),False]=trans(sym(cong(lambda c:same_ptr(target_pointer(c),At(v,0)),word)),absent(wr)(member))
            read_next=reads_ptr(m,At(wr,0),40,following,next_word)
            rest_run=terminal_scan_absent(m,following,rest,tail,more,v,lambda q:lambda here:absent(q)(or_right(q==wr,mentions(rest,q),here)),spare)
            return step(reads_ptr(m,At(wr,0),16,value,word),otherwise(no,step(read_next,rest_run)))


def global_head(m:Memory,slot:Nat,head:Ptr,word:Eq[cell(m,Global(slot),0),Link(head)])->Eq[load_ptr(m,Global(slot),0),Done(m,head)]:
    return cong(lambda raw:as_ptr(m,raw),word)


def directory_off_terminal_frame(m:Memory,late_global:Nat,main_global:Nat,late:Ptr,main:Ptr,late_rows:list[Nat],main_rows:list[Nat],
        late_word:Eq[cell(m,Global(late_global),0),Link(late)],main_word:Eq[cell(m,Global(main_global),0),Link(main)],
        late_chain:ChainWords[m,late,late_rows],main_chain:ChainWords[m,main,main_rows],late_targets:TargetWords[m,late_rows],main_targets:TargetWords[m,main_rows],
        v:Nat,late_absence:TerminalAbsent(m,late_rows,v),main_absence:TerminalAbsent(m,main_rows,v),spare:Nat)->Eq[
            absent_directory_disabled(m,late_global,main_global,spare+suc(chain_length(late_rows)),spare+suc(chain_length(main_rows)),At(v,0)),Done(m,Tt())]:
    late_run=terminal_scan_absent(m,late,late_rows,late_chain,late_targets,v,late_absence,spare)
    main_run=terminal_scan_absent(m,main,main_rows,main_chain,main_targets,v,main_absence,spare)
    return step(global_head(m,late_global,late,late_word),step(late_run,step(global_head(m,main_global,main,main_word),
        step(main_run,step(global_head(m,main_global,main,main_word),step(main_run,late_run))))))


# Actual late queries also derive the final physical Link-word roster;
# it is not necessary to independently re-observe every cleared target.
from pcc.proof.runtime import Bool,Fn,Pi
from pcc.proof.prelude import Inl,Inr
from pcc.proof.memory import Null
from pcc.proof.collector_refinement import look
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.late_weakref_source import clear_target
from pcc.proof.gc_late_candidate_rows import Queries,QueriesEnd,QueryRow
from pcc.proof.memory import World
from pcc.proof.lists import append


class TargetLink[m:Memory,wr:Nat](Data):pass


@dataclass(frozen=True)
class ActualTargetLink[m:Memory,wr:Nat](TargetLink[m,wr]):
    value:Ptr
    word:Eq[m.heap(wr)(16),Link(value)]


def link_after_clear(m:Memory,q:Nat,b:Nat,hit:Bool,link:TargetLink[m,q])->TargetLink[clear_target(m,b,hit),q]:
    match hit,link:
        case False,ActualTargetLink(value,word):return ActualTargetLink(value,word)
        case True,ActualTargetLink(value,word):
            match look(q==b):
                case Inl(same):
                    match nat_eq_true(q,b,same):
                        case Refl():return ActualTargetLink(Null(),put_here(m,b,16,Link(Null())))
                case Inr(other):return ActualTargetLink(value,trans(put_away(m,b,16,Link(Null()),q,16,rewrite(other,Refl())),word))


def queries_keep_link(w:World,collecting:Nat,rows:list[Nat],m:Memory,end:Memory,h:Queries[w,collecting,rows,m,end],q:Nat,
        link:TargetLink[m,q])->TargetLink[end,q]:
    match rows,h:
        case [],QueriesEnd():return link
        case [wr,*rest],QueryRow(_,hit,_,_,more):return queries_keep_link(w,collecting,rest,clear_target(m,wr,hit),end,more,q,link_after_clear(m,q,wr,hit,link))


def actual_queries_target_words(w:World,collecting:Nat,rows:list[Nat],m:Memory,end:Memory,h:Queries[w,collecting,rows,m,end])->TargetWords[end,rows]:
    match rows,h:
        case [],QueriesEnd():return TargetsEnd()
        case [wr,*rest],QueryRow(value,hit,word,_,more):
            preserved=queries_keep_link(w,collecting,rest,clear_target(m,wr,hit),end,more,wr,
                link_after_clear(m,wr,wr,hit,ActualTargetLink(value,word)))
            return TargetWord(preserved.value,preserved.word,actual_queries_target_words(w,collecting,rest,clear_target(m,wr,hit),end,more))


def framed_targets(m:Memory,end:Memory,rows:list[Nat],original:TargetWords[m,rows],
        frame:Pi[Nat,lambda q:Fn[Eq[mentions(rows,q),True],Eq[end.heap(q)(16),m.heap(q)(16)]]])->TargetWords[end,rows]:
    match rows,original:
        case [],TargetsEnd():return TargetsEnd()
        case [wr,*rest],TargetWord(value,word,more):
            member:Eq[mentions([wr,*rest],wr),True]=bor_left(wr==wr,mentions(rest,wr),nat_eq_refl(wr))
            return TargetWord(value,trans(frame(wr)(member),word),framed_targets(m,end,rest,more,
                lambda q:lambda here:frame(q)(or_right(q==wr,mentions(rest,q),here))))


def joined_targets(m:Memory,a:list[Nat],b:list[Nat],first:TargetWords[m,a],rest:TargetWords[m,b])->TargetWords[m,append(a,b)]:
    match a,first:
        case [],TargetsEnd():return rest
        case [wr,*tail],TargetWord(value,word,more):return TargetWord(value,word,joined_targets(m,tail,b,more,rest))
