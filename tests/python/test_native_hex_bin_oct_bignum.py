"""Base conversions through the self backend, from signed machine to large integers."""
from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

PROGRAM = textwrap.dedent("""
    class Index:
        def __index__(self):
            print("index")
            return -(1 << 63)

    class Integer(int):
        def __index__(self):
            raise AssertionError("built-in integer payload has priority")

    def sizes(value):
        return len(bin(value)), len(oct(value)), len(hex(value))

    def shadow(hex, value):
        return len(hex(value))

    def unbound(flag):
        if flag:
            number = 5
        return len(bin(number))

    def main() -> None:
        print(shadow(lambda n: "overridden", 15))
        try:
            unbound(False)
        except UnboundLocalError:
            print("unbound")
        try:
            sizes(2.5)
        except TypeError as error:
            print(error)
        for shift in range(64):
            power = 1 << shift
            print(sizes(power), sizes(-power), sizes(power - 1), sizes(1 - power))
        for value in (False, True, 0, -1, 7, 8, 15, 16, -16, -17, Integer(-256), Index(),
                      (1 << 62) - 1, 1 << 62, -(1 << 62), -(1 << 63) - 1,
                      -(1 << 63), -(1 << 63) + 1, (1 << 63) - 1, 1 << 63, -(1 << 255)):
            print(bin(value), oct(value), hex(value))
            print(sizes(value))
            for text in (bin(value), oct(value), hex(value), str(value) if isinstance(value, int) else "0"):
                print(text[0], text[-1], len(text), text.isascii(), len(text + "π"))
        print(hex(2 ** 64))
        print(bin(2 ** 64))
        print(oct(2 ** 64))
        print(hex(-(2 ** 64)))
        print(hex(10 ** 20))
        print(hex(2 ** 128 - 1))
        # regressions: small int hex/bin/oct unchanged
        print(hex(255))
        print(bin(5))
        print(oct(64))
        print(hex(-255))

    if __name__ == "__main__":
        main()
    """).lstrip()


@pytest.mark.parametrize("runtime_cc", [None], ids=["port"])
def test_hex_bin_oct_bignum_matches_cpython(tmp_path, monkeypatch, runtime_cc):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "hexbig.py"
    exe = tmp_path / "hexbig.out"
    src.write_text(PROGRAM, encoding="utf-8")
    compile_python(
        str(src), str(exe),
        ir_scaffold_mode="on", backend="self",
    )
    cpython = subprocess.run(
        [sys.executable, "-B", str(src)], capture_output=True, text=True, timeout=30, check=True,
    ).stdout
    result = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == cpython
