"""A stable cached object descriptor must agree with the authoritative walk.

The per-page coverage premise is the conclusion of successful slab
publication (allocator_radix_slab.bound_walk) for each of its 16 pages.
This lemma consumes it; it does not establish that every cache entry still
has that premise in a concurrent execution or for a retired raw span.
"""
from __future__ import annotations

from pcc.proof.allocator_radix_cache_source import (
    cache_hit, cache_offset, cached_base, fill_value, page_in_slab, probe,
)
from pcc.proof.allocator_radix_walk_source import actual_walk
from pcc.proof.arithmetic import both, monus_at_most
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.division import mod_less
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd, monus, sym
from pcc.proof.runtime import Bool, Fn, Nat, Pi, linear, rewrite


def cache_offset_in_bounds(key: Nat) -> Eq[cache_offset(key)+8<=32768,True]:
    return linear(mod_less(key//16,4096,Refl()))


def page_difference_nonwrapping(key: Nat,base: Nat,
        key_bound: Eq[key<281474976710656,True],
        base_bound: Eq[base<281474976710656,True]) -> Eq[
        monus(key,base)<9223372036854775808 and monus(base,key)<9223372036854775808,True]:
    a: Eq[monus(key,base)<9223372036854775808,True] = linear(key_bound,monus_at_most(key,base))
    b: Eq[monus(base,key)<9223372036854775808,True] = linear(base_bound,monus_at_most(base,key))
    return both(a,b)


def below_base_misses(key: Nat,base: Nat,below: Eq[base<=key,False]) -> Eq[page_in_slab(key,base),False]:
    return rewrite(below,Refl())


def beyond_end_misses(key: Nat,base: Nat,lower: Eq[base<=key,True],
        beyond: Eq[key-base<16,False]) -> Eq[page_in_slab(key,base),False]:
    return rewrite(lower,rewrite(beyond,Refl()))


def in_slab_index(key: Nat,base: Nat,lower: Eq[base<=key,True]) -> Eq[base+(key-base),key]:
    return linear(lower)


def hit_agrees(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,span: Nat,key: Nat,
        base: Nat,
        live: Eq[span==0,False], kind: Eq[read(span)(0)==1,True],
        descriptor: Eq[cached_base(read,span),base],
        lower: Eq[base<=key,True],inside: Eq[key-base<16,True],
        coverage: Pi[Nat,lambda i:Fn[Eq[i<16,True],Eq[actual_walk(read,root,base+i),span]]]) -> Eq[
        actual_walk(read,root,key),cache_hit(read,span,key)]:
    authoritative: Eq[actual_walk(read,root,key),span] = rewrite(sym(in_slab_index(key,base,lower)),coverage(key-base)(inside))
    return rewrite(live,rewrite(descriptor,rewrite(lower,rewrite(inside,rewrite(kind,authoritative)))))


def admitted_probe(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,cached: Nat,key: Nat,
        low: Eq[key==0,False],high: Eq[281474976710656<=key,False],
        agrees: Fn[Eq[cache_hit(read,cached,key)==0,False],
                    Eq[actual_walk(read,root,key),cache_hit(read,cached,key)]]) -> Eq[
        probe(read,root,cached,key),actual_walk(read,root,key)]:
    match known(cache_hit(read,cached,key)==0):
        case Inl(miss):
            return rewrite(low,rewrite(high,rewrite(miss,Refl())))
        case Inr(hit):
            return rewrite(low,rewrite(high,rewrite(hit,sym(agrees(hit)))))


def covered_probe(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,cached: Nat,key: Nat,
        base: Nat,low: Eq[key==0,False],high: Eq[281474976710656<=key,False],
        live: Eq[cached==0,False],kind: Eq[read(cached)(0)==1,True],descriptor: Eq[cached_base(read,cached),base],
        coverage: Pi[Nat,lambda i:Fn[Eq[i<16,True],Eq[actual_walk(read,root,base+i),cached]]]) -> Eq[
        probe(read,root,cached,key),actual_walk(read,root,key)]:
    match known(base<=key):
        case Inr(below):
            miss: Eq[cache_hit(read,cached,key)==0,True] = rewrite(live,rewrite(descriptor,rewrite(below,Refl())))
            return admitted_probe(read,root,cached,key,low,high,lambda hit:
                absurd(true_is_false(cache_hit(read,cached,key)==0,miss,hit)))
        case Inl(lower):
            match known(key-base<16):
                case Inr(beyond):
                    miss: Eq[cache_hit(read,cached,key)==0,True] = rewrite(live,rewrite(descriptor,rewrite(lower,rewrite(beyond,Refl()))))
                    return admitted_probe(read,root,cached,key,low,high,lambda hit:
                        absurd(true_is_false(cache_hit(read,cached,key)==0,miss,hit)))
                case Inl(inside):
                    return admitted_probe(read,root,cached,key,low,high,lambda hit:
                        hit_agrees(read,root,cached,key,base,live,kind,descriptor,lower,inside,coverage))


def empty_cache_probe(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,key: Nat,
        low: Eq[key==0,False],high: Eq[281474976710656<=key,False]) -> Eq[
        probe(read,root,0,key),actual_walk(read,root,key)]:
    return rewrite(low,rewrite(high,Refl()))


def object_fill(read: Fn[Nat,Fn[Nat,Nat]],cached: Nat,key: Nat,
        span: Nat,low: Eq[key==0,False],high: Eq[281474976710656<=key,False],
        miss: Eq[cache_hit(read,cached,key)==0,True],
        live: Eq[span==0,False],kind: Eq[read(span)(0)==1,True]) -> Eq[
        fill_value(read,span,cached,key,True),span]:
    return rewrite(low,rewrite(high,rewrite(miss,rewrite(live,rewrite(kind,Refl())))))


def disabled_fill_preserves(read: Fn[Nat,Fn[Nat,Nat]],cached: Nat,key: Nat,
        span: Nat,low: Eq[key==0,False],high: Eq[281474976710656<=key,False],
        miss: Eq[cache_hit(read,cached,key)==0,True],
        live: Eq[span==0,False]) -> Eq[
        fill_value(read,span,cached,key,False),cached]:
    match known(read(span)(0)==1):
        case Inl(kind):
            return rewrite(low,rewrite(high,rewrite(miss,rewrite(live,rewrite(kind,Refl())))))
        case Inr(other):
            return rewrite(low,rewrite(high,rewrite(miss,rewrite(live,rewrite(other,Refl())))))


def not_object_preserves(read: Fn[Nat,Fn[Nat,Nat]],cached: Nat,key: Nat,
        span: Nat,low: Eq[key==0,False],high: Eq[281474976710656<=key,False],
        miss: Eq[cache_hit(read,cached,key)==0,True],
        live: Eq[span==0,False],kind: Eq[read(span)(0)==1,False]) -> Eq[
        fill_value(read,span,cached,key,True),cached]:
    return rewrite(low,rewrite(high,rewrite(miss,rewrite(live,rewrite(kind,Refl())))))

def raw_never_hits(read: Fn[Nat,Fn[Nat,Nat]],span: Nat,key: Nat,
        kind: Eq[read(span)(0)==1,False]) -> Eq[cache_hit(read,span,key),0]:
    match known(span==0):
        case Inl(empty):
            return rewrite(empty,Refl())
        case Inr(live):
            match known(page_in_slab(key,cached_base(read,span))):
                case Inl(inside):
                    return rewrite(live,rewrite(inside,rewrite(kind,Refl())))
                case Inr(outside):
                    return rewrite(live,rewrite(outside,Refl()))


def raw_probe_walks(read: Fn[Nat,Fn[Nat,Nat]],root: Nat,cached: Nat,key: Nat,
        low: Eq[key==0,False],high: Eq[281474976710656<=key,False],
        kind: Eq[read(cached)(0)==1,False]) -> Eq[
        probe(read,root,cached,key),actual_walk(read,root,key)]:
    return rewrite(low,rewrite(high,rewrite(raw_never_hits(read,cached,key,kind),Refl())))
