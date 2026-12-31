"""Exception specifications, N4659 [except.spec].

The condition of a function template keeps its tokens. Each specialization that
needs the answer binds them ([except.spec]/13). So does the condition of a
member function or a constructor: its class is complete there ([class.mem]/6),
and the member of a class template binds it when an expression needs it. The
condition of a destructor, a conversion function or a defaulted constructor that
is no template is bound where it is written.
"""

from pcc.frontends.cpp.constants import KNOWN
from pcc.frontends.cpp.diagnostics import CppDiagnostic


def parse_exception_specification(parser, *, template=False, member=None):
    """N4659 [except.spec]/1-3: None leaves the declaration's default rule.

    Inert GNU attributes can follow it. A condition of a function `template`
    is kept, and one of a constructor of the class with the definition `member`.
    """
    specification = _specification(parser, template, member)
    parser._inert_attributes()
    return specification


def _specification(parser, template, member):
    if parser._peek().value == "noexcept":
        return parser._declaration_noexcept(template, None if _defaulted(parser) else member)
    if parser._peek().value == "throw":
        token = parser.cursor.take()
        parser._expect("(")
        if not parser._accept(")"):
            raise CppDiagnostic("cpp.invalid-exception-specification",
                                "C++17 permits only the empty throw() specification", token.coord)
        return True
    return None


def _defaulted(parser):
    """Whether `noexcept(...) = default` is ahead."""
    from pcc.frontends.cpp.parameter_packs import balanced_end
    tokens, end = parser.cursor.tokens, parser.cursor.position + 1
    if tokens[end].value == "(":
        end = balanced_end(tokens, end)
    return tokens[end].value == "=" and tokens[end + 1].value == "default"


def parse_noexcept(parser, template, member=None):
    """`noexcept` or `noexcept ( constant-expression )`: a bool, or a RetainedCondition.

    `member` is the definition of the class whose member function this declares.
    """
    token = parser._expect("noexcept")
    if parser._accept("(") is None:
        return True
    following = parser.cursor.tokens[parser.cursor.position:][:2]
    if following[0].kind == "ID" and following[0].value not in ("true", "false") or following[1].value != ")":
        if template:
            return TemplateCondition(parser)
        if member is not None:
            return MemberCondition(parser, member)
    value = _condition(parser, token.coord)
    parser._expect(")")
    return value


def _condition(parser, coord):
    # The real expression parser retains lookup and typed constant facts;
    # no token deletion or evaluation in the host language is involved.
    from pcc.frontends.cpp.static_asserts import constant_expression
    from pcc.frontends.cpp.lowered_unit import constant_argument
    expression = constant_argument(parser, lambda: constant_expression(parser), coord)
    fact = expression.constant_fact
    if fact is None or fact.status != KNOWN or not parser.types.integral_operand(expression.dtype):
        raise CppDiagnostic("cpp.unsupported.exceptions",
                            "noexcept declaration requires an implemented integral constant expression", coord)
    if fact.value not in (0, 1):
        raise CppDiagnostic("cpp.narrowing-conversion",
                            "noexcept requires a non-narrowing constant conversion to bool", coord)
    return bool(fact.value)


class RetainedCondition:
    """The tokens of a condition up to its closing parenthesis."""

    def __init__(self, parser):
        self.coord = parser._peek().coord
        tokens, depth = [], 0
        while depth or parser._peek().value != ")":
            token = parser.cursor.take()
            if token.kind == "EOF":
                raise CppDiagnostic("cpp.unsupported.syntax", "expected ')' after a noexcept condition", self.coord)
            depth += {"(": 1, ")": -1}.get(token.value, 0)
            tokens.append(token)
        parser._expect(")")
        self.tokens = tuple(tokens)

    def _bind(self, parser, symbol, scope, retained, serial):
        from pcc.frontends.cpp.members import object_pointer_type
        from pcc.frontends.cpp.outside_members import own_names
        from pcc.frontends.cpp.retained_class_templates import enter, leave
        from pcc.frontends.cpp.sema import Symbol
        saved = enter(parser, self.tokens, scope, retained, serial)
        try:
            if getattr(symbol, "class_owner", None) is not None and not getattr(symbol, "method_static", False):
                parser.member_function = symbol
                parser.this_symbol = Symbol("this", "value", self.coord, dtype=object_pointer_type(symbol))
            with own_names(retained):
                value = _condition(parser, self.coord)
            if parser._peek().kind != "EOF":
                raise CppDiagnostic("cpp.unsupported.syntax", "unexpected token in a noexcept condition",
                                    parser._peek().coord)
            return value
        except CppDiagnostic as error:
            raise CppDiagnostic(error.code, error.message + " (in the exception specification of "
                                + symbol.c_name + ")", error.coord)
        finally:
            leave(parser, saved)


class TemplateCondition(RetainedCondition):
    """The condition of a function template."""

    def __init__(self, parser):
        from pcc.frontends.cpp.sema import retained_serial
        self.serial = retained_serial(parser.scope)
        scope = parser.scope
        while scope.kind == "block":
            scope = scope.parent
        self.friend_scope = scope if scope.kind == "friend" else None
        self.parameters = tuple([symbol for symbol in parser.scope.names.values() if symbol.kind == "value"])
        super().__init__(parser)

    def bind(self, parser, symbol):
        from pcc.frontends.cpp.retained_class_templates import parameter_scope
        from pcc.frontends.cpp.sema import Scope, Symbol
        origin, arguments = symbol.template_origin, symbol.template_arguments
        definition = getattr(origin, "class_definition", None)
        outer = self.friend_scope
        if outer is None:
            outer = origin.owner if definition is None else definition.scope
        scope = parameter_scope(outer, origin.template_parameters, arguments)
        inner = Scope(scope)
        for source in self.parameters:
            dtype = origin.bind_signature_type(source.dtype, arguments)
            inner.declare(Symbol(source.name, "value", source.coord, dtype=dtype))
        return self._bind(parser, symbol, inner, scope, self.serial)


class MemberCondition(RetainedCondition):
    """The condition of a member function in its class."""

    def __init__(self, parser, definition):
        self.definition, self.scope = definition, parser.scope
        self.retained = parser.retained_parameters
        self.horizon = parser.scope.global_scope().definition_horizon
        super().__init__(parser)

    def bind(self, parser, symbol):
        if not self.definition.complete:
            raise CppDiagnostic("cpp.incomplete-exception-specification",
                                "the exception specification is not known before the end of the class", self.coord)
        return self._bind(parser, symbol, self.scope, self.retained, self.horizon)


def record(parser, symbol, specification):
    """Give the declaration its exception specification."""
    symbol.nonthrowing = specification is True
    if isinstance(specification, TemplateCondition):
        symbol.bind_condition = lambda specialization: specification.bind(parser, specialization)
    elif isinstance(specification, MemberCondition):
        symbol.nonthrowing_condition = lambda: specification.bind(parser, symbol)
        specification.definition.exception_conditions.append(symbol)


def bind_class(parser, definition):
    """Bind the conditions of a complete class, but not those of an instantiation."""
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    if getattr(definition.dtype, "instantiation", None) is None:
        for symbol in definition.exception_conditions:
            declare_nonthrowing(parser, symbol)
        definition.exception_conditions = []


def specialize(symbol, origin):
    """Give a specialization that of its template."""
    symbol.nonthrowing = origin.nonthrowing
    if origin.bind_condition is not None:
        symbol.nonthrowing_condition = lambda: origin.bind_condition(symbol)
