"""Abstract counted-owner obligation for the described byte-view control.

A successful slot move leaves the abstract heap unchanged. The proof does
not model slot addresses, descriptor geometry, byte bounds, or production
atomicity; those obligations remain separate. No Go admission is implied.
"""
from tests.proof.support import check, rejects


OWNER_LIFECYCLE = """
from pcc.proof.heap_safety import (
    Acquire, Allocate, Dispose, Heap, Owned, Release, Run, Stop, Then,
    empty_heap, perform, reachable_is_live,
)

def allocated() -> Heap:
    return perform(empty_heap(), Allocate(0))

def copied() -> Heap:
    return perform(allocated(), Acquire(0))

def remaining() -> Heap:
    return perform(copied(), Release(0))

def released() -> Heap:
    return perform(remaining(), Release(0))

def disposed() -> Heap:
    return perform(released(), Dispose(0))

def live_alias_run() -> Run[empty_heap(), remaining()]:
    return Then(Allocate(0), Refl(), Then(Acquire(0), Refl(), Then(Release(0), Refl(), Stop())))

def live_alias() -> Eq[remaining().live(0), True]:
    return reachable_is_live(remaining(), live_alias_run(), 0, Owned(Refl()))

def one_owner() -> Eq[remaining().counts(0), 1]:
    return Refl()

def final_disposal_run() -> Run[empty_heap(), disposed()]:
    return Then(Allocate(0), Refl(), Then(Acquire(0), Refl(), Then(Release(0), Refl(),
        Then(Release(0), Refl(), Then(Dispose(0), Both(Refl(), Refl()), Stop())))))

def storage_gone() -> Eq[disposed().live(0), False]:
    return Refl()
"""


def test_byte_owner_lifecycle_proof(tmp_path):
    check(tmp_path, OWNER_LIFECYCLE)


def test_disposal_with_live_alias_is_rejected(tmp_path):
    unsafe = OWNER_LIFECYCLE.replace('return perform(remaining(), Release(0))', 'return remaining()').replace(
        'Then(Release(0), Refl(), Then(Dispose(0), Both(Refl(), Refl()), Stop())))))',
        'Then(Dispose(0), Both(Refl(), Refl()), Stop()))))',
    )
    assert unsafe != OWNER_LIFECYCLE
    error = rejects(tmp_path, unsafe, r'Eq\(Nat, 1, 0\) is required')
    assert 'Then(Dispose(0), Both(Refl(), Refl()),' in (tmp_path / 'sample.py').read_text().splitlines()[error.line - 1]
