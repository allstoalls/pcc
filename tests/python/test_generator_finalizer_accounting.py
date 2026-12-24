"""Count actual generator finalization, not no-op dispatches.

The native program runs against a real archive on the one collector. The
host models of the tracing collectors' sweep were removed with those
collectors (item 2 (d)).
"""
import os
from pathlib import Path
import subprocess

import pytest


NATIVE_PROGRAM = '''import gc
import weakref
from pcc.extern import c_int64, c_obj, c_void, extern
count = extern("generator_finalizer_runs", (), c_int64)
dispatch = extern("generator_dispatch", (c_obj,), c_void)
finalize = extern("generator_finalize_direct", (c_obj,), c_void)
preserve = extern("generator_finalize_preserves_pending", (c_obj,), c_int64)
events = []
rescued = []
def values(label):
    try:
        yield 1
    finally:
        events.append(label)
def failing():
    try:
        yield 1
    finally:
        events.append("error")
        raise ValueError("cleanup error")
def callback(ref):
    events.append("weak")
def cyclic(box):
    try:
        yield 1
    finally:
        events.append("resurrect")
        rescued.append(box[0])
        gc.collect()
def make_cycle():
    box = []
    gen = cyclic(box)
    box.append(gen)
    next(gen)
    return weakref.ref(gen, callback)
class Finalizable:
    def __del__(self):
        events.append("instance")
def main():
    gc.disable()
    unstarted = values("unstarted")
    before = count()
    dispatch(unstarted)
    finalize(unstarted)
    assert count() == before
    assert events == []
    completed = values("completed")
    assert next(completed) == 1
    try:
        next(completed)
    except StopIteration:
        pass
    else:
        raise AssertionError("generator did not complete")
    before = count()
    dispatch(completed)
    finalize(completed)
    assert count() == before
    assert events == ["completed"]
    events.clear()
    suspended = values("suspended")
    next(suspended)
    ref = weakref.ref(suspended, callback)
    before = count()
    dispatch(suspended)
    assert count() - before == 1
    assert events == ["weak", "suspended"]
    assert ref() is None
    dispatch(suspended)
    finalize(suspended)
    assert count() - before == 1
    events.clear()
    pinned = values("pinned")
    next(pinned)
    before = count()
    assert preserve(pinned) == 1
    assert count() - before == 1
    assert events == ["pinned"]
    dispatch(pinned)
    finalize(pinned)
    assert count() - before == 1
    events.clear()
    bad = failing()
    next(bad)
    before = count()
    assert preserve(bad) == 1
    assert count() - before == 1
    assert events == ["error"]
    events.clear()
    before = count()
    resurrected_ref = make_cycle()
    for index in range(4):
        gc.collect()
    assert count() - before == 1
    assert resurrected_ref() is None
    assert events == ["weak", "resurrect"]
    assert len(rescued) == 1
    try:
        next(rescued[0])
    except StopIteration:
        pass
    else:
        raise AssertionError("resurrected generator was not closed")
    rescued.clear()
    for index in range(4):
        gc.collect()
    assert count() - before == 1
    instance = Finalizable()
    before = count()
    dispatch(instance)
    dispatch(instance)
    assert count() - before == 1
    assert events == ["weak", "resurrect", "instance"]
    print("GENERATOR_FINALIZER_ACCOUNTING_OK")
main()
'''


@pytest.fixture(scope='module')
def finalizer_accounting_binary(tmp_path_factory, pcc_runtime_archive):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.pipeline import compile_python
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from tests.python.test_owned_external_tls import _c_ir
    root = tmp_path_factory.mktemp('generator_finalizer_accounting')
    fixture = Path(__file__).with_name('fixtures') / 'gc_generator_finalizer_accounting.c'
    helper = root / 'counter.o'
    target = host_target_triple()
    helper.write_bytes(emit_owned_object(_c_ir(fixture.read_text(), target), target))
    source = root / 'accounting.py'
    source.write_text(NATIVE_PROGRAM)
    binary = root / 'accounting'
    compile_python(str(source), str(binary), backend='self',
                   runtime_archive=str(pcc_runtime_archive), object_inputs=(str(helper),))
    return binary


@pytest.mark.integration
@pytest.mark.xdist_group('generator_finalizer_accounting')
def test_generator_finalizer_accounting_native(finalizer_accounting_binary):
    result = subprocess.run(
        [str(finalizer_accounting_binary)], capture_output=True, text=True, timeout=30,
        env=dict(os.environ, PATH='/nonexistent'),
    )
    assert (result.returncode, result.stdout) == (0, 'GENERATOR_FINALIZER_ACCOUNTING_OK\n'), result
    # As in CPython, the error that the "failing" generator raises while it is
    # closed goes to sys.unraisablehook. No other generator reports one.
    lines = result.stderr.splitlines()
    assert lines[0].startswith('Exception ignored while closing generator <generator object failing at 0x'), result
    assert lines[-1] == 'ValueError: cleanup error', result
    assert result.stderr.count('Exception ignored') == 1, result
