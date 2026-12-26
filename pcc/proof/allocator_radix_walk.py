"""A published stable radix path resolves its actual descriptor word.

This is a read composition theorem, not a theorem of allocator
publication, cache validity, or the completeness of the published set.
"""
from __future__ import annotations

from pcc.proof.allocator_radix_walk_source import actual_walk, offset, walk_leaf, walk_level2, walk_level3
from pcc.proof.division import mod_less
from pcc.proof.collector_refinement import differ
from pcc.proof.prelude import Eq, Refl, trans
from pcc.proof.runtime import Fn, Nat, linear, rewrite


def offset_in_node(key: Nat, scale: Nat, positive: Eq[0<scale,True]) -> Eq[
        offset(key,scale)+8<=32768,True]:
    nonzero: Eq[scale==0,False] = differ(scale,0,lambda equal:linear(equal,positive))
    assert scale != 0
    return rewrite(nonzero,linear(mod_less(key//scale,4096,Refl())))


def published_path(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,key: Nat,
        level2: Nat,level3: Nat,leaf: Nat,span: Nat,
        root_live: Eq[root==0,False],l2_live: Eq[level2==0,False],
        l3_live: Eq[level3==0,False],leaf_live: Eq[leaf==0,False],
        l2_word: Eq[read(root)(offset(key,68719476736)),level2],
        l3_word: Eq[read(level2)(offset(key,16777216)),level3],
        leaf_word: Eq[read(level3)(offset(key,4096)),leaf],
        span_word: Eq[read(leaf)(offset(key,1)),span]) -> Eq[
        actual_walk(read,root,key),span]:
    first: Eq[actual_walk(read,root,key),walk_level2(read,level2,key)] = rewrite(root_live,rewrite(l2_word,Refl()))
    second: Eq[walk_level2(read,level2,key),walk_level3(read,level3,key)] = rewrite(l2_live,rewrite(l3_word,Refl()))
    third: Eq[walk_level3(read,level3,key),walk_leaf(read,leaf,key)] = rewrite(l3_live,rewrite(leaf_word,Refl()))
    fourth: Eq[walk_leaf(read,leaf,key),span] = rewrite(leaf_live,span_word)
    return trans(first,trans(second,trans(third,fourth)))


def absent_root(read: Fn[Nat,Fn[Nat,Nat]],key: Nat) -> Eq[
        actual_walk(read,0,key),0]:
    return Refl()


def absent_level2(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,key: Nat,
        root_live: Eq[root==0,False],
        empty: Eq[read(root)(offset(key,68719476736)),0]) -> Eq[
        actual_walk(read,root,key),0]:
    return rewrite(root_live,rewrite(empty,Refl()))


def absent_level3(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,key: Nat,level2: Nat,
        root_live: Eq[root==0,False],l2_live: Eq[level2==0,False],
        l2_word: Eq[read(root)(offset(key,68719476736)),level2],
        empty: Eq[read(level2)(offset(key,16777216)),0]) -> Eq[
        actual_walk(read,root,key),0]:
    first: Eq[actual_walk(read,root,key),walk_level2(read,level2,key)] = rewrite(root_live,rewrite(l2_word,Refl()))
    return trans(first,rewrite(l2_live,rewrite(empty,Refl())))


def absent_leaf(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,key: Nat,
        level2: Nat,level3: Nat,
        root_live: Eq[root==0,False],l2_live: Eq[level2==0,False],
        l3_live: Eq[level3==0,False],
        l2_word: Eq[read(root)(offset(key,68719476736)),level2],
        l3_word: Eq[read(level2)(offset(key,16777216)),level3],
        empty: Eq[read(level3)(offset(key,4096)),0]) -> Eq[
        actual_walk(read,root,key),0]:
    first: Eq[actual_walk(read,root,key),walk_level2(read,level2,key)] = rewrite(root_live,rewrite(l2_word,Refl()))
    second: Eq[walk_level2(read,level2,key),walk_level3(read,level3,key)] = rewrite(l2_live,rewrite(l3_word,Refl()))
    return trans(first,trans(second,rewrite(l3_live,rewrite(empty,Refl()))))
