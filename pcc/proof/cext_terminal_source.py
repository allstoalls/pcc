"""Actual C-extension hold handoff and completion accounting.

The source shares one direct-disposal predicate: class/Thread/extension targets
give back every cleared counted edge. C-extension nodes do not enter the
forced-zero path. Each keeps the real original collector hold, remains
a counted object, and enters the ordinary survivor array. For a still
unreachable registry-proven extension, the same index gets a private
one-byte marker, allocated lazily and zero initialized. A selected Thread
uses the same marker and its separate typed release watch; the following
extension-specific watch projection applies only to the C-extension arm. The marker is
not another object owner. Index bounds are checked by the source, and
original survivors plus dropped holds fit count+1.

After the full verdict and every borrowed table/world level have ended,
the source releases exactly one actual hold. The extension outcome watch
is a new TLS-private stack record, initialized to zero and restored to its
prior pointer. Only terminal result for the exact watched object writes
its status. 0: no matching terminal completion; 1: completed; 2:
resurrected. Only a marked entry with outcome 1 increases the collection
count. Matching is by identity while the terminal call owns its result,
not by reading the address after deallocation. No zero-count object is
published into a resumed world by this collector; any other legitimate
owners can keep the object alive. A raw C pointer, arbitrary foreign
misbehavior and allocator retirement failure are separate ABI/allocator
premises, not evidence of a physical free.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat, Bool, Fn


def marked_entries(items: list[Bool]) -> Nat:
    match items:
        case []:
            return 0
        case [mark,*rest]:
            return marked_entries(rest)+(1 if mark else 0)


def selected_entries(items: list[Bool]) -> Nat:
    match items:
        case []:
            return 0
        case [_,*rest]:
            return selected_entries(rest)+1


def count_outcome(mark: Bool,status: Nat) -> Nat:
    return 1 if mark and status==1 else 0


def completed(items: list[tuple[Bool,Nat]]) -> Nat:
    match items:
        case []:
            return 0
        case [(mark,status),*rest]:
            return completed(rest)+count_outcome(mark,status)


def marked_count(items: list[tuple[Bool,Nat]]) -> Nat:
    match items:
        case []:
            return 0
        case [(mark,_),*rest]:
            return marked_count(rest)+(1 if mark else 0)


def record_result(target: Nat,actual: Nat,old: Nat,result: Nat) -> Nat:
    return result if target==actual else old


def restore_watch(previous: Nat,current: Nat) -> Nat:
    return previous


def mark_at(old: Fn[Nat,Bool],index: Nat) -> Fn[Nat,Bool]:
    return lambda i: True if i==index else old(i)


def apply_markers(items: list[Bool],start: Nat,old: Fn[Nat,Bool]) -> Fn[Nat,Bool]:
    match items:
        case []:
            return old
        case [mark,*rest]:
            return apply_markers(rest,start+1,mark_at(old,start) if mark else old)


def empty_marks() -> Fn[Nat,Bool]:
    return lambda _:False
