"""Source-level lowerings that carry the name of the LLVM pass they stand for."""

from __future__ import annotations

import copy
import math
from collections import Counter

from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.passes.ast_utils import ASTTransformer, collect_ids, contains_node_type, get_int_value, get_safe_int_value, is_side_effect_free, make_int_constant
from pcc.frontends.c.passes.base import ASTPass
from pcc.frontends.c.passes.context import PassContext


def _walk(node):
    """Flatten an AST subtree into a list in preorder."""
    out: list = []
    _walk_into(node, out)
    return out


def _walk_into(node, out: list) -> None:
    if node is None:
        return
    out.append(node)
    if not isinstance(node, c_ast.Node):
        return
    for _, child in node.children():
        if isinstance(child, c_ast.Node):
            _walk_into(child, out)


def _coord(node) -> str:
    coord = getattr(node, "coord", None)
    return f"{coord}" if coord else "?"


def _expr_key(node):
    if node is None:
        return None
    if isinstance(node, c_ast.ID):
        return ("id", node.name)
    if isinstance(node, c_ast.Constant):
        return ("const", node.type, node.value)
    if isinstance(node, c_ast.UnaryOp):
        return ("unary", node.op, _expr_key(node.expr))
    if isinstance(node, c_ast.BinaryOp):
        return ("binary", node.op, _expr_key(node.left), _expr_key(node.right))
    if isinstance(node, c_ast.Cast):
        return ("cast", _type_key(node.to_type), _expr_key(node.expr))
    if isinstance(node, c_ast.TernaryOp):
        return (
            "ternary",
            _expr_key(node.cond),
            _expr_key(node.iftrue),
            _expr_key(node.iffalse),
        )
    if isinstance(node, c_ast.InitList):
        return ("init", tuple(_expr_key(expr) for expr in (node.exprs or ())))
    if isinstance(node, c_ast.ExprList):
        return ("exprs", tuple(_expr_key(expr) for expr in (node.exprs or ())))
    if isinstance(node, c_ast.StructRef):
        return ("structref", node.type, _expr_key(node.name), _expr_key(node.field))
    if isinstance(node, c_ast.ArrayRef):
        return ("arrayref", _expr_key(node.name), _expr_key(node.subscript))
    if isinstance(node, c_ast.FuncCall):
        args = ()
        if node.args:
            args = tuple(_expr_key(a) for a in (node.args.exprs or ()))
        return ("funccall", _expr_key(node.name), args)
    # Unhandled node type — return unique key so it never falsely matches.
    return ("__unknown__", id(node))


def _type_key(node):
    if node is None:
        return None
    if isinstance(node, c_ast.Typename):
        return _type_key(node.type)
    if isinstance(node, c_ast.TypeDecl):
        return _type_key(node.type)
    if isinstance(node, c_ast.IdentifierType):
        return tuple(node.names or ())
    if isinstance(node, c_ast.PtrDecl):
        return ("ptr", _type_key(node.type))
    if isinstance(node, c_ast.ArrayDecl):
        return ("array", _type_key(node.type))
    return (node.__class__.__name__,)


def _is_compile_time_constant_expr(node) -> bool:
    if node is None:
        return False
    if isinstance(node, c_ast.Constant):
        return True
    if isinstance(node, c_ast.Cast):
        return _is_compile_time_constant_expr(node.expr)
    if isinstance(node, c_ast.UnaryOp):
        if node.op in ("+", "-", "~", "!"):
            return _is_compile_time_constant_expr(node.expr)
        if node.op in ("sizeof", "_Alignof", "__alignof", "__alignof__"):
            return True
        return False
    if isinstance(node, c_ast.BinaryOp):
        return (
            node.op
            in {
                "+",
                "-",
                "*",
                "/",
                "%",
                "<<",
                ">>",
                "&",
                "|",
                "^",
                "&&",
                "||",
                "<",
                "<=",
                ">",
                ">=",
                "==",
                "!=",
            }
            and _is_compile_time_constant_expr(node.left)
            and _is_compile_time_constant_expr(node.right)
        )
    if isinstance(node, c_ast.TernaryOp):
        return (
            _is_compile_time_constant_expr(node.cond)
            and _is_compile_time_constant_expr(node.iftrue)
            and _is_compile_time_constant_expr(node.iffalse)
        )
    return False


def _const_float_value(node) -> float | None:
    if isinstance(node, c_ast.Constant) and node.type in ("float", "double"):
        try:
            return float(node.value)
        except (TypeError, ValueError):
            return None
    if isinstance(node, c_ast.UnaryOp) and node.op in ("+", "-"):
        inner = _const_float_value(node.expr)
        if inner is None:
            return None
        return inner if node.op == "+" else -inner
    return None


class _BuiltinConstantIntrinsicTransformer(ASTTransformer):
    def __init__(self, ctx: PassContext):
        self.ctx = ctx
        self.changed = False

    def _mark(self, action, node):
        self.changed = True
        self.ctx.bump(f"lower_constant_intrinsics.{action}")
        self.ctx.record("lower-constant-intrinsics", action, _coord(node))

    def visit_FuncCall(self, node):
        self._visit_children(node)
        if not isinstance(node.name, c_ast.ID):
            return node
        if node.name.name != "__builtin_constant_p":
            return node
        if node.args is None or not hasattr(node.args, "exprs"):
            return node
        exprs = list(node.args.exprs or [])
        if len(exprs) != 1:
            return node
        self._mark("lowered", node)
        return make_int_constant(1 if _is_compile_time_constant_expr(exprs[0]) else 0, node.coord)


class LowerConstantIntrinsicsPass(ASTPass):
    """Lower constant-query builtins such as `__builtin_constant_p`."""

    name = "lower-constant-intrinsics"

    def run(self, ast, ctx: PassContext):
        transformer = _BuiltinConstantIntrinsicTransformer(ctx)
        ast = transformer.visit(ast)
        return ast if transformer.changed else None


class _AlignmentFromAssumptionsTransformer(ASTTransformer):
    def __init__(self, ctx: PassContext):
        self.ctx = ctx
        self.changed = False

    def _mark(self, action, node):
        self.changed = True
        self.ctx.bump(f"alignment_from_assumptions.{action}")
        self.ctx.record("alignment-from-assumptions", action, _coord(node))

    def visit_FuncCall(self, node):
        self._visit_children(node)
        if not isinstance(node.name, c_ast.ID):
            return node
        if node.name.name != "__builtin_assume_aligned":
            return node
        if node.args is None or not hasattr(node.args, "exprs"):
            return node
        exprs = list(node.args.exprs or [])
        if len(exprs) not in (2, 3):
            return node
        if not all(is_side_effect_free(expr) for expr in exprs[1:]):
            return node
        self._mark("lowered", node)
        return exprs[0]


class AlignmentFromAssumptionsPass(ASTPass):
    """Lower `__builtin_assume_aligned(...)` to its underlying pointer."""

    name = "alignment-from-assumptions"

    def run(self, ast, ctx: PassContext):
        transformer = _AlignmentFromAssumptionsTransformer(ctx)
        ast = transformer.visit(ast)
        return ast if transformer.changed else None


class _FloatToIntTransformer(ASTTransformer):
    _SUPPORTED_TARGETS = {
        ("int",): (-2**31, 2**31 - 1),
        ("unsigned", "int"): (0, 2**32 - 1),
    }

    def __init__(self, ctx: PassContext):
        self.ctx = ctx
        self.changed = False

    def _mark(self, action, node):
        self.changed = True
        self.ctx.bump(f"float2int.{action}")
        self.ctx.record("float2int", action, _coord(node))

    def visit_Cast(self, node):
        self._visit_children(node)
        float_value = _const_float_value(node.expr)
        if float_value is None or not math.isfinite(float_value):
            return node

        target = _type_key(node.to_type)
        bounds = self._SUPPORTED_TARGETS.get(target)
        if bounds is None:
            return node

        converted = int(float_value)
        lo, hi = bounds
        if converted < lo or converted > hi:
            return node
        if target == ("unsigned", "int") and float_value < 0:
            return node

        self._mark("folded", node)
        return make_int_constant(converted, node.coord)


class FloatToIntPass(ASTPass):
    """Fold simple constant float-to-int casts before codegen."""

    name = "float2int"

    def run(self, ast, ctx: PassContext):
        transformer = _FloatToIntTransformer(ctx)
        ast = transformer.visit(ast)
        return ast if transformer.changed else None


class LibcallsShrinkwrapPass(ASTPass):
    name = "libcalls-shrinkwrap"

    def run(self, ast, ctx: PassContext):
        class _LibcallShrinker(ASTTransformer):
            def __init__(self):
                self.changed = False

            def _mark(self, action, node, detail=""):
                self.changed = True
                ctx.record("libcalls-shrinkwrap", action, _coord(node), detail)
                ctx.bump(f"libcalls_shrinkwrap.{action}")

            def visit_Compound(self, node):
                if not node.block_items:
                    return node

                rewritten = []
                for item in node.block_items:
                    if isinstance(item, c_ast.FuncCall):
                        new_item = self._rewrite_stmt_call(item)
                        if new_item is None:
                            continue
                        rewritten.append(new_item)
                        continue
                    rewritten.append(self.visit(item))
                node.block_items = rewritten
                return node

            def visit_FuncCall(self, node):
                self._visit_children(node)
                return self._rewrite_expr_call(node)

            def _rewrite_stmt_call(self, node):
                self._visit_children(node)
                if not isinstance(node.name, c_ast.ID):
                    return node
                name = node.name.name
                exprs = list(getattr(getattr(node, "args", None), "exprs", ()) or ())
                if (
                    name in {"memcpy", "memmove", "memset"}
                    and len(exprs) == 3
                    and self._is_zero_len(exprs[2])
                    and all(is_side_effect_free(expr) for expr in exprs)
                ):
                    self._mark("drop_zero_length_call", node, name)
                    return None

                rewritten = self._rewrite_expr_call(node)
                if isinstance(rewritten, c_ast.Constant):
                    self._mark("drop_pure_result", node, name)
                    return None
                return rewritten

            def _rewrite_expr_call(self, node):
                if not isinstance(node.name, c_ast.ID):
                    return node
                name = node.name.name
                exprs = list(getattr(getattr(node, "args", None), "exprs", ()) or ())
                if (
                    name == "memcmp"
                    and len(exprs) == 3
                    and self._is_zero_len(exprs[2])
                    and all(is_side_effect_free(expr) for expr in exprs)
                ):
                    self._mark("fold_memcmp_zero", node)
                    return make_int_constant(0, node.coord)
                if (
                    name == "strcmp"
                    and len(exprs) == 2
                    and is_side_effect_free(exprs[0])
                    and is_side_effect_free(exprs[1])
                    and _expr_key(exprs[0]) == _expr_key(exprs[1])
                ):
                    self._mark("fold_strcmp_same", node)
                    return make_int_constant(0, node.coord)
                if name == "strlen" and len(exprs) == 1 and self._is_empty_string(exprs[0]):
                    self._mark("fold_strlen_empty", node)
                    return make_int_constant(0, node.coord)
                return node

            @staticmethod
            def _is_zero_len(node) -> bool:
                return get_int_value(node) == 0

            @staticmethod
            def _is_empty_string(node) -> bool:
                if not isinstance(node, c_ast.Constant) or node.type != "string":
                    return False
                value = str(node.value or "")
                return value in {'""', 'L""', 'u8""', 'u""', 'U""'}

        tx = _LibcallShrinker()
        ast = tx.visit(ast)
        return ast if tx.changed else None


class LoopDistributePass(ASTPass):
    name = "loop-distribute"

    def run(self, ast, ctx: PassContext):
        class _LoopDistributor(ASTTransformer):
            def __init__(self):
                self.changed = False

            def _mark(self, action, node):
                self.changed = True
                ctx.record("loop-distribute", action, _coord(node))
                ctx.bump(f"loop_distribute.{action}")

            def visit_Compound(self, node):
                self._visit_children(node)
                if not node.block_items:
                    return node

                rewritten = []
                for item in node.block_items:
                    replacement = self._rewrite_item(item)
                    if replacement is None:
                        rewritten.append(item)
                    else:
                        rewritten.extend(replacement)
                node.block_items = rewritten
                return node

            def _rewrite_item(self, item):
                if not isinstance(item, c_ast.For):
                    return None
                body = getattr(item, "stmt", None)
                if not isinstance(body, c_ast.Compound):
                    return None
                stmts = list(body.block_items or ())
                if len(stmts) < 2:
                    return None
                if not all(self._is_distributable_stmt(stmt) for stmt in stmts):
                    return None

                deps = [self._stmt_deps(stmt) for stmt in stmts]
                written_names = [written for written, _reads in deps]
                read_names = [reads for _written, reads in deps]
                for idx, written in enumerate(written_names):
                    other_written = set().union(
                        *(names for j, names in enumerate(written_names) if j != idx)
                    )
                    if written & other_written:
                        return None
                    if read_names[idx].intersection(other_written):
                        return None

                self._mark("distribute", item)
                loops = []
                for stmt in stmts:
                    new_loop = copy.deepcopy(item)
                    new_loop.stmt = c_ast.Compound(block_items=[copy.deepcopy(stmt)], coord=getattr(body, "coord", None))
                    loops.append(new_loop)
                return loops

            @staticmethod
            def _is_distributable_stmt(stmt) -> bool:
                if not isinstance(stmt, c_ast.Assignment):
                    return False
                if stmt.op not in ("=", "+=", "-=", "*=", "&=", "|=", "^="):
                    return False
                if not is_side_effect_free(stmt.rvalue):
                    return False
                return LoopDistributePass._lvalue_base_name(stmt.lvalue) is not None

            @staticmethod
            def _stmt_deps(stmt):
                written = set()
                base = LoopDistributePass._lvalue_base_name(stmt.lvalue)
                if base:
                    written.add(base)
                reads = set(collect_ids(stmt.rvalue))
                if isinstance(stmt.lvalue, c_ast.ArrayRef):
                    reads.update(collect_ids(stmt.lvalue.subscript))
                return written, reads

        tx = _LoopDistributor()
        ast = tx.visit(ast)
        return ast if tx.changed else None

    @staticmethod
    def _lvalue_base_name(node):
        if isinstance(node, c_ast.ID):
            return node.name
        if isinstance(node, c_ast.ArrayRef) and isinstance(node.name, c_ast.ID):
            return node.name.name
        return None


class InjectTLIMappingsPass(ASTPass):
    name = "inject-tli-mappings"

    _DIRECT_NAME_MAP = {
        "__builtin_memcpy": "memcpy",
        "__builtin_memmove": "memmove",
        "__builtin_memcmp": "memcmp",
        "__builtin_memchr": "memchr",
        "__builtin_memset": "memset",
        "__builtin_strlen": "strlen",
        "__builtin_strcmp": "strcmp",
        "__builtin_strcpy": "strcpy",
        "__builtin_strncpy": "strncpy",
    }

    _TRUNCATED_NAME_MAP = {
        "__builtin___memcpy_chk": ("memcpy", 3),
        "__builtin___memmove_chk": ("memmove", 3),
        "__builtin___memset_chk": ("memset", 3),
        "__builtin___strcpy_chk": ("strcpy", 2),
        "__builtin___strncpy_chk": ("strncpy", 3),
    }

    def run(self, ast, ctx: PassContext):
        class _TLIMapper(ASTTransformer):
            def __init__(self):
                self.changed = False

            def _mark(self, action, node, detail=""):
                self.changed = True
                ctx.record("inject-tli-mappings", action, _coord(node), detail)
                ctx.bump(f"inject_tli_mappings.{action}")

            def visit_FuncCall(self, node):
                self._visit_children(node)
                if not isinstance(node.name, c_ast.ID):
                    return node
                callee = node.name.name
                exprs = list(getattr(getattr(node, "args", None), "exprs", ()) or ())

                direct = InjectTLIMappingsPass._DIRECT_NAME_MAP.get(callee)
                if direct is not None:
                    node.name = c_ast.ID(direct, coord=node.name.coord)
                    self._mark("rename_builtin", node, f"{callee}->{direct}")
                    return node

                truncated = InjectTLIMappingsPass._TRUNCATED_NAME_MAP.get(callee)
                if truncated is not None:
                    target_name, keep = truncated
                    if len(exprs) >= keep:
                        node.name = c_ast.ID(target_name, coord=node.name.coord)
                        node.args = c_ast.ExprList(exprs=exprs[:keep], coord=getattr(node.args, "coord", None))
                        self._mark("truncate_builtin_chk", node, f"{callee}->{target_name}")
                    return node

                if callee == "__builtin_bzero" and len(exprs) == 2:
                    node.name = c_ast.ID("memset", coord=node.name.coord)
                    zero = c_ast.Constant("int", "0", coord=getattr(exprs[0], "coord", None))
                    node.args = c_ast.ExprList(exprs=[exprs[0], zero, exprs[1]], coord=getattr(node.args, "coord", None))
                    self._mark("lower_bzero", node, "__builtin_bzero->memset")
                    return node

                return node

        tx = _TLIMapper()
        ast = tx.visit(ast)
        return ast if tx.changed else None


class VectorCombinePass(ASTPass):
    name = "vector-combine"

    def run(self, ast, ctx: PassContext):
        class _VectorCombiner(ASTTransformer):
            _COMMUTATIVE = {"&", "|", "^"}

            def __init__(self):
                self.changed = False

            def _mark(self, action, node, detail=""):
                self.changed = True
                ctx.record("vector-combine", action, _coord(node), detail)
                ctx.bump(f"vector_combine.{action}")

            def visit_BinaryOp(self, node):
                self._visit_children(node)
                if node.op not in self._COMMUTATIVE:
                    return node

                extracted = self._extract_nested_const(node.left, node.op)
                outer_const = self._extract_plain_int_const(node.right)
                if extracted is None or outer_const is None:
                    extracted = self._extract_nested_const(node.right, node.op)
                    outer_const = self._extract_plain_int_const(node.left)
                if extracted is None or outer_const is None:
                    return node

                base_expr, inner_const = extracted
                if not is_side_effect_free(base_expr):
                    return node

                combined = self._combine(node.op, inner_const, outer_const)
                if combined is None:
                    return node

                self._mark("combine_nested_bitwise_constants", node, node.op)
                return c_ast.BinaryOp(
                    node.op,
                    base_expr,
                    make_int_constant(combined, coord=node.coord),
                    coord=node.coord,
                )

            @staticmethod
            def _extract_plain_int_const(node):
                if not isinstance(node, c_ast.Constant):
                    return None
                return get_safe_int_value(node)

            def _extract_nested_const(self, node, op):
                if not isinstance(node, c_ast.BinaryOp) or node.op != op:
                    return None
                left_const = self._extract_plain_int_const(node.left)
                if left_const is not None and is_side_effect_free(node.right):
                    return copy.deepcopy(node.right), left_const
                right_const = self._extract_plain_int_const(node.right)
                if right_const is not None and is_side_effect_free(node.left):
                    return copy.deepcopy(node.left), right_const
                return None

            @staticmethod
            def _combine(op, left, right):
                if op == "&":
                    return left & right
                if op == "|":
                    return left | right
                if op == "^":
                    return left ^ right
                return None

        tx = _VectorCombiner()
        ast = tx.visit(ast)
        return ast if tx.changed else None


class ExtraSimpleLoopUnswitchPass(ASTPass):
    name = "extra-simple-loop-unswitch-passes"

    def run(self, ast, ctx: PassContext):
        from pcc.frontends.c.passes.llvm_loop_explicit import SimpleLoopUnswitchPass

        return SimpleLoopUnswitchPass().run(ast, ctx)


class MoveAutoInitPass(ASTPass):
    name = "move-auto-init"

    def run(self, ast, ctx: PassContext):
        class _AutoInitMover(ASTTransformer):
            def __init__(self):
                self.changed = False

            def _mark(self, action, node, detail=""):
                self.changed = True
                ctx.record("move-auto-init", action, _coord(node), detail)
                ctx.bump(f"move_auto_init.{action}")

            def visit_Compound(self, node):
                if not node.block_items:
                    return node

                items = [self.visit(item) for item in node.block_items]
                if any(
                    contains_node_type(item, (c_ast.Case, c_ast.Default))
                    for item in items
                ):
                    node.block_items = items
                    return node
                rewritten = []
                index = 0
                while index < len(items):
                    current = items[index]
                    if (
                        index + 1 < len(items)
                        and self._can_merge(current, items[index + 1])
                    ):
                        decl = current
                        assign = items[index + 1]
                        decl.init = copy.deepcopy(assign.rvalue)
                        self._mark("merge_decl_store", decl, decl.name)
                        rewritten.append(decl)
                        index += 2
                        continue
                    rewritten.append(current)
                    index += 1
                node.block_items = rewritten
                return node

            @staticmethod
            def _can_merge(decl, assign) -> bool:
                if not isinstance(decl, c_ast.Decl) or getattr(decl, "init", None) is not None:
                    return False
                if getattr(decl, "storage", None):
                    return False
                if not decl.name:
                    return False
                if not isinstance(assign, c_ast.Assignment) or assign.op != "=":
                    return False
                if not isinstance(assign.lvalue, c_ast.ID) or assign.lvalue.name != decl.name:
                    return False
                if decl.name in collect_ids(assign.rvalue):
                    return False
                if not is_side_effect_free(assign.rvalue):
                    return False
                decl_type = getattr(decl, "type", None)
                if isinstance(decl_type, (c_ast.ArrayDecl, c_ast.FuncDecl)):
                    return False
                return True

        tx = _AutoInitMover()
        ast = tx.visit(ast)
        return ast if tx.changed else None


class _DivRemPairAnalyzer(ASTPass):
    name = "div-rem-pairs"

    def run(self, ast, ctx: PassContext):
        class _DivRemPairTransformer(ASTTransformer):
            _SAFE_INT_TYPES = {
                ("int",),
                ("signed", "int"),
                ("unsigned", "int"),
                ("long",),
                ("signed", "long"),
                ("unsigned", "long"),
                ("long", "long"),
                ("signed", "long", "long"),
                ("unsigned", "long", "long"),
            }

            def __init__(self):
                self.changed = False
                self._scopes = []

            def _mark(self, action, node, detail=""):
                self.changed = True
                ctx.record("div-rem-pairs", action, _coord(node), detail)
                ctx.bump(f"div_rem_pairs.{action}")

            def visit_FileAST(self, node):
                self._scopes.append(self._collect_decl_types(node.ext or ()))
                self._visit_children(node)
                self._scopes.pop()
                return node

            def visit_FuncDef(self, node):
                params = {}
                ftype = getattr(getattr(node, "decl", None), "type", None)
                for param in getattr(getattr(ftype, "args", None), "params", None) or ():
                    if isinstance(param, c_ast.Decl) and getattr(param, "name", None):
                        key = self._decl_type_key(param)
                        if key is not None:
                            params[param.name] = key
                self._scopes.append(params)
                self._visit_children(node)
                self._scopes.pop()
                return node

            def visit_Compound(self, node):
                local_scope = self._collect_decl_types(node.block_items or ())
                self._scopes.append(local_scope)
                self._visit_children(node)
                if not node.block_items:
                    self._scopes.pop()
                    return node

                items = list(node.block_items or ())
                rewritten = []
                index = 0
                while index < len(items):
                    if index + 1 < len(items):
                        replacement = self._rewrite_div_rem_pair(items[index], items[index + 1])
                        if replacement is not None:
                            rewritten.extend(replacement)
                            index += 2
                            continue
                    rewritten.append(items[index])
                    index += 1

                node.block_items = rewritten
                self._scopes.pop()
                return node

            def _rewrite_div_rem_pair(self, first, second):
                div_info = self._extract_store(first, "/")
                rem_info = self._extract_store(second, "%")
                if div_info is None or rem_info is None:
                    return None

                if (
                    div_info["left_key"] != rem_info["left_key"]
                    or div_info["right_key"] != rem_info["right_key"]
                ):
                    return None
                if not (
                    is_side_effect_free(div_info["expr"].left)
                    and is_side_effect_free(div_info["expr"].right)
                ):
                    return None

                q_name = div_info["target_name"]
                q_type = div_info["target_type"]
                if q_type not in self._SAFE_INT_TYPES:
                    return None
                if q_name in collect_ids(div_info["expr"].left) or q_name in collect_ids(div_info["expr"].right):
                    return None
                if not self._expr_types_match_target(div_info["expr"].left, q_type):
                    return None
                if not self._expr_types_match_target(div_info["expr"].right, q_type):
                    return None

                new_second = copy.deepcopy(second)
                replacement_expr = c_ast.BinaryOp(
                    "-",
                    copy.deepcopy(div_info["expr"].left),
                    c_ast.BinaryOp(
                        "*",
                        c_ast.ID(q_name, coord=getattr(div_info["target_node"], "coord", None)),
                        copy.deepcopy(div_info["expr"].right),
                        coord=getattr(rem_info["expr"], "coord", None),
                    ),
                    coord=getattr(rem_info["expr"], "coord", None),
                )
                self._assign_store_expr(new_second, replacement_expr)
                self._mark("share_div_result", second, q_name)
                return [first, new_second]

            def _extract_store(self, stmt, op):
                if isinstance(stmt, c_ast.Decl):
                    if getattr(stmt, "init", None) is None or not stmt.name:
                        return None
                    expr = stmt.init
                    target_type = self._decl_type_key(stmt)
                    target_node = stmt
                    target_name = stmt.name
                elif (
                    isinstance(stmt, c_ast.Assignment)
                    and stmt.op == "="
                    and isinstance(stmt.lvalue, c_ast.ID)
                ):
                    expr = stmt.rvalue
                    target_name = stmt.lvalue.name
                    target_type = self._lookup_type(target_name)
                    target_node = stmt.lvalue
                else:
                    return None

                if not isinstance(expr, c_ast.BinaryOp) or expr.op != op:
                    return None
                if target_type is None:
                    return None
                return {
                    "stmt": stmt,
                    "expr": expr,
                    "target_name": target_name,
                    "target_type": target_type,
                    "target_node": target_node,
                    "left_key": _expr_key(expr.left),
                    "right_key": _expr_key(expr.right),
                }

            @staticmethod
            def _assign_store_expr(stmt, expr):
                if isinstance(stmt, c_ast.Decl):
                    stmt.init = expr
                else:
                    stmt.rvalue = expr

            def _lookup_type(self, name):
                for scope in reversed(self._scopes):
                    if name in scope:
                        return scope[name]
                return None

            def _expr_types_match_target(self, expr, target_type):
                if isinstance(expr, c_ast.Constant):
                    return True
                if isinstance(expr, c_ast.ID):
                    return self._lookup_type(expr.name) == target_type
                return False

            @staticmethod
            def _collect_decl_types(items):
                result = {}
                for item in items:
                    if isinstance(item, c_ast.Decl) and getattr(item, "name", None):
                        key = _DivRemPairTransformer._decl_type_key(item)
                        if key is not None:
                            result[item.name] = key
                return result

            @staticmethod
            def _decl_type_key(decl):
                dtype = getattr(decl, "type", None)
                while isinstance(dtype, c_ast.TypeDecl):
                    quals = tuple(getattr(dtype, "quals", ()) or ())
                    if quals:
                        return None
                    dtype = dtype.type
                if not isinstance(dtype, c_ast.IdentifierType):
                    return None
                return tuple(dtype.names or ())

        tx = _DivRemPairTransformer()
        ast = tx.visit(ast)
        if tx.changed:
            return ast

        pairs = 0
        for node in _walk(ast):
            if not isinstance(node, c_ast.Compound):
                continue
            divs = set()
            rems = set()
            for item in node.block_items or ():
                for expr in _walk(item):
                    if not isinstance(expr, c_ast.BinaryOp) or expr.op not in ("/", "%"):
                        continue
                    if not (
                        is_side_effect_free(expr.left) and is_side_effect_free(expr.right)
                    ):
                        continue
                    key = (_expr_key(expr.left), _expr_key(expr.right))
                    if expr.op == "/":
                        divs.add(key)
                    else:
                        rems.add(key)
            pairs += len(divs & rems)
        if not pairs:
            ctx.bump("div-rem-pairs.modules")
            return None
        ctx.bump("div_rem_pairs.opportunities", pairs)
        ctx.record(self.name, "analysis", "module", f"{pairs} div/rem pair(s)")
        return None


class DivRemPairsPass(_DivRemPairAnalyzer):
    pass


class ConstMergePass(ASTPass):
    name = "constmerge"

    def run(self, ast, ctx: PassContext):
        if not isinstance(ast, c_ast.FileAST):
            return None

        nodes = _walk(ast)
        # A parameter, a local, a record member or an enumerator with the same
        # name gives its uses another meaning.
        declared = Counter(
            node.name for node in nodes
            if isinstance(node, (c_ast.Decl, c_ast.Enumerator)) and node.name
        )

        address_taken = set()
        for node in nodes:
            if (
                isinstance(node, c_ast.UnaryOp)
                and node.op == "&"
                and isinstance(node.expr, c_ast.ID)
            ):
                address_taken.add(node.expr.name)

        rename_map = {}
        drop_names = set()
        seen = {}
        for ext in ast.ext or ():
            if not self._is_mergeable_const_decl(
                ext,
                declared=declared,
                address_taken=address_taken,
            ):
                continue
            key = (_type_key(ext.type), _expr_key(ext.init))
            canonical = seen.get(key)
            if canonical is None:
                seen[key] = ext.name
                continue
            rename_map[ext.name] = canonical
            drop_names.add(ext.name)
            ctx.record("constmerge", "merge_const", _coord(ext), f"{ext.name}->{canonical}")
            ctx.bump("constmerge.merged")

        if not rename_map:
            ctx.bump("constmerge.modules")
            return None

        # Every use, also in the nodes that a transformer leaves alone.
        for node in nodes:
            if isinstance(node, c_ast.ID) and node.name in rename_map:
                node.name = rename_map[node.name]
        ast.ext = [
            ext for ext in (ast.ext or ())
            if not (isinstance(ext, c_ast.Decl) and getattr(ext, "name", None) in drop_names)
        ]
        return ast

    @staticmethod
    def _is_mergeable_const_decl(ext, *, declared, address_taken) -> bool:
        if not isinstance(ext, c_ast.Decl):
            return False
        name = getattr(ext, "name", None)
        if not name or declared[name] != 1:
            return False
        if getattr(ext, "init", None) is None:
            return False
        if name in address_taken:
            return False
        if "static" not in tuple(getattr(ext, "storage", ()) or ()):
            return False
        if not ConstMergePass._decl_is_const_scalar(ext):
            return False
        return _expr_key(ext.init) is not None

    @staticmethod
    def _decl_is_const_scalar(decl) -> bool:
        if "const" not in tuple(getattr(decl, "quals", ()) or ()):
            decl_type = getattr(decl, "type", None)
            if not (
                isinstance(decl_type, c_ast.TypeDecl)
                and "const" in tuple(getattr(decl_type, "quals", ()) or ())
            ):
                return False

        decl_type = getattr(decl, "type", None)
        while isinstance(decl_type, c_ast.TypeDecl):
            decl_type = decl_type.type
        return isinstance(decl_type, c_ast.IdentifierType)


class CHRPass(ASTPass):
    name = "chr"

    def run(self, ast, ctx: PassContext):
        class _CHRTransformer(ASTTransformer):
            def __init__(self):
                self.changed = False

            def _mark(self, action, node, detail=""):
                self.changed = True
                ctx.record("chr", action, _coord(node), detail)
                ctx.bump(f"chr.{action}")

            def visit_Compound(self, node):
                self._visit_children(node)
                if not node.block_items:
                    return node

                rewritten = []
                for item in node.block_items:
                    replacement = self._rewrite_item(item)
                    if replacement is None:
                        rewritten.append(item)
                    else:
                        rewritten.extend(replacement)
                node.block_items = rewritten
                return node

            def _rewrite_item(self, item):
                if not isinstance(item, c_ast.If) or item.iffalse is None:
                    return None

                original_true_items = self._stmt_list(item.iftrue)
                original_false_items = self._stmt_list(item.iffalse)
                true_items = list(original_true_items)
                false_items = list(original_false_items)
                if len(true_items) < 2 or len(false_items) < 2:
                    return None

                common_tail = []
                while (
                    true_items
                    and false_items
                    and self._same_hoistable_stmt(true_items[-1], false_items[-1])
                ):
                    common_tail.append(copy.deepcopy(true_items.pop()))
                    false_items.pop()

                if not common_tail:
                    return None
                if self._has_unsafe_prefix_flow(true_items) or self._has_unsafe_prefix_flow(false_items):
                    return None
                branch_declared = self._declared_names_in_items(original_true_items)
                branch_declared.update(self._declared_names_in_items(original_false_items))
                tail_used = self._used_names_in_items(common_tail)
                if tail_used.intersection(branch_declared):
                    return None

                common_tail.reverse()
                new_if = copy.deepcopy(item)
                new_if.iftrue = self._rebuild_branch(true_items, item.iftrue)
                new_if.iffalse = self._rebuild_branch(false_items, item.iffalse)
                self._mark("factor_common_tail", item, f"count={len(common_tail)}")
                return [new_if, *common_tail]

            @staticmethod
            def _stmt_list(stmt):
                if isinstance(stmt, c_ast.Compound):
                    return list(stmt.block_items or ())
                if stmt is None:
                    return []
                return [stmt]

            @staticmethod
            def _rebuild_branch(items, original):
                if not items:
                    return c_ast.EmptyStatement(coord=getattr(original, "coord", None))
                if isinstance(original, c_ast.Compound) or len(items) > 1 or any(
                    isinstance(item, c_ast.Decl) for item in items
                ):
                    return c_ast.Compound(
                        block_items=list(items),
                        coord=getattr(original, "coord", None),
                    )
                return items[0]

            @staticmethod
            def _same_hoistable_stmt(left, right):
                if type(left) is not type(right):
                    return False
                if isinstance(left, c_ast.Return):
                    return _expr_key(left.expr) == _expr_key(right.expr)
                if isinstance(left, c_ast.Assignment):
                    return (
                        left.op == right.op == "="
                        and _expr_key(left.lvalue) == _expr_key(right.lvalue)
                        and _expr_key(left.rvalue) == _expr_key(right.rvalue)
                    )
                if isinstance(left, c_ast.EmptyStatement):
                    return True
                return False

            @staticmethod
            def _has_unsafe_prefix_flow(items):
                risky = (
                    c_ast.Goto,
                    c_ast.Label,
                    c_ast.Case,
                    c_ast.Default,
                    c_ast.Break,
                    c_ast.Continue,
                )
                return any(contains_node_type(item, risky) for item in items)

            @staticmethod
            def _declared_names_in_items(items):
                names = set()
                for item in items:
                    for node in _walk(item):
                        if isinstance(node, c_ast.Decl) and getattr(node, "name", None):
                            names.add(node.name)
                return names

            @staticmethod
            def _used_names_in_items(items):
                names = set()
                for item in items:
                    names.update(collect_ids(item))
                return names

        tx = _CHRTransformer()
        ast = tx.visit(ast)
        return ast if tx.changed else None


def precanonicalize_explicit_llvm_passes() -> tuple[ASTPass, ...]:
    """Return AST lowerings that should run before canonicalization."""
    return (
        LowerConstantIntrinsicsPass(),
        FloatToIntPass(),
        AlignmentFromAssumptionsPass(),
    )


def late_explicit_llvm_passes() -> tuple[ASTPass, ...]:
    """Return later explicit LLVM leaf passes for the default pipeline."""
    return (
        LibcallsShrinkwrapPass(),
        ExtraSimpleLoopUnswitchPass(),
        LoopDistributePass(),
        InjectTLIMappingsPass(),
        VectorCombinePass(),
        MoveAutoInitPass(),
        DivRemPairsPass(),
        ConstMergePass(),
        CHRPass(),
    )
