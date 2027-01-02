import pytest

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.parse.c_parser import CParser
from pcc.frontends.c.passes import PassContext
from pcc.frontends.c.passes.propagation import ExpressionReassociationPass
from tests.owned_c_execution import compile_and_run_owned_c


def _reassociated_return_expr(code: str, *, opt_level=None):
    ast = CParser().parse(code)
    ctx = PassContext(opt_level=opt_level)
    transformed = ExpressionReassociationPass().run(ast, ctx) or ast
    func = next(ext for ext in transformed.ext if isinstance(ext, c_ast.FuncDef))
    return func.body.block_items[0].expr


def test_reassociate_flattens_add_tree_and_combines_constants():
    expr = _reassociated_return_expr("int f(int x){ return 4 + (x + 5); }")

    assert isinstance(expr, c_ast.BinaryOp)
    assert expr.op == "+"
    assert isinstance(expr.left, c_ast.ID)
    assert expr.left.name == "x"
    assert isinstance(expr.right, c_ast.Constant)
    assert expr.right.value == "9"


def test_reassociate_flattens_mul_tree_and_combines_constants():
    expr = _reassociated_return_expr("int f(int a){ return 2 * (a * 3); }")

    assert isinstance(expr, c_ast.BinaryOp)
    assert expr.op == "*"
    assert isinstance(expr.left, c_ast.ID)
    assert expr.left.name == "a"
    assert isinstance(expr.right, c_ast.Constant)
    assert expr.right.value == "6"


def test_reassociate_keeps_side_effecting_calls_in_place():
    expr = _reassociated_return_expr(
        "int side(void); int f(void){ return 4 + (side() + 5); }"
    )

    assert isinstance(expr, c_ast.BinaryOp)
    assert expr.op == "+"
    assert isinstance(expr.left, c_ast.Constant)
    assert expr.left.value == "4"
    assert isinstance(expr.right, c_ast.BinaryOp)
    assert isinstance(expr.right.left, c_ast.FuncCall)
    assert isinstance(expr.right.right, c_ast.Constant)
    assert expr.right.right.value == "5"


def test_reassociate_skips_o0_frontend_pipeline():
    expr = _reassociated_return_expr(
        "int f(int x){ return 4 + (x + 5); }",
        opt_level=0,
    )

    assert isinstance(expr, c_ast.BinaryOp)
    assert expr.op == "+"
    assert isinstance(expr.left, c_ast.Constant)
    assert expr.left.value == "4"
    assert isinstance(expr.right, c_ast.BinaryOp)
    assert isinstance(expr.right.left, c_ast.ID)
    assert expr.right.left.name == "x"
    assert isinstance(expr.right.right, c_ast.Constant)
    assert expr.right.right.value == "5"


@pytest.mark.parametrize("code", [
    "long f(unsigned a, long n) { return a + 1 + n; }",  # The first sum wraps.
    "unsigned long f(unsigned a, unsigned long n) { return a * 65536 * n; }",
    "double f(double a, double b) { return a + 1 + b; }",  # Each sum rounds.
    "float f(float a, float b) { return a * 3 * b; }",
    "double f(double a) { return a + 0; }",  # -0.0 + 0 is 0.0.
    "int f(int a) { return a + 2147483647 + 2; }",  # The new constant would be a long.
    "typedef float T; T f(T a, T b) { return a + 1 + b; }",
    "double x; int f(int a) { { int x = a; } return x + 1 + a; }",
    "int f(int a) { { float a = 1; } return a + 1 + a; }",
    "int f(volatile int *p, volatile int a) { return *p + 1 + a; }",
])
def test_reassociate_needs_one_integer_type(code):
    ast = CParser().parse(code)
    assert ExpressionReassociationPass().run(ast, PassContext()) is None


@pytest.mark.parametrize("code,constant", [
    ("unsigned f(unsigned a, unsigned b) { return a + 1 + b + 2; }", "3"),
    ("long f(const long *p, long a[3]) { return *p + 1 + *a + 2; }", "3"),
    ("size_t f(size_t a, size_t *b) { return a * 2 * *b * 3; }", "6"),
    ("int f(short a, unsigned char b, int c) { return a + 1 + (b + 2) + c; }", "3"),
])
def test_reassociate_sees_the_type_of_names_and_pointed_objects(code, constant):
    expr = _reassociated_return_expr("typedef unsigned long size_t; " + code)
    assert isinstance(expr.right, c_ast.Constant) and expr.right.value == constant


def test_reassociated_programs_keep_their_results():
    run = compile_and_run_owned_c("""
#include <stdio.h>
long wraps(unsigned a, long n) { return a + 1 + n; }
unsigned long product(unsigned a, unsigned long n) { return a * 65536 * n; }
float scaled(float a, double b) { return a * 3.0f * b; }
double rounded(double a, double b) { return a + 1 + b; }
int main(void) {
    printf("%ld %lu %a %a\\n", wraps(0xffffffffu, 3), product(65537, 5), scaled(1.1f, 1.3), rounded(1e16, 1.5));
    return 0;
}
""")
    assert (run.returncode, run.stdout) == (0, "3 327680 0x1.128f5ep+2 0x1.1c37937e08001p+53\n"), run.stderr
