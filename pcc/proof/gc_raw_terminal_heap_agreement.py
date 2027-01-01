"""Couple a completed raw terminal release to the counted program heap.

The actual guarded unregister/free proof identifies the same retiring
allocation. Only after all outgoing owners have been released, the
count is zero, and no root names it does the model dispose the object.
Other physical header words, reference edges and registry residents
survive. An earlier zero-count or a rejected unregister is not this cut.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,List,Nil,Cons,Inl,Inr,trans,sym,cong,absurd,monus,Tt,Unit
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collection import Edge,Ref,Member,First,Later,inside
from pcc.proof.collector_refinement import look,true_is_false
from pcc.proof.memory import Memory,Count,is_gone,At,Out,Done
from pcc.proof.heap_safety import Heap,Sound,Dispose,perform,Run,Then,Stop,run_good,only,surviving
from pcc.proof.gc_refcount_word_agreement import CountWords,flipped_false
from pcc.proof.managed_registry_heap import retired_memory,physical_live,raw_heap_retirement
from pcc.proof.raw_unregister_lifetime_source import admitted_release
from pcc.proof.allocator_hash_probe_source import Hit
from pcc.proof.allocator_probe_roster_source import power_two,occupancy,roster_from
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_remove_registry import removed_words


def NoOutgoing(edges:List[Edge],v:Nat)->Type:
    return Pi[Nat,lambda s:Pi[Nat,lambda t:Fn[Member[Ref(s,t),edges],Eq[v==s,False]]]]


def no_outgoing_inside(edges:List[Edge],v:Nat,q:Nat,none:NoOutgoing(edges,v))->Eq[inside(only(v),edges,q),0]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(s,t),rest):
            return rewrite(none(s)(t)(First()),no_outgoing_inside(rest,v,q,
                lambda a:lambda b:lambda member:none(a)(b)(Later(member))))


def no_outgoing_survive(edges:List[Edge],v:Nat,none:NoOutgoing(edges,v))->Eq[surviving(only(v),edges),edges]:
    match edges:
        case Nil():return Refl()
        case Cons(Ref(s,t),rest):
            return rewrite(none(s)(t)(First()),cong(lambda es:Cons(Ref(s,t),es),
                no_outgoing_survive(rest,v,lambda a:lambda b:lambda member:none(a)(b)(Later(member)))))


def terminal_other_word(h:Heap,m:Memory,v:Nat,q:Nat,words:CountWords(h,m),
        none:NoOutgoing(h.edges,v),live:Eq[perform(h,Dispose(v)).live(q),True])->Eq[
        retired_memory(m,v).heap(q)(0),Count(nonneg(perform(h,Dispose(v)).counts(q))) ]:
    match look(v==q):
        case Inl(yes):
            no:Eq[perform(h,Dispose(v)).live(q),False]=rewrite(yes,Refl())
            return absurd(true_is_false(perform(h,Dispose(v)).live(q),live,no))
        case Inr(other):
            same_live:Eq[perform(h,Dispose(v)).live(q),h.live(q)]=rewrite(other,Refl())
            before_live=trans(sym(same_live),live)
            unchanged:Eq[retired_memory(m,v).heap(q)(0),m.heap(q)(0)]=rewrite(flipped_false(v,q,other),Refl())
            same:Eq[Count(nonneg(h.counts(q))),Count(nonneg(perform(h,Dispose(v)).counts(q)))]=rewrite(
                other,rewrite(no_outgoing_inside(h.edges,v,q,none),Refl()))
            return trans(unchanged,trans(words(q)(before_live),same))


def storage_gone(h:Heap,m:Memory,v:Nat,words:CountWords(h,m),live:Eq[h.live(v),True])->Eq[is_gone(m.heap(v)(0)),False]:
    return cong(is_gone,words(v)(live))


def actual_raw_terminal(h:Heap,m:Memory,v:Nat,words:CountWords(h,m),good:Sound[h],
        live:Eq[h.live(v),True],zero:Eq[h.counts(v),0],root_free:Eq[h.rooted(v),False],
        none:NoOutgoing(h.edges,v),block_of:Fn[Nat,Nat],bits:Nat,origin:Nat,read:Fn[Nat,Nat],home:Fn[Nat,Nat],
        bounded:Eq[origin<power_two(bits),True],nonfull:Eq[occupancy(read,power_two(bits))<power_two(bits),True],
        selected:Eq[read(origin)==0,False],identity:Eq[block_of(read(origin)),v],
        hits:Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(read(q)),0,power_two(bits)),read,read(q)),Hit(q)]]]],
        residents:Pi[Nat,lambda q:Fn[Eq[read(q)==0,False],Eq[physical_live(m,block_of,read(q)),True]]],
        separated:Pi[Nat,lambda key:Fn[Eq[key==read(origin),False],Eq[block_of(key)==v,False]]])->And[
            Eq[admitted_release(m,At(v,0),nonneg(1)),Done(retired_memory(m,v),Tt())],
            And[Sound[perform(h,Dispose(v))],And[CountWords(perform(h,Dispose(v)),retired_memory(m,v)),
            And[Eq[perform(h,Dispose(v)).edges,h.edges],
            And[Eq[physical_live(retired_memory(m,v),block_of,read(origin)),False],
                Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[removed_words(bits,origin,read,home,q)==0,False],
                Eq[physical_live(retired_memory(m,v),block_of,removed_words(bits,origin,read,home,q)),True]]]]]]]]]:
    physical=raw_heap_retirement(m,v,storage_gone(h,m,v,words,live),block_of,bits,origin,read,home,
        bounded,nonfull,selected,identity,hits,residents,separated)
    run:Run[h,perform(h,Dispose(v))]=Then(Dispose(v),Both(zero,root_free),Stop())
    return Both(physical.left,Both(run_good(h,perform(h,Dispose(v)),run,good),
        Both(lambda q:lambda alive:terminal_other_word(h,m,v,q,words,none,alive),
            Both(no_outgoing_survive(h.edges,v,none),physical.right))))
