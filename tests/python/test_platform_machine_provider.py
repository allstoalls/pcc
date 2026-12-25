"""CPython's platform module, compiled as an imported sibling."""

from __future__ import annotations

import locale
import os
import platform
from pathlib import Path
import subprocess
import sys

_PROGRAM = """\
import platform
from platform import machine as imported_machine


def call_module(provider):
    return provider.machine()


def call_function(function):
    return function()


print(call_module(platform))
print(call_function(imported_machine))
print(platform.uname().machine, platform.uname()[4])
print(platform.system(), platform.release(), platform.python_version())
"""


def test_native_compiled_sibling_machine(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "probe.py"
    program = _PROGRAM
    args = []
    windows_reference = None
    if os.name == "nt":
        # Exercise the actual shell and locale used by platform._syscmd_ver
        # in the same compiled machine-provider program, not a second
        # bootstrap or an unselected platform-only integration test.
        suffix = Path(__file__).resolve().parents[1] / "fixtures/native/windows_subprocess_shell_program.py"
        program += "\n" + suffix.read_text(encoding="utf-8")
        # The same Windows provider now reaches stock platform._win32_ver's
        # real registry fallback, so qualify read-only key/query/close semantics
        # in the existing selected native wheel gate.
        registry = suffix.with_name("windows_winreg_read_program.py")
        program += "\n" + registry.read_text(encoding="utf-8")
        workdir = tmp_path / "work"
        workdir.mkdir()
        input_file = tmp_path / "input.txt"
        input_file.write_bytes(b"data\r\n")
        # A real ACP-encoded, non-ASCII file also exercises locale text
        # decoding without relying on cmd.exe's current OEM console page.
        locale_file = tmp_path / "locale.txt"
        encoding = locale.getencoding()
        for sample in ("é", "Ж", "中", "あ", "한", "א", "ก", "€"):
            try:
                locale_file.write_bytes((sample + "\r\n").encode(encoding))
            except UnicodeEncodeError:
                continue
            break
        else:
            raise AssertionError("no non-ASCII ACP witness for " + encoding)
        args = [str(workdir), str(input_file), str(locale_file)]
    source.write_text(program, encoding="utf-8")
    if os.name == "nt":
        reference = subprocess.run([sys.executable, str(source)] + args,
                                   capture_output=True, text=True, timeout=30)
        assert reference.returncode == 0, reference.stdout + reference.stderr
        windows_reference = reference.stdout.splitlines()[4:]
        assert windows_reference[1] == platform.machine() and windows_reference[2] == "True"
        assert "'EOF\\n'" in windows_reference and "'DATA\\n'" in windows_reference
        assert "timeout 0.125" in windows_reference and "7 exit /b 7" in windows_reference
        assert repr("é\r\n") in windows_reference  # cp65001, real codec path
        assert repr(sample + "\n") in windows_reference  # real locale decoding
        assert any(line.startswith("registry-current-type ") for line in windows_reference)
        assert any(line.startswith("registry-edition ") for line in windows_reference)
        assert any(line.startswith("registry-missing 2 2 ") for line in windows_reference)
        assert "registry-ownership True" in windows_reference
    executable = tmp_path / ("probe.exe" if os.name == "nt" else "probe")
    # Passing the module object into call_module keeps the call out of any
    # direct lowering of platform.machine().
    compile_python(str(source), str(executable), backend="self", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(executable)] + args, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert lines[:4] == [
        platform.machine(), platform.machine(), f"{platform.machine()} {platform.machine()}",
        f"{platform.system()} {platform.release()} 3.15.3",
    ]
    if windows_reference is None:
        assert len(lines) == 4
    else:
        assert lines[4:] == windows_reference
