"""Conversion function templates.

N4659 [temp.deduct.conv], [temp.mem]/5, [over.match.conv]. In

    template<class U, class = enable_if_t<...>> operator It<U>() const { ... }

the type that a conversion needs gives the template arguments. The class keeps
the tokens of the body, as retained_member_templates.py does for a member
function. A specialization is an ordinary conversion function of the class, and
conversion_functions.py ranks it with the others. A non-template function that
converts equally well is better ([over.match.best]/1), and of two templates the
more specialized one.

The deduced type must be the needed type itself: the forms of
[temp.deduct.conv]/4 with other qualifiers and a definition outside the class
are not implemented.
"""
import copy

from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import ReferenceType, array_type, function_type, unqualified

_SPECIFIERS = ("explicit", "constexpr", "inline")


def unsupported(message, coord):
    raise CppDiagnostic("cpp.unsupported.member-templates", message, coord)


def ahead(parser):
    """Whether the member template ahead is a conversion function."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value in _SPECIFIERS:
        index += 1
    return tokens[index].value == "operator"


def parse(parser, definition, parameters):
    """The rest of `template <parameters> operator T() ...` in the class `definition`."""
    from pcc.frontends.cpp.exception_specifications import parse_exception_specification, record
    from pcc.frontends.cpp.inline_constructors import collect_body
    from pcc.frontends.cpp.member_template_calls import signature_operation
    from pcc.frontends.cpp.member_templates import declare_member_template
    from pcc.frontends.cpp.retained_member_templates import retain_tokens
    from pcc.frontends.cpp.template_abi import mangle_template_type
    if parser.pack_variant is not None:
        unsupported("a conversion function template with a parameter pack is not implemented", parser._peek().coord)
    specifiers = set()
    while parser._peek().value in _SPECIFIERS:
        specifiers.add(parser.cursor.take().value)
    coord, parent = parser._expect("operator").coord, parser.scope
    parser.scope = Scope(parent)
    parser.dependent_member_types = parser.retained_signature = True
    parser.signature_parameters = (parameters, definition.scope)
    try:
        dtype = signature_operation(parser, lambda: parser._abstract_pointer_type(parser._type(check_lowering=False)))
        parser._expect("(")
        if parser._peek().value != ")":
            raise CppDiagnostic("cpp.invalid-conversion-function", "a conversion function has no parameters", coord)
        parser._expect(")")
        const = parser._accept("const") is not None
        exception_specification = parse_exception_specification(parser, template=True)
    finally:
        parser.scope = parent
        parser.dependent_member_types = parser.retained_signature = False
        parser.signature_parameters = None
    dtype = unqualified(dtype)
    if parser._peek().value not in ("{", ";"):
        unsupported("this form of a conversion function template is not implemented", coord)
    symbol = Symbol("operator <" + mangle_template_type(dtype, None, True) + ">", "function", coord, arity=0,
                    dtype=dtype, parameters=())
    symbol.template_parameters = parameters
    symbol.alias_template_ids = tuple(parser.alias_template_ids or ())
    symbol.conversion_type, symbol.conversion_explicit = dtype, "explicit" in specifiers
    symbol.constexpr = symbol.constexpr_function = "constexpr" in specifiers
    symbol = declare_member_template(definition, symbol, const)
    record(parser, symbol, exception_specification)
    if parser._accept(";"):  # Another unit can define its specializations. Most often it has unevaluated uses only.
        from pcc.frontends.cpp.retained_templates import declare
        symbol.parameter_symbols, symbol.class_definition, symbol.definition_scope = [], definition, definition.scope
        declare(parser, symbol)
    else:
        retain_tokens(parser, definition, symbol, [], collect_body(parser))
        symbol.defined = True
    # Deduction sees the type as that of a parameter ([temp.deduct.conv]/1).
    symbol.deduced_signature = copy.copy(symbol)
    symbol.deduced_signature.parameters = (dtype.referent if isinstance(dtype, ReferenceType) else dtype,)
    symbol.deduced_signature.parser, symbol.deduced_signature.functions = parser, {}
    definition.conversion_functions.append(symbol)


def specialize(origin, needed):
    """The conversion function that `origin` gives for the type `needed`, or None."""
    parser = origin.deduced_signature.parser
    from pcc.frontends.cpp.member_template_instances import make_candidate
    from pcc.frontends.cpp.templates import deduce, forms_aliases
    try:
        arguments = deduce(origin.deduced_signature, [needed], None, parser.types, unbound_is_nonviable=True)
        if arguments is None or not forms_aliases(origin, arguments):
            return None
        known = origin.deduced_signature.functions.get(arguments)
        if known is not None:
            return known
        function = make_candidate(parser, origin, arguments)
    except SubstitutionFailure:
        return None
    if array_type(function.dtype) or function_type(function.dtype):
        return None
    function.conversion_type, function.conversion_explicit = function.dtype, origin.conversion_explicit
    function.constexpr = function.constexpr_function = origin.constexpr
    function.class_template_instance = ConversionSpecialization(function)
    origin.deduced_signature.functions[arguments] = function
    return function


def more_specialized(functions):
    """[temp.func.order]/3: the function whose template has the more specialized type, or all of them."""
    from pcc.frontends.cpp.template_ordering import compare_template_order
    signatures = [function.template_origin.deduced_signature for function in functions]
    for function, signature in zip(functions, signatures):
        orders = [compare_template_order(signature, other, 1) for other in signatures if other is not signature]
        if None in orders:
            unsupported("a choice between these conversion function templates is not implemented", function.coord)
        if all([order == -1 for order in orders]):
            return [function]
    return functions


class ConversionSpecialization:
    """The definition of one specialization, bound when a conversion selects it."""

    def __init__(self, symbol):
        self.symbol = symbol

    def request(self, parser, coord):
        from pcc.frontends.cpp.member_template_instances import request_selected
        request_selected(parser, self.symbol, coord)
