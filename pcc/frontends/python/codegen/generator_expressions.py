"""Generator expressions that run in place.

The lift keeps ``_gen_comp(element, clause, ...)`` where the code around a
generator expression takes its values and never sees the generator.
"""

from dataclasses import replace as _replace

from pcc.frontends.python.py_ast import Call, Name


def is_generator_expression(expr) -> bool:
    """Whether ``expr`` is a generator expression that runs in place: what
    is around it takes its values and never sees the generator."""
    return (
        isinstance(expr, Call) and isinstance(expr.func, Name)
        and expr.func.ident in ("_gen_comp", "__genexpr__")
    )


def with_first_iterable(generator, iterable):
    """``generator``, a generator expression, reading ``iterable`` first."""
    clause = generator.args[1]
    clause = _replace(clause, args=(clause.args[0], iterable) + tuple(clause.args[2:]))
    return _replace(generator, args=(generator.args[0], clause) + tuple(generator.args[2:]))
