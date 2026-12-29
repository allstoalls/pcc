"""``vt.event_loop`` in terms of the owned ``_pcc_vthread_loop`` module.

A virtual thread that runs an event loop waits for the loop's end, so the call
that runs it must be able to park. The compiler finds the calls that can from
the names of the called functions, and ``asyncio.run`` is none of them: a
program that uses it would otherwise pay for functions that can be suspended.
In an ordinary function of a module that imports ``pcc.virtual_thread``,

    asyncio.run(main(), loop_factory=vt.event_loop)

therefore becomes ``call(asyncio.run, main(), loop_factory=event_loop)`` with
the functions of that module, and

    with asyncio.Runner(loop_factory=vt.event_loop) as runner:
        runner.run(main())

becomes

    m = asyncio.Runner(loop_factory=event_loop)
    runner = m.__enter__()
    try:
        call(runner.run, main())
    finally:
        call(m.close)

In a function that calls ``asyncio.run_coroutine_threadsafe``, a call
``future.result(timeout)`` becomes ``call(future.result, timeout)``.

``call`` can park. For every other function it is an ordinary call, so the
rewrite does not depend on what ``run``, ``close`` or ``result`` turn out to be.
The hidden names hold a ``$``, which no source name can.
"""

from dataclasses import replace

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_names, _py_ast_field_value
from pcc.frontends.python.generator_functions import funcdef_has_source_yield
from pcc.frontends.python.vthread_scope_lowering import (
    _after_preamble, _imported_names, _imports_vthread, _map_children,
)

LOOP_MODULE = "_pcc_vthread_loop"
_EVENT_LOOP = "__pcc_loop$event_loop"
_CALL = "__pcc_loop$call"
_THREADSAFE = "run_coroutine_threadsafe"


def _asyncio_names(node, names) -> None:
    """Map each name that ``from asyncio import ...`` binds to what it names."""
    if isinstance(node, tuple):
        for item in node:
            _asyncio_names(item, names)
    elif isinstance(node, pa.ImportFrom):
        if node.level == 0 and node.module == "asyncio":
            for name, alias in node.names:
                names[alias or name] = name
    elif isinstance(node, (pa.Stmt, pa.ExceptHandler)):
        for field in _py_ast_field_names(node):
            if field != "span":
                _asyncio_names(_py_ast_field_value(node, field), names)


class _Loops:
    """What the scopes of one module share."""

    def __init__(self, module):
        self.asyncio_names = {}
        _asyncio_names(module.body, self.asyncio_names)
        self.imported = set()
        _imported_names(module.body, self.imported)
        self.serial = 0
        self.used = False


class _Uses:
    """Whether one function makes such a Runner, or calls into a loop."""

    def __init__(self, scope):
        self.scope = scope
        self.runner = False
        self.threadsafe = False

    def visit(self, node):
        if isinstance(node, (pa.FuncDef, pa.ClassDef, pa.Lambda)):
            return node
        if isinstance(node, pa.Call):
            if self.scope.names(node.func, _THREADSAFE):
                self.threadsafe = True
            elif self.scope.has_event_loop(node, "Runner"):
                self.runner = True
        return _map_children(node, self.visit)


class _Scope:
    """Rewrites the statements of one scope."""

    def __init__(self, loops, modules, values):
        self.loops = loops
        self.modules = modules
        self.values = values
        # Whether calls in this scope can park, and which ones besides run().
        self.parks = False
        self.methods = ()

    def is_event_loop(self, node):
        if isinstance(node, pa.Name):
            return self.values.get(node.ident) == "event_loop"
        return (isinstance(node, pa.Attr) and node.name == "event_loop"
                and isinstance(node.obj, pa.Name)
                and self.modules.get(node.obj.ident) == "pcc.virtual_thread")

    def names(self, function, export):
        if isinstance(function, pa.Name):
            return self.loops.asyncio_names.get(function.ident) == export
        return isinstance(function, pa.Attr) and function.name == export

    def has_event_loop(self, node, export):
        if not (isinstance(node, pa.Call) and self.names(node.func, export)):
            return False
        for name, value in node.kwargs:
            if name == "loop_factory" and self.is_event_loop(value):
                return True
        return False

    def may_wait(self, node):
        """Whether ``node`` calls one of this scope's waiting methods."""
        if not (isinstance(node.func, pa.Attr) and node.func.name in self.methods):
            return False
        # Attributes of a module and of ``super()`` need their own call form.
        root = node.func.obj
        if isinstance(root, pa.Call):
            return not (isinstance(root.func, pa.Name) and root.func.ident == "super")
        while isinstance(root, pa.Attr):
            root = root.obj
        return not (isinstance(root, pa.Name) and root.ident in self.loops.imported)

    def rewrite(self, node):
        if isinstance(node, tuple):
            return self.items(node)
        if self.is_event_loop(node):
            self.loops.used = True
            return pa.Name(span=node.span, ty=pa.DynType(name="dyn"), ident=_EVENT_LOOP)
        if isinstance(node, pa.FuncDef):
            return self.function(node)
        if isinstance(node, pa.ClassDef):
            return self.class_statement(node)
        if isinstance(node, pa.Arg):
            default = self.rewrite(node.default)
            return node if default is node.default else replace(node, default=default)
        if isinstance(node, pa.Lambda):
            hidden = {param.name for param in node.params}
            scope = _Scope(
                self.loops,
                {name: self.modules[name] for name in self.modules if name not in hidden},
                {name: self.values[name] for name in self.values if name not in hidden})
            return _map_children(node, scope.rewrite)
        waits = (self.parks and isinstance(node, pa.Call)
                 and (self.has_event_loop(node, "run") or self.may_wait(node)))
        node = _map_children(node, self.rewrite)
        return self.waiting_call(node) if waits else node

    def items(self, node):
        """A tuple of nodes; a ``with`` of a Runner becomes two statements."""
        out = []
        changed = False
        for item in node:
            if (self.parks and isinstance(item, pa.With) and len(item.items) == 1
                    and not item.is_async
                    and self.has_event_loop(item.items[0][0], "Runner")):
                out.extend(self.with_runner(item))
                changed = True
                continue
            rewritten = self.rewrite(item)
            changed = changed or rewritten is not item
            out.append(rewritten)
        return tuple(out) if changed else node

    def waiting_call(self, node):
        self.loops.used = True
        dyn = pa.DynType(name="dyn")
        return replace(node, ty=dyn, args=(node.func,) + tuple(node.args),
                       func=pa.Name(span=node.func.span, ty=dyn, ident=_CALL))

    def with_runner(self, stmt):
        self.loops.serial += 1
        span = stmt.span
        dyn = pa.DynType(name="dyn")
        context, target = stmt.items[0]
        manager = pa.Name(span=span, ty=dyn, ident="__pcc_loop$" + str(self.loops.serial))

        def method(name):
            return pa.Call(span=span, ty=dyn, args=(), kwargs=(),
                           func=pa.Attr(span=span, ty=dyn, obj=manager, name=name))

        out = [pa.Assign(span=span, targets=(manager,), value=self.rewrite(context))]
        if target is None:
            out.append(pa.ExprStmt(span=span, expr=method("__enter__")))
        else:
            out.append(pa.Assign(span=span, targets=(target,), value=method("__enter__")))
        close = pa.ExprStmt(span=span, expr=self.waiting_call(method("close")))
        out.append(pa.Try(span=span, body=self.rewrite(stmt.body), handlers=(),
                          else_body=(), finally_body=(close,)))
        return out

    def function(self, fd):
        from pcc.frontends.python.codegen.vthread_effect_analysis import (
            _function_vthread_bindings,
        )
        bindings = _function_vthread_bindings(fd, self.modules, self.values)
        scope = _Scope(self.loops, bindings[0], bindings[1])
        if not fd.is_async and not funcdef_has_source_yield(fd):
            scope.parks = True
            uses = _Uses(scope)
            uses.visit(fd.body)
            if uses.runner:
                scope.methods += ("run", "close")
            if uses.threadsafe:
                scope.methods += ("result",)
        body = scope.rewrite(fd.body)
        args = self.rewrite(fd.args)
        decorators = self.rewrite(fd.decorators)
        if body is fd.body and args is fd.args and decorators is fd.decorators:
            return fd
        return replace(fd, body=body, args=args, decorators=decorators)

    def class_statement(self, node):
        # A name the class body binds hides the import from its statements,
        # but not from its methods.
        from pcc.frontends.python.codegen.vthread_effect_analysis import (
            _lexical_binding_kinds, _lexical_scope_nodes,
        )
        bound = _lexical_binding_kinds(_lexical_scope_nodes(node.body), ())[0]
        scope = _Scope(
            self.loops,
            {name: self.modules[name] for name in self.modules if name not in bound},
            {name: self.values[name] for name in self.values if name not in bound})
        body = tuple([self.function(item) if isinstance(item, pa.FuncDef) else scope.rewrite(item)
                      for item in node.body])
        return replace(node, body=body)


def lower_vthread_loops(module):
    if not _imports_vthread(module.body):
        return module
    from pcc.frontends.python.codegen.vthread_effect_analysis import _vthread_import_aliases
    modules, values = _vthread_import_aliases(module)
    loops = _Loops(module)
    # Module code runs in an ordinary thread, so its own calls need not park.
    body = _Scope(loops, modules, values).rewrite(module.body)
    if not loops.used:
        return module
    index = _after_preamble(body)
    hidden = pa.ImportFrom(span=body[index].span, module=LOOP_MODULE,
                           names=(("event_loop", _EVENT_LOOP), ("call", _CALL)), level=0)
    return replace(module, body=body[:index] + (hidden,) + body[index:])
