"""Global slot uniqueness for object layouts with several backing blocks.

Single-backing layouts can derive distinct blocks from distinct object
owners. Multi-backing layouts instead use the actual distinct physical
allocation roster. Several blocks may have the same owner; a physical
block may not be counted twice. Within and local uniqueness identify
every owned word in each allocation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Type
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,And,Both,Inl,Inr,absurd,trans,sym
from pcc.proof.collector_refinement import look,differ,true_is_false,both_false
from pcc.proof.collector_clear import head_false,rest_false
from pcc.proof.gc_list_storage_identity import Storage,block_of,Backing,nat_eq_refl_after
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,AddressesOnce,present
from pcc.proof.gc_disposal_global_slot_freshness import join_words,present_join
from pcc.proof.gc_single_backing_global_freshness import Footprint,Words,words_of,Within,Footprints,FootEnd,FootCons,join_unique


def block_in(block:Nat,roster:List[Footprint])->Bool:
    match roster:
        case Nil():return False
        case Cons(Words(s,_),rest):return block==block_of(s) or block_in(block,rest)


def BlocksOnce(roster:List[Footprint])->Type:
    match roster:
        case Nil():return Eq[True,True]
        case Cons(Words(s,_),rest):return And[Eq[block_in(block_of(s),rest),False],BlocksOnce(rest)]


def other_blocks_disjoint(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],block:Nat,roster:List[Footprint],
        others:Footprints[thing,raw_owner,roster],absent:Eq[block_in(block,roster),False],c:Nat,p:Nat,
        here:Eq[c,block])->Eq[present(c,p,words_of(roster)),False]:
    match roster,others:
        case Nil(),FootEnd():return Refl()
        case Cons(Words(s,rows),rest),FootCons(_,_,within,more):
            distinct=head_false(block==block_of(s),block_in(block,rest),absent)
            match look(present(c,p,rows)):
                case Inl(yes):
                    same=trans(sym(here),within(c)(p)(yes))
                    return absurd(true_is_false(block==block_of(s),nat_eq_refl_after(block,block_of(s),same),distinct))
                case Inr(no):
                    return trans(present_join(c,p,rows,words_of(rest)),
                        both_false(present(c,p,rows),present(c,p,words_of(rest)),no,
                            other_blocks_disjoint(thing,raw_owner,block,rest,more,
                                rest_false(block==block_of(s),block_in(block,rest),absent),c,p,here)))


def multi_backing_unique(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],roster:List[Footprint],
        unique:BlocksOnce(roster),footprints:Footprints[thing,raw_owner,roster])->AddressesOnce(words_of(roster)):
    match roster,footprints:
        case Nil(),FootEnd():return Refl()
        case Cons(Words(s,rows),rest),FootCons(_,local,within,more):
            return join_unique(rows,words_of(rest),local,multi_backing_unique(thing,raw_owner,rest,unique.right,more),
                lambda b:lambda p:lambda here:other_blocks_disjoint(thing,raw_owner,block_of(s),rest,more,unique.left,b,p,within(b)(p)(here)))
