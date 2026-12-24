"""The syntax tree of the compiler's parser as CPython ``ast`` nodes.

CPython can run these, so tests compare what pcc's parser read with CPython's
reading of the same source without a build. Only the nodes that such tests
need are here; another one raises KeyError.
"""
from __future__ import annotations

import ast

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


def run(source, names):
    """``exec`` of ``source`` as the compiler's parser reads it."""
    module = ast.Module(_body(pp.parse(source, "case.py").body), [])
    exec(compile(ast.fix_missing_locations(module), "case.py", "exec", dont_inherit=True), names)


def evaluate(source, names):
    """``eval`` of the expression ``source``, read as a statement."""
    (statement,) = pp.parse(source, "case.py").body
    tree = ast.Expression(_value(statement.expr))
    return eval(compile(ast.fix_missing_locations(tree), "case.py", "eval", dont_inherit=True), names)


def _values(nodes):
    return [_value(node) for node in nodes]


def _value(node):
    return None if node is None else _EXPRESSIONS[type(node)](node)


def _constant(node):
    text = "".join(part if is_raw else decode_escapes(part, type(node) is pp._Bytes) for part, is_raw in node.parts)
    return ast.Constant(text.encode("latin-1") if type(node) is pp._Bytes else text)


def _boolean(node):
    values = []
    for index, value in enumerate(node.values):
        previous = node.values[index - 1] if index else None
        if type(value) is type(previous) is pp._Compare and value.lhs is previous.rhs:
            # ``a < b < c`` is ``a < b and b < c`` with one node for ``b``.
            values[-1].ops.append(_COMPARE[value.op]())
            values[-1].comparators.append(_value(value.rhs))
        else:
            values.append(_value(value))
    return values[0] if len(values) == 1 else ast.BoolOp(ast.And() if node.op == "and" else ast.Or(), values)


def _call(node):
    arguments, keywords = _arguments(node.args)
    return ast.Call(_value(node.func), arguments, keywords)


def _arguments(nodes):
    arguments, keywords = [], []
    for node in nodes:
        if type(node) is tuple:
            keywords.append(ast.keyword(node[1], _value(node[2])))
        elif type(node) is pp._Starred and node.is_kw:
            keywords.append(ast.keyword(None, _value(node.value)))
        else:
            arguments.append(_value(node))
    return arguments, keywords


def _comprehension(node):
    clauses = [ast.comprehension(_target(target), _value(iterable), _values(conditions), 0)
               for target, iterable, conditions in node.generators]
    if node.kind == "dict":
        return ast.DictComp(_value(node.elt[0]), _value(node.elt[1]), clauses)
    kind = {"list": ast.ListComp, "set": ast.SetComp, "gen": ast.GeneratorExp}[node.kind]
    return kind(_value(node.elt), clauses)


def _formatted(node):
    parts = []
    for part in node.parts:
        if type(part) is pp._FStringText:
            parts.append(ast.Constant(part.text if part.is_raw else decode_escapes(part.text, False)))
        elif type(part) is pp._FStringFormat:
            spec = part.spec
            if spec is not None:
                spec = _formatted(spec) if type(spec) is pp._FString else ast.JoinedStr([ast.Constant(spec)])
            parts.append(ast.FormattedValue(_value(part.expr), ord(part.conversion or "\0") or -1, spec))
        else:
            parts.append(ast.FormattedValue(_value(part), -1, None))
    return ast.JoinedStr(parts)


def _parameters(params):
    out = ast.arguments([], [], None, [], [], None, [])
    for kind, name, annotation, default in params:
        parameter = ast.arg(name, _value(annotation)) if name else None
        if kind == "*args":
            out.vararg = parameter
        elif kind == "**kwargs":
            out.kwarg = parameter
        elif kind == "kw_only":
            out.kwonlyargs.append(parameter)
            out.kw_defaults.append(_value(default))
        else:
            {"pos": out.args, "pos_only": out.posonlyargs}[kind].append(parameter)
            if default is not None:
                out.defaults.append(_value(default))
    return out


_EXPRESSIONS = {
    pp._Name: lambda node: ast.Constant(...) if node.ident == "..." else ast.Name(node.ident, _LOAD),
    pp._Num: lambda node: ast.Constant(int(node.text, 0) if node.is_int else float(node.text)),
    pp._ComplexNum: lambda node: ast.Constant(complex(0.0, float(node.text))),
    pp._Bool: lambda node: ast.Constant(node.value),
    pp._None: lambda node: ast.Constant(None),
    pp._Str: _constant,
    pp._Bytes: _constant,
    pp._FString: _formatted,
    pp._Attr: lambda node: ast.Attribute(_value(node.obj), node.name, _LOAD),
    pp._Subscript: lambda node: ast.Subscript(_value(node.obj), _value(node.idx), _LOAD),
    pp._Slice: lambda node: ast.Slice(_value(node.lo), _value(node.hi), _value(node.step)),
    pp._Call: _call,
    pp._Starred: lambda node: ast.Starred(_value(node.value), _LOAD),
    pp._BinOp: lambda node: ast.BinOp(_value(node.lhs), _BINARY[node.op](), _value(node.rhs)),
    pp._UnaryOp: lambda node: ast.UnaryOp(_UNARY[node.op](), _value(node.operand)),
    pp._Compare: lambda node: ast.Compare(_value(node.lhs), [_COMPARE[node.op]()], [_value(node.rhs)]),
    pp._BoolOp: _boolean,
    pp._Ternary: lambda node: ast.IfExp(_value(node.cond), _value(node.then_expr), _value(node.else_expr)),
    pp._Tuple: lambda node: ast.Tuple(_values(node.elems), _LOAD),
    pp._List: lambda node: ast.List(_values(node.elems), _LOAD),
    pp._Set: lambda node: ast.Set(_values(node.elems)),
    pp._Dict: lambda node: ast.Dict(_values(node.keys), _values(node.values)),
    pp._Comp: _comprehension,
    pp._Lambda: lambda node: ast.Lambda(_parameters(node.params), _value(node.body)),
    pp._Assign: lambda node: ast.NamedExpr(ast.Name(node.target.ident, _STORE), _value(node.value)),
    pp._Yield: lambda node: ast.YieldFrom(_value(node.value)) if node.is_from else ast.Yield(_value(node.value)),
}


def _target(node, context=_STORE):
    if type(node) is str:
        return ast.Name(node, context)
    out = _value(node)
    pending = [out]
    while pending:
        inner = pending.pop()
        inner.ctx = context
        pending.extend(getattr(inner, "elts", ()))
        if type(inner) is ast.Starred:
            pending.append(inner.value)
    return out


def _body(nodes):
    return [_STATEMENTS[type(node)](node) for node in nodes]


def _chain(node):
    """The targets and then the value of ``a = b = value``."""
    return _chain(node.target) + _chain(node.value) if type(node) is pp._Assign else [node]


def _assign(node):
    if node.annotation is not None:
        value = _value(node.value) if node.has_value else None
        return ast.AnnAssign(_target(node.target), _value(node.annotation), value, int(type(node.target) is pp._Name))
    parts = _chain(node)
    return ast.Assign([_target(target) for target in parts[:-1]], _value(parts[-1]))


def _function(node):
    kind = ast.AsyncFunctionDef if node.is_async else ast.FunctionDef
    return kind(node.name, _parameters(node.params), _body(node.body), _values(node.decorators or ()),
                _value(node.returns), None, [])


def _class(node):
    bases, keywords = _arguments(node.bases)
    return ast.ClassDef(node.name, bases, keywords, _body(node.body), _values(node.decorators or ()), [])


def _loop(node):
    return ast.For(_target(node.target), _value(node.iter), _body(node.body), _body(node.else_body))


def _try(node):
    handlers = [ast.ExceptHandler(_value(kind), name, _body(body)) for kind, name, body in node.handlers]
    return ast.Try(_body(node.body), handlers, _body(node.else_body), _body(node.finally_body))


def _with(node):
    items = [ast.withitem(_value(context), None if target is None else _target(target))
             for context, target in node.items]
    return ast.With(items, _body(node.body))


def _aliases(names):
    return [ast.alias(name, other) for name, other in names]


_STATEMENTS = {
    pp._Pass: lambda node: ast.Pass(),
    pp._Break: lambda node: ast.Break(),
    pp._Continue: lambda node: ast.Continue(),
    pp._Expr: lambda node: ast.Expr(_value(node.expr)),
    pp._Assign: _assign,
    pp._AugAssign: lambda node: ast.AugAssign(_target(node.target), _BINARY[node.op[:-1]](), _value(node.value)),
    pp._Return: lambda node: ast.Return(_value(node.value)),
    pp._Raise: lambda node: ast.Raise(_value(node.exc), _value(node.cause)),
    pp._Assert: lambda node: ast.Assert(_value(node.test), _value(node.msg)),
    pp._Del: lambda node: ast.Delete([_target(target, _DELETE) for target in node.targets]),
    pp._Global: lambda node: ast.Global(node.names),
    pp._Nonlocal: lambda node: ast.Nonlocal(node.names),
    pp._If: lambda node: ast.If(_value(node.cond), _body(node.body), _body(node.else_body)),
    pp._While: lambda node: ast.While(_value(node.cond), _body(node.body), _body(node.else_body)),
    pp._For: _loop,
    pp._Try: _try,
    pp._With: _with,
    pp._FuncDef: _function,
    pp._ClassDef: _class,
    pp._Import: lambda node: ast.Import(_aliases(node.names)),
    pp._ImportFrom: lambda node: ast.ImportFrom(node.module or None, _aliases(node.names), node.level),
}
