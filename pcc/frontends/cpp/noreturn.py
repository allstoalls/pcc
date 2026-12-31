"""Definitions of `[[noreturn]]` functions, N4659 [dcl.attr.noreturn].

https://timsong-cpp.github.io/cppwp/n4659/dcl.attr.noreturn
A caller has no code after the call. A return from such a function is undefined
behaviour, so its definition traps where it would return: at the end of the
body, and after the operand of a `return`.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic


def skip_before_destructor(parser):
    """Take the `[[noreturn]]` of a destructor ahead. A caller can keep the code after the call."""
    tokens, start = parser.cursor.tokens, parser.cursor.position
    end = index = start + 5
    while tokens[index].value in ("virtual", "inline"):
        index += 1
    if [token.value for token in tokens[start:end]] != ["[", "[", "noreturn", "]", "]"] or tokens[index].value != "~":
        return False
    parser.cursor.position = end
    return True


def trap(coord):
    return c_ast.FuncCall(c_ast.ID("__builtin_trap", coord), c_ast.ExprList([], coord), coord)


def end_body(function, body, coord):
    if function.noreturn:
        body.block_items.append(trap(coord))


def return_statement(parser, statement, coord):
    """What a `return` of the function that is being bound does."""
    function = parser.current_function
    if function is None or not function.noreturn:
        return statement
    if parser.class_result_projection is not None:
        raise CppDiagnostic("cpp.unsupported.exceptions",
                            "a return with a class value in a noreturn function is not implemented", coord)
    return _without_return(statement)


def _without_return(statement):
    if isinstance(statement, c_ast.Return):
        operand = [] if statement.expr is None else [statement.expr]
        return c_ast.Compound([*operand, trap(statement.coord)], statement.coord)
    if isinstance(statement, c_ast.Compound):
        statement.block_items = [_without_return(item) for item in statement.block_items or ()]
    return statement
