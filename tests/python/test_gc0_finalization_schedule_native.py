"""Owned native observations for the source-bound GC0 finalization schedule.

One collector-owned table acquisition, with the calling world's original
stop depth 0, 1 or 2. This does not certify externally held recursive table
views, concurrent collector admission or all finalizer/weakref callees.
"""
from pathlib import Path
import hashlib
import json
import os
import re

import pytest

from scripts.verify_nolibpython import check_native_linkage
from tests.owned_c_execution import compile_owned_c_with_runtime
from tests.owned_runtime_c_fixture import admitted_runtime
from tests.python.owned_regression_support import explicit_owned_runtime
from tests.python.process_timeout import run_process_group_timeout

SOURCE = Path(__file__).with_name("fixtures") / "gc0_finalization_schedule.c"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assert_schedule(stdout):
    lines = iter(stdout.splitlines())
    for depth in range(3):
        for mode in range(4):
            if mode & 1:
                assert next(lines) == (
                    f"callback mode={mode} event=1 world=0 table=0 epoch=-1 no_park=0"
                )
            if mode & 2:
                assert next(lines) == (
                    f"callback mode={mode} event=2 world=0 table=0 epoch=-1 no_park=0"
                )
            keep = int(mode == 3)
            returned = next(lines)
            match = re.fullmatch(
                rf"returned mode={mode} keep={keep} depth={depth} outer_table=0 "
                rf"removed={1-keep} before=(-?\d+) after=(-?\d+) table=0", returned,
            )
            assert match, returned
            before, after = map(int, match.groups())
            if depth == 0:
                assert before == after == -1
            elif mode == 0:
                assert before == after and before > 0
            else:
                assert 0 < before < after
    assert next(lines) == "FINALIZATION_SCHEDULE_NATIVE_OK"
    assert list(lines) == []


@pytest.mark.integration
def test_gc0_finalization_schedule_owned_native(tmp_path, explicit_owned_runtime):
    archive = admitted_runtime(explicit_owned_runtime)
    source = tmp_path / SOURCE.name
    source.write_bytes(SOURCE.read_bytes())
    binary = tmp_path / ("schedule-probe.exe" if os.name == "nt" else "schedule-probe")
    compile_owned_c_with_runtime(source, binary, runtime_archive=archive)
    libraries = check_native_linkage(binary)
    with binary.open("rb") as stream:
        elf = stream.read(4) == b"\x7fELF"
    if elf:
        assert libraries == [], libraries
    receipt = {
        "source_sha256": sha(source),
        "binary_sha256": sha(binary),
        "runtime_sha256": sha(archive),
        "runtime_manifest_sha256": sha(Path(str(archive) + ".provenance.json")),
        "linked_libraries": libraries,
        "backend": "self",
        "cases": [],
    }
    path = tmp_path / "finalization-schedule-receipt.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n")
    for probe in ("0", "2"):
        result = run_process_group_timeout(
            [str(binary)], timeout=10, env=dict(
                os.environ, PCC_GC_BACKEND="0",
                PCC_GC_REFCOUNT_PROVENANCE_PROBE=probe, PATH="",
                PCC_HOST_PYTHON="/nonexistent/host-python",
                PCC_HOST_PCC="/nonexistent/host-pcc",
                PCC_TEST_NO_NATIVE_PROVISIONING="1", PCC_NO_AUTO_PCC1="1",
            )
        )
        receipt["cases"].append({
            "provenance_probe": probe, "returncode": result.returncode,
            "stdout": result.stdout, "stderr": result.stderr,
        })
        path.write_text(json.dumps(receipt, indent=2) + "\n")
        assert (result.returncode, result.stderr) == (0, ""), receipt
        assert_schedule(result.stdout)
