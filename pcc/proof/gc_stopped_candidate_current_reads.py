"""Reconstruct actual post-clear candidate Reads from its original Reads.

Role-one words are NULL because their actual Ready-selected source
event occurred, and NULL was preserved through the actual suffix.
Other nonweak slots retain their physical words under the admitted
source frames. The surviving child list is precisely the base_words
partition of the *same* original Reads, rather than an independently
observed new reference list. A reached candidate keeps all its old
Reads under the corresponding actual frame. The subsequent forced
base/free history transports only candidate survivors' Reads.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Bool,Fn,Pi,Type,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Just,Inl,Inr,trans
from pcc.proof.memory import Memory,At,Field,Slot,Null,Link
from pcc.proof.collection import Member,First,Later
from pcc.proof.integer import int_eq_true
from pcc.proof.collector_refinement import Layout,Reads,NoSlots,Weak,Plain,Strong,look
from pcc.proof.collector_dispose import Deal,Ready,doomed
from pcc.proof.gc_disposal_slot_partition import base_words
from pcc.proof.gc_ready_stopped_visit_inventory import ready_clear_visits
from pcc.proof.gc_stopped_overlay_finite_history import Context,Point,AtPoint,History,Cut,history_visits
from pcc.proof.gc_stopped_history_retained_word import ProtectedHistory,frame_read_word,history_preserves_reads
from pcc.proof.gc_stopped_null_history import ClearAdmission,actual_ready_owned_word_null
from pcc.proof.gc_deferred_queue_physical_rows import QueueRow


def OwnedNull(m:Memory,slots:List[Slot])->Type:
    return Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Member[Field(At(b,o),nonneg(1)),slots],Eq[m.heap(b)(o),Link(Null())]]]]


def OtherFrame(before:Memory,after:Memory,slots:List[Slot])->Type:
    return Pi[Nat,lambda b:Pi[Nat,lambda o:Pi[Int,lambda role:Fn[Member[Field(At(b,o),role),slots],
        Eq[role==nonneg(1),False],Eq[role==nonneg(3),False],Eq[after.heap(b)(o),before.heap(b)(o)]]]]]


def tail_null(m:Memory,slot:Slot,rest:List[Slot],nulls:OwnedNull(m,Cons(slot,rest)))->OwnedNull(m,rest):
    return lambda b:lambda o:lambda member:nulls(b)(o)(Later(member))


def tail_frame(before:Memory,after:Memory,slot:Slot,rest:List[Slot],frame:OtherFrame(before,after,Cons(slot,rest)))->OtherFrame(before,after,rest):
    return lambda b:lambda o:lambda role:lambda member:lambda other:lambda strong:frame(b)(o)(role)(Later(member))(other)(strong)


def cleared_owned_reads(k:Layout,before:Memory,after:Memory,slots:List[Slot],refs:List[Nat],reads:Reads[k,before,slots,refs],
        nulls:OwnedNull(after,slots),frame:OtherFrame(before,after,slots))->Reads[
            k,after,slots,base_words(k,before,slots,refs,reads)]:
    match slots,refs,reads:
        case Nil(),Nil(),NoSlots():return NoSlots()
        case Cons(Field(place,role),rest),_,Weak(weak,more):
            return Weak(weak,cleared_owned_reads(k,before,after,rest,refs,more,
                tail_null(after,Field(place,role),rest,nulls),tail_frame(before,after,Field(place,role),rest,frame)))
        case Cons(Field(At(b,o),role),rest),_,Plain(q,strong,apart,word,plain,more):
            tail=cleared_owned_reads(k,before,after,rest,refs,more,
                tail_null(after,Field(At(b,o),role),rest,nulls),tail_frame(before,after,Field(At(b,o),role),rest,frame))
            match look(role==nonneg(1)):
                case Inl(yes):
                    match int_eq_true(role,nonneg(1),yes):
                        case Refl():return Plain(Null(),strong,apart,nulls(b)(o)(First()),Refl(),tail)
                case Inr(no):
                    return Plain(q,strong,apart,trans(frame(b)(o)(role)(First())(no)(strong),word),plain,tail)
        case Cons(Field(At(b,o),role),rest),Cons(child,kids),Strong(strong,apart,word,more):
            tail=cleared_owned_reads(k,before,after,rest,kids,more,
                tail_null(after,Field(At(b,o),role),rest,nulls),tail_frame(before,after,Field(At(b,o),role),rest,frame))
            match look(role==nonneg(1)):
                case Inl(yes):
                    match int_eq_true(role,nonneg(1),yes):
                        case Refl():return Plain(Null(),strong,apart,nulls(b)(o)(First()),Refl(),tail)
                case Inr(no):
                    return rewrite(no,Strong(strong,apart,trans(frame(b)(o)(role)(First())(no)(strong),word),tail))


def OwnedAdmission(c:Context,a:Point,z:Point,h:History[c,a,z],slots:List[Slot])->Type:
    return Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Member[Field(At(b,o),nonneg(1)),slots],ClearAdmission(c,a,z,h,b,o)]]]


def OtherAdmission(c:Context,a:Point,z:Point,h:History[c,a,z],slots:List[Slot])->Type:
    return Pi[Nat,lambda b:Pi[Nat,lambda o:Pi[Int,lambda role:Fn[Member[Field(At(b,o),role),slots],
        Eq[role==nonneg(1),False],Eq[role==nonneg(3),False],ProtectedHistory(c,a,z,h,b,o)]]]]


def AllAdmission(c:Context,a:Point,z:Point,h:History[c,a,z],slots:List[Slot])->Type:
    return Pi[Nat,lambda b:Pi[Nat,lambda o:Pi[Int,lambda role:Fn[Member[Field(At(b,o),role),slots],
        Eq[role==nonneg(3),False],ProtectedHistory(c,a,z,h,b,o)]]]]


def actual_doomed_candidate_reads(d:Deal,r:Ready[d],c:Context,a:Point,z:Point,h:History[c,a,z],
        order:Eq[history_visits(c,a,z,h),ready_clear_visits(d,r)],cut:Cut(c,a),u:Nat,member:Member[Just(u),d.items],dying:Eq[doomed(d,u),True],
        reads:Reads[d.j.s.k,a.memory,d.j.s.w.slots_of(At(u,0)),d.refs(u)],
        owned:OwnedAdmission(c,a,z,h,d.j.s.w.slots_of(At(u,0))),retained:OtherAdmission(c,a,z,h,d.j.s.w.slots_of(At(u,0))) )->Reads[
            d.j.s.k,z.memory,d.j.s.w.slots_of(At(u,0)),base_words(d.j.s.k,a.memory,d.j.s.w.slots_of(At(u,0)),d.refs(u),reads)]:
    slots=d.j.s.w.slots_of(At(u,0))
    nulls:OwnedNull(z.memory,slots)=lambda b:lambda o:lambda selected:actual_ready_owned_word_null(d,r,c,a,z,h,order,cut,u,member,dying,b,o,selected,owned(b)(o)(selected))
    frame:OtherFrame(a.memory,z.memory,slots)=(lambda b:lambda o:lambda role:lambda selected:lambda other:lambda strong:
        frame_read_word(d.j.s.k,c,a,z,h,cut,slots,d.refs(u),reads,b,o,role,selected,strong,retained(b)(o)(role)(selected)(other)(strong)))
    return cleared_owned_reads(d.j.s.k,a.memory,z.memory,slots,d.refs(u),reads,nulls,frame)


def candidate_refs(d:Deal,m:Memory,u:Nat,reads:Reads[d.j.s.k,m,d.j.s.w.slots_of(At(u,0)),d.refs(u)])->List[Nat]:
    return base_words(d.j.s.k,m,d.j.s.w.slots_of(At(u,0)),d.refs(u),reads) if doomed(d,u) else d.refs(u)


def actual_candidate_clear_reads(d:Deal,r:Ready[d],c:Context,a:Point,z:Point,h:History[c,a,z],
        order:Eq[history_visits(c,a,z,h),ready_clear_visits(d,r)],cut:Cut(c,a),u:Nat,member:Member[Just(u),d.items],
        reads:Reads[d.j.s.k,a.memory,d.j.s.w.slots_of(At(u,0)),d.refs(u)],
        owned:Fn[Eq[doomed(d,u),True],OwnedAdmission(c,a,z,h,d.j.s.w.slots_of(At(u,0)))],
        retained:Fn[Eq[doomed(d,u),True],OtherAdmission(c,a,z,h,d.j.s.w.slots_of(At(u,0)))],
        reached:Fn[Eq[doomed(d,u),False],AllAdmission(c,a,z,h,d.j.s.w.slots_of(At(u,0)))])->Reads[
            d.j.s.k,z.memory,d.j.s.w.slots_of(At(u,0)),candidate_refs(d,a.memory,u,reads)]:
    match look(doomed(d,u)):
        case Inl(dying):return rewrite(dying,actual_doomed_candidate_reads(d,r,c,a,z,h,order,cut,u,member,dying,reads,owned(dying),retained(dying)))
        case Inr(alive):return rewrite(alive,history_preserves_reads(d.j.s.k,c,a,z,h,cut,d.j.s.w.slots_of(At(u,0)),d.refs(u),reads,reached(alive)))


def actual_candidate_final_reads(d:Deal,r:Ready[d],c:Context,a:Point,mid:Point,clear:History[c,a,mid],
        order:Eq[history_visits(c,a,mid,clear),ready_clear_visits(d,r)],cut:Cut(c,a),u:Nat,member:Member[Just(u),d.items],
        reads:Reads[d.j.s.k,a.memory,d.j.s.w.slots_of(At(u,0)),d.refs(u)],
        owned:Fn[Eq[doomed(d,u),True],OwnedAdmission(c,a,mid,clear,d.j.s.w.slots_of(At(u,0)))],
        retained:Fn[Eq[doomed(d,u),True],OtherAdmission(c,a,mid,clear,d.j.s.w.slots_of(At(u,0)))],
        reached:Fn[Eq[doomed(d,u),False],AllAdmission(c,a,mid,clear,d.j.s.w.slots_of(At(u,0)))],
        c2:Context,f:Fn[Nat,Nat],late:List[QueueRow],kids:List[Nat],z:Point,bases:History[c2,AtPoint(f,mid.memory,late,kids),z],
        base_cut:Cut(c2,AtPoint(f,mid.memory,late,kids)),stays:Eq[d.j.freed(u),False],
        keep:AllAdmission(c2,AtPoint(f,mid.memory,late,kids),z,bases,d.j.s.w.slots_of(At(u,0))))->Reads[
            d.j.s.k,z.memory,d.j.s.w.slots_of(At(u,0)),candidate_refs(d,a.memory,u,reads)]:
    first=actual_candidate_clear_reads(d,r,c,a,mid,clear,order,cut,u,member,reads,owned,retained,reached)
    return history_preserves_reads(d.j.s.k,c2,AtPoint(f,mid.memory,late,kids),z,bases,base_cut,d.j.s.w.slots_of(At(u,0)),candidate_refs(d,a.memory,u,reads),first,keep)
