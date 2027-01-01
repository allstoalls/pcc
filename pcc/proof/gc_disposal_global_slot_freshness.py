"""One globally distinct physical owned-slot roster supplies FreshRows.

Per-object uniqueness is insufficient: a shared backing address could
otherwise be cleared twice by different candidates. Concatenation of
the actual ordered owned-address lists, with global uniqueness, gives
the absence and freshness needed from one object to the next.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Just,Nothing,Both,Inl,Inr,cong,sym,trans,subst
from pcc.proof.collector_refinement import look,branch,otherwise,or_right,bor_left,both_false
from pcc.proof.collector_clear import plus,head_false,rest_false
from pcc.proof.collector_ground import Ground
from pcc.proof.memory import World,At
from pcc.proof.collector_refinement import Reads
from pcc.proof.collector_end_to_end import or_assoc
from pcc.proof.gc_disposal_clear_inventory import FreshRows,RowsEnd,RowsBlank,RowsAlive,RowsDead
from pcc.proof.gc_disposal_physical_slot_freshness import (
    WordAddress,Word,present,owned_addresses,AddressesOnce,finish_words,distinct_tail,cover_from_unique
)


def join_words(a:List[WordAddress],b:List[WordAddress])->List[WordAddress]:
    match a:
        case Nil():return b
        case Cons(u,rest):return Cons(u,join_words(rest,b))


def present_join(c:Nat,p:Nat,a:List[WordAddress],b:List[WordAddress])->Eq[
        present(c,p,join_words(a,b)),present(c,p,a) or present(c,p,b)]:
    match a:
        case Nil():return Refl()
        case Cons(Word(x,y),rest):
            return trans(cong(lambda hit:(c==x and p==y) or hit,present_join(c,p,rest,b)),
                sym(or_assoc(c==x and p==y,present(c,p,rest),present(c,p,b))))


def prefix_once(a:List[WordAddress],b:List[WordAddress],unique:AddressesOnce(join_words(a,b)))->AddressesOnce(a):
    match a:
        case Nil():return Refl()
        case Cons(Word(x,y),rest):
            match unique:
                case Both(no,tail):
                    missing=trans(sym(present_join(x,y,rest,b)),no)
                    return Both(head_false(present(x,y,rest),present(x,y,b),missing),prefix_once(rest,b,tail))


def suffix_once(a:List[WordAddress],b:List[WordAddress],unique:AddressesOnce(join_words(a,b)))->AddressesOnce(b):
    match a:
        case Nil():return unique
        case Cons(Word(x,y),rest):
            match unique:
                case Both(_,tail):return suffix_once(rest,b,tail)


def cross_absent(a:List[WordAddress],b:List[WordAddress],unique:AddressesOnce(join_words(a,b)),c:Nat,p:Nat,
        there:Eq[present(c,p,b),True])->Eq[present(c,p,a),False]:
    match a:
        case Nil():return Refl()
        case Cons(Word(x,y),rest):
            match unique:
                case Both(no,tail):
                    miss=rest_false(present(x,y,rest),present(x,y,b),trans(sym(present_join(x,y,rest,b)),no))
                    return both_false(c==x and p==y,present(c,p,rest),
                        distinct_tail(x,y,c,p,b,miss,there),cross_absent(rest,b,tail,c,p,there))


def finish_absent(done:Fn[Nat,Nat,Bool],a:List[WordAddress],b:Nat,o:Nat,
        old:Eq[done(b)(o),False],not_written:Eq[present(b,o,a),False])->Eq[finish_words(done,a)(b)(o),False]:
    match a:
        case Nil():return old
        case Cons(Word(c,p),rest):
            miss=head_false(b==c and o==p,present(b,o,rest),not_written)
            return finish_absent(plus(done,c,p),rest,b,o,both_false(done(b)(o),b==c and o==p,old,miss),
                rest_false(b==c and o==p,present(b,o,rest),not_written))


def finish_join(done:Fn[Nat,Nat,Bool],a:List[WordAddress],b:List[WordAddress])->Eq[
        finish_words(done,join_words(a,b)),finish_words(finish_words(done,a),b)]:
    match a:
        case Nil():return Refl()
        case Cons(Word(c,p),rest):return finish_join(plus(done,c,p),rest,b)


def addresses_for(w:World,dead:Fn[Nat,Bool],items:List[Maybe[Nat]])->List[WordAddress]:
    match items:
        case Nil():return Nil()
        case Cons(Nothing(),rest):return addresses_for(w,dead,rest)
        case Cons(Just(u),rest):
            return join_words(owned_addresses(w.slots_of(At(u,0))),addresses_for(w,dead,rest)) if dead(u) else addresses_for(w,dead,rest)


def fresh_rows_from_global_addresses(s:Ground,dead:Fn[Nat,Bool],done:Fn[Nat,Nat,Bool],items:List[Maybe[Nat]],
        refs:Fn[Nat,List[Nat]],reads:Pi[Nat,lambda u:Reads[s.k,s.base,s.w.slots_of(At(u,0)),refs(u)]],
        unique:AddressesOnce(addresses_for(s.w,dead,items)),
        fresh:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[present(b,o,addresses_for(s.w,dead,items)),True],Eq[done(b)(o),False]]]],
        spot:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[present(b,o,addresses_for(s.w,dead,items)),True],Eq[s.spot(b)(o),True]]]])->FreshRows[
            s,dead,done,items,finish_words(done,addresses_for(s.w,dead,items))]:
    match items:
        case Nil():return RowsEnd()
        case Cons(Nothing(),rest):
            return RowsBlank(fresh_rows_from_global_addresses(s,dead,done,rest,refs,reads,unique,fresh,spot))
        case Cons(Just(u),rest):
            match look(dead(u)):
                case Inr(no):
                    same:Eq[addresses_for(s.w,dead,items),addresses_for(s.w,dead,rest)]=otherwise(no,Refl())
                    return rewrite(no,RowsAlive(no,fresh_rows_from_global_addresses(s,dead,done,rest,refs,reads,
                        subst(lambda xs:AddressesOnce(xs),same,unique),
                        lambda c:lambda p:lambda there:fresh(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),there)),
                        lambda c:lambda p:lambda there:spot(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),there)))))
                case Inl(yes):
                    a=owned_addresses(s.w.slots_of(At(u,0)))
                    b=addresses_for(s.w,dead,rest)
                    same:Eq[addresses_for(s.w,dead,items),join_words(a,b)]=branch(yes,Refl())
                    one=subst(lambda xs:AddressesOnce(xs),same,unique)
                    mid=finish_words(done,a)
                    physical=cover_from_unique(s,done,s.w.slots_of(At(u,0)),refs(u),reads(u),prefix_once(a,b,one),
                        lambda c:lambda p:lambda there:fresh(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),
                            trans(present_join(c,p,a,b),bor_left(present(c,p,a),present(c,p,b),there)))),
                        lambda c:lambda p:lambda there:spot(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),
                            trans(present_join(c,p,a,b),bor_left(present(c,p,a),present(c,p,b),there)))))
                    tail=fresh_rows_from_global_addresses(s,dead,mid,rest,refs,reads,suffix_once(a,b,one),
                        lambda c:lambda p:lambda there:finish_absent(done,a,c,p,
                            fresh(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),
                                trans(present_join(c,p,a,b),or_right(present(c,p,a),present(c,p,b),there)))),
                            cross_absent(a,b,one,c,p,there)),
                        lambda c:lambda p:lambda there:spot(c)(p)(trans(cong(lambda xs:present(c,p,xs),same),
                            trans(present_join(c,p,a,b),or_right(present(c,p,a),present(c,p,b),there)))))
                    merged=RowsDead(yes,mid,physical,tail)
                    return rewrite(yes,subst(lambda end:FreshRows[s,dead,done,items,end],sym(finish_join(done,a,b)),merged))
