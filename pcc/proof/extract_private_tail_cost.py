"""Bind structural operation counts of the actual post-world-release GC tail."""
from pathlib import Path
import sys
from pcc.proof import extract_deferred_drop_scope, extract_cext_terminal

ROOT = extract_deferred_drop_scope.ROOT


def translate(root=ROOT):
    # These pinned source checkers cover the actual collector, including the actual
    # queue drain, survivor loop, all-depth release/restore, and typed hold
    # paths. Counts below intentionally exclude code inside decref/callbacks.
    extract_deferred_drop_scope.translate(Path(root))
    extract_cext_terminal.translate(Path(root))
    return '''"""Structural cost of the real private post-verdict release tail.

Count explicit pointer/marker/tag loads and release calls, not the cost of
those calls. The FIFO reads its initial head, then following and owner per
node, and frees each record. The survivor loop loads its pointer, reads a
marker if the marks block exists, and reads a tag only for a marked row.
The mark block pointer is loaded once and its optional raw free is separate.
The inner release/callback work and operating-system waits are not bounded
by these structural counts. World/table depths are released before this
work, as established by the independent private-return scope proof.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool


def fifo_reads(n:Nat)->Nat:
    match n:
        case 0:return 1
        case _:return 2+fifo_reads(n-1)


def fifo_releases(n:Nat)->Nat:
    match n:
        case 0:return 0
        case _:return 1+fifo_releases(n-1)


def fifo_frees(n:Nat)->Nat:
    match n:
        case 0:return 0
        case _:return 1+fifo_frees(n-1)


def survivor_loads(marks:Bool,rows:list[Bool])->Nat:
    match rows:
        case []:return 1
        case [mark,*rest]:return (1+(1 if marks else 0)+(1 if marks and mark else 0))+survivor_loads(marks,rest)


def survivor_releases(rows:list[Bool])->Nat:
    match rows:
        case []:return 0
        case [_,*rest]:return 1+survivor_releases(rest)


def private_frees(marks:Bool)->Nat:
    return 2 if marks else 1
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
