"""Reusing a machine cell cannot revive its previous logical allocation.

A completed terminal return has cleared the old logical block. A later
reservation at the same exact machine cell publishes a distinct fresh
block and count. The address-to-block mapping for that cell changes;
old block storage remains Gone. The same-address admission and exact
allocator event are caller evidence, not inferred from pointer bits.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,trans,sym,cong,subst
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.memory import Memory,At,Count,same_ptr,is_gone
from pcc.proof.heap_safety import Heap,Sound,Dispose,Allocate,perform
from pcc.proof.gc_refcount_word_agreement import CountWords,flipped_false
from pcc.proof.gc_raw_terminal_heap_agreement import NoOutgoing
from pcc.proof.gc_small_cell_heap_agreement import actual_cell_birth,actual_cell_terminal
from pcc.proof.managed_registry_heap import retired_memory,born_memory,physical_live
from pcc.proof.raw_birth_header_source import birth_header
from pcc.proof.root_transfer import put_away
from pcc.proof.gc_cell_lifecycle_source import Reserved,publish_cell,query_live


def remap_cell(keys:Fn[Nat,Nat],key:Nat,identity:Nat)->Fn[Nat,Nat]:
    return lambda q:identity if q==key else keys(q)


def new_identity(keys:Fn[Nat,Nat],key:Nat,identity:Nat)->Eq[remap_cell(keys,key,identity)(key),identity]:
    return rewrite(nat_eq_refl(key),Refl())


def other_identity(keys:Fn[Nat,Nat],key:Nat,identity:Nat,q:Nat,apart:Eq[q==key,False])->Eq[
        remap_cell(keys,key,identity)(q),keys(q)]:
    return rewrite(apart,Refl())


def old_cell_stays_gone(m:Memory,v:Nat,size:Nat,different:Eq[v==m.next,False])->Eq[
        is_gone(birth_header(retired_memory(m,v),size).heap(v)(0)),True]:
    before=retired_memory(m,v)
    apart:Eq[same_ptr(At(v,0),At(before.next,0)),False]=rewrite(different,Refl())
    raw_same:Eq[born_memory(before,size).heap(v)(0),before.heap(v)(0)]=rewrite(different,Refl())
    gone:Eq[is_gone(before.heap(v)(0)),True]=rewrite(nat_eq_refl(v),Refl())
    return trans(cong(is_gone,trans(put_away(born_memory(before,size),before.next,0,Count(nonneg(1)),v,0,apart),raw_same)),gone)


def actual_reused_cell(h:Heap,m:Memory,old:Nat,size:Nat,keys:Fn[Nat,Nat],key:Nat,
        old_identity:Eq[keys(key),old],different:Eq[old==m.next,False],
        good:Sound[h],words:CountWords(h,m),zero:Eq[h.counts(old),0],unrooted:Eq[h.rooted(old),False],
        none:NoOutgoing(h.edges,old),fresh:Eq[perform(h,Dispose(old)).live(m.next),False],valid:Eq[16<=size,True])->And[
            Eq[is_gone(birth_header(retired_memory(m,old),size).heap(old)(0)),True],
            And[Eq[physical_live(birth_header(retired_memory(m,old),size),remap_cell(keys,key,m.next),key),True],
            And[Eq[query_live(True,publish_cell(Reserved()).state),True],
            And[Sound[perform(perform(h,Dispose(old)),Allocate(m.next))],
                CountWords(perform(perform(h,Dispose(old)),Allocate(m.next)),birth_header(retired_memory(m,old),size))]]]]:
    terminal=actual_cell_terminal(h,m,old,good,words,zero,unrooted,none,keys,key,old_identity)
    after=retired_memory(m,old)
    born=actual_cell_birth(perform(h,Dispose(old)),after,size,terminal.right.right.right.left,
        terminal.right.right.right.right.left,fresh,valid,remap_cell(keys,key,m.next),key,new_identity(keys,key,m.next))
    return Both(old_cell_stays_gone(m,old,size,different),Both(born.right.left,Both(born.left,born.right.right)))
