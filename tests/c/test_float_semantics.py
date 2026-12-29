import os
import struct
import sys

import pytest

this_dir = os.path.dirname(os.path.abspath(__file__))
# tests/{c,python}/<file>.py -> repo root is two levels up. This used to
# rely on tests/conftest.py's global Path.resolve/dirname shim.
parent_dir = os.path.dirname(os.path.dirname(this_dir))
sys.path.insert(0, parent_dir)

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.c.parse.c_parser import CParser
from pcc.frontends.c.codegen.c_codegen import (
    CCodeGenerator,
    postprocess_ir_text,
)

from tests.owned_c_execution import compile_and_run_owned_c


def _generate_ir(source):
    processed = CEvaluator._system_cpp(source, base_dir=parent_dir)
    ast = CParser().parse(processed)
    cg = CCodeGenerator()
    cg.generate_code(ast)
    return postprocess_ir_text(str(cg.module))


def test_float_size_matches_native_abi():
    source = r"""
        int main() {
            return (sizeof(float) == 4 && sizeof(double) == 8) ? 0 : 1;
        }
    """

    r = compile_and_run_owned_c(source)
    assert r.returncode == 0, r.stderr


def test_nan_comparisons_follow_c_semantics():
    source = r"""
        int main() {
            double zero = 0.0;
            double nan = zero / zero;
            if (!(nan != nan))
                return 1;
            if (nan == nan)
                return 2;
            if (!nan)
                return 3;
            return 0;
        }
    """

    r = compile_and_run_owned_c(source)
    assert r.returncode == 0, r.stderr


def test_huge_val_macros_match_infinity():
    source = r"""
        #include <math.h>

        int main() {
            double inf = 1.0 / 0.0;
            float inf_f = 1.0f / 0.0f;
            if (!(HUGE_VAL == inf))
                return 1;
            if (!(HUGE_VALF == inf_f))
                return 2;
            return 0;
        }
    """

    r = compile_and_run_owned_c(source)
    assert r.returncode == 0, r.stderr


def test_float_arithmetic_emits_contract_flags():
    source = r"""
        double mix(double a, double b, double c) {
            return a * b + c;
        }
    """

    ir_text = _generate_ir(source)
    assert "fmul contract double" in ir_text
    assert "fadd contract double" in ir_text


def test_implicit_float_to_unsigned_local_uses_fptoui():
    source = r"""
        unsigned int convert(double x) {
            unsigned int y = x;
            return y;
        }
    """

    ir_text = _generate_ir(source)
    assert "fptoui double" in ir_text
    assert "fptosi double" not in ir_text


def test_implicit_float_to_unsigned_return_uses_fptoui():
    source = r"""
        unsigned int convert(double x) {
            return x;
        }
    """

    ir_text = _generate_ir(source)
    assert "fptoui double" in ir_text
    assert "fptosi double" not in ir_text


def test_implicit_float_to_unsigned_assignment_uses_fptoui():
    source = r"""
        unsigned int convert(double x) {
            unsigned int y;
            y = x;
            return y;
        }
    """

    ir_text = _generate_ir(source)
    assert "fptoui double" in ir_text
    assert "fptosi double" not in ir_text


def test_implicit_float_to_signed_return_still_uses_fptosi():
    source = r"""
        int convert(double x) {
            return x;
        }
    """

    ir_text = _generate_ir(source)
    assert "fptosi double" in ir_text
    assert "fptoui double" not in ir_text


@pytest.mark.parametrize("expression, folded", [
    # In range: toward zero.
    ("(int)3.99", "i32 3"), ("(int)-3.99", "i32 -3"), ("(unsigned)4294967295.5", "i32 4294967295"),
    ("(long long)1e18", "i64 1000000000000000000"),
    # Outside the type the value is undefined in C. GCC gives the nearest one.
    ("(int)2147483648.0f", "i32 2147483647"), ("(int)-1e30", "i32 -2147483648"), ("(int)(float)2147483647", "i32 2147483647"),
    ("(unsigned)-5.0", "i32 0"),
    # An integer constant is rounded once, to the type of the cast.
    ("(float)16777217", "float 0x4170000000000000"), ("(double)9007199254740993LL", "double 0x4340000000000000"),
    ("(float)4294967295u", "float 0x41F0000000000000"), ("-2.5", "double 0xC004000000000000"), ("-0.0", "double 0x8000000000000000"),
])
def test_a_constant_conversion_is_done_while_compiling(expression, folded):
    result = {"i32": "int", "i64": "long long"}.get(folded.split()[0], folded.split()[0])
    text = _generate_ir(f"{result} f(void) {{ return {expression}; }}")
    returned = next(line.strip() for line in text.splitlines() if line.strip().startswith("ret "))
    kind, number = returned.removeprefix("ret ").split()
    expected_kind, expected = folded.split()
    assert kind == expected_kind
    if kind.startswith("i"):
        assert (int(number) - int(expected)) % (1 << int(kind[1:])) == 0
    else:
        assert struct.pack(">d", _double(number)) == struct.pack(">d", _double(expected))


def _double(text):
    return struct.unpack(">d", bytes.fromhex(text[2:]))[0] if text.startswith("0x") else float(text)
