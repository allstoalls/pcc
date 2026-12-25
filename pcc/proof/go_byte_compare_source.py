"""Projected full byte comparison read/owner states; generated, do not edit.

Existing registered allocation, serialized live handles and their stable
storage are premises. The comparison borrows both cells without publication;
only the existing caller retires distinct acquisitions. No GC claim beyond
that source-bound conditional protocol is made here.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Data, Nat, suc

# native_byte_compare.emit_locked_compare ce99e1ee365c2c2c11a3212b0009c399713ee267d6cbb73051efceabe70a3fab
# byte_compare_group.lower a97da054724189fa41f30124bfadd384c52439091a8779d8f2a74e9fbaeaa3d9
# byte_compare_group.lower_body e8f402407458884e2ed4a2ae81c5bcdb970368d91ae7b78e9d955602b6f6a984
# byte_compare_group.retire e08cee857278f65526cdd4d7913fe488f8b0a5d6dcd32e5e7c9c63fa52b33253
# byte_compare_group.acquire d8de23cf272abec0ed4811c43cecee0d79c0f7852f3099774906af5d494cc553
# byte_compare_group.owner_operand d163b79ec084eb87825e5ecf231cbba4dbc379e2381e1f4b065686593943064e
# byte_compare_group.store_byte 8777186dd8e327b1f5e0cd530f3c1539f62c06acd23e40fc1924f83b8fba74d4
# byte_compare_group.statement 98ab03d8922fd52c88c3276e34e3751e460275af4a6d4e656a826fec63a83225
# py_shared_managed.pcc_rt_managed_element_count 72cd5c2358cc1e7427b192a416e87932470cb0c839e5d37307c337003882f70c
# py_shared_managed.pcc_rt_managed_data b28817e5679c00d187ff204ffb2e47c91ddad0488b55f2506a29a276044322af
# py_shared_managed.pcc_rt_managed_drop bd8b126096ac23b4439e9e21dc9592da41cf81ab5569aaf47ff6e3427e53d5e0

class Owners(Data):
    pass

@dataclass(frozen=True)
class Pair(Owners):
    baseline: Nat
    left: Bool
    right: Bool

def roots(state: Owners) -> Nat:
    match state:
        case Pair(base, left, right):
            return suc(suc(base)) if left and right else suc(base) if left or right else base

def registered_left(base: Nat, success: Bool) -> Owners:
    return Pair(base, success, False)

def registered_right(state: Owners, success: Bool) -> Owners:
    match state:
        case Pair(base, left, _):
            return Pair(base, left, success)

def borrowed_compare(state: Owners) -> Owners:
    return state

def retired(state: Owners) -> Owners:
    match state:
        case Pair(base, _, _):
            return Pair(base, False, False)

def extent(a: Nat, b: Nat) -> Nat:
    return a if a < b else b
