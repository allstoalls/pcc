"""A module variable that shares its name with a function-local class,
also when only a function binds it after ``global``."""

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

PROGRAM = Path(__file__).with_name("local_class_module_variable_program.py")


def test_local_class_symbols_avoid_module_variable_names():
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift

    source = PROGRAM.read_text(encoding="utf-8")
    module = type_infer.infer_module(parse_and_lift(source, str(PROGRAM), "program"))
    text = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
    symbols = set(re.findall(r"@\.class\.program\.(\w+)", text))
    assert symbols == {"Base", "Guarded_nest1", "Local", "Protocol_nest1", "Shared_nest1"}


@pytest.mark.integration
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "program.py"
    main.write_text(PROGRAM.read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    compile_python(str(main), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, "")
