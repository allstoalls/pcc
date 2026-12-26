"""Successful existing path release-store is visible to a stable radix walk.

The theorem concerns one registration-loop iteration after allocation and
hash-binding success. Distinct radix node addresses and stable mapped
words are premises; this is not a concurrent memory-ordering proof.
"""
from __future__ import annotations

from pcc.proof.allocator_radix_publish_source import existing_leaf, published_word, write_word
from pcc.proof.allocator_radix_walk_source import actual_walk, offset
from pcc.proof.allocator_radix_walk import published_path
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Fn, Nat, rewrite


def resolved_leaf(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,key: Nat,
        l2: Nat,l3: Nat,leaf: Nat,
        w2: Eq[read(root)(offset(key,68719476736)),l2],
        w3: Eq[read(l2)(offset(key,16777216)),l3],
        wl: Eq[read(l3)(offset(key,4096)),leaf]) -> Eq[
        existing_leaf(read,root,key),leaf]:
    return rewrite(w2,rewrite(w3,wl))


def own_write(read: Fn[Nat,Fn[Nat,Nat]],leaf: Nat,slot: Nat,span: Nat) -> Eq[
        write_word(read,leaf,slot,span,leaf,slot),span]:
    return rewrite(nat_eq_refl(leaf),rewrite(nat_eq_refl(slot),Refl()))


def distinct_node_write(read: Fn[Nat,Fn[Nat,Nat]],leaf: Nat,slot: Nat,span: Nat,
        node: Nat,off: Nat,apart: Eq[node==leaf,False]) -> Eq[
        write_word(read,leaf,slot,span,node,off),read(node)(off)]:
    return rewrite(apart,Refl())


def store_then_walk(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,key: Nat,l2: Nat,l3: Nat,
        leaf: Nat,span: Nat,
        root_live: Eq[root==0,False],l2_live: Eq[l2==0,False],
        l3_live: Eq[l3==0,False],leaf_live: Eq[leaf==0,False],
        root_apart: Eq[root==leaf,False],l2_apart: Eq[l2==leaf,False],
        l3_apart: Eq[l3==leaf,False],
        w2: Eq[read(root)(offset(key,68719476736)),l2],
        w3: Eq[read(l2)(offset(key,16777216)),l3],
        wl: Eq[read(l3)(offset(key,4096)),leaf]) -> Eq[
        actual_walk(lambda b:lambda o:published_word(read,root,key,span,b,o),root,key),span]:
    return rewrite(resolved_leaf(read,root,key,l2,l3,leaf,w2,w3,wl),
        published_path(lambda b:lambda o:write_word(read,leaf,offset(key,1),span,b,o),
            root,key,l2,l3,leaf,span,root_live,l2_live,l3_live,leaf_live,
            rewrite(root_apart,w2),rewrite(l2_apart,w3),rewrite(l3_apart,wl),
            own_write(read,leaf,offset(key,1),span)))


def distinct_slot_write(read: Fn[Nat,Fn[Nat,Nat]],leaf: Nat,slot: Nat,span: Nat,
        off: Nat,apart: Eq[off==slot,False]) -> Eq[
        write_word(read,leaf,slot,span,leaf,off),read(leaf)(off)]:
    return rewrite(nat_eq_refl(leaf),rewrite(apart,Refl()))


def sibling_survives(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,key: Nat,other: Nat,
        l2: Nat,l3: Nat,leaf: Nat,span: Nat,old: Nat,
        resolved: Eq[existing_leaf(read,root,key),leaf],
        root_live: Eq[root==0,False],l2_live: Eq[l2==0,False],
        l3_live: Eq[l3==0,False],leaf_live: Eq[leaf==0,False],
        root_apart: Eq[root==leaf,False],l2_apart: Eq[l2==leaf,False],
        l3_apart: Eq[l3==leaf,False],
        w2: Eq[read(root)(offset(other,68719476736)),l2],
        w3: Eq[read(l2)(offset(other,16777216)),l3],
        wl: Eq[read(l3)(offset(other,4096)),leaf],
        previous: Eq[read(leaf)(offset(other,1)),old],
        slots_apart: Eq[offset(other,1)==offset(key,1),False]) -> Eq[
        actual_walk(lambda b:lambda o:published_word(read,root,key,span,b,o),root,other),old]:
    return rewrite(resolved,
        published_path(lambda b:lambda o:write_word(read,leaf,offset(key,1),span,b,o),
            root,other,l2,l3,leaf,old,root_live,l2_live,l3_live,leaf_live,
            rewrite(root_apart,w2),rewrite(l2_apart,w3),rewrite(l3_apart,wl),
            rewrite(nat_eq_refl(leaf),rewrite(slots_apart,previous))))
