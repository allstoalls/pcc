"""A source selector has a unique concrete object row.

Two derivations of the same successful selector cannot name different
objects. The concrete normal output fixes the memory and row length;
each physical word fixes a node, and the actual tracked index maps that
node to exactly one object. This will let the disposal proof consume the
exact census selector rather than independently asserting its picked row.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,Fn,Pi,linear,impossible,suc
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,cong,trans,sym,subst
from pcc.proof.memory import World,Memory,Out,Done,Cell,Link,At
from pcc.proof.collector_refinement import Layout,Indexed
from pcc.proof.collector_progress import size
from pcc.proof.collector_select import Row,RowEnd,RowNode,Picked
from pcc.proof.collection import Member,First,Later
from pcc.proof.integer import pos


def node_word(c:Cell)->Nat:
    match c:
        case Link(At(b,_)):return b
        case _:return 0


def selected_row_equal(w:World,k:Layout,m:Memory,array:Nat,base:Nat,i:Nat,
        us:List[Nat],vs:List[Nat],one:Row[k,m,array,base,i,us],two:Row[k,m,array,base,i,vs],
        lengths:Eq[size(us),size(vs)],index:Indexed[w,k],
        known_one:Pi[Nat,lambda q:Fn[Member[q,us],Eq[k.tracked(q),True]]],
        known_two:Pi[Nat,lambda q:Fn[Member[q,vs],Eq[k.tracked(q),True]]])->Eq[us,vs]:
    match us,vs,one,two:
        case Nil(),Nil(),RowEnd(),RowEnd():return Refl()
        case Nil(),Cons(_, _),RowEnd(),RowNode(_, _):return impossible(lengths)
        case Cons(_, _),Nil(),RowNode(_, _),RowEnd():return impossible(lengths)
        case Cons(u,rest),Cons(v,tail),RowNode(a,more),RowNode(b,next):
            same=index.alone(u)(v)(known_one(u)(First()))(known_two(v)(First()))(cong(node_word,trans(sym(a),b)))
            tails=selected_row_equal(w,k,m,array,base,suc(i),rest,tail,more,next,linear(lengths),index,
                lambda q:lambda hit:known_one(q)(Later(hit)),lambda q:lambda hit:known_two(q)(Later(hit)))
            return trans(cong(lambda q:Cons(q,rest),same),cong(lambda xs:Cons(v,xs),tails))


def output_image(fallback:Memory,out:Out[Int])->Memory:
    match out:
        case Done(m,_):return m
        case _:return fallback


def output_count(out:Out[Int])->Nat:
    match out:
        case Done(_,n):return pos(n)
        case _:return 0


def same_picked_objects(w:World,k:Layout,m:Memory,array:Nat,base:Nat,i:Nat,
        us:List[Nat],vs:List[Nat],out:Out[Int],one:Picked[k,m,array,base,i,us,out],two:Picked[k,m,array,base,i,vs,out],
        index:Indexed[w,k],known_one:Pi[Nat,lambda q:Fn[Member[q,us],Eq[k.tracked(q),True]]],
        known_two:Pi[Nat,lambda q:Fn[Member[q,vs],Eq[k.tracked(q),True]]])->Eq[us,vs]:
    same=trans(sym(one.ended),two.ended)
    image=cong(lambda result:output_image(m,result),same)
    lengths:Eq[size(us),size(vs)]=linear(cong(output_count,same))
    return selected_row_equal(w,k,one.after,array,base,i,us,vs,one.row,
        subst(lambda memory:Row[k,memory,array,base,i,vs],sym(image),two.row),lengths,index,known_one,known_two)
