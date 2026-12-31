"""Declaration-bound ordinary default arguments, N4659 [dcl.fct.default].

Defaults are not function types or ABI parameters. Namespace expressions bind
at their declaration point; class expressions bind in completed class scope.
Calls clone typed bound expressions, never reparse names in the caller scope.

A function template that is bound per specialization keeps the tokens of its
defaults. A call that needs one binds it for the selected specialization, with
the template parameters as concrete types and constants ([temp.inst]/10).

The default of a reference or a class is bound for each call, because the
full-expression of the call owns the temporary objects. So is one that asks
for the position of the call (source_positions.py). Its names are those that
the declaration found.
"""
from copy import deepcopy

from pcc.frontends.cpp.diagnostics import CppDiagnostic, noted
from pcc.frontends.cpp.declarators import _scope_separator
from pcc.frontends.cpp.sema import Scope, retained_serial
from pcc.frontends.cpp.types import ReferenceType, const_qualified, is_enum_type, unqualified


class DefaultArgument:
    def __init__(self, tokens, dtype, scope, parameters, coord):
        self.tokens = tuple(tokens)
        self.dtype = dtype
        self.scope = scope
        self.parameters = tuple(parameters)
        self.coord = coord
        self.function = None
        self.expression = None
        self.binding = False
        self.declaration_index = None
        self.template_parameters = None  # Of the declaration that this default belongs to.
        self.serial = self.retained_parameters = None
        self.owns_objects = False  # Whether the expression makes temporary objects.
        self.at_call = False  # Bound for one call, whose full-expression owns the temporaries.
        self.owner = self  # What has the types of the lambda-expressions: this, or a specialization.


def collect(parser, dtype):
    """Retain the exact token interval of the initializer-clause, no rewriting."""
    token = parser._expect('=')
    signature = parser.signature_parameters if parser.retained_signature else None
    if (parser.parsing_template or parser.template_function is not None) and signature is None:
        raise CppDiagnostic('cpp.unsupported.default-argument-context',
                            'template default arguments are not implemented', token.coord)
    tokens, closings = [], []
    questions = 0
    pairs = {'(':')', '[':']', '{':'}'}
    while closings or questions or parser._peek().value not in (',', ')'):
        # The middle of ?: is a full expression, so its commas do not end a
        # parameter. Namespace :: is not a conditional delimiter; use the
        # existing coordinate-aware token owner and retain both exact tokens.
        start = parser.cursor.position
        if not closings and questions and _scope_separator(parser.cursor):
            tokens.extend(parser.cursor.tokens[start:parser.cursor.position])
            continue
        current = parser.cursor.take()
        if current.kind == 'EOF' or current.value == ';' and not closings:
            raise CppDiagnostic('cpp.invalid-default-argument', 'unterminated default argument', current.coord)
        if current.value in pairs:
            closings.append(pairs[current.value])
        elif current.value in (')',']','}'):
            if not closings or closings.pop() != current.value:
                raise CppDiagnostic('cpp.invalid-default-argument', 'unbalanced default argument', current.coord)
        elif not closings and current.value == '?':
            questions += 1
        elif not closings and current.value == ':' and questions:
            questions -= 1
        tokens.append(current)
    if not tokens:
        raise CppDiagnostic('cpp.invalid-default-argument', 'default argument needs an expression', token.coord)
    # Copy only the parameter names visible at this declaration point. Later
    # parameters must not hide outer names when a class default is replayed.
    scope = Scope(parser.scope.parent)
    scope.names.update(parser.scope.names)
    record = DefaultArgument(tokens, dtype, scope, tuple(scope.names.values()), token.coord)
    record.serial, record.retained_parameters = retained_serial(scope), parser.retained_parameters
    if signature is not None:
        record.template_parameters, record.scope = signature
    elif scope.parent.kind != 'class':
        # This also precedes introduction of the function's own declarator name.
        bind(parser, record)
    return record


def bind(parser, record):
    if record.scope.parent.kind == 'class' and not record.scope.parent.class_type.definition.complete:
        raise CppDiagnostic('cpp.unsupported.default-argument-context',
                            'default arguments required before class completion are not implemented', record.coord)
    if record.expression is not None:
        return record.expression
    if record.binding:
        raise CppDiagnostic('cpp.unsupported.default-argument-context',
                            'recursive default-argument binding is not implemented', record.coord)
    from pcc.frontends.cpp.parser import CppToken, Expression, TokenCursor
    from pcc.frontends.cpp.constants import KNOWN, converted_fact, unmodeled
    previous = (parser.cursor, parser.scope, parser.member_function, parser.this_symbol,
                getattr(parser, 'default_argument_binding', None), parser.unevaluated_depth)
    position_used, parser.position_used = parser.position_used, False
    record.binding = True
    try:
        parser.cursor = TokenCursor(record.tokens + (CppToken('EOF', '', record.coord),))
        parser.scope = record.scope
        parser.member_function = record.function if getattr(record.function, 'class_owner', None) else None
        parser.this_symbol = None
        parser.default_argument_binding = record
        # Each declaration has its own potentially-evaluated context, even
        # when binding is requested by a call inside another default's sizeof.
        parser.unevaluated_depth = 0
        makes_object = _makes_object(record.dtype)
        if makes_object and not record.at_call:
            _check_object(parser, record)
            record.expression = Expression(None, unqualified(record.dtype))
            return record.expression
        if makes_object:
            return _whole_expression(parser)
        expression = _scalar(parser, record) if record.at_call else _declared_scalar(parser, record)
        parser._require_value(expression)
        node = parser._convert(expression, record.dtype, record.coord)
        dtype = unqualified(record.dtype)
        if (parser.position_used or record.owns_objects) and not record.at_call:
            record.expression = Expression(None, dtype)
            return record.expression
        fact = None
        if parser.types.integral(dtype) or is_enum_type(dtype):
            fact = converted_fact(parser._constant_fact(expression), dtype, parser.types, record.coord)
        if fact is None or fact.status != KNOWN:
            fact = unmodeled(dtype, 'default argument is evaluated at its call site', record.coord)
        record.expression = Expression(node, dtype, constant_fact=fact)
        return record.expression
    finally:
        record.binding, parser.position_used = False, position_used or parser.position_used
        (parser.cursor, parser.scope, parser.member_function, parser.this_symbol,
         parser.default_argument_binding, parser.unevaluated_depth) = previous


def _makes_object(dtype):
    from pcc.frontends.cpp.classes import is_class_type
    return isinstance(dtype, ReferenceType) or is_class_type(dtype)


def _whole_expression(parser):
    """The initializer-clause of the default."""
    from pcc.frontends.cpp.braced_lists import parse_argument
    expression = parse_argument(parser) or parser._expression()
    if parser._peek().kind != 'EOF':
        raise CppDiagnostic('cpp.unsupported.default-argument-context',
                            'default expression requires unimplemented grammar', parser._peek().coord)
    return expression


def _scalar(parser, record):
    from pcc.frontends.cpp.braced_lists import braced, initialized
    from pcc.frontends.cpp.conversion_functions import converted
    expression = _whole_expression(parser)
    if braced(expression.dtype):
        expression = initialized(parser, expression.dtype.initializer, record.dtype, record.coord)
    return converted(parser, expression, unqualified(record.dtype), record.coord)


def _declared_scalar(parser, record):
    """The value bound where it is declared. If it makes temporary objects, no call uses these nodes."""
    from pcc.frontends.cpp.class_temporaries import FullExpression
    previous = parser.full_expression, parser.temporary_storage, parser.open_temporaries
    parser.full_expression, parser.temporary_storage, parser.open_temporaries = FullExpression(), [], {}
    try:
        return _scalar(parser, record)
    finally:
        parser.full_expression, parser.temporary_storage, parser.open_temporaries = previous


def _check_object(parser, record):
    """[dcl.fct.default]/5: the declaration checks the initialization, which each call evaluates."""
    from pcc.frontends.cpp.class_temporaries import FullExpression
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.references import convert_call_arguments, materialize_arguments
    previous = parser.full_expression, parser.temporary_storage, parser.open_temporaries
    parser.full_expression, parser.temporary_storage, parser.open_temporaries = FullExpression(), [], {}
    record.at_call = True
    try:
        expression = _whole_expression(parser)
        if (isinstance(record.dtype, ReferenceType) and not record.dtype.rvalue
                and is_class_type(record.dtype.referent) and not const_qualified(record.dtype.referent)
                and unqualified(expression.dtype) is unqualified(record.dtype.referent) and not expression.lvalue):
            raise CppDiagnostic("cpp.invalid-reference-binding",
                                "a reference to a type that is not const requires an lvalue", record.coord)
        _, bound = materialize_arguments(parser, [expression], [record.dtype], record.coord)
        convert_call_arguments(parser, bound, [record.dtype], record.coord)
    finally:
        record.at_call = False
        parser.full_expression, parser.temporary_storage, parser.open_temporaries = previous


def _bind_call(parser, record, selected, index):
    """The default of parameter `index` for one call or for a function template specialization."""
    from pcc.frontends.cpp.retained_class_templates import parameter_scope
    root = record.scope.global_scope()
    horizon, instantiating = root.definition_horizon, parser.instantiating_template
    scope, parameters = record.scope, record.parameters
    if record.template_parameters is not None:
        scope, parameters = parameter_scope(scope, record.template_parameters, selected.template_arguments), ()
    bound = DefaultArgument(record.tokens, selected.parameters[index], scope, parameters, record.coord)
    bound.function = record.function
    bound.at_call = True
    bound.owner = record.owner if record.template_parameters is None else selected
    root.definition_horizon, parser.instantiating_template = record.serial, False
    try:
        return bind(parser, bound)
    except CppDiagnostic as error:
        raise noted(error, 'in a default argument of ' + selected.c_name)
    finally:
        root.definition_horizon, parser.instantiating_template = horizon, instantiating


def merge(parser, symbol, records, scope):
    """Accumulate defaults only for the same declaration scope and signature."""
    prior = tuple(getattr(symbol, 'default_arguments', (None,) * len(symbol.parameters)))
    if not any(records) and not any(prior):
        return
    if (getattr(symbol, 'default_argument_scope', scope) is not scope
            or symbol.owner is not scope or len(symbol.declaration_scopes) > 1):
        raise CppDiagnostic('cpp.unsupported.default-argument-scopes',
                            'default arguments across different redeclaration scopes are not implemented', symbol.coord)
    merged = list(prior)
    for index, record in enumerate(records):
        if record is None:
            continue
        if merged[index] is not None:
            raise CppDiagnostic('cpp.default-argument-redefinition',
                                'a default argument cannot be specified twice', record.coord)
        merged[index] = record
        record.function = symbol
    seen = False
    for index, record in enumerate(merged):
        if record is None and seen and index not in symbol.pack_elements:
            raise CppDiagnostic('cpp.default-argument-trailing',
                                'a parameter after a default argument requires a default', symbol.coord)
        if record is not None:
            seen = True
    symbol.default_arguments = tuple(merged)
    symbol.default_argument_scope = scope
    if any(record is not None and record.template_parameters is not None for record in records):
        return
    if scope.kind == 'class' and not scope.class_type.definition.complete:
        pending = scope.class_type.definition.default_arguments
        for record in records:
            if record is not None:
                record.declaration_index = len(pending)
                pending.append(record)
    else:
        for record in records:
            if record is not None:
                bind(parser, record)


def bind_class(parser, definition):
    """[class.mem]/6: the class is complete in the defaults of its members.

    [temp.inst]/3: a specialization of a class template has the declarations
    of its members, but a default only where a call uses it.
    """
    if getattr(definition.dtype, "instantiation", None) is not None:
        return
    for record in definition.default_arguments:
        bind(parser, record)


def _bind_used(parser, record):
    """The default at its first use, with the names that its class template found."""
    owner = record.scope.parent.class_type if record.scope.parent.kind == 'class' else None
    if record.expression is not None or getattr(owner, "instantiation", None) is None:
        return bind(parser, record)
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    active = parser.default_argument_binding
    saved = enter(parser, record.tokens, record.scope, record.retained_parameters, record.serial)
    parser.default_argument_binding = active
    from pcc.frontends.cpp.outside_members import own_names
    try:
        with own_names(record.retained_parameters):
            return bind(parser, record)
    except CppDiagnostic as error:
        raise noted(error, 'in a default argument of ' + record.function.c_name)
    finally:
        leave(parser, saved)


def expand(parser, symbol, arguments, coord):
    if len(arguments) >= len(symbol.parameters):
        return list(arguments)
    if parser.template_function is not None or parser.instantiating_template:
        raise CppDiagnostic('cpp.unsupported.default-argument-context',
                            'default arguments at template call sites are not implemented', coord)
    from pcc.frontends.cpp.source_positions import Position
    outermost = parser.call_position is None and parser.default_argument_binding is None
    if outermost:
        parser.call_position = Position(parser, coord)
    try:
        return _expand(parser, symbol, arguments, coord)
    finally:
        if outermost:
            parser.call_position = None


def _expand(parser, symbol, arguments, coord):
    from pcc.frontends.cpp.parser import Expression
    result = list(arguments)
    declared = symbol if symbol.template_origin is None else symbol.template_origin
    for index, record in enumerate(declared.default_arguments[len(arguments):], len(arguments)):
        if record is None:
            raise CppDiagnostic('cpp.no-viable-overload', 'missing required argument', coord)
        if record.template_parameters is not None:
            result.append(_bind_call(parser, record, symbol, index))
            continue
        active = getattr(parser, 'default_argument_binding', None)
        forward_default = (active is not None and record.scope.parent is active.scope.parent
                           and record.scope.parent.kind == 'class'
                           and active.declaration_index is not None
                           and record.declaration_index is not None
                           and record.declaration_index > active.declaration_index)
        bound = _bind_used(parser, record)
        if forward_default:
            # CWG 361 leaves forward use of another class member's default
            # unsettled. Validate the declaration independently, but do not
            # silently admit the forward-use extension as C++17 support.
            raise CppDiagnostic('cpp.unsupported.default-argument-context',
                                'forward use of a later class default argument is not implemented', coord)
        if bound.node is None:
            result.append(_bind_call(parser, record, symbol, index))
            continue
        # Keep semantic dtype identity; deepcopy only the projected C AST.
        result.append(Expression(deepcopy(bound.node), bound.dtype,
                                 constant_fact=bound.constant_fact))
    return result
