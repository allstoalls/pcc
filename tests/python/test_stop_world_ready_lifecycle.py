"""Native: every way a peer readies a stop reaches the owner's ready condition.

The fixture holds 32 stops of the main thread over seven peers: parkers at a
safepoint, one peer entering a blocking call, one unregistering, and on odd
epochs one asking for a stop of its own. Each stop, nested once, must keep
every peer out until its outermost resume, and the owner must wait on the
ready condition. A lost readiness signal hangs the program; the timeout
reports it.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
def test_stop_world_ready_lifecycle(tmp_path, pcc_runtime_archive):
    from tests.owned_c_execution import compile_owned_c_with_runtime
    from tests.python.process_timeout import run_process_group_timeout

    source = ROOT / "tests/fixtures/native/gc_callback_ready_lifecycle.c"
    binary = tmp_path / "stop_world_ready_lifecycle"
    compile_owned_c_with_runtime(source, binary, runtime_archive=pcc_runtime_archive)
    for _ in range(3):
        result = run_process_group_timeout([str(binary)], timeout=60, env=dict(os.environ))
        assert (result.returncode, result.stdout, result.stderr) == (
            0, "STOP_WORLD_READY_OK\n", "",
        )
