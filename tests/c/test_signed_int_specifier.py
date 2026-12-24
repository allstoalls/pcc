"""A lone signed specifier is int, including physical C call ABI."""
import platform
import subprocess
import sys

import pytest

from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from tests.c.test_owned_atomic_scalar_regressions import TARGETS, _object, _forbid_process, _run_owned


SOURCE = r"""
_Static_assert(sizeof(signed) == sizeof(int), "signed has int storage");
int adjust(int);
signed adjust(signed n) { return n / 2 - 3; }
int main(void) {
    signed n = -78;
    if (adjust(n) != -42 || adjust(90) != 42) return 1;
    return 42;
}
"""


@pytest.mark.parametrize("target", TARGETS)
def test_signed_int_storage_and_call_abi(target, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", _forbid_process)
    ir = CEvaluator(target_triple=target, backend="self").compile_translation_units(
        [TranslationUnit("signed.c", "signed.c", SOURCE)], use_system_cpp=False,
        frontend_opt_level=0, use_compile_cache=False,
    )[0][1]
    assert "define i32 @adjust(i32 " in ir
    assert _object(SOURCE, target)


@pytest.mark.pcc_gate(probe=lambda: sys.platform == "linux" and platform.machine() == "x86_64")
def test_signed_int_native_call(tmp_path, monkeypatch):
    result = _run_owned(SOURCE, tmp_path, monkeypatch)
    assert (result.returncode, result.stdout, result.stderr) == (42, "", "")
