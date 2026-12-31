"""The `constinit` specifier, N4861 [dcl.constinit].

It changes no object: it asks for a diagnostic if code would initialize one
with static or thread storage duration. `take` moves the specifier before the
others, so the parsers of declarations do not see it. The declaration of a
variable claims it. The initialization of that variable then has to be a
constant, also if the definition does not repeat the specifier.

The GNU `__thread` is `thread_local` with the same requirement.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic

GNU_THREAD = "GNU_THREAD"  # The kind of a `thread_local` token that is spelled `__thread`.
_SPECIFIERS = ("static", "extern", "thread_local", "inline", "const", "volatile", "constexpr")


def take(parser):
    """Pass the `constinit` among the specifiers ahead. The declaration that follows has to claim it."""
    reject_unclaimed(parser)
    tokens, start = parser.cursor.tokens, parser.cursor.position
    index = start
    while tokens[index].value in _SPECIFIERS:
        if tokens[index].kind == GNU_THREAD:
            parser.constinit = tokens[index]
        index += 1
    token = tokens[index]
    if token.value != "constinit" or token.kind == "STRING_LITERAL":
        return False
    parser.constinit = None
    if tokens[index + 1].value == "constexpr" or any(tokens[at].value == "constexpr" for at in range(start, index)):
        raise CppDiagnostic("cpp.invalid-constinit", "constinit and constexpr exclude each other", token.coord)
    if index > start:  # Every other token keeps its position.
        if not isinstance(tokens, list):
            parser.cursor.tokens = tokens = list(tokens)
        tokens[start:index + 1] = [token, *tokens[start:index]]
    parser.cursor.take()
    parser.constinit = token
    return True


def claim(parser):
    """The specifier of the variable that is being declared, or None."""
    token, parser.constinit = parser.constinit, None
    return token


def reject_unclaimed(parser):
    if parser.constinit is not None:
        coord, parser.constinit = parser.constinit.coord, None
        raise CppDiagnostic("cpp.invalid-constinit",
                            "constinit applies to a variable with static or thread storage duration", coord)


def require_constant(symbol, dynamic, coord):
    """Reject the initialization by code of a variable that has the specifier."""
    if dynamic and symbol.constinit:
        raise CppDiagnostic("cpp.nonconstant-constinit", "the initializer of a constinit variable is not a constant "
                            "expression", coord)
