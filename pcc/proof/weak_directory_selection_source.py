
"""Logical identity streams at the terminal target-directory cut.

For a fixed dying target and stable callback admission, eligible is the
current target equality AND _callback_can_run. The raw bucket may retain
stale records after early clear; these fail current-target equality.
Only callback-free basic records can be crossed by step_back, so that
reordering leaves the ordered eligible projection unchanged. The main
and late linked lists are the fallback; indexed terminal processing takes
the late stream first and one target's filtered bucket second.

This projection models successful list/bucket edits with valid distinct
identities, exact hash lookups and valid reciprocal linked-list geometry.
It does not assert those low-level premises from arbitrary memory.
The disabled directory always takes the main-list fallback. Restore
prepends the late chain; each admitted entry is inserted oldest first.
"""
from __future__ import annotations
from pcc.proof.lists import append, kept
from pcc.proof.runtime import Nat, Bool, Fn

def remove(rows:list[Nat],ref:Nat)->list[Nat]:
    match rows:
        case []: return []
        case [first,*rest]:
            return remove(rest,ref) if first==ref else [first,*remove(rest,ref)]

def count(rows:list[Nat],ref:Nat)->Nat:
    match rows:
        case []: return 0
        case [first,*rest]: return (1 if first==ref else 0)+count(rest,ref)

def insert_after(prefix:list[Nat],ref:Nat,suffix:list[Nat])->list[Nat]:
    return append(prefix,[ref,*suffix])

def select(main:list[Nat],late:list[Nat],bucket:list[Nat],enabled:Bool,test:Fn[Nat,Bool])->list[Nat]:
    return append(kept(late,test),kept(bucket if enabled else main,test))

def restore_projection(late:list[Nat],bucket:list[Nat],key:Fn[Nat,Bool])->list[Nat]:
    match late:
        case []: return bucket
        case [ref,*rest]:
            old=restore_projection(rest,bucket,key)
            return [ref,*old] if key(ref) else old
