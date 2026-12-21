"""Projection of unsigned C function definitions into the structured IR layer.

See the c-input case in docs/design/pcc-ir-optimization.md.
"""

import pytest

from pcc.frontends.c.parse import make_c_parser
from pcc.frontends.c.structured_projection import (
    ProjectionError,
    project_function,
    project_translation_unit_function,
)
from pcc.ir.structured.interpreter import execute
from pcc.ir.structured.model import Operation

DARWIN = "arm64-apple-darwin"
WINDOWS = "x86_64-pc-windows-msvc"
MASK32 = (1 << 32) - 1
MASK64 = (1 << 64) - 1


def _project(source, target=DARWIN, name="f"):
    return project_translation_unit_function(make_c_parser().parse(source, "projection.c"), name, target)


def test_unsigned_int_arithmetic_wraps_modulo_two_to_the_32():
    function = _project("unsigned f(unsigned x) { return (x + 1u) * x; }")
    assert function.operations == (
        Operation("arg", "i32"),
        Operation("const", "i32", value=1),
        Operation("add", "i32", (0, 1)),
        Operation("mul", "i32", (2, 0)),
    )
    assert function.result == 3
    assert execute(function, (MASK32,)) == 0


def test_operands_keep_source_order_and_parameters_are_shared():
    function = _project(
        "unsigned int f(const unsigned int x, unsigned y) { return x * x - (y - 7); }"
    )
    assert [op.opcode for op in function.operations] == ["arg", "arg", "mul", "const", "sub", "sub"]
    assert [op.operands for op in function.operations[2:]] == [(0, 0), (), (1, 3), (2, 4)]
    for x, y in ((3, 10), (MASK32, 5), (1 << 16, 0)):
        assert execute(function, (x, y)) == (x * x - (y - 7)) & MASK32


def test_lane_width_follows_the_target_c_layout():
    source = "unsigned long f(unsigned long x) { return x * 3u - 1; }"
    wide = _project(source, DARWIN)
    narrow = _project(source, WINDOWS)
    assert {op.dtype for op in wide.operations} == {"i64"}
    assert {op.dtype for op in narrow.operations} == {"i32"}
    assert execute(wide, (1 << 40,)) == ((1 << 40) * 3 - 1) & MASK64
    assert execute(narrow, (1 << 31,)) == ((1 << 31) * 3 - 1) & MASK32
    longest = _project("unsigned long long f(unsigned long long x) { return x + 5000000000; }")
    assert execute(longest, (MASK64,)) == 4999999999


def test_constants_join_the_lane_with_their_converted_value():
    function = _project("unsigned f(unsigned x) { return x + 0xffffffff + 010; }")
    assert [op.value for op in function.operations if op.opcode == "const"] == [MASK32, 8]
    assert execute(function, (2,)) == 9
    assert execute(_project("unsigned f(void) { return 7; }"), ()) == 7


@pytest.mark.parametrize(("source", "message"), [
    ("unsigned f(volatile unsigned *p) { return *p; }", "volatile"),
    ("unsigned f(volatile unsigned v) { return v; }", "volatile"),
    ("volatile unsigned f(unsigned v) { return v; }", "volatile"),
    ("unsigned f(unsigned *p) { return 1u; }", "PtrDecl"),
    ("int f(int x) { return x + 1; }", "signed overflow"),
    ("unsigned short f(unsigned short x) { return x + 1; }", "promotes"),
    ("_Bool f(_Bool x) { return x; }", "promotes"),
    ("double f(double x) { return x; }", "not an integer lane"),
    ("typedef unsigned u32; u32 f(u32 x) { return x; }", "typedef"),
    ("unsigned f(unsigned x, unsigned long y) { return x; }", "not the result type"),
    ("unsigned f(unsigned x) { return x + 5000000000; }", "outranks"),
    ("unsigned f(unsigned x) { return x + 1L; }", "outranks"),
    ("unsigned long f(unsigned long x) { return x + (4294967295u + 1u); }", "between constants"),
    ("unsigned f(unsigned x) { return x + 08; }", "integer constant 08"),
    ("unsigned f(unsigned x) { return 'a' + x; }", "char constant"),
    ("unsigned f(unsigned x) { return x / 2u; }", "operator '/'"),
    ("unsigned f(unsigned x) { return x << 1; }", "operator '<<'"),
    ("unsigned f(unsigned x) { return -x; }", "UnaryOp"),
    ("unsigned f(unsigned x) { return (unsigned)x; }", "Cast"),
    ("unsigned g(unsigned); unsigned f(unsigned x) { return g(x); }", "FuncCall"),
    ("unsigned f(unsigned x) { return x ? x : 1u; }", "TernaryOp"),
    ("unsigned k; unsigned f(unsigned x) { return x + k; }", "not a parameter"),
    ("static unsigned f(unsigned x) { return x; }", "storage class"),
    ("inline unsigned f(unsigned x) { return x; }", "function specifier"),
    ("__attribute__((noinline)) unsigned f(unsigned x) { return x; }", "attribute"),
    ("unsigned f(register unsigned x) { return x; }", "storage class"),
    ("unsigned f() { return 1u; }", "no prototype"),
    ("unsigned f(unsigned x, ...) { return x; }", "variadic"),
    ("unsigned f(x) unsigned x; { return x; }", "old-style"),
    ("unsigned f(unsigned x, unsigned x) { return x; }", "duplicate parameter"),
    ("unsigned f(unsigned x) { x = x + 1u; return x; }", "single return"),
    ("unsigned f(unsigned x) { }", "single return"),
    ("unsigned f(unsigned x) { return x; } unsigned f(unsigned x) { return x; }", "found 2"),
    ("unsigned g(unsigned x) { return x; }", "found 0"),
])
def test_functions_outside_the_unsigned_subset_are_refused(source, message):
    with pytest.raises(ProjectionError, match=message) as error:
        _project(source)
    assert isinstance(error.value, ValueError)


def test_diagnostics_name_the_source_location():
    with pytest.raises(ProjectionError, match=r"projection\.c:2: operator '/'"):
        _project("unsigned f(unsigned x)\n{ return x / 2u; }")
    with pytest.raises(ProjectionError, match="function definition"):
        project_function("unsigned f(unsigned x) { return x; }")
