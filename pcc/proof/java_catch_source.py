"""Generated Java catch source protocol. Owned handle tokens, not GC objects."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.lists import append
from pcc.proof.memory import Null, Ptr
from pcc.proof.runtime import Bool, Data, Nat

# lowerer bfee5b757599408aa6d9fa369e3358bd4b1e493783bd29b09231677e695b18a3
# frame 0e14a2cf6e80d4bb96b0ae726049a27f4de84bcbd89e70a9a020e94721703f73
# sema cd4d7a02067aa392d9b1f71469fd9603072b08eb99d854fba9b6547e3fcc7f0c
# parser 632c8775ad45bf164025e49a6a0dc9f12e2ec944a58e18a930d592d8d31f9ac8
# base_parser c147519a870b18ecbc86bf6f93865b8163ae994cc9339d02a0ebbb59910806a4
# base_sema 201e38663dfa4ef2d18e8b4f54ca73e6da3e00167308b5bb6932b8fd49f6d29c
# object_project deba3cfe0f42051093b0fcdcdc5d5f18557511889d3dadf07e20b8ac76502ce9
# annotation_owner a769e75b0f0fc82464a2eafdc91537c74441d3be56eac2bbc67742f30070c4aa
# object_types 65cfda8717daead8259f9ba6b4405010a31c58ba4c5318f590d40765b1ca4f53
# types 0cac7f06c95b9ab620c16e29aa218ce4f434f4e3a6f629be76ea07729fb6c8d1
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
