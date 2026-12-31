"""The mem-initializers of a constructor ([class.base.init]).

A list `m{...}` initializes like the same list in a declaration. A constructor
can delegate to another one of its class, which then has to be its only
mem-initializer. The object is complete when that one returns, so an exception
in the body of the first destroys it ([except.ctor]/4).
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import array_type, unqualified


class ArrayList:
    """`m{...}` for a member array of scalars."""

    def __init__(self, initializer):
        self.initializer = initializer

    def stores(self, parser, member, this):
        from pcc.frontends.cpp.aggregate_construction import copied_array
        from pcc.frontends.cpp.anonymous_unions import field
        from pcc.frontends.cpp.empty_values import element_conversion
        from pcc.frontends.cpp.initializers import InitializerClauses, ListInitializer, initialize_element
        coord = member.coord
        value = initialize_element(member.dtype, InitializerClauses(ListInitializer([self.initializer], coord)),
                                   parser.types, element_conversion(parser), parser.scope)
        return copied_array(parser, field(c_ast.ID(this.c_name, coord), "->", member, coord), member.dtype, value, coord)


def parse(parser, definition):
    """The arguments or the value for each member and class that the constructor names.

    The caller may retain typed Pattern expressions. The order and the
    conversions of the initialization belong to `lower_member_initializers`.
    """
    owner, initializers = definition.dtype, {}
    if not parser._accept(":"):
        return initializers
    from pcc.frontends.cpp.declarators import _scope_separator
    while True:
        qualified = _scope_separator(parser.cursor) is not None
        name = parser._identifier()
        target = (Symbol(name.value, "type", name.coord, dtype=_global_class(parser, definition, name)) if qualified
                  else _named(parser, definition, name))
        dtype = unqualified(target.dtype) if target is not None and target.kind == "type" else None
        named = _base(definition, dtype, name.coord) if dtype is not None and dtype is not owner else None
        if dtype is not None and dtype is owner:
            key = owner
        elif named is not None:
            key = named
        elif (target is None or target.kind != "member" or target.class_owner is not owner
              or target.used_member is not None):
            raise CppDiagnostic("cpp.invalid-member-initializer", "initializer must name a direct non-static data member",
                                name.coord)
        else:
            key = target
        if key in initializers:
            raise CppDiagnostic("cpp.duplicate-member-initializer",
                                "base class initialized more than once" if named is not None else
                                "data member initialized more than once", name.coord)
        if key is owner or named is not None:
            _require_concrete(parser, "base construction patterns require dependent lifetime semantics", name.coord)
            initializers[key] = _class_arguments(parser, dtype, name.coord)
        else:
            from pcc.frontends.cpp.anonymous_unions import require_single_initializer
            from pcc.frontends.cpp.variant_members import check_initializers
            require_single_initializer(target, initializers, name.coord)
            initializers[key] = _member_value(parser, target, name.coord)
            check_initializers(definition, initializers, name.coord)
        if not parser._accept(","):
            break
    if owner in initializers and len(initializers) > 1:
        raise CppDiagnostic("cpp.invalid-member-initializer", "a delegating constructor has no other initializer", name.coord)
    return initializers


def _global_class(parser, definition, name):
    """The direct or virtual base class that `::name` names."""
    from pcc.frontends.cpp.types import unqualified
    parser.cursor.position -= 3 if parser.cursor.tokens[parser.cursor.position - 2].value == ":" else 2
    dtype = unqualified(parser._type(check_lowering=False))
    if dtype is not definition.dtype and _base(definition, dtype, name.coord) is None:
        raise CppDiagnostic("cpp.invalid-member-initializer", "initializer must name a direct or virtual base class",
                            name.coord)
    return dtype


def _named(parser, definition, name):
    """[class.base.init]/2: what a mem-initializer names, a member or a class.

    The class can be a template-id, and can name its constructor as `B<T>::B`.
    """
    target = definition.scope.lookup(name.value, name.coord)
    if target is not None and target.kind == "member":
        return target
    if parser._peek().value in ("(", "{") and name.value == definition.dtype.name:
        return Symbol(name.value, "type", name.coord, dtype=definition.dtype)
    if parser._peek().value not in ("<", ":") or getattr(parser, "class_template_method", None) is not None:
        return target
    from pcc.frontends.cpp.inline_constructors import class_name
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    start = parser.cursor.position - 1
    class_name(parser)
    tokens = tuple(parser.cursor.tokens[start:parser.cursor.position])
    if _names_constructor(tokens):
        tokens = tokens[:-3]
    parameters = parser.retained_parameters
    if parameters is not None and parameters.names.get(name.value) is not None and len(tokens) > 1:
        tokens = (CppToken("TYPENAME", "typename", name.coord), *tokens)  # [temp.res]/5: this name is taken as a type.
    enclosing, parser.cursor = parser.cursor, TokenCursor(tokens + (CppToken("EOF", "", name.coord),))
    try:
        dtype = unqualified(parser._type(check_lowering=False))
        complete = parser._peek().kind == "EOF"
    finally:
        parser.cursor = enclosing
    if not complete or dtype is not definition.dtype and _base(definition, dtype, name.coord) is None:
        raise CppDiagnostic("cpp.invalid-member-initializer", "initializer must name a direct or virtual base class",
                            name.coord)
    return Symbol(dtype.name, "type", name.coord, dtype=dtype)


def _base(definition, dtype, coord):
    """The base that a mem-initializer with this class initializes, as the key of its BaseSlot, or None."""
    from pcc.frontends.cpp.base_graph import virtual_bases
    direct = [specifier for specifier in definition.bases if specifier.dtype is dtype and not specifier.virtual]
    shared = [base for base in virtual_bases(definition) if base is dtype]
    if direct and shared:
        raise CppDiagnostic("cpp.ambiguous-base", "the initializer names a direct and an inherited virtual base", coord)
    return (direct or shared or [None])[0]


def _names_constructor(tokens):
    """[class.qual]/2: `B::B`, or `B<T>::B`."""
    if len(tokens) < 4 or tokens[-2].value != ":" or tokens[-3].value != ":":
        return False
    name = tokens[-1].value
    return tokens[-4].value == name or tokens[-4].value in (">", ">>") and any(
        token.value == name and tokens[index + 1].value == "<" for index, token in enumerate(tokens[:-4]))


def _require_concrete(parser, message, coord):
    if getattr(parser, "class_template_method", None) is not None:
        raise CppDiagnostic("cpp.unsupported.class-templates", message, coord)


def _class_arguments(parser, dtype, coord):
    from pcc.frontends.cpp.class_values import listed
    from pcc.frontends.cpp.constructor_lists import list_arguments
    from pcc.frontends.cpp.constructors import parse_constructor_argument
    from pcc.frontends.cpp.initializers import parse_initializer_list
    from pcc.frontends.cpp.member_initialization import MemberArguments
    if parser._peek().value == "{":
        initializer = parse_initializer_list(parser)
        if dtype.definition.aggregate:
            return MemberArguments([listed(parser, dtype, initializer, coord, copy_initialization=False)])
        return MemberArguments(list_arguments(parser, initializer), direct_list=True)
    parser._expect("(")
    arguments = []
    if parser._peek().value != ")":
        while True:
            arguments.append(parse_constructor_argument(parser))
            if not parser._accept(","):
                break
    parser._expect(")")
    return MemberArguments(arguments)


def _member_value(parser, member, coord):
    if is_class_type(member.dtype):
        _require_concrete(parser, "class member construction patterns require dependent lifetime semantics", coord)
        return _class_arguments(parser, unqualified(member.dtype), coord)
    if parser._peek().value == "{":
        return _listed(parser, member, coord)
    parser._expect("(")
    if array_type(member.dtype) and parser._peek().value != ")":
        if parser._peek().kind == "STRING_LITERAL":
            raise CppDiagnostic("cpp.unsupported.string-array-initialization",
                                "array member string encoding and terminator rules are not implemented", coord)
        parser._expression()  # An expression that is not implemented keeps its own diagnostic.
        raise CppDiagnostic("cpp.invalid-array-initializer",
                            "C++17 array member initialization requires braces, a string literal or empty parentheses", coord)
    expression = None if parser._peek().value == ")" else parser._expression()
    parser._expect(")")
    return expression


def _listed(parser, member, coord):
    """The value of `m{...}` for a member that is not of class type, None for one that is zero."""
    from pcc.frontends.cpp.initializers import _lower_scalar, parse_initializer_list
    from pcc.frontends.cpp.types import ReferenceType
    _require_concrete(parser, "a braced member initializer pattern is not implemented", coord)
    initializer = parse_initializer_list(parser)
    if not initializer.clauses:
        return None
    if array_type(member.dtype):
        return ArrayList(initializer)
    if not isinstance(member.dtype, ReferenceType):
        _lower_scalar(member.dtype, initializer, parser.types, parser._convert, coord)
    return initializer.clauses[0]


def _callee(root, this):
    """The linker name of the constructor that `root` calls for the object `this`."""
    pending = [root]
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.FuncCall) and node.args is not None and node.args.exprs:
            first = node.args.exprs[0]
            if isinstance(first, c_ast.ID) and first.name == this.c_name and isinstance(node.name, c_ast.ID):
                return node.name.name
        pending.extend(child for _name, child in node.children())
    return None


def _check_cycle(definition, constructor, target, coord):
    """[class.base.init]/6: a constructor that delegates to itself, also through others."""
    delegations = definition.delegations
    delegations[constructor.c_name] = target
    while target is not None:
        if target == constructor.c_name:
            raise CppDiagnostic("cpp.delegation-cycle", "this constructor delegates to itself", coord)
        target = delegations.get(target)


def delegated(parser, owner, this, initializer):
    """The statements before the body of a delegating constructor."""
    from pcc.frontends.cpp.class_temporaries import end_statement
    from pcc.frontends.cpp.constructors import constructor_call
    from pcc.frontends.cpp.destructors import request_body
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    from pcc.frontends.cpp.member_initialization import requires_destruction
    from pcc.frontends.cpp.virtual_tables import same_arguments
    coord, arguments = this.coord, list(initializer.expressions)
    tables = same_arguments(owner, coord)
    call = constructor_call(parser, owner, arguments, c_ast.ID(this.c_name, coord), coord,
                            direct_list=initializer.direct_list,
                            initialization_kind="default" if arguments else "value", object_type=owner, temporaries=True,
                            tables=tables)
    _check_cycle(owner.definition, parser.member_function, _callee(call, this), coord)
    statements = [end_statement(parser, call, coord)]
    if requires_destruction(owner):
        destructor = owner.definition.destructor
        request_body(parser, destructor, coord)
        declare_nonthrowing(parser, destructor)
        destroy = c_ast.FuncCall(c_ast.ID(destructor.c_name, coord),
                                 c_ast.ExprList([c_ast.ID(this.c_name, coord), *tables], coord), coord)
        statements.append(c_ast.UnwindRegion(destroy, True, coord))
    return statements
