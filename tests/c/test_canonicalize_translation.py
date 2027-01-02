import pytest

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.parse.c_parser import CParser
from pcc.frontends.c.passes import PassContext
from pcc.frontends.c.passes.canonicalize import CanonicalizerPass
from pcc.frontends.c.passes.lower_expect import LowerExpectPass
from tests.owned_c_execution import compile_and_run_owned_c


def _transformed_function(code: str):
    ast = CParser().parse(code)
    ctx = PassContext()
    transformed = LowerExpectPass().run(ast, ctx) or ast
    return next(ext for ext in transformed.ext if isinstance(ext, c_ast.FuncDef))


def test_lower_expect_lowers_builtin_expect_to_guarded_expr():
    func = _transformed_function(
        """
        int f(int x) {
            return __builtin_expect(x, 1);
        }
        """
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.ID)
    assert ret.expr.name == "x"


def test_lower_expect_lowers_builtin_expect_with_probability():
    func = _transformed_function(
        """
        int f(int x) {
            return __builtin_expect_with_probability(x, 1, 0.9);
        }
        """
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.ID)
    assert ret.expr.name == "x"


def test_lower_expect_keeps_builtin_expect_when_hint_operand_has_side_effects():
    func = _transformed_function(
        """
        int side_effect(void);
        int f(int x) {
            return __builtin_expect(x, side_effect());
        }
        """
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.FuncCall)
    assert isinstance(ret.expr.name, c_ast.ID)
    assert ret.expr.name.name == "__builtin_expect"


@pytest.mark.parametrize("code", [
    "long f(int x) { return __builtin_expect(x, 1) + 1; }",
    "int f(unsigned x) { return __builtin_expect(x, 1) < -1; }",
    "double f(unsigned long x) { return __builtin_expect(x, 1); }",
    "int f(double x) { if (__builtin_expect(x, 1)) return 2; return 3; }",
])
def test_lower_expect_keeps_the_conversion_to_long(code):
    func = _transformed_function(code)
    expr = func.body.block_items[0]
    expr = expr.cond if isinstance(expr, c_ast.If) else expr.expr
    expr = expr.left if isinstance(expr, c_ast.BinaryOp) else expr
    assert isinstance(expr, c_ast.Cast) and expr.to_type.type.type.names == ["long"]


def _canonical_return(code):
    ast = CanonicalizerPass().run(CParser().parse(code), PassContext())
    return next(ext for ext in ast.ext if isinstance(ext, c_ast.FuncDef)).body.block_items[-1].expr


@pytest.mark.parametrize("operand,parameter,result", [
    ("a + 0", "int a", "a"), ("0 + a", "unsigned long a", "a"), ("a - 0", "double a", "a"),
    ("a * 1", "float a", "a"), ("a | 0", "unsigned char a", "a"), ("a * 0", "int a", "0"),
    ("a & 0", "short a", "0"), ("a ^ a", "const int a", "0"), ("a % 1", "char a", "0"),
    ("1 << 30", "void", "1073741824"), ("2147483647 / 2", "void", "1073741823"), ("1 ? 2 : 3", "void", "2"),
])
def test_identities_apply_where_the_type_stays(operand, parameter, result):
    expr = _canonical_return(f"long f({parameter}) {{ return {operand}; }}")
    assert (expr.name if isinstance(expr, c_ast.ID) else expr.value) == result


@pytest.mark.parametrize("operand,parameter", [
    ("a + 0", "double a"), ("a * 0", "double a"), ("a * 0", "unsigned a"), ("a & 0", "long a"),
    ("a ^ a", "unsigned a"), ("a % 1", "unsigned long a"), ("1 << 31", "void"), ("2147483647 + 1", "void"),
    ("0 - 3000000000", "void"), ("1 ? 2 : 3u", "void"), ("1 ? 1.0f : 2.0", "void"), ("a[0] * 0", "double *a"),
])
def test_identities_that_would_change_the_type_or_value_wait_for_types(operand, parameter):
    assert isinstance(_canonical_return(f"long f({parameter}) {{ return {operand}; }}"), (c_ast.BinaryOp, c_ast.TernaryOp))


def test_simplified_programs_keep_their_results():
    run = compile_and_run_owned_c("""
#include <stdio.h>
struct s { unsigned u; double d; };
int zero_product(unsigned a) { return (a * 0) - 1 > 0; }
int zero_mask(unsigned long a) { return (a & 0) - 1 > 0; }
int self_xor(unsigned a) { return (a ^ a) - 1 > 0; }
int remainder_of_one(unsigned a) { return (a % 1) - 1 > 0; }
long top_bit(void) { return 1 << 31; }
double add_zero(double a) { return a + 0; }
double times_zero(double a) { return a * 0; }
double ones(double a) { return a + 1 + 1; }
int arms(int a) { return ((1 ? 0 : 1ul) - 1 > 0) + 10 * ((0 ? 1u : a) > 5) + 100 * ((1 ? a : 1.5) / 2 == -0.5); }
int members(struct s *p, unsigned *v) { return ((1 ? -1 : p->u) > 5) + 10 * ((0 ? p->d : 3) / 2 == 1.5) + 100 * ((1 ? -1 : v[1]) > 5); }
int expected(unsigned a) { return __builtin_expect(a, 1) - 6 > 0; }
int main(void) {
    struct s s = {1, 2};
    printf("%d %d %d %d %ld\\n", zero_product(5), zero_mask(5), self_xor(5), remainder_of_one(5), top_bit());
    printf("%a %a %a\\n", add_zero(-0.0), times_zero(-1), ones(0x1p53));
    printf("%d %d %d\\n", arms(-1), members(&s, &s.u), expected(5));
    return 0;
}
""")
    assert (run.returncode, run.stdout) == (0, "1 1 1 1 -2147483648\n0x0p+0 -0x0p+0 0x1p+53\n111 111 0\n"), run.stderr
