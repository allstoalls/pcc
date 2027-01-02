"""Exact selected disabled weakref diagnostic branch, including tag read."""
import ast
from pathlib import Path
from pcc.proof import extract,extract_late_weakref
from pcc.proof.extract_root_transfer import normalized,validate_bindings
from pcc.proof.extract_primary_side_index import function

ROOT=Path(extract.RUNTIME)


def translate(root=ROOT):
    root=Path(root)
    extract_late_weakref.translate(root/'py_weakref.py',root/'freestanding_gc_cycle_collector.py')
    tree=ast.parse((root/'py_runtime_log.py').read_text())
    name='pcc_diagnostics_runtime_log_event_code'
    validate_bindings(tree,{name:('function',name),'pcc_diagnostics_runtime_log_event_code_enabled':('function','pcc_diagnostics_runtime_log_event_code_enabled'),
        'atomic_load_i32':('pcc.unsafe','atomic_load_i32'),'global_addr':('pcc.unsafe','global_addr')})
    actual=function(tree,name)
    words=actual.body[1:] if ast.get_docstring(actual) is not None else actual.body
    expected=ast.parse('if atomic_load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0, "relaxed") == 0:\n    return\npcc_diagnostics_runtime_log_event_code_enabled(category, event, value0, value1, pointer)').body
    if [normalized(x) for x in words]!=[normalized(x) for x in expected]:
        raise ValueError('changed diagnostic disabled source')
    return SOURCE


SOURCE='''"""The actual weak-clear diagnostic tag read and disabled fast return.

The selected source executes load_i32(target,8) before calling the
actual diagnostic entry. That entry reads the relaxed fast-state global
and returns without writes when it is zero. The enabled branch is not
projected. The admitted source tag word and current fast state are
physical reads, not an arbitrary diagnostic memory frame.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,nonneg
from pcc.proof.prelude import Unit,Tt
from pcc.proof.memory import World,Memory,Ptr,Global,At,Link,Null,Out,Done,Fault,Unfinished,bind,load_number,load_ptr,store,is_null,is_tagged
from pcc.proof.gc_weak_candidate_query_source import weak_candidate_query


def diagnostic_fast_off(m:Memory,fast_state:Nat)->Out[Unit]:
    return bind(load_number(m,Global(fast_state),0),lambda image:lambda enabled:
        Done(image,Tt()) if enabled==nonneg(0) else Fault())


def weak_clear_diagnostic_off(m:Memory,target:Ptr,fast_state:Nat)->Out[Unit]:
    return bind(load_number(m,target,8),lambda image:lambda tag:diagnostic_fast_off(image,fast_state))


def late_row_diag_off(w:World,m:Memory,collecting:Nat,fast_state:Nat,wr:Ptr)->Out[Unit]:
    return bind(load_ptr(m,wr,16),lambda image:lambda target:
        Done(image,Tt()) if is_null(target) or is_tagged(target) else
        bind(weak_candidate_query(w,image,Global(collecting),target),lambda after:lambda hit:
            Done(after,Tt()) if hit==nonneg(0) else bind(store(after,wr,16,Link(Null())),lambda cleared:lambda _:
                weak_clear_diagnostic_off(cleared,target,fast_state))))


def late_walk_diag_off(fuel:Nat,w:World,m:Memory,collecting:Nat,fast_state:Nat,head:Ptr)->Out[Unit]:
    match fuel:
        case 0:return Unfinished()
        case _:
            return Done(m,Tt()) if is_null(head) else bind(late_row_diag_off(w,m,collecting,fast_state,head),lambda after:lambda _:
                bind(load_ptr(after,head,40),lambda image:lambda following:late_walk_diag_off(fuel-1,w,image,collecting,fast_state,following)))
'''


if __name__=='__main__':print(translate(),end='')
