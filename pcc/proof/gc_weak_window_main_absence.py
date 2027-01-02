"""Bind early main-target absence and preserve it while the window is open.

The actual early main/bucket clear writes NULL to each hit target. For a
fixed final-dead candidate, exact old-row coverage/hit and actual source
identity are still premises. Successful new refs enter only the late
chain while the window is open; the current only retarget caller has an
identity comparison, so no retarget is performed. Exact old target-word
frames across allocations, removals and callback actions remain explicit.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,Pi,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr,trans,sym,subst
from pcc.proof.memory import Memory,Ptr,Null,Tagged,Global,At
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_refinement import look
from pcc.proof.gc_weak_window_routing_source import new_main,new_late,call_retargets,early_target_scan
from pcc.proof.gc_final_weak_target_absent import TerminalAbsent,mentions,points_at,scan_keeps_absent,scan_clears_hit,absence_frame,keep_absent
from pcc.proof.late_weakref_source import clear_target


def nonmoving_no_retarget(target:Ptr)->Eq[call_retargets(target),False]:
    match target:
        case Null():return Refl()
        case Tagged(n):return rewrite(nat_eq_refl(n),Refl())
        case Global(n):return rewrite(nat_eq_refl(n),Refl())
        case At(b,o):return rewrite(nat_eq_refl(b),rewrite(nat_eq_refl(o),Refl()))


def open_routes_late(main:list[Nat],late:list[Nat],wr:Nat,windows:Int,active:Eq[windows==nonneg(0),False])->And[
        Eq[new_main(main,wr,windows),main],Eq[new_late(late,wr,windows),[wr,*late]]]:
    return Both(rewrite(active,Refl()),rewrite(active,Refl()))


def early_absent_at(m:Memory,scanned:list[Nat],hit:Fn[Nat,Bool],target:Nat,ref:Nat,
        covered:Fn[Eq[points_at(m,ref,target),True],And[Eq[mentions(scanned,ref),True],Eq[hit(ref),True]]])->Eq[
            points_at(early_target_scan(m,scanned,hit),ref,target),False]:
    match look(points_at(m,ref,target)):
        case Inr(no):return scan_keeps_absent(m,scanned,hit,ref,target,no)
        case Inl(yes):
            admitted=covered(yes)
            return scan_clears_hit(m,scanned,hit,ref,target,admitted.left,admitted.right)


def early_main_absence(m:Memory,main:list[Nat],scanned:list[Nat],hit:Fn[Nat,Bool],target:Nat,
        coverage:Pi[Nat,lambda ref:Fn[Eq[mentions(main,ref),True],Eq[points_at(m,ref,target),True],
            And[Eq[mentions(scanned,ref),True],Eq[hit(ref),True]]]])->TerminalAbsent(early_target_scan(m,scanned,hit),main,target):
    return lambda ref:lambda member:early_absent_at(m,scanned,hit,target,ref,lambda yes:coverage(ref)(member)(yes))


def open_creation_preserves_main(m:Memory,after:Memory,main:list[Nat],late:list[Nat],wr:Nat,windows:Int,target:Nat,
        active:Eq[windows==nonneg(0),False],prior:TerminalAbsent(m,main,target),
        frame:Pi[Nat,lambda ref:Fn[Eq[mentions(main,ref),True],Eq[after.heap(ref)(16),m.heap(ref)(16)]]])->And[
            TerminalAbsent(after,new_main(main,wr,windows),target),Eq[new_late(late,wr,windows),[wr,*late]]]:
    routed=open_routes_late(main,late,wr,windows,active)
    return Both(subst(lambda rows:TerminalAbsent(after,rows,target),sym(routed.left),absence_frame(m,after,main,target,prior,frame)),routed.right)


def target_clear_preserves_main(m:Memory,main:list[Nat],wr:Nat,target:Nat,prior:TerminalAbsent(m,main,target))->TerminalAbsent(clear_target(m,wr,True),main,target):
    return lambda ref:lambda member:keep_absent(m,wr,ref,target,True,prior(ref)(member))


# At actual final restore only previous/next weakref links are written;
# they cannot alter target@16. The raw hash/allocator/diagnostic frame
# is separate, not inferred from the link operation's name.
from dataclasses import dataclass
from pcc.proof.runtime import Data
from pcc.proof.prelude import List,Nil,Cons
from pcc.proof.weak_metadata_source import Edit,Write,Prev,Next,apply_metadata,apply_edit


class RelinkOnly[edits:List[Edit]](Data):pass


@dataclass(frozen=True)
class RelinkEnd(RelinkOnly[Nil()]):pass


@dataclass(frozen=True)
class RelinkPrev[b:Nat,value:Ptr,rest:List[Edit]](RelinkOnly[Cons(Write(b,Prev(),value),rest)]):
    more:RelinkOnly[rest]


@dataclass(frozen=True)
class RelinkNext[b:Nat,value:Ptr,rest:List[Edit]](RelinkOnly[Cons(Write(b,Next(),value),rest)]):
    more:RelinkOnly[rest]


def target_relink_frame(m:Memory,edits:List[Edit],only:RelinkOnly[edits],ref:Nat)->Eq[apply_metadata(m,edits).heap(ref)(16),m.heap(ref)(16)]:
    match edits,only:
        case Nil(),RelinkEnd():return Refl()
        case Cons(e,rest),RelinkPrev(more):return trans(target_relink_frame(apply_edit(m,e),rest,more,ref),Refl())
        case Cons(e,rest),RelinkNext(more):return trans(target_relink_frame(apply_edit(m,e),rest,more,ref),Refl())


def restore_keeps_target_words(m:Memory,after:Memory,edits:List[Edit],only:RelinkOnly[edits],
        raw:Pi[Nat,lambda ref:Eq[after.heap(ref)(16),apply_metadata(m,edits).heap(ref)(16)]])->Pi[Nat,lambda ref:Eq[after.heap(ref)(16),m.heap(ref)(16)]]:
    return lambda ref:trans(raw(ref),target_relink_frame(m,edits,only,ref))
