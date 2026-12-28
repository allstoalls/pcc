"""Check the fixed workload on the CPython arena with the clock disabled."""

from pathlib import Path
import runpy

import pytest

from benchmarks.python import compiler_arena as trial


ARENA = Path(__file__).resolve().parents[2] / "pcc/backend/self_backend_value_arena.py"


def test_arena_workload_keeps_the_real_source_and_checks_each_stride(tmp_path):
    program = trial.prepare(ARENA, tmp_path / "case")
    source = program.with_name("subject.py")
    assert source.read_bytes().startswith(ARENA.read_bytes() + b"\n")
    cases = runpy.run_path(str(source))["CASES"]
    assert list(cases) == trial.NAMES
    for name, (operation, expected) in cases.items():
        assert operation(64) == expected
        assert operation(256) == 4 * expected


def test_arena_pairs_require_a_real_change(tmp_path):
    with pytest.raises(ValueError, match="unchanged"):
        trial.compare(ARENA, ARENA, tmp_path, tmp_path, tmp_path, tmp_path / "trial")
