"""Lower ``async with`` and ``async for`` to ordinary statements and awaits."""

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
            if isinstance(stmt, pa.For) and stmt.is_async:
                out.extend(self.iteration(stmt))
                continue
            out.append(stmt)
        return tuple(out)

    def iteration(self, stmt):
        """The loop of PEP 492, whose body and else body are lowered already.

        Only waiting for the next item ends it: a StopAsyncIteration from the
        target's assignment or from the body propagates. The iterator and the
        waited item are released however the loop is left.
        """
        span = stmt.span
        iterator = self.name(span, "iterator")
        item = self.name(span, "item")
        running = self.name(span, "running")
        none = pa.NoneLit(span=span, ty=pa.NoneType(name="None"))
        yes = pa.BoolLit(span=span, ty=pa.BoolType(name="bool"), value=True)
        no = pa.BoolLit(span=span, ty=pa.BoolType(name="bool"), value=False)
        source = stmt.iter
        started = self.builtin(source.span, "__async_iter__", (source,))
        following = self.builtin(source.span, "__async_next__", (iterator,))
        stopped = pa.Name(span=span, ty=pa.DynType(name="dyn"), ident="StopAsyncIteration")
        step = pa.Try(
            span=span, body=(self.assign(item, self.builtin(source.span, "__await__", (following,))),),
            handlers=(pa.ExceptHandler(span=span, exc_type=stopped, name=None, body=(self.assign(running, no),)),),
            else_body=(), finally_body=(),
        )
        bind = pa.Assign(span=span, targets=(stmt.target,), value=item)
        loop = pa.While(
            span=span, cond=running,
            body=(step, pa.If(span=span, cond=running, body=(bind, self.assign(item, none), *stmt.body))),
            else_body=stmt.else_body,
        )
        return (
            self.assign(item, none), self.assign(iterator, started), self.assign(running, yes),
            pa.Try(span=span, body=(loop,), handlers=(), else_body=(),
                   finally_body=(self.assign(iterator, none), self.assign(item, none))),
        )

    def context(self, span, expression, target, body):
        """``async with expression as target: body``.

        ``__aexit__`` is awaited in the handler of the body's exception, which
        is the handled one there and the context of what ``__aexit__`` raises.
        The outer ``finally`` serves the other ways out of the body, a
        ``return`` or ``break`` included. The assignment to ``target`` is part
        of the body (Language Reference 8.5). The statement keeps neither the
        manager nor its results afterwards.
        """
        dyn = pa.DynType(name="dyn")
        manager = self.name(span, "manager")
        exit_method = self.name(span, "exit")
        entered = self.name(span, "entered")
        failed = self.name(span, "failed")
        caught = self.name(span, "caught")
        kept = self.name(span, "kept")
        none = pa.NoneLit(span=span, ty=pa.NoneType(name="None"))
        boolean = pa.BoolType(name="bool")
        manager_type = self.builtin(span, "type", (manager,))
        exit_value = pa.Attr(span=span, ty=dyn, obj=manager_type, name="__aexit__")
        enter_value = pa.Attr(span=expression.span, ty=dyn, obj=manager_type, name="__aenter__")
        enter_call = self.call(expression.span, enter_value, (manager,))
        awaited_enter = self.builtin(expression.span, "__await__", (enter_call,))
        prefix = [self.assign(manager, expression), self.assign(exit_method, exit_value)]
        if target is None:
            prefix.append(pa.ExprStmt(span=span, expr=awaited_enter))
        else:
            prefix.append(self.assign(entered, awaited_enter))
            body = (pa.Assign(span=span, targets=(target,), value=entered), self.assign(entered, none), *body)
        prefix.append(self.assign(failed, pa.BoolLit(span=span, ty=boolean, value=False)))
        failure = (
            self.builtin(span, "type", (caught,)), caught,
            pa.Attr(span=span, ty=dyn, obj=caught, name="__traceback__"),
        )
        answer = self.builtin(span, "__await__", (self.call(span, exit_method, (manager, *failure)),))
        forget = () if target is None else (self.assign(entered, none),)
        handled = pa.Try(span=span, body=body, handlers=(pa.ExceptHandler(
            span=span, exc_type=None, name=caught.ident, body=(
                self.assign(failed, pa.BoolLit(span=span, ty=boolean, value=True)), *forget,
                self.assign(kept, pa.UnaryOp(span=span, ty=boolean, op="not", operand=answer)),
                pa.If(span=span, cond=kept, body=(pa.Raise(span=span, exc=None, cause=None),)),
            )),), else_body=(), finally_body=())
        # Only the call holds the manager while it is awaited here, so the
        # manager goes when that is done or fails.
        leave = (
            self.assign(manager, self.call(span, exit_method, (manager, none, none, none))),
            self.assign(exit_method, none),
            pa.ExprStmt(span=span, expr=self.builtin(span, "__await__", (manager,))),
            self.assign(manager, none),
        )
        prefix.append(pa.Try(span=span, body=(handled,), handlers=(), else_body=(), finally_body=(
            pa.If(span=span, cond=failed, body=(self.assign(exit_method, none), self.assign(manager, none)),
                  else_body=leave),)))
        return tuple(prefix)


def lower_async_contexts(module):
    return replace(module, body=_AsyncContexts().block(module.body))
