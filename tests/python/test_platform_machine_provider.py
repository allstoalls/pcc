"""CPython's platform module, compiled as an imported sibling."""

from __future__ import annotations

import os
import platform
import subprocess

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
    source.write_text(_PROGRAM, encoding="utf-8")
    executable = tmp_path / ("probe.exe" if os.name == "nt" else "probe")
    # Passing the module object into call_module keeps the call out of any
    # direct lowering of platform.machine().
    compile_python(str(source), str(executable), backend="self", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        platform.machine(), platform.machine(), f"{platform.machine()} {platform.machine()}",
        f"{platform.system()} {platform.release()} 3.15.3",
    ]
