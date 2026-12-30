"""Lazy iterator state publication and owned snapshots in the actual runtime."""
from pathlib import Path
import subprocess
import pytest
from tests.owned_runtime_c_fixture import link_c_harness_bounded

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_iterator_state_waits_for_same_stripe(tmp_path,threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_iterator_state_stripe.c"
    binary=tmp_path/"iterator-state"
    result=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert result.returncode==0,result.stdout+result.stderr
    for _ in range(5):
        run=subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(
            42,"range writer premature=0; zip reader premature=0; values preserved across GC\n","")


@pytest.mark.integration
def test_iterator_state_small_and_heap_values(tmp_path,pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python
    source=tmp_path/"iterators.py"
    source.write_text("""import gc

a = list(range(3))
z = zip(a, [10, 11, 12], strict=True)
assert next(z) == (0, 10)
gc.collect()
assert [*z] == [(1, 11), (2, 12)]
e = enumerate(a, 4611686018427387903)
assert next(e) == (4611686018427387903, 0)
gc.collect()
assert next(e) == (4611686018427387904, 1)
assert list(e) == [(4611686018427387905, 2)]
r = reversed(a)
assert next(r) == 2
gc.collect()
assert list(r) == [1, 0]
assert list(range(4)) == [0, 1, 2, 3]
assert list(range(4611686018427387902, 4611686018427387906)) == [
    4611686018427387902, 4611686018427387903, 4611686018427387904, 4611686018427387905]
print("iterator state: ok")
""",encoding="utf-8")
    binary=tmp_path/"iterator-program"
    compile_python(str(source),str(binary),backend="self",runtime_archive=str(pcc_runtime_archive))
    run=subprocess.run([binary],capture_output=True,text=True,timeout=30)
    assert (run.returncode,run.stdout,run.stderr)==(0,"iterator state: ok\n","")
