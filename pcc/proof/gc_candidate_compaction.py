"""Stable in-place candidate filtering before callback holds.

The runtime reads one node at index i and, if it remains dead, stores
that same node at kept <= i before advancing. The symbolic array uses
node identities; the existing exact node index transports them to
object identities. The read witness refers to the untouched suffix.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,Data,suc,rewrite,linear
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Inl,Inr,And,Both,cong,trans,sym,subst,absurd
from pcc.proof.collector_root_model import many
from pcc.proof.collector_refinement import look,branch,otherwise,differ
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_verdict import listed,or_other
from pcc.proof.collector_settle import Once
from pcc.proof.materialized_census import as_batch
from pcc.proof.collection import or_left,or_right
from pcc.proof.collector_refinement import true_is_false


def word_store(a:Fn[Nat,Nat],index:Nat,value:Nat)->Fn[Nat,Nat]:
    return lambda q:value if q==index else a(q)


def filtered(rows:List[Nat],keep:Fn[Nat,Bool])->List[Nat]:
    match rows:
        case Nil():return Nil()
        case Cons(node,rest):return Cons(node,filtered(rest,keep)) if keep(node) else filtered(rest,keep)


class Compacted(Data):pass
@dataclass(frozen=True)
class Packed(Compacted):
    array:Fn[Nat,Nat]
    count:Nat


def compact(a:Fn[Nat,Nat],i:Nat,k:Nat,rows:List[Nat],keep:Fn[Nat,Bool])->Compacted:
    match rows:
        case Nil():return Packed(a,k)
        case Cons(_,rest):
            return compact(word_store(a,k,a(i)),suc(i),suc(k),rest,keep) if keep(a(i)) else compact(a,suc(i),k,rest,keep)


class Read[a:Fn[Nat,Nat],i:Nat,rows:List[Nat]](Data):pass
@dataclass(frozen=True)
class End[a:Fn[Nat,Nat],i:Nat](Read[a,i,Nil()]):pass
@dataclass(frozen=True)
class Next[a:Fn[Nat,Nat],i:Nat,node:Nat,rest:List[Nat]](Read[a,i,Cons(node,rest)]):
    word:Eq[a(i),node]
    more:Read[a,suc(i),rest]


def write_here(a:Fn[Nat,Nat],k:Nat,node:Nat)->Eq[word_store(a,k,node)(k),node]:
    return rewrite(nat_eq_refl(k),Refl())


def write_other(a:Fn[Nat,Nat],k:Nat,node:Nat,q:Nat,apart:Eq[q==k,False])->Eq[word_store(a,k,node)(q),a(q)]:
    return otherwise(apart,Refl())


def unread_after_write(a:Fn[Nat,Nat],k:Nat,node:Nat,i:Nat,rows:List[Nat],
        before:Eq[k<i,True],read:Read[a,i,rows])->Read[word_store(a,k,node),i,rows]:
    match rows,read:
        case Nil(),End():return End()
        case Cons(head,rest),Next(word,more):
            apart=differ(i,k,lambda same:linear(before,same))
            return Next(trans(write_other(a,k,node,i,apart),word),
                unread_after_write(a,k,node,suc(i),rest,linear(before),more))


class Answer[a:Fn[Nat,Nat],i:Nat,k:Nat,rows:List[Nat],keep:Fn[Nat,Bool],result:Compacted](Data):pass
@dataclass(frozen=True)
class Answers[a:Fn[Nat,Nat],i:Nat,k:Nat,rows:List[Nat],keep:Fn[Nat,Bool],
        result:Compacted](Answer[a,i,k,rows,keep,result]):
    after:Fn[Nat,Nat]
    exact:Eq[result,Packed(after,k+many(filtered(rows,keep)))]
    output:Read[after,k,filtered(rows,keep)]
    before:Pi[Nat,lambda q:Fn[Eq[q<k,True],Eq[after(q),a(q)]]]


def compaction_exact(a:Fn[Nat,Nat],i:Nat,k:Nat,rows:List[Nat],keep:Fn[Nat,Bool],
        behind:Eq[k<=i,True],read:Read[a,i,rows])->Answer[a,i,k,rows,keep,compact(a,i,k,rows,keep)]:
    match rows,read:
        case Nil(),End():
            return Answers(a,Refl(),End(),lambda q:lambda low:Refl())
        case Cons(node,rest),Next(word,more):
            match look(keep(node)):
                case Inl(yes):
                    next_array=word_store(a,k,node)
                    tail_read=unread_after_write(a,k,node,suc(i),rest,linear(behind),more)
                    match compaction_exact(next_array,suc(i),suc(k),rest,keep,linear(behind),tail_read):
                        case Answers(after,exact,output,before):
                            count_eq:Eq[suc(k)+many(filtered(rest,keep)),k+suc(many(filtered(rest,keep)))]=linear()
                            return Answers(after,rewrite(word,rewrite(yes,trans(exact,cong(lambda n:Packed(after,n),count_eq)))) ,
                                rewrite(yes,Next(trans(before(k)(linear()),write_here(a,k,node)),output)),
                                lambda q:lambda low:trans(before(q)(linear(low)),write_other(a,k,node,q,differ(q,k,lambda same:linear(low,same)))))
                case Inr(no):
                    match compaction_exact(a,suc(i),k,rest,keep,linear(behind),more):
                        case Answers(after,exact,output,before):
                            return Answers(after,rewrite(word,rewrite(no,exact)),rewrite(no,output),before)


def filter_membership(rows:List[Nat],keep:Fn[Nat,Bool],q:Nat,
        present:Eq[listed(q,as_batch(filtered(rows,keep))),True])->Eq[listed(q,as_batch(rows)),True]:
    match rows:
        case Nil():return absurd(true_is_false(False,present,Refl()))
        case Cons(node,rest):
            match look(keep(node)):
                case Inl(yes):
                    found=trans(sym(cong(lambda xs:listed(q,as_batch(xs)),branch(yes,Refl()))),present)
                    match look(q==node):
                        case Inl(here):return or_left(q==node,listed(q,as_batch(rest)),here)
                        case Inr(other):return or_right(q==node,listed(q,as_batch(rest)),
                            filter_membership(rest,keep,q,or_other(q==node,listed(q,as_batch(filtered(rest,keep))),found,other)))
                case Inr(no):
                    return or_right(q==node,listed(q,as_batch(rest)),filter_membership(rest,keep,q,
                        trans(sym(cong(lambda xs:listed(q,as_batch(xs)),otherwise(no,Refl()))),present)))


def filter_absence(rows:List[Nat],keep:Fn[Nat,Bool],q:Nat,
        no:Eq[listed(q,as_batch(rows)),False])->Eq[listed(q,as_batch(filtered(rows,keep))),False]:
    match look(listed(q,as_batch(filtered(rows,keep)))):
        case Inl(yes):return absurd(true_is_false(listed(q,as_batch(rows)),filter_membership(rows,keep,q,yes),no))
        case Inr(absent):return absent


def filter_preserves_once(rows:List[Nat],keep:Fn[Nat,Bool],once:Once(as_batch(rows)))->Once(as_batch(filtered(rows,keep))):
    match rows:
        case Nil():return Refl()
        case Cons(node,rest):
            match look(keep(node)):
                case Inl(yes):
                    same:Eq[filtered(rows,keep),Cons(node,filtered(rest,keep))]=branch(yes,Refl())
                    return subst(lambda xs:Once(as_batch(xs)),sym(same),
                        Both(filter_absence(rest,keep,node,once.left),filter_preserves_once(rest,keep,once.right)))
                case Inr(no):
                    same:Eq[filtered(rows,keep),filtered(rest,keep)]=otherwise(no,Refl())
                    return subst(lambda xs:Once(as_batch(xs)),sym(same),filter_preserves_once(rest,keep,once.right))


def output_size_bound(rows:List[Nat],keep:Fn[Nat,Bool])->Eq[many(filtered(rows,keep))<=many(rows),True]:
    match rows:
        case Nil():return Refl()
        case Cons(node,rest):
            match look(keep(node)):
                case Inl(yes):return rewrite(yes,linear(output_size_bound(rest,keep)))
                case Inr(no):return rewrite(no,linear(output_size_bound(rest,keep)))


class CompactionCost(Data):pass
@dataclass(frozen=True)
class Work(CompactionCost):
    reads:Nat
    checks:Nat
    writes:Nat


def cost_each(cost:CompactionCost,kept:Bool)->CompactionCost:
    return Work(suc(cost.reads),suc(cost.checks),suc(cost.writes) if kept else cost.writes)


def cost(rows:List[Nat],keep:Fn[Nat,Bool])->CompactionCost:
    match rows:
        case Nil():return Work(0,0,0)
        case Cons(node,rest):return cost_each(cost(rest,keep),keep(node))


def exact_cost(rows:List[Nat],keep:Fn[Nat,Bool])->Eq[
        cost(rows,keep),Work(many(rows),many(rows),many(filtered(rows,keep)))]:
    match rows:
        case Nil():return Refl()
        case Cons(node,rest):
            match look(keep(node)):
                case Inl(yes):return rewrite(yes,cong(lambda c:cost_each(c,True),exact_cost(rest,keep)))
                case Inr(no):return rewrite(no,cong(lambda c:cost_each(c,False),exact_cost(rest,keep)))


def linear_row_cost(rows:List[Nat],keep:Fn[Nat,Bool])->Eq[
        cost(rows,keep).reads+cost(rows,keep).checks+cost(rows,keep).writes<=3*many(rows),True]:
    return rewrite(exact_cost(rows,keep),linear(output_size_bound(rows,keep)))
