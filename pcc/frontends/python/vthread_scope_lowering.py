"""``with vt.scope() as s:`` in terms of the owned ``_pcc_vthread_scope`` module.

The end of the block waits for the scope's tasks, so it must be able to park.
An ``__exit__`` that the ``with`` machinery calls cannot; a call of a known
function can. The statement therefore becomes::

    m = Scope(timeout)
    e = None
    s = m
    try:
        BODY
    except as c:
        e = c
    finally:
        finish(m, e)
        if e is not None:
            raise e

``finish`` waits and raises the scope's own error; it returns when the block
ends as BODY did. The hidden names hold a ``$``, which no source name can.

A task's ``result()`` may wait as well, but no annotation proves which objects
are tasks. A function with a scope therefore calls ``result(x)`` of that module
for ``x.result()``; it behaves the same for every other object. Elsewhere
``task.result()`` stays an ordinary method call.

A lambda cannot park either. ``s.spawn(lambda: f(x))`` therefore becomes a
``def`` before the statement and ``s.spawn`` of its name.

Only a call through a name bound by nothing but its import of
``pcc.virtual_thread`` is rewritten. Code generation rejects every other use of
``scope`` (native_virtual_thread), so none is left to fail at run time.
"""

from dataclasses import replace

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.pipeline_ast_wire import (
    _py_ast_field_names, _py_ast_field_value, _py_ast_node_replace,
)

SCOPE_MODULE = "_pcc_vthread_scope"
_SCOPE_CLASS = "__pcc_scope$class"
_FINISH = "__pcc_scope$finish"
_RESULT = "__pcc_scope$result"
# A function's name becomes part of its symbol, so this one holds no ``$``.
_LAMBDA = "__pcc_scope_lambda_"
_COMPREHENSIONS = ("_list_comp", "_set_comp", "_dict_comp", "_gen_comp")


def _imports_vthread(body) -> bool:
    for stmt in body:
        if isinstance(stmt, pa.ImportFrom):
            if stmt.level == 0 and (
                stmt.module == "pcc.virtual_thread" or stmt.module == "pcc"
            ):
                return True
        elif isinstance(stmt, pa.Import):
            for module_name, _alias in stmt.names:
                if module_name == "pcc.virtual_thread":
                    return True
        elif isinstance(stmt, (pa.FuncDef, pa.ClassDef, pa.With)):
            if _imports_vthread(stmt.body):
                return True
        elif isinstance(stmt, (pa.If, pa.While, pa.For)):
            if _imports_vthread(stmt.body) or _imports_vthread(stmt.else_body):
                return True
        elif isinstance(stmt, pa.Try):
            if (_imports_vthread(stmt.body) or _imports_vthread(stmt.else_body)
                    or _imports_vthread(stmt.finally_body)):
                return True
            for handler in stmt.handlers:
                if _imports_vthread(handler.body):
                    return True
    return False


def _has_yield(fd) -> bool:
    from pcc.frontends.python.codegen.generator_lowering import funcdef_has_source_yield
    return funcdef_has_source_yield(fd)


def _imported_names(node, names) -> None:
    """Collect every name that an import statement in ``node`` binds."""
    if isinstance(node, tuple):
        for item in node:
            _imported_names(item, names)
    elif isinstance(node, (pa.Import, pa.ImportFrom)):
        for name, alias in node.names:
            names.add(alias or name.split(".")[0])
    elif isinstance(node, (pa.Stmt, pa.ExceptHandler)):
        for field in _py_ast_field_names(node):
            if field != "span":
                _imported_names(_py_ast_field_value(node, field), names)


def _map_children(node, visit):
    """``node`` with ``visit`` applied to each part; itself if none changed."""
    if isinstance(node, tuple):
        items = [visit(item) for item in node]
        for index in range(len(items)):
            if items[index] is not node[index]:
                return tuple(items)
        return node
    if not isinstance(node, (pa.Stmt, pa.Expr, pa.ExceptHandler)):
        return node
    changes = {}
    for field in _py_ast_field_names(node):
        if field == "span" or field == "ty":
            continue
        value = _py_ast_field_value(node, field)
        changed = visit(value)
        if changed is not value:
            changes[field] = changed
    return _py_ast_node_replace(node, changes) if changes else node


class _SpawnedLambdas:
    """Turn the lambdas that one statement spawns into functions before it."""

    def __init__(self, serial):
        self.serial = serial
        self.functions = []

    def rewrite(self, node):
        if isinstance(node, (pa.Lambda, pa.FuncDef, pa.ClassDef)):
            return node
        if (isinstance(node, pa.Call) and isinstance(node.func, pa.Name)
                and node.func.ident in _COMPREHENSIONS):
            # The lambda may read the comprehension's own names.
            return node
        node = _map_children(node, self.rewrite)
        if (isinstance(node, pa.Call) and isinstance(node.func, pa.Attr)
                and node.func.name == "spawn" and node.args
                and isinstance(node.args[0], pa.Lambda)
                and self.defaults_are_plain(node.args[0])):
            function = node.args[0]
            dyn = pa.DynType(name="dyn")
            name = _LAMBDA + str(self.serial + len(self.functions))
            self.functions.append(pa.FuncDef(
                span=function.span, name=name, return_ty=dyn,
                args=tuple([param if param.annotation is not None else replace(param, annotation=dyn)
                            for param in function.params]),
                body=(pa.Return(span=function.span, value=function.body),)))
            node = replace(node, args=(
                pa.Name(span=function.span, ty=dyn, ident=name),) + tuple(node.args[1:]))
        return node

    def defaults_are_plain(self, function):
        # Evaluating these earlier in the statement makes no difference.
        for param in function.params:
            if not (param.default is None or isinstance(param.default, (
                    pa.Name, pa.IntLit, pa.StrLit, pa.BoolLit, pa.NoneLit, pa.FloatLit))):
                return False
        return True


class _TaskResults:
    """Rewrite ``x.result()`` in the body of a function with a scope."""

    def __init__(self, module):
        # Attributes of a module and of ``super()`` need their own call form.
        self.fixed = {"super"}
        _imported_names(module.body, self.fixed)

    def is_task_result(self, node):
        if not (isinstance(node, pa.Call) and isinstance(node.func, pa.Attr)
                and node.func.name == "result" and not node.args and not node.kwargs):
            return False
        root = node.func.obj
        while isinstance(root, pa.Attr):
            root = root.obj
        if isinstance(root, pa.Call) and root is node.func.obj:
            root = root.func
        return not (isinstance(root, pa.Name) and root.ident in self.fixed)

    def rewrite(self, node):
        if isinstance(node, (pa.Lambda, pa.ClassDef)):
            return node
        if isinstance(node, pa.FuncDef) and (
            node.decorators or node.is_async or _has_yield(node)
        ):
            return node
        node = _map_children(node, self.rewrite)
        if self.is_task_result(node):
            return pa.Call(span=node.span, ty=node.ty, args=(node.func.obj,), kwargs=(),
                           func=pa.Name(span=node.func.span, ty=node.func.ty, ident=_RESULT))
        return node


class _Scopes:
    def __init__(self, module):
        self.serial = 0
        self.lambdas = 0
        self.function_has_scope = False
        self.results = _TaskResults(module)

    def name(self, span, role):
        # One statement's names share its number.
        return pa.Name(span=span, ty=pa.DynType(name="dyn"),
                       ident="__pcc_scope$" + str(self.serial) + "_" + role)

    def is_scope(self, call, modules, values):
        if not isinstance(call, pa.Call):
            return False
        function = call.func
        if isinstance(function, pa.Name):
            return values.get(function.ident) == "scope"
        return (isinstance(function, pa.Attr) and function.name == "scope"
                and isinstance(function.obj, pa.Name)
                and modules.get(function.obj.ident) == "pcc.virtual_thread")

    def block(self, body, modules, values):
        out = []
        for stmt in body:
            if isinstance(stmt, pa.FuncDef):
                stmt = self.function(stmt, modules, values)
            elif isinstance(stmt, pa.ClassDef):
                stmt = self.class_body(stmt, modules, values)
            elif isinstance(stmt, (pa.If, pa.While, pa.For)):
                stmt = replace(stmt, body=self.block(stmt.body, modules, values),
                               else_body=self.block(stmt.else_body, modules, values))
            elif isinstance(stmt, pa.Try):
                stmt = replace(
                    stmt, body=self.block(stmt.body, modules, values),
                    handlers=tuple(replace(h, body=self.block(h.body, modules, values))
                                   for h in stmt.handlers),
                    else_body=self.block(stmt.else_body, modules, values),
                    finally_body=self.block(stmt.finally_body, modules, values))
            elif isinstance(stmt, pa.With):
                out.extend(self.with_statement(stmt, modules, values))
                continue
            elif isinstance(stmt, (pa.Assign, pa.AugAssign, pa.ExprStmt, pa.Return)):
                spawned = _SpawnedLambdas(self.lambdas)
                stmt = spawned.rewrite(stmt)
                self.lambdas += len(spawned.functions)
                out.extend(spawned.functions)
            out.append(stmt)
        return tuple(out)

    def function(self, fd, modules, values):
        from pcc.frontends.python.codegen.vthread_effect_analysis import (
            _function_vthread_bindings,
        )
        bindings = _function_vthread_bindings(fd, modules, values)
        outer = self.function_has_scope
        self.function_has_scope = False
        body = self.block(fd.body, bindings[0], bindings[1])
        if self.function_has_scope:
            self.reject_generator(fd)
            body = self.results.rewrite(body)
        self.function_has_scope = outer
        return replace(fd, body=body)

    def reject_generator(self, fd):
        from pcc.frontends.python.types import PyFrontendError
        if fd.is_async or _has_yield(fd):
            raise PyFrontendError(
                fd.span, "pcc.virtual_thread.scope() cannot be used in "
                + ("an async function" if fd.is_async else "a generator"),
                "move the with statement into an ordinary function")

    def class_body(self, stmt, modules, values):
        # A name the class body binds hides the import from its statements,
        # but not from its methods.
        from pcc.frontends.python.codegen.vthread_effect_analysis import (
            _lexical_binding_kinds, _lexical_scope_nodes,
        )
        bound = _lexical_binding_kinds(_lexical_scope_nodes(stmt.body), ())[0]
        out = []
        for item in stmt.body:
            if isinstance(item, pa.FuncDef):
                out.append(self.function(item, modules, values))
                continue
            seen_modules = {name: modules[name] for name in modules if name not in bound}
            seen_values = {name: values[name] for name in values if name not in bound}
            out.extend(self.block((item,), seen_modules, seen_values))
        return replace(stmt, body=tuple(out))

    def with_statement(self, stmt, modules, values):
        body = self.block(stmt.body, modules, values)
        for index in range(len(stmt.items)):
            if self.is_scope(stmt.items[index][0], modules, values):
                break
        else:
            return (replace(stmt, body=body),)
        # ``with a, vt.scope() as s, b:`` nests as three statements do.
        for index in range(len(stmt.items) - 1, -1, -1):
            context, target = stmt.items[index]
            if self.is_scope(context, modules, values):
                body = self.scope(stmt, context, target, body)
            else:
                body = (replace(stmt, items=((context, target),), body=body),)
        return body

    def timeout(self, call):
        from pcc.frontends.python.types import PyFrontendError
        if not call.args and not call.kwargs:
            return pa.NoneLit(span=call.span, ty=pa.NoneType(name="None"))
        if call.args or len(call.kwargs) != 1 or call.kwargs[0][0] != "timeout":
            raise PyFrontendError(
                call.span, "pcc.virtual_thread.scope() takes only the keyword argument timeout",
                "write 'with vt.scope(timeout=5) as s:' for a limit of five seconds")
        return call.kwargs[0][1]

    def scope(self, stmt, call, target, body):
        from pcc.frontends.python.types import PyFrontendError
        if stmt.is_async:
            raise PyFrontendError(
                call.span, "pcc.virtual_thread.scope() is not an async context manager",
                "write 'with vt.scope() as s:'")
        self.serial += 1
        self.function_has_scope = True
        span = stmt.span
        dyn = pa.DynType(name="dyn")
        none = pa.NoneLit(span=span, ty=pa.NoneType(name="None"))
        manager = self.name(span, "manager")
        error = self.name(span, "error")
        caught = self.name(span, "caught")
        out = [
            pa.Assign(span=span, targets=(manager,), value=pa.Call(
                span=call.span, ty=dyn,
                func=pa.Name(span=call.span, ty=dyn, ident=_SCOPE_CLASS),
                args=(self.timeout(call),), kwargs=())),
            pa.Assign(span=span, targets=(error,), value=none),
        ]
        if target is not None:
            out.append(pa.Assign(span=span, targets=(target,), value=manager))
        keep = pa.ExceptHandler(
            exc_type=None, name=caught.ident, span=span,
            body=(pa.Assign(span=span, targets=(error,), value=caught),))
        finish = pa.ExprStmt(span=span, expr=pa.Call(
            span=span, ty=dyn, args=(manager, error), kwargs=(),
            func=pa.Name(span=span, ty=dyn, ident=_FINISH)))
        propagate = pa.If(
            span=span,
            cond=pa.Compare(span=span, ty=pa.BoolType(name="bool"), op="is not", lhs=error, rhs=none),
            body=(pa.Raise(span=span, exc=error, cause=None),))
        out.append(pa.Try(span=span, body=body, handlers=(keep,), else_body=(),
                          finally_body=(finish, propagate)))
        return tuple(out)


def _after_preamble(body) -> int:
    """The index of the first statement after the docstring and directives."""
    index = 0
    if body and isinstance(body[0], pa.ExprStmt) and isinstance(body[0].expr, pa.StrLit):
        index = 1
    while (index < len(body) and isinstance(body[index], pa.ImportFrom)
           and body[index].module == "__future__"):
        index += 1
    return index


def lower_vthread_scopes(module):
    if not _imports_vthread(module.body):
        return module
    from pcc.frontends.python.codegen.vthread_effect_analysis import _vthread_import_aliases
    modules, values = _vthread_import_aliases(module)
    scopes = _Scopes(module)
    body = scopes.block(module.body, modules, values)
    if scopes.serial == 0:
        return module
    index = _after_preamble(body)
    span = body[index].span
    hidden = pa.ImportFrom(span=span, module=SCOPE_MODULE,
                           names=(("Scope", _SCOPE_CLASS), ("finish", _FINISH),
                                  ("result", _RESULT)), level=0)
    return replace(module, body=body[:index] + (hidden,) + body[index:])
