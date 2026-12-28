"""The syntax tree of the compiler's parser as CPython ``ast`` nodes.

CPython can run these, so tests compare what pcc's parser read with CPython's
reading of the same source without a build. Only the nodes that such tests
need are here; another one raises KeyError.
"""
from __future__ import annotations

import ast

from pcc.frontends.python import py_parse as pp
from pcc.frontends.python.parser_expression_ast import (
    _BINARY,
    _DELETE,
    _arguments,
    _parameters,
    _target,
    _values,
    expression_ast as _value,
)


def run(source, names):
    """``exec`` of ``source`` as the compiler's parser reads it."""
    module = ast.Module(_body(pp.parse(source, "case.py").body), [])
    exec(compile(ast.fix_missing_locations(module), "case.py", "exec", dont_inherit=True), names)


def evaluate(source, names):
    """``eval`` of the expression ``source``, read as a statement."""
    (statement,) = pp.parse(source, "case.py").body
    tree = ast.Expression(_value(statement.expr))
    return eval(compile(ast.fix_missing_locations(tree), "case.py", "eval", dont_inherit=True), names)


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
