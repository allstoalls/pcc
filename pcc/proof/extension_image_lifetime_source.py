"""Native extension image owner lifetime cut.

After an actual successful open, constructors may already have published
managed references. The preallocated owner is published with the handle
before symbol lookup; there is no close on post-open failure. A retry
reuses the retained image matching its exact path. It does not make an
unsuccessful image a module-search site. Failed open
discards only private metadata. CAS publication changes only the private
node link and list head; the old immutable owner list is retained.
The model assumes platform open failure does not expose a successful
image, and successful CAS and process-lifetime record/handle semantics.
It does not authorize arbitrary external unloading of managed images.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Data
from dataclasses import dataclass

class ImportOwner(Data):pass
@dataclass(frozen=True)
class NoOpen(ImportOwner):pass
@dataclass(frozen=True)
class FailedOpen(ImportOwner):pass
@dataclass(frozen=True)
class Owner(ImportOwner):
    handle: Nat

def acquire_owner(reused: Bool,prepared: Bool,opened: Bool,handle: Nat)->ImportOwner:
    if reused: return Owner(handle)
    if not prepared: return NoOpen()
    if not opened: return FailedOpen()
    return Owner(handle)

def after_lookup(owner: ImportOwner,found: Bool)->ImportOwner:
    return owner

def retained(owner: ImportOwner)->Bool:
    match owner:
        case Owner(_): return True
        case _: return False

def publish_list(handle: Nat,old: list[Nat])->list[Nat]:
    return [handle,*old]


def module_search_visible(symbol_admitted:Bool,code_owner_prepared:Bool)->Bool:
    return symbol_admitted and code_owner_prepared

def live_image_references(other:Nat)->Nat:
    # One unspent reference is owned by the independent image record.
    return other+1
