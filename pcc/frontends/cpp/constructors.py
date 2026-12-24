"""Complete-object construction with the existing record layout and C ABI.

N4659 [class.ctor], [class.base.init], [dcl.init], [over.match.ctor].
Out-of-class bodies and delayed in-class bodies share scalar/pointer member
initialization and declared C1 calls for class members. An exception destroys
the subobjects that are complete (lifetimes.py).
In-class definitions additionally require the shared external-ODR
linkage contract before emission. Constructors that the class does not define
belong to implicit_members.py and default_constructors.py.
"""

from pcc.frontends.cpp.array_references import argument_types
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.declarators import DeclaratorParser, QualifiedName, parse_qualified_name
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.inline_methods import define_outside, own_definition, static_definitions
from pcc.frontends.cpp.exception_specifications import parse_exception_specification
from pcc.frontends.cpp.members import mangle_member
from pcc.frontends.cpp.sema import Scope, Symbol, resolve_overload
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, array_type, contains_function,
    is_enum_type, unqualified,
)


def constructor_ahead(parser):
    """Recognize an actual qualified injected-class name, not a return type."""
    with parser.cursor.tentative():
        try:
            name = parse_qualified_name(parser.cursor, parser._identifier)
        except CppDiagnostic:
            return False
        if len(name.parts) < 2 or parser._peek().value != "(":
            return False
        owner = parser.scope.resolve_name(QualifiedName(name.tokens[:-1], name.global_scope, name.coord))
        return (owner is not None and owner.kind == "type" and is_class_type(owner.dtype)
                and name.parts[-1] == unqualified(owner.dtype).name)


def _complete_name(owner, parameters):
    # An empty ordinary member name gives a unique final `0E` separator;
    # replace only that member encoding, retaining the common type substitutions.
    encoded = mangle_member(owner, "", parameters)
    position = len(mangle_member(owner, "", ())) - 3
    return encoded[:position] + "C1E" + encoded[position + 2:]


def _declaration(parser, symbol, params, parameter_symbols, defining):
    coord = symbol.coord
    this = Symbol("this", "value", coord, dtype=PointerType(symbol.class_owner),
                  c_name=parser._local_projection_name("this"))
    arguments = []
    for index, (name, dtype) in enumerate(params):
        projected = (parameter_symbols[index].c_name if name is not None else
                     "__pcc_cpp_unnamed_" + str(index) if defining else None)
        arguments.append(parser._decl(projected, dtype, name.coord if name else coord))
    from pcc.frontends.cpp.empty_values import split_parameters
    arguments, symbol.parameter_objects = split_parameters(
        parser, arguments, parameter_symbols, [dtype for _, dtype in params])
    arguments.insert(0, parser._decl(this.c_name, this.dtype, coord))
    declaration = parser._decl(symbol.c_name, "void", coord)
    declaration.type = c_ast.FuncDecl(c_ast.ParamList(arguments, coord), declaration.type, coord)
    if symbol.internal_linkage:
        declaration.storage = ["static"]
    return declaration, this


def declare_constructor(definition, signature, coord, *, explicit, constexpr, exception_specification):
    """The Symbol of a user-provided constructor, or of a constructor template."""
    owner = definition.dtype
    symbol = Symbol(owner.name, "function", coord, dtype="void", parameters=signature)
    symbol.class_owner, symbol.access = owner, definition.access
    symbol.owner = definition.scope
    symbol.constructor = True
    symbol.constructor_explicit = explicit
    symbol.constexpr = constexpr
    symbol.constructor_user_provided = True
    symbol.constructor_defaulted = symbol.constructor_defaulted_on_first_declaration = False
    symbol.constructor_exception_specification = exception_specification
    symbol.nonthrowing = bool(exception_specification)
    symbol.constructor_trivial = symbol.constructor_deleted = False
    symbol.method_static = symbol.method_const = False
    symbol.internal_linkage = owner.internal_linkage
    return symbol


def parse_constructor(parser, definition=None, *, explicit=False, constexpr=False, inline=False):
    parent = parser.scope
    outside = definition is None
    name = parse_qualified_name(parser.cursor, parser._identifier)
    if outside:
        target = parent.resolve_name(QualifiedName(name.tokens[:-1], name.global_scope, name.coord))
        owner = unqualified(target.dtype)
        require_complete(owner, name.coord)
        definition = owner.definition
        enclosing = owner.declaration_scope
        while enclosing is not None and enclosing is not parent:
            enclosing = enclosing.parent
        if enclosing is None:
            raise CppDiagnostic("cpp.member-definition-namespace", "constructor definition must be in an enclosing namespace", name.coord)
    else:
        owner = definition.dtype
        if name.global_scope or len(name.parts) != 1:
            raise CppDiagnostic("cpp.invalid-constructor", "in-class constructor names must be unqualified", name.coord)
    parameter_scope = Scope(definition.scope)
    parser.scope = parameter_scope
    params, parameter_symbols, default_arguments = [], [], []
    from pcc.frontends.cpp.deleted_functions import ahead, declaration_ahead, finish
    parser.bodyless_declaration = declaration_ahead(parser)
    try:
        parser._expect("(")
        parser._parameter_clause(params, parameter_symbols, defaults=default_arguments)
        parser._expect(")")
        exception_specification = parse_exception_specification(parser)
    finally:
        parser.scope = parent
        parser.bodyless_declaration = False
    if outside and any(default_arguments):
        raise CppDiagnostic("cpp.unsupported.default-argument-context",
                            "out-of-class constructor default additions require special-member declaration rules", name.coord)
    if parser._peek().value in ("const", "volatile"):
        raise CppDiagnostic("cpp.constructor-cv", "constructors cannot have cv-qualifiers", parser._peek().coord)
    deleted = ahead(parser)
    for _, dtype in params:
        if contains_function(dtype):
            from pcc.frontends.cpp.function_pointers import pointer_to_function, require_class_operands
            if not pointer_to_function(dtype):
                raise CppDiagnostic("cpp.unsupported.function-pointers",
                                    "constructor callback parameters require a function pointer passed by value",
                                    name.coord)
            signature = unqualified(unqualified(dtype).pointee)
            require_class_operands(parser, (signature.result, *signature.parameters), name.coord)
        from pcc.frontends.cpp.empty_values import left_out
        if is_class_type(dtype) and not left_out(parser, dtype, name.coord):
            _require_value_parameter(parser, owner, dtype, name.coord, used=not outside and parser._peek().value in (":", "{")
                                     and getattr(owner, "template_origin", None) is None or outside)
        plain = unqualified(dtype)
        pointee = plain
        while isinstance(pointee, (PointerType, ReferenceType)):
            pointee = unqualified(pointee.referent if isinstance(pointee, ReferenceType) else pointee.pointee)
        if (is_class_type(pointee) and pointee.internal_linkage and not deleted
                and not (static_definitions(owner) and static_definitions(pointee))):
            raise CppDiagnostic("cpp.unsupported.class-linkage", "constructor signatures with internal-linkage class types require ABI support", name.coord)
        if is_enum_type(pointee) and pointee.internal_linkage and not static_definitions(owner):
            raise CppDiagnostic("cpp.unsupported.enum-linkage", "constructor signatures with internal-linkage enum types require ABI support", name.coord)
    defaulted = not deleted and parser._peek().value == "="
    if defaulted:
        if exception_specification is False:
            raise CppDiagnostic("cpp.unsupported.exceptions",
                                "a defaulted constructor declared noexcept(false) is not implemented", name.coord)
        if outside:
            raise CppDiagnostic("cpp.unsupported.inline-member-functions",
                                "defaulting after the first declaration requires user-provided special-member semantics", name.coord)
        parser._expect("=")
        parser._expect("default")
        if params:
            from pcc.frontends.cpp.defaulted_copies import constructor as defaulted_copy
            if defaulted_copy(definition, [dtype for _, dtype in params], name.coord,
                              explicit=explicit, defaults=default_arguments,
                              nonthrowing=exception_specification is True):
                parser._expect(";")
                return None
            if (len(params) == 1 and isinstance(params[0][1], ReferenceType)
                    and unqualified(params[0][1].referent) is owner):
                raise CppDiagnostic("cpp.unsupported.class-initialization",
                                    "this form of a defaulted copy constructor is not implemented", name.coord)
            raise CppDiagnostic("cpp.invalid-defaulted-constructor",
                                "a defaulted default constructor must have no parameters or default arguments", name.coord)
        parser._expect(";")
    if parser._peek().value == "try":
        raise CppDiagnostic("cpp.unsupported.exceptions",
                            "constructor function-try-blocks require unwinding", parser._peek().coord)
    inline_definition = not outside and not defaulted and not deleted and parser._peek().value != ";"
    if constexpr and not inline_definition and not defaulted:
        raise CppDiagnostic("cpp.unsupported.classes",
                            "constexpr construction requires an in-class definition", name.coord)
    if outside and not deleted and parser._peek().value not in (":", "{"):
        raise CppDiagnostic("cpp.member-definition-required", "out-of-class constructor declaration requires a body", name.coord)
    signature = tuple(unqualified(dtype) for _, dtype in params)
    group = definition.constructors
    previous = next((item for item in group.overloads if item.parameters == signature), None)
    if outside:
        if previous is None:
            raise CppDiagnostic("cpp.no-matching-member", "constructor definition does not match a declaration", name.coord)
        if previous.defined:
            raise CppDiagnostic("cpp.redefinition", "constructor is already defined", name.coord)
        # A user-provided constructor with no specification is potentially
        # throwing ([except.spec]/3), unlike a destructor.
        if previous.nonthrowing != bool(exception_specification):
            raise CppDiagnostic("cpp.conflicting-exception-specification",
                                "constructor declarations have different exception specifications", name.coord)
        symbol = previous
        symbol.defined = True
    else:
        if previous is not None:
            raise CppDiagnostic("cpp.redeclaration", "constructor cannot be redeclared within its class", name.coord)
        symbol = declare_constructor(definition, signature, name.coord, explicit=explicit, constexpr=constexpr,
                                     exception_specification=exception_specification)
        symbol.constructor_user_provided = not defaulted and not deleted
        symbol.constructor_defaulted = defaulted
        symbol.constructor_defaulted_on_first_declaration = defaulted
        symbol.c_name = _complete_name(owner, signature)
        symbol.explicit_inline = inline
        group.overloads.append(symbol)
    from pcc.frontends.cpp.default_arguments import merge
    merge(parser, symbol, default_arguments, definition.scope)
    if deleted:
        finish(parser, symbol, name.coord, redeclaration=outside)
        symbol.constructor_deleted = True
        return None
    parser.function_projection_names.add(symbol.c_name)
    for parameter in parameter_symbols:
        if parameter is not None:
            parameter.c_name = parser._local_projection_name(parameter.name)
    declaration, this = _declaration(parser, symbol, params, parameter_symbols, outside or inline_definition)
    if defaulted:
        from pcc.frontends.cpp.default_constructors import defer_definition
        defer_definition(definition, symbol, parameter_scope, declaration, this)
        return declaration
    if inline_definition:
        if owner.internal_linkage and not static_definitions(owner):
            raise CppDiagnostic("cpp.unsupported.class-linkage",
                                "in-class constructors of internal-linkage classes require distinct definition ownership", name.coord)
        from pcc.frontends.cpp.inline_constructors import DeferredConstructor, collect_definition
        tokens = collect_definition(parser, owner)
        own_definition(symbol)
        definition.inline_constructors.append(DeferredConstructor(
            symbol, parameter_scope, declaration, this, tokens, name.coord,
        ))
        return declaration
    if not outside:
        parser._expect(";")
        return declaration
    define_outside(parser, symbol, declaration, inline, name.coord)
    return bind_constructor_body(parser, definition, symbol, parameter_scope, declaration, this, name.coord)


def _initialized_name(parser, definition, name):
    """[class.base.init]/2: what a mem-initializer names, a member or a class.

    The class can be a template-id, and can name its constructor as `B<T>::B`.
    """
    target = definition.scope.lookup(name.value, name.coord)
    base = getattr(definition, "base", None)
    if (base is None or parser._peek().value not in ("<", ":") or target is not None and target.kind == "member"
            or getattr(parser, "class_template_method", None) is not None):
        return target
    from pcc.frontends.cpp.inline_constructors import class_name
    from pcc.frontends.cpp.parser import CppToken, TokenCursor
    start = parser.cursor.position - 1
    class_name(parser)
    tokens = tuple(parser.cursor.tokens[start:parser.cursor.position])
    if _names_constructor(tokens):
        tokens = tokens[:-3]
    enclosing, parser.cursor = parser.cursor, TokenCursor(tokens + (CppToken("EOF", "", name.coord),))
    try:
        dtype = unqualified(parser._type(check_lowering=False))
        complete = parser._peek().kind == "EOF"
    finally:
        parser.cursor = enclosing
    if not complete or dtype is not base.dtype and dtype is not definition.dtype:
        raise CppDiagnostic("cpp.invalid-member-initializer", "initializer must name the direct base class", name.coord)
    return Symbol(dtype.name, "type", name.coord, dtype=dtype)


def _names_constructor(tokens):
    """[class.qual]/2: `B::B`, or `B<T>::B`."""
    if len(tokens) < 4 or tokens[-2].value != ":" or tokens[-3].value != ":":
        return False
    name = tokens[-1].value
    return tokens[-4].value == name or tokens[-4].value in (">", ">>") and any(
        token.value == name and tokens[index + 1].value == "<" for index, token in enumerate(tokens[:-4]))


def parse_member_initializers(parser, definition):
    """Bind initializer names/expressions in the active constructor scope.

    The caller may retain typed Pattern expressions; this pass does not emit
    stores or decide a dependent member's eventual initialization conversion.
    """
    owner = definition.dtype
    initializers = {}
    if parser._accept(":"):
        while True:
            member = parser._identifier()
            if member.value == owner.name and parser._peek().value != "<":
                raise CppDiagnostic("cpp.unsupported.delegating-constructors", "delegation requires constructor lifetime integration", member.coord)
            target = _initialized_name(parser, definition, member)
            if (target is not None and target.kind == "type"
                    and unqualified(target.dtype) is owner):
                raise CppDiagnostic("cpp.unsupported.delegating-constructors",
                                    "delegation requires constructor lifetime integration", member.coord)
            base = getattr(definition, "base", None)
            if (base is not None and target is not None and target.kind == "type"
                    and unqualified(target.dtype) is base.dtype):
                # [class.base.init]/2: a mem-initializer naming the direct base.
                if getattr(parser, 'class_template_method', None) is not None:
                    raise CppDiagnostic("cpp.unsupported.class-templates",
                                        "base construction patterns require dependent lifetime semantics", member.coord)
                if base in initializers:
                    raise CppDiagnostic("cpp.duplicate-member-initializer", "base class initialized more than once", member.coord)
                if parser._peek().value != "(":
                    raise CppDiagnostic("cpp.unsupported.constructor-list-initialization", "braced base initialization requires direct-list conversion rules", parser._peek().coord)
                parser._expect("(")
                from pcc.frontends.cpp.member_initialization import MemberArguments
                arguments = []
                if parser._peek().value != ")":
                    while True:
                        arguments.append(parse_constructor_argument(parser))
                        if not parser._accept(","):
                            break
                parser._expect(")")
                initializers[base] = MemberArguments(arguments)
                if not parser._accept(","):
                    break
                continue
            if target is None or target.kind != "member" or target.class_owner is not owner:
                raise CppDiagnostic("cpp.invalid-member-initializer", "initializer must name a direct non-static data member", member.coord)
            if target in initializers:
                raise CppDiagnostic("cpp.duplicate-member-initializer", "data member initialized more than once", member.coord)
            from pcc.frontends.cpp.anonymous_unions import require_single_initializer
            require_single_initializer(target, initializers, member.coord)
            if parser._peek().value != "(":
                raise CppDiagnostic("cpp.unsupported.constructor-list-initialization", "braced member initialization requires direct-list conversion rules", parser._peek().coord)
            parser._expect("(")
            if array_type(target.dtype):
                if parser._peek().value != ')':
                    if parser._peek().kind == 'STRING_LITERAL':
                        raise CppDiagnostic('cpp.unsupported.string-array-initialization',
                                            'array member string encoding and terminator rules are not implemented', member.coord)
                    # Consume the actual expression grammar first. An unowned
                    # string/other expression must retain its capability error,
                    # not be declared ill-formed by inspecting its first token.
                    parser._expression()
                    raise CppDiagnostic('cpp.invalid-array-initializer',
                                        'C++17 array member initialization requires braces, a string literal or empty parentheses', member.coord)
                expression = None
            elif is_class_type(target.dtype):
                if getattr(parser, 'class_template_method', None) is not None:
                    raise CppDiagnostic("cpp.unsupported.class-templates",
                                        "class member construction patterns require dependent lifetime semantics", member.coord)
                from pcc.frontends.cpp.member_initialization import MemberArguments
                arguments = []
                if parser._peek().value != ")":
                    while True:
                        arguments.append(parse_constructor_argument(parser))
                        if not parser._accept(","):
                            break
                expression = MemberArguments(arguments)
            else:
                expression = None if parser._peek().value == ")" else parser._expression()
            parser._expect(")")
            initializers[target] = expression
            if not parser._accept(","):
                break
    return initializers


def lower_member_initializers(parser, definition, this, initializers):
    """Initialize concrete fields in declaration order, without zeroing omissions.

    An exception after a subobject is complete destroys it ([except.ctor]/3).
    """
    from pcc.frontends.cpp.lifetimes import subobject_region
    stores = []
    base = getattr(definition, "base", None)
    if base is not None:
        # [class.base.init]/13: the direct base is initialized before members.
        from pcc.frontends.cpp.inheritance import base_slot
        stores.extend(lower_base_initializer(parser, definition, this, initializers.get(base)))
        stores.extend(subobject_region(parser, base_slot(definition), this))
    if definition.polymorphic:
        # [class.cdtor]/4: after the base subobject, before any member, the
        # class's own table (the base constructor stored the base's).
        from pcc.frontends.cpp.virtual_functions import vptr_store
        stores.append(vptr_store(definition, this, this.coord))
    from pcc.frontends.cpp.anonymous_unions import field as member_field, initialized_member
    from pcc.frontends.cpp.class_temporaries import end_statement
    from pcc.frontends.cpp.implicit_members import CopiedStorage
    for member in definition.members:
        given = initializers.get(member)
        if isinstance(given, CopiedStorage):
            field = member_field(c_ast.ID(this.c_name, member.coord), "->", member, member.coord)
            stores.append(given.store(parser, member.dtype, field, member.coord))
            continue
        member = initialized_member(member, initializers)
        if member is None:
            continue
        if array_type(member.dtype):
            from pcc.frontends.cpp.arrays import const_array_elements, zero_array_member
            if member not in initializers and getattr(member, 'default_initializer_tokens', None) is None:
                if const_array_elements(member.dtype):
                    raise CppDiagnostic('cpp.const-initializer',
                                        'const array elements require initialization', member.coord)
                # Default-initialization of scalar elements emits no stores.
                continue
            if initializers.get(member) is not None:
                raise CppDiagnostic('cpp.invalid-array-initializer',
                                    'C++17 parenthesized array member initialization requires an empty list', member.coord)
            field = member_field(c_ast.ID(this.c_name, member.coord), "->", member, member.coord)
            stores.append(zero_array_member(parser, member.dtype, field, member.coord))
            continue
        if is_class_type(member.dtype):
            from pcc.frontends.cpp.default_member_initializers import arguments as default_arguments
            from pcc.frontends.cpp.member_initialization import initialize
            given = (initializers[member] if member in initializers
                     else default_arguments(member, c_ast.ID(this.c_name, member.coord)))
            store = initialize(parser, member, this, given)
            if store is not None:
                stores.append(end_statement(parser, store, member.coord))
            stores.extend(subobject_region(parser, member, this))
            continue
        if member not in initializers and getattr(member, 'default_initializer_tokens', None) is not None:
            from pcc.frontends.cpp.default_member_initializers import value as default_value
            value = default_value(member, c_ast.ID(this.c_name, member.coord))
        elif isinstance(member.dtype, ReferenceType):
            from pcc.frontends.cpp.reference_members import bound
            value = bound(parser, member, initializers.get(member), member.coord)
        elif member not in initializers:
            if isinstance(member.dtype, ConstType):
                raise CppDiagnostic("cpp.const-initializer", "const data member requires initialization", member.coord)
            # Default initialization of a scalar leaves it indeterminate.
            continue
        else:
            expression = initializers[member]
            value = (c_ast.Constant("int", "0", member.coord) if expression is None else
                     parser._convert(expression, member.dtype, member.coord, contextual=True))
        field = member_field(c_ast.ID(this.c_name, member.coord), "->", member, member.coord)
        # This is construction, not C++ assignment to a live const object.
        stores.append(end_statement(parser, c_ast.Assignment("=", field, value, member.coord), member.coord))
    return stores


def lower_base_initializer(parser, definition, this, initializer):
    """Construct the base subobject at its address; never copy or zero it."""
    from pcc.frontends.cpp.inheritance import base_slot
    slot = base_slot(definition)
    base = slot.dtype
    copied = initializer is not None and len(initializer.expressions) == 1 and (
        unqualified(initializer.expressions[0].dtype) is base)
    if not base.definition.constructors.overloads and not copied:
        if initializer is not None:
            raise CppDiagnostic("cpp.unsupported.base-classes",
                                "value-initializing a base without constructors is not implemented", slot.coord)
        from pcc.frontends.cpp.inheritance import base_chain
        from pcc.frontends.cpp.default_member_initializers import has_initializers
        if any(has_initializers(item.definition) for item in [base, *base_chain(base)]):
            # Its implicit default constructor is nontrivial: it runs the DMIs.
            raise CppDiagnostic("cpp.unsupported.base-classes",
                                "a base with default member initializers requires implicit constructor synthesis",
                                slot.coord)
        # Default-initialization of a constructor-less base: only trivial work.
        from pcc.frontends.cpp.classes import default_initialize
        default_initialize(base, slot.coord)
        return []
    arguments = [] if initializer is None else list(initializer.expressions)
    # [class.base.init]: the base subobject of *this, a `definition` object.
    from pcc.frontends.cpp.class_temporaries import end_statement
    call = constructor_call(parser, base, arguments, slot.subobject_address(this, slot.coord), slot.coord,
                            initialization_kind="value" if initializer is not None and not arguments else "default",
                            object_type=base, access_object=definition.dtype, temporaries=True)
    return [end_statement(parser, call, slot.coord)]


def literal_type(dtype):
    """[basic.types]/10: whether a constant expression can hold an object of this type."""
    dtype = unqualified(dtype)
    while array_type(dtype):
        dtype = unqualified(dtype.element)
    if not is_class_type(dtype):
        return True
    definition = dtype.definition
    if definition is None or not dtype.complete or definition.destructor is not None:
        return False
    return ((definition.standard_aggregate or any(constructor.constexpr and not is_copy_constructor(constructor, dtype)
                                                  for constructor in definition.constructors.overloads))
            and (definition.base is None or literal_type(definition.base.dtype))
            and all(literal_type(member.dtype) for member in definition.members))


def _check_constexpr_constructor(parser, definition, symbol, declaration, stores, body, initializers):
    """[dcl.constexpr], [class.base.init] for integral member construction.

    /4.1 requires literal parameter types; any of them can stay unused.
    Check the bound initializers, including defaults, after class completion.
    Every member gets a literal or a by-value parameter. All-zero arguments
    therefore witness a valid constant initialization. Nonconstant callers
    still invoke the ordinary C1 body. Keep the bound parameter positions
    and constant facts separately for required static initialization.
    """
    from pcc.frontends.cpp.anonymous_unions import initialized_member, unnamed_path
    from pcc.frontends.cpp.empty_values import passed_parameters
    passed = passed_parameters(parser, symbol.parameters, symbol.coord)
    members = [initialized_member(member, initializers) for member in definition.members]
    message = "constexpr constructor requires complete integral initialization and an empty body"
    if (getattr(definition, "base", None) is not None or definition.polymorphic
            or definition.destructor is not None or definition.dtype.is_union
            or body.block_items or len(stores) != len(definition.members)
            or any(not literal_type(symbol.parameters[index]) for index in passed)
            or any(not parser.types.integral(m.dtype) for m in members if m is not None)):
        raise CppDiagnostic("cpp.unsupported.classes", message, symbol.coord)
    parameters = {p.name for p in declaration.type.args.params[1:]}
    for store in stores:
        value = store.rvalue
        while isinstance(value, c_ast.Cast):
            value = value.expr
        if isinstance(value, c_ast.Constant) and value.type in ("int", "char"):
            continue
        if isinstance(value, c_ast.ID) and value.name in parameters:
            continue
        raise CppDiagnostic("cpp.unsupported.classes", message, store.coord)
    from pcc.frontends.cpp.constants import converted_fact, known
    if any(unnamed_path(member) for member in members):
        # objects.py initializes constant objects member by member.
        return
    positions = {param.name: i for i, param in zip(passed, declaration.type.args.params[1:])}
    bindings = []
    for member in definition.members:
        index = None
        if member not in initializers:
            fact = getattr(member, "default_initializer_fact", None)
        elif initializers[member] is None:
            fact = known(unqualified(member.dtype), 0, member.coord)
        else:
            expression = initializers[member]
            if isinstance(expression.node, c_ast.ID):
                index = positions.get(expression.node.name)
            fact = converted_fact(parser._constant_fact(expression), member.dtype, parser.types, member.coord)
        bindings.append((index, fact))
    symbol.constexpr_member_initializers = tuple(bindings)


def bind_constructor_body(parser, definition, symbol, parameter_scope, declaration, this, coord):
    """Bind a body in its original parameter scope against a completed class."""
    parent = parser.scope
    owner = definition.dtype
    from pcc.frontends.cpp.destructors import member_destructors
    selected_destructors = member_destructors(definition, parameter_scope)
    if selected_destructors and definition.destructor is None:
        raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                            "member construction requires a declared enclosing destructor", coord)
    previous_member, previous_this, previous_return = parser.member_function, parser.this_symbol, parser.return_type
    from pcc.frontends.cpp.class_temporaries import FullExpression
    # [class.temporary]/4: each mem-initializer is a full-expression. A store
    # takes the temporaries that its own tree constructs.
    enclosing = parser.full_expression, parser.temporary_storage
    parser.full_expression, parser.temporary_storage = FullExpression(), []
    parser.scope = parameter_scope
    parser.member_function, parser.this_symbol, parser.return_type = symbol, this, "void"
    try:
        initializers = parse_member_initializers(parser, definition)
        stores = lower_member_initializers(parser, definition, this, initializers)
        storage = parser.temporary_storage
        parser.full_expression, parser.temporary_storage = enclosing
        body = parser._block(new_scope=False)
        if symbol.constexpr:
            try:
                _check_constexpr_constructor(parser, definition, symbol, declaration, stores, body, initializers)
            except CppDiagnostic:
                if getattr(owner, "instantiation", None) is None:
                    raise
                symbol.constexpr = False  # [dcl.constexpr]/6: this specialization is still valid.
        body.block_items = list(symbol.parameter_objects) + storage + stores + body.block_items
        from pcc.frontends.cpp.class_parameters import place
        place(parameter_scope.names.values(), body)
    finally:
        parser.full_expression, parser.temporary_storage = enclosing
        parser.scope = parent
        parser.member_function, parser.this_symbol, parser.return_type = previous_member, previous_this, previous_return
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    declare_nonthrowing(parser, symbol)
    return c_ast.FuncDef(declaration, None, body, coord)


def _function_declaration_ahead(parser):
    """Prefer real parameter-declaration syntax in the most-vexing parse.

    This is syntax-only lookahead, never parameter installation or expression
    evaluation. In particular int(42) is an expression but int(x) can declare
    a parameter even if an outer object x is visible. Shared declarator syntax
    recognizes named and abstract nested/function forms before any lowering.
    """
    if parser._peek().value != ")" and not parser._is_type(parser._peek()):
        return False
    from pcc.frontends.cpp.member_pointers import OwnerReader

    def array_bound_tokens():
        # Tentative declaration syntax retains the bound tokens; it does not
        # evaluate a constant expression, instantiate templates or make up an
        # array extent. Only the real branch may perform those semantic steps.
        tokens, closings = [], []
        opening = {"(": ")", "[": "]", "{": "}"}
        while closings or parser._peek().value != "]":
            token = parser.cursor.take()
            if token.kind == "EOF":
                raise CppDiagnostic("cpp.invalid-declarator", "unterminated array bound", token.coord)
            if token.value in opening:
                closings.append(opening[token.value])
            elif token.value in (")", "]", "}"):
                if not closings or closings.pop() != token.value:
                    raise CppDiagnostic("cpp.invalid-declarator", "unbalanced array bound", token.coord)
            tokens.append(token)
        return tuple(tokens)

    def parameter_clause():
        if parser._peek().value == ")":
            return ()
        while True:
            if parser._accept("..."):
                return ()
            parser._type(check_lowering=False)
            start = parser.cursor.position
            syntax = DeclaratorParser(parser.cursor, parser._identifier,
                                      parse_parameters=parameter_clause,
                                      parse_array_bound=array_bound_tokens,
                                      member_owner=OwnerReader(parser))
            try:
                syntax.parse()
                if parser._peek().value not in (",", ")", "="):
                    raise CppDiagnostic("cpp.invalid-declarator", "incomplete parameter declarator", parser._peek().coord)
            except CppDiagnostic:
                parser.cursor.position = start
                syntax.parse_abstract()
            if parser._peek().value == "=":
                # A complete parameter declarator followed by its default
                # argument introducer establishes the declaration branch.
                # Leave every default-expression token for the real parser;
                # this unsupported branch is never emitted as construction.
                return ()
            if parser._peek().value == ")":
                return ()
            parser._expect(",")

    with parser.cursor.tentative():
        try:
            parameter_clause()
            return parser._peek().value in (")", "=")
        except CppDiagnostic:
            # A semantic/capability failure is not proof of a declaration.
            # The real expression branch must diagnose its own unavailable
            # forms rather than inheriting speculative parser side effects.
            return False


def construct_local(parser, symbol):
    """Keep storage in its lexical block, followed by one complete-object call."""
    dtype = unqualified(symbol.dtype)
    arguments = []
    direct_list = False
    copy_initialization = False
    if parser._accept("("):
        if _function_declaration_ahead(parser):
            raise CppDiagnostic("cpp.unsupported.block-function-declarations", "function declaration ambiguity is not object construction", parser._peek().coord)
        while True:
            arguments.append(parse_constructor_argument(parser))
            if parser._accept(")"):
                break
            parser._expect(",")
    elif parser._peek().value == "{":
        from pcc.frontends.cpp.constructor_lists import parse_arguments
        arguments = parse_arguments(parser)
        direct_list = True
    elif parser._accept("="):
        copy_initialization = True
        if parser._peek().value == "{":
            from pcc.frontends.cpp.constructor_lists import parse_arguments
            arguments = parse_arguments(parser)
            direct_list = True
        else:
            expression = parser._expression()
            from pcc.frontends.cpp.class_result_guards import pending_node
            if pending_node(expression.node) and unqualified(expression.dtype) is dtype:
                from pcc.frontends.cpp.class_result_lifetimes import initialize_local
                parser._end_init_declarator()
                return initialize_local(parser, symbol, expression, symbol.coord)
            parser._require_value(expression, allow_class=True)
            if is_class_type(expression.dtype):
                arguments = [expression]
            else:
                arguments = [parser._decay_array(expression)]
    from pcc.frontends.cpp.conversion_functions import argument
    arguments = argument(parser, dtype, arguments, symbol.coord, direct=not copy_initialization)
    from pcc.frontends.cpp.braced_lists import list_element
    if direct_list and list_element(dtype) is not None and not (
            len(arguments) == 1 and unqualified(arguments[0].dtype) is dtype):
        # [dcl.init.list]/3.5: the elements live as long as this object.
        from pcc.frontends.cpp.braced_lists import initialized, listed_again
        arguments = [initialized(parser, listed_again(arguments, symbol.coord), dtype, symbol.coord)]
        direct_list = False
    if len(arguments) == 1 and is_class_type(arguments[0].dtype):
        from pcc.frontends.cpp.class_values import same_class_value
        copied = same_class_value(parser, arguments[0], dtype)
        from pcc.frontends.cpp.class_result_guards import pending_node
        if pending_node(arguments[0].node) and unqualified(arguments[0].dtype) is dtype and not direct_list:
            from pcc.frontends.cpp.class_result_lifetimes import initialize_local
            parser._end_init_declarator()
            return initialize_local(parser, symbol, arguments[0], symbol.coord)
        if copied is not None:
            # The implicit copy constructor of a trivially copied class.
            parser._end_init_declarator()
            symbol.initialization_complete = True
            symbol.jump_entry = "initialized"
            from pcc.frontends.cpp.class_temporaries import end_value
            copied = end_value(parser, copied, symbol.dtype, symbol.coord)
            return [parser._decl(symbol.c_name, symbol.dtype, symbol.coord, copied)]
    address = c_ast.UnaryOp("&", c_ast.ID(symbol.c_name, symbol.coord), symbol.coord)
    call = constructor_call(parser, dtype, arguments, address, symbol.coord,
                            direct_list=direct_list, copy_initialization=copy_initialization,
                            initialization_kind="value" if direct_list and not arguments else "default",
                            object_type=symbol.dtype, temporaries=True)
    parser._end_init_declarator()
    symbol.initialization_complete = True
    symbol.jump_entry = "initialized"
    from pcc.frontends.cpp.class_temporaries import end_statement
    return [parser._decl(symbol.c_name, symbol.dtype, symbol.coord),
            end_statement(parser, call, symbol.coord)]


def parse_constructor_argument(parser):
    """A C1 reference slot may borrow a class glvalue without fetching it."""
    from pcc.frontends.cpp.braced_lists import parse_argument
    expression = parse_argument(parser)
    if expression is not None:
        return expression
    expression = parser._expression()
    # Ordinary function calls retain their separate class-value/ADL boundary.
    parser._require_value(expression, allow_class=True,
                          object_address=is_class_type(expression.dtype))
    return parser._decay_array(expression)


def constructor_call(parser, dtype, arguments, address, coord, *,
                     direct_list=False, copy_initialization=False,
                     initialization_kind="default", object_type=None, access_object=None,
                     temporaries=False, prvalue=False):
    """Select the existing C1 at an already-evaluated complete-object address.

    With `temporaries` the call is a whole full-expression, so that a
    temporary bound to a `const T &` parameter can end with it. With
    `prvalue` it is the part of a full-expression that constructs a temporary,
    which can hold the address of its arguments.

    `access_object` is the class of the object expression when the
    constructed object is a base subobject of it (a mem-initializer of a
    derived class): access then follows [class.access.base]/5 and
    [class.protected], as for a member named through that object.
    """
    from pcc.frontends.cpp.conversion_functions import argument
    given, arguments = arguments, argument(parser, dtype, arguments, coord, direct=not copy_initialization)
    if arguments is not given and arguments[0] is not given[0] and unqualified(arguments[0].dtype) is dtype:
        from pcc.frontends.cpp.class_result_guards import pending_node
        if pending_node(arguments[0].node):
            # [dcl.init]/17.6.1: the result of the conversion function is the object itself.
            from pcc.frontends.cpp.class_result_lifetimes import construct
            from pcc.frontends.cpp.parser import Expression
            return construct(parser, arguments[0], dtype, Expression(address, PointerType(dtype)), coord)
    group = dtype.definition.constructors
    from pcc.frontends.cpp.inheritance import is_proper_base
    if len(arguments) == 1 and (unqualified(arguments[0].dtype) is dtype
                                or is_proper_base(dtype, arguments[0].dtype)):
        from pcc.frontends.cpp.class_result_guards import reject_pending
        from pcc.frontends.cpp.implicit_members import copied, copying_constructors
        group = copying_constructors(parser, dtype, arguments[0], coord)
        if group is None:
            reject_pending("constructor argument", coord, arguments[0])
            return copied(parser, dtype, address, arguments[0], coord)
    if copy_initialization and not direct_list:
        from pcc.frontends.cpp.constructor_lists import converting_candidates
        group = converting_candidates(group)
    # [dcl.init.list]/3.4: `{}` value-initializes a class with a default
    # constructor, so no other constructor takes part.
    value_initialization = direct_list and not arguments and any(
        not candidate.parameters for candidate in group.overloads)
    if direct_list and not value_initialization:
        from pcc.frontends.cpp.braced_lists import select
        selected, arguments = select(dtype, group, arguments, parser.types, coord)
    else:
        selected = resolve_overload(group,
                                    argument_types(arguments), parser.types, coord,
                                    [arg.null_pointer for arg in arguments],
                                    [arg.lvalue or arg.assignment_result for arg in arguments],
                                    user_conversions=direct_list or not copy_initialization)
    if access_object is None:
        parser.scope.check_member_access(selected, coord)
    else:
        from pcc.frontends.cpp.inheritance import require_member_access
        require_member_access(parser.scope, selected, dtype, access_object, coord)
    from pcc.frontends.cpp.default_constructors import require_usable
    require_usable(selected, coord, object_type=object_type, initialization_kind=initialization_kind)
    from pcc.frontends.cpp.class_template_members import request_body
    request_body(parser, selected, coord)
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    declare_nonthrowing(parser, selected)
    if direct_list:
        # Narrowing is checked only after overload selection, never used to
        # discard a better candidate in favor of a non-narrowing alternative.
        from pcc.frontends.cpp.constructor_lists import check_arguments, sequence_arguments
        check_arguments(parser, arguments, selected.parameters)
        if copy_initialization and getattr(selected, "constructor_explicit", False):
            # The chosen explicit candidate makes this form ill-formed; do
            # not demand temporary materialization merely to diagnose it.
            raise CppDiagnostic("cpp.explicit-copy-list", "copy-list-initialization selected an explicit constructor", coord)
    from pcc.frontends.cpp.default_arguments import expand
    arguments = expand(parser, selected, arguments, coord)
    preparation = []
    if direct_list:
        # Only the supplied initializer-list clauses were narrowing-checked
        # above. Defaults were copy-initialized at their declaration, and are
        # not source-list clauses. Evaluating them after the supplied clauses
        # is a permitted implementation order, not a C++ ordering guarantee.
        preparation, converted = sequence_arguments(parser, arguments, selected.parameters,
                                                    result_type=dtype if prvalue else None)
    else:
        if temporaries:
            from pcc.frontends.cpp.references import materialize_arguments
            preparation, arguments = materialize_arguments(parser, arguments, selected.parameters, coord,
                                                           result_type=dtype if prvalue else None)
        else:
            from pcc.frontends.cpp.empty_values import leave_out
            preparation, arguments = leave_out(parser, arguments, selected.parameters, coord)
        converted = [convert_constructor_argument(parser, arg, target, coord)
                     for arg, target in zip(arguments, selected.parameters) if arg is not None]
    from pcc.frontends.cpp.default_constructors import value_initialization_prefix
    zeroing, address = value_initialization_prefix(parser, selected, address, coord, initialization_kind)
    preparation.extend(zeroing)
    call = c_ast.FuncCall(c_ast.ID(selected.c_name, coord), c_ast.ExprList([address] + converted, coord), coord)
    invocation = (c_ast.StmtExpr(c_ast.Compound(preparation + [call], coord), coord)
                  if preparation else call)
    from pcc.frontends.cpp.default_constructors import request_definition
    request_definition(parser, selected)
    return invocation


def _require_value_parameter(parser, owner, dtype, coord, *, used):
    """A class parameter passed by value is a C aggregate.

    [dcl.fct]/9: the class can be incomplete until the constructor is defined
    or called. Before that only the name of a specialization is known.
    """
    from pcc.frontends.cpp.class_values import available
    plain = unqualified(dtype)
    complete_layout = getattr(plain, "complete_layout", None)
    if complete_layout is not None and not plain.complete and plain is not owner:
        if not used:
            return
        complete_layout(coord)
    from pcc.frontends.cpp.class_parameters import indirect
    if not available(parser, plain) and not indirect(parser, plain, coord):
        raise CppDiagnostic("cpp.unsupported.class-value-abi",
                            "constructor class-by-value arguments require copy semantics", coord)


def convert_constructor_argument(parser, expression, dtype, coord):
    """The C argument of a selected constructor's parameter."""
    if expression.parameter_object:
        from pcc.frontends.cpp.class_parameters import passed
        return passed(expression, coord)
    if is_class_type(dtype):
        from pcc.frontends.cpp.class_values import same_class_value
        _require_value_parameter(parser, None, dtype, coord, used=True)
        value = same_class_value(parser, expression, dtype)
        if value is None:
            raise CppDiagnostic("cpp.unsupported.class-initialization",
                                "a constructor argument of another class needs a conversion", coord)
        return value
    if isinstance(dtype, ReferenceType) and is_class_type(dtype.referent):
        from pcc.frontends.cpp.references import bind
        return bind(parser, expression, dtype, coord, allow_class=True)
    return parser._convert(expression, dtype, coord)


def is_copy_constructor(symbol, owner):
    """N4659 [class.copy.ctor]/1: a same-class reference plus only defaults, and no template."""
    if not symbol.parameters or symbol.template_parameters or symbol.template_origin is not None:
        return False
    first = symbol.parameters[0]
    if not isinstance(first, ReferenceType) or unqualified(first.referent) is not owner:
        return False
    defaults = getattr(symbol, "default_arguments", ())
    return len(symbol.parameters) == 1 or (
        len(defaults) == len(symbol.parameters) and all(defaults[1:]))
