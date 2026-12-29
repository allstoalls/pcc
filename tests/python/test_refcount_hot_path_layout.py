"""The common refcount entry must not inherit checked-path scratch frames."""
from pathlib import Path
import re

from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.owned_runtime_build import runtime_ir_passes
from pcc.ir.optimization.driver import optimize_ir


def test_hot_refcount_entries_keep_atomic_updates_outside_preparation_frames(tmp_path):
    root = Path(__file__).resolve().parents[2]
    output = tmp_path / 'py_obj.ll'
    compile_python(str(root / 'pcc/runtime/py/py_obj.py'), str(output),
                   emit_llvm_only=True, python_library=True)
    text = optimize_ir(output.read_text(), runtime_ir_passes(str(root / 'pcc/runtime')))
    def body(name):
        found = re.search(r'^define[^\n]*@' + re.escape(name) + r'\([^\n]*\n(.*?)^}', text, re.M | re.S)
        assert found is not None, name
        return found.group(1)
    # Only a terminal decref still prepares a record. An incref needs no
    # frame on either path since the one collector stopped preparing it.
    for name, cold_frame in (('py_incref', False), ('py_decref', True)):
        hot = body(name)
        cold_name = 'user_py_obj__' + name + '_checked_tail'
        assert '@' + cold_name + '(' in hot
        assert 'alloca ' not in hot
        assert ('alloca ' in body(cold_name)) is cold_frame
        assert 'pcc_gc_refcount_atomic' in hot
        assert 'pcc_diagnostics_runtime_log_fast_state' in hot
    # The only thread of a process counts in the entry, without an atomic
    # operation. The decrement for several threads is behind that, in a part
    # of the function that has no frame either. The other part frees a cell.
    entry = body('py_decref')
    assert '@pcc_counts_alone' in entry and 'cmpxchg ' not in entry
    parts = sorted(set(re.findall(r'@(py_decref\.slow\.\d+)\(', entry)))
    atomic = [part for part in parts if 'cmpxchg ' in body(part)]
    assert len(atomic) == 1, parts
    decrement = body(atomic[0])
    assert 'alloca ' not in decrement and 'release monotonic' in decrement
    assert '_decref_above_one_atomic' not in entry + decrement
