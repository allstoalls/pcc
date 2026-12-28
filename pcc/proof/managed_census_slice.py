"""Ordered, capacity- and budget-bounded coverage of one stable slice."""
from __future__ import annotations
from pcc.proof.lists import append, dropped, kept, kept_append, length, taken, taken_dropped
from pcc.proof.loops import known
from pcc.proof.managed_census_slice_source import eligible, examined, writes, next_slot, done, start_position
from pcc.proof.prelude import Eq, Refl, Inl, Inr, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, linear, rewrite


def exact_writes(rows: list[Nat],matches: Fn[Nat,Bool],capacity: Nat,budget: Nat) -> Eq[
        writes(rows,matches,capacity,budget),
        kept(taken(rows,examined(rows,matches,capacity,budget)),matches)]:
    match capacity,budget,rows:
        case (0,_,_):
            return Refl()
        case (_,0,_):
            return Refl()
        case (_,_,[]):
            return Refl()
        case (_,_,[obj,*rest]):
            match known(matches(obj)):
                case Inl(hit):
                    return rewrite(hit,rewrite(hit,cong(lambda xs:[obj,*xs],exact_writes(rest,matches,capacity-1,budget-1))))
                case Inr(miss):
                    return rewrite(miss,rewrite(miss,exact_writes(rest,matches,capacity,budget-1)))


def examined_budget(rows: list[Nat],matches: Fn[Nat,Bool],capacity: Nat,budget: Nat) -> Eq[
        examined(rows,matches,capacity,budget)<=budget,True]:
    match capacity,budget,rows:
        case (0,_,_):
            return linear()
        case (_,0,_):
            return Refl()
        case (_,_,[]):
            return linear()
        case (_,_,[obj,*rest]):
            match known(matches(obj)):
                case Inl(hit):
                    return rewrite(hit,linear(examined_budget(rest,matches,capacity-1,budget-1)))
                case Inr(miss):
                    return rewrite(miss,linear(examined_budget(rest,matches,capacity,budget-1)))


def output_capacity(rows: list[Nat],matches: Fn[Nat,Bool],capacity: Nat,budget: Nat) -> Eq[
        length(writes(rows,matches,capacity,budget))<=capacity,True]:
    match capacity,budget,rows:
        case (0,_,_):
            return Refl()
        case (_,0,_):
            return linear()
        case (_,_,[]):
            return linear()
        case (_,_,[obj,*rest]):
            match known(matches(obj)):
                case Inl(hit):
                    return rewrite(hit,linear(output_capacity(rest,matches,capacity-1,budget-1)))
                case Inr(miss):
                    return rewrite(miss,output_capacity(rest,matches,capacity,budget-1))


def examined_length(rows: list[Nat],matches: Fn[Nat,Bool],capacity: Nat,budget: Nat) -> Eq[
        examined(rows,matches,capacity,budget)<=length(rows),True]:
    match capacity,budget,rows:
        case (0,_,_):
            return linear()
        case (_,0,_):
            return linear()
        case (_,_,[]):
            return Refl()
        case (_,_,[obj,*rest]):
            match known(matches(obj)):
                case Inl(hit):
                    return rewrite(hit,linear(examined_length(rest,matches,capacity-1,budget-1)))
                case Inr(miss):
                    return rewrite(miss,linear(examined_length(rest,matches,capacity,budget-1)))


def null_never_matches(required: Bool,excluded: Bool) -> Eq[eligible(False,required,excluded),False]:
    return Refl()


def exact_remaining(rows: list[Nat],matches: Fn[Nat,Bool],capacity: Nat,budget: Nat) -> Eq[
        append(writes(rows,matches,capacity,budget),
               kept(dropped(rows,examined(rows,matches,capacity,budget)),matches)),
        kept(rows,matches)]:
    n=examined(rows,matches,capacity,budget)
    return trans(cong(lambda xs:append(xs,kept(dropped(rows,n),matches)),
                      exact_writes(rows,matches,capacity,budget)),
        trans(sym(kept_append(taken(rows,n),dropped(rows,n),matches)),
              cong(lambda xs:kept(xs,matches),taken_dropped(rows,n))))


def positive_progress(rows: list[Nat],matches: Fn[Nat,Bool],capacity: Nat,budget: Nat,
        c: Eq[0<capacity,True], b: Eq[0<budget,True], more: Eq[0<length(rows),True]) -> Eq[
        0<examined(rows,matches,capacity,budget),True]:
    match capacity,budget,rows:
        case (0,_,_):
            return linear(c)
        case (_,0,_):
            return linear(b)
        case (_,_,[]):
            return linear(more)
        case (_,_,[obj,*rest]):
            match known(matches(obj)):
                case Inl(hit):
                    return rewrite(hit,linear())
                case Inr(miss):
                    return rewrite(miss,linear())


def changed_table_restarts(previous: Nat,current: Nat,slot: Nat,
        changed: Eq[previous==current,False]) -> Eq[start_position(previous,current,slot),0]:
    return rewrite(changed,Refl())


def same_table_keeps_position(previous: Nat,current: Nat,slot: Nat,
        same: Eq[previous==current,True]) -> Eq[start_position(previous,current,slot),slot]:
    return rewrite(same,Refl())


def rebound_exact_remaining(previous: Nat,current: Nat,slot: Nat,rows: list[Nat],
        matches: Fn[Nat,Bool],capacity: Nat,budget: Nat,
        changed: Eq[previous==current,False]) -> Eq[
        append(writes(dropped(rows,start_position(previous,current,slot)),matches,capacity,budget),
        kept(dropped(dropped(rows,start_position(previous,current,slot)),
                examined(dropped(rows,start_position(previous,current,slot)),matches,capacity,budget)),matches)),
        kept(rows,matches)]:
    return rewrite(changed,exact_remaining(rows,matches,capacity,budget))
