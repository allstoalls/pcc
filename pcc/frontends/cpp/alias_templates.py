"""Alias templates, N4659 [temp.alias], [dcl.typedef]/2.

A template-id that names an alias template is equivalent to the type that its
type-id gives for the arguments. The type-id is kept as tokens and parsed for
each template-id, with the parameters declared as the argument types and
constants. It has no name of its own in the type system or in a mangled name.

Lookup in namespaces sees only the declarations that precede the template, as
for the other retained definitions ([temp.nondep]/1). A type-id that no
template-id uses is not checked. [temp.res]/8 requires no diagnostic for it.

A second declaration of the same alias template has no effect. It must have the
same kinds of parameters and name the same type. Expressions over template
parameters are compared by their tokens, and names by what they find.

A template can be a member of a class or of a class template specialization,
which binds its members for each argument list. `typename C<T>::template A<U>`
names it. In the signature of a function
template that keeps its tokens, a template-id can have dependent arguments. Its
type-id then gives the dependent type that the same type written out gives, also
in the mangled name. Other dependent template-ids keep their diagnostic.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic, noted
from pcc.frontends.cpp.sema import Symbol, declaration_serial


class AliasTemplatePattern:
    def __init__(self, name, parameters, scope, coord, pack):
        self.name, self.parameters, self.scope, self.coord = name, parameters, scope, coord
        self.type_id, self.definition_serial = (), None
        # Whether an expression over the parameters forms the type.
        self.names_expression = False
        self.types = {}  # The type for each list of arguments without a template parameter.
        self.hidden = None  # An outer declaration of the same name that the type-id names.
        # An unnamed pack still requires binding and checking each argument.
        self.variadic = pack is not None
        if self.variadic:
            self.pack_name, self.pack_type = pack
            self.expansions = {}  # The type-id for each number of elements.


_TYPE_KEYS = frozenset(("class", "struct", "union", "enum"))


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.alias-templates", message, coord)


def _defines_type(tokens, opening):
    """Whether the `{` at `opening` starts the members of a class or an enumeration."""
    index = opening - 1
    while tokens[index].value not in _TYPE_KEYS and tokens[index].value not in "()[]{}<>;=":
        index -= 1
    return tokens[index].value in _TYPE_KEYS


def parse_declaration(parser, parameters, parent, member_definition, pack=None):
    """`using name = type-id;` after its template-head."""
    parser._expect("using")
    name = parser._identifier()
    if member_definition is not None and name.value == member_definition.dtype.name:
        raise CppDiagnostic("cpp.class-name-member",
                            "a member alias template cannot have its enclosing class name", name.coord)
    if parser._peek().value in ("[", "__attribute__"):
        unsupported(name.coord, "attributes of an alias template are not implemented")
    parser._expect("=")
    pattern = AliasTemplatePattern(name.value, tuple(parameters), parent, name.coord, pack)
    start, depth = parser.cursor.position, 0
    while depth or parser._peek().value != ";":
        token = parser.cursor.take()
        if token.kind == "EOF":
            parser._expect(";")
        if token.value == "{" and _defines_type(parser.cursor.tokens, parser.cursor.position - 1):
            # [temp.alias]/3: the type-id shall not define a class or an enumeration.
            raise CppDiagnostic("cpp.invalid-alias", "an alias template cannot define a type", token.coord)
        depth += {"(": 1, "[": 1, "{": 1, ")": -1, "]": -1, "}": -1}.get(token.value, 0)
    pattern.type_id = tuple(parser.cursor.tokens[start:parser.cursor.position])
    from pcc.frontends.cpp.retained_types import type_id_names_expression
    pattern.names_expression = type_id_names_expression(parser, start, pattern)
    if not pattern.type_id:
        raise CppDiagnostic("cpp.invalid-alias", "an alias template requires a type-id", name.coord)
    parser._expect(";")
    for index, token in enumerate(pattern.type_id):
        if token.value == name.value and pattern.hidden is None:
            pattern.hidden = parent.lookup(name.value)  # [basic.scope.pdecl]/3: what the name means in the type-id.
            if pattern.hidden is None and (not index or pattern.type_id[index - 1].value not in (
                    ":", "::", ".", "->", "template")):
                raise CppDiagnostic("cpp.undeclared", "undeclared name '" + name.value + "'", token.coord)
    if member_definition is not None:
        # A specialization is bound at a use, and sees what its template saw.
        instantiation = getattr(member_definition.dtype, "instantiation", None)
        pattern.definition_serial = (declaration_serial() if instantiation is None
                                     else instantiation.pattern.definition_serial)
        symbol = parent.declare(Symbol(name.value, "alias-template", name.coord, dtype=pattern))
        symbol.class_owner, symbol.access = member_definition.dtype, member_definition.access
        return
    previous = parent.names.get(name.value)
    if previous is not None and previous.kind == "alias-template":
        pattern.definition_serial = declaration_serial()
        _check_redeclaration(parser, previous.dtype, pattern)
        return
    pattern.definition_serial = declaration_serial()
    parent.declare(Symbol(name.value, "alias-template", name.coord, dtype=pattern))


def _check_redeclaration(parser, first, second):
    """[temp.alias]/1, [temp.over.link]/5: a second declaration must name the same type."""
    from pcc.frontends.cpp.retained_types import holds_tokens
    from pcc.frontends.cpp.template_defaults import has_default
    from pcc.frontends.cpp.templates import type_key
    for parameter in second.parameters:
        if has_default(parameter):
            unsupported(parameter.coord, "a default argument in a redeclaration of an alias template is not implemented")
    if first.variadic or second.variadic:
        unsupported(second.coord, "a redeclaration of a variadic alias template is not implemented")
    if _parameter_kinds(first) == _parameter_kinds(second):
        if _named_by_position(first) == _named_by_position(second) and _same_lookups(first):
            return
        types = [_type_id(parser, pattern, first.parameters, True) for pattern in (first, second)]
        for dtype in types:
            if holds_tokens(dtype) is not None:
                unsupported(second.coord, "a redeclaration of alias template '" + first.name
                            + "' with another expression is not implemented")
        if type_key(types[0]) == type_key(types[1]):
            return
    raise CppDiagnostic("cpp.redeclaration", "alias template '" + first.name
                        + "' was declared with another type", second.coord)


def _same_lookups(pattern):
    """Whether each name of the first type-id still finds what it found there."""
    names = {parameter.name for parameter in pattern.parameters}
    root = pattern.scope.global_scope()
    horizon = root.definition_horizon
    for position, token in enumerate(pattern.type_id):
        if (token.kind != "ID" or token.value in names
                or position and pattern.type_id[position - 1].value in (":", "::")):
            continue
        root.definition_horizon = pattern.definition_serial
        try:
            found = pattern.scope.lookup(token.value)
        finally:
            root.definition_horizon = horizon
        if pattern.scope.lookup(token.value) is not found:
            return False
    return True


def _parameter_kinds(pattern):
    from pcc.frontends.cpp.templates import parameter_kind
    return list(map(parameter_kind, pattern.parameters))


def _named_by_position(pattern):
    positions = {parameter.name: index for index, parameter in enumerate(pattern.parameters) if parameter.name}
    return [positions.get(token.value, token.value) if token.kind == "ID" else token.value
            for token in pattern.type_id]


def named_type(parser, template, coord):
    """The type that the template-id at `<` names, as the symbol of a typedef-name."""
    from pcc.frontends.cpp.class_templates import TemplateIdPattern, bind_arguments
    from pcc.frontends.cpp.templates import TypeParameter, ValueParameter
    pattern = template.dtype
    if parser._peek().value != "<":
        raise CppDiagnostic("cpp.invalid-template-name",
                            "alias template '" + pattern.name + "' requires its template arguments", coord)
    signature = getattr(parser, "function_template_type_patterns", False) or bool(parser.partial_template_patterns)
    arguments = bind_arguments(parser, pattern, allow_function_patterns=signature)
    dependent = signature and any(_dependent(argument) for argument in arguments)
    if dependent or parser.encoding_signature:
        dtype = _type_id(parser, pattern, arguments, dependent)
        if dependent and parser.alias_template_ids is not None and any([
                _dependent(argument) and not isinstance(argument, (TypeParameter, ValueParameter))
                and not _shows(dtype, argument) for argument in arguments]):
            parser.alias_template_ids.append(TemplateIdPattern(template, arguments, coord))
    else:
        dtype = pattern.types.get(arguments)
        if dtype is None:
            dtype = pattern.types[arguments] = _type_id(parser, pattern, arguments, False)
    return Symbol(pattern.name, "type", coord, dtype=dtype)


def _dependent(argument):
    from pcc.frontends.cpp.templates import VALUE_ARGUMENTS, ValueParameter, dependent
    return isinstance(argument, ValueParameter) or not isinstance(argument, VALUE_ARGUMENTS) and dependent(argument)


def _shows(dtype, argument):
    """Whether a substitution into `dtype` also forms this template argument."""
    from pcc.frontends.cpp.templates import _innermost
    if dtype is argument:
        return True
    if getattr(dtype, "cpp_template_id_pattern", False):
        return any([_shows(part, argument) for part in dtype.arguments])
    if getattr(dtype, "cpp_template_member_type_pattern", False):
        return _shows(dtype.owner, argument)
    inner = _innermost(dtype)
    return inner is not dtype and _shows(inner, argument)


def names_alias(parser, token):
    symbol = parser.scope.lookup(token.value) if token.kind == "ID" else None
    return symbol is not None and symbol.kind == "alias-template"


def _type_id(parser, pattern, arguments, dependent):
    from pcc.frontends.cpp.retained_class_templates import enter, leave, parameter_scope
    from pcc.frontends.cpp.variadic_templates import bind_pack
    scope = parameter_scope(pattern.scope, pattern.parameters, arguments)
    if pattern.hidden is not None:
        scope.names.setdefault(pattern.name, pattern.hidden)
    tokens = bind_pack(parser, scope, pattern, arguments, pattern.type_id, pattern.definition_serial, "type")
    encoding, named = parser.encoding_signature, parser.alias_template_ids
    saved = enter(parser, tokens, scope, scope, pattern.definition_serial)
    try:
        parser.class_array_alias = True
        parser.dependent_member_types = parser.function_template_type_patterns = dependent
        parser.alias_template_ids = named
        if encoding and dependent:
            from pcc.frontends.cpp.expression_abi import enter_alias
            enter_alias(parser, pattern, arguments, scope)
        dtype = parser._type(check_lowering=False)
        declaration = parser._type_declarator().parse_abstract()
        dtype = parser._alias_declarator_type(declaration, dtype)
        if parser._peek().kind != "EOF":
            unsupported(parser._peek().coord, "this type-id of an alias template is not implemented")
        return dtype
    except CppDiagnostic as error:
        raise noted(error, "while resolving alias template " + pattern.name)
    finally:
        leave(parser, saved)
