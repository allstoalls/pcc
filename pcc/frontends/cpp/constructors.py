"""Complete-object construction with the existing record layout and C ABI.

N4659 [class.ctor], [class.base.init], [dcl.init], [over.match.ctor].
Out-of-class bodies and delayed in-class bodies share scalar/pointer member
initialization and declared C1 calls for class members. Nontrivial member
lifetimes require explicit D1s and a closed construction proof over all effects.
Selected non-throwing C1 declarations carry their own exception specification;
definitions with unowned escaping effects cannot yet enforce termination.
In-class definitions additionally require the shared external-ODR
linkage contract before emission. No base-object C2, unwind, copy, or dynamic
initialization semantics are synthesized.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.declarators import DeclaratorParser, QualifiedName, parse_qualified_name
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.inline_methods import own_definition, static_definitions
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


def parse_constructor(parser, definition=None, *, explicit=False, constexpr=False):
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
        local_capture_parameter = (not outside and getattr(owner, 'closure_policy_local', False)
                                   and isinstance(plain, ReferenceType) and not plain.rvalue
                                   and isinstance(plain.referent, ConstType)
                                   and getattr(pointee, 'closure_outer_scope', None))
        if (is_class_type(pointee) and pointee.internal_linkage and not deleted and not local_capture_parameter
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
                              explicit=explicit, defaults=default_arguments):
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
        symbol = Symbol(owner.name, "function", name.coord, dtype="void", parameters=signature)
        symbol.class_owner, symbol.access = owner, definition.access
        symbol.owner = definition.scope
        symbol.constructor = True
        symbol.constructor_explicit = explicit
        symbol.constexpr = constexpr
        symbol.constructor_user_provided = not defaulted and not deleted
        symbol.constructor_defaulted = defaulted
        symbol.constructor_defaulted_on_first_declaration = defaulted
        symbol.constructor_exception_specification = exception_specification
        symbol.nonthrowing = bool(exception_specification)
        symbol.constructor_trivial = False
        symbol.constructor_deleted = False
        symbol.method_static = False
        symbol.method_const = False
        symbol.internal_linkage = owner.internal_linkage
        symbol.c_name = _complete_name(owner, signature)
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
        if (owner.internal_linkage and not getattr(owner, 'closure_policy_local', False)
                and not static_definitions(owner)):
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
    return bind_constructor_body(parser, definition, symbol, parameter_scope, declaration, this, name.coord)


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
            if member.value == owner.name:
                raise CppDiagnostic("cpp.unsupported.delegating-constructors", "delegation requires constructor lifetime integration", member.coord)
            target = definition.scope.lookup(member.value, member.coord)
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


def lower_member_initializers(parser, definition, this, initializers, *, construction_calls=None):
    """Initialize concrete fields in declaration order, without zeroing omissions."""
    stores = []
    base = getattr(definition, "base", None)
    if base is not None:
        # [class.base.init]/13: the direct base is initialized before members.
        stores.extend(lower_base_initializer(parser, definition, this, initializers.get(base),
                                             construction_calls=construction_calls))
    if definition.polymorphic:
        # [class.cdtor]/4: after the base subobject, before any member, the
        # class's own table (the base constructor stored the base's).
        from pcc.frontends.cpp.virtual_functions import vptr_store
        stores.append(vptr_store(definition, this, this.coord))
    from pcc.frontends.cpp.anonymous_unions import field as member_field, initialized_member
    for member in definition.members:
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
            store = initialize(parser, member, this, given, construction_calls=construction_calls)
            if store is not None:
                stores.append(store)
            continue
        if member not in initializers and getattr(member, 'default_initializer_tokens', None) is not None:
            from pcc.frontends.cpp.default_member_initializers import value as default_value
            value = default_value(member, c_ast.ID(this.c_name, member.coord))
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
        stores.append(c_ast.Assignment("=", field, value, member.coord))
    return stores


def lower_base_initializer(parser, definition, this, initializer, *, construction_calls=None):
    """Construct the base subobject at its address; never copy or zero it."""
    from pcc.frontends.cpp.inheritance import base_slot
    from pcc.frontends.cpp.member_initialization import requires_destruction
    slot = base_slot(definition)
    base = slot.dtype
    if not base.definition.constructors.overloads:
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
    if requires_destruction(base) and construction_calls is None:
        raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                            "base construction requires an enclosing closed-construction proof", slot.coord)
    arguments = [] if initializer is None else list(initializer.expressions)
    # [class.base.init]: the base subobject of *this, a `definition` object.
    return [constructor_call(parser, base, arguments, slot.subobject_address(this, slot.coord), slot.coord,
                             construction_calls=construction_calls,
                             initialization_kind="value" if initializer is not None and not arguments else "default",
                             object_type=base, access_object=definition.dtype)]


def _check_constexpr_constructor(parser, definition, symbol, declaration, stores, body, initializers):
    """[dcl.constexpr], [class.base.init] for integral member construction.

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
            or any(not parser.types.integral(symbol.parameters[index]) for index in passed)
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
    construction_calls = {}
    previous_member, previous_this, previous_return = parser.member_function, parser.this_symbol, parser.return_type
    parser.scope = parameter_scope
    parser.member_function, parser.this_symbol, parser.return_type = symbol, this, "void"
    try:
        initializers = parse_member_initializers(parser, definition)
        stores = lower_member_initializers(parser, definition, this, initializers,
                                          construction_calls=construction_calls)
        body = parser._block(new_scope=False)
        if symbol.constexpr:
            try:
                _check_constexpr_constructor(parser, definition, symbol, declaration, stores, body, initializers)
            except CppDiagnostic:
                if getattr(owner, "instantiation", None) is None:
                    raise
                symbol.constexpr = False  # [dcl.constexpr]/6: this specialization is still valid.
        body.block_items = list(symbol.parameter_objects) + stores + body.block_items
    finally:
        parser.scope = parent
        parser.member_function, parser.this_symbol, parser.return_type = previous_member, previous_this, previous_return
    from pcc.frontends.cpp.construction_state import record_body
    from pcc.frontends.cpp.empty_values import passed_parameters
    passed = passed_parameters(parser, symbol.parameters, coord)
    params = tuple((param.name, symbol.parameters[index]) for param, index in zip(
        declaration.type.args.params[1:], passed))
    record_body(parser, symbol, body, this, params, construction_calls)
    finish_construction_body(parser, symbol, body, construction_calls, selected_destructors, coord)
    return c_ast.FuncDef(declaration, None, body, coord)


def _only_base_initialization(symbol, body, construction_calls, selected_destructors):
    """[except.ctor] A failed first base construction has no live predecessor.

    Only a single direct base invocation qualifies. No subsequent member
    initialization, local lifetime or constructor-body effects may follow
    it. The call remains potentially throwing for every caller.
    """
    definition = symbol.class_owner.definition
    base = definition.base
    if (base is None or definition.members or len(selected_destructors) != 1
            or len(body.block_items) != 1 or len(construction_calls) != 1):
        return False
    call = body.block_items[0]
    target = construction_calls.get(call)
    if (not isinstance(call, c_ast.FuncCall) or target is None
            or target.class_owner is not base.dtype
            or selected_destructors[0][1] is not base.dtype.definition.destructor):
        return False
    # No argument cleanup (in particular no materialized temporary).
    for value in call.args.exprs[1:]:
        while isinstance(value, c_ast.Cast):
            value = value.expr
        if not isinstance(value, (c_ast.Constant, c_ast.ID)):
            return False
    return True


def finish_construction_body(parser, symbol, body, construction_calls, selected_destructors, coord):
    """One effect owner for bound C1 definitions and replayed class Patterns."""
    closed = closed_construction_body(body, construction_calls, parser.nonthrowing_calls)
    if (selected_destructors and not closed
            and not _only_base_initialization(symbol, body, construction_calls, selected_destructors)):
        from pcc.frontends.cpp.construction_state import defer_candidate
        if not symbol.nonthrowing and defer_candidate(parser, symbol, body, coord):
            # The original C1 obligation remains pending until the exact
            # concrete instance bodies have been emitted and checked.
            symbol.state_construction_pending = True
            symbol.closed_construction_required = coord
            register_pending_construction(parser, symbol)
            symbol.closed_normal_body = False
            return
        raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                            "unknown construction effects require partial member exception cleanup", coord)
    if symbol.nonthrowing and not closed:
        # A noexcept declaration is valid even if its definition can throw.
        # Merely emitting the original call would lose std::terminate on an
        # escaping exception. Until the shared EH owner exists, keep this
        # capability boundary rather than certify it from the declaration.
        raise CppDiagnostic("cpp.unsupported.exceptions",
                            "non-throwing constructor body needs runtime enforcement of escaping exceptions", coord)
    require_deferred_construction_proof(symbol, closed)
    symbol.closed_construction_body = closed
    symbol.closed_normal_body = call_free_body(body)



def _function_declaration_ahead(parser):
    """Prefer real parameter-declaration syntax in the most-vexing parse.

    This is syntax-only lookahead, never parameter installation or expression
    evaluation. In particular int(42) is an expression but int(x) can declare
    a parameter even if an outer object x is visible. Shared declarator syntax
    recognizes named and abstract nested/function forms before any lowering.
    """
    if parser._peek().value != ")" and not parser._is_type(parser._peek()):
        return False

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
            parser._type(check_lowering=False)
            start = parser.cursor.position
            syntax = DeclaratorParser(parser.cursor, parser._identifier,
                                      parse_parameters=parameter_clause,
                                      parse_array_bound=array_bound_tokens)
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


def call_free_body(body):
    """A bounded proof, not a noexcept inference for arbitrary external calls."""
    pending = [body]
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.FuncCall):
            return False
        pending.extend(child for _name, child in node.children())
    return True


def pending_construction_body(selected):
    """A C1 whose body is bound later in this unit, not one already bound."""
    return (getattr(selected, "state_construction_pending", False)
            or not hasattr(selected, "closed_construction_body") and not getattr(selected, "defined", False))


def register_pending_construction(parser, selected):
    """Every selected C1 bound later; closed_construction_body may move a
    caller's proof obligation onto it."""
    if pending_construction_body(selected):
        parser.pending_construction_proofs[id(selected)] = selected


def defer_construction_proof(parser, selected, coord):
    """The obligation moves to the body; the unit fails if none is bound."""
    if getattr(selected, "closed_construction_required", None) is None:
        selected.closed_construction_required = coord
    register_pending_construction(parser, selected)


def require_deferred_construction_proof(symbol, closed):
    required = getattr(symbol, "closed_construction_required", None)
    if required is not None and not closed:
        raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                            "member-owning constructor call requires a bound closed-construction proof", required)


def unbound_construction_proofs(parser):
    """End of unit: a deferred C1 proof whose body never arrived (another unit
    or no definition) has no proof of its construction effects."""
    for symbol in parser.pending_construction_proofs.values():
        if (getattr(symbol, "closed_construction_required", None) is not None
                and not hasattr(symbol, "closed_construction_body")):
            raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                                "member-owning constructor call requires a bound closed-construction proof",
                                symbol.closed_construction_required)


def construction_cannot_escape(selected):
    """A semantic C1 promise or a separately proved construction body."""
    return (getattr(selected, "nonthrowing", False)
            or getattr(selected, "closed_construction_body", False))


def closed_construction_body(body, construction_calls, nonthrowing_calls=()):
    """Prove exact generated member C1 chains, including every argument effect.

    Expanded defaults, scalar stores and the completed body are all visited.
    An exact selected call with a non-throwing declaration can establish its
    own invocation edge; an ordinary potentially-throwing declaration alone
    cannot. Neither hides the address, default or argument descendants.
    This is shared with reserved placement construction. The older
    call-free closed_normal_body remains separate metadata, not a chain proof.
    """
    pending = [body]
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.FuncCall) and node not in nonthrowing_calls:
            selected = construction_calls.get(node)
            if (selected is not None and not construction_cannot_escape(selected)
                    and not hasattr(selected, "closed_construction_body")
                    and getattr(selected, "class_template_instance", None) is not None
                    and not getattr(selected, "defined", False)):
                # A pending class template C1 (instantiated after this caller)
                # takes the obligation; its own instantiation proves the chain
                # or fails the compilation. A later non-template definition
                # carries one only when its own call required the proof
                # (constructor_call, member cleanup).
                selected.closed_construction_required = node.coord
            if selected is None or not (construction_cannot_escape(selected)
                                        or getattr(selected, "closed_construction_required", None) is not None):
                return False
        pending.extend(child for _name, child in node.children())
    return True


def constructor_call(parser, dtype, arguments, address, coord, require_closed=False, *,
                     direct_list=False, copy_initialization=False, construction_calls=None,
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
    group = dtype.definition.constructors
    from pcc.frontends.cpp.inheritance import is_proper_base
    if (len(arguments) == 1 and (unqualified(arguments[0].dtype) is dtype
                                 or is_proper_base(dtype, arguments[0].dtype))
            and not any(is_copy_constructor(candidate, dtype) for candidate in group.overloads)):
        # A same-class argument can select an implicitly declared copy
        # constructor even when no spelled constructor is viable. Do not
        # mistake the incomplete candidate set for a no-viable diagnostic.
        raise CppDiagnostic("cpp.unsupported.class-initialization",
                            "implicit copy constructor declaration/definition requires special-member semantics", coord)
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
                                    [arg.dtype for arg in arguments], parser.types, coord,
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
    from pcc.frontends.cpp.member_initialization import requires_destruction
    member_cleanup = any(requires_destruction(member.dtype) for member in dtype.definition.members)
    register_pending_construction(parser, selected)
    if member_cleanup and not construction_cannot_escape(selected):
        if pending_construction_body(selected):
            # Its body (a class template instantiation or a later definition
            # in this unit) proves or rejects the same chain when it is bound.
            defer_construction_proof(parser, selected, coord)
        else:
            raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                                "member-owning constructor call requires a bound closed-construction proof", coord)
    if require_closed and not construction_cannot_escape(selected):
        raise CppDiagnostic('cpp.unsupported.placement-constructor-effects',
                            'unknown constructor effects need exception/cleanup integration', coord)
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
    if member_cleanup and not closed_construction_body(invocation, {call: selected}, parser.nonthrowing_calls):
        raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                            "member-owning construction requires closed argument and default effects", coord)
    if construction_calls is not None:
        construction_calls[call] = selected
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
    if not available(parser, plain):
        raise CppDiagnostic("cpp.unsupported.class-value-abi",
                            "constructor class-by-value arguments require copy semantics", coord)


def convert_constructor_argument(parser, expression, dtype, coord):
    """The C argument of a selected constructor's parameter."""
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
    """N4659 [class.copy.ctor]/1: a same-class reference plus only defaults."""
    if not symbol.parameters:
        return False
    first = symbol.parameters[0]
    if not isinstance(first, ReferenceType) or unqualified(first.referent) is not owner:
        return False
    defaults = getattr(symbol, "default_arguments", ())
    return len(symbol.parameters) == 1 or (
        len(defaults) == len(symbol.parameters) and all(defaults[1:]))
