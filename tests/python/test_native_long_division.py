"""// and % of ints of any size, and int() of long texts in every base."""

import os
import subprocess
import sys

import pytest

PROGRAMS = {"division": r'''
state = 7


def rand(n):
    global state
    state = (state * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
    return (state >> 33) % n


EDGES = [0, 1, 2, 0x3FFFFFFF, 0x40000000, 0x7FFFFFFF, 0x80000000, 0x80000001, 0xFFFFFFFE, 0xFFFFFFFF]


def number(size):
    """An int of ``size`` 32-bit digits, many of them at a limit."""
    value = 0
    for _ in range(size):
        value = value << 32 | (EDGES[rand(10)] if rand(3) else rand(1 << 30) * 4 + rand(4))
    return value if rand(2) else -value


wrong = 0
for trial in range(3000):
    b = number(1 + rand(6))
    a = number(rand(10)) if rand(3) else b * number(1 + rand(4)) + [-1, 0, 1, b - 1][rand(4)]
    if b == 0:
        continue
    q, r = divmod(a, b)
    if (q, r) != (a // b, a % b) or a != q * b + r or not (0 <= r < b or b < r <= 0):
        wrong += 1
    if trial % 100 == 0:
        print(q, r)
print(wrong)
large = 3 ** 20000
for divisor in (7, -7, 10 ** 9, 2 ** 31 - 1, 2 ** 31, 2 ** 32 - 1, 2 ** 32, 10 ** 40, 3 ** 10000, -3 ** 19999, large, large + 1):
    print(hash(large // divisor), hash(large % divisor), hash(-large // divisor), hash(-large % divisor))
''', "texts": r'''
digits = "0123456789abcdefghijklmnopqrstuvwxyz"
for base in (2, 3, 7, 8, 10, 16, 35, 36):
    for size in (1, 11, 12, 17, 18, 19, 20, 36, 37, 63, 64, 65, 200, 1000):
        text = "".join([digits[(i * i + size) % base] for i in range(size)])
        print(base, size, hash(int(text, base)), hash(int("-" + text + " ", base)))
        try:
            int(text + digits[base:base + 1] + "?", base)
        except ValueError:
            pass
        else:
            print("accepted")
print(int("9" * 60), int("-" + "9" * 60), int("0" * 50 + "17"), int("1_000" * 7), int("f" * 40, 16))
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
