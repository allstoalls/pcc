"""Actual fast provenance positives agree with the complete stable query.

The source projection consumes a single stopped snapshot. The unlocked
index answers are positive-only: a zero never excludes an owner. The
proof requires positive observations to imply the respective exact
locked lookup; each provenance source's actual live-membership witness
is still a separate source-to-heap obligation.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat,Int,Fn,Pi,nonneg,rewrite,impossible,suc
from pcc.proof.prelude import Eq,Refl,Cons,Nil,List,Inl,Inr,trans,sym,cong
from pcc.proof.memory import World,Memory,Ptr,Out,Done,Fault,Unfinished,is_null,is_tagged,same_ptr,bind
from pcc.proof.collector_refinement import look,step
from pcc.proof.collection import or_left,or_right,or_cases
from pcc.proof.managed_provenance_source import Provenance,pointer_is_managed_no_lock,pcc_gc_pointer_is_managed

def invalid(o:Ptr)->Bool:
    return is_null(o) or is_tagged(o)

def bit(hit:Bool)->Int:
    return nonneg(1) if hit else nonneg(0)

def exact_flags(s:Provenance,o:Ptr)->List[Bool]:
    return Cons(same_ptr(o, s.none),Cons(same_ptr(o, s.not_implemented),Cons(same_ptr(o, s.ellipsis),Cons(same_ptr(o, s.empty_tuple),Cons(same_ptr(o, s.yes),Cons(same_ptr(o, s.no),Cons(s.granule == nonneg(1),Cons(not s.managed_contains == nonneg(0),Cons(not is_null(s.object_found),Cons(not s.type_value == nonneg(0),Nil()))))))))))

def fast_flags(s:Provenance,o:Ptr)->List[Bool]:
    return Cons(s.granule == nonneg(1),Cons(not s.object_seen == nonneg(0),Cons(not s.managed_seen == nonneg(0),Cons(same_ptr(o, s.none),Cons(same_ptr(o, s.yes),Cons(same_ptr(o, s.no),Cons(same_ptr(o, s.not_implemented),Cons(same_ptr(o, s.ellipsis),Cons(same_ptr(o, s.empty_tuple),Nil())))))))))

def any_hit(flags:List[Bool])->Bool:
    match flags:
        case Nil():return False
        case Cons(hit,rest):return hit or any_hit(rest)

def flag_at(flags:List[Bool],i:Nat)->Bool:
    match flags,i:
        case Nil(),_:return False
        case Cons(hit,_),0:return hit
        case Cons(_,rest),_:return flag_at(rest,i-1)

def exact(s:Provenance,o:Ptr)->Bool:
    return any_hit(exact_flags(s,o))

def attempt(m:Memory,flags:List[Bool],fallback:Out[Int])->Out[Int]:
    match flags:
        case Nil():return fallback
        case Cons(hit,rest):return Done(m,nonneg(1)) if hit else attempt(m,rest,fallback)

def attempt_any(m:Memory,flags:List[Bool],fallback:Out[Int])->Eq[
        attempt(m,flags,fallback),Done(m,nonneg(1)) if any_hit(flags) else fallback]:
    match flags:
        case Nil():return Refl()
        case Cons(hit,rest):
            match hit:
                case True:return Refl()
                case False:return attempt_any(m,rest,fallback)

def attempt_value(m:Memory,flags:List[Bool])->Eq[
        attempt(m,flags,Done(m,nonneg(0))),Done(m,bit(any_hit(flags)))]:
    match flags:
        case Nil():return Refl()
        case Cons(hit,rest):
            match hit:
                case True:return Refl()
                case False:return attempt_value(m,rest)

def actual_locked_valid(w:World,m:Memory,o:Ptr,s:Provenance,valid:Eq[invalid(o),False])->Eq[
        pointer_is_managed_no_lock(w,m,o,s),Done(m,bit(exact(s,o)))]:
    return rewrite(valid,attempt_value(m,exact_flags(s,o)))

def locked_done(w:World,m:Memory,o:Ptr,s:Provenance)->Out[Int]:
    return bind(pointer_is_managed_no_lock(w,m,o,s),lambda next:lambda value:Done(next,value))

def locked_done_exact(w:World,m:Memory,o:Ptr,s:Provenance,valid:Eq[invalid(o),False])->Eq[
        locked_done(w,m,o,s),Done(m,bit(exact(s,o)))]:
    return step(actual_locked_valid(w,m,o,s,valid),Refl())

# The generated fast singleton expression uses nested short-circuit
# source binds. Split its six actual predicate observations in order.
def actual_fast_valid(w:World,m:Memory,o:Ptr,s:Provenance,valid:Eq[invalid(o),False])->Eq[
        pcc_gc_pointer_is_managed(w,m,o,s),
        attempt(m,fast_flags(s,o),locked_done(w,m,o,s))]:
    match look(same_ptr(o,s.none)):
        case Inl(a):return rewrite(valid,rewrite(a,Refl()))
        case Inr(a):
            match look(same_ptr(o,s.yes)):
                case Inl(b):return rewrite(valid,rewrite(a,rewrite(b,Refl())))
                case Inr(b):
                    match look(same_ptr(o,s.no)):
                        case Inl(c):return rewrite(valid,rewrite(a,rewrite(b,rewrite(c,Refl()))))
                        case Inr(c):
                            match look(same_ptr(o,s.not_implemented)):
                                case Inl(d):return rewrite(valid,rewrite(a,rewrite(b,rewrite(c,rewrite(d,Refl())))))
                                case Inr(d):
                                    match look(same_ptr(o,s.ellipsis)):
                                        case Inl(e):return rewrite(valid,rewrite(a,rewrite(b,rewrite(c,rewrite(d,rewrite(e,Refl()))))))
                                        case Inr(e):
                                            match look(same_ptr(o,s.empty_tuple)):
                                                case Inl(f):return rewrite(valid,rewrite(a,rewrite(b,rewrite(c,rewrite(d,rewrite(e,rewrite(f,Refl())))))))
                                                case Inr(f):return rewrite(valid,rewrite(a,rewrite(b,rewrite(c,rewrite(d,rewrite(e,rewrite(f,Refl())))))))

def any_from_slot(flags:List[Bool],i:Nat,hit:Eq[flag_at(flags,i),True])->Eq[any_hit(flags),True]:
    match flags,i:
        case Nil(),_:return impossible(hit)
        case Cons(head,rest),0:return or_left(head,any_hit(rest),hit)
        case Cons(head,rest),_:return or_right(head,any_hit(rest),any_from_slot(rest,i-1,hit))

def transfer_any(flags:List[Bool],goal:Bool,
        mapped:Pi[Nat,lambda i:Fn[Eq[flag_at(flags,i),True],Eq[goal,True]]],
        hit:Eq[any_hit(flags),True])->Eq[goal,True]:
    match flags:
        case Nil():return impossible(hit)
        case Cons(head,rest):
            match or_cases(head,any_hit(rest),hit):
                case Inl(first):return mapped(0)(first)
                case Inr(later):return transfer_any(rest,goal,lambda i:lambda found:mapped(suc(i))(found),later)

def fast_hit_exact(s:Provenance,o:Ptr,i:Nat,
        object_ok:Fn[Eq[not(s.object_seen==nonneg(0)),True],Eq[not is_null(s.object_found),True]],
        managed_ok:Fn[Eq[not(s.managed_seen==nonneg(0)),True],Eq[not(s.managed_contains==nonneg(0)),True]],
        hit:Eq[flag_at(fast_flags(s,o),i),True])->Eq[exact(s,o),True]:
    match i:
        case 0:return any_from_slot(exact_flags(s,o),6,hit)
        case 1:return any_from_slot(exact_flags(s,o),8,object_ok(hit))
        case 2:return any_from_slot(exact_flags(s,o),7,managed_ok(hit))
        case 3:return any_from_slot(exact_flags(s,o),0,hit)
        case 4:return any_from_slot(exact_flags(s,o),4,hit)
        case 5:return any_from_slot(exact_flags(s,o),5,hit)
        case 6:return any_from_slot(exact_flags(s,o),1,hit)
        case 7:return any_from_slot(exact_flags(s,o),2,hit)
        case 8:return any_from_slot(exact_flags(s,o),3,hit)
        case _:return impossible(hit)

def stable_exact(w:World,m:Memory,o:Ptr,s:Provenance,valid:Eq[invalid(o),False],
        object_ok:Fn[Eq[not(s.object_seen==nonneg(0)),True],Eq[not is_null(s.object_found),True]],
        managed_ok:Fn[Eq[not(s.managed_seen==nonneg(0)),True],Eq[not(s.managed_contains==nonneg(0)),True]])->Eq[
        pcc_gc_pointer_is_managed(w,m,o,s),Done(m,bit(exact(s,o)))]:
    model=trans(actual_fast_valid(w,m,o,s,valid),
        attempt_any(m,fast_flags(s,o),locked_done(w,m,o,s)))
    match look(any_hit(fast_flags(s,o))):
        case Inr(miss):return trans(model,rewrite(miss,locked_done_exact(w,m,o,s,valid)))
        case Inl(hit):
            proved=transfer_any(fast_flags(s,o),exact(s,o),
                lambda i:lambda found:fast_hit_exact(s,o,i,object_ok,managed_ok,found),hit)
            return trans(model,rewrite(hit,rewrite(proved,Refl())))

def value_only_rejected(w:World,m:Memory,o:Ptr,s:Provenance,invalid_value:Eq[invalid(o),True])->Eq[
        pcc_gc_pointer_is_managed(w,m,o,s),Done(m,nonneg(0))]:
    return rewrite(invalid_value,Refl())

# The exact provenance sources are kept separate. In particular an
# unlocked positive cannot turn a foreign raw address into a live object
# without the corresponding exact source membership.
from dataclasses import dataclass
from pcc.proof.runtime import Data

class LiveSources[s:Provenance,o:Ptr,live:Bool](Data):pass
@dataclass(frozen=True)
class LiveReads[s:Provenance,o:Ptr,live:Bool](LiveSources[s,o,live]):
    none:Fn[Eq[same_ptr(o,s.none),True],Eq[live,True]]
    not_implemented:Fn[Eq[same_ptr(o,s.not_implemented),True],Eq[live,True]]
    ellipsis:Fn[Eq[same_ptr(o,s.ellipsis),True],Eq[live,True]]
    empty_tuple:Fn[Eq[same_ptr(o,s.empty_tuple),True],Eq[live,True]]
    yes:Fn[Eq[same_ptr(o,s.yes),True],Eq[live,True]]
    no:Fn[Eq[same_ptr(o,s.no),True],Eq[live,True]]
    granule:Fn[Eq[s.granule==nonneg(1),True],Eq[live,True]]
    managed:Fn[Eq[not(s.managed_contains==nonneg(0)),True],Eq[live,True]]
    object:Fn[Eq[not is_null(s.object_found),True],Eq[live,True]]
    type_value:Fn[Eq[not(s.type_value==nonneg(0)),True],Eq[live,True]]

def exact_hit_live(s:Provenance,o:Ptr,live:Bool,reads:LiveSources[s,o,live],i:Nat,
        hit:Eq[flag_at(exact_flags(s,o),i),True])->Eq[live,True]:
    match i:
        case 0:return reads.none(hit)
        case 1:return reads.not_implemented(hit)
        case 2:return reads.ellipsis(hit)
        case 3:return reads.empty_tuple(hit)
        case 4:return reads.yes(hit)
        case 5:return reads.no(hit)
        case 6:return reads.granule(hit)
        case 7:return reads.managed(hit)
        case 8:return reads.object(hit)
        case 9:return reads.type_value(hit)
        case _:return impossible(hit)

def answer_word(out:Out[Int])->Int:
    match out:
        case Done(_,value):return value
        case _:return nonneg(0)

def bit_positive(m:Memory,b:Bool,positive:Eq[Done(m,bit(b)),Done(m,nonneg(1))])->Eq[b,True]:
    word=cong(answer_word,positive)
    match b:
        case True:return Refl()
        case False:return impossible(word)

def positive_is_live(w:World,m:Memory,o:Ptr,s:Provenance,valid:Eq[invalid(o),False],
        object_ok:Fn[Eq[not(s.object_seen==nonneg(0)),True],Eq[not is_null(s.object_found),True]],
        managed_ok:Fn[Eq[not(s.managed_seen==nonneg(0)),True],Eq[not(s.managed_contains==nonneg(0)),True]],
        live:Bool,reads:LiveSources[s,o,live],positive:Eq[pcc_gc_pointer_is_managed(w,m,o,s),Done(m,nonneg(1))])->Eq[live,True]:
    positive_exact=bit_positive(m,exact(s,o),trans(sym(stable_exact(w,m,o,s,valid,object_ok,managed_ok)),positive))
    return transfer_any(exact_flags(s,o),live,lambda i:lambda hit:exact_hit_live(s,o,live,reads,i,hit),positive_exact)

def exact_member_registered(w:World,m:Memory,o:Ptr,s:Provenance,valid:Eq[invalid(o),False],
        object_ok:Fn[Eq[not(s.object_seen==nonneg(0)),True],Eq[not is_null(s.object_found),True]],
        managed_ok:Fn[Eq[not(s.managed_seen==nonneg(0)),True],Eq[not(s.managed_contains==nonneg(0)),True]],
        i:Nat,hit:Eq[flag_at(exact_flags(s,o),i),True])->Eq[pcc_gc_pointer_is_managed(w,m,o,s),Done(m,nonneg(1))]:
    return trans(stable_exact(w,m,o,s,valid,object_ok,managed_ok),
        cong(lambda b:Done(m,bit(b)),any_from_slot(exact_flags(s,o),i,hit)))

def managed_callback(w:World,snapshots:Fn[Memory,Ptr,Provenance])->Fn[Memory,Ptr,Out[Int]]:
    return lambda m:lambda o:pcc_gc_pointer_is_managed(w,m,o,snapshots(m)(o))

def actual_registered_read(w:World,m:Memory,o:Ptr,snapshots:Fn[Memory,Ptr,Provenance],valid:Eq[invalid(o),False],
        object_ok:Fn[Eq[not(snapshots(m)(o).object_seen==nonneg(0)),True],Eq[not is_null(snapshots(m)(o).object_found),True]],
        managed_ok:Fn[Eq[not(snapshots(m)(o).managed_seen==nonneg(0)),True],Eq[not(snapshots(m)(o).managed_contains==nonneg(0)),True]],
        i:Nat,hit:Eq[flag_at(exact_flags(snapshots(m)(o),o),i),True])->Eq[managed_callback(w,snapshots)(m)(o),Done(m,nonneg(1))]:
    return exact_member_registered(w,m,o,snapshots(m)(o),valid,object_ok,managed_ok,i,hit)
