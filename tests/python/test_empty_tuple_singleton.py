"""The canonical empty tuple is an immutable GC/C-API object, not a heap cell."""
from pathlib import Path
import os
import subprocess
import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
def test_native_empty_tuple_identity_capi_tracking_and_four_carriers(tmp_path, threaded_pcc_runtime_archive):
    from tests.owned_c_execution import compile_owned_c_with_runtime
    source = ROOT / "tests/fixtures/native/empty_tuple_singleton.c"
    output = tmp_path / "empty_tuple_singleton"
    compile_owned_c_with_runtime(source, output, runtime_archive=threaded_pcc_runtime_archive)
    for debug in (None, "1"):
        env = dict(os.environ, PATH="/nonexistent", PCC_GC_REFCOUNT_PROVENANCE_PROBE="2")
        env.pop("PCC_DEBUG_RUNTIME", None)
        if debug is not None:
            env["PCC_DEBUG_RUNTIME"] = debug
        result = subprocess.run([str(output)], env=env, capture_output=True, text=True, timeout=60)
        assert (result.returncode, result.stdout, result.stderr) == (0, "EMPTY_TUPLE_CORRECTNESS_OK\n", ""), result
