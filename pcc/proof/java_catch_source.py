"""Generated Java catch source protocol. Owned handle tokens, not GC objects."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.lists import append
from pcc.proof.memory import Null, Ptr
from pcc.proof.runtime import Bool, Data, Nat

# lowerer bfee5b757599408aa6d9fa369e3358bd4b1e493783bd29b09231677e695b18a3
# frame 0e14a2cf6e80d4bb96b0ae726049a27f4de84bcbd89e70a9a020e94721703f73
# sema f86f64f6566df6cdb4c50075a055cfdb4a57bbe7e4d45e4118aaa5b1f8eb4aeb
# parser 676e546fd62b94557530b28a3317ce3bbe16c56d1eed61a729acfd2a969add74
# base_parser ebd44f3504d16174cc8adcfc4e6268ba9d5927203be079d56a8eff5e82da4d8d
# base_sema 201e38663dfa4ef2d18e8b4f54ca73e6da3e00167308b5bb6932b8fd49f6d29c
# object_project a9f761d855c792400aa343f13d30a4d630ca3e5ff07631a56ce2b81bbad069ec
# annotation_owner 107deb1d181cc3529be5c6b9e673f8460003ebebb00de5f522a5ad8beaf4fb9c
# blank_final 769ecd06b22cc8312fe3b7a8218d864bac4b311ccebb93c4f6d97da61ef0c47d
# runtime 29e5c05fbd4ef474895796530f8edeec0045742e2d4b3ca98db980e6a5f217ce
# managed_ir 89d547c5c477c024a831751c7eaf82cc1d0db8362c98d2c720bfb3812d0942d0
# managed_runtime 899ef70ae9caeb1ecc787d72917624873a3746bc8055b72f05417b4b5f6c2c15
# backend 682d470c81989e2cb15b776676390f9ec86c9506ea2e5457d1aeaeeaa1632971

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
