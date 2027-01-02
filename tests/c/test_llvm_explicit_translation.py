import pytest

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.parse.c_parser import CParser
from pcc.frontends.c.passes import PassContext
from pcc.frontends.c.passes.llvm_explicit import (
    _walk,
    AlignmentFromAssumptionsPass,
    CHRPass,
    ConstMergePass,
    DivRemPairsPass,
    ExtraSimpleLoopUnswitchPass,
    FloatToIntPass,
    InjectTLIMappingsPass,
    LibcallsShrinkwrapPass,
    LowerConstantIntrinsicsPass,
    LoopDistributePass,
    MoveAutoInitPass,
    VectorCombinePass,
)


def _transformed_ast(code: str, pass_):
    ast = CParser().parse(code)
    ctx = PassContext()
    return pass_.run(ast, ctx) or ast


def _transformed_function(code: str, pass_):
    transformed = _transformed_ast(code, pass_)
    return next(ext for ext in transformed.ext if isinstance(ext, c_ast.FuncDef))


def test_lower_constant_intrinsics_folds_builtin_constant_p_true():
    func = _transformed_function(
        """
        int f(void) {
            return __builtin_constant_p(1 + 2);
        }
        """,
        LowerConstantIntrinsicsPass(),
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.Constant)
    assert ret.expr.value == "1"


def test_lower_constant_intrinsics_folds_builtin_constant_p_false():
    func = _transformed_function(
        """
        int f(int x) {
            return __builtin_constant_p(x);
        }
        """,
        LowerConstantIntrinsicsPass(),
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.Constant)
    assert ret.expr.value == "0"


def test_alignment_from_assumptions_lowers_builtin_to_pointer_expr():
    func = _transformed_function(
        """
        int *f(int *p) {
            return __builtin_assume_aligned(p, 16);
        }
        """,
        AlignmentFromAssumptionsPass(),
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.ID)
    assert ret.expr.name == "p"


def test_alignment_from_assumptions_keeps_call_when_alignment_arg_has_side_effect():
    func = _transformed_function(
        """
        unsigned long side_effect(void);
        int *f(int *p) {
            return __builtin_assume_aligned(p, side_effect());
        }
        """,
        AlignmentFromAssumptionsPass(),
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.FuncCall)
    assert isinstance(ret.expr.name, c_ast.ID)
    assert ret.expr.name.name == "__builtin_assume_aligned"


def test_float2int_folds_plain_constant_cast():
    func = _transformed_function(
        """
        int f(void) {
            return (int)3.75;
        }
        """,
        FloatToIntPass(),
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.Constant)
    assert ret.expr.value == "3"


def test_float2int_keeps_out_of_range_cast_intact():
    func = _transformed_function(
        """
        int f(void) {
            return (int)5000000000.0;
        }
        """,
        FloatToIntPass(),
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.Cast)


def test_loop_distribute_splits_independent_assignments_into_multiple_loops():
    ast = CParser().parse(
        """
        int main(void) {
            int sum = 0;
            int prod = 0;
            for (int i = 0; i < 3; ++i) {
                sum += i;
                prod += i + 1;
            }
            return sum + prod;
        }
        """
    )
    ctx = PassContext()

    transformed = LoopDistributePass().run(ast, ctx) or ast
    func = next(ext for ext in transformed.ext if isinstance(ext, c_ast.FuncDef))
    loops = [item for item in func.body.block_items or () if isinstance(item, c_ast.For)]

    assert len(loops) == 2
    for loop in loops:
        assert isinstance(loop.stmt, c_ast.Compound)
        assert len(loop.stmt.block_items or ()) == 1


def test_loop_distribute_keeps_dependent_statements_in_single_loop():
    ast = CParser().parse(
        """
        int main(void) {
            int sum = 0;
            int prod = 0;
            for (int i = 0; i < 3; ++i) {
                sum += i;
                prod += sum;
            }
            return sum + prod;
        }
        """
    )
    ctx = PassContext()

    transformed = LoopDistributePass().run(ast, ctx) or ast
    func = next(ext for ext in transformed.ext if isinstance(ext, c_ast.FuncDef))
    loops = [item for item in func.body.block_items or () if isinstance(item, c_ast.For)]

    assert len(loops) == 1


def test_extra_simple_loop_unswitch_rewrites_single_if_loop_body():
    ast = CParser().parse(
        """
        int main(void) {
            int flag = 1;
            int sum = 0;
            for (int i = 0; i < 3; ++i) {
                if (flag)
                    sum += i;
                else
                    sum += 1;
            }
            return sum;
        }
        """
    )
    ctx = PassContext()

    transformed = ExtraSimpleLoopUnswitchPass().run(ast, ctx) or ast
    func = next(ext for ext in transformed.ext if isinstance(ext, c_ast.FuncDef))
    outer_if = next(item for item in func.body.block_items or () if isinstance(item, c_ast.If))

    assert isinstance(outer_if.iftrue, c_ast.For)
    assert isinstance(outer_if.iffalse, c_ast.For)


def test_libcalls_shrinkwrap_drops_zero_length_memset_statement():
    func = _transformed_function(
        """
        void *memset(void *dst, int c, unsigned long n);
        int main(void) {
            char buf[4];
            memset(buf, 0, 0);
            return 0;
        }
        """,
        LibcallsShrinkwrapPass(),
    )

    calls = [
        item for item in func.body.block_items or ()
        if isinstance(item, c_ast.FuncCall)
    ]
    assert not calls


def test_libcalls_shrinkwrap_folds_zero_length_memcmp_to_zero():
    func = _transformed_function(
        """
        int memcmp(int *a, int *b, int n);
        int f(int *a, int *b) {
            return memcmp(a, b, 0);
        }
        """,
        LibcallsShrinkwrapPass(),
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.Constant)
    assert ret.expr.value == "0"


def test_move_auto_init_merges_adjacent_decl_and_store():
    func = _transformed_function(
        """
        int f(int v) {
            int x;
            x = v + 1;
            return x;
        }
        """,
        MoveAutoInitPass(),
    )

    decl = func.body.block_items[0]
    assert isinstance(decl, c_ast.Decl)
    assert isinstance(decl.init, c_ast.BinaryOp)
    assert isinstance(func.body.block_items[1], c_ast.Return)


def test_move_auto_init_keeps_static_local_assignment_separate():
    func = _transformed_function(
        """
        int f(void) {
            static int x;
            x = 1;
            return x;
        }
        """,
        MoveAutoInitPass(),
    )

    assert isinstance(func.body.block_items[0], c_ast.Decl)
    assert isinstance(func.body.block_items[1], c_ast.Assignment)


def test_move_auto_init_keeps_decl_store_separate_in_switch_case_block():
    func = _transformed_function(
        """
        int f(int x) {
            switch (x) {
                case 1: {
                    int shared;
                    shared = 7;
                case 2:
                    return shared;
                }
                default:
                    return 0;
            }
        }
        """,
        MoveAutoInitPass(),
    )

    switch = next(item for item in func.body.block_items or () if isinstance(item, c_ast.Switch))
    first_case = switch.stmt.block_items[0]
    assert isinstance(first_case, c_ast.Case)
    case_block = first_case.stmts[0]
    assert isinstance(case_block, c_ast.Compound)
    assert isinstance(case_block.block_items[0], c_ast.Decl)
    assert getattr(case_block.block_items[0], "init", None) is None
    assert isinstance(case_block.block_items[1], c_ast.Assignment)


def test_chr_factors_identical_trailing_return_out_of_if_else():
    func = _transformed_function(
        """
        int f(int c) {
            if (c) {
                c = c + 1;
                return c * 2;
            } else {
                c = c + 2;
                return c * 2;
            }
        }
        """,
        CHRPass(),
    )

    first = func.body.block_items[0]
    assert isinstance(first, c_ast.If)
    assert isinstance(func.body.block_items[1], c_ast.Return)


def test_chr_keeps_branch_with_break_untouched():
    func = _transformed_function(
        """
        int f(int c) {
            while (1) {
                if (c) {
                    break;
                    return 1;
                } else {
                    c = 3;
                    return 1;
                }
            }
            return 0;
        }
        """,
        CHRPass(),
    )

    loop = func.body.block_items[0]
    assert isinstance(loop, c_ast.While)
    inner_if = loop.stmt.block_items[0]
    assert isinstance(inner_if, c_ast.If)
    assert isinstance(inner_if.iftrue, c_ast.Compound)
    assert isinstance(inner_if.iftrue.block_items[-1], c_ast.Return)


def test_chr_keeps_common_tail_that_uses_branch_local_name_in_scope():
    func = _transformed_function(
        """
        int f(int c) {
            if (c) {
                int k = c + 1;
                return k;
            } else {
                int k = c + 2;
                return k;
            }
        }
        """,
        CHRPass(),
    )

    assert len(func.body.block_items or ()) == 1
    inner_if = func.body.block_items[0]
    assert isinstance(inner_if, c_ast.If)
    assert isinstance(inner_if.iftrue, c_ast.Compound)
    assert isinstance(inner_if.iffalse, c_ast.Compound)
    assert isinstance(inner_if.iftrue.block_items[-1], c_ast.Return)
    assert isinstance(inner_if.iffalse.block_items[-1], c_ast.Return)


def test_constmerge_rewrites_duplicate_static_const_scalar_uses():
    ast = _transformed_ast(
        """
        static const int alpha = 7;
        static const int beta = 7;
        int f(void) { return beta; }
        """,
        ConstMergePass(),
    )

    decls = [
        ext for ext in ast.ext
        if isinstance(ext, c_ast.Decl) and ext.name in {"alpha", "beta"}
    ]
    assert [decl.name for decl in decls] == ["alpha"]
    func = next(ext for ext in ast.ext if isinstance(ext, c_ast.FuncDef))
    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.ID)
    assert ret.expr.name == "alpha"


@pytest.mark.parametrize("use", (
    "({ int copy = beta; copy; })",
    "sizeof(int[beta]) == 28 ? beta : 0",
    "*(int[]){beta}",
    "_Generic(1, int: beta, default: 0)",
))
def test_constmerge_rewrites_uses_in_every_expression(use):
    ast = _transformed_ast(
        "static const int alpha = 7; static const int beta = 7; int f(void) { return " + use + "; }",
        ConstMergePass(),
    )
    names = {node.name for node in _walk(ast) if isinstance(node, c_ast.ID)}
    assert "alpha" in names and "beta" not in names


@pytest.mark.parametrize("other", (
    "struct S { int beta; }; int g(struct S *s) { return s->beta; }",
    "int g(void) { enum { beta = 5 }; return beta; }",
    "int g(int beta) { return beta; }",
))
def test_constmerge_keeps_a_name_that_means_something_else(other):
    ast = _transformed_ast(
        "static const int alpha = 7; static const int beta = 7; int f(void) { return beta; } " + other,
        ConstMergePass(),
    )
    assert {ext.name for ext in ast.ext if isinstance(ext, c_ast.Decl) and ext.init} == {"alpha", "beta"}


def test_constmerge_keeps_duplicate_when_address_is_taken():
    ast = _transformed_ast(
        """
        static const int alpha = 7;
        static const int beta = 7;
        static const int *ptr = &beta;
        int f(void) { return *ptr; }
        """,
        ConstMergePass(),
    )

    decls = [
        ext for ext in ast.ext
        if isinstance(ext, c_ast.Decl) and ext.name in {"alpha", "beta"}
    ]
    assert {decl.name for decl in decls} == {"alpha", "beta"}


def test_div_rem_pairs_rewrites_adjacent_remainder_to_use_quotient():
    func = _transformed_function(
        """
        int f(int a, int b) {
            int q = a / b;
            int r = a % b;
            return q + r;
        }
        """,
        DivRemPairsPass(),
    )

    q_decl = func.body.block_items[0]
    r_decl = func.body.block_items[1]
    assert isinstance(q_decl, c_ast.Decl)
    assert isinstance(r_decl, c_ast.Decl)
    assert isinstance(r_decl.init, c_ast.BinaryOp)
    assert r_decl.init.op == "-"
    assert isinstance(r_decl.init.right, c_ast.BinaryOp)
    assert r_decl.init.right.op == "*"
    assert isinstance(r_decl.init.right.left, c_ast.ID)
    assert r_decl.init.right.left.name == "q"


def test_div_rem_pairs_keeps_narrow_char_targets_unmodified():
    func = _transformed_function(
        """
        int f(char a, char b) {
            char q = a / b;
            char r = a % b;
            return q + r;
        }
        """,
        DivRemPairsPass(),
    )

    r_decl = func.body.block_items[1]
    assert isinstance(r_decl, c_ast.Decl)
    assert isinstance(r_decl.init, c_ast.BinaryOp)
    assert r_decl.init.op == "%"


def test_inject_tli_mappings_renames_builtin_strlen():
    func = _transformed_function(
        """
        int strlen(const char *);
        int f(void) {
            return __builtin_strlen("ok");
        }
        """,
        InjectTLIMappingsPass(),
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.FuncCall)
    assert isinstance(ret.expr.name, c_ast.ID)
    assert ret.expr.name.name == "strlen"


def test_inject_tli_mappings_lowers_builtin_bzero_to_memset():
    func = _transformed_function(
        """
        void *memset(void *, int, int);
        int f(char *p, int n) {
            __builtin_bzero(p, n);
            return 0;
        }
        """,
        InjectTLIMappingsPass(),
    )

    call = func.body.block_items[0]
    assert isinstance(call, c_ast.FuncCall)
    assert isinstance(call.name, c_ast.ID)
    assert call.name.name == "memset"
    args = list(call.args.exprs or ())
    assert len(args) == 3
    assert isinstance(args[1], c_ast.Constant)
    assert args[1].value == "0"


def test_inject_tli_mappings_truncates_builtin_memcpy_chk_args():
    func = _transformed_function(
        """
        void *memcpy(void *, const void *, int);
        int f(char *a, char *b) {
            __builtin___memcpy_chk(a, b, 4, 99);
            return 0;
        }
        """,
        InjectTLIMappingsPass(),
    )

    call = func.body.block_items[0]
    assert isinstance(call, c_ast.FuncCall)
    assert isinstance(call.name, c_ast.ID)
    assert call.name.name == "memcpy"
    assert len(call.args.exprs or ()) == 3


def test_inject_tli_mappings_keeps_builtin_chk_when_arglist_too_short():
    func = _transformed_function(
        """
        void *f(void *a, void *b) {
            return __builtin___memcpy_chk(a, b);
        }
        """,
        InjectTLIMappingsPass(),
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.FuncCall)
    assert isinstance(ret.expr.name, c_ast.ID)
    assert ret.expr.name.name == "__builtin___memcpy_chk"


def test_vector_combine_merges_nested_bitwise_and_constants():
    func = _transformed_function(
        """
        int f(int x) {
            return (x & 12) & 10;
        }
        """,
        VectorCombinePass(),
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.BinaryOp)
    assert ret.expr.op == "&"
    assert isinstance(ret.expr.left, c_ast.ID)
    assert ret.expr.left.name == "x"
    assert isinstance(ret.expr.right, c_ast.Constant)
    assert ret.expr.right.value == "8"


def test_vector_combine_keeps_nonconstant_nested_mask():
    func = _transformed_function(
        """
        int f(int x, int y) {
            return (x & y) & 10;
        }
        """,
        VectorCombinePass(),
    )

    ret = func.body.block_items[0]
    assert isinstance(ret, c_ast.Return)
    assert isinstance(ret.expr, c_ast.BinaryOp)
    assert isinstance(ret.expr.left, c_ast.BinaryOp)
    assert ret.expr.left.op == "&"
