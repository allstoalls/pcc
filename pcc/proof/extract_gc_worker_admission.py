"""Bind GC worker admission, permanent bar and join to actual runtime source."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized, validate_bindings

ROOT = Path(extract.RUNTIME)
PINS = {
    "freestanding_gc_cycle_incremental.py": {
        "_worker_start": "4471ecac0196676b235f295b76ce1546685a3ad97b0d1454b17909673c1ff6f0",
        "_join_previous_worker": "a149c781db3aefa8ebd36c9af73b06065d1c8fc8e4d84034f7088fef51053f82",
        "pcc_gc_cycle_worker_shutdown": "11ff4c5dd0b8aa3815f22fffb80ea549e0c6d26eec057eff10ec6633c1a9dca7",
        "_join_barred_worker": "05a5b3e800d83494d74bf52c9eb0168cf4cf6a014c417c9c07b92a60f6e9feb3",
        "pcc_gc_cycle_full_end_concurrent": "6bb6e118b3314fcf42152ec323ff4e23217a0ca11fed06344c1a484abe372292",
        "pcc_gc_cycle_full_set_concurrent": "e52759d5e3d0d1bd054d3efedb0fce135dd3d91a19925c763e28bad786ee6095",
        "pcc_gc_cycle_full_worker_main": "82cc9a707accce10c91388219d4c1945acdda56043b0c4f266e8b88aa8cd38db",
        "pcc_gc_cycle_full_step": "71540ca6709ef4a36b2ef1ab56e67e3ebf639ac567e778e6958e35474171da79",
        "_stop": "c4f79411f619abf9a4bb981ec7948c9d967d1faa238df7de3a764ced104cb991",
        "pcc_gc_after_fork_child": "e177e45eb59ef295054a2d4b4e202024cd094b6dfe053d8d3d020043138c0823",
    },
    "py_counted_objects.py": {
        "_prepare": "f02e39f8f7b8af9e002db340590d62a31120ad1493ad744655ba8d7607cab444",
        "pcc_rt_object_alloc": "7ec4bdb621a858742dbe73ee21efbc5a12727b7d04be584052622aaef69729c0",
    },
    "freestanding_thread_kernel_pthread.py": {
        "pcc_thread_start": "2e0d8a3bd2c53e8c25eeb4eee3ca0b0ad0016dc436448ac9325e334d034def80",
        "pcc_thread_join": "ced8f09a901e9a1cecbb845e1527c755004c9792a9f79ec5216a94e6247896fd",
        "_thread_trampoline": "f3473d02b6fdd51e5525eac17d00670929acec358103532c097e47c0be31091d",
        "pcc_thread_vanished": "d214ba0b8921b5b366f3918a9df9f3ae1abff48fcd512677b7d04b1233ee2124",
        "_handle_dispose": "3457fe2203326c96698644d5df46f28b8da3b39a2afb87f496f625fe611c157d",
        "pcc_thread_fork_finish": "9247caccfe3f4a8ab808f711b9509a6f1187966c68336efa432f48df27ca7566",
        "pcc_thread_fork_prepare": "445477fce7cc23b55810433e2edc37f418b37da0628a60b3322ff5af5d7de192",
        "_thread_records_keep_own": "ee5019fae5d351b79bc5553f0ccb6805f6cfb417e963480e6716e0b8562ef4b5",
        "_world_become_sole": "91c6c33d5c42f9e866c83c97bb62527ef29376ea6326a6ebc4062a3f268570a0",
        "_primitive_renew": "844a4b6a83bc753bf054d01028b824c706f02c40e9da3ed2a1f220bef93f2a90",
        "_primitive_current": "6e9154c815709323227e8263016bbff20da3350bb91e97572228e8311655c191",
        "pcc_mutex_free": "f0de27bea2f87ea988b3c3a8aee0c22b9dff3da42aac914f1b067921092651bf",
        "pcc_cond_free": "a41d5e856b7741f400c15b3edac0f5996b5a9835265d1375d1f8845a87ffd5ba",
    },
    "freestanding_posix_process.py": {
        "pcc_posix_fork": "d8f53436c246ceebffbfc40be77c08e41ec3f186abd227acc437edb44a368976",
        "pcc_posix_fork_with_handlers": "c70870176286d4624d9cdfbefbf1cfcfeb8e57f3ac8d99b23e8b88ae870edd0d",
    },
    # The handlers that the C library's fork() runs in a program with extensions.
    "py_capi_fork_runtime.py": {
        "_fork_prepare": "925a3f73d34f588a9732c0a068b87642e84bc721e7a495aba173c6d4134910c2",
        "_fork_parent": "f91ba6e5c7b13cbc1a33682ca8be5c6e2eb7d8569bbe26d165c4bef6405c0a48",
        "_fork_child": "96707bad30ab3a9f11308c82956dd43df8bf6638e38fe13969e8f0c4514107f5",
        "pcc_capi_fork_ready": "698d60248ae42585760d21840e22fa160a83ecd19758f9769a7ae8cd8287135d",
    },
}

# These words cannot gain new owners without reopening this proof cut.
OWNERS = {
    "pcc_gc_full_worker_lifecycle": {
        "_worker_start", "pcc_gc_cycle_worker_shutdown",
        "_join_barred_worker", "pcc_gc_after_fork_child",
    },
    "pcc_gc_full_worker_handle": {"_worker_start", "_join_previous_worker"},
    "pcc_gc_full_concurrent": {"_worker_start", "pcc_gc_cycle_full_worker_main", "pcc_gc_cycle_full_set_concurrent"},
    "pcc_gc_full_worker_shutdown": {"_worker_start", "pcc_gc_cycle_full_worker_main", "pcc_gc_cycle_worker_shutdown"},
    "pcc_gc_full_worker_atexit": {"_worker_start"},
    "pcc_gc_full_worker": {
        "_start", "pcc_gc_cycle_full_worker_main", "_worker_start",
        "pcc_gc_after_fork_child", "pcc_gc_cycle_full_step",
        "pcc_gc_cycle_full_end_concurrent", "pcc_gc_cycle_full_counter",
    },
    "pcc_counted_objects_ready": {"_prepare", "pcc_rt_object_alloc"},
}


def translate(root=ROOT):
    root = Path(root)
    for file, pins in PINS.items():
        tree = ast.parse((root / file).read_text())
        validate_bindings(tree, {name: ("function", name) for name in pins})
        for name, digest in pins.items():
            if hashlib.sha256(normalized(function(tree, name)).encode()).hexdigest() != digest:
                raise ValueError("unsupported worker admission source: " + name)
    actual = {word: set() for word in OWNERS}
    for path in root.glob("*.py"):
        for fn in ast.parse(path.read_text()).body:
            if isinstance(fn, ast.FunctionDef):
                for n in ast.walk(fn):
                    if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in actual:
                        actual[n.value].add(fn.name)
    if actual != OWNERS:
        raise ValueError("unaccounted worker admission owner")
    states = [
        ("freestanding_gc_state.py", "define_global_i32", "pcc_gc_full_concurrent", 2),
        ("freestanding_gc_state.py", "define_global_i32", "pcc_gc_full_worker_lifecycle", 0),
        ("freestanding_gc_state.py", "define_global_i32", "pcc_gc_full_worker_shutdown", 0),
        ("freestanding_gc_state.py", "define_global_i32", "pcc_gc_full_worker", 0),
        ("freestanding_gc_state.py", "define_global_i32", "pcc_gc_full_worker_atexit", 0),
        ("freestanding_gc_state.py", "define_global_ptr_null", "pcc_gc_full_worker_handle", None),
        ("py_counted_objects.py", "define_global_i32", "pcc_counted_objects_ready", 0),
    ]
    for file, op, word, value in states:
        tree = ast.parse((root / file).read_text())
        expected = normalized(ast.parse(f"{op}({word!r}{'' if value is None else ', ' + str(value)})").body[0])
        if sum(normalized(node) == expected for node in tree.body) != 1:
            raise ValueError("changed worker declaration: " + word)
    return '''"""Completed lifecycle-lease transitions for the full collector.

The starter's outer positive-mode read is only a hint; the gate-held
admission rechecks it. A previously admitted starter can finish publication
after the permanent bar but before the bar owner acquires the gate.
The lease-protected join consumes that handle (even after early worker
exit). A new start under the barred gate cannot publish another one.
A successful thread join, valid platform gate exclusion, and the
single-survivor fork reset contract are premises of this projection.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Data, Nat
from pcc.proof.prelude import Cons, List, Nil
from dataclasses import dataclass

def admitted(positive: Bool, shutdown: Bool, worker: Bool) -> Bool:
    return positive and not shutdown and not worker

def started(admission: Bool, success: Bool) -> Nat:
    return 1 if admission and success else 0

def start_joined(old: Nat, admission: Bool) -> Nat:
    return old if admission else 0

def start_handles(old: Nat, admission: Bool, success: Bool) -> Nat:
    return started(admission, success) if admission else old

def close_joined(old: Nat, admission: Bool, success: Bool) -> Nat:
    return start_joined(old, admission) + start_handles(old, admission, success)

def after_join(handle: Nat) -> Nat:
    return 0

def later_starts(handles: Nat, attempts: List[Bool]) -> Nat:
    match attempts:
        case Nil():
            return handles
        case Cons(success, rest):
            return later_starts(start_handles(handles, admitted(False, False, False), success), rest)


# Only completed fork transitions: the parent and child memories are distinct.
# The child retains the inherited handle until an actual join-owner disposes
# it via the vanished-thread branch. This does not model reclaimed OS stack
# memory, raw unfinished starts, or all inherited heap roots.
class ForkState(Data):
    pass

@dataclass(frozen=True)
class F(ForkState):
    handle: Nat
    worker: Bool
    gate: Bool

def fork_state(handle: Nat, worker: Bool, gate: Bool, child: Bool) -> ForkState:
    return F(handle, False, False) if child else F(handle, worker, gate)

def vanished(same_generation: Bool, same_survivor: Bool) -> Bool:
    return not same_generation and not same_survivor

class JoinRoute(Data):
    pass

@dataclass(frozen=True)
class Empty(JoinRoute):
    pass

@dataclass(frozen=True)
class PlatformJoin(JoinRoute):
    pass

@dataclass(frozen=True)
class DisposeCopy(JoinRoute):
    pass

def join_route(handle: Nat, same_generation: Bool, same_survivor: Bool) -> JoinRoute:
    if handle == 0:
        return Empty()
    return DisposeCopy() if vanished(same_generation, same_survivor) else PlatformJoin()


# Projection of the ordinary inherited incremental step. Worker reset makes
# the pacing bypass impossible. An exact collection/materialized table still
# excludes progress; the child reset does not establish that those flags clear.
class ResumeRoute(Data):
    pass

@dataclass(frozen=True)
class Idle(ResumeRoute):
    pass

@dataclass(frozen=True)
class PacingSkip(ResumeRoute):
    pass

@dataclass(frozen=True)
class ExactOwner(ResumeRoute):
    pass

@dataclass(frozen=True)
class StoppedAdvance(ResumeRoute):
    pass

def resume_route(active: Bool, worker: Bool, covered: Bool,
                 collecting: Bool, materialized: Bool) -> ResumeRoute:
    if not active:
        return Idle()
    if worker and covered:
        return PacingSkip()
    if collecting or materialized:
        return ExactOwner()
    return StoppedAdvance()

def child_resume_route(active: Bool, covered: Bool, collecting: Bool,
                       materialized: Bool) -> ResumeRoute:
    return resume_route(active, False, covered, collecting, materialized)
'''

if __name__ == "__main__":
    sys.stdout.write(translate())
