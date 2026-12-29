"""Async generators and asynchronous comprehensions as ordinary functions.

An ``async def`` function that yields (PEP 525) becomes an ordinary function
that returns the generator object of the owned module ``_pcc_async``. Its
statements move into a nested coroutine, called with the same arguments, whose
yields pass a marked value out of it; the object drives that coroutine.

A comprehension with an async clause or an await (PEP 530) becomes a nested
function, defined before the statement that uses it. The function receives the
outermost iterable, which the enclosing scope evaluates; the use awaits a list,
set or dict and takes the generator object of a generator expression.
"""

from __future__ import annotations

from dataclasses import replace

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.builtin_function_values import (
    ASYNC_GENERATOR_HELPER, ASYNC_YIELD_HELPER, builtin_helper_definition, global_names, walrus_target_names,
)
from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_names, _py_ast_field_value, _py_ast_node_replace

# The parser spells the iterable of an ``async for`` clause this way.
ASYNC_CLAUSE = "__async_iter__"

_COMPREHENSION_NAMES = {
    "_list_comp": "<listcomp>",
    "_set_comp": "<setcomp>",
    "_dict_comp": "<dictcomp>",
    "_gen_comp": "<genexpr>",
}
_BLOCK_FIELDS = ("body", "else_body", "finally_body")
_SKIPPED_FIELDS = ("span", "ty", "annotation", "return_ty")
_HIDDEN = "__pcc_async_"
# The function that runs the body of an async generator.
ASYNC_GENERATOR_BODY = _HIDDEN + "body_"


def _sentinel(node) -> str:
    """The name a call names as its callee, or ''."""
    if isinstance(node, pa.Call) and isinstance(node.func, pa.Name):
        return node.func.ident
    return ""


def _is_leaf(node) -> bool:
    return node is None or isinstance(node, (str, int, float, bool, bytes, complex))


def _awaits(node) -> bool:
    """Whether evaluating ``node`` awaits in the scope that evaluates it."""
    if _is_leaf(node) or isinstance(node, pa.Lambda):
        return False
    if isinstance(node, tuple):
        for item in node:
            if _awaits(item):
                return True
        return False
    name = _sentinel(node)
    if name == "__await__":
        return True
    if name in _COMPREHENSION_NAMES:
        if name != "_gen_comp" and _is_async(node):
            return True
        return _awaits(node.args[1].args[1])
    for field in _py_ast_field_names(node):
        if field not in _SKIPPED_FIELDS and _awaits(_py_ast_field_value(node, field, None)):
            return True
    return False


def _own_parts(comprehension) -> list:
    """What a comprehension evaluates in its own scope."""
    parts = [comprehension.args[0]]
    first = True
    for clause in comprehension.args[1:]:
        parts.append(clause.args[0])
        if not first:
            parts.append(clause.args[1])
        parts.append(clause.args[2])
        first = False
    return parts


def _is_async(comprehension) -> bool:
    for clause in comprehension.args[1:]:
        if _sentinel(clause.args[1]) == ASYNC_CLAUSE:
            return True
    for part in _own_parts(comprehension):
        if _awaits(part):
            return True
    return False


def _needs_function(comprehension) -> bool:
    """Async, or around something that becomes a function in its scope."""
    if _is_async(comprehension):
        return True
    for part in _own_parts(comprehension):
        if _defines(part):
            return True
    return False


def _defines(node) -> bool:
    """Whether a part of ``node`` becomes a function of its own."""
    if _is_leaf(node):
        return False
    if isinstance(node, tuple):
        for item in node:
            if _defines(item):
                return True
        return False
    if _sentinel(node) in _COMPREHENSION_NAMES and _needs_function(node):
        return True
    for field in _py_ast_field_names(node):
        if field not in _SKIPPED_FIELDS and _defines(_py_ast_field_value(node, field, None)):
            return True
    return False


class _Function:
    """What the statements of the function being lowered contain."""

    def __init__(self, definition) -> None:
        self.definition = definition
        self.yields = False
        self.returns_value = False


class _AsyncFunctions:
    def __init__(self, filename: str) -> None:
        self.filename = filename
        self.serial = 0
        # Functions to define before the statement being lowered.
        self.pending: list = []
        self.functions: list = []
        self.uses_generators = False

    def name(self, role: str) -> str:
        self.serial += 1
        return _HIDDEN + role + "_" + str(self.serial)

    def error(self, span, message: str) -> SyntaxError:
        return SyntaxError(self.filename + ":" + str(span.line) + ": " + message)

    def read(self, span, name: str):
        return pa.Name(span=span, ty=pa.DynType(name="dyn"), ident=name)

    def call(self, span, function, args):
        return pa.Call(span=span, ty=pa.DynType(name="dyn"), func=function, args=args, kwargs=())

    def assign(self, span, target, value):
        return pa.Assign(span=span, targets=(target,), value=value)

    def statements(self, body) -> tuple:
        out: list = []
        for stmt in body:
            saved = self.pending
            self.pending = []
            lowered = self.statement(stmt)
            out.extend(self.pending)
            self.pending = saved
            out.append(lowered)
        return tuple(out)

    def statement(self, stmt):
        if isinstance(stmt, pa.FuncDef):
            return self.function(stmt)
        if isinstance(stmt, pa.Return) and stmt.value is not None and self.functions:
            self.functions[-1].returns_value = True
        changes = {}
        for field in _py_ast_field_names(stmt):
            if field in _SKIPPED_FIELDS:
                continue
            value = _py_ast_field_value(stmt, field, None)
            if field in _BLOCK_FIELDS:
                changes[field] = self.statements(value)
            elif field == "handlers":
                handlers = []
                for handler in value:
                    handlers.append(_py_ast_node_replace(handler, {
                        "exc_type": self.expression(handler.exc_type),
                        "body": self.statements(handler.body),
                    }))
                changes[field] = tuple(handlers)
            else:
                lowered = self.expression(value)
                if lowered is not value:
                    changes[field] = lowered
        if not changes:
            return stmt
        return _py_ast_node_replace(stmt, changes)

    def expression(self, node):
        """``node`` with its yields marked and its functions taken out."""
        if _is_leaf(node):
            return node
        if isinstance(node, tuple):
            items = []
            changed = False
            for item in node:
                lowered = self.expression(item)
                if lowered is not item:
                    changed = True
                items.append(lowered)
            return tuple(items) if changed else node
        if isinstance(node, pa.Lambda) and _defines(node.body):
            name = self.name("lambda")
            self.pending.append(self.function(pa.FuncDef(
                span=node.span, name=name, args=node.params, return_ty=None,
                body=(pa.Return(span=node.span, value=node.body),), source_name="<lambda>",
            )))
            return self.read(node.span, name)
        name = _sentinel(node)
        if name in _COMPREHENSION_NAMES and _needs_function(node):
            return self.comprehension(node, name)
        if name in ("_yield", "_yield_from") and self.functions and self.functions[-1].definition.is_async:
            return self.marked_yield(node, name)
        changes = {}
        for field in _py_ast_field_names(node):
            if field in _SKIPPED_FIELDS:
                continue
            value = _py_ast_field_value(node, field, None)
            lowered = self.expression(value)
            if lowered is not value:
                changes[field] = lowered
        if not changes:
            return node
        return _py_ast_node_replace(node, changes)

    def marked_yield(self, node, name: str):
        if name == "_yield_from":
            raise self.error(node.span, "'yield from' inside async function")
        self.functions[-1].yields = True
        self.uses_generators = True
        value = pa.NoneLit(span=node.span, ty=pa.NoneType(name="None"))
        if node.args:
            value = self.expression(node.args[0])
        # Keep the ordinary wrapper for targets or layouts that decline the
        # checked representation. A source call of the same name is distinct.
        marked = pa.Call(span=node.span, ty=pa.DynType(name="dyn"),
                         func=self.read(node.span, ASYNC_YIELD_HELPER), args=(value,),
                         kwargs=(), builtin_callee=True)
        return self.call(node.span, node.func, (marked,))

    def function(self, definition):
        args = self.expression(definition.args)
        decorators = self.expression(definition.decorators)
        found = _Function(definition)
        self.functions.append(found)
        body = self.statements(definition.body)
        self.functions.pop()
        definition = _py_ast_node_replace(definition, {"args": args, "decorators": decorators, "body": body})
        if not found.yields:
            return definition
        if found.returns_value:
            raise self.error(definition.span, "'return' with value in async generator")
        return self.generator(definition)

    def generator(self, definition):
        span = definition.span
        body = definition.body
        documentation = ()
        if isinstance(body[0], pa.ExprStmt) and isinstance(body[0].expr, pa.StrLit):
            documentation = body[:1]
            body = body[1:]
        parameters = []
        arguments = []
        for arg in definition.args:
            if arg.name:
                parameters.append(pa.Arg(name=arg.name, annotation=None, default=None, kind="pos"))
                arguments.append(self.read(span, arg.name))
        name = self.name("body")
        title = definition.source_name or definition.name
        inner = pa.FuncDef(
            span=span, name=name, args=tuple(parameters), return_ty=None, body=body,
            is_async=True, source_name=title,
        )
        # A direct async call binds the arguments without running the body.
        # Passing a function value here would rebuild its Python signature
        # and make the first resume unpack and bind the same arguments again.
        coroutine = self.call(span, self.read(span, name), tuple(arguments))
        made = self.call(span, self.read(span, ASYNC_GENERATOR_HELPER), (
            coroutine,
            pa.StrLit(span=span, ty=pa.StrType(name="str"), value=title),
        ))
        return _py_ast_node_replace(definition, {
            "is_async": False, "return_ty": None, "has_return_annotation": False,
            "body": documentation + (inner, pa.Return(span=span, value=made)),
        })

    def comprehension(self, node, kind: str):
        span = node.span
        element = node.args[0]
        clauses = node.args[1:]
        result = self.read(span, _HIDDEN + "result")
        if kind == "_gen_comp":
            body = (pa.ExprStmt(span=span, expr=self.call(span, self.read(span, "_yield"), (element,))),)
        elif kind == "_dict_comp":
            # The key is evaluated before the value (PEP 572).
            key = self.read(span, _HIDDEN + "key")
            slot = pa.Subscript(span=span, ty=pa.DynType(name="dyn"), obj=result, idx=key)
            body = (self.assign(span, key, element.elems[0]), self.assign(span, slot, element.elems[1]))
        else:
            method = pa.Attr(span=span, ty=pa.DynType(name="dyn"), obj=result,
                             name="append" if kind == "_list_comp" else "add")
            body = (pa.ExprStmt(span=span, expr=self.call(span, method, (element,))),)
        source = None
        index = len(clauses) - 1
        while index >= 0:
            target, iterable, conditions = clauses[index].args
            position = len(conditions.elems) - 1
            while position >= 0:
                body = (pa.If(span=span, cond=conditions.elems[position], body=body),)
                position -= 1
            waits = _sentinel(iterable) == ASYNC_CLAUSE
            if waits:
                iterable = iterable.args[0]
            if index == 0:
                source = iterable
                iterable = self.read(span, _HIDDEN + "source")
            # A loop's hidden variables are named after its position.
            position = replace(span, col=span.col + index)
            body = (pa.For(span=position, target=target, iter=iterable, body=body, is_async=waits),)
            index -= 1
        if kind != "_gen_comp":
            if kind == "_list_comp":
                empty = pa.ListExpr(span=span, ty=pa.DynType(name="dyn"), elems=())
            elif kind == "_dict_comp":
                empty = pa.DictExpr(span=span, ty=pa.DynType(name="dyn"), pairs=())
            else:
                empty = self.call(span, self.read(span, "set"), ())
            body = (self.assign(span, result, empty),) + body + (pa.Return(span=span, value=result),)
        waits = _is_async(node)
        if waits and kind != "_gen_comp" and not (self.functions and self.functions[-1].definition.is_async):
            raise self.error(span, "asynchronous comprehension outside of an asynchronous function")
        name = self.name("comprehension")
        self.pending.append(self.function(pa.FuncDef(
            span=span, name=name,
            args=(pa.Arg(name=_HIDDEN + "source", annotation=None, default=None, kind="pos"),),
            return_ty=None, body=self.outer_bindings(span, _own_parts(node)) + body,
            is_async=waits, source_name=_COMPREHENSION_NAMES[kind],
        )))
        value = self.call(span, self.read(span, name), (self.expression(source),))
        if waits and kind != "_gen_comp":
            value = self.call(span, self.read(span, "__await__"), (value,))
        return value

    def outer_bindings(self, span, parts) -> tuple:
        """The declaration of the names ``:=`` binds in the enclosing scope."""
        names = walrus_target_names(parts)
        if not names:
            return ()
        declared: set = set()
        if self.functions:
            global_names(self.functions[-1].definition.body, declared)
        inner = tuple(sorted(name for name in names if self.functions and name not in declared))
        shared = tuple(sorted(name for name in names if name not in inner))
        out = []
        if shared:
            out.append(pa.Global(span=span, names=shared))
        if inner:
            out.append(pa.Nonlocal(span=span, names=inner))
            # No other statement may bind them there. This one never runs.
            never = pa.BoolLit(span=span, ty=pa.BoolType(name="bool"), value=False)
            none = pa.NoneLit(span=span, ty=pa.NoneType(name="None"))
            self.pending.append(pa.If(span=span, cond=never, body=tuple(
                self.assign(span, self.read(span, name), none) for name in inner)))
        return tuple(out)


def lower_async_generators(module, filename):
    """``module`` without async generators and asynchronous comprehensions."""
    lowering = _AsyncFunctions(filename)
    body = lowering.statements(module.body)
    if lowering.uses_generators:
        body = (builtin_helper_definition(ASYNC_GENERATOR_HELPER),
                builtin_helper_definition(ASYNC_YIELD_HELPER)) + body
    return _py_ast_node_replace(module, {"body": body})
