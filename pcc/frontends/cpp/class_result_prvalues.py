"""`S(arguments)` and `S{arguments}` of a class that is not copied trivially.

N4659 [expr.type.conv], [class.copy.elision]. The expression only records what
it constructs. The owner of the object that it initializes supplies the address
and the destruction (class_result_lifetimes, class_temporaries).
"""
from dataclasses import dataclass
from pcc.frontends.cpp.class_result_guards import PendingClassResult
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import PointerType, unqualified


@dataclass(frozen=True, eq=False)
class ClassResultPrvalue(PendingClassResult):
    dtype: object
    arguments: tuple
    coord: object
    # An implicit conversion, which explicit constructors do not take part in.
    copy_initialization: bool = False
    direct_list: bool = False

    def emit_into(self, parser, destination, coord):
        """The constructor call at `destination`, a pointer to the class."""
        require_context(parser, self.dtype, coord)
        pointer = unqualified(destination.dtype)
        if not isinstance(pointer, PointerType) or pointer.pointee is not self.dtype:
            raise CppDiagnostic('cpp.class-result-destination',
                                'result destination must be a writable pointer to the exact class', coord)
        if not self.dtype.definition.constructors.overloads and not (
                len(self.arguments) == 1 and unqualified(self.arguments[0].dtype) is self.dtype):
            if not self.arguments and not self.dtype.definition.dynamic:
                from pcc.frontends.c.ast import c_ast
                from pcc.frontends.cpp.heap_allocation import initialize
                stored = initialize(parser, self.dtype, 'value', [], destination.node, coord)
                return c_ast.StmtExpr(c_ast.Compound([*stored, c_ast.Constant('int', '0', coord)], coord), coord)
            raise CppDiagnostic('cpp.unsupported.class-result-prvalue',
                                'implicit/aggregate result initialization requires its own initialization owner', coord)
        from pcc.frontends.cpp.constructors import constructor_call
        return constructor_call(parser, self.dtype, list(self.arguments), destination.node, coord,
                                copy_initialization=self.copy_initialization, direct_list=self.direct_list,
                                initialization_kind='default' if self.arguments else 'value',
                                object_type=self.dtype, temporaries=True, prvalue=True)


def require_context(parser, dtype, coord):
    if (parser.template_function is not None or parser.instantiating_template
            or getattr(parser, 'class_template_method', None) is not None):
        raise CppDiagnostic('cpp.unsupported.class-result-prvalue',
                            'class result prvalues in template bodies require a separate Pattern owner', coord)
    if not is_class_type(dtype):
        raise CppDiagnostic('cpp.unsupported.class-result-prvalue', 'a class prvalue needs a class type', coord)
    require_complete(unqualified(dtype), coord)


def parse_prvalue(parser, dtype, coord):
    """The value of `S(...)` or `S{...}`; the opening bracket is ahead."""
    dtype = unqualified(dtype)
    complete_layout = getattr(dtype, 'complete_layout', None)
    if complete_layout is not None and not dtype.complete:
        complete_layout(coord)
    require_context(parser, dtype, coord)
    braced = parser._peek().value == '{'
    if braced:
        from pcc.frontends.cpp.initializers import parse_initializer_list
        return list_prvalue(parser, dtype, parse_initializer_list(parser), coord)
    from pcc.frontends.cpp.class_values import parse_call_arguments
    from pcc.frontends.cpp.constructors import parse_constructor_argument
    return construct(parser, dtype, parse_call_arguments(parser, parse_constructor_argument), coord)


def construct(parser, dtype, arguments, coord):
    """The value of `S(arguments)`."""
    require_context(parser, dtype, coord)
    from pcc.frontends.cpp.conversion_functions import argument
    arguments = argument(parser, dtype, arguments, coord, direct=True)
    if (len(arguments) == 1 and unqualified(arguments[0].dtype) is dtype and not arguments[0].lvalue
            and arguments[0].xvalue_object is None):
        return arguments[0]  # [dcl.init]/17.6.1: the prvalue itself.
    return converted(parser, dtype, arguments, coord)


def list_prvalue(parser, dtype, clauses, coord, *, copy_initialization=False):
    """The value that a braced list initializes, of a class with constructors."""
    require_context(parser, dtype, coord)
    from pcc.frontends.cpp.implicit_members import value_initializes
    listed = dtype.definition.aggregate and not (not clauses.clauses and value_initializes(dtype.definition))
    if listed:
        from pcc.frontends.cpp.aggregate_construction import prvalue
        return prvalue(parser, dtype, clauses, coord)
    if not dtype.definition.constructors.overloads and not clauses.clauses and not listed:
        return converted(parser, dtype, [], coord, direct_list=True)
    if not dtype.definition.constructors.overloads:
        raise CppDiagnostic('cpp.unsupported.class-initialization',
                            'a list that initializes a temporary of this class is not implemented', coord)
    from pcc.frontends.cpp.constructor_lists import list_arguments
    return converted(parser, dtype, list_arguments(parser, clauses), coord, direct_list=True,
                     copy_initialization=copy_initialization)


def converted(parser, dtype, arguments, coord, *, copy_initialization=False, direct_list=False):
    """The class prvalue that these arguments construct."""
    from pcc.frontends.cpp.parser import Expression
    parser.has_class_result_plans = True
    value = ClassResultPrvalue(unqualified(dtype), tuple(arguments), coord, copy_initialization, direct_list)
    if parser.unevaluated_depth:
        _check_constructor(parser, value, coord)
    return Expression(value, unqualified(dtype))


def _check_constructor(parser, value, coord):
    """Select the constructor of an operand that is never evaluated: `decltype(S(x))` ([temp.deduct]/8).

    Nothing asks for its call, so an error in it would stay unseen. What is not modeled in the call is no error here.
    """
    from pcc.frontends.c.ast import c_ast
    from pcc.frontends.cpp.parser import Expression
    if not value.arguments and not value.dtype.definition.constructors.overloads:
        return
    try:
        value.emit_into(parser, Expression(c_ast.ID('__pcc_cpp_unevaluated', coord), PointerType(value.dtype)), coord)
    except CppDiagnostic as error:
        if not error.code.startswith('cpp.unsupported'):
            raise
