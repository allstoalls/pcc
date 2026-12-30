"""A finite null-ended deterministic nonzero chain cannot repeat a row."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Fn,Pi,Data,linear
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Empty,absurd,trans,sym,cong
from pcc.proof.collection import Member,First,Later
from pcc.proof.collector_rings import Chain,Arrive,Through,leave_from
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.arithmetic import nat_eq_of_eq,nat_eq_true
from pcc.proof.weak_reciprocal_links_source import chain_size

def chain_same(next:Fn[Nat,Nat],start:Nat,xs:List[Nat],ys:List[Nat],
        a:Chain[next,start,xs,0],b:Chain[next,start,ys,0],
        live_x:Pi[Nat,lambda q:Fn[Member[q,xs],Eq[q==0,False]]],
        live_y:Pi[Nat,lambda q:Fn[Member[q,ys],Eq[q==0,False]]])->Eq[xs,ys]:
    match xs,ys,a,b:
        case Nil(),Nil(),Arrive(_),Arrive(_):
            return Refl()
        case Nil(),Cons(y,rest),Arrive(end),Through(go,_):
            zero=trans(sym(go),end)
            return absurd(true_is_false(y==0,nat_eq_of_eq(y,0,zero),live_y(y)(First())))
        case Cons(x,rest),Nil(),Through(go,_),Arrive(end):
            zero=trans(sym(go),end)
            return absurd(true_is_false(x==0,nat_eq_of_eq(x,0,zero),live_x(x)(First())))
        case Cons(x,xs_tail),Cons(y,ys_tail),Through(go_a,more_a),Through(go_b,more_b):
            same=trans(sym(go_a),go_b)
            moved=leave_from(next,next,y,x,ys_tail,0,cong(next,same),lambda q:lambda _:Refl(),more_b)
            rest=chain_same(next,x,xs_tail,ys_tail,more_a,moved,
                lambda q:lambda m:live_x(q)(Later(m)),lambda q:lambda m:live_y(q)(Later(m)))
            return trans(cong(lambda head:Cons(head,xs_tail),same),cong(lambda tail:Cons(y,tail),rest))

def tail_after(items:List[Nat],q:Nat,member:Member[q,items])->List[Nat]:
    match items,member:
        case Cons(q,rest),First(): return rest
        case Cons(x,rest),Later(more): return tail_after(rest,q,more)

def tail_chain(next:Fn[Nat,Nat],start:Nat,items:List[Nat],q:Nat,member:Member[q,items],
        chain:Chain[next,start,items,0])->Chain[next,q,tail_after(items,q,member),0]:
    match items,member,chain:
        case Cons(q,rest),First(),Through(_,more): return more
        case Cons(x,rest),Later(m),Through(_,more): return tail_chain(next,x,rest,q,m,more)

def tail_smaller(items:List[Nat],q:Nat,member:Member[q,items])->Eq[
        chain_size(tail_after(items,q,member))<chain_size(items),True]:
    match items,member:
        case Cons(q,rest),First(): return linear()
        case Cons(x,rest),Later(m): return linear(tail_smaller(rest,q,m))

def tail_member(items:List[Nat],q:Nat,member:Member[q,items],u:Nat,
        resides:Member[u,tail_after(items,q,member)])->Member[u,items]:
    match items,member:
        case Cons(q,rest),First(): return Later(resides)
        case Cons(x,rest),Later(m): return Later(tail_member(rest,q,m,u,resides))

def no_start_revisit(next:Fn[Nat,Nat],start:Nat,items:List[Nat],chain:Chain[next,start,items,0],
        live:Pi[Nat,lambda q:Fn[Member[q,items],Eq[q==0,False]]],revisit:Member[start,items])->Empty:
    suffix=tail_after(items,start,revisit)
    same=chain_same(next,start,items,suffix,chain,tail_chain(next,start,items,start,revisit,chain),
        live,lambda q:lambda m:live(q)(tail_member(items,start,revisit,q,m)))
    size=cong(chain_size,same)
    return linear(size,tail_smaller(items,start,revisit))

class Distinct[items:List[Nat]](Data):
    pass

@dataclass(frozen=True)
class DistinctEmpty(Distinct[Nil()]):
    pass

@dataclass(frozen=True)
class DistinctHead[x:Nat,rest:List[Nat]](Distinct[Cons(x,rest)]):
    absent:Fn[Member[x,rest],Empty]
    more:Distinct[rest]

def chain_distinct(next:Fn[Nat,Nat],start:Nat,items:List[Nat],chain:Chain[next,start,items,0],
        live:Pi[Nat,lambda q:Fn[Member[q,items],Eq[q==0,False]]])->Distinct[items]:
    match items,chain:
        case Nil(),Arrive(_): return DistinctEmpty()
        case Cons(x,rest),Through(_,more):
            rest_live:Pi[Nat,lambda q:Fn[Member[q,rest],Eq[q==0,False]]]=lambda q:lambda m:live(q)(Later(m))
            return DistinctHead(lambda m:no_start_revisit(next,x,rest,more,rest_live,m),
                chain_distinct(next,x,rest,more,rest_live))

# A reciprocal list supplies the actual backward suffix from any row to
# the head. Determinism of that physical map excludes a shared row when
# the two observed heads differ.
def backward_head(start:Nat,items:List[Nat])->Nat:
    match items:
        case Nil(): return start
        case Cons(x,rest): return backward_head(x,rest)

def different_heads_cannot_share_row(prev:Fn[Nat,Nat],row:Nat,a:List[Nat],b:List[Nat],
        a_chain:Chain[prev,row,a,0],b_chain:Chain[prev,row,b,0],
        live_a:Pi[Nat,lambda q:Fn[Member[q,a],Eq[q==0,False]]],
        live_b:Pi[Nat,lambda q:Fn[Member[q,b],Eq[q==0,False]]],
        head_a:Nat,head_b:Nat,actual_a:Eq[backward_head(row,a),head_a],
        actual_b:Eq[backward_head(row,b),head_b],apart:Eq[head_a==head_b,False])->Empty:
    same=chain_same(prev,row,a,b,a_chain,b_chain,live_a,live_b)
    heads=trans(sym(actual_a),trans(cong(lambda rows:backward_head(row,rows),same),actual_b))
    return true_is_false(head_a==head_b,nat_eq_of_eq(head_a,head_b,heads),apart)

from pcc.proof.weak_reciprocal_links_source import linearize
from pcc.proof.weak_directory_selection_source import count
from pcc.proof.loops import known
from pcc.proof.runtime import rewrite
from pcc.proof.prelude import Inl,Inr

def member_head(x:Nat,q:Nat,rest:List[Nat],same:Eq[x,q])->Member[q,Cons(x,rest)]:
    match same:
        case Refl(): return First()

def absent_count(items:List[Nat],q:Nat,absent:Fn[Member[q,items],Empty])->Eq[
        count(linearize(items),q),0]:
    match items:
        case Nil(): return Refl()
        case Cons(x,rest):
            match known(x==q):
                case Inl(yes): return absurd(absent(member_head(x,q,rest,nat_eq_true(x,q,yes))))
                case Inr(no): return rewrite(no,linear(absent_count(rest,q,lambda m:absent(Later(m)))))

def distinct_count(items:List[Nat],q:Nat,unique:Distinct[items])->Eq[count(linearize(items),q)<=1,True]:
    match items,unique:
        case Nil(),DistinctEmpty(): return Refl()
        case Cons(x,rest),DistinctHead(absent,more):
            match known(x==q):
                case Inl(yes):
                    equal=nat_eq_true(x,q,yes)
                    zero=absent_count(rest,x,absent)
                    return rewrite(yes,rewrite(sym(equal),linear(zero)))
                case Inr(no):
                    return rewrite(no,linear(distinct_count(rest,q,more)))

from pcc.proof.lists import append

def count_append(a:list[Nat],b:list[Nat],q:Nat)->Eq[
        count(append(a,b),q),count(a,q)+count(b,q)]:
    match a:
        case []: return linear()
        case [x,*rest]: return linear(count_append(rest,b,q))

def positive_count_member(items:List[Nat],q:Nat,positive:Eq[0<count(linearize(items),q),True])->Member[q,items]:
    match items:
        case Nil():
            bad:Empty=linear(positive)
            return absurd(bad)
        case Cons(x,rest):
            match known(x==q):
                case Inl(yes): return member_head(x,q,rest,nat_eq_true(x,q,yes))
                case Inr(no):
                    same:Eq[count(linearize(Cons(x,rest)),q),count(linearize(rest),q)]=rewrite(no,linear())
                    smaller=trans(sym(cong(lambda v:0<v,same)),positive)
                    return Later(positive_count_member(rest,q,smaller))

def disjoint_pair_count(a:List[Nat],b:List[Nat],q:Nat,first:Distinct[a],second:Distinct[b],
        disjoint:Fn[Member[q,a],Fn[Member[q,b],Empty]])->Eq[
        count(append(linearize(a),linearize(b)),q)<=1,True]:
    total=count_append(linearize(a),linearize(b),q)
    match known(count(linearize(a),q)==0):
        case Inl(zero): return linear(total,nat_eq_true(count(linearize(a),q),0,zero),distinct_count(b,q,second))
        case Inr(nonzero):
            positive:Eq[0<count(linearize(a),q),True]=linear(nonzero)
            present=positive_count_member(a,q,positive)
            absent=absent_count(b,q,lambda m:disjoint(present)(m))
            return linear(total,absent,distinct_count(a,q,first))

def actual_pair_no_duplicate(main_next:Fn[Nat,Nat],late_next:Fn[Nat,Nat],prev:Fn[Nat,Nat],
        main_start:Nat,late_start:Nat,main:List[Nat],late:List[Nat],q:Nat,
        main_chain:Chain[main_next,main_start,main,0],late_chain:Chain[late_next,late_start,late,0],
        main_live:Pi[Nat,lambda row:Fn[Member[row,main],Eq[row==0,False]]],
        late_live:Pi[Nat,lambda row:Fn[Member[row,late],Eq[row==0,False]]],
        a:List[Nat],b:List[Nat],
        a_chain:Fn[Member[q,main],Chain[prev,q,a,0]],
        b_chain:Fn[Member[q,late],Chain[prev,q,b,0]],
        a_live:Pi[Nat,lambda row:Fn[Member[row,a],Eq[row==0,False]]],
        b_live:Pi[Nat,lambda row:Fn[Member[row,b],Eq[row==0,False]]],
        a_head:Eq[backward_head(q,a),main_next(main_start)],
        b_head:Eq[backward_head(q,b),late_next(late_start)],
        different:Eq[main_next(main_start)==late_next(late_start),False])->Eq[
        count(append(linearize(late),linearize(main)),q)<=1,True]:
    return disjoint_pair_count(late,main,q,
        chain_distinct(late_next,late_start,late,late_chain,late_live),
        chain_distinct(main_next,main_start,main,main_chain,main_live),
        lambda in_late:lambda in_main:different_heads_cannot_share_row(prev,q,a,b,
            a_chain(in_main),b_chain(in_late),a_live,b_live,main_next(main_start),late_next(late_start),
            a_head,b_head,different))
