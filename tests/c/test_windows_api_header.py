"""The owned windows.h declares only what the PE linker can import."""
import re
from pathlib import Path

import pytest

from pcc.backend.pe_x86_64 import system_dll
from pcc.driver.cli_core import cli_main

ROOT = Path(__file__).resolve().parents[2]
LUA = ROOT / "projects" / "lua-5.5.0"
TARGET = "x86_64-pc-windows-msvc"


def test_every_declared_function_has_a_system_library():
    text = (ROOT / "utils" / "fake_libc_include" / "windows.h").read_text(encoding="utf-8")
    names = re.findall(r"^(?!typedef|#)[A-Za-z][\w *]*?(\w+)\(", text, re.M)
    assert len(names) > 25 and "FormatMessageA" in names
    for name in names:
        assert system_dll(name) == "KERNEL32.dll"


@pytest.mark.pcc_gate(unavailable=None if LUA.is_dir() else "projects/lua-5.5.0 is missing")
@pytest.mark.parametrize("name", ("loadlib.c", "lua.c"))
def test_lua_source_with_the_windows_api_compiles(name, tmp_path):
    output = tmp_path / "unit.ll"
    assert cli_main(["--target", TARGET, "--emit-llvm=" + str(output), str(LUA / name)]) == 0
    assert "@GetModuleFileNameA" in output.read_text() if name == "loadlib.c" else "@_isatty" in output.read_text()


def test_the_standard_streams_have_the_names_of_microsofts_library(tmp_path):
    source, output = tmp_path / "streams.c", tmp_path / "streams.ll"
    source.write_text("#include <stdio.h>\nint main(void) { return fputs(\"x\", stderr); }\n")
    assert cli_main(["--target", TARGET, "--emit-llvm=" + str(output), str(source)]) == 0
    text = output.read_text()
    assert "@__acrt_iob_func(i32" in text and "@stderr" not in text
