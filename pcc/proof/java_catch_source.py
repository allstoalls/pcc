"""Generated Java catch source protocol. Owned handle tokens, not GC objects."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.lists import append
from pcc.proof.memory import Null, Ptr
from pcc.proof.runtime import Bool, Data, Nat

# lowerer c759da43870253a12ea1218a9d5119dd695f2ee17f349f1164c51f23c5ee54d9
# frame 0e14a2cf6e80d4bb96b0ae726049a27f4de84bcbd89e70a9a020e94721703f73
# sema 0d591e632ef7107b1a9af1b214b964d4ce3e79f6aa5c6d1e69a93f9bbaab1917
# parser 45c15cd4daefc55c2dc4f7126d5c33b4e87275993c1552a039fa2bb0633882ac
# base_parser c147519a870b18ecbc86bf6f93865b8163ae994cc9339d02a0ebbb59910806a4
# base_sema 201e38663dfa4ef2d18e8b4f54ca73e6da3e00167308b5bb6932b8fd49f6d29c
# object_project 6671798bacb01aec6f68e76ce6be3cb04945a2dd3bb499e8ff7ff996c971bd74
# annotation_owner c64ec99366f356d684a66e803074b311071d5d516da3d2e7001469353c8ce656
# object_types 97b16fcd20614a282571a2420133d86fc12ca4fa7e198710c46b31fe46d7194c
# types 0cac7f06c95b9ab620c16e29aa218ce4f434f4e3a6f629be76ea07729fb6c8d1
# blank_final 769ecd06b22cc8312fe3b7a8218d864bac4b311ccebb93c4f6d97da61ef0c47d
# runtime 6b1c7edefe31eac86482e2b02e066d6e772ae73fd957fe429dd7bc3fe2748242
# managed_ir 89d547c5c477c024a831751c7eaf82cc1d0db8362c98d2c720bfb3812d0942d0
# managed_runtime 899ef70ae9caeb1ecc787d72917624873a3746bc8055b72f05417b4b5f6c2c15
# backend 7f63202916e693ec39cd5b0cb3189223ad54bc49be9520919769314076a2d08f

class Slot(Data):
    pass

@dataclass(frozen=True)
class AtSlot(Slot):
    index: Nat
    owner: Ptr

class Action(Data):
    pass

@dataclass(frozen=True)
class Clear(Action):
    index: Nat

@dataclass(frozen=True)
class Drop(Action):
    owner: Ptr

@dataclass(frozen=True)
class InstallCatch(Action):
    owner: Ptr

@dataclass(frozen=True)
class InstallDelivery(Action):
    owner: Ptr

@dataclass(frozen=True)
class ClearDelivery(Action):
    pass

@dataclass(frozen=True)
class ClearPending(Action):
    pass

@dataclass(frozen=True)
class EnterCleanup(Action):
    pass

@dataclass(frozen=True)
class RetireLocals(Action):
    pass

@dataclass(frozen=True)
class Resume(Action):
    owner: Ptr

class Result(Data):
    pass

@dataclass(frozen=True)
class Cleaned(Result):
    slots: list[Slot]
    events: list[Action]
    locals: list[Slot]
    exception: Ptr


def drop_pair(slot: Slot) -> list[Action]:
    match slot:
        case AtSlot(index, owner):
            return [Clear(index), Drop(owner)]


def finish_one(slot: Slot, rest: Result) -> Result:
    match slot, rest:
        case (AtSlot(index, owner), Cleaned(slots, events, locals, exception)):
            return Cleaned([AtSlot(index, Null()), *slots], append(events, drop_pair(slot)), locals, exception)


def clean_pending(slots: list[Slot], locals: list[Slot], exception: Ptr) -> Result:
    match slots:
        case []:
            return Cleaned([], [], locals, exception)
        case [slot, *rest]:
            return finish_one(slot, clean_pending(rest, locals, exception))


def bind_owner(owner: Ptr, previous: Ptr) -> list[Action]:
    return [InstallCatch(owner), ClearDelivery(), Drop(previous)]


def raise_local(owner: Ptr) -> list[Action]:
    return [InstallDelivery(owner), ClearPending(), EnterCleanup()]


def capture_landing(owner: Ptr) -> list[Action]:
    return [InstallDelivery(owner), EnterCleanup()]


def escape_owner(owner: Ptr) -> list[Action]:
    return append([RetireLocals()], [ClearDelivery(), Resume(owner)])

class Route(Data):
    pass

@dataclass(frozen=True)
class Selected(Route):
    index: Nat
    owner: Ptr

@dataclass(frozen=True)
class Enclosing(Route):
    owner: Ptr


def select(matches: list[Bool], owner: Ptr, index: Nat) -> Route:
    match matches:
        case []:
            return Enclosing(owner)
        case [found, *rest]:
            if found:
                return Selected(index, owner)
            return select(rest, owner, index + 1)
