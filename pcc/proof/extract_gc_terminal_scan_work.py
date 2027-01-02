"""Instrument exact selected terminal weak scans with one next-load unit."""
from pathlib import Path
from pcc.proof import extract_gc_terminal_absent_walk as terminal

ROOT=terminal.ROOT


def translate(root=ROOT):
    terminal.translate(Path(root))
    return SOURCE


SOURCE='''"""A work annotation of actual directory-disabled absent-target scans.

The exact source projection's each nonnull row does one target load and
one next-link load; no match means no callback hold, target store or
logging. Count one unit at each next-link read. This is an instrumented
source projection, not an actual runtime counter or elapsed time. The
actual source calls late, main, main, late in the disabled branch.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,suc
from pcc.proof.memory import Memory,Ptr,Global,At,Out,Done,Fault,Unfinished,bind,load_ptr,is_null,same_ptr


def counted_absent_scan(fuel:Nat,m:Memory,head:Ptr,target:Ptr)->Out[Nat]:
    match fuel:
        case 0:return Unfinished()
        case _:
            return Done(m,0) if is_null(head) else bind(load_ptr(m,head,16),lambda image:lambda shown:
                Fault() if same_ptr(shown,target) else bind(load_ptr(image,head,40),lambda after:lambda following:
                    bind(counted_absent_scan(fuel-1,after,following,target),lambda end:lambda visits:Done(end,suc(visits)))))


def counted_directory_disabled(m:Memory,late_global:Nat,main_global:Nat,late_fuel:Nat,main_fuel:Nat,target:Ptr)->Out[Nat]:
    return bind(load_ptr(m,Global(late_global),0),lambda image:lambda late:
        bind(counted_absent_scan(late_fuel,image,late,target),lambda after:lambda left:
            bind(load_ptr(after,Global(main_global),0),lambda image:lambda main:
                bind(counted_absent_scan(main_fuel,image,main,target),lambda after:lambda first:
                    bind(load_ptr(after,Global(main_global),0),lambda image:lambda main:
                        bind(counted_absent_scan(main_fuel,image,main,target),lambda after:lambda second:
                            bind(counted_absent_scan(late_fuel,after,late,target),lambda end:lambda right:Done(end,left+first+second+right))))))))


def counted_repeat_disabled(m:Memory,late_global:Nat,main_global:Nat,late_fuel:Nat,main_fuel:Nat,targets:list[Nat])->Out[Nat]:
    match targets:
        case []:return Done(m,0)
        case [v,*rest]:return bind(counted_directory_disabled(m,late_global,main_global,late_fuel,main_fuel,At(v,0)),lambda after:lambda visits:
            bind(counted_repeat_disabled(after,late_global,main_global,late_fuel,main_fuel,rest),lambda end:lambda later:
                Done(end,later+visits)))
'''


if __name__=='__main__':print(translate(),end='')
