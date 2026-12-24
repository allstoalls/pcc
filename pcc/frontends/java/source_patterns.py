"""Scope of the variables that `instanceof` patterns declare (JLS 6.3.1, 6.3.2).

A pattern variable is not in scope in a block. It is in scope where the match
has certainly succeeded: in the right operand of `&&`, in the taken branch, or
in the statements after an `if` whose other branch cannot complete.
"""


def match_variables(node):
    """({name: binding} introduced when true, the same when false) of a checked expression."""
    if node.introduced is None:
        node.introduced = _match_variables(node)
    return node.introduced


def _match_variables(node):
    if node.kind == "instanceof" and node.pattern is not None:
        return {node.pattern.token.text: node.pattern.symbol}, {}
    if node.kind == "group":
        return match_variables(node.children[0])
    if node.kind == "unary" and node.value == "!":
        when_true, when_false = match_variables(node.children[0])
        return when_false, when_true
    if node.kind == "binary" and node.value in ("&&", "||"):
        # Only the outcome that proves both operands introduces variables.
        proves = 0 if node.value == "&&" else 1
        both = {}
        for child in node.children:
            both.update(match_variables(child)[proves])
        return (both, {}) if proves == 0 else ({}, both)
    return {}, {}


def require_distinct(token, *introduced):
    """No two of these outcomes may introduce the same name."""
    seen = set()
    for names in introduced:
        for name in names:
            if name in seen:
                token.error("a pattern variable of this name is already introduced: " + name)
            seen.add(name)


def introduced_by_if(condition, yes_completes, no_completes):
    """JLS 6.3.2.2: the variables that the statements after an `if` can use."""
    when_true, when_false = match_variables(condition)
    if yes_completes and not no_completes:
        return when_true
    if no_completes and not yes_completes:
        return when_false
    return {}
