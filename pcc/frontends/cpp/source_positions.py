"""`__builtin_FILE`, `__builtin_LINE`, `__builtin_COLUMN` and `__builtin_FUNCTION`.

They give the position of the call. In a default argument that is the call
which uses the default, so such a default is bound for every call. If a
default uses the default of another function, the outermost call counts.

Explicit gap: default member initializers, where the constructor would count.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ConstType, PointerType

NAMES = frozenset(("__builtin_FILE", "__builtin_LINE", "__builtin_COLUMN", "__builtin_FUNCTION"))


class Position:
    """Where the outermost call that uses a default argument stands."""

    def __init__(self, parser, coord):
        self.coord, self.function = coord, _function(parser)


def _function(parser):
    return parser.member_function or parser.current_function


def expression(parser, token):
    from pcc.frontends.cpp.function_names import unqualified_name
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.string_literals import literal_expression, spelling_for
    parser._expect("(")
    parser._expect(")")
    if (parser.member_function is not None and parser.default_argument_binding is None
            and parser.member_function.name == "<default-member-initializer>"):
        raise CppDiagnostic("cpp.unsupported.source-positions",
                            "'" + token.value + "' in a default member initializer is not implemented", token.coord)
    parser.position_used = True
    position = parser.call_position or Position(parser, token.coord)
    if token.value in ("__builtin_LINE", "__builtin_COLUMN"):
        value = position.coord.line if token.value == "__builtin_LINE" else position.coord.column
        return parser._literal("int", str(value) + "u", "unsigned int", token.coord, value)
    if token.value == "__builtin_FILE":
        text = position.coord.file
    else:
        text = "" if position.function is None else unqualified_name(parser, position.function, token)
    data = text.encode("utf-8")
    literal = parser._decay_array(literal_expression(spelling_for(data), len(data) + 1, token.coord))
    return Expression(literal.node, PointerType(ConstType("char")), constant_fact=literal.constant_fact)
