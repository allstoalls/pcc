"""Lambda-expressions ([expr.prim.lambda]).

Each lambda-expression defines a class that has one member for each capture and
a member function `operator()` with the parameters and the body of the lambda.
The names in the body are looked up from the enclosing function. A captured
name then denotes the member: a copy, or a pointer to the entity that is
captured by reference. The members have names that no program can use.

A capture default captures every automatic object that the tokens of the body
name, and `this` if they name a member. That can be more than the odr-uses
that [expr.prim.lambda.capture]/7 lists. The size of the closure object is
unspecified, so a program cannot tell.

The body is an ordinary function definition of this unit. Its class has a
unique name, so specializations for it are local to the unit too.
deduced_results.py finds a result type that is not written. The function of a generic
lambda is a member template with a parameter for each `auto`.

A lambda in a default argument or default member initializer, a pack or `*this` as a capture,
and the copy of an object whose class is empty or has a copy constructor or a
destructor stay explicit gaps. closure_pointers.py converts a closure to a function pointer.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import KNOWN, not_constant
from pcc.frontends.cpp.declarators import separator_at
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import ConstType, PointerType, array_type, contains_function, unqualified


class Capture:
    """One member of a closure: the entity, how it is captured, and the tokens that initialize it."""

    def __init__(self, name, tokens, coord, by_reference, symbol=None, written=True):
        self.name, self.tokens, self.coord = name, tokens, coord
        self.by_reference, self.symbol = by_reference, symbol
        self.written = written  # Not added by a capture default.
        self.field = self.dtype = None


class Closure:
    """What the body of one lambda-expression can name."""

    def __init__(self, dtype, scope, captures, this, mutable):
        self.dtype, self.scope, self.captures, self.this = dtype, scope, captures, this
        self.mutable = mutable
        self.length = None  # The number of tokens after the `[`.
        self.default_argument = None  # The DefaultArgument that has the lambda-expression.
        self.enclosing_this = None  # The type of `this` around the lambda-expression.

    def capture_of(self, symbol):
        for capture in self.captures:
            if capture.symbol is symbol:
                return capture
        return None


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.lambda", message, coord)


def introducer_ahead(tokens, index):
    """Whether the `[` at `index` starts a lambda-expression, not a subscript or an array declarator."""
    before = tokens[index - 1]
    return tokens[index].value == "[" and before.value in (
        "=", "(", ",", "{", "}", ";", "return", "?", ":", "&&", "||", "!", "+")


def active(parser):
    """The closure whose body is being read, or None."""
    owner = getattr(getattr(parser, "member_function", None), "class_owner", None)
    return None if owner is None else getattr(owner, "closure", None)


def expression(parser, coord):
    """The value of the lambda-expression whose `[` was taken."""
    if parser.unevaluated_depth > parser.placeholder_depth:
        raise CppDiagnostic("cpp.lambda-unevaluated",
                            "a lambda-expression cannot appear in an unevaluated operand", coord)
    if (parser.parsing_template or parser.instantiating_template or parser.template_function is not None
            or getattr(parser, "class_template_method", None) is not None):
        unsupported(coord, "a lambda-expression is not implemented in this template definition")
    if getattr(parser, "default_initializer_receivers", None) is not None:
        unsupported(coord, "a lambda-expression in this default value is not implemented")
    # The initializer of a placeholder type is read twice and has one type, and so has a default value, which is
    # bound where it is declared and where it is used.
    first = parser.cursor.tokens[parser.cursor.position - 1]
    default = parser.default_argument_binding
    # An instance of a variable template has the parameters of its own.
    function = (default.owner if default is not None else getattr(parser.member_function, "default_initializer_of", None)
                or parser.current_function or parser.member_function or parser.retained_parameters)
    start = parser.cursor.position
    entry = parser.closures.get(id(first))
    if entry is not None and entry[0] is first and entry[1] is function:
        closure = entry[2]
        parser.cursor.position += closure.length
    else:
        closure = _define(parser, coord)
        closure.length = parser.cursor.position - start
        parser.closures[id(first)] = (first, function, closure)
    return _object(parser, closure, coord)


def _define(parser, coord):
    from pcc.frontends.cpp.inline_constructors import _balanced, collect_body
    default, captures, this = _introducer(parser, coord)
    if default is not None and not _in_function(parser):
        _invalid(coord, "a lambda-expression outside a function has no capture default")
    start = parser.cursor.position
    if parser._peek().value == "(":
        _balanced(parser, "(")
    parameters, header = _generic(parser, tuple(parser.cursor.tokens[start:parser.cursor.position]))
    mutable, specifiers, result = False, (), None
    while parser._peek().value == "__attribute__" or parameters and parser._peek().value in (
            "mutable", "constexpr", "noexcept"):
        if parser._inert_attributes() or parser._peek().value not in ("mutable", "constexpr", "noexcept"):
            continue
        token = parser.cursor.take()
        if token.value == "mutable":
            mutable = True
        elif token.value == "noexcept":
            start = parser.cursor.position - 1
            if parser._peek().value == "(":
                _balanced(parser, "(")
            specifiers += tuple(parser.cursor.tokens[start:parser.cursor.position])
    if parameters and parser._accept("->"):
        start = parser.cursor.position
        while parser._peek().value != "{":
            if parser._peek().kind == "EOF" or parser._peek().value in (";", ")", "}"):
                raise CppDiagnostic("cpp.unsupported.syntax", "expected the body of a lambda-expression",
                                    parser._peek().coord)
            if parser._peek().value == "(":
                _balanced(parser, "(")
            else:
                parser.cursor.take()
        result = tuple(parser.cursor.tokens[start:parser.cursor.position])
    if parser._peek().value != "{":
        raise CppDiagnostic("cpp.unsupported.syntax", "expected the body of a lambda-expression",
                            parser._peek().coord)
    body = tuple(collect_body(parser))
    if default is not None:
        this = _implicit_captures(parser, default, captures, parameters + body) or this
    for capture in captures:
        _bind_capture(parser, capture)
    if this:
        this = Capture("this", (_this_token(parser, coord),), coord, False)
        _bind_capture(parser, this)
    else:
        this = None

    return _class(parser, coord, captures, this, mutable, header, parameters, specifiers, result, body)


def _in_function(parser):
    """[expr.prim.lambda.capture]/3: whether the innermost scope is a block or a default member initializer."""
    default = parser.default_argument_binding
    if default is None:
        return parser.current_function is not None or parser.member_function is not None
    scope = default.scope.parent
    while scope is not None and scope.kind not in ("block", "class", "namespace"):
        scope = scope.parent
    return scope is not None and scope.kind == "block"


def _check_default(parser, symbol, coord):
    """[expr.prim.lambda.capture]/9: a default argument captures no local entity."""
    if parser.default_argument_binding is not None:
        _invalid(coord, "a lambda-expression in a default argument cannot capture '" + symbol.name + "'")


def _generic(parser, parameters):
    """[expr.prim.lambda.closure]/3: an invented template parameter for each `auto`. Returns the clause and the header."""
    result, header, depth = [], [], 0
    for index, token in enumerate(parameters):
        depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(token.value, 0)
        if token.value != "auto":
            result.append(token)
            continue
        if depth != 1 or parameters[index - 1].value == "<":
            unsupported(token.coord, "this placeholder type of a lambda parameter is not implemented")
        after = index + 1
        while parameters[after].value in ("const", "&", "&&", "*"):
            after += 1
        name = parser._fresh_projection_name("__pcc_auto_")
        header.append(_token(parser, "class", token.coord))
        if parameters[after].value == "...":
            header.append(_token(parser, "...", token.coord))
        header += [_token(parser, name, token.coord), _token(parser, ",", token.coord)]
        result.append(_token(parser, name, token.coord))
    if not header:
        return tuple(parameters), ()
    coord = parameters[0].coord
    return tuple(result), (_token(parser, "template", coord), _token(parser, "<", coord), *header[:-1],
                           _token(parser, ">", coord))


def _token(parser, source, coord):
    from pcc.frontends.cpp.parser import CppToken
    token = parser._tokenize(source, coord.file)[0]
    return CppToken(token.kind, token.value, coord)


def _this_token(parser, coord):
    from pcc.frontends.cpp.parser import CppToken
    return CppToken("ID", "this", coord)


def _invalid(coord, message):
    raise CppDiagnostic("cpp.invalid-lambda-capture", message, coord)


def _introducer(parser, coord):
    """The capture default, the captures written after it, and whether `this` is one of them."""
    default, captures, this, names, first = None, [], False, set(), True
    while not parser._accept("]"):
        if not first:
            parser._expect(",")
        token = parser.cursor.take()
        if first and token.value in ("&", "=") and parser._peek().value in (",", "]"):
            default, first = token.value, False
            continue
        first = False
        by_reference = token.value == "&"
        if by_reference:
            token = parser.cursor.take()
        if token.value == "*" and parser._peek().value == "this":
            unsupported(token.coord, "the capture of a copy of the object is not implemented")
        if token.value == "this":
            if by_reference or this or default == "=":
                _invalid(token.coord, "'this' cannot be captured this way")
            this = True
            continue
        if token.kind != "ID":
            raise CppDiagnostic("cpp.unsupported.syntax", "expected a capture", token.coord)
        if token.value in names:
            _invalid(token.coord, "'" + token.value + "' is captured twice")
        names.add(token.value)
        if parser._peek().value in ("=", "{", "("):
            captures.append(_init_capture(parser, token, by_reference))
            continue
        if parser._peek().value.startswith("."):
            unsupported(token.coord, "the capture of a parameter pack is not implemented")
        if default == "&" and by_reference or default == "=" and not by_reference:
            _invalid(token.coord, "'" + token.value + "' is captured the way that the default does")
        symbol = parser.scope.lookup(token.value)
        if symbol is None:
            raise CppDiagnostic("cpp.undeclared", "undeclared name '" + token.value + "'", token.coord)
        if not _automatic(symbol):
            _invalid(token.coord, "'" + token.value + "' is not an automatic object of the enclosing function")
        _check_default(parser, symbol, token.coord)
        _check_binding(parser, symbol, token.coord)
        captures.append(Capture(token.value, (token,), token.coord, by_reference, symbol))
    return default, captures, this


def _init_capture(parser, token, by_reference):
    """`name = expression` declares a new object, or a reference, for the body."""
    if not parser._accept("="):
        unsupported(token.coord, "this initializer of a capture is not implemented")
    from pcc.frontends.cpp.template_defaults import opens_arguments
    start, depth, lists = parser.cursor.position, 0, []
    while depth or lists or parser._peek().value not in (",", "]"):
        value = parser._peek().value
        if parser._peek().kind == "EOF":
            parser._expect("]")
        if value == "<" and opens_arguments(parser, parser.cursor.position):
            lists.append(depth)
        elif value in (">", ">>"):
            for _ in value:
                if lists and lists[-1] == depth:
                    lists.pop()
        depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(value, 0)
        parser.cursor.take()
    tokens = tuple(parser.cursor.tokens[start:parser.cursor.position])
    if not tokens:
        raise CppDiagnostic("cpp.unsupported.syntax", "expected the initializer of a capture", token.coord)
    capture = Capture(token.value, tokens, token.coord, by_reference)
    capture.symbol = Symbol(token.value, "value", token.coord)
    capture.symbol.init_capture = True
    return capture


def _automatic(symbol):
    return (symbol.kind == "value" and symbol.owner is not None and symbol.owner.kind == "block"
            and getattr(symbol, "jump_entry", None) != "static")


def _implicit_captures(parser, default, captures, tokens):
    """Add what the capture default captures; return whether that includes `this`."""
    this, known = False, [capture.symbol for capture in captures]
    named = {capture.name for capture in captures}
    for index, token in enumerate(tokens):
        if token.value == "this":
            this = True
        if (token.kind != "ID" or token.value in named
                or index and (tokens[index - 1].value in (".", "->", "::")
                              or index > 1 and separator_at(tokens, index - 2))
                or separator_at(tokens, index + 1)):
            continue
        symbol = parser.scope.lookup(token.value)
        if symbol is None or any(symbol is other for other in known):
            continue
        if getattr(symbol, "class_owner", None) is not None:
            this = this or symbol.kind in ("member", "function")
        elif _automatic(symbol) and symbol.dtype is not None and not getattr(symbol, "value_only_constant", False):
            known.append(symbol)
            _check_default(parser, symbol, token.coord)
            _check_binding(parser, symbol, token.coord)
            captures.append(Capture(token.value, (token,), token.coord, default == "&", symbol, written=False))
    return this and parser.this_symbol is not None and (
        active(parser) is None or active(parser).this is not None)


def _bind_capture(parser, capture):
    """Find the type of the member and check that this owner can copy such an object."""
    expression = _initializer(parser, capture, unevaluated=True)
    dtype = expression.dtype
    if capture.symbol is not None and getattr(capture.symbol, "init_capture", False):
        if not capture.by_reference:
            from pcc.frontends.cpp.placeholder_types import initializer_type
            dtype = initializer_type(parser, expression, capture.coord)
        capture.symbol.dtype = dtype
    capture.dtype = dtype
    if capture.by_reference:
        if not expression.lvalue or expression.bit_field:
            unsupported(capture.coord, "only an ordinary object can be captured by reference")
        return
    if array_type(dtype) or contains_function(dtype) and not isinstance(unqualified(dtype), PointerType):
        unsupported(capture.coord, "the copy of an array or a function in a closure is not implemented")


def _initializer(parser, capture, unevaluated=False):
    """The entity, or the initializer of the capture, as an expression of the enclosing function."""
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    cursor = parser.cursor
    parser.cursor = TokenCursor(capture.tokens + (CppToken("EOF", "", capture.coord),))
    depth = parser.placeholder_depth
    if unevaluated:
        parser.unevaluated_depth += 1
        parser.placeholder_depth = parser.unevaluated_depth
    try:
        expression = parser._primary() if len(capture.tokens) == 1 else parser._expression()
        if parser._peek().kind != "EOF":
            raise CppDiagnostic("cpp.unsupported.syntax", "unexpected token in a capture", parser._peek().coord)
        return expression
    finally:
        if unevaluated:
            parser.unevaluated_depth -= 1
            parser.placeholder_depth = depth
        parser.cursor = cursor


def _class(parser, coord, captures, this, mutable, header, parameters, specifiers, result, body):
    """Define the closure class. `result` has the tokens of the result type, or is None."""
    from pcc.frontends.cpp.classes import ClassType, _parse_class_definition, project_class_declarations
    from pcc.frontends.cpp.parser import CppToken
    from pcc.frontends.cpp.retained_class_templates import enter, leave

    def scaffold(source):
        return tuple(CppToken(token.kind, token.value, coord)
                     for token in parser._tokenize(source, coord.file)[:-1])

    name = parser._fresh_projection_name("__pcc_closure_")
    dtype = ClassType(name, (name,), coord, internal_linkage=True, declaration_scope=parser.scope)
    members = []
    for capture in captures + ([] if this is None else [this]):
        member = Capture(capture.name, capture.tokens, capture.coord, capture.by_reference, capture.symbol)
        member.dtype = capture.dtype
        members.append(member)
    closure = dtype.closure = Closure(dtype, parser.scope, members if this is None else members[:-1],
                                      None if this is None else members[-1], mutable)
    closure.default_argument = parser.default_argument_binding
    around = active(parser)
    closure.enclosing_this = around.enclosing_this if around is not None else (
        None if parser.this_symbol is None else parser.this_symbol.dtype)
    scope = Scope(parser.scope)
    tokens = scaffold("{")
    for member in members:
        alias = parser._fresh_projection_name("__pcc_capture_type_")
        member.field = parser._fresh_projection_name("__pcc_capture_")
        stored = PointerType(member.dtype) if member.by_reference else unqualified(member.dtype)
        scope.declare(Symbol(alias, "type", member.coord, dtype=stored))
        tokens += scaffold(alias + " " + member.field + ";")
    # An init-capture is a declaration of its own, in front of the body's scope.
    names = Scope(scope)
    for member in closure.captures:
        if getattr(member.symbol, "init_capture", False):
            names.declare(member.symbol)
    tokens += (header + scaffold("auto operator()") + (parameters or scaffold("()")) + scaffold("" if mutable else "const")
               + specifiers + (() if result is None else scaffold("->") + result) + body + scaffold("}"))
    root = parser.scope.global_scope()
    saved = enter(parser, tokens, names, parser.retained_parameters, root.definition_horizon)
    try:
        record = _parse_class_definition(parser, scaffold("struct")[0], dtype)
    finally:
        leave(parser, saved)
    written = [capture.name for capture in captures if capture.written]
    for method in dtype.definition.scope.names["operator()"].overloads:
        for parameter in method.parameter_symbols:
            if parameter is not None and parameter.name in written:
                raise CppDiagnostic("cpp.lambda-capture-parameter",
                                    "a parameter cannot have the same name as a capture", coord)
    parser.retained_class_records = True
    from pcc.frontends.cpp.closure_pointers import declare as declare_conversion
    for declaration in project_class_declarations(record, dtype.definition):
        if not isinstance(declaration, c_ast.FuncDef):
            parser.class_template_declarations.append(declaration)
        else:
            parser.closure_definitions.append(declaration)
            declare_conversion(closure, declaration, coord)
    return closure


def _object(parser, closure, coord):
    """The closure object, whose members are initialized from the enclosing function."""
    from pcc.frontends.cpp.aggregate_construction import constructed_members, prvalue
    from pcc.frontends.cpp.class_values import value
    from pcc.frontends.cpp.empty_values import empty_object
    members = closure.captures + ([] if closure.this is None else [closure.this])
    if not members:
        result = empty_object(parser, closure.dtype, coord)
        result.closure_object = True
        return result
    if constructed_members(closure.dtype):
        from pcc.frontends.cpp.initializers import ListInitializer
        clauses = [parser._unary_expression("&", _initializer(parser, member), member.coord) if member.by_reference
                   else _initializer(parser, member) for member in members]
        return prvalue(parser, closure.dtype, ListInitializer(clauses, coord), coord)
    nodes = []
    for member in members:
        expression = _initializer(parser, member)
        if member.by_reference:
            node = expression.node
            nodes.append(node.expr if isinstance(node, c_ast.UnaryOp) and node.op == "*"
                         else c_ast.UnaryOp("&", node, member.coord))
        else:
            nodes.append(_copied(parser, expression, unqualified(member.dtype), member.coord))
    name = parser._fresh_projection_name("__pcc_cpp_temporary_")
    declaration = parser._decl(name, closure.dtype, coord, c_ast.InitList(nodes, coord))
    return value(c_ast.StmtExpr(c_ast.Compound([declaration, c_ast.ID(name, coord)], coord), coord),
                 closure.dtype, coord)


def _copied(parser, expression, dtype, coord):
    from pcc.frontends.cpp.class_values import same_class_value
    from pcc.frontends.cpp.empty_values import element_conversion
    copied = same_class_value(parser, expression, dtype)
    return element_conversion(parser)(expression, dtype, coord) if copied is None else copied


def _check_binding(parser, symbol, coord):
    """N4659 [expr.prim.lambda.capture]/8: only C++20 captures a structured binding."""
    if getattr(symbol, "bound_type", None) is not None and not parser.cpp20:
        raise CppDiagnostic("cpp.invalid-lambda-capture", "a closure cannot capture a structured binding before C++20",
                            coord)


def captured(parser, closure, symbol, coord):
    """What a name of the enclosing function denotes in the body of a closure, or None for another name."""
    default = closure.default_argument
    if default is not None and not parser.unevaluated_depth and any(
            [parameter is symbol and symbol.kind == "value" for parameter in default.parameters]):
        raise CppDiagnostic("cpp.default-argument-parameter-use",
                            "a parameter cannot be potentially evaluated in a default argument", coord)
    if symbol.kind != "value" or symbol.owner is None or not _enclosing(closure, symbol):
        return None
    if getattr(symbol, "value_only_constant", False) or getattr(symbol, "inline_object", None) is not None:
        return None
    if getattr(symbol, "jump_entry", None) == "static" or getattr(symbol, "static_data_member", False):
        return None
    capture = closure.capture_of(symbol)
    fact = symbol.constant_fact if isinstance(symbol.dtype, ConstType) else None
    known = fact is not None and fact.status == KNOWN and symbol.initialization_complete
    if capture is None:
        if known:
            from pcc.frontends.cpp.static_data_members import outer_value
            return outer_value(parser, symbol, "cpp.lambda-uncaptured", coord)
        if parser.unevaluated_depth:
            return None  # [basic.def.odr]/4: this use needs no object, so the name has its declared type.
        raise CppDiagnostic("cpp.lambda-uncaptured",
                            "a closure cannot use the object '" + symbol.name + "' that it does not capture", coord)
    result = _member(parser, closure, capture, coord)
    if known:
        result.constant_fact = fact
    result.decltype_entity = getattr(symbol, "bound_type", symbol.dtype)
    return result


def _enclosing(closure, symbol):
    scope = closure.scope
    while scope is not None and scope.kind != "namespace":
        if symbol.owner is scope:
            return True
        scope = scope.parent
    return getattr(symbol, "init_capture", False) and closure.capture_of(symbol) is not None


def _member(parser, closure, capture, coord):
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.types import qualify_const
    field = closure.dtype.definition.scope.names[capture.field]
    node = c_ast.StructRef(c_ast.ID(parser.this_symbol.c_name, coord), "->", c_ast.ID(field.c_name, coord), coord)
    dtype = capture.dtype
    if capture.by_reference:
        node = c_ast.UnaryOp("*", node, coord)
    elif not closure.mutable:
        dtype = qualify_const(dtype)
    known = is_class_type(dtype) or unqualified(dtype) == "nullptr"
    return Expression(node, dtype, True, constant_fact=not_constant(dtype, "a captured object", coord),
                      discarded_known=known)


def captured_this(parser, closure, coord):
    """The value of `this` in the body of a closure."""
    from pcc.frontends.cpp.parser import Expression
    if closure.this is None and closure.enclosing_this is not None and parser.unevaluated_depth:
        dtype = closure.enclosing_this  # [basic.def.odr]/4: this use needs no object.
        return Expression(c_ast.ID(parser.this_symbol.c_name, coord), dtype,
                          constant_fact=not_constant(dtype, "implicit object parameter", coord))
    if closure.this is None:
        raise CppDiagnostic("cpp.lambda-uncaptured", "a closure cannot use the object that it does not capture", coord)
    node = _member(parser, closure, closure.this, coord).node
    dtype = closure.this.dtype
    return Expression(node, dtype, constant_fact=not_constant(dtype, "implicit object parameter", coord))
