"""Subclasses of int, float and complex inherit numeric behavior.

A class deriving from ``int`` or ``float`` makes instances that carry an
int or float value (Language Reference 3.2, the standard type hierarchy:
``numbers.Integral`` and ``numbers.Real``; Library Reference "Numeric
Types -- int, float, complex"; Data model 3.3.1 ``object.__new__`` for
immutable types and 3.3.8 emulating numeric types). CPython serves every
operation through the base type's slots, so ``I(5) + 1``, ``1 + I(5)``,
``"%d" % I(5)``, ``range(I(3))``, ``math.floor(F(2.5))`` and a typed
``def f(x: float)`` parameter all read the value, and ``int.__new__(cls,
v)``/``super().__new__(cls, v)`` build an instance of the subclass.

pcc gives such an instance the tuple-subclass layout: the builtin type
object stays in the MRO, and the exact int or float lives in the appended
payload slot (py_class.py_number_payload). The int and float type
namespaces hold the arithmetic, reflected, bitwise, comparison and
conversion dunders and ``__new__`` as native members
(py_number_members), the special-method lookup gives exact ints, bools and
floats their builtin class, and the unboxers (py_float_to_f64,
py_int_to_i64), %-formatting and ``range`` bounds read the payload. Two
payload bases in one class are CPython's instance lay-out conflict.
``int.from_bytes`` and ``float.fromhex`` are classmethods: a subclass gets
``cls(value)``, so its own ``__new__`` runs, and ``True.from_bytes`` binds
bool. The program exercises these shapes; the compiled program must print
exactly what CPython prints.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from tests.python.builtin_type_members import (
    NATIVE_COMPLEX_TYPE_MEMBERS,
    NATIVE_FLOAT_TYPE_MEMBERS,
    NATIVE_INT_TYPE_MEMBERS,
)
from tests.python.test_text_type_members import REPO_ROOT, _run_cpython, _run_pcc
from py_class_sources import joined_source_path


PROGRAM = '''\
import math


def show(label, fn):
    try:
        value = fn()
        print(label, type(value).__name__, repr(value))
    except Exception as e:
        print(label, type(e).__name__, e)


class I(int):
    pass


class J(int):
    def __repr__(self):
        return "J(" + str(int(self)) + ")"

    def double(self):
        return self * 2


class F(float):
    pass


class Money(int):
    def __add__(self, other):
        return Money(super().__add__(other))

    def __repr__(self):
        return "Money(" + int.__repr__(self) + ")"


class Pos(int):
    def __new__(cls, value):
        if value < 0:
            raise ValueError("negative")
        return super().__new__(cls, value)


class Celsius(float):
    def __new__(cls, degrees):
        return super().__new__(cls, degrees)

    def fahrenheit(self):
        return self * 9 / 5 + 32


class Idx:
    def __index__(self):
        return 3


class Twice(float):
    def __new__(cls, value):
        return super().__new__(cls, value * 2)


class Conversion:
    def __int__(self):
        return 71

    def __float__(self):
        return -2.25


class Allocator(int):
    def __new__(cls, value):
        events.append("first")
        return super().__new__(cls, value + 1)


def later(cls, value):
    events.append("later")
    return int.__new__(cls, value + 2)


def operand(value):
    events.append("operand")
    Allocator.__new__ = staticmethod(later)
    if value < 0:
        raise ValueError("operand failed")
    return value


class Derived(Allocator):
    def __new__(cls, value):
        return super().__new__(cls, operand(value))


def replacement(self, value):
    events.append(("replacement", type(self).__name__, value))


class Reading(int):
    def __new__(cls, value):
        events.append(("allocate", value))
        if value == 0:
            return value
        if value == 1:
            return int.__new__(Detailed, value)
        if value == 2:
            cls.__init__ = replacement
        if value < 0:
            raise ValueError("no reading")
        return super().__new__(cls, value)

    def __init__(self, value):
        events.append(("initial", value))


class Detailed(Reading):
    def __init__(self, value):
        events.append(("child", value))


class Wrong(float):
    def __new__(cls, value):
        return super().__new__(cls, value)

    def __init__(self, value):
        return value


def replace_allocator():
    events.append("operand")
    Reading.__new__ = staticmethod(later)
    return 5


def number_calls():
    for n in (0, 1, 3, 2, 4, -1):
        try:
            item = Reading(n)
            print("reading", type(item).__name__, int(item))
        except ValueError as exc:
            print("reading", str(exc))
    print("allocator events", events)
    events.clear()
    print("changed by argument", Reading(replace_allocator()), events)
    show("initializer result", lambda: Wrong(3))


class ConvertInt(int):
    def __new__(cls, value):
        return super().__new__(cls, value)


class RejectConversion:
    def __int__(self):
        events.append("int")
        raise ValueError("conversion failed")


def construct():
    whole = (1 << 155) + 3
    real = float("-0.0")
    print("exact inputs", int.__new__(int, whole) is whole, float.__new__(float, real) is real)
    left, right = Pos(whole), Pos(whole)
    print("independent", left is not right, left is not whole, left + 3, type(right).__name__)
    print("real", Celsius(real), type(Celsius(real)).__name__)
    print("convert", I(Conversion()), F(Conversion()), I(True), I("12", base=8))
    for number in (-6, -5, 0, 1024, 1025, (1 << 62) - 1, 1 << 62, -(1 << 63), whole, -whole):
        instance = I(number)
        first = int.__int__(instance)
        second = int.__int__(instance)
        print("integer identity", first, type(first) is int, first is number, first is second,
              int.__int__(number) is number, int.__index__(instance) is first)
    instance = F(real)
    first = float.__float__(instance)
    print("float identity", first, type(first) is float, first is real,
          first is float.__float__(instance), float.__float__(real) is real)


def half(x: float) -> float:
    return x / 2


def twice(n: int) -> int:
    return n * 2


def span(a, b):
    return list(range(a, b))


def layout_conflict():
    class Both(int, str):
        pass
    return Both


def float_tuple_conflict():
    class Both(float, tuple):
        pass
    return Both


class MyInt(int):
    def double(self):
        return self * 2



events = []
construct()
print("selected before arguments", Derived(4), Derived(4), events)
show("failed operand", lambda: Derived(-1))
print("conversions", ConvertInt(Conversion()), Celsius(Conversion()), ConvertInt(True))
show("failed conversion", lambda: ConvertInt(RejectConversion()))
print("single evaluation", events)
events.clear()
number_calls()
i = I(5)
f = F(1.5)
show("mro", lambda: [c.__name__ for c in I.__mro__])
show("isinstance", lambda: isinstance(i, int))
show("issubclass", lambda: issubclass(I, int))
show("type", lambda: type(i).__name__)
show("repr", lambda: repr(i))
show("str", lambda: str(i))
show("add", lambda: i + 1)
show("radd", lambda: 1 + i)
show("add type", lambda: type(i + 1).__name__)
show("mul", lambda: i * i)
show("neg", lambda: -i)
show("eq", lambda: i == 5)
show("hash", lambda: hash(i) == hash(5))
show("lt", lambda: i < 6)
show("bool", lambda: bool(I(0)))
show("int()", lambda: int(i))
show("index", lambda: [0, 1, 2, 3, 4, 5][i])
show("bit_length", lambda: i.bit_length())
show("real", lambda: i.real)
show("format", lambda: f"{i:03d}")
show("dict key", lambda: {5: "five"}[i])
show("range", lambda: list(range(I(3))))
show("big", lambda: I(2 ** 100) + 1)
show("default", lambda: I())
show("from str", lambda: I("12"))
show("custom repr", lambda: repr(J(3)))
show("method", lambda: J(3).double())
show("f mro", lambda: [c.__name__ for c in F.__mro__])
show("f isinstance", lambda: isinstance(f, float))
show("f repr", lambda: repr(f))
show("f add", lambda: f + 1)
show("f type add", lambda: type(f + 1).__name__)
show("f is_integer", lambda: f.is_integer())
show("f float()", lambda: float(f))
show("f round", lambda: round(f))
show("f format", lambda: f"{f:.2f}")
show("f eq", lambda: f == 1.5)
show("f default", lambda: F())
show("i+f", lambda: i + 1.5)
show("f+i", lambda: 1.5 + i)
show("F+I", lambda: f + i)
show("I+F", lambda: i + f)
show("I+I", lambda: i + I(2))
show("sub", lambda: 10 - i)
show("floordiv", lambda: I(7) // 2)
show("truediv", lambda: I(7) / 2)
show("mod", lambda: I(7) % 3)
show("rmod", lambda: 7 % I(3))
show("divmod", lambda: divmod(I(7), 2))
show("rpow", lambda: 2 ** I(3))
show("pow3", lambda: pow(I(2), 3, 5))
show("powneg", lambda: I(2) ** -1)
show("lshift", lambda: I(5) << 2)
show("rlshift", lambda: 1 << I(2))
show("and", lambda: I(6) & 3)
show("ror", lambda: 3 | I(4))
show("xor", lambda: I(6) ^ I(3))
show("pos", lambda: +i)
show("abs", lambda: abs(I(-4)))
show("invert", lambda: ~i)
show("lt float", lambda: i < 5.5)
show("gt float", lambda: 5.5 > i)
show("eq F", lambda: I(5) == F(5.0))
show("ne", lambda: i != 5)
show("lt str", lambda: i < "a")
show("sorted", lambda: sorted([I(3), I(1), 2]))
show("max", lambda: max(I(3), 2))
show("sum", lambda: sum([I(1), I(2)]))
show("in list", lambda: I(3) in [1, 2, 3])
show("set", lambda: len({I(1), 1, F(1.0)}))
show("dict", lambda: {I(1): "a"}[1])
show("hex", lambda: hex(I(255)))
show("bin", lambda: bin(I(5)))
show("chr", lambda: chr(I(65)))
show("str index", lambda: "abc"[I(1)])
show("slice", lambda: [1, 2, 3][I(1):])
show("float()", lambda: float(i))
show("int(f)", lambda: int(F(2.7)))
show("round f", lambda: round(F(2.675), 2))
show("round i", lambda: round(I(15), -1))
show("str f", lambda: str(f))
show("fstr", lambda: f"{f} {i}")
show("pct", lambda: "%d %s %r" % (i, i, i))
show("format", lambda: "{:>5}".format(i))
show("bool F0", lambda: bool(F(0.0)))
show("type sum", lambda: type(I(3) + I(4)).__name__)
show("attr", lambda: setattr(i, "tag", 1) or i.tag)
show("class", lambda: i.__class__.__name__)
show("money", lambda: Money(3) + 4)
show("money repr", lambda: repr(Money(3)))
show("pos", lambda: Pos(3))
show("pos neg", lambda: Pos(-1))
show("int.__add__", lambda: int.__add__(3, 4))
show("bound", lambda: (5).__add__(3))
show("int new", lambda: int.__new__(I, 7))
show("desc err", lambda: int.__add__(1.5, 2))
show("bad lit", lambda: I("x"))
show("many args", lambda: I(1, 2, 3))
show("base", lambda: I("ff", 16))
show("F str", lambda: F("2.5"))
show("I.real type", lambda: type(I(3).real).__name__)
show("conj", lambda: F(2.5).conjugate())
show("ratio", lambda: F(0.5).as_integer_ratio())
show("isinstance F", lambda: isinstance(F(1), float))
show("issubclass F", lambda: issubclass(F, float))
show("range2", lambda: list(range(I(2), I(5))))
show("pct x", lambda: "%x %o %X" % (I(255), I(8), I(255)))
show("pct c", lambda: "%c" % I(65))
show("pct f", lambda: "%.2f %d" % (f, f))
show("pct x F", lambda: "%x" % f)
show("seq mul", lambda: "ab" * I(3))
show("seq rmul", lambda: I(3) * "ab")
show("list mul", lambda: [0] * I(2))
show("eq float", lambda: I(3) == 3.0)
show("hash F", lambda: hash(F(1.5)) == hash(1.5))
show("abs F", lambda: abs(F(-1.5)))
show("round F", lambda: round(F(2.5)))
show("divmod F", lambda: divmod(F(7.5), 2))
show("floor", lambda: math.floor(F(2.5)))
show("sqrt", lambda: math.sqrt(I(16)))
show("trunc", lambda: math.trunc(F(-2.5)))
show("neg F", lambda: -F(2.5))
show("pow F", lambda: F(2.0) ** 2)
show("F lt I", lambda: F(2.5) < I(3))
show("int F", lambda: int(F(-2.5)))
show("float I", lambda: float(I(7)))
show("bool I", lambda: [x for x in (I(0), I(1)) if x])
show("min", lambda: min(F(2.5), 1))
show("str I", lambda: str(I(42)) + "!")
show("fmt F", lambda: format(F(3.14159), ".3f"))
show("fmt I", lambda: format(I(42), "x"))
show("join", lambda: ",".join(str(x) for x in [I(1), I(2)]))
show("range3", lambda: list(range(0, I(10), I(3))))
show("tuple idx", lambda: (1, 2, 3)[I(2)])
show("list set", lambda: [0, 0][I(1)])
show("index method", lambda: [5, 6, 7].index(6, I(0)))
show("getnewargs", lambda: I(5).__getnewargs__())
show("int.__repr__", lambda: int.__repr__(I(5)))
show("float.__repr__", lambda: float.__repr__(F(2.5)))
show("vars mixin", lambda: I(3).__index__())
show("subclass method", lambda: MyInt(6).double())
show("celsius", lambda: Celsius(100).fahrenheit())
show("celsius type", lambda: type(Celsius(1.5)).__name__)
show("half F", lambda: half(F(3.0)))
show("half I", lambda: half(I(3)))
show("twice I", lambda: twice(I(21)))
show("ceil", lambda: math.ceil(F(2.5)))
show("pow math", lambda: math.pow(F(2.0), I(3)))
show("fabs", lambda: math.fabs(F(-1.5)))
show("copysign", lambda: math.copysign(I(3), F(-0.0)))
show("range index", lambda: list(range(Idx())))
show("span", lambda: span(I(2), I(5)))
show("span index", lambda: span(1, Idx()))
show("int.__repr__", lambda: int.__repr__(7))
show("layout", lambda: layout_conflict())
show("float layout", lambda: float_tuple_conflict())
show("int new type", lambda: int.__new__(5))
show("int new subtype", lambda: int.__new__(str))
show("float new", lambda: float.__new__(F, "1.25"))
show("I from_bytes", lambda: I.from_bytes(b"\\x01\\x00", "big"))
show("I from_bytes kw", lambda: I.from_bytes(b"\\x01\\x00", byteorder="little", signed=True))
show("int from_bytes", lambda: int.from_bytes(b"\\xff", "big", signed=True))
show("from_bytes default", lambda: int.from_bytes(b"\\x00\\x10"))
show("from_bytes instance", lambda: (5).from_bytes(b"\\x02", "big"))
show("from_bytes order", lambda: int.from_bytes(b"\\x01", "middle"))
show("from_bytes getattr", lambda: getattr(int, "from_bytes")(b"\\x03", "little"))
show("from_bytes subclass getattr", lambda: getattr(I, "from_bytes")(b"\\x07", "big"))
show("bool from_bytes", lambda: bool.from_bytes(b"\\x01", "big"))
show("True from_bytes", lambda: True.from_bytes(b"\\x01", "big"))
show("from_bytes none", lambda: I.from_bytes())
show("from_bytes positional signed", lambda: I.from_bytes(b"\\x01", "big", True))
show("from_bytes keyword", lambda: I.from_bytes(b"\\x01", nope=1))
show("from_bytes bound", lambda: (I.from_bytes.__name__, I.from_bytes.__self__ is I))
show("F fromhex", lambda: F.fromhex("0x1.8p1"))
show("float fromhex", lambda: float.fromhex("-0x1p-2"))
show("fromhex instance", lambda: (1.5).fromhex("0x2p0"))
show("fromhex bad", lambda: float.fromhex("zz"))
show("fromhex type", lambda: float.fromhex(5))
show("fromhex inf", lambda: F.fromhex("inf"))
show("fromhex new", lambda: Twice.fromhex("0x1p0"))
show("fromhex getattr", lambda: getattr(float, "fromhex")("0x1p3"))
show("fromhex none", lambda: F.fromhex())
show("fromhex two", lambda: F.fromhex("1", "2"))
show("fromhex keyword", lambda: F.fromhex(string="1"))
show("from_number", lambda: float.from_number(3))
show("from_number bound", lambda: (1.5).from_number(2))
show("from_number subclass", lambda: F.from_number(2))
show("from_number text", lambda: float.from_number("1"))
show("from_number none", lambda: float.from_number())
show("from_number complex", lambda: complex.from_number(3))
for k in range(I(2)):
    print("loop", k)
'''


def _runtime_number_members():
    source = joined_source_path(REPO_ROOT / "pcc/runtime/py/py_class.py").read_text(encoding="utf-8")
    body = source.split("def _number_type_member_names(tag: int):", 1)[1].split("\ndef ", 1)[0]
    complex_names, float_names, int_names = re.findall(r"cstr\('([^']*)'\)", body)
    return set(int_names.split()), set(float_names.split()), set(complex_names.split())


def test_codegen_number_member_tables_match_the_runtime_namespaces():
    """``int.__add__(a, b)`` and ``(5).__add__(3)`` compile to the native
    type object only for members its namespace holds; ``__new__`` is lowered
    on its own, so the tables must agree apart from it."""
    int_names, float_names, complex_names = _runtime_number_members()
    assert int_names == NATIVE_INT_TYPE_MEMBERS | {"__new__"}
    assert float_names == NATIVE_FLOAT_TYPE_MEMBERS | {"__new__"}
    assert complex_names == NATIVE_COMPLEX_TYPE_MEMBERS | {"__new__"}


@pytest.mark.pcc_gate(probe="self_backend")
def test_int_and_float_subclasses_match_cpython(tmp_path: Path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "number_subclasses.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    assert "money Money Money(7)" in expected
    assert "pct x F TypeError format argument: %x requires an integer, not F" in expected
    assert "floor int 2" in expected
    assert "span list [2, 3, 4]" in expected
    assert "layout TypeError multiple bases have instance lay-out conflict" in expected
    assert "many args TypeError int() takes at most 2 arguments (3 given)" in expected
    assert "I from_bytes I 256" in expected
    assert "True from_bytes bool True" in expected
    assert "fromhex new Twice 2.0" in expected
    assert "('allocate', 1), ('child', 1)" in expected
    assert "('allocate', 2), ('replacement', 'Reading', 2)" in expected
    assert "changed by argument 7 ['operand', 'later', ('replacement', 'Reading', 5)]" in expected
    assert "initializer result TypeError __init__() should return None, not 'int'" in expected
    binary = tmp_path / "number_subclasses.exe"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], cwd=tmp_path, timeout=120, text=True, capture_output=True)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected, "")


# Data model 3.3.1 and 3.3.8, Library Reference "Numeric Types".
COMPLEX_PROGRAM = '''\
class Plain(complex):
    pass


class Scalar:
    def parts(self):
        return self.real, self.imag


class Sample(Scalar, complex):
    def __new__(cls, value=0):
        result = complex.__new__(cls, value)
        result.label = "sample"
        return result


class Child(Plain):
    def __new__(cls, x, y):
        return super().__new__(cls, x, y)


def main():
    print(Plain(), Plain(real=3, imag=4), Plain("1-2j"))
    z = Sample(3+4j)
    print(type(z).__name__, isinstance(z, complex), issubclass(Sample, Scalar), z.label, z.parts())
    print(Child(4, -1), z, repr(z), z.conjugate(), abs(z), bool(z), bool(Plain()))
    print(z + 1, 2 * z, z - Plain(1, 2), (2+1j) + z, z == 3+4j, hash(z) == hash(3+4j))
    print(type(+z).__name__, +z is +z, type(complex(z)).__name__, complex(z) is z)
    allocate = complex.__new__
    print(type(allocate(Sample, 2)).__name__, complex.__new__(complex, 2, 1), complex.__add__(z, 1))
    try:
        complex.__new__(float, 1)
    except TypeError:
        print("wrong owner")
    try:
        class Conflict(complex, float):
            pass
    except TypeError:
        print("layout conflict")


main()
'''


@pytest.mark.pcc_gate(probe="self_backend")
def test_complex_subclasses_match_cpython(tmp_path: Path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "complex_subclasses.py"
    source.write_text(COMPLEX_PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    assert "Sample True True sample (3.0, 4.0)" in expected
    assert "wrong owner" in expected and "layout conflict" in expected
    binary = tmp_path / "complex_subclasses.exe"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], cwd=tmp_path, timeout=30, text=True, capture_output=True)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected, "")


# int.__format__, float.__format__ and str.__format__ of an empty spec are
# str(self), so the subclass's own __str__ or __repr__ answers.
FORMAT_PROGRAM = '''\
class I(int):
    def __str__(self):
        return "I!"


class J(int):
    def __repr__(self):
        return "J!"


class Fl(float):
    def __str__(self):
        return "Fl!"


class S(str):
    def __str__(self):
        return "S!"


class Below(I):
    pass


class Plain(str):
    pass


for v in (I(3), J(4), Fl(1.5), S("a"), Below(5), Plain("t"), True, 7, 2.5, "x"):
    print(f"{v}", format(v), "{}".format(v), "%s" % v, str(v), f"{v!s}", v.__format__(""), f"{v:>4}")
print(int.__format__(I(3), ""), str.__format__(S("a"), ""), float.__format__(Fl(1.5), ""))
print(type(f"{Plain('t')}") is str, type(format(Plain("t"))) is str)
'''


@pytest.mark.pcc_gate(probe="self_backend")
def test_formatting_a_subclass_uses_its_own_str(tmp_path: Path):
    source = tmp_path / "subclass_format.py"
    source.write_text(FORMAT_PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    assert expected.startswith("I! I! I! I! I! I! I!    3\n")
    assert _run_pcc(source, tmp_path) == expected
