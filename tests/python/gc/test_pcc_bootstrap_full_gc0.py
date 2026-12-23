"""Full pcc1 -> pcc2 -> pcc3 bootstrap gate for GC backend 0."""

from __future__ import annotations

import pytest

from tests.python.test_pcc_bootstrap_full import (
    _bootstrap_out_dir,
    bootstrap_gc_parallel_slots,
    run_full_three_stage_bootstrap_self_gc,
    shared_stage1_pcc1,
)

pytestmark = pytest.mark.integration


def test_full_three_stage_bootstrap_self_gc0(request, tmp_path) -> None:
    from tests.python.test_bootstrap_gate_baseline import _is_macos_arm64
    from tests.python.test_self_host_oracle_diff import _stage_filename, check_successor_compiler
    if not _is_macos_arm64():
        from pathlib import Path
        from scripts.bootstrap_platform import run_from_shared
        from scripts.ci_bootstrap_partition import INTEGRATION_SECONDS
        root = Path(__file__).resolve().parents[3]
        # Stage2 and Stage3 share one limit. A shorter deadline for each stage
        # would stop Stage2 while the shared limit still has time left.
        directory = root / "build" / "platform-bootstrap" / "gc0"
        receipt = run_from_shared("0", directory,
                                  timeout=INTEGRATION_SECONDS,
                                  run_id=request.getfixturevalue("testrun_uid"))
        assert receipt["qualified"] and receipt["fixed_point"]
        # A pcc2 that equals the pcc1 that built it is the fixed point already.
        stages = [stage["stage"] for stage in receipt["stages"]]
        reached = receipt["stages"][1]["compiler_identity"]["identical"]
        assert stages == ([1, 2] if reached else [1, 2, 3])
        check_successor_compiler(directory / _stage_filename("pcc2"), tmp_path)
        return
    run_full_three_stage_bootstrap_self_gc(
        "0",
        request.getfixturevalue("shared_stage1_pcc1"),
        request.getfixturevalue("pcc_runtime_archive"),
        parallel_slots=request.getfixturevalue("bootstrap_gc_parallel_slots"),
    )
    check_successor_compiler(_bootstrap_out_dir("0") / "pcc2", tmp_path)
