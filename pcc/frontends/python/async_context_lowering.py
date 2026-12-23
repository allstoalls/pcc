"""Lower async context lifetimes through the ordinary try/finally machinery."""

from dataclasses import replace

from pcc.frontends.python import py_ast as pa


class _AsyncContexts:
    def __init__(self):
        self.serial = 0

    def name(self, span, role):
        self.serial += 1
        # '$' is not a source Python identifier, so user locals cannot collide.
        return pa.Name(span=span, ty=pa.DynType(name="dyn"), ident="__pcc_async$" + str(self.serial) + "_" + role)

    def call(self, span, function, args=()):
        return pa.Call(span=span, ty=pa.DynType(name="dyn"), func=function, args=args, kwargs=())

    def builtin(self, span, name, args):
        return self.call(span, pa.Name(span=span, ty=pa.DynType(name="dyn"), ident=name), args)

    def assign(self, name, value):
        return pa.Assign(span=name.span, targets=(name,), value=value)

    def block(self, body):
        out = []
        for stmt in body:
            if isinstance(stmt, (pa.FuncDef, pa.ClassDef)):
                stmt = replace(stmt, body=self.block(stmt.body))
            elif isinstance(stmt, (pa.If, pa.While, pa.For)):
                stmt = replace(stmt, body=self.block(stmt.body), else_body=self.block(stmt.else_body))
            elif isinstance(stmt, pa.Try):
                stmt = replace(stmt, body=self.block(stmt.body),
                    handlers=tuple(replace(h, body=self.block(h.body)) for h in stmt.handlers),
                    else_body=self.block(stmt.else_body), finally_body=self.block(stmt.finally_body))
            elif isinstance(stmt, pa.With):
                body = self.block(stmt.body)
                if not stmt.is_async:
                    stmt = replace(stmt, body=body)
                else:
                    for index in range(len(stmt.items) - 1, -1, -1):
                        context, target = stmt.items[index]
                        span = replace(stmt.span, col=stmt.span.col + index)
                        body = self.context(span, context, target, body)
                    out.extend(body)
                    continue
            out.append(stmt)
        return tuple(out)

    def leave(self, span, exit_method, manager, details):
        """``await exit_method(manager, *details)``"""
        return self.builtin(span, "__await__", (self.call(span, exit_method, (manager,) + details),))

    def context(self, span, expression, target, body):
        """``async with expression as target: body``.

        ``__aexit__`` is awaited in the handler of the body's exception, which
        is the handled one there and the context of what ``__aexit__`` raises.
        The outer ``finally`` serves the other ways out of the body, a
        ``return`` or ``break`` included.
        """
        dyn = pa.DynType(name="dyn")
        manager = self.name(span, "manager")
        exit_method = self.name(span, "exit")
        entered = self.name(span, "entered")
        failed = self.name(span, "failed")
        caught = self.name(span, "caught")
        suppressed = self.name(span, "suppressed")
        none = pa.NoneLit(span=span, ty=pa.NoneType(name="None"))
        boolean = pa.BoolType(name="bool")
        manager_type = self.builtin(span, "type", (manager,))
        exit_value = pa.Attr(span=span, ty=dyn, obj=manager_type, name="__aexit__")
        enter_value = pa.Attr(span=expression.span, ty=dyn, obj=manager_type, name="__aenter__")
        enter_call = self.call(expression.span, enter_value, (manager,))
        awaited_enter = self.builtin(expression.span, "__await__", (enter_call,))
        prefix = [self.assign(manager, expression), self.assign(exit_method, exit_value), self.assign(entered, awaited_enter)]
        if target is not None:
            prefix.append(pa.Assign(span=span, targets=(target,), value=entered))
        prefix.append(self.assign(failed, pa.BoolLit(span=span, ty=boolean, value=False)))
        handled = pa.Try(span=span, body=body, handlers=(pa.ExceptHandler(
            span=span, exc_type=None, name=caught.ident, body=(
                self.assign(failed, pa.BoolLit(span=span, ty=boolean, value=True)),
                self.assign(suppressed, self.leave(span, exit_method, manager, (
                    self.builtin(span, "type", (caught,)), caught,
                    pa.Attr(span=span, ty=dyn, obj=caught, name="__traceback__"),
                ))),
                pa.If(span=span, cond=pa.UnaryOp(span=span, ty=boolean, op="not", operand=suppressed),
                      body=(pa.Raise(span=span, exc=None, cause=None),)),
            )),), else_body=(), finally_body=())
        leave = pa.ExprStmt(span=span, expr=self.leave(span, exit_method, manager, (none, none, none)))
        prefix.append(pa.Try(span=span, body=(handled,), handlers=(), else_body=(), finally_body=(
            pa.If(span=span, cond=pa.UnaryOp(span=span, ty=boolean, op="not", operand=failed), body=(leave,)),)))
        return tuple(prefix)


def lower_async_contexts(module):
    return replace(module, body=_AsyncContexts().block(module.body))
