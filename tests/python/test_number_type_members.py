"""int, bool and float attributes and methods are members of their type objects.

CPython finds ``x.real`` and ``x.bit_length`` on the receiver's type
(Language Reference 6.3.1, attribute references; Library Reference
"Numeric Types -- int, float, complex", "Additional Methods on Integer
Types" and "Additional Methods on Float"). pcc's compiler serves some
of these calls when it knows the receiver's static type, but ``getattr(v,
name)``, an attribute read on a receiver of unknown static type, a bound
method, ``type(v).name(v)`` and a format field (``"{0.real}".format(v)``)
ask the type itself, and the int and float types had no members: they
raised AttributeError.

The runtime now installs them in the int and float type namespaces
(py_number_members, py_class.py_number_type_new): real, imag, numerator and
denominator as properties whose getter is a native function, and conjugate,
bit_length, bit_count, to_bytes, as_integer_ratio, is_integer and float.hex
as native functions carrying their CPython signatures. bool reaches int's
members through its base. The program reads every name on ints (tagged,
big, negative), bools and floats (zeros, subnormals, infinities, NaN)
through each access kind, and checks argument errors, receiver errors and
names a type does not have. Slot wrappers such as ``int.__add__`` report
argument counts as CPython's wrappers do ("expected 1 argument, got 0"),
``int.__repr__(True)`` is '1', and a direct ``True.bit_length(1)`` names
int, the defining type, where the bound ``getattr(True, "bit_length")``
names bool. The compiled program must print exactly what CPython prints.
"""

from __future__ import annotations

from pathlib import Path
import re

import pytest

from tests.python.test_text_type_members import _run_cpython, _run_pcc


PROGRAM = '''\
def show(label, fn):
    try:
        value = fn()
        print(label, type(value).__name__, repr(value))
    except Exception as e:
        print(label, type(e).__name__, e)


INT_NAMES = ("real", "imag", "numerator", "denominator", "conjugate", "bit_length",
             "bit_count", "as_integer_ratio", "is_integer", "to_bytes", "hex")
FLOAT_NAMES = ("real", "imag", "conjugate", "is_integer", "as_integer_ratio", "hex",
               "numerator", "bit_length")
DATA = ("real", "imag", "numerator", "denominator")


def read(o, name):
    value = getattr(o, name)
    if name in DATA:
        return value
    if name == "to_bytes":
        return value(2, "little", signed=True) if o < 0 else value(2, "big")
    return value()


def dyn_real(o):
    return o.real, o.imag


ints = (5, -7, 0, 255, 2 ** 100, -(2 ** 70), True, False)
for value in ints:
    for name in INT_NAMES:
        show(repr(value) + "." + name, lambda: read(value, name))
    show(repr(value) + " dyn", lambda: dyn_real(value))
    show(repr(value) + " type method", lambda: type(value).bit_length(value))
    show(repr(value) + " type has real", lambda: hasattr(type(value), "real"))
    show(repr(value) + " format", lambda: "{0.real}|{0.imag}|{0.numerator}/{0.denominator}".format(value))

floats = (2.5, -0.0, 0.0, 1.0, 0.1, -2.5, 1e300, 5e-324, 2.2250738585072014e-308,
          1.7976931348623157e308, float("inf"), float("-inf"), float("nan"), 3.0)
for value in floats:
    for name in FLOAT_NAMES:
        show(repr(value) + "." + name, lambda: read(value, name))
    show(repr(value) + " dyn", lambda: dyn_real(value))
    show(repr(value) + " type method", lambda: type(value).hex(value))
    show(repr(value) + " format", lambda: "{0.real}|{0.imag}".format(value))

bound = getattr(10, "bit_length")
show("bound", lambda: bound())
bound_float = (0.75).hex
show("bound float", lambda: bound_float())
show("to_bytes default", lambda: getattr(5, "to_bytes")())
show("to_bytes kw", lambda: getattr(1024, "to_bytes")(length=4, byteorder="little"))
show("to_bytes bool", lambda: getattr(True, "to_bytes")())
show("to_bytes overflow", lambda: getattr(1024, "to_bytes")(1))
show("noargs extra", lambda: getattr(5, "bit_length")(1))
show("noargs kw", lambda: getattr(5, "bit_count")(x=1))
show("noargs bool", lambda: getattr(True, "conjugate")(1, 2))
show("float noargs", lambda: getattr(2.5, "hex")(1))
show("float noargs kw", lambda: getattr(2.5, "is_integer")(x=1))
show("ratio extra", lambda: getattr(2.5, "as_integer_ratio")(1))
show("wrong receiver", lambda: type(5).bit_length(2.5))
show("wrong float receiver", lambda: type(2.5).hex(5))
show("int hex attr", lambda: getattr(5, "hex"))
show("float numerator", lambda: getattr(2.5, "numerator"))
show("missing", lambda: getattr(5, "nope"))
show("hasattr int", lambda: (hasattr(5, "real"), hasattr(5, "hex"), hasattr(2.5, "hex")))
show("unbound", lambda: type(2.5).is_integer(4.0))
show("format nested", lambda: "{0.real.imag}".format(7))
show("slot none", lambda: int.__add__(1))
show("slot extra", lambda: int.__add__(1, 2, 3))
show("unary extra", lambda: int.__neg__(1, 2))
show("pow none", lambda: int.__pow__(2))
show("pow extra", lambda: int.__pow__(2, 3, 5, 7))
show("float slot none", lambda: float.__add__(1.0))
show("bound slot none", lambda: (1).__add__())
show("bound unary extra", lambda: (1).__neg__(2))
show("slot no receiver", lambda: int.__add__())
show("round extra", lambda: int.__round__(1, 2, 3))
show("format none", lambda: int.__format__(1))
show("slot keyword", lambda: int.__add__(1, value=2))
show("bound slot keyword", lambda: (1).__add__(value=2))
show("trunc receiver", lambda: int.__trunc__("x"))
show("floor receiver", lambda: float.__floor__(1))
show("ceil extra", lambda: int.__ceil__(1, 2))
show("trunc extra", lambda: (1.5).__trunc__(2))
show("str slot none", lambda: str.__add__("a"))
show("str len extra", lambda: str.__len__("a", 1))
show("str hash extra", lambda: "a".__hash__(1))
show("str format none", lambda: "a".__format__())
show("str slot keyword", lambda: str.__add__("a", value="b"))
show("str len none", lambda: str.__len__())
show("str getnewargs extra", lambda: "a".__getnewargs__(1))
show("repr True", lambda: int.__repr__(True))
show("repr False", lambda: int.__repr__(False))
show("format True", lambda: int.__format__(True, ""))
show("text True", lambda: (str(True), repr(True), format(True), f"{True}", "%s %d %r" % (True, True, True)))
show("round True", lambda: (round(True), int.__round__(True), type(int.__round__(True)).__name__))
flag = True
show("bool direct", lambda: flag.bit_length(1))
show("bool literal", lambda: True.bit_length(1))
show("bool getattr", lambda: getattr(True, "bit_length")(1))
show("bool bit_count", lambda: True.bit_count(2))
show("bool conjugate", lambda: True.conjugate(1))
show("bool is_integer", lambda: False.is_integer(0))
show("bool to_bytes", lambda: True.to_bytes(1, "big", 3))
'''


@pytest.mark.pcc_gate(probe="self_backend")
def test_number_type_members_match_cpython(tmp_path: Path):
    source = tmp_path / "number_type_members.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = _run_cpython(source)
    assert "5.numerator int 5" in expected
    assert "True.real int 1" in expected
    assert "5e-324.hex str '0x0.0000000000001p-1022'" in expected
    assert "noargs bool TypeError bool.conjugate() takes no arguments (2 given)" in expected
    assert "wrong receiver TypeError descriptor 'bit_length' for 'int' objects doesn't apply to a 'float' object" in expected
    assert "slot none TypeError expected 1 argument, got 0" in expected
    assert "repr True str '1'" in expected
    assert "bool literal TypeError int.bit_length() takes no arguments (1 given)" in expected
    assert "bool getattr TypeError bool.bit_length() takes no arguments (1 given)" in expected
    assert _run_pcc(source, tmp_path) == expected


UNBOUND = '''\
def counts(value):
    return int.bit_length(value), int.bit_count(value)

def integral(value):
    return float.is_integer(value)

def literals():
    return int.bit_length(0), float.is_integer(1.25), int.bit_count(True)

def float_literals():
    return float.is_integer(0.0), float.is_integer(2.5), float.is_integer(9007199254740992.0)

def arithmetic(value):
    total = 0
    total += int.bit_count(value) + 2 * int.bit_length(value) - float.is_integer(4.0)
    return total

def difference(first, second):
    total = 0
    total += int.bit_count(first) - int.bit_length(second)
    return total

def wide_product(value):
    total = 0
    total += int.bit_count(value) * 1152921504606846976
    return total

def conditional_name(first, ready):
    if ready:
        second = 2
    total = 0
    total += int.bit_length(first) + int.bit_count(second)
    return total

class Number(int):
    def bit_count(self):
        return -1
    def bit_length(self):
        return -2

class Real(float):
    def is_integer(self):
        return "custom"

class Other:
    def bit_count(self, value):
        return "shadow int"
    def is_integer(self, value):
        return "shadow float"

def shadow(int, float):
    return int.bit_count(5), float.is_integer(1.25)

events = []
def once(value):
    events.append("read")
    return value

def measured(value):
    return int.bit_count(once(value))

def ordered(value):
    total = 0
    total += int.bit_count(value) + int.bit_length(once(2))
    return total

def binding(which):
    if which == 0:
        return int.bit_length()
    if which == 1:
        return int.bit_count(1, 2)
    if which == 2:
        return float.is_integer(self=1.0)
    if which == 3:
        return int.bit_count(*(31,))
    if which == 4:
        return measured(3.5)
    return integral(1)

print(literals())
print(float_literals())
for value in (False, True, 0, -255, -(2 ** 62), 2 ** 62 - 1, 2 ** 62, -(2 ** 62 + 1),
              -(2 ** 257 + 3), Number(-255)):
    a, b = counts(value)
    print(a, b, type(a) is int, type(b) is int)
    print("arithmetic", arithmetic(value), difference(7, value))
print("product", wide_product(255))
for first in (0.5, 2):
    try:
        conditional_name(first, False)
    except (TypeError, UnboundLocalError) as error:
        print("order", type(error).__name__)
try:
    ordered(1.5)
except TypeError:
    print("no side effects", events)
for value in (-0.0, 1.25, 2.0, float("inf"), float("nan"), Real(9.0)):
    answer = integral(value)
    print(answer, type(answer) is bool)
print(Number(7).bit_count(), Real(4.0).is_integer(), shadow(Other(), Other()))
print(measured(Number(7)), measured(7))
for which in range(6):
    try:
        print(binding(which))
    except TypeError as error:
        print(type(error).__name__, str(error))
print(events)
'''


@pytest.mark.parametrize("target, inline", [
    ("arm64-apple-darwin", True),
    ("aarch64-unknown-linux-gnu", True),
    ("x86_64-unknown-linux-gnu", False),
])
def test_numeric_descriptors_guard_exact_receivers_and_preserve_binding(tmp_path, target, inline):
    from pcc.frontends.python.pipeline import compile_python
    from tests.owned_ir_validation import verify_ir_text

    source = tmp_path / "queries.py"
    source.write_text(UNBOUND, encoding="utf-8")
    output = tmp_path / "queries.ll"
    compile_python(str(source), str(output), emit_llvm_only=True, backend="self", target_triple=target)
    text = output.read_text()
    verify_ir_text(text)

    def body(name):
        match = re.search(r"^define [^\n]*@user_queries_" + name + r"\(.*?^}", text, re.M | re.S)
        assert match is not None
        return match.group()

    for name, helpers in (("counts", ("py_int_bit_count", "py_int_bit_length")),
                          ("integral", ("py_float_is_integer",))):
        code = body(name)
        assert code.count("@py_obj_type_tag(") == len(helpers)
        assert code.count("@py_obj_call_vector_borrowed_roots(") == len(helpers)
        for helper in helpers:
            assert re.search(r"^numeric\.method\.native\.[^:]+:\n(?:  [^\n]*\n)*?  [^\n]*@" + helper + r"\(",
                             code, re.M)
        assert "@py_builtin_type_for_tag(" in code and "@py_obj_getattr(" in code
        assert "@py_cpy_" not in code
    literal = body("literals")
    for helper in ("py_int_bit_length", "py_int_bit_count", "py_float_is_integer"):
        assert ("@" + helper + "(" in literal) == (helper != "py_float_is_integer" or not inline)
        for generic in ("shadow", "binding"):
            assert "@" + helper + "(" not in body(generic)
    assert "@py_obj_type_tag(" not in literal and "@py_obj_getattr(" not in literal
    assert "@py_obj_call_" not in literal
    assert body("measured").count("@user_queries_once(") == 1
    counts = body("counts")
    assert counts.count("@llvm.ctpop.i64(") == int(inline)
    assert counts.count("@llvm.ctlz.i64(") == int(inline)
    if inline:
        assert re.search(r"@llvm\.ctlz\.i64\(i64 [^,]+, i1 0\)", counts)
        assert counts.count("label %query.tagged.") == 2
        assert counts.count("label %unlikely.numeric.method.boxed.") == 2
        assert "@py_True" in body("float_literals") and "@py_False" in body("float_literals")
        assert "@py_float_is_integer(" not in body("float_literals")
    else:
        assert body("float_literals").count("@py_float_is_integer(") == 3
    for name in ("wide_product", "conditional_name", "ordered"):
        assert "query.tree." not in body(name)
    for name, inputs in (("arithmetic", 1), ("difference", 2)):
        code = body(name)
        if not inline:
            assert "query.tree." not in code
            continue
        assert code.count("label %query.tree.slow.") == inputs
        assert code.count("label %query.tagged.") == inputs
        fast = re.findall(r"^query\.tagged\.[^:]+:\n((?:  [^\n]*\n)*)", code, re.M)
        assert len(fast) == inputs
        calls = re.findall(r"\bcall\b[^\n]*@([\w.]+)\(", "".join(fast))
        assert sorted(calls) == ["llvm.ctlz.i64", "llvm.ctpop.i64"]
        assert "@py_int_bit_length(" in code and "@py_int_bit_count(" in code


@pytest.mark.pcc_gate(probe="self_backend")
def test_numeric_descriptors_match_cpython(tmp_path):
    source = tmp_path / "queries.py"
    source.write_text(UNBOUND, encoding="utf-8")
    expected = _run_cpython(source)
    assert "(True, False, True)" in expected
    assert "63 1 True True" in expected and "62 62 True True" in expected
    assert "258 3 True True" in expected
    assert "arithmetic -1 3" in expected and "arithmetic 23 -5" in expected
    assert "product 9223372036854775808" in expected
    assert "order TypeError\norder UnboundLocalError\nno side effects []" in expected
    assert "-1 custom ('shadow int', 'shadow float')" in expected
    assert "descriptor 'is_integer' for 'float' objects doesn't apply to a 'int' object" in expected
    assert expected.endswith("['read', 'read', 'read']\n")
    assert _run_pcc(source, tmp_path) == expected
