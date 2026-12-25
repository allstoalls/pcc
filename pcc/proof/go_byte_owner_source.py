"""Projected Go byte-owner result and transfer; generated, do not edit.

Zeroed, registered allocation and a serialized live carrier are premises
from the checked shared allocator source. No collector algorithm is changed
or established by this model. Root count measures only the fresh result.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.memory import Null, Ptr
from pcc.proof.runtime import Bool, Data, Nat, suc

# native_bytealg.emit_locked_make_no_zero 205f2cd28dbdac51cc25648d9cb9513f4ad488170c43c2ba3977756788dc0fff
# scalar_slice_group.lower_body debafd3a6f5f38526f1519d527d0cf041633b8905484fac57c171181b2955e6d
# scalar_slice_group.statement 0d5f384b1664fca52983f4dad41bf32ac0ba0e75db6ca6f93ff06fa459102cd3
# scalar_slice_group.retire 60e74369a1e9b6ccf30c6d905dfa9e1d698882457cc470aa1d33dc5f010a5041
# scalar_slice_group.checked_index_address b7771bbac6fe8270e4247a8558c4b397391eb5c0ea9aca6f3ddc2ef28c99d2d3
# scalar_slice_runtime.descriptor 279c41e290f8fc4697ca07ac36e96f553a4b77868e0078fc5fe5aaa8318ee231
# scalar_slice_runtime.allocate 2964253317830fefd4f890d81a78835c8368f90131997e8a6eb7244b28720c0f
# py_shared_managed._new_handle cf84cee9e3a9a5db31341bafed7552a1cd79efe7f5130a6bb159818974857f16
# py_shared_managed._layout b10ada701349c42190daa8209576394796e94c81c5ab1c67ff392c389bd2dd16
# py_shared_managed.pcc_rt_managed_alloc a4986171ac0d1117a3226fbc6fa4145cd139886c0f83d31455dce9500cfc1553
# py_shared_managed.pcc_rt_managed_drop bd8b126096ac23b4439e9e21dc9592da41cf81ab5569aaf47ff6e3427e53d5e0
# py_obj.pcc_gc_alloc 8c3cff0c64264f53b8f11228b0bb19635582c0a4ba4a70e38f31cc395d4c7e29

class ByteResult(Data):
    pass

@dataclass(frozen=True)
class Refused(ByteResult):
    owner: Ptr
    length: Nat
    baseline: Nat
    status: Nat

@dataclass(frozen=True)
class Published(ByteResult):
    owner: Ptr
    length: Nat
    capacity: Nat
    baseline: Nat
    zeroed: Bool

def outcome(slots_ok: Bool, length_ok: Bool, allocation_ok: Bool,
            old_owner: Ptr, old_length: Nat, baseline: Nat,
            new_owner: Ptr, length: Nat, failure: Nat) -> ByteResult:
    return (Refused(old_owner, old_length, baseline, 3) if not slots_ok
            else Refused(old_owner, old_length, baseline, 2) if not length_ok
            else Refused(old_owner, old_length, baseline, failure) if not allocation_ok
            else Published(new_owner, length, length, baseline, True))

def roots(result: ByteResult) -> Nat:
    match result:
        case Refused(_, _, baseline, _):
            return baseline
        case Published(_, _, _, baseline, _):
            return suc(baseline)

def retire(result: ByteResult) -> ByteResult:
    match result:
        case Refused(owner, length, baseline, status):
            return Refused(owner, length, baseline, status)
        case Published(_, _, _, baseline, _):
            return Refused(Null(), 0, baseline, 0)
