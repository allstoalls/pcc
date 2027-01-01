"""Original runtime: ordinary, same-target, and C-address method cycles."""
import os
from pathlib import Path
import subprocess
import pytest


@pytest.mark.integration
def test_actual_bound_method_cycles(tmp_path, threaded_pcc_runtime_archive):
    from tests.owned_c_execution import compile_owned_c_with_runtime
    source = Path(__file__).resolve().parents[1] / "fixtures/native/gc_bound_method_cycle.c"
    output = tmp_path / "gc-bound-method-cycles"
    compile_owned_c_with_runtime(source, output, runtime_archive=threaded_pcc_runtime_archive)
    result = subprocess.run([output], env=dict(os.environ, PATH="/nonexistent"),
                            capture_output=True, text=True, timeout=90)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", ""), result
