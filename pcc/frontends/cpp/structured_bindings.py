"""Structured bindings, N4659 [dcl.struct.bind]: `auto [a, b] = f();` in a block.

The initializer makes one hidden object, or a reference to one. Each name then
refers to an element of an array, to a non-static data member of a class, or to
what `get<i>()` gives for a class with a complete std::tuple_size. The names are
lowered as references. `decltype(a)` is the type of the element nevertheless,
and a name is no variable that a return statement could move from.

The declarations are parsed from tokens, so they follow the rules of ordinary
ones. A prvalue initializes the hidden object itself, which is the object that
`auto &&` would keep.
"""
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.range_loops import _declared, _parse, _scaffold
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import ConstType, ReferenceType, array_type, qualify_const, unqualified


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.structured-bindings", message, coord)


def invalid(coord, message):
    raise CppDiagnostic("cpp.invalid-structured-binding", message, coord)


def ahead(parser):
    """Whether the declaration here is `[const] auto [&|&&] [...`."""
    tokens, index, found = parser.cursor.tokens, parser.cursor.position, False
    while tokens[index].value in ("const", "auto"):
        found |= tokens[index].value == "auto"
        index += 1
    while tokens[index].value in ("&", "&&"):
        index += 1
    return found and tokens[index].value == "["


def parse(parser):
    """The declarations of the hidden object and of the names; the declaration is ahead, up to its `;`."""
    coord = parser._peek().coord
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        unsupported(coord, "a structured binding is not implemented in this template definition")
    constant, reference = False, ""
    while parser._peek().value != "[":
        token = parser.cursor.take()
        constant |= token.value == "const"
        if token.value in ("&", "&&"):
            if reference:
                invalid(token.coord, "a structured binding has at most one reference operator")
            reference = token.value
    names = _names(parser)
    tokens = _initializer(parser)
    source = _source(parser, names, tokens, coord)
    if tokens[0].value == "{":  # The one expression of the list initializes the object directly.
        tokens = _scaffold(parser, "(", coord) + tokens[1:-2] + _scaffold(parser, ");", coord)
    hidden = parser._fresh_projection_name("__pcc_cpp_binding_")
    kept = source.lvalue or source.assignment_result or source.xvalue_object is not None
    if reference == "&" and not kept and not constant:
        raise CppDiagnostic("cpp.reference-binding", "a non-const lvalue reference cannot refer to a temporary", coord)
    specifiers = "const auto " if constant else "auto "
    if array_type(source.dtype) and not (reference and kept):
        items = _copied_array(parser, source, constant, hidden, tokens, coord)
    else:
        specifiers += reference if kept else ""
        items = _declared(parser, _scaffold(parser, specifiers + hidden, coord) + tokens, coord)
    symbol = parser.scope.names[hidden]
    dtype = symbol.dtype.referent if isinstance(symbol.dtype, ReferenceType) else symbol.dtype
    if array_type(dtype):
        elements = [(hidden + "[%d]" % index, None) for index in range(_count(names, dtype.bound, coord))]
    elif is_class_type(dtype):
        require_complete(dtype, coord)
        elements = _tuple_elements(parser, symbol, dtype, names, coord)
        if elements is None:
            elements = _members(dtype, hidden, names, coord)
    else:
        invalid(coord, "a structured binding needs an array or an object of a class")
    for name, (element, entity) in zip(names, elements):
        initializer = " = " + element + ";"
        items += _declared(parser, _scaffold(parser, "auto &&", coord) + (name,) + _scaffold(
            parser, initializer, name.coord), name.coord)
        bound = parser.scope.names[name.value]
        bound.dtype = ReferenceType(bound.dtype.referent)
        bound.bound_type = bound.dtype.referent if entity is None else entity
    return items


def _names(parser):
    parser._expect("[")
    names = []
    while True:
        if parser._peek().kind != "ID":
            invalid(parser._peek().coord, "a structured binding declares identifiers")
        names.append(parser._identifier())
        if parser._accept("]"):
            return names
        parser._expect(",")


def _initializer(parser):
    """The tokens of the initializer with the `;` that ends it."""
    if parser._peek().value not in ("=", "(", "{"):
        invalid(parser._peek().coord, "a structured binding requires an initializer")
    start, depth = parser.cursor.position, 0
    while depth or parser._peek().value != ";":
        token = parser.cursor.take()
        if token.kind == "EOF":
            parser._expect(";")
        depth += (token.value in ("(", "[", "{")) - (token.value in (")", "]", "}"))
    parser._expect(";")
    return tuple(parser.cursor.tokens[start:parser.cursor.position])


def _source(parser, names, tokens, coord):
    """The expression that the initializer has, for its type and value category alone."""
    from pcc.frontends.cpp.placeholder_types import _initializer as read
    if tokens[0].value == "=" and tokens[1].value == "{":
        invalid(coord, "a braced list has no type to decompose")

    def whole():
        expression = read(parser, coord)
        if parser._peek().value != ";":
            invalid(parser._peek().coord, "a structured binding is the only declarator of its declaration")
        return expression

    parent = parser.scope
    parser.scope = Scope(parent)
    parser.unevaluated_depth += 1
    depth, parser.placeholder_depth = parser.placeholder_depth, parser.unevaluated_depth
    try:
        for name in names:
            parser.scope.declare(Symbol(name.value, "placeholder", name.coord))
        return _parse(parser, tokens, coord, whole)
    finally:
        parser.unevaluated_depth -= 1
        parser.placeholder_depth = depth
        parser.scope = parent


def _copied_array(parser, source, constant, hidden, tokens, coord):
    """[dcl.struct.bind]/1: each element of the hidden array is a copy of the one of the initializer."""
    if not source.lvalue or array_type(source.dtype.element) or type(source.dtype.bound) is not int:
        unsupported(coord, "a structured binding that copies this array is not implemented")
    origin = parser._fresh_projection_name("__pcc_cpp_binding_")
    items = _declared(parser, _scaffold(parser, "auto &" + origin, coord) + tokens, coord)
    element = unqualified(source.dtype.element)
    element = qualify_const(element) if constant or isinstance(source.dtype.element, ConstType) else element
    clauses = ", ".join("%s[%d]" % (origin, index) for index in range(source.dtype.bound))
    declarator = _scaffold(parser, "%s[%d] = {%s};" % (hidden, source.dtype.bound, clauses), coord)
    copies = _parse(parser, declarator, coord, lambda: parser._init_declarator_list(element, True))
    return items + (copies if isinstance(copies, list) else [copies])


def _count(names, count, coord):
    if len(names) != count:
        invalid(coord, "%d names for %s elements" % (len(names), count))
    return count


def _members(dtype, hidden, names, coord):
    """[dcl.struct.bind]/4: the members of the class itself, or of the one base class that has members."""
    owner = unqualified(dtype)
    if owner.closure is not None or owner.is_union:
        unsupported(coord, "a structured binding for this class is not implemented")
    holders = [current for current in _hierarchy(owner) if current.definition.members]
    if len(holders) > 1:
        invalid(coord, "the members of the class are in more than one class")
    members = holders[0].definition.members if holders else ()
    if any(member.name == "<unnamed>" for member in members):
        invalid(coord, "a class with an anonymous union has no structured binding")
    _count(names, len(members), coord)
    if any(member.bit_width for member in members):
        unsupported(coord, "a structured binding for a bit-field is not implemented")
    return [(hidden + "." + member.name, member.dtype if isinstance(member.dtype, ReferenceType) else None)
            for member in members]


def _hierarchy(owner):
    result = [owner]
    for base in owner.definition.bases:
        for current in _hierarchy(unqualified(base.dtype)):
            if current not in result:
                result.append(current)
    return result


def _tuple_elements(parser, symbol, dtype, names, coord):
    """[dcl.struct.bind]/3: `get<i>()` and std::tuple_element, or None without a complete std::tuple_size."""
    from pcc.frontends.cpp.inheritance import find_member
    from pcc.frontends.cpp.sema import argument_dependent_lookup
    standard = parser.scope.global_scope().names.get("std")
    if standard is None or "tuple_size" not in standard.namespace_scope.names:
        return None
    whole, plain = (parser._fresh_projection_name("__pcc_cpp_binding_") for _ in range(2))
    parser.scope.names[whole] = Symbol(whole, "type", coord, dtype=dtype)
    parser.scope.names[plain] = Symbol(plain, "type", coord, dtype=unqualified(dtype))

    def read(source, action):
        return _parse(parser, _scaffold(parser, source, coord), coord, action)

    size = unqualified(read("std::tuple_size<" + plain + ">", parser._type))
    if getattr(size, "complete_layout", None) is not None and not size.complete:
        try:
            size.complete_layout(coord)
        except CppDiagnostic as error:
            if error.code != "cpp.incomplete-class" or size.definition is not None:
                raise
    if size.definition is None or find_member(size, "value")[0] is None:
        return None
    count = parser._constant_fact(read("std::tuple_size<" + plain + ">::value", parser._expression)).value
    _count(names, count, coord)
    value = symbol.name
    if not (isinstance(symbol.dtype, ReferenceType) and not symbol.dtype.rvalue):
        value = "static_cast<" + whole + " &&>(" + value + ")"
    member, _path = find_member(unqualified(dtype), "get")
    if member is not None and any(_takes_value(candidate) for candidate in getattr(member, "overloads", ())):
        form = value + ".template get<%d>()"
    else:
        found = argument_dependent_lookup("get", [dtype], None, coord)
        if found is None:
            invalid(coord, "no 'get' is found for the elements of this class")
        alias = parser._fresh_projection_name("__pcc_cpp_binding_")
        parser.scope.names[alias] = found
        form = alias + "<%d>(" + value + ")"
    return [(form % index, read("typename std::tuple_element<%d, %s>::type" % (index, whole), parser._type))
            for index in range(count)]


def _takes_value(candidate):
    """Whether this is a function template whose first parameter is a value."""
    from pcc.frontends.cpp.templates import ValueParameter
    parameters = candidate.template_parameters
    return bool(parameters) and isinstance(parameters[0], ValueParameter)
