"""Source return expressions connected to a caller-owned result destination."""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import unqualified


def parse_return_expression(parser):
    old = getattr(parser, 'reading_class_return_expression', False)
    parser.reading_class_return_expression = True
    try:
        return None if parser._peek().value == ';' else parser._expression()
    finally:
        parser.reading_class_return_expression = old


def finish_return(parser, expression, coord):
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.class_result_prvalues import ClassResultPrvalue, return_into
    abi, hidden = parser.class_result_projection
    if expression is None:
        raise CppDiagnostic('cpp.return-value-required', 'class return needs a result object', coord)
    from pcc.frontends.cpp.class_result_copy import eligible, require_usable_destructor, return_copy
    if unqualified(expression.dtype) is not abi.result_type:
        raise CppDiagnostic('cpp.unsupported.class-result-prvalue',
                            'a converted class result needs separate ownership', coord)
    storage = Expression(c_ast.ID(hidden, coord), abi.pointer_type)
    final = abi.return_after_construction(hidden, coord)
    result_object = parser.class_result_object
    if result_object.named_by(expression):
        from pcc.frontends.cpp.class_result_objects import require_copy
        require_usable_destructor(parser, abi.result_type, coord)
        require_copy(parser, expression, coord, emitted=False)
        statement = c_ast.Compound(parser.lifetimes.cleanup(0, coord) + [final], coord)
    elif result_object.symbol is not None:
        raise CppDiagnostic('cpp.unsupported.class-result-prvalue',
                            "another object named '" + result_object.name + "' hides the result object", coord)
    elif eligible(expression):
        statement = return_copy(parser, expression, storage, final, coord)
    elif isinstance(expression.node, ClassResultPrvalue):
        statement = return_into(parser, expression, storage, final)
    else:
        from pcc.frontends.cpp.class_result_lifetimes import forward_return
        statement = forward_return(parser, expression, storage, final, coord)
    from pcc.frontends.cpp.class_result_body import record_constructed_return
    record_constructed_return(parser, final)
    return statement
