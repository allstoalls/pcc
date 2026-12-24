"""An int of any size from int(text) in an attribute, a test, ``and``/``or`` and float()."""

import os
import subprocess
import sys

import pytest

PROGRAMS = {"attributes": r'''
text = "123456789012345678901234567890"


class Fixed:
    n = 0

    def __init__(self, text):
        self.n += int(text)
        self.k = 5
        self.m = int(text) if text else 0
        self.a = self.b = int(text)

    def add(self, text):
        self.k += int(text)
        self.k *= int(text)
        self.n -= int(text)
        return self.k, self.n


class Open:
    pass


def store(target, text):
    target.n = int(text)
    target.n += int(text)
    target.n *= int(text)
    return target.n


fixed = Fixed(text)
print(fixed.n, fixed.m, fixed.a, fixed.b, fixed.add(text), store(Open(), text), store(fixed, text))
Fixed.n = int(text)
print(Fixed.n)
''', "tests": r'''
text = "123456789012345678901234567890"


class Holder:
    def __init__(self, text):
        self.first = text and int(text)
        self.second = int(text) or None


def tests(text, zero):
    if int(text):
        print("yes")
    if not int(zero):
        print("zero")
    while int(text):
        break
    print("y" if int(text) else "n", bool(int(text)), bool(int(zero)))
    print(text and int(text), int(text) or None, int(zero) or None, None or int(text), int(zero) and int(text))
    print(float(int(text)), float(int(zero)), float(int(text) * 3), float(2 ** 53 + 1))
    for size in (300, 400):
        try:
            print(float(int("1" * size)))
        except OverflowError as error:
            print(error)


tests(text, "0")
holder = Holder(text)
print(holder.first, holder.second)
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
