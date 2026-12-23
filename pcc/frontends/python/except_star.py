"""``except*`` (PEP 654) as ordinary statements around a run-time object.

    try: BODY
    except* TYPE as name: HANDLER

becomes

    try: BODY
    except <anything> as caught:
        from _pcc_exception_groups import ExceptStar
        star = ExceptStar(caught)
        if star.match(TYPE):
            try:
                name = star.matched
                try: HANDLER
                finally:
                    name = None
                    del name
            except <anything> as raised:
                star.add(raised)
            star.leave()
        if star.finish():
            raise
        del star

``ExceptStar`` chooses the exception that is being handled, so a handler's
``raise``, ``sys.exception()`` and implicit chaining see its part of the group,
and the last ``raise`` adds neither a context nor a traceback entry.
"""
from __future__ import annotations

from pcc.frontends.python import py_parse as pp

STAR_MODULE = "_pcc_exception_groups"


def except_star_handlers(handlers: list, line: int, number: int) -> list:
    """The one ordinary handler for the ``except*`` clauses ``handlers``, each
    ``(type, name, body)``. ``number`` keeps nested statements' names apart."""
    suffix = str(number) + "__"
    star = "__pcc_star_" + suffix
    caught = "__pcc_star_caught_" + suffix
    raised = "__pcc_star_raised_" + suffix
    maker = "__pcc_star_type_" + suffix

    def call(method: str, args: list, at: int):
        return pp._Call(pp._Attr(pp._Name(star, at), method, at), args, at)

    body = [
        pp._ImportFrom(STAR_MODULE, [("ExceptStar", maker)], 0, line),
        pp._Assign(pp._Name(star, line), pp._Call(pp._Name(maker, line), [pp._Name(caught, line)], line), None, line),
    ]
    for kind, name, statements in handlers:
        at = kind.line
        clause = statements
        if name is not None:
            clause = [
                pp._Assign(pp._Name(name, at), pp._Attr(pp._Name(star, at), "matched", at), None, at),
                pp._Try(statements, [], [], [
                    pp._Assign(pp._Name(name, at), pp._None(at), None, at),
                    pp._Del([pp._Name(name, at)], at),
                ], at),
            ]
        body.append(pp._If(call("match", [kind], at), [
            pp._Try(clause, [
                (None, raised, [pp._Expr(call("add", [pp._Name(raised, at)], at), at)]),
            ], [], [], at),
            pp._Expr(call("leave", [], at), at),
        ], [], at))
    body.append(pp._If(call("finish", [], line), [pp._Raise(None, None, line)], [], line))
    body.append(pp._Del([pp._Name(star, line)], line))
    return [(None, caught, body)]


def leaves_block(statements: list, in_loop: bool = False) -> bool:
    """Whether ``return``, or a ``break`` or ``continue`` of a loop around
    ``statements``, leaves them."""
    for stmt in statements:
        if isinstance(stmt, pp._Return):
            return True
        if isinstance(stmt, (pp._Break, pp._Continue)):
            if not in_loop:
                return True
        elif isinstance(stmt, (pp._For, pp._While)):
            if leaves_block(stmt.body, True) or leaves_block(stmt.else_body, in_loop):
                return True
        elif isinstance(stmt, pp._If):
            if leaves_block(stmt.body, in_loop) or leaves_block(stmt.else_body, in_loop):
                return True
        elif isinstance(stmt, pp._With):
            if leaves_block(stmt.body, in_loop):
                return True
        elif isinstance(stmt, pp._Try):
            if (leaves_block(stmt.body, in_loop) or leaves_block(stmt.else_body, in_loop)
                    or leaves_block(stmt.finally_body, in_loop)):
                return True
            for handler in stmt.handlers:
                if leaves_block(handler[2], in_loop):
                    return True
    return False
