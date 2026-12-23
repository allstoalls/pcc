"""An integer above 2**63-1 keeps its value where an object is expected.

``int(text, 0)`` has the static type int, and the integer lane holds 64 bits.
An operand that is read as an object therefore keeps the parsed object: a call
argument, a branch of a conditional or of ``and``/``or``, a lambda body, an
operand of ``pow``. Going through the lane first raised OverflowError, and
before that gave 0.

Each shape runs the same source under CPython and expects the same output. The
loop checks that the kept object is released once per pass: too many releases
end in ``BAD_INCREF`` or a wrong length.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from pcc1_gate import repo_root

REPO = repo_root()

_OVER_I64 = "9223372036854775808"  # 2**63, one above the signed i64 maximum


def _compile_and_run(tmp_path, name: str, source: str) -> str:
    src = tmp_path / (name + ".py")
    src.write_text(source, encoding="utf-8")
    binary = tmp_path / name
    compile_proc = subprocess.run(
        [
            "uv", "run", "pcc",
            "--backend", "self",
            "--ir-scaffold=on",
            str(src), "-o", str(binary),
        ],
        cwd=str(REPO),
        check=False,
        text=True,
        capture_output=True,
        timeout=600,
    )
    assert compile_proc.returncode == 0, compile_proc.stdout + compile_proc.stderr
    run_proc = subprocess.run(
        [str(binary)],
        check=False,
        text=True,
        capture_output=True,
        timeout=120,
        env={"PCC_DEBUG_RUNTIME": "1", "PATH": "/usr/bin:/bin"},
    )
    assert run_proc.returncode == 0, run_proc.stderr
    assert "BAD_INCREF" not in run_proc.stderr, run_proc.stderr
    return run_proc.stdout


@pytest.mark.integration
def test_over_i64_int_survives_as_a_call_argument(tmp_path):
    out = _compile_and_run(
        tmp_path,
        "roundtrip",
        "def take(v) -> str:\n"
        "    return str(v)\n"
        "\n"
        'print(take(int("' + _OVER_I64 + '", 0)))\n',
    )
    assert out.strip() == _OVER_I64, out


@pytest.mark.integration
def test_recovered_object_is_retained_not_borrowed(tmp_path):
    """Returning the borrowed original would over-release under repetition."""
    out = _compile_and_run(
        tmp_path,
        "retain",
        "def take(v) -> str:\n"
        "    return str(v)\n"
        "\n"
        "i = 0\n"
        "total = 0\n"
        "while i < 20000:\n"
        '    total = total + len(take(int("' + _OVER_I64 + '", 0)))\n'
        "    i = i + 1\n"
        "print(total)\n",
    )
    assert out.strip() == str(len(_OVER_I64) * 20000), out


SHAPES = '''
BIG = "9223372036854775808"


def take(value) -> str:
    return repr(value)


def choose(flag, text):
    return int(text, 0) if flag else None


def fold(text):
    return {int(text, 0): -int(text, 0), "k": int(text, 0) or 5}


def main():
    print(take(int(BIG, 0)), take(int(BIG, 0) or 5), take(0 or int(BIG, 0)), take(int(BIG, 0) and 7))
    print(choose(True, BIG), choose(False, BIG), fold(BIG))
    print(pow(int(BIG, 0), 2), hash(int(BIG, 0)), int(BIG, 0).bit_length(), take(int(1e20)))
    shapes = [
        lambda: int(BIG, 0), lambda: -int(BIG, 0), lambda: take(int(BIG, 0)),
        lambda flag=True: int(BIG, 0) if flag else 0, lambda: int(BIG, 0) or 1,
        lambda: hash(int(BIG, 0)), lambda: int(1e20),
    ]
    print([shape() for shape in shapes])
    pair = lambda left, right: (left, right)
    print(pair(kept := 2 ** 70, "s"), kept, pair(small := 5, small + 1), small)


main()
'''


@pytest.mark.integration
def test_an_over_i64_int_keeps_its_value_in_every_object_position(tmp_path):
    reference = subprocess.run(
        [sys.executable, "-c", SHAPES], text=True, capture_output=True, timeout=60, check=True,
    )
    assert _compile_and_run(tmp_path, "shapes", SHAPES) == reference.stdout
