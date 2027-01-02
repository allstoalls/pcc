"""Concrete source-level translations for a subset of LLVM loop passes."""

from __future__ import annotations

import copy

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.passes.ast_utils import ASTTransformer, collect_ids, contains_node_type, get_int_value, is_side_effect_free
from pcc.frontends.c.passes.base import ASTPass
from pcc.frontends.c.passes.context import PassContext
from pcc.frontends.c.passes.loop_facts import (
    UnitFacts,
    addressed_names,
    can_duplicate,
    cannot_trap,
    has_entry_point,
    induction_type,
    written_names,
)


def _coord(node) -> str:
    coord = getattr(node, "coord", None)
    return f"{coord}" if coord else "?"


def _loop_body_items(loop_node) -> list[c_ast.Node]:
    body = getattr(loop_node, "stmt", None)
    if isinstance(body, c_ast.Compound):
        return list(body.block_items or ())
    if body is None:
        return []
    return [body]


def _make_compound(items, coord=None):
    return c_ast.Compound(block_items=list(items), coord=coord)


def _make_empty_compound(coord=None):
    return c_ast.Compound(block_items=[], coord=coord)


def _local_iv_declaration(init):
    """The only declaration of a loop init clause, with its constant start value."""
    decls = list(init.decls or ()) if isinstance(init, c_ast.DeclList) else []
    if len(decls) != 1 or not isinstance(decls[0], c_ast.Decl) or not decls[0].name:
        return None
    start = get_int_value(decls[0].init)
    return None if start is None else (decls[0], start)


def _parse_step(next_expr, var_name) -> int | None:
    if isinstance(next_expr, c_ast.UnaryOp):
        if isinstance(next_expr.expr, c_ast.ID) and next_expr.expr.name == var_name:
            if next_expr.op in ("++", "p++"):
                return 1
            if next_expr.op in ("--", "p--"):
                return -1
    if isinstance(next_expr, c_ast.Assignment):
        if isinstance(next_expr.lvalue, c_ast.ID) and next_expr.lvalue.name == var_name:
            if next_expr.op == "+=":
                return get_int_value(next_expr.rvalue)
            if next_expr.op == "-=":
                value = get_int_value(next_expr.rvalue)
                return -value if value is not None else None
    return None


def _compute_trip_count(for_node) -> tuple[str, int, int, int] | None:
    """The name, start, step and exact number of iterations of a counted loop.

    The result is None unless the header alone decides the count: every value
    the counter takes has to fit its type, and no other code may write it.
    """
    parsed = _local_iv_declaration(for_node.init)
    if parsed is None:
        return None
    declaration, start = parsed
    var_name = declaration.name
    type_names = induction_type(declaration)
    if type_names is None:
        return None
    cond = getattr(for_node, "cond", None)
    if not isinstance(cond, c_ast.BinaryOp):
        return None
    if not isinstance(cond.left, c_ast.ID) or cond.left.name != var_name:
        return None
    bound = get_int_value(cond.right)
    if bound is None:
        return None
    step = _parse_step(getattr(for_node, "next", None), var_name)
    if step is None or step == 0:
        return None

    trip_count = None
    if cond.op == "<" and step > 0:
        trip_count = max(0, (bound - start + step - 1) // step)
    elif cond.op == "<=" and step > 0:
        trip_count = max(0, (bound - start + step) // step)
    elif cond.op == ">" and step < 0:
        trip_count = max(0, (start - bound - step - 1) // (-step))
    elif cond.op == ">=" and step < 0:
        trip_count = max(0, (start - bound - step) // (-step))
    if trip_count is None:
        return None
    final = start + trip_count * step
    largest = 0x7FFFFFFF if type_names == ["int"] else 127
    if max(start, bound, final) > largest:
        return None
    if final < 0 and (type_names != ["int"] or not _is_plain_int(cond.right)):
        return None  # an unsigned comparison never sees a negative counter
    body = getattr(for_node, "stmt", None)
    if var_name in written_names(body) or var_name in addressed_names(body):
        return None
    return var_name, start, step, trip_count


def _is_plain_int(constant) -> bool:
    return constant.value.isdigit() and int(constant.value) <= 0x7FFFFFFF


def _typed_constant(value: int, type_names, coord=None):
    """`value` with the declared type of the counter it replaces."""
    constant = c_ast.Constant("int", str(value), coord=coord)
    if type_names == ["int"]:
        return constant
    dtype = c_ast.TypeDecl(None, [], c_ast.IdentifierType(list(type_names), coord), coord)
    return c_ast.Cast(c_ast.Typename(None, [], dtype, coord), constant, coord)


def _has_disallowed_loop_control(node) -> bool:
    risky = (
        c_ast.Break,
        c_ast.Continue,
        c_ast.Goto,
        c_ast.Label,
        c_ast.Switch,
        c_ast.Case,
        c_ast.Default,
        c_ast.Return,
        c_ast.For,
        c_ast.While,
        c_ast.DoWhile,
    )
    return contains_node_type(node, risky) or not can_duplicate(node)


class _IVConstantReplacer(ASTTransformer):
    def __init__(self, iv_name: str, value: int, type_names):
        self.iv_name = iv_name
        self.value = value
        self.type_names = type_names

    def visit_ID(self, node):
        if node.name == self.iv_name:
            return _typed_constant(self.value, self.type_names, node.coord)
        return node

    def visit_StructRef(self, node):
        # A member name is not a use of the counter.
        node.name = self.visit(node.name)
        return node


class _LoopCompoundTransformer(ASTTransformer):
    pass_name = "llvm-loop"

    def __init__(self, ctx: PassContext):
        self.ctx = ctx
        self.changed = False
        self.facts = UnitFacts()

    def visit_FileAST(self, node):
        self.facts.enter_unit(node)
        self._visit_children(node)
        return node

    def visit_FuncDef(self, node):
        self.facts.enter_function(node)
        self._visit_children(node)
        self.facts.enter_function(None)
        return node

    def _mark(self, action, node, detail=""):
        self.changed = True
        self.ctx.record(self.pass_name, action, _coord(node), detail)
        self.ctx.bump(f"{self.pass_name}.{action}")

    def _record(self, action, node, detail=""):
        self.ctx.record(self.pass_name, action, _coord(node), detail)
        self.ctx.bump(f"{self.pass_name}.{action}")

    def visit_Compound(self, node):
        self._visit_children(node)
        if not node.block_items:
            return node

        rewritten = []
        for item in node.block_items:
            replacement = self._rewrite_item(item)
            if replacement is None:
                rewritten.append(item)
                continue
            self.changed = True
            rewritten.extend(replacement)
        node.block_items = rewritten
        return node

    def _rewrite_item(self, item):
        return None


class _LoopDeletionTransformer(_LoopCompoundTransformer):
    pass_name = "loop-deletion"

    def _rewrite_item(self, item):
        if not isinstance(item, c_ast.For):
            return None
        trip_info = _compute_trip_count(item)
        if trip_info is None:
            return None
        _var_name, _start, _step, trip_count = trip_info
        if trip_count < 0:
            return None
        if _loop_body_items(item):
            return None
        self._mark("delete_empty_loop", item, f"trip_count={trip_count}")
        return []


class _LoopFullUnrollTransformer(_LoopCompoundTransformer):
    pass_name = "loop-unroll-full"
    max_trip_count = 4
    min_trip_count = 0

    def _rewrite_item(self, item):
        if not isinstance(item, c_ast.For):
            return None
        trip_info = _compute_trip_count(item)
        if trip_info is None:
            return None
        var_name, start, step, trip_count = trip_info
        if not (self.min_trip_count <= trip_count <= self.max_trip_count):
            return None

        body_items = _loop_body_items(item)
        if not body_items:
            self._mark("delete_empty_loop", item, f"trip_count={trip_count}")
            return []
        if _has_disallowed_loop_control(item.stmt):
            return None
        if any(isinstance(body_item, c_ast.Decl) for body_item in body_items):
            return None

        emitted = []
        type_names = induction_type(_local_iv_declaration(item.init)[0])
        for iteration in range(trip_count):
            value = start + iteration * step
            replacer = _IVConstantReplacer(var_name, value, type_names)
            for body_item in body_items:
                emitted.append(replacer.visit(copy.deepcopy(body_item)))
        if any(var_name in collect_ids(copied) for copied in emitted):
            return None  # The substitution does not reach into a statement expression, for one.

        self._mark("full_unroll", item, f"trip_count={trip_count}")
        return emitted


class _LoopUnrollTransformer(_LoopFullUnrollTransformer):
    pass_name = "loop-unroll"
    min_trip_count = 5
    max_trip_count = 8


class _SimpleLoopUnswitchTransformer(_LoopCompoundTransformer):
    pass_name = "simple-loop-unswitch"

    def _rewrite_item(self, item):
        if not isinstance(item, c_ast.For):
            return None

        if_node = None
        body = getattr(item, "stmt", None)
        if isinstance(body, c_ast.If):
            if_node = body
        elif isinstance(body, c_ast.Compound) and len(body.block_items or ()) == 1:
            only = body.block_items[0]
            if isinstance(only, c_ast.If):
                if_node = only
        if if_node is None:
            return None

        # The condition moves ahead of the init clause, and it is evaluated even
        # when the loop runs no iteration.
        if not is_side_effect_free(if_node.cond) or not cannot_trap(if_node.cond):
            return None
        if not can_duplicate(item):
            return None
        reads = collect_ids(if_node.cond)
        if not self.facts.is_stable(reads) or reads & written_names(item):
            return None

        then_loop = copy.deepcopy(item)
        then_loop.stmt = copy.deepcopy(if_node.iftrue) if if_node.iftrue is not None else _make_empty_compound(item.coord)

        else_loop = copy.deepcopy(item)
        else_loop.stmt = (
            copy.deepcopy(if_node.iffalse)
            if if_node.iffalse is not None
            else _make_empty_compound(item.coord)
        )

        self._mark("unswitch", item)
        return [
            c_ast.If(
                cond=copy.deepcopy(if_node.cond),
                iftrue=then_loop,
                iffalse=else_loop,
                coord=item.coord,
            )
        ]


class _LICMTransformer(_LoopCompoundTransformer):
    pass_name = "licm"

    def _rewrite_item(self, item):
        if not isinstance(item, c_ast.For):
            return None
        body = getattr(item, "stmt", None)
        if not isinstance(body, c_ast.Compound) or not body.block_items:
            return None

        # A hoisted assignment runs before the loop starts, so the first
        # iteration has to be certain. Only leading statements move, so nothing
        # in that iteration can observe the earlier write.
        trip_info = _compute_trip_count(item)
        if trip_info is None or trip_info[3] == 0 or has_entry_point(item):
            return None

        written = [written_names(stmt) for stmt in body.block_items]
        hoisted = []
        for idx, stmt in enumerate(body.block_items):
            modified_elsewhere = written_names(item.init) | written_names(item.next)
            for other_idx, other_written in enumerate(written):
                if other_idx != idx:
                    modified_elsewhere |= other_written
            if not self._is_hoistable_invariant_assignment(stmt, modified_elsewhere):
                break
            hoisted.append(copy.deepcopy(stmt))
            self._record("hoist_assignment", stmt)
        if not hoisted:
            return None
        remaining = body.block_items[len(hoisted):]

        new_loop = copy.deepcopy(item)
        new_loop.stmt = _make_compound(remaining, coord=getattr(body, "coord", None))
        self._mark("licm", item, f"hoisted={len(hoisted)}")
        return hoisted + [new_loop]

    def _is_hoistable_invariant_assignment(self, stmt, modified_elsewhere: set[str]) -> bool:
        if not isinstance(stmt, c_ast.Assignment) or stmt.op != "=":
            return False
        if not isinstance(stmt.lvalue, c_ast.ID):
            return False
        target, reads = stmt.lvalue.name, collect_ids(stmt.rvalue)
        if target in reads or (reads | {target}) & modified_elsewhere:
            return False
        # A call or a store through a pointer in another statement may read or
        # write any object that is not private to this function. Without this
        # guard `for(...){g=0; bump();}` turns into `g=0; for(...){bump();}`
        # and the per-iteration reset is lost (hanoi bench regression).
        if not self.facts.is_stable(reads | {target}):
            return False
        return is_side_effect_free(stmt.rvalue) and cannot_trap(stmt.rvalue)


class LoopDeletionPass(ASTPass):
    name = "loop-deletion"

    def run(self, ast, ctx: PassContext):
        tx = _LoopDeletionTransformer(ctx)
        ast = tx.visit(ast)
        return ast if tx.changed else None


class LoopFullUnrollPass(ASTPass):
    name = "loop-unroll-full"

    def run(self, ast, ctx: PassContext):
        tx = _LoopFullUnrollTransformer(ctx)
        ast = tx.visit(ast)
        return ast if tx.changed else None


class LoopUnrollPass(ASTPass):
    name = "loop-unroll"

    def run(self, ast, ctx: PassContext):
        tx = _LoopUnrollTransformer(ctx)
        ast = tx.visit(ast)
        return ast if tx.changed else None


class SimpleLoopUnswitchPass(ASTPass):
    name = "simple-loop-unswitch"

    def run(self, ast, ctx: PassContext):
        tx = _SimpleLoopUnswitchTransformer(ctx)
        ast = tx.visit(ast)
        return ast if tx.changed else None


class LICMPass(ASTPass):
    name = "licm"

    def run(self, ast, ctx: PassContext):
        tx = _LICMTransformer(ctx)
        ast = tx.visit(ast)
        return ast if tx.changed else None


class _LoopRotateTransformer(_LoopCompoundTransformer):
    pass_name = "loop-rotate"

    def _rewrite_item(self, item):
        if not isinstance(item, c_ast.While):
            return None
        body = getattr(item, "stmt", None)
        if contains_node_type(body, (c_ast.Goto, c_ast.Label)) or not can_duplicate(item.cond):
            return None
        rotated = c_ast.If(
            cond=copy.deepcopy(item.cond),
            iftrue=c_ast.DoWhile(
                cond=copy.deepcopy(item.cond),
                stmt=copy.deepcopy(body),
                coord=item.coord,
            ),
            iffalse=None,
            coord=item.coord,
        )
        self._mark("rotate", item)
        return [rotated]


class LoopRotatePass(ASTPass):
    name = "loop-rotate"

    def run(self, ast, ctx: PassContext):
        tx = _LoopRotateTransformer(ctx)
        ast = tx.visit(ast)
        return ast if tx.changed else None


class _IndVarsTransformer(ASTTransformer):
    def __init__(self, ctx: PassContext):
        self.ctx = ctx
        self.changed = False

    def _mark(self, action, node):
        self.changed = True
        self.ctx.record("indvars", action, _coord(node))
        self.ctx.bump(f"indvars.{action}")

    def visit_For(self, node):
        self._visit_children(node)
        next_expr = getattr(node, "next", None)
        if not isinstance(next_expr, c_ast.Assignment) or next_expr.op != "=":
            return node
        if not isinstance(next_expr.lvalue, c_ast.ID):
            return node
        var_name = next_expr.lvalue.name
        rhs = next_expr.rvalue
        if not isinstance(rhs, c_ast.BinaryOp):
            return node

        value = None
        if rhs.op == "+":
            if isinstance(rhs.left, c_ast.ID) and rhs.left.name == var_name:
                value = get_int_value(rhs.right)
            elif isinstance(rhs.right, c_ast.ID) and rhs.right.name == var_name:
                value = get_int_value(rhs.left)
            if value is None:
                return node
            if value == 1:
                self._mark("normalize_increment", node)
                node.next = c_ast.UnaryOp("p++", c_ast.ID(var_name, coord=rhs.coord), coord=node.coord)
            else:
                self._mark("normalize_step", node)
                node.next = c_ast.Assignment(
                    "+=",
                    c_ast.ID(var_name, coord=rhs.coord),
                    c_ast.Constant("int", str(value), coord=rhs.coord),
                    coord=node.coord,
                )
            return node

        if (
            rhs.op == "-"
            and isinstance(rhs.left, c_ast.ID)
            and rhs.left.name == var_name
        ):
            value = get_int_value(rhs.right)
            if value is None:
                return node
            if value == 1:
                self._mark("normalize_decrement", node)
                node.next = c_ast.UnaryOp("p--", c_ast.ID(var_name, coord=rhs.coord), coord=node.coord)
            else:
                self._mark("normalize_step", node)
                node.next = c_ast.Assignment(
                    "-=",
                    c_ast.ID(var_name, coord=rhs.coord),
                    c_ast.Constant("int", str(value), coord=rhs.coord),
                    coord=node.coord,
                )
        return node


class IndVarsPass(ASTPass):
    name = "indvars"

    def run(self, ast, ctx: PassContext):
        tx = _IndVarsTransformer(ctx)
        ast = tx.visit(ast)
        return ast if tx.changed else None
