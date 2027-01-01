"""Maintain physical managed-registry residency through observed source cuts.

The exact source insertion, private rehash, removal and physical block
release determine the next image. Keys are numeric addresses; block_of
maps them to fresh allocation identities and may change on a later
publication, provided all still-published identities agree. Non-registry
memory writes need their own header-preservation witness. This history
covers those admitted source cuts, not arbitrary production traces.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,Type,impossible,rewrite,nonneg
from pcc.proof.prelude import Eq,Refl,Inl,Inr,cong,sym,trans,Unit,subst
from pcc.proof.memory import Memory,At,Count,is_gone,same_ptr
from pcc.proof.collector_refinement import look
from pcc.proof.allocator_rehash_source import word
from pcc.proof.allocator_hash_probe_source import Hit,Vacancy
from pcc.proof.allocator_probe_roster_source import power_two,occupancy,roster_from
from pcc.proof.allocator_reserve_source import physical_rows
from pcc.proof.allocator_rehash_deterministic import destinations
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_rehash_registry import rehashed_words
from pcc.proof.managed_pointer_remove_registry import removed_words
from pcc.proof.managed_registry_live_transitions import update_resident_live,copy_residents
from pcc.proof.managed_registry_heap import physical_live,born_memory,retired_memory,raw_birth_registry,survivor_physical_storage,fresh_storage_live
from pcc.proof.raw_birth_header_source import birth_header
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.managed_pointer_insert_source import InsertAt,final_word
from pcc.proof.managed_registry_live import found_resident_is_live
from pcc.proof.allocator_bind_probe_result import found


class Registry(Data):pass


@dataclass(frozen=True)
class Image(Registry):
    memory: Memory
    block_of: Fn[Nat,Nat]
    read: Fn[Nat,Nat]


def Residents(reg:Registry)->Type:
    return Pi[Nat,lambda q:Fn[Eq[reg.read(q)==0,False],Eq[physical_live(reg.memory,reg.block_of,reg.read(q)),True]]]


def empty_registry(m:Memory,block_of:Fn[Nat,Nat])->Registry:
    return Image(m,block_of,lambda _:0)


def empty_resident(m:Memory,block_of:Fn[Nat,Nat],q:Nat,nz:Eq[0==0,False])->Eq[physical_live(m,block_of,0),True]:
    return impossible(nz)


def empty_residents(m:Memory,block_of:Fn[Nat,Nat])->Residents(empty_registry(m,block_of)):
    return lambda q:lambda nz:empty_resident(m,block_of,q,nz)


def remapped(r:Registry,keys:Fn[Nat,Nat])->Registry:
    return Image(r.memory,keys,r.read)


def remap_residents(r:Registry,keys:Fn[Nat,Nat],old:Residents(r),
        same:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[keys(r.read(q)),r.block_of(r.read(q))]]])->Residents(remapped(r,keys)):
    return lambda q:lambda nz:rewrite(same(q)(nz),old(q)(nz))


def inserted(r:Registry,keys:Fn[Nat,Nat],slot:Nat,key:Nat)->Registry:
    return Image(r.memory,keys,lambda q:final_word(r.read,InsertAt(slot),key,q))


def created(r:Registry,keys:Fn[Nat,Nat],size:Nat,slot:Nat,key:Nat)->Registry:
    return Image(born_memory(r.memory,size),keys,lambda q:final_word(r.read,InsertAt(slot),key,q))


def initialized_created(r:Registry,keys:Fn[Nat,Nat],size:Nat,slot:Nat,key:Nat)->Registry:
    return Image(birth_header(r.memory,size),keys,lambda q:final_word(r.read,InsertAt(slot),key,q))


def initialized_live(m:Memory,size:Nat,keys:Fn[Nat,Nat],key:Nat,extent:Eq[8<=size,True])->Eq[
        physical_live(birth_header(m,size),keys,key),physical_live(born_memory(m,size),keys,key)]:
    match look(keys(key)==m.next):
        case Inl(same):
            identity=nat_eq_true(keys(key),m.next,same)
            header:Eq[birth_header(m,size).heap(keys(key))(0),Count(nonneg(1))]=subst(
                lambda b:Eq[birth_header(m,size).heap(b)(0),Count(nonneg(1))],sym(identity),
                put_here(born_memory(m,size),m.next,0,Count(nonneg(1))))
            return trans(cong(lambda c:not is_gone(c),header),sym(fresh_storage_live(m,size,keys,key,extent,identity)))
        case Inr(other):
            apart:Eq[same_ptr(At(keys(key),0),At(m.next,0)),False]=rewrite(other,Refl())
            return cong(lambda c:not is_gone(c),put_away(born_memory(m,size),m.next,0,Count(nonneg(1)),keys(key),0,apart))


def copied(r:Registry,limit:Nat,bits:Nat,home:Fn[Nat,Nat])->Registry:
    return Image(r.memory,r.block_of,lambda q:rehashed_words(limit,r.read,bits,home,q))


def released(r:Registry,block:Nat,bits:Nat,origin:Nat,home:Fn[Nat,Nat])->Registry:
    return Image(retired_memory(r.memory,block),r.block_of,lambda q:removed_words(bits,origin,r.read,home,q))


class Action(Data):pass


@dataclass(frozen=True)
class Publish(Action):
    keys:Fn[Nat,Nat]
    slot:Nat
    key:Nat
    bits:Nat
    home:Fn[Nat,Nat]


@dataclass(frozen=True)
class AllocatePublish(Action):
    keys:Fn[Nat,Nat]
    size:Nat
    slot:Nat
    key:Nat
    bits:Nat
    home:Fn[Nat,Nat]


@dataclass(frozen=True)
class AllocateInitializedPublish(Action):
    keys:Fn[Nat,Nat]
    size:Nat
    slot:Nat
    key:Nat
    bits:Nat
    home:Fn[Nat,Nat]


@dataclass(frozen=True)
class Rehash(Action):
    limit:Nat
    bits:Nat
    home:Fn[Nat,Nat]


@dataclass(frozen=True)
class RemoveRelease(Action):
    block:Nat
    bits:Nat
    origin:Nat
    home:Fn[Nat,Nat]


@dataclass(frozen=True)
class HeaderFrame(Action):
    memory:Memory


@dataclass(frozen=True)
class ResidentFrame(Action):
    """A cell allocation or return changes no raw-registry resident."""
    memory:Memory


def effect(r:Registry,action:Action)->Registry:
    match action:
        case Publish(keys,slot,key,_,_):return inserted(r,keys,slot,key)
        case AllocatePublish(keys,size,slot,key,_,_):return created(r,keys,size,slot,key)
        case AllocateInitializedPublish(keys,size,slot,key,_,_):return initialized_created(r,keys,size,slot,key)
        case Rehash(limit,bits,home):return copied(r,limit,bits,home)
        case RemoveRelease(block,bits,origin,home):return released(r,block,bits,origin,home)
        case HeaderFrame(m):return Image(m,r.block_of,r.read)
        case ResidentFrame(m):return Image(m,r.block_of,r.read)


class PublishInput[r:Registry,keys:Fn[Nat,Nat],slot:Nat,key:Nat,bits:Nat,home:Fn[Nat,Nat]](Data):pass


@dataclass(frozen=True)
class PublishCut[r:Registry,keys:Fn[Nat,Nat],slot:Nat,key:Nat,bits:Nat,home:Fn[Nat,Nat]](PublishInput[r,keys,slot,key,bits,home]):
    chosen:Eq[managed_probe(roster_from(bits,home(key),0,power_two(bits)),r.read,key),Vacancy(slot)]
    same:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[keys(r.read(q)),r.block_of(r.read(q))]]]
    live:Eq[physical_live(r.memory,keys,key),True]


class BirthInput[r:Registry,keys:Fn[Nat,Nat],size:Nat,slot:Nat,key:Nat,bits:Nat,home:Fn[Nat,Nat]](Data):pass


@dataclass(frozen=True)
class BirthCut[r:Registry,keys:Fn[Nat,Nat],size:Nat,slot:Nat,key:Nat,bits:Nat,home:Fn[Nat,Nat]](BirthInput[r,keys,size,slot,key,bits,home]):
    chosen:Eq[managed_probe(roster_from(bits,home(key),0,power_two(bits)),r.read,key),Vacancy(slot)]
    same:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[keys(r.read(q)),r.block_of(r.read(q))]]]
    extent:Eq[8<=size,True]
    identity:Eq[keys(key),r.memory.next]
    separated:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[keys(r.read(q))==r.memory.next,False]]]


class ReleaseInput[r:Registry,block:Nat,bits:Nat,origin:Nat,home:Fn[Nat,Nat]](Data):pass


@dataclass(frozen=True)
class ReleaseCut[r:Registry,block:Nat,bits:Nat,origin:Nat,home:Fn[Nat,Nat]](ReleaseInput[r,block,bits,origin,home]):
    inside:Eq[origin<power_two(bits),True]
    nonfull:Eq[occupancy(r.read,power_two(bits))<power_two(bits),True]
    selected:Eq[r.read(origin)==0,False]
    identity:Eq[r.block_of(r.read(origin)),block]
    hits:Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[r.read(q)==0,False],
        Eq[managed_probe(roster_from(bits,home(r.read(q)),0,power_two(bits)),r.read,r.read(q)),Hit(q)]]]]
    separated:Pi[Nat,lambda key:Fn[Eq[key==r.read(origin),False],Eq[r.block_of(key)==block,False]]]
    outside:Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),False],Eq[removed_words(bits,origin,r.read,home,q),0]]]


def Admitted(r:Registry,action:Action)->Type:
    match action:
        case Publish(keys,slot,key,bits,home):return PublishInput[r,keys,slot,key,bits,home]
        case AllocatePublish(keys,size,slot,key,bits,home):return BirthInput[r,keys,size,slot,key,bits,home]
        case AllocateInitializedPublish(keys,size,slot,key,bits,home):return BirthInput[r,keys,size,slot,key,bits,home]
        case Rehash(_,_,_):return Unit
        case RemoveRelease(block,bits,origin,home):return ReleaseInput[r,block,bits,origin,home]
        case HeaderFrame(m):return Pi[Nat,lambda k:Eq[physical_live(m,r.block_of,k),physical_live(r.memory,r.block_of,k)]]
        case ResidentFrame(m):return Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[physical_live(m,r.block_of,r.read(q)),physical_live(r.memory,r.block_of,r.read(q))]]]


def release_resident(r:Registry,block:Nat,bits:Nat,origin:Nat,home:Fn[Nat,Nat],
        inside:Eq[origin<power_two(bits),True],nonfull:Eq[occupancy(r.read,power_two(bits))<power_two(bits),True],
        selected:Eq[r.read(origin)==0,False],
        hits:Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),True],Fn[Eq[r.read(q)==0,False],
            Eq[managed_probe(roster_from(bits,home(r.read(q)),0,power_two(bits)),r.read,r.read(q)),Hit(q)]]]],
        old:Residents(r),separated:Pi[Nat,lambda key:Fn[Eq[key==r.read(origin),False],Eq[r.block_of(key)==block,False]]],
        outside:Pi[Nat,lambda q:Fn[Eq[q<power_two(bits),False],Eq[removed_words(bits,origin,r.read,home,q),0]]],
        q:Nat,nz:Eq[removed_words(bits,origin,r.read,home,q)==0,False])->Eq[
            physical_live(retired_memory(r.memory,block),r.block_of,removed_words(bits,origin,r.read,home,q)),True]:
    match look(q<power_two(bits)):
        case Inl(bound):
            return survivor_physical_storage(r.memory,block,r.block_of,bits,origin,r.read,home,
                inside,nonfull,selected,hits,old,separated,q,bound,nz)
        case Inr(away):
            bad:Eq[True,False]=trans(sym(cong(lambda n:n==0,outside(q)(away))),nz)
            return impossible(bad)


def step_residents(before:Registry,action:Action,admitted:Admitted(before,action),old:Residents(before))->Residents(effect(before,action)):
    match action:
        case Publish(keys,slot,key,_,_):
            match admitted:
                case PublishCut(_,same,live):
                    return lambda q:lambda nz:update_resident_live(before.read,slot,key,lambda k:physical_live(before.memory,keys,k),
                        remap_residents(before,keys,old,same),live,q,nz)
        case AllocatePublish(keys,size,slot,key,_,_):
            match admitted:
                case BirthCut(_,same,extent,identity,separated):
                    return lambda q:lambda nz:raw_birth_registry(before.memory,size,keys,before.read,slot,key,
                        extent,identity,remap_residents(before,keys,old,same),separated,q,nz)
        case AllocateInitializedPublish(keys,size,slot,key,_,_):
            match admitted:
                case BirthCut(_,same,extent,identity,separated):
                    return lambda q:lambda nz:trans(initialized_live(before.memory,size,keys,final_word(before.read,InsertAt(slot),key,q),extent),
                        raw_birth_registry(before.memory,size,keys,before.read,slot,key,extent,identity,
                            remap_residents(before,keys,old,same),separated,q,nz))
        case Rehash(limit,bits,home):
            prior:Fn[Nat,Nat]=before.read
            destination:Fn[Nat,Nat]=lambda i:destinations(limit,prior,bits,lambda j:home(prior(j)),i)
            return lambda q:lambda nz:copy_residents(physical_rows(limit),prior,destination,lambda _:0,
                lambda k:physical_live(before.memory,before.block_of,k),old,empty_residents(before.memory,before.block_of),q,nz)
        case RemoveRelease(block,bits,origin,home):
            match admitted:
                case ReleaseCut(inside,nonfull,selected,_,hits,separated,outside):
                    return lambda q:lambda nz:release_resident(before,block,bits,origin,home,inside,nonfull,selected,hits,old,separated,outside,q,nz)
        case HeaderFrame(_):
            return lambda q:lambda nz:trans(admitted(before.read(q)),old(q)(nz))
        case ResidentFrame(_):
            return lambda q:lambda nz:trans(admitted(q)(nz),old(q)(nz))


class RegistryHistory[before:Registry,after:Registry](Data):pass


@dataclass(frozen=True)
class Stop[r:Registry](RegistryHistory[r,r]):pass


@dataclass(frozen=True)
class Next[before:Registry,after:Registry](RegistryHistory[before,after]):
    action:Action
    admitted:Admitted(before,action)
    rest:RegistryHistory[effect(before,action),after]


def history_residents(before:Registry,after:Registry,history:RegistryHistory[before,after],old:Residents(before))->Residents(after):
    match history:
        case Stop():return old
        case Next(action,admitted,rest):return history_residents(effect(before,action),after,rest,step_residents(before,action,admitted,old))


def positive_after_history(before:Registry,after:Registry,history:RegistryHistory[before,after],old:Residents(before),
        rows:list[Nat],key:Nat,hit:Eq[found(managed_probe(rows,after.read,key)),True])->Eq[physical_live(after.memory,after.block_of,key),True]:
    return found_resident_is_live(rows,after.read,key,lambda k:physical_live(after.memory,after.block_of,k),
        history_residents(before,after,history,old),hit)
