"""int() and float() of decimal digits and spaces outside ASCII."""

import os
import subprocess
import sys

import pytest

PROGRAMS = {"numbers": r'''
texts = ["\u0663\u0664", "\uff11\uff12.\uff15", "\u00a03\u2003", "\u06633x", "\u00e9", "1_\u0662", "\U0001d7d7\U0001d7d9",
         "\uff11e\u0663", "-\u0663", "\u0663" * 30, "1\u0663" * 12, "\u00b2", "\u0663\u200b", "\u0966\u096f", "\u3000", "0x\uff11",
         "\u0669__1", "nan\u2003", "\u20031.5"]
for text in texts:
    for convert in (int, float, lambda value: int(value, 0), lambda value: int(value, 16)):
        try:
            print(convert(text))
        except ValueError as error:
            print(ascii(str(error)))
print(int("\u0663"), float("\u0663.\u0665"), int(bytes([51, 52])))
try:
    int("\u0663\u0664".encode())
except ValueError as error:
    print(error)
'''}


@pytest.mark.integration
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_program_matches_cpython(name, tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch):
    main = tmp_path / "program.py"
    main.write_text(PROGRAMS[name], encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], cwd=tmp_path,
                              capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    python_program_compiler(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout.splitlines() == expected.stdout.splitlines()
