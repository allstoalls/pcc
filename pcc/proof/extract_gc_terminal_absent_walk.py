"""Bind the actual absent-target branches of both terminal weak scans."""
import ast
from pathlib import Path
from pcc.proof import extract,extract_terminal_weakref_custody as custody
from pcc.proof.extract_late_weakref import verify_body,constant
from pcc.proof.extract_root_transfer import validate_bindings

ROOT=Path(extract.RUNTIME)


def translate(root=ROOT):
    tree=ast.parse((Path(root)/'py_weakref.py').read_text())
    names=('_gc0_hold_target_callbacks','_gc0_clear_target','_weakref_invalidate_gc0_target','_detach_terminal_callbacks','_run_callback_queue')
    validate_bindings(tree,{**{name:('function',name) for name in names},
        **{name:('pcc.unsafe',name) for name in ('ptr_is_null','ptr_eq','load_ptr','store_ptr','global_load_ptr')},
        '_WEAKREF_TARGET':('other','_WEAKREF_TARGET'),'_WEAKREF_NEXT':('other','_WEAKREF_NEXT')})
    for name in names:
        verify_body(tree,name,custody.PINS['py_weakref.py'][name])
    constant(tree,'_WEAKREF_TARGET',16)
    constant(tree,'_WEAKREF_NEXT',40)
    return SOURCE


SOURCE='''"""The exact selected absent-target terminal weak scan memory projection.

Both _gc0_hold_target_callbacks and _gc0_clear_target first compare the
actual target@16 and only on a match do callback/clear/diagnostic work.
The other branch just reads next@40. The unsupported matching branch is
Fault, not an invented no-op. On directory-disabled invalidation the
actual source visits late (hold), main (hold), main (clear), late (clear),
reading main's global head twice. Stack-pair and graph-lock custody are
separate from this projected memory interval.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.prelude import Unit,Tt
from pcc.proof.memory import Memory,Ptr,Global,Out,Done,Fault,Unfinished,bind,load_ptr,is_null,same_ptr


def absent_scan(fuel:Nat,m:Memory,head:Ptr,target:Ptr)->Out[Unit]:
    match fuel:
        case 0:return Unfinished()
        case _:
            return Done(m,Tt()) if is_null(head) else bind(load_ptr(m,head,16),lambda image:lambda shown:
                Fault() if same_ptr(shown,target) else bind(load_ptr(image,head,40),lambda after:lambda following:
                    absent_scan(fuel-1,after,following,target)))


def absent_directory_disabled(m:Memory,late_global:Nat,main_global:Nat,late_fuel:Nat,main_fuel:Nat,target:Ptr)->Out[Unit]:
    return bind(load_ptr(m,Global(late_global),0),lambda image:lambda late:
        bind(absent_scan(late_fuel,image,late,target),lambda after:lambda _:
            bind(load_ptr(after,Global(main_global),0),lambda image:lambda main:
                bind(absent_scan(main_fuel,image,main,target),lambda after:lambda _:
                    bind(load_ptr(after,Global(main_global),0),lambda image:lambda main:
                        bind(absent_scan(main_fuel,image,main,target),lambda after:lambda _:
                            absent_scan(late_fuel,after,late,target)))))))
'''


if __name__=='__main__':print(translate(),end='')
