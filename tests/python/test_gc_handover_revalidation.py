"""Compare real full-to-young handover with the checked current-view model."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof.handover import after_handover
from pcc.proof.reachability import Begin, Visit
from pcc.proof.vectors import FSucc, FZero, VCons, VNil, lookup
from scripts.bootstrap_parity import native_environment
from scripts.verify_nolibpython import check_native_linkage
from tests.python.process_timeout import run_process_group_timeout


@pytest.fixture(scope="module", params=["pcc0", "pcc1"])
def handover_probe(request, tmp_path_factory, threaded_pcc_runtime_archive):
    root = Path(__file__).resolve().parents[2]
    source = root / "tests/python/fixtures/gc_revalidate_handover.c"
    directory = tmp_path_factory.mktemp("gc_handover_" + request.param)
    binary = directory / ("probe.exe" if os.name == "nt" else "probe")
    archive = str(threaded_pcc_runtime_archive)
    env = dict(os.environ, PCC_RUNTIME_ARCHIVE=archive, PCC_NO_AUTO_PCC1="1",
               PCC_THREADS="1", PCC_REFCOUNT_KIND="atomic")
    command = [sys.executable, "-m", "pcc"]
    if request.param == "pcc1":
        command = [str(request.getfixturevalue("native_pcc1_compiler"))]
        env = native_environment(env, directory)
    built = run_process_group_timeout([
        *command, "--backend", "self", "--no-cache",
        "--cpp-arg=-I" + str(root / "pcc/runtime/include"),
        "--cpp-arg=-I" + str(root / "utils/fake_libc_include"),
        "--link-arg=" + archive, str(source), "-o", str(binary),
    ], cwd=root, env=env, timeout=60)
    assert built.returncode == 0, built.stdout + built.stderr
    check_native_linkage(binary)
    return binary


def expected_handover(background, mode):
    a = FZero()
    b = FSucc(a)
    c = FSucc(b)
    d = FSucc(c)
    marks = VCons(False, VCons(False, VCons(False, VCons(False, VNil()))))
    trace = Visit(Visit(Begin(), a, b, True), b, c, True)
    total = 1 + int(mode == 1)  # self edge and any external owner
    live = after_handover(marks, a, trace, True, total, 1, False, mode == 2, False)
    bitmap = "".join("1" if lookup(live, i) else "0" for i in (a, b, c, d))
    assert bitmap == ("0000" if mode == 0 else "1110")
    return f"{background} {mode} {bitmap.count('0')} {bitmap} {bitmap.count('1')}\n"


@pytest.mark.integration
@pytest.mark.parametrize("background", [0, 1], ids=["serial", "concurrent"])
@pytest.mark.parametrize("mode", [0, 1, 2], ids=["unowned", "owned", "borrowed"])
def test_after_handover_current_roots_protect_current_paths(handover_probe, background, mode):
    expected = expected_handover(background, mode)
    run = subprocess.run([handover_probe, str(background), str(mode)],
                         capture_output=True, text=True, timeout=15)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected, "")
