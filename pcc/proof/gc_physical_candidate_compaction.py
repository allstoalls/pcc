"""The physical Picked array supplies the source-bound compaction input."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,suc,rewrite
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,And,Both,Inl,Inr,cong,trans
from pcc.proof.memory import Cell,Memory,At,Link
from pcc.proof.collector_refinement import Layout,look
from pcc.proof.collector_select import Row,RowEnd,RowNode
from pcc.proof.collector_settle import Once
from pcc.proof.materialized_census import as_batch
from pcc.proof.gc_candidate_compaction import Read,End,Next,Answer,compact,compaction_exact,filtered,filter_preserves_once
from pcc.proof.runtime import linear


def node_number(word:Cell)->Nat:
    match word:
        case Link(At(node,_)):return node
        case _:return 0


def node_words(m:Memory,array:Nat,base:Nat)->Fn[Nat,Nat]:
    return lambda i:node_number(m.heap(array)(base+i*8))


def node_list(k:Layout,us:List[Nat])->List[Nat]:
    match us:
        case Nil():return Nil()
        case Cons(u,rest):return Cons(k.node(u),node_list(k,rest))


def reads_from_row(k:Layout,m:Memory,array:Nat,base:Nat,i:Nat,us:List[Nat],
        row:Row[k,m,array,base,i,us])->Read[node_words(m,array,base),i,node_list(k,us)]:
    match us,row:
        case Nil(),RowEnd():return End()
        case Cons(u,rest),RowNode(word,more):
            return Next(cong(node_number,word),reads_from_row(k,m,array,base,suc(i),rest,more))


def filtered_nodes(k:Layout,us:List[Nat],keep:Fn[Nat,Bool])->Eq[
        filtered(node_list(k,us),keep),node_list(k,filtered(us,lambda u:keep(k.node(u))))]:
    match us:
        case Nil():return Refl()
        case Cons(u,rest):
            match look(keep(k.node(u))):
                case Inl(yes):return rewrite(yes,cong(lambda xs:Cons(k.node(u),xs),filtered_nodes(k,rest,keep)))
                case Inr(no):return rewrite(no,filtered_nodes(k,rest,keep))


def compact_actual_row(k:Layout,m:Memory,array:Nat,base:Nat,us:List[Nat],row:Row[k,m,array,base,0,us],
        keep:Fn[Nat,Bool],once:Once(as_batch(us)))->And[
        Answer[node_words(m,array,base),0,0,node_list(k,us),keep,
            compact(node_words(m,array,base),0,0,node_list(k,us),keep)],
        And[Eq[filtered(node_list(k,us),keep),node_list(k,filtered(us,lambda u:keep(k.node(u))))],
            Once(as_batch(filtered(us,lambda u:keep(k.node(u)))))]]:
    return Both(compaction_exact(node_words(m,array,base),0,0,node_list(k,us),keep,linear(),
        reads_from_row(k,m,array,base,0,us,row)),
        Both(filtered_nodes(k,us,keep),filter_preserves_once(us,lambda u:keep(k.node(u)),once)))
