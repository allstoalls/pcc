"""Once survives the actual callback revalidation deletion cut.

The captured object identity remains owned; the saved node is only
accepted when the fresh lookup, current owner and hold bit agree.
Revalidation can thus remove rows but cannot introduce an object.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool
from pcc.proof.prelude import Eq, Refl, And, Both, Cons, Nil, List, Just, Nothing, Maybe, cong, sym, trans, subst, Inl, Inr
from pcc.proof.callback_hold_ownership_source import Record, EmptyRecord, Captured, valid, callback_object
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_refinement import look, branch, otherwise

def original_objects(records:List[Record])->List[Maybe[Nat]]:
    match records:
        case Nil(): return Nil()
        case Cons(r,rest): return Cons(callback_object(r),original_objects(rest))

def retained_object(r:Record)->Maybe[Nat]:
    match r:
        case EmptyRecord(): return Nothing()
        case Captured(obj,_,_,_,_,_):
            return Just(obj) if valid(r) else Nothing()

def revalidated_objects(records:List[Record])->List[Maybe[Nat]]:
    match records:
        case Nil(): return Nil()
        case Cons(r,rest): return Cons(retained_object(r),revalidated_objects(rest))

from pcc.proof.collection import or_left, or_right
from pcc.proof.collector_verdict import or_other
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.prelude import absurd
from pcc.proof.callback_hold_ownership import checked_current


def retained_membership(records:List[Record],q:Nat,
        member:Eq[listed(q,revalidated_objects(records)),True])->Eq[listed(q,original_objects(records)),True]:
    match records:
        case Nil(): return absurd(true_is_false(False,member,Refl()))
        case Cons(EmptyRecord(),rest): return retained_membership(rest,q,member)
        case Cons(Captured(obj,saved,current,owner,held,retire),rest):
            match look(valid(Captured(obj,saved,current,owner,held,retire))):
                case Inl(yes):
                    same:Eq[listed(q,revalidated_objects(records)),q==obj or listed(q,revalidated_objects(rest))]=cong(
                        lambda row:listed(q,Cons(row,revalidated_objects(rest))),branch(yes,Refl()))
                    found=trans(sym(same),member)
                    match look(q==obj):
                        case Inl(here):
                            return or_left(q==obj,listed(q,original_objects(rest)),here)
                        case Inr(other):
                            more=or_other(q==obj,listed(q,revalidated_objects(rest)),found,other)
                            return or_right(q==obj,listed(q,original_objects(rest)),retained_membership(rest,q,more))
                case Inr(no):
                    same:Eq[listed(q,revalidated_objects(records)),listed(q,revalidated_objects(rest))]=cong(
                        lambda row:listed(q,Cons(row,revalidated_objects(rest))),otherwise(no,Refl()))
                    return or_right(q==obj,listed(q,original_objects(rest)),
                        retained_membership(rest,q,trans(sym(same),member)))


def absent_stays_absent(records:List[Record],q:Nat,
        no:Eq[listed(q,original_objects(records)),False])->Eq[listed(q,revalidated_objects(records)),False]:
    match look(listed(q,revalidated_objects(records))):
        case Inl(yes):
            return absurd(true_is_false(listed(q,original_objects(records)),retained_membership(records,q,yes),no))
        case Inr(absent): return absent


def callback_batch_once(records:List[Record],once:Once(original_objects(records)))->Once(revalidated_objects(records)):
    match records:
        case Nil(): return Refl()
        case Cons(EmptyRecord(),rest): return callback_batch_once(rest,once)
        case Cons(Captured(obj,saved,current,owner,held,retire),rest):
            match look(valid(Captured(obj,saved,current,owner,held,retire))):
                case Inl(yes):
                    same:Eq[revalidated_objects(records),Cons(Just(obj),revalidated_objects(rest))]=cong(
                        lambda x:Cons(x,revalidated_objects(rest)),branch(yes,Refl()))
                    return subst(lambda items:Once(items),sym(same),
                        Both(absent_stays_absent(rest,obj,once.left),callback_batch_once(rest,once.right)))
                case Inr(no):
                    same:Eq[revalidated_objects(records),Cons(Nothing(),revalidated_objects(rest))]=cong(
                        lambda x:Cons(x,revalidated_objects(rest)),otherwise(no,Refl()))
                    return subst(lambda items:Once(items),sym(same),callback_batch_once(rest,once.right))


def identity_is_original(obj:Nat,saved:Nat,current:Nat,owner:Nat,held:Bool,retire:Bool,
        yes:Eq[valid(Captured(obj,saved,current,owner,held,retire)),True])->Eq[
            retained_object(Captured(obj,saved,current,owner,held,retire)),Just(owner)]:
    exact=checked_current(obj,saved,current,owner,held,retire,yes)
    return trans(branch(yes,Refl()),cong(lambda q:Just(q),sym(exact.right.right.left)))


def transferred_once(records:List[Record],original:List[Maybe[Nat]],current:List[Maybe[Nat]],
        captured:Eq[original_objects(records),original],revalidated:Eq[revalidated_objects(records),current],
        original_once:Once(original))->Once(current):
    return subst(lambda rows:Once(rows),revalidated,
        callback_batch_once(records,subst(lambda rows:Once(rows),sym(captured),original_once)))
