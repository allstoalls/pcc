"""First side publication on an admitted, exclusively held descriptor."""
from __future__ import annotations

from pcc.proof.allocator_side_cold_source import arena_next, arena_start, publication, resolved
from pcc.proof.runtime import Nat, Fn, Pi, linear, rewrite
from pcc.proof.prelude import Eq, Refl


def cold_lookup() -> Eq[publication(0,0,0,0),0]:
    return Refl()


def failed_mapping(create: Nat, enabled: Eq[create==0,False]) -> Eq[
        publication(0,0,create,0),0]:
    return rewrite(enabled,Refl())


def first_publication(create: Nat, base: Nat, enabled: Eq[create==0,False]) -> Eq[
        publication(0,0,create,base),base]:
    return rewrite(enabled,Refl())


def rechecked_mapping(create: Nat, base: Nat, allocated: Nat,
        enabled: Eq[create==0,False], live: Eq[base==0,False]) -> Eq[
        publication(0,base,create,allocated),base]:
    return rewrite(enabled,rewrite(live,Refl()))


def warm_preserves(base: Nat, locked: Nat, create: Nat, allocated: Nat,
        live: Eq[base==0,False]) -> Eq[publication(base,locked,create,allocated),base]:
    return rewrite(live,Refl())


def first_then_lookup(base: Nat,index: Nat,live: Eq[base==0,False]) -> Eq[
        resolved(publication(publication(0,0,1,base),0,0,0),index),base+index*8]:
    return rewrite(warm_preserves(base,0,0,0,live),rewrite(live,Refl()))


def fresh_bump(count: Nat,used: Nat,fresh: Nat,
        positive: Eq[count==0,False],size: Eq[65536<count*8,False],
        live: Eq[fresh==0,False]) -> Eq[arena_next(0,used,count,fresh),count*8]:
    return rewrite(positive,rewrite(size,rewrite(live,Refl())))


def fresh_start(count: Nat,used: Nat,fresh: Nat,
        positive: Eq[count==0,False],size: Eq[65536<count*8,False]) -> Eq[
        arena_start(0,used,count,fresh),fresh]:
    return rewrite(positive,rewrite(size,Refl()))


def reuse_start(arena: Nat,used: Nat,count: Nat,fresh: Nat,
        positive: Eq[count==0,False],size: Eq[65536<count*8,False],
        live: Eq[arena==0,False],fits: Eq[65536<used+count*8,False]) -> Eq[
        arena_start(arena,used,count,fresh),arena+used]:
    return rewrite(positive,rewrite(size,rewrite(live,rewrite(fits,Refl()))))


def reuse_bump(arena: Nat,used: Nat,count: Nat,fresh: Nat,
        positive: Eq[count==0,False],size: Eq[65536<count*8,False],
        live: Eq[arena==0,False],fits: Eq[65536<used+count*8,False]) -> Eq[
        arena_next(arena,used,count,fresh),used+count*8]:
    return rewrite(positive,rewrite(size,rewrite(live,rewrite(fits,Refl()))))


def failed_fresh_bump(count: Nat,used: Nat,
        positive: Eq[count==0,False],size: Eq[65536<count*8,False]) -> Eq[
        arena_next(0,used,count,0),used]:
    return rewrite(positive,rewrite(size,Refl()))


def carved_word_zero(read: Fn[Nat,Nat],used: Nat,count: Nat,k: Nat,
        room: Eq[k<count,True],fits: Eq[used+count*8<=65536,True],
        zero_suffix: Pi[Nat,lambda offset:Fn[Eq[used<=offset,True],
                                             Fn[Eq[offset+8<=65536,True],Eq[read(offset),0]]]]) -> Eq[
        read(used+k*8),0]:
    return zero_suffix(used+k*8)(linear())(linear(room,fits))


def carved_word_before_next(used: Nat,count: Nat,k: Nat,room: Eq[k<count,True]) -> Eq[
        used+k*8+8<=used+count*8,True]:
    return linear(room)


def fresh_resolved(count: Nat,used: Nat,fresh: Nat,k: Nat,
        positive: Eq[count==0,False],size: Eq[65536<count*8,False],
        live: Eq[fresh==0,False]) -> Eq[
        resolved(publication(0,0,1,arena_start(0,used,count,fresh)),k),fresh+k*8]:
    return rewrite(fresh_start(count,used,fresh,positive,size),rewrite(live,Refl()))


def reused_resolved(arena: Nat,used: Nat,count: Nat,fresh: Nat,k: Nat,
        positive: Eq[count==0,False],size: Eq[65536<count*8,False],
        live: Eq[arena==0,False],fits: Eq[65536<used+count*8,False],
        address: Eq[arena+used==0,False]) -> Eq[
        resolved(publication(0,0,1,arena_start(arena,used,count,fresh)),k),arena+used+k*8]:
    return rewrite(reuse_start(arena,used,count,fresh,positive,size,live,fits),
        rewrite(address,Refl()))
