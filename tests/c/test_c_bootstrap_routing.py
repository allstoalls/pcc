"""C text emission under the direct Python bootstrap configuration."""

import os
import subprocess

import pytest

from pcc.driver.cli_core import cli_main
from scripts.verify_nolibpython import check_native_linkage


@pytest.fixture
def direct_c_source(tmp_path, monkeypatch):
    for flag in ("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "PCC_DIRECT_INDEXED_KERNEL_EMIT"):
        monkeypatch.setenv(flag, "1")
    for flag in ("PCC_DIRECT_INDEXED_KERNEL_VALIDATE", "PCC_TEXT_INDEXED_KERNEL_EMIT"):
        monkeypatch.delenv(flag, raising=False)
    source = tmp_path / "single.c"
    source.write_text("int main(void) { return 6 * 7; }\n", encoding="utf-8")
    return source


@pytest.mark.parametrize("target", [
    "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "x86_64-pc-windows-msvc",
])
def test_direct_python_flags_keep_c_terminators(tmp_path, direct_c_source, target):
    args = ["--backend", "self", "--no-cache", "--target", target, str(direct_c_source)]
    text = tmp_path / "single.ll"
    assert cli_main([*args, "--emit-llvm=" + str(text)]) == 0
    assert "ret i32 42" in text.read_text(encoding="utf-8")
    obj = tmp_path / "single.o"
    assert cli_main([*args, "--emit-obj=" + str(obj)]) == 0
    assert obj.read_bytes().startswith(b"\x64\x86" if "windows" in target else b"\x7fELF")


@pytest.mark.integration
def test_direct_python_flags_keep_native_c_entry(tmp_path, direct_c_source):
    output = tmp_path / ("single.exe" if os.name == "nt" else "single")
    assert cli_main(["--backend", "self", "--no-cache", str(direct_c_source), "-o", str(output)]) == 0
    check_native_linkage(output)
    run = subprocess.run([str(output)], capture_output=True, timeout=15)
    assert (run.returncode, run.stdout, run.stderr) == (42, b"", b"")
