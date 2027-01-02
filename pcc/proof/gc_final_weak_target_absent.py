"""Final late weak-target stores exclude the same terminal callback target.

The actual late scan only clears target word 16. For a fixed final-dead
allocation, every ref in its admitted complete late chain whose physical
target matches must have a positive final candidate predicate. Thus all
those target words are absent after the scan, even with repeated rows.
A separately admitted ordinary stream already lacks that target (the
remaining early-pass/new-ref routing correspondence). With actual
restore frame and exact directory/fallback filtering, terminal callback
selection is empty. No callback acquisition or return count is invented.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr,trans,sym,cong
from pcc.proof.memory import Memory,Ptr,Cell,Link,Null,At,same_ptr
from pcc.proof.collector_refinement import look,or_right,bor_left
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.root_transfer import put_away,put_here
from pcc.proof.late_weakref_source import clear_target,late_scan
from pcc.proof.lists import append,kept,kept_append,length
from pcc.proof.weak_directory_selection_source import select
from pcc.proof.weak_directory_selection import directory_or_fallback,when_disabled
from pcc.proof.terminal_weakref_custody_source import prepare,detach_all,queues,holds


def mentions(rows:list[Nat],ref:Nat)->Bool:
    match rows:
        case []:return False
        case [row,*rest]:return ref==row or mentions(rest,ref)


def target_pointer(word:Cell)->Ptr:
    match word:
        case Link(p):return p
        case _:return Null()


def points_at(m:Memory,wr:Nat,target:Nat)->Bool:
    return same_ptr(target_pointer(m.heap(wr)(16)),At(target,0))


def null_has_no_target(m:Memory,wr:Nat,target:Nat,word:Eq[m.heap(wr)(16),Link(Null())])->Eq[points_at(m,wr,target),False]:
    return cong(lambda old:same_ptr(target_pointer(old),At(target,0)),word)


def just_cleared(m:Memory,wr:Nat,target:Nat,hit:Bool,yes:Eq[hit,True])->Eq[points_at(clear_target(m,wr,hit),wr,target),False]:
    return rewrite(yes,null_has_no_target(clear_target(m,wr,True),wr,target,put_here(m,wr,16,Link(Null()))))


def keep_absent(m:Memory,row:Nat,wr:Nat,target:Nat,hit:Bool,prior:Eq[points_at(m,wr,target),False])->Eq[points_at(clear_target(m,row,hit),wr,target),False]:
    match hit:
        case False:return prior
        case True:
            match look(wr==row):
                case Inl(yes):
                    match nat_eq_true(wr,row,yes):
                        case Refl():return just_cleared(m,wr,target,True,Refl())
                case Inr(other):
                    frame=put_away(m,row,16,Link(Null()),wr,16,rewrite(other,Refl()))
                    return trans(cong(lambda word:same_ptr(target_pointer(word),At(target,0)),frame),prior)


def scan_keeps_absent(m:Memory,rows:list[Nat],hit:Fn[Nat,Bool],wr:Nat,target:Nat,
        prior:Eq[points_at(m,wr,target),False])->Eq[points_at(late_scan(m,rows,hit),wr,target),False]:
    match rows:
        case []:return prior
        case [row,*rest]:return scan_keeps_absent(clear_target(m,row,hit(row)),rest,hit,wr,target,keep_absent(m,row,wr,target,hit(row),prior))


def scan_clears_hit(m:Memory,rows:list[Nat],hit:Fn[Nat,Bool],wr:Nat,target:Nat,member:Eq[mentions(rows,wr),True],yes:Eq[hit(wr),True])->Eq[
        points_at(late_scan(m,rows,hit),wr,target),False]:
    match rows:
        case []:return impossible(member)
        case [row,*rest]:
            match look(wr==row):
                case Inl(same):
                    match nat_eq_true(wr,row,same):
                        case Refl():return scan_keeps_absent(clear_target(m,wr,hit(wr)),rest,hit,wr,target,just_cleared(m,wr,target,hit(wr),yes))
                case Inr(other):
                    tail:Eq[mentions([row,*rest],wr),mentions(rest,wr)]=rewrite(other,Refl())
                    return scan_clears_hit(clear_target(m,row,hit(row)),rest,hit,wr,target,trans(sym(tail),member),yes)


def post_late_absent(m:Memory,rows:list[Nat],hit:Fn[Nat,Bool],target:Nat,wr:Nat,member:Eq[mentions(rows,wr),True],
        final_hit:Fn[Eq[points_at(m,wr,target),True],Eq[hit(wr),True]])->Eq[points_at(late_scan(m,rows,hit),wr,target),False]:
    match look(points_at(m,wr,target)):
        case Inr(no):return scan_keeps_absent(m,rows,hit,wr,target,no)
        case Inl(yes):return scan_clears_hit(m,rows,hit,wr,target,member,final_hit(yes))


def terminal_test(m:Memory,target:Nat,eligible:Fn[Nat,Bool],wr:Nat)->Bool:return points_at(m,wr,target) and eligible(wr)


def TerminalAbsent(m:Memory,rows:list[Nat],target:Nat)->Type:
    return Pi[Nat,lambda wr:Fn[Eq[mentions(rows,wr),True],Eq[points_at(m,wr,target),False]]]


def absent_terminal_filter(m:Memory,rows:list[Nat],target:Nat,eligible:Fn[Nat,Bool],absent:TerminalAbsent(m,rows,target))->Eq[
        kept(rows,lambda wr:terminal_test(m,target,eligible,wr)),[]]:
    match rows:
        case []:return Refl()
        case [row,*rest]:
            member:Eq[mentions([row,*rest],row),True]=bor_left(row==row,mentions(rest,row),nat_eq_refl(row))
            no:Eq[terminal_test(m,target,eligible,row),False]=rewrite(absent(row)(member),Refl())
            return rewrite(no,absent_terminal_filter(m,rest,target,eligible,lambda wr:lambda here:
                absent(wr)(or_right(wr==row,mentions(rest,wr),here))))


def late_target_absent(m:Memory,rows:list[Nat],hit:Fn[Nat,Bool],target:Nat,
        final_hit:Pi[Nat,lambda wr:Fn[Eq[mentions(rows,wr),True],Eq[points_at(m,wr,target),True],Eq[hit(wr),True]]])->TerminalAbsent(late_scan(m,rows,hit),rows,target):
    return lambda wr:lambda member:post_late_absent(m,rows,hit,target,wr,member,lambda yes:final_hit(wr)(member)(yes))


def absence_frame(m:Memory,after:Memory,rows:list[Nat],target:Nat,absent:TerminalAbsent(m,rows,target),
        frame:Pi[Nat,lambda wr:Fn[Eq[mentions(rows,wr),True],Eq[after.heap(wr)(16),m.heap(wr)(16)]]])->TerminalAbsent(after,rows,target):
    return lambda wr:lambda member:trans(cong(lambda word:same_ptr(target_pointer(word),At(target,0)),frame(wr)(member)),absent(wr)(member))


def actual_selection_projection(main:list[Nat],late:list[Nat],bucket:list[Nat],enabled:Bool,test:Fn[Nat,Bool],
        exact:Fn[Eq[enabled,True],Eq[kept(bucket,test),kept(main,test)]])->Eq[select(main,late,bucket,enabled,test),kept(append(late,main),test)]:
    match enabled:
        case False:return when_disabled(main,late,bucket,test)
        case True:return directory_or_fallback(main,late,bucket,True,test,exact(Refl()))


def terminal_empty(m:Memory,main:list[Nat],late:list[Nat],bucket:list[Nat],enabled:Bool,target:Nat,eligible:Fn[Nat,Bool],
        main_absent:TerminalAbsent(m,main,target),late_absent:TerminalAbsent(m,late,target),
        index_exact:Fn[Eq[enabled,True],Eq[kept(bucket,lambda wr:terminal_test(m,target,eligible,wr)),kept(main,lambda wr:terminal_test(m,target,eligible,wr))]])->Eq[
            select(main,late,bucket,enabled,lambda wr:terminal_test(m,target,eligible,wr)),[]]:
    test:Fn[Nat,Bool]=lambda wr:terminal_test(m,target,eligible,wr)
    actual=actual_selection_projection(main,late,bucket,enabled,test,index_exact)
    return trans(actual,trans(kept_append(late,main,test),trans(cong(lambda xs:append(xs,kept(main,test)),
        absent_terminal_filter(m,late,target,eligible,late_absent)),absent_terminal_filter(m,main,target,eligible,main_absent))))


def no_terminal_callback_credit(m:Memory,main:list[Nat],late:list[Nat],bucket:list[Nat],enabled:Bool,target:Nat,eligible:Fn[Nat,Bool],
        main_absent:TerminalAbsent(m,main,target),late_absent:TerminalAbsent(m,late,target),
        index_exact:Fn[Eq[enabled,True],Eq[kept(bucket,lambda wr:terminal_test(m,target,eligible,wr)),kept(main,lambda wr:terminal_test(m,target,eligible,wr))]])->And[
            Eq[queues(detach_all(prepare(length(select(main,late,bucket,enabled,lambda wr:terminal_test(m,target,eligible,wr)))))),0],
            Eq[holds(detach_all(prepare(length(select(main,late,bucket,enabled,lambda wr:terminal_test(m,target,eligible,wr)))))),0]]:
    none=terminal_empty(m,main,late,bucket,enabled,target,eligible,main_absent,late_absent,index_exact)
    return rewrite(none,Both(Refl(),Refl()))


def final_restored_selection(m:Memory,after:Memory,rows:list[Nat],ordinary:list[Nat],hit:Fn[Nat,Bool],target:Nat,
        eligible:Fn[Nat,Bool],bucket:list[Nat],enabled:Bool,
        final_hit:Pi[Nat,lambda wr:Fn[Eq[mentions(rows,wr),True],Eq[points_at(m,wr,target),True],Eq[hit(wr),True]]],
        restore_frame:Pi[Nat,lambda wr:Fn[Eq[mentions(rows,wr),True],Eq[after.heap(wr)(16),late_scan(m,rows,hit).heap(wr)(16)]]],
        ordinary_absent:TerminalAbsent(after,ordinary,target),
        index_exact:Fn[Eq[enabled,True],Eq[kept(bucket,lambda wr:terminal_test(after,target,eligible,wr)),kept(append(rows,ordinary),lambda wr:terminal_test(after,target,eligible,wr))]])->Eq[
            select(append(rows,ordinary),[],bucket,enabled,lambda wr:terminal_test(after,target,eligible,wr)),[]]:
    # Source's final restore prepends this exact former late stream, and
    # empties the late list. Directory records may be stale, but the
    # actual target equality is part of the selection predicate.
    test:Fn[Nat,Bool]=lambda wr:terminal_test(after,target,eligible,wr)
    all_late=absence_frame(late_scan(m,rows,hit),after,rows,target,late_target_absent(m,rows,hit,target,final_hit),restore_frame)
    selected=actual_selection_projection(append(rows,ordinary),[],bucket,enabled,test,index_exact)
    return trans(selected,trans(kept_append(rows,ordinary,test),trans(cong(lambda xs:append(xs,kept(ordinary,test)),
        absent_terminal_filter(after,rows,target,eligible,all_late)),absent_terminal_filter(after,ordinary,target,eligible,ordinary_absent))))
