"""Pure AST analysis helpers for nested function hoisting.

This module intentionally contains no lowering state; callers pass AST
nodes and name lists in, and get plain Python data structures back.
"""
from __future__ import annotations

from pcc.frontends.python.py_ast import (
    Assign, Attr, AugAssign, BinOp, BoolExpr, Break, Call, ClassDef, Compare, Continue, DictExpr, DynType, ExprStmt,
    For, FuncDef, Global, If, IfExpr, Import, ImportFrom, Lambda, ListExpr, Name, Nonlocal, Pass, Raise, Return,
    Slice, Subscript, Try, TupleExpr, UnaryOp, While, With,
)
from pcc.frontends.python.py_ast_contract import ast_field_names, ast_field_value

_Assign = Assign
_Attr = Attr
_AugAssign = AugAssign
_BinOp = BinOp
_BoolExpr = BoolExpr
_Break = Break
_Call = Call
_ClassDef = ClassDef
_Compare = Compare
_Continue = Continue
_DictExpr = DictExpr
_ExprStmt = ExprStmt
_For = For
_FuncDef = FuncDef
_Global = Global
_If = If
_IfExpr = IfExpr
_Import = Import
_ImportFrom = ImportFrom
_ImportFromStmt = ImportFrom
_ImportStmt = Import
_Lambda = Lambda
_ListExpr = ListExpr
_Name = Name
_NL = Nonlocal
_Nonlocal = Nonlocal
_Pass = Pass
_Raise = Raise
_Return = Return
_Slice = Slice
_Subscript = Subscript
_Try = Try
_TupleExpr = TupleExpr
_UnaryOp = UnaryOp
_While = While
_With = With
_DYN = DynType(name="dyn")

_PY_BUILTINS_NS = ('ArithmeticError',
 'AssertionError',
 'AttributeError',
 'BaseException',
 'BaseExceptionGroup',
 'BlockingIOError',
 'BrokenPipeError',
 'BufferError',
 'BytesWarning',
 'ChildProcessError',
 'ConnectionAbortedError',
 'ConnectionError',
 'ConnectionRefusedError',
 'ConnectionResetError',
 'DeprecationWarning',
 'EOFError',
 'Ellipsis',
 'EncodingWarning',
 'EnvironmentError',
 'Exception',
 'ExceptionGroup',
 'False',
 'FileExistsError',
 'FileNotFoundError',
 'FloatingPointError',
 'FutureWarning',
 'GeneratorExit',
 'IOError',
 'ImportCycleError',
 'ImportError',
 'ImportWarning',
 'IndentationError',
 'IndexError',
 'InterruptedError',
 'IsADirectoryError',
 'KeyError',
 'KeyboardInterrupt',
 'LookupError',
 'MemoryError',
 'ModuleNotFoundError',
 'NameError',
 'None',
 'NotADirectoryError',
 'NotImplemented',
 'NotImplementedError',
 'OSError',
 'OverflowError',
 'PendingDeprecationWarning',
 'PermissionError',
 'ProcessLookupError',
 'PythonFinalizationError',
 'RecursionError',
 'ReferenceError',
 'ResourceWarning',
 'RuntimeError',
 'RuntimeWarning',
 'StopAsyncIteration',
 'StopIteration',
 'SyntaxError',
 'SyntaxWarning',
 'SystemError',
 'SystemExit',
 'TabError',
 'TimeoutError',
 'True',
 'TypeError',
 'UnboundLocalError',
 'UnicodeDecodeError',
 'UnicodeEncodeError',
 'UnicodeError',
 'UnicodeTranslateError',
 'UnicodeWarning',
 'UserWarning',
 'ValueError',
 'Warning',
 'ZeroDivisionError',
 '_IncompleteInputError',
 '__build_class__',
 '__debug__',
 '__doc__',
 '__import__',
 '__loader__',
 '__name__',
 '__package__',
 '__spec__',
 'abs',
 'aiter',
 'all',
 'anext',
 'any',
 'ascii',
 'bin',
 'bool',
 'breakpoint',
 'bytearray',
 'bytes',
 'callable',
 'chr',
 'classmethod',
 'compile',
 'complex',
 'copyright',
 'credits',
 'delattr',
 'dict',
 'dir',
 'divmod',
 'enumerate',
 'eval',
 'exec',
 'exit',
 'filter',
 'float',
 'format',
 'frozenset',
 'getattr',
 'globals',
 'hasattr',
 'hash',
 'help',
 'hex',
 'id',
 'input',
 'int',
 'isinstance',
 'issubclass',
 'iter',
 'len',
 'license',
 'list',
 'locals',
 'map',
 'max',
 'memoryview',
 'min',
 'next',
 'object',
 'oct',
 'open',
 'ord',
 'pow',
 'print',
 'property',
 'quit',
 'range',
 'repr',
 'reversed',
 'round',
 'set',
 'setattr',
 'slice',
 'sorted',
 'staticmethod',
 'str',
 'sum',
 'super',
 'tuple',
 'type',
 'vars',
 'zip')


def _hoist_node_kind(obj) -> str:
    if obj is None:
        return ""
    name = type(obj).__name__
    if name.startswith("_"):
        return name[1:]
    return name


def _hoist_is_funcdef(obj) -> bool:
    return isinstance(obj, _FuncDef) or _hoist_node_kind(obj) == "FuncDef"


def _hoist_is_classdef(obj) -> bool:
    return isinstance(obj, _ClassDef) or _hoist_node_kind(obj) == "ClassDef"


_HOIST_PROFILE_KEYS = (
    "compute_free_names_calls",
    "compute_free_names_cache_hits",
    "called_sibling_names_calls",
    "called_sibling_names_cache_hits",
    "referenced_sibling_names_calls",
    "referenced_sibling_names_cache_hits",
    "sibling_effective_free_names_calls",
    "sibling_effective_free_names_cache_hits",
)


def hoist_stat_inc(enabled: bool, stats, name: str) -> None:
    if not enabled:
        return
    stats[name] = stats.get(name, 0) + 1


def write_hoist_profile(enabled: bool, path: str, stats) -> None:
    if not enabled:
        return
    with open(path, "w", encoding="utf-8") as f:
        for key in _HOIST_PROFILE_KEYS:
            f.write(key + "=" + str(stats.get(key, 0)) + "\n")


def clone_funcdef(fd, name, args, return_ty, body):
    return FuncDef(
        span=fd.span,
        name=name,
        args=args,
        return_ty=return_ty,
        body=body,
        decorators=fd.decorators,
        is_method=fd.is_method,
        is_async=fd.is_async,
        has_return_annotation=fd.has_return_annotation,
        manual_pointer_abi=fd.manual_pointer_abi,
        source_name=fd.source_name,
    )


def name_in(items, name):
    for item in items:
        if item == name:
            return True
    return False


def append_name_once(items, name):
    if not name_in(items, name):
        items.append(name)


def extend_names_once(items, names):
    for name in names:
        append_name_once(items, name)


def copy_names(names):
    out = []
    extend_names_once(out, names)
    return out


def _import_names_from_stmt(stmt):
    pairs = []
    raw_names = getattr(stmt, "names", ())
    for raw_name in raw_names:
        if isinstance(raw_name, (tuple, list)) and len(raw_name) >= 2:
            bound = raw_name[1] if raw_name[1] is not None else raw_name[0]
            pairs.append((raw_name[0], bound))
        elif isinstance(raw_name, (tuple, list)) and len(raw_name) >= 1:
            pairs.append((raw_name[0], raw_name[0]))
        elif hasattr(raw_name, "asname"):
            bound = getattr(raw_name, "asname", None)
            if bound is None:
                bound = getattr(raw_name, "name", None)
            pairs.append((getattr(raw_name, "name", bound), bound))
        elif isinstance(raw_name, str):
            pairs.append((raw_name, raw_name))
    return tuple(pairs)


def _is_import_stmt(stmt):
    if type(stmt).__name__ in {"Global", "Nonlocal"}:
        return False
    if isinstance(stmt, (Global, Nonlocal)):
        return False
    if type(stmt).__name__ in {"Import", "ImportFrom"}:
        return True
    if isinstance(stmt, (_ImportStmt, _ImportFromStmt)):
        return True
    raw_names = getattr(stmt, "names", ())
    if not raw_names:
        return False
    if not isinstance(raw_names, (tuple, list)):
        return False
    return all(
        isinstance(item, (tuple, list, str)) or hasattr(item, "name")
        for item in raw_names
    )


def _is_import_from_stmt(stmt):
    if type(stmt).__name__ == "ImportFrom":
        return True
    if isinstance(stmt, (_ImportFromStmt,)):
        return True
    names = getattr(stmt, "names", ())
    return (
        hasattr(stmt, "module")
        and hasattr(stmt, "names")
        and isinstance(names, (tuple, list))
        and bool(names)
    )


def copy_name_map(src):
    out = {}
    for key, value in src.items():
        out[key] = value
    return out


def update_name_map(dst, src):
    for key, value in src.items():
        dst[key] = value


def is_discard_capture_name(name):
    return (
        name == "_"
        or name == "*"
        or name == "**"
        or name.startswith("__nested_")
    )


def filter_capture_names(names):
    out = []
    for name in names:
        if not is_discard_capture_name(name):
            out.append(name)
    return tuple(out)


def filter_self_capture_names(names, original_name, hoisted_name):
    out = []
    for name in names:
        if (
            name != original_name
            and name != hoisted_name
            and not is_discard_capture_name(name)
        ):
            out.append(name)
    return tuple(out)


def body_uses_name_walk(
    x,
    target,
    is_call_func=False,
    in_lambda=False,
):
    if x is None:
        return False
    if isinstance(x, tuple):
        for it in x:
            if body_uses_name_walk(
                it,
                target,
                in_lambda=in_lambda,
            ):
                return True
        return False
    if isinstance(x, _Name):
        return x.ident == target and (not is_call_func or in_lambda)
    if isinstance(x, _Lambda):
        for p in x.params:
            if body_uses_name_walk(p.default, target, in_lambda=in_lambda):
                return True
        from pcc.frontends.python.codegen.hoist_boxing import function_local_bindings
        lambda_fd = FuncDef(
            span=x.span, name="", args=x.params, return_ty=_DYN,
            body=(Return(span=x.span, value=x.body),),
            is_async=False, decorators=(),
        )
        if name_in(function_local_bindings(lambda_fd), target):
            return False
        return body_uses_name_walk(
            x.body,
            target,
            in_lambda=True,
        )
    if isinstance(x, _ClassDef):
        if (body_uses_name_walk(x.decorators, target, in_lambda=in_lambda)
                or body_uses_name_walk(x.bases, target, in_lambda=in_lambda)
                or body_uses_name_walk(x.keywords, target, in_lambda=in_lambda)):
            return True
        return _class_body_uses_enclosing_value(x.body, target, in_lambda)
    if isinstance(x, _Call):
        if body_uses_name_walk(
            x.func,
            target,
            is_call_func=True,
            in_lambda=in_lambda,
        ):
            return True
        for a in x.args:
            if body_uses_name_walk(a, target, in_lambda=in_lambda):
                return True
        for _, v in x.kwargs:
            if body_uses_name_walk(v, target, in_lambda=in_lambda):
                return True
        return False
    if isinstance(x, _Attr):
        return body_uses_name_walk(x.obj, target, in_lambda=in_lambda)
    if isinstance(x, _Subscript):
        return body_uses_name_walk(
            x.obj,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.idx,
            target,
            in_lambda=in_lambda,
        )
    if isinstance(x, _Slice):
        return body_uses_name_walk(
            x.lo,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.hi,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.step,
            target,
            in_lambda=in_lambda,
        )
    if isinstance(x, _BinOp):
        return body_uses_name_walk(
            x.lhs,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.rhs,
            target,
            in_lambda=in_lambda,
        )
    if isinstance(x, _UnaryOp):
        return body_uses_name_walk(x.operand, target, in_lambda=in_lambda)
    if isinstance(x, _Compare):
        return body_uses_name_walk(
            x.lhs,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.rhs,
            target,
            in_lambda=in_lambda,
        )
    if isinstance(x, _BoolExpr):
        return body_uses_name_walk(
            x.left,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.right,
            target,
            in_lambda=in_lambda,
        )
    if isinstance(x, _IfExpr):
        return body_uses_name_walk(
            x.cond,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.then_e,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.else_e,
            target,
            in_lambda=in_lambda,
        )
    if isinstance(x, (_ListExpr, _TupleExpr)):
        for it in x.elems:
            if body_uses_name_walk(it, target, in_lambda=in_lambda):
                return True
        return False
    if isinstance(x, _DictExpr):
        for k, v in x.pairs:
            if body_uses_name_walk(
                k,
                target,
                in_lambda=in_lambda,
            ) or body_uses_name_walk(
                v,
                target,
                in_lambda=in_lambda,
            ):
                return True
        return False
    if isinstance(x, _ExprStmt):
        return body_uses_name_walk(x.expr, target, in_lambda=in_lambda)
    if isinstance(x, _Assign):
        return body_uses_name_walk(x.value, target, in_lambda=in_lambda)
    if isinstance(x, _AugAssign):
        return body_uses_name_walk(
            x.target,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.value,
            target,
            in_lambda=in_lambda,
        )
    if isinstance(x, _Return):
        return body_uses_name_walk(x.value, target, in_lambda=in_lambda)
    if isinstance(x, _If):
        return body_uses_name_walk(
            x.cond,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.body,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.else_body,
            target,
            in_lambda=in_lambda,
        )
    if isinstance(x, _While):
        return body_uses_name_walk(
            x.cond,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.body,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.else_body,
            target,
            in_lambda=in_lambda,
        )
    if isinstance(x, _For):
        return body_uses_name_walk(
            x.iter,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.body,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.else_body,
            target,
            in_lambda=in_lambda,
        )
    if isinstance(x, _Try):
        if body_uses_name_walk(x.body, target, in_lambda=in_lambda):
            return True
        for h in x.handlers:
            if body_uses_name_walk(
                ast_field_value(h, "exc_type", None),
                target,
                in_lambda=in_lambda,
            ) or body_uses_name_walk(
                ast_field_value(h, "body", ()),
                target,
                in_lambda=in_lambda,
            ):
                return True
        return body_uses_name_walk(
            x.else_body,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.finally_body,
            target,
            in_lambda=in_lambda,
        )
    if isinstance(x, _With):
        for ctx, _as_var in x.items:
            if body_uses_name_walk(ctx, target, in_lambda=in_lambda):
                return True
        return body_uses_name_walk(x.body, target, in_lambda=in_lambda)
    if isinstance(x, _Raise):
        return body_uses_name_walk(
            x.exc,
            target,
            in_lambda=in_lambda,
        ) or body_uses_name_walk(
            x.cause,
            target,
            in_lambda=in_lambda,
        )
    return False


def _function_body_uses_enclosing_value(fd, target, in_lambda):
    from pcc.frontends.python.codegen.hoist_boxing import function_local_bindings, scope_declared_names
    if (name_in(function_local_bindings(fd), target)
            or name_in(scope_declared_names(fd.body, True, False), target)):
        return False
    return body_uses_name_walk(fd.body, target, in_lambda=in_lambda)


def _class_body_uses_enclosing_value(body, target, in_lambda):
    from pcc.frontends.python.codegen.hoist_boxing import collect_scope_bindings, scope_declared_names
    if name_in(scope_declared_names(body, True, False), target):
        return False
    shadowed = (name_in(collect_scope_bindings(body), target)
                and not name_in(scope_declared_names(body, False, True), target))
    pending = list(body)
    while pending:
        node = pending.pop()
        if isinstance(node, _FuncDef):
            if not shadowed:
                if body_uses_name_walk(node.decorators, target, in_lambda=in_lambda):
                    return True
                for arg in node.args:
                    if body_uses_name_walk(arg.default, target, in_lambda=in_lambda):
                        return True
            # A method's lexical parent skips the class namespace.
            if _function_body_uses_enclosing_value(node, target, in_lambda):
                return True
        elif isinstance(node, _ClassDef):
            if not shadowed and body_uses_name_walk(node, target, in_lambda=in_lambda):
                return True
            if shadowed and _class_body_uses_enclosing_value(node.body, target, in_lambda):
                return True
        elif not shadowed:
            if body_uses_name_walk(node, target, in_lambda=in_lambda):
                return True
        elif isinstance(node, (_If, _While, _For, _With, _Try)):
            for field in ("body", "else_body", "finally_body"):
                pending.extend(ast_field_value(node, field, ()))
            for handler in ast_field_value(node, "handlers", ()):
                pending.extend(ast_field_value(handler, "body", ()))
    return False


def body_uses_name_as_value(stmts, target_name):
    """Return True if ``target_name`` appears as a non-Call reference."""
    for s in stmts:
        if isinstance(s, _FuncDef) and s.name == target_name:
            continue
        if body_uses_name_walk(s, target_name):
            return True
    return False


_HOIST_FAST_YIELD_NAMES = ("_yield", "_yield_from", "__yield__", "__yield_from__")


def _hoist_fast_expr_may_need(expr) -> bool:
    if expr is None:
        return False
    if isinstance(expr, _Lambda):
        return True
    if isinstance(expr, _Call):
        if (
            isinstance(expr.func, _Name)
            and expr.func.ident in _HOIST_FAST_YIELD_NAMES
        ):
            return True
        if _hoist_fast_expr_may_need(expr.func):
            return True
        for arg in expr.args:
            if _hoist_fast_expr_may_need(arg):
                return True
        for _key, value in expr.kwargs:
            if _hoist_fast_expr_may_need(value):
                return True
        return False
    if isinstance(expr, tuple):
        for item in expr:
            if _hoist_fast_expr_may_need(item):
                return True
        return False
    for slot in ast_field_names(expr):
        if slot in ("span", "ty", "annotation", "return_ty"):
            continue
        value = ast_field_value(expr, slot, None)
        if isinstance(value, tuple):
            for item in value:
                if _hoist_fast_expr_may_need(item):
                    return True
        elif _hoist_fast_expr_may_need(value):
            return True
    return False


def _hoist_fast_block_may_need(block) -> bool:
    for stmt in block:
        if _hoist_fast_stmt_may_need(stmt):
            return True
    return False


def _hoist_fast_stmt_may_need(stmt) -> bool:
    if _hoist_is_funcdef(stmt) or _hoist_is_classdef(stmt):
        return True
    for slot in ast_field_names(stmt):
        if slot in ("span", "annotation", "return_ty"):
            continue
        value = ast_field_value(stmt, slot, None)
        if slot in ("body", "else_body", "finally_body"):
            if _hoist_fast_block_may_need(value):
                return True
            continue
        if slot == "handlers":
            for handler in value:
                if _hoist_fast_expr_may_need(
                    ast_field_value(handler, "exc_type", None)
                ):
                    return True
                if _hoist_fast_block_may_need(
                    ast_field_value(handler, "body", ())
                ):
                    return True
            continue
        if isinstance(value, tuple):
            for item in value:
                if _hoist_fast_expr_may_need(item):
                    return True
        elif _hoist_fast_expr_may_need(value):
            return True
    return False


_COMPREHENSION_CALLS = ("_list_comp", "_dict_comp", "_set_comp", "_gen_comp")


def _comprehension_captures(node, inside) -> bool:
    """Whether a comprehension in ``node`` contains a lambda, which shares
    the comprehension's own cells (hoist_boxing.rewrite_comprehension_cells)."""
    if node is None or isinstance(node, (str, int, float, bool, bytes)):
        return False
    if isinstance(node, tuple):
        for item in node:
            if _comprehension_captures(item, inside):
                return True
        return False
    if isinstance(node, _Lambda):
        return inside or _comprehension_captures(node.body, False)
    if isinstance(node, _Call) and isinstance(node.func, _Name) and node.func.ident in _COMPREHENSION_CALLS:
        inside = True
    for slot in ast_field_names(node):
        if slot in ("span", "ty", "annotation", "return_ty"):
            continue
        if _comprehension_captures(ast_field_value(node, slot, None), inside):
            return True
    return False


def module_may_need_hoist_fast(stmts) -> bool:
    """Cheap pre-scan for modules that cannot need nested-def hoisting.

    The full hoist routine is intentionally feature-rich, but most modules
    have no nested function/class, lambda, or generator-yield sentinel inside
    a function body.  Skip constructing the heavier helper graph for those
    modules.
    """

    for stmt in stmts:
        if _hoist_is_funcdef(stmt):
            if _hoist_fast_block_may_need(ast_field_value(stmt, "body", ())):
                return True
            continue
        if _hoist_is_classdef(stmt):
            for item in ast_field_value(stmt, "body", ()):
                if _hoist_is_funcdef(item) and _hoist_fast_block_may_need(
                    ast_field_value(item, "body", ())
                ):
                    return True
                if not _hoist_is_funcdef(item) and _comprehension_captures(item, False):
                    return True
            continue
        if _comprehension_captures(stmt, False):
            return True
        # A definition in a block of a module-level compound statement.
        for slot in ("body", "else_body", "finally_body"):
            if module_may_need_hoist_fast(ast_field_value(stmt, slot, ())):
                return True
        for handler in ast_field_value(stmt, "handlers", ()):
            if module_may_need_hoist_fast(ast_field_value(handler, "body", ())):
                return True
    return False
