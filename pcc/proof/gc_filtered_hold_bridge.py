"""Feed the physically compacted candidate row to the flag/hold loops."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,suc,nonneg,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Inl,Inr,trans,cong,sym
from pcc.proof.collection import Member,First,Later
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.memory import Memory,World,Flags,State,Count,Link,At,Cell,put
from pcc.proof.collector_refinement import Layout,look,step,bor_left,or_right
from pcc.proof.collector_ground import Parted,Apart,node_is_node,touched
from pcc.proof.collector_free import put_other,and_no
from pcc.proof.collector_select import Row
from pcc.proof.collector_batch import length
from pcc.proof.collector_hold import Answered,armed,held,over,raised,asked
from pcc.proof.collector_selection_hold import selection_held,flag_hold_source
from pcc.proof.collector_whole_hold import row_ground,among_member
from pcc.proof.collector_quiet_disposal import quiet_items,quiet_members
from pcc.proof.collector_verdict import listed
from pcc.proof.materialized_census import as_batch
from pcc.proof.gc_candidate_compaction import filtered,filter_membership
from pcc.proof.gc_candidate_pointer_compaction import compact_memory,physical_compaction
from pcc.proof.gc_disposal_fresh_plan import distinct
from pcc.proof.gc_disposal_initial_memory import initial_kept,fresh_raw_untouched


def external_word_kept(k:Layout,m:Memory,array:Nat,base:Nat,read:Nat,write:Nat,us:List[Nat],keep:Fn[Nat,Bool],
        b:Nat,o:Nat,apart:Eq[b==array,False])->Eq[
            compact_memory(k,m,array,base,read,write,us,keep).heap(b)(o),m.heap(b)(o)]:
    match us:
        case Nil():return Refl()
        case Cons(u,rest):
            match look(keep(u)):
                case Inr(no):return rewrite(no,external_word_kept(k,m,array,base,suc(read),write,rest,keep,b,o,apart))
                case Inl(yes):
                    value=Link(At(k.node(u),0))
                    mid=put(m,At(array,base+write*8),0,value)
                    return rewrite(yes,trans(external_word_kept(k,mid,array,base,suc(read),suc(write),rest,keep,b,o,apart),
                        put_other(m,array,base+write*8,value,b,o,and_no(o==base+write*8,b==array,apart))))


def listed_member(us:List[Nat],q:Nat,m:Member[q,us])->Eq[listed(q,as_batch(us)),True]:
    match us,m:
        case Cons(q,rest),First():return bor_left(q==q,listed(q,as_batch(rest)),nat_eq_refl(q))
        case Cons(u,rest),Later(more):return or_right(q==u,listed(q,as_batch(rest)),listed_member(rest,q,more))


def member_in_filtered_source(us:List[Nat],keep:Fn[Nat,Bool],q:Nat,m:Member[q,filtered(us,keep)])->Eq[listed(q,as_batch(us)),True]:
    return filter_membership(us,keep,q,listed_member(filtered(us,keep),q,m))


def filtered_hold_actual(w:World,k:Layout,thing:Fn[Nat,Bool],m:Memory,array:Nat,base:Nat,us:List[Nat],keep:Fn[Nat,Bool],spare:Nat,
        row:Row[k,m,array,base,0,us],g:Fn[Nat,Flags],counts:Fn[Nat,Nat],
        apart:Parted[row_ground(w,k,thing,m)],nonnode:Eq[k.is_node(array),False],nonthing:Eq[thing(array),False],
        states:Pi[Nat,lambda v:Fn[Eq[k.tracked(v),True],Eq[m.heap(k.node(v))(16),State(g(v))]]],
        count_words:Pi[Nat,lambda v:Fn[Eq[thing(v),True],Eq[m.heap(v)(0),Count(nonneg(counts(v)))]]],
        tracked:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[k.tracked(v),True]]],
        owners:Pi[Nat,lambda v:Fn[Eq[listed(v,as_batch(us)),True],Eq[m.heap(k.node(v))(0),Link(At(v,0))]]])->Answered[
            row_ground(w,k,thing,compact_memory(k,m,array,base,0,0,us,keep)),
            over(lambda f:held(f),over(lambda f:armed(f),g,quiet_items(filtered(us,keep))),quiet_items(filtered(us,keep))),
            raised(counts,quiet_items(filtered(us,keep))),asked(w,nonneg(0),quiet_items(filtered(us,keep))),
            flag_hold_source(row_ground(w,k,thing,compact_memory(k,m,array,base,0,0,us,keep)),
                compact_memory(k,m,array,base,0,0,us,keep),array,base,length(quiet_items(filtered(us,keep))),
                spare+suc(length(quiet_items(filtered(us,keep)))))]:
    match apart:
        case Apart(index,things,nodes,clean,counter):
            after=compact_memory(k,m,array,base,0,0,us,keep)
            s=row_ground(w,k,thing,after)
            new_apart:Parted[s]=Apart(index,things,nodes,clean,counter)
            kept=initial_kept(s,g,counts,
                lambda v:lambda known:trans(external_word_kept(k,m,array,base,0,0,us,keep,k.node(v),16,
                    distinct(k.is_node,k.node(v),array,node_is_node(index,v,known),nonnode)),states(v)(known)),
                lambda v:lambda alive:trans(external_word_kept(k,m,array,base,0,0,us,keep,v,0,
                    distinct(thing,v,array,alive,nonthing)),count_words(v)(alive)))
            return selection_held(s,g,counts,array,base,filtered(us,keep),spare,
                physical_compaction(k,m,array,base,0,0,us,keep,row,linear()),
                lambda v:lambda member:tracked(v)(member_in_filtered_source(us,keep,v,member)),
                lambda v:lambda member:trans(external_word_kept(k,m,array,base,0,0,us,keep,k.node(v),0,
                    distinct(k.is_node,k.node(v),array,node_is_node(index,v,tracked(v)(member_in_filtered_source(us,keep,v,member))),nonnode)),
                    owners(v)(member_in_filtered_source(us,keep,v,member))),
                new_apart,lambda o:fresh_raw_untouched(s,array,nonnode,nonthing,lambda _:Refl(),o),kept)
