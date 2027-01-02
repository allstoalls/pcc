"""Lower __builtin_expect-style wrappers to plain expressions."""

from __future__ import annotations

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.passes.ast_utils import ASTTransformer, is_side_effect_free
from pcc.frontends.c.passes.base import ASTPass
from pcc.frontends.c.passes.context import PassContext
from pcc.frontends.c.passes.integer_types import IntegerTypes


# The integer types whose every value a long also holds.
_FITS_LONG = ("int", "unsigned int", "long")


class _LowerExpectTransformer(ASTTransformer):
    """Replace the builtins by their first operand, converted to long as their prototype says.

    The conversion is left out where only the value counts and the operand's type keeps it.
    """

    def __init__(self, ctx: PassContext):
        self.ctx = ctx
        self.changed = False
        self.types = IntegerTypes()
        self._lowered: set[int] = set()

    def _mark(self, action, node):
        self.changed = True
        coord = getattr(node, "coord", None)
        self.ctx.record("lower-expect", action, f"{coord}" if coord else "?")
        self.ctx.bump(f"lower_expect.{action}")

    def visit_FileAST(self, node):
        self.types.enter_unit(node)
        self._visit_children(node)
        return node

    def visit_FuncDef(self, node):
        self.types.enter_function(node)
        self._visit_children(node)
        self.types.enter_function(None)
        return node

    def visit_FuncCall(self, node):
        self._visit_children(node)
        if not isinstance(node.name, c_ast.ID) or node.args is None:
            return node
        arguments = list(node.args.exprs or [])
        count = {"__builtin_expect": 2, "__builtin_expect_with_probability": 3}.get(node.name.name)
        if len(arguments) != count or not all(is_side_effect_free(argument) for argument in arguments[1:]):
            return node
        self._mark("lowered", node)
        long_type = c_ast.TypeDecl(None, [], c_ast.IdentifierType(["long"]), None)
        converted = c_ast.Cast(c_ast.Typename(None, [], long_type), arguments[0], coord=node.coord)
        self._lowered.add(id(converted))
        return converted

    def _value_of(self, node):
        if id(node) in self._lowered and self.types.of(node.expr) in _FITS_LONG:
            return node.expr
        return node

    def visit_Return(self, node):
        self._visit_children(node)
        node.expr = self._value_of(node.expr)
        return node

    def _visit_condition(self, node):
        self._visit_children(node)
        node.cond = self._value_of(node.cond)
        return node

    def visit_If(self, node):
        return self._visit_condition(node)

    def visit_While(self, node):
        return self._visit_condition(node)

    def visit_DoWhile(self, node):
        return self._visit_condition(node)

    def visit_For(self, node):
        return self._visit_condition(node)

    def visit_TernaryOp(self, node):
        return self._visit_condition(node)

    def visit_UnaryOp(self, node):
        self._visit_children(node)
        if node.op == "!":
            node.expr = self._value_of(node.expr)
        return node

    def visit_BinaryOp(self, node):
        self._visit_children(node)
        if node.op in ("&&", "||"):
            node.left, node.right = self._value_of(node.left), self._value_of(node.right)
        return node


class LowerExpectPass(ASTPass):
    """Source-level lowering for lower-expect style builtins."""

    name = "lower-expect"

    def run(self, ast, ctx: PassContext):
        transformer = _LowerExpectTransformer(ctx)
        ast = transformer.visit(ast)
        return ast if transformer.changed else None
