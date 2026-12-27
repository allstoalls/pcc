"""``str % arguments`` prints and raises what CPython does.

Text, small ints, bools, None and floats are formatted without any owner of
the arguments, since that runs no code of the program. Every other value,
conversion and error takes the general formatter, which must give the same
text for the same request. The program prints a digest of all combinations of
flags, sizes, conversions and values, and every error in full.
"""

import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.integration

PROGRAM = r'''
import sys


def show(form, arguments):
    try:
        result = form % arguments
    except Exception as error:
        return type(error).__name__ + ": " + str(error)
    return type(result).__name__ + " " + ascii(result)


class Text(str):
    def __str__(self):
        return "own " + str.__str__(self)


class Number(int):
    def __str__(self):
        return "own"

    def __repr__(self):
        return "own repr"


class Real(float):
    pass


class Pair(tuple):
    pass


class Shown:
    def __str__(self):
        return "shown"

    def __repr__(self):
        return "<shown>"

    def __int__(self):
        return 5

    def __index__(self):
        return 6

    def __float__(self):
        return 7.5


class Fails:
    def __str__(self):
        raise ValueError("no text")

    def __repr__(self):
        return "<fails>"


class Keys(dict):
    def __missing__(self, key):
        return key * 2


values = [
    0, 1, -1, 7, -42, 255, 4096, 10**17, -(10**17), (1 << 61) - 1, -(1 << 61), 1 << 62, -(1 << 62), (1 << 63) - 1, -(1 << 63), 1 << 64, -(10**30),
    True, False, None, 0.0, -0.0, 1.5, -2.25, 1e300, 1e-300, 123456789.125, float("inf"), float("-inf"), float("nan"), 2.675, 1e22,
    "", "a", "abc", "été", "漢字かな", "\U0001f600x", "a\0b", "x" * 300, "é" * 200, b"bytes", [1, 2], {"k": 1}, (), (1,), Text("t"), Number(9), Real(1.25), Shown(), Fails(), 3j,
]
flags = ["", "-", "0", "+", " ", "#", "-0", "+0", " +", "#0", "-#"]
sizes = ["", "1", "5", "12", ".0", ".1", ".3", "8.2", "300", ".40"]
total = 0
for conversion in "srdiuxXofFeEgGca":
    lines = []
    for flag in flags:
        for size in sizes:
            for value in values:
                lines.append(show("%" + flag + size + conversion, (value,)))
    total += len(lines)
    seen = 0
    for line in lines:
        for ch in line:
            seen = (seen * 1000003 ^ ord(ch)) & 0xFFFFFFFFFFFF
    print(conversion, len(lines), seen)
print(total)
for value in values:
    for form in ("%s", "%d", "[%s]", "%s!", "%%%s%%", "%5s|%-5s|", "%ld", "%hd", "%Lx", "%s%s"):
        print(form, show(form, value), show(form, (value,)), show(form, (value, value)))
for form, arguments in (
        ("", ()), ("", 1), ("", (1,)), ("", {}), ("", []), ("abc", ()), ("abc", 5), ("abc", {"a": 1}), ("%", 1), ("%", ()), ("abc%", (1,)), ("%5", 1), ("%.", 1), ("%l", 1), ("%-", 1),
        ("%s", ()), ("%s %s", (1,)), ("%s", (1, 2)), ("%d", "x"), ("%d", None), ("%d", 1.9), ("%d", -1.9), ("%i", True), ("%x", 1.5), ("%x", "a"), ("%y", 1), ("%5%", 1), ("%5%", ()), ("%%", ()), ("%%", 1),
        ("%*d", (5, 42)), ("%-*d|", (5, 42)), ("%*d|", (-5, 42)), ("%.*f", (2, 1.23456)), ("%*.*f", (8, 3, 1.23456)), ("%*s", ("a", 1)), ("%1000d", 5), ("%1001d", 5), ("%.100f", 1.1), ("%.101f", 1.1),
        ("%.5d", 42), ("%.0d", 0), ("%8.5d|", -42), ("%08.5d|", 42), ("%#x", 255), ("%#X", 255), ("%#o", 8), ("%#x", 0), ("%c", 65), ("%c", "z"), ("%c", 0x1F600), ("%c", "zz"), ("%c", -1),
        ("%(a)s-%(b)d", {"a": 1, "b": 2}), ("%(a)s", Keys()), ("%(a", {"a": 1}), ("%(a)s", 5), ("%(a)s %s", {"a": 1}), ("%s", {"a": 1}), ("%s", [1]), ("%s %s", [1, 2]), ("%d%%", 50), ("%s\0%s", ("a", "b")),
        ("é%sé", "ü"), ("%s漢", 5), ("%5.1f%%", 99.55), ("%s", Pair((3,))), ("%s %s", Pair((3, 4))), ("%s", ((3,),)), ("%s", (Pair((3,)),)), ("%99999999999999999999d", 1), ("%.99999999999999999999f", 1.0),
        ("%d %s", (1, Fails())), ("%s %d", (Shown(), Shown())), ("%f", Shown()), ("%x", Shown()), ("%f", 10**400), ("%d", 10**400), ("%s", 10**50), ("%e", 0), ("%g", 100000), ("%g", 1e6), ("%g", True),
):
    print(repr(form), show(form, arguments))
for form in ("%'", "%\U0001f600", "%\x7f", "%\xa0", "é%q", "é%5%", "é%", "éé%(a", "é%(a)*d", "%_", "%1$d", "%\u0378", "%k", "%]", "é%s%*d", "%\0", "%(a)%", "%(a)5%", "ab%5%", "%-%", "%l%", "%9223372036854775808d", "é%99999999999999999999d",
             "%(a)99999999999999999999d", "é%.2147483648f", "é%(a)s %s", "é%s %(a)s", "%(a)s", "é%d", "é%s é%d", "é%*d", "%w", "%é", "%5é", "%\x01", "%(a)\x7f"):
    for arguments in (1, "x", (), (1, "x"), {"a": 1}):
        print(ascii(form), arguments, show(form, arguments))
for form in (b"%'", b"%\x01", b"%\x7f", b"%_", b"%k", b"\xc3\xa9%q", b"\xc3\xa9%", b"%5%", b"%99999999999999999999d", b"x%.99999999999999999999d", b"%\xe9", b"%d", b"%s", b"%5d|", b"%x"):
    for arguments in (1, b"x", (), (1, b"x")):
        print(form, arguments, show(form, arguments))
for form in ("%*d", "%.*f", "%*.*f", "%-*d", "a%*s"):
    for arguments in (5, "x", None, (5,), ("x",), (5, 6), ("x", 6), (2.5, 6), (5, "x", 6), [1], {"a": 1}, (5, 6, 7), (1 << 70, 1), (-(1 << 70), 1), (True, 1)):
        print(form, arguments, show(form, arguments))
whole = "whole text"
for form, same in (("%s", True), ("%5s", True), ("%.20s", True), ("%-3s", True), ("%.10s", True), ("%05s", True)):
    print(form, (form % whole) is whole, (form % (whole,)) is whole)
print(("%s" % Text("q")), type("%s" % Text("q")).__name__, type("%s!" % Text("q")).__name__, Text("%s-%d") % ("a", 3), type(Text("%d") % 3).__name__)
held = "counted %d" % 1
before = sys.getrefcount(held)
for _ in range(1000):
    ("%s" % held, "%s %s" % (held, held), "%d" % 5, "%5s" % (held,))
after = sys.getrefcount(held)
print(after - before)
print("%s and %r: %05d, %-6d|%+d|% d, %.3f %e %G %x %X" % ("text", 12, 42, 7, 3, 3, 2.0 / 3, 12345.678, 1e-10, 255, 255))
log = []
class Order:
    def __init__(self, name):
        self.name = name

    def __str__(self):
        log.append(self.name)
        return self.name


print("%d %s %s" % (1, Order("a"), Order("b")), log)
try:
    "%d %s %q" % (1, Order("c"), 2)
except ValueError as error:
    print(error, log)
'''


def test_percent_formatting_matches_cpython(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    program, binary = tmp_path / "percent.py", tmp_path / "percent.out"
    program.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(program)], capture_output=True, timeout=120)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(program), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, timeout=120, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines(), values
