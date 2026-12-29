"""``except*`` (PEP 654) as ordinary statements. The reference expansion is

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

When the checked plan exposes the fields of this private object, keep the
remainder, matched subgroup and pending exceptions in local slots. The
common path then finishes without creating the context.
"""
from __future__ import annotations

import pcc.frontends.python.py_parse as pp

STAR_MODULE = "_pcc_exception_groups"


def _bound_clause(name, matched, statements, at):
    if name is None:
        return statements
    return [
        pp._Assign(pp._Name(name, at), matched, None, at),
        pp._Try(statements, [], [], [
            pp._Assign(pp._Name(name, at), pp._None(at), None, at),
            pp._Del([pp._Name(name, at)], at),
        ], at),
    ]


def _slot_handlers(handlers, order, line, suffix, caught, raised):
    rest = "__pcc_star_rest_" + suffix
    matched = "__pcc_star_matched_" + suffix
    pending = "__pcc_star_pending_" + suffix
    imports = [(fn, "__pcc" + fn + "_" + suffix) for fn in
               ("_star_match", "_star_leave", "_star_add", "_star_finish")]

    def invoke(fn, args, at):
        return pp._Call(pp._Name("__pcc" + fn + "_" + suffix, at), args, at)

    def present(local, at):
        return pp._Compare("is not", pp._Name(local, at), pp._None(at), at)

    body = [
        pp._ImportFrom(STAR_MODULE, imports, 0, line),
        pp._Assign(pp._Name(rest, line), pp._Name(caught, line), None, line),
        pp._Assign(pp._Name(pending, line), pp._None(line), None, line),
        pp._Assign(pp._Name(matched, line), pp._None(line), None, line),
    ]
    steps = []
    for index in order:
        kind, name, statements = handlers[index]
        at = kind.line
        pair = pp._Tuple([pp._Name(matched, at), pp._Name(rest, at)], at)
        select = invoke("_star_match", [pp._Name(rest, at), kind], at)
        steps.append(pp._Assign(pair, select, None, at))
        clause = _bound_clause(name, pp._Name(matched, at), statements, at)
        record = invoke("_star_add", [pp._Name(pending, at), pp._Name(raised, at)], at)
        steps.append(pp._If(present(matched, at), [
            pp._Try(clause, [
                (None, raised, [pp._Assign(pp._Name(pending, at), record, None, at)]),
            ], [], [], at),
            pp._Assign(pp._Name(matched, at), pp._None(at), None, at),
            pp._Expr(invoke("_star_leave", [pp._Name(caught, at)], at), at),
        ], [], at))
    remains = pp._BoolOp("or", [present(rest, line), present(pending, line)], line)
    finish = invoke("_star_finish", [pp._Name(caught, line), pp._Name(rest, line), pp._Name(pending, line)], line)
    steps.append(pp._If(remains, [pp._If(finish, [pp._Raise(None, None, line)], [], line)], [], line))
    cleanup = [pp._Del([pp._Name(local, line)], line) for local in (matched, rest, pending)]
    body.append(pp._Try(steps, [], [], cleanup, line))
    return [(None, caught, body)]


def except_star_handlers(handlers: list, line: int, number: int) -> list:
    """Keep each type expression and suite together, including nested handlers."""
    from pcc.ir.eqsat.handlers import checked_clauses

    suffix = str(number) + "__"
    caught = "__pcc_star_caught_" + suffix
    raised = "__pcc_star_raised_" + suffix
    order = checked_clauses(len(handlers))
    if order is not None:
        return _slot_handlers(handlers, order, line, suffix, caught, raised)
    star = "__pcc_star_" + suffix
    maker = "__pcc_star_type_" + suffix

    def call(method: str, args: list, at: int):
        return pp._Call(pp._Attr(pp._Name(star, at), method, at), args, at)

    body = [
        pp._ImportFrom(STAR_MODULE, [("ExceptStar", maker)], 0, line),
        pp._Assign(pp._Name(star, line), pp._Call(pp._Name(maker, line), [pp._Name(caught, line)], line), None, line),
    ]
    for kind, name, statements in handlers:
        at = kind.line
        clause = _bound_clause(name, pp._Attr(pp._Name(star, at), "matched", at), statements, at)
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
