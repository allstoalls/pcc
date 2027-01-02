"""Conditional exact source link visits, not latency or a benchmark.

With physically complete NULL-ended target-absent ordinary/late lists,
actual directory-disabled terminal invalidation performs two walks of
each list. The proof counts one target-read/next-read pair per visited
row; callback/clear/diagnostic matching arms do not run. Directory on,
lock cost, raw pair custody and real scheduling time are separate.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,suc,linear
from pcc.proof.prelude import Eq,Refl,cong,sym,trans
from pcc.proof.memory import Memory,Ptr,At,Global,Link,Done,cell,same_ptr
from pcc.proof.collector_refinement import reads_ptr,step,bor_left,or_right,otherwise
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.gc_late_candidate_rows import ChainWords,ChainNull,ChainWord,chain_length
from pcc.proof.gc_final_weak_target_absent import TerminalAbsent,mentions,target_pointer
from pcc.proof.gc_terminal_absent_walk import TargetWords,TargetsEnd,TargetWord,global_head
from pcc.proof.gc_terminal_scan_work_source import counted_absent_scan,counted_directory_disabled


def absent_scan_link_visits(m:Memory,head:Ptr,rows:list[Nat],chain:ChainWords[m,head,rows],targets:TargetWords[m,rows],v:Nat,
        absent:TerminalAbsent(m,rows,v),spare:Nat)->Eq[
            counted_absent_scan(spare+suc(chain_length(rows)),m,head,At(v,0)),Done(m,chain_length(rows))]:
    match rows,chain,targets:
        case [],ChainNull(),TargetsEnd():return Refl()
        case [wr,*rest],ChainWord(following,next_word,tail),TargetWord(value,word,more):
            member:Eq[mentions([wr,*rest],wr),True]=bor_left(wr==wr,mentions(rest,wr),nat_eq_refl(wr))
            no:Eq[same_ptr(value,At(v,0)),False]=trans(sym(cong(lambda c:same_ptr(target_pointer(c),At(v,0)),word)),absent(wr)(member))
            next_run=absent_scan_link_visits(m,following,rest,tail,more,v,lambda q:lambda here:absent(q)(or_right(q==wr,mentions(rest,q),here)),spare)
            return step(reads_ptr(m,At(wr,0),16,value,word),otherwise(no,step(reads_ptr(m,At(wr,0),40,following,next_word),step(next_run,Refl()))))


def actual_directory_disabled_link_visits(m:Memory,late_global:Nat,main_global:Nat,late:Ptr,main:Ptr,late_rows:list[Nat],main_rows:list[Nat],
        late_word:Eq[cell(m,Global(late_global),0),Link(late)],main_word:Eq[cell(m,Global(main_global),0),Link(main)],
        late_chain:ChainWords[m,late,late_rows],main_chain:ChainWords[m,main,main_rows],late_targets:TargetWords[m,late_rows],main_targets:TargetWords[m,main_rows],
        v:Nat,late_absence:TerminalAbsent(m,late_rows,v),main_absence:TerminalAbsent(m,main_rows,v),spare:Nat)->Eq[
            counted_directory_disabled(m,late_global,main_global,spare+suc(chain_length(late_rows)),spare+suc(chain_length(main_rows)),At(v,0)),
                Done(m,2*(chain_length(late_rows)+chain_length(main_rows)))]:
    late_run=absent_scan_link_visits(m,late,late_rows,late_chain,late_targets,v,late_absence,spare)
    main_run=absent_scan_link_visits(m,main,main_rows,main_chain,main_targets,v,main_absence,spare)
    raw:Eq[counted_directory_disabled(m,late_global,main_global,spare+suc(chain_length(late_rows)),spare+suc(chain_length(main_rows)),At(v,0)),
                Done(m,chain_length(late_rows)+chain_length(main_rows)+chain_length(main_rows)+chain_length(late_rows))]=step(global_head(m,late_global,late,late_word),
        step(late_run,step(global_head(m,main_global,main,main_word),step(main_run,step(global_head(m,main_global,main,main_word),step(main_run,step(late_run,Refl())))))))
    cost:Eq[chain_length(late_rows)+chain_length(main_rows)+chain_length(main_rows)+chain_length(late_rows),2*(chain_length(late_rows)+chain_length(main_rows))]=linear()
    return trans(raw,cong(lambda n:Done(m,n),cost))


# Conditional repeated source scans with the same complete unaffected
# physical lists. Every actual projected terminal call is admitted absent
# for its own target. The resulting 2*W*D is link-visit work, not whole
# collector pause time (other interleaved free/registry/control effects
# and the actual preservation of these lists still require admission).
from dataclasses import dataclass
from pcc.proof.runtime import Data
from pcc.proof.gc_terminal_scan_work_source import counted_repeat_disabled


class RepeatedAbsent[m:Memory,late:list[Nat],main:list[Nat],targets:list[Nat]](Data):pass


@dataclass(frozen=True)
class AllAbsentEnd[m:Memory,late:list[Nat],main:list[Nat]](RepeatedAbsent[m,late,main,[]]):pass


@dataclass(frozen=True)
class AllAbsentNext[m:Memory,late:list[Nat],main:list[Nat],v:Nat,rest:list[Nat]](RepeatedAbsent[m,late,main,[v,*rest]]):
    late_absent:TerminalAbsent(m,late,v)
    main_absent:TerminalAbsent(m,main,v)
    more:RepeatedAbsent[m,late,main,rest]


def repeated_link_visits(m:Memory,late_global:Nat,main_global:Nat,late:Ptr,main:Ptr,late_rows:list[Nat],main_rows:list[Nat],
        late_word:Eq[cell(m,Global(late_global),0),Link(late)],main_word:Eq[cell(m,Global(main_global),0),Link(main)],
        late_chain:ChainWords[m,late,late_rows],main_chain:ChainWords[m,main,main_rows],late_targets:TargetWords[m,late_rows],main_targets:TargetWords[m,main_rows],
        targets:list[Nat],all_absent:RepeatedAbsent[m,late_rows,main_rows,targets],spare:Nat)->Eq[
            counted_repeat_disabled(m,late_global,main_global,spare+suc(chain_length(late_rows)),spare+suc(chain_length(main_rows)),targets),
                Done(m,(2*(chain_length(late_rows)+chain_length(main_rows)))*chain_length(targets))]:
    match targets,all_absent:
        case [],AllAbsentEnd():return Refl()
        case [v,*rest],AllAbsentNext(late_absent,main_absent,more):return step(
            actual_directory_disabled_link_visits(m,late_global,main_global,late,main,late_rows,main_rows,late_word,main_word,late_chain,main_chain,
                late_targets,main_targets,v,late_absent,main_absent,spare),
            step(repeated_link_visits(m,late_global,main_global,late,main,late_rows,main_rows,late_word,main_word,late_chain,main_chain,
                late_targets,main_targets,rest,more,spare),Refl()))
