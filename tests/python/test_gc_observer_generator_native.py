"""Generator collection seen by gc callbacks matches CPython."""
import os
from pathlib import Path
import sys

import pytest

from tests.owned_runtime_c_fixture import admitted_runtime
from tests.python.process_timeout import run_process_group_timeout

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "tests/fixtures/native/constructor"
pytestmark = pytest.mark.xdist_group("gc-observer-generator-native")


@pytest.fixture(scope="module")
def observer_program(tmp_path_factory):
    from pcc.frontends.python.pipeline import compile_python

    runtime = admitted_runtime()
    binary = tmp_path_factory.mktemp("generator-observer-guard") / "gc_observer_generator_oracle"
    compile_python(
        str(SOURCES / "gc_observer_generator_oracle.py"), str(binary), backend="self",
        ir_scaffold_mode="on", runtime_archive=str(runtime),
    )
    return binary


@pytest.mark.integration
def test_generator_observer_matches_cpython(observer_program):
    oracle = run_process_group_timeout(
        [sys.executable, str(SOURCES / "gc_observer_generator_oracle.py")], timeout=15,
    )
    result = run_process_group_timeout(
        [str(observer_program)], timeout=15, env=dict(
            os.environ, PCC_GC_DEBT_THRESHOLD="1099511627776",
        ),
    )
    assert oracle.returncode == 0 and not oracle.stderr
    assert (result.returncode, result.stdout, result.stderr) == (0, oracle.stdout, "")
