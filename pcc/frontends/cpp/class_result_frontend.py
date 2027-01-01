"""Source return expressions connected to a caller-owned result destination."""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import unqualified


def finish_return(parser, expression, coord):
    """Construct the result, end the full-expression, destroy the locals, return."""
    from pcc.frontends.cpp.class_result_copy import copy_into, eligible
    from pcc.frontends.cpp.class_result_lifetimes import construct, require_usable_destructor
    from pcc.frontends.cpp.class_result_objects import as_rvalue, require_copy
    from pcc.frontends.cpp.class_result_prvalues import converted
    from pcc.frontends.cpp.class_temporaries import end_statement, takes
    from pcc.frontends.cpp.parser import Expression
    abi, hidden = parser.class_result_projection
    if expression is None:
        raise CppDiagnostic('cpp.return-value-required', 'class return needs a result object', coord)
    dtype = abi.result_type
    from pcc.frontends.cpp.conversion_functions import converted as converted_class
    expression = converted_class(parser, expression, dtype, coord)
    if unqualified(expression.dtype) is not dtype:
        from pcc.frontends.cpp.class_result_guards import pending_node
        from pcc.frontends.cpp.inheritance import derived_to_base
        expression = as_rvalue(parser, expression, dtype, coord)
        # [dcl.init] A derived prvalue has its own full-expression lifetime.
        # Let constructor_call materialize it and bind the selected base
        # constructor's parameter before the temporary is destroyed.
        derived_temporary = pending_node(expression.node) and derived_to_base(expression.dtype, dtype)
        if not derived_temporary and not takes(expression, dtype, parser.types):
            raise CppDiagnostic('cpp.unsupported.class-result-prvalue',
                                'a converted class result needs separate ownership', coord)
        expression = converted(parser, dtype, [parser._decay_array(expression)], coord, copy_initialization=True)
    storage = Expression(c_ast.ID(hidden, coord), abi.pointer_type)
    result_object = parser.class_result_object
    statements = []
    if result_object.named_by(expression):
        require_usable_destructor(parser, dtype, coord)
        require_copy(parser, expression, coord)
    elif result_object.symbol is not None:
        raise CppDiagnostic('cpp.unsupported.class-result-prvalue',
                            "another object named '" + result_object.name + "' hides the result object", coord)
    else:
        construction = (copy_into(parser, expression, storage, coord) if eligible(expression)
                        else construct(parser, expression, dtype, storage, coord))
        statements.append(end_statement(parser, construction, coord))
    final = abi.return_after_construction(hidden, coord)
    from pcc.frontends.cpp.class_result_body import record_constructed_return
    record_constructed_return(parser, final)
    return c_ast.Compound(statements + parser.lifetimes.cleanup(0, coord) + [final], coord)
