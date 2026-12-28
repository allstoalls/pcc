"""Translate parsed expressions to Python AST nodes, without executing them.

Postponed annotations and the parser's executable differential use this
projection. The compiler's own _ast module provides the classes on pcc1.
Keep the expression syntax here, before lowering turns it into helper calls.
"""

from __future__ import annotations

import _ast as ast

from pcc.frontends.python import py_parse as pp
from pcc.frontends.python.string_escapes import decode_escapes

_BINARY = {
    "+": ast.Add, "-": ast.Sub, "*": ast.Mult, "/": ast.Div, "//": ast.FloorDiv, "%": ast.Mod,
    "**": ast.Pow, "@": ast.MatMult, "<<": ast.LShift, ">>": ast.RShift, "&": ast.BitAnd,
    "|": ast.BitOr, "^": ast.BitXor,
}
_COMPARE = {
    "==": ast.Eq, "!=": ast.NotEq, "<": ast.Lt, "<=": ast.LtE, ">": ast.Gt, ">=": ast.GtE,
    "is": ast.Is, "is not": ast.IsNot, "in": ast.In, "not in": ast.NotIn,
}
_UNARY = {"-": ast.USub, "+": ast.UAdd, "~": ast.Invert, "not": ast.Not}
_LOAD, _STORE, _DELETE = ast.Load(), ast.Store(), ast.Del()


def _values(nodes):
    return [expression_ast(node) for node in nodes]


def expression_ast(node):
    if node is None:
        return None
    project = _EXPRESSIONS.get(type(node))
    if project is None:
        raise NotImplementedError(
            "PCC-PY-FUNCTION-ANNOTATIONS-UNIMPLEMENTED: the source text of a "
            + type(node).__name__ + " annotation under 'from __future__ import annotations'"
        )
    return project(node)


def _constant(node):
    text = "".join(part if is_raw else decode_escapes(part, type(node) is pp._Bytes) for part, is_raw in node.parts)
    return ast.Constant(text.encode("latin-1") if type(node) is pp._Bytes else text)


def _boolean(node):
    if node.op == "chain":
        return ast.Compare(expression_ast(node.values[0].lhs),
                           [_COMPARE[part.op]() for part in node.values],
                           [expression_ast(part.rhs) for part in node.values])
    return ast.BoolOp(ast.And() if node.op == "and" else ast.Or(), _values(node.values))


def _call(node):
    arguments, keywords = _arguments(node.args)
    return ast.Call(expression_ast(node.func), arguments, keywords)


def _arguments(nodes):
    arguments, keywords = [], []
    for node in nodes:
        if type(node) is tuple:
            keywords.append(ast.keyword(node[1], expression_ast(node[2])))
        elif type(node) is pp._Starred and node.is_kw:
            keywords.append(ast.keyword(None, expression_ast(node.value)))
        else:
            arguments.append(expression_ast(node))
    return arguments, keywords


def _comprehension(node):
    clauses = []
    for target, iterable, conditions in node.generators:
        asynchronous = (type(iterable) is pp._Call and type(iterable.func) is pp._Name
                        and iterable.func.ident == "__async_iter__")
        if asynchronous:
            iterable = iterable.args[0]
        clauses.append(ast.comprehension(_target(target), expression_ast(iterable), _values(conditions), int(asynchronous)))
    if node.kind == "dict":
        if isinstance(node.elt, pp._DictCompElt):
            key, value = node.elt.key, node.elt.value
        elif isinstance(node.elt, pp._Tuple):
            key, value = node.elt.elems
        else:
            key, value = node.elt
        return ast.DictComp(expression_ast(key), expression_ast(value), clauses)
    kind = {"list": ast.ListComp, "set": ast.SetComp, "gen": ast.GeneratorExp}[node.kind]
    return kind(expression_ast(node.elt), clauses)


def _formatted(node):
    parts = []
    for part in node.parts:
        if type(part) is pp._FStringText:
            parts.append(ast.Constant(part.text if part.is_raw else decode_escapes(part.text, False)))
        elif type(part) is pp._FStringFormat or type(part) is pp._TStringField:
            spec = part.spec
            if spec is not None:
                spec = _formatted(spec) if type(spec) is pp._FString else ast.JoinedStr([ast.Constant(spec)])
            conversion = ord(part.conversion) if part.conversion else -1
            if type(part) is pp._TStringField:
                parts.append(ast.Interpolation(expression_ast(part.expr), part.source, conversion, spec))
            else:
                parts.append(ast.FormattedValue(expression_ast(part.expr), conversion, spec))
        else:
            parts.append(ast.FormattedValue(expression_ast(part), -1, None))
    if type(node) is pp._TString:
        return ast.TemplateStr(parts)
    return ast.JoinedStr(parts)


def _parameters(params):
    out = ast.arguments([], [], None, [], [], None, [])
    for kind, name, annotation, default in params:
        if kind in ("pos-only-sep", "kwonly-sep"):
            continue
        parameter = ast.arg(name, expression_ast(annotation), None)
        if kind == "*args":
            out.vararg = parameter
        elif kind == "**kwargs":
            out.kwarg = parameter
        elif kind == "kw_only":
            out.kwonlyargs.append(parameter)
            out.kw_defaults.append(expression_ast(default))
        else:
            if kind == "pos_only":
                out.posonlyargs.append(parameter)
            else:
                out.args.append(parameter)
            if default is not None:
                out.defaults.append(expression_ast(default))
    return out


_EXPRESSIONS = {
    pp._Name: lambda node: ast.Constant(...) if node.ident == "..." else ast.Name(node.ident, _LOAD),
    pp._Num: lambda node: ast.Constant(int(node.text.replace("_", ""), 0) if node.is_int
                                      else float(node.text.replace("_", ""))),
    pp._ComplexNum: lambda node: ast.Constant(complex(0.0, float(node.text.replace("_", "")))),
    pp._Bool: lambda node: ast.Constant(node.value),
    pp._None: lambda node: ast.Constant(None),
    pp._Str: _constant,
    pp._Bytes: _constant,
    pp._FString: _formatted,
    pp._TString: _formatted,
    pp._Await: lambda node: ast.Await(expression_ast(node.value)),
    pp._Attr: lambda node: ast.Attribute(expression_ast(node.obj), node.name, _LOAD),
    pp._Subscript: lambda node: ast.Subscript(expression_ast(node.obj), expression_ast(node.idx), _LOAD),
    pp._Slice: lambda node: ast.Slice(expression_ast(node.lo), expression_ast(node.hi), expression_ast(node.step)),
    pp._Call: _call,
    pp._Starred: lambda node: ast.Starred(expression_ast(node.value), _LOAD),
    pp._BinOp: lambda node: ast.BinOp(expression_ast(node.lhs), _BINARY[node.op](), expression_ast(node.rhs)),
    pp._UnaryOp: lambda node: ast.UnaryOp(_UNARY[node.op](), expression_ast(node.operand)),
    pp._Compare: lambda node: ast.Compare(expression_ast(node.lhs), [_COMPARE[node.op]()], [expression_ast(node.rhs)]),
    pp._BoolOp: _boolean,
    pp._Ternary: lambda node: ast.IfExp(expression_ast(node.cond), expression_ast(node.then_expr), expression_ast(node.else_expr)),
    pp._Tuple: lambda node: ast.Tuple(_values(node.elems), _LOAD),
    pp._List: lambda node: ast.List(_values(node.elems), _LOAD),
    pp._Set: lambda node: ast.Set(_values(node.elems)),
    pp._Dict: lambda node: ast.Dict(_values(node.keys), _values(node.values)),
    pp._Comp: _comprehension,
    pp._Lambda: lambda node: ast.Lambda(_parameters(node.params), expression_ast(node.body)),
    pp._Assign: lambda node: ast.NamedExpr(ast.Name(node.target.ident, _STORE), expression_ast(node.value)),
    pp._Yield: lambda node: ast.YieldFrom(expression_ast(node.value)) if node.is_from else ast.Yield(expression_ast(node.value)),
}


def _target(node, context=_STORE):
    if type(node) is str:
        return ast.Name(node, context)
    out = expression_ast(node)
    pending = [out]
    while pending:
        inner = pending.pop()
        inner.ctx = context
        pending.extend(getattr(inner, "elts", ()))
        if type(inner) is ast.Starred:
            pending.append(inner.value)
    return out
