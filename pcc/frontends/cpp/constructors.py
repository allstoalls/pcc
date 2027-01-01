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
from pcc.frontends.cpp.classes import element_class, is_class_type, require_complete, require_enclosing_scope
from pcc.frontends.cpp.declarators import DeclaratorParser, QualifiedName, parse_qualified_name
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.inline_methods import add_definition, define_outside, own_definition
from pcc.frontends.cpp.exception_specifications import parse_exception_specification, record
from pcc.frontends.cpp.members import mangle_member
from pcc.frontends.cpp.sema import Scope, Symbol, resolve_overload
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, array_type, contains_function, function_type,
    unqualified,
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
        owner, _accessed = parser.scope.declarator_qualifier(
            QualifiedName(name.tokens[:-1], name.global_scope, name.coord))
        return (owner is not None and owner.kind == "type" and is_class_type(owner.dtype)
                and name.parts[-1] == unqualified(owner.dtype).name)


def _complete_name(owner, parameters):
    return mangle_member(owner, "", parameters, special="C1")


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
    from pcc.frontends.cpp.virtual_tables import hidden_parameters
    arguments[:0] = [parser._decl(this.c_name, this.dtype, coord), *hidden_parameters(symbol.class_owner, coord)]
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
        target, accessed = parent.declarator_qualifier(
            QualifiedName(name.tokens[:-1], name.global_scope, name.coord))
        owner = unqualified(target.dtype)
        require_complete(owner, name.coord)
        definition = owner.definition
        for access in accessed:
            definition.scope.check_named_member_access(*access)
        require_enclosing_scope(parser, owner, parent, name.coord)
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
        exception_specification = parse_exception_specification(parser, member=None if outside else definition)
    finally:
        parser.scope = parent
        parser.bodyless_declaration = False
    if outside and any(default_arguments):
        raise CppDiagnostic("cpp.unsupported.default-argument-context",
                            "out-of-class constructor default additions require special-member declaration rules", name.coord)
    if parser._peek().value in ("const", "volatile"):
        raise CppDiagnostic("cpp.constructor-cv", "constructors cannot have cv-qualifiers", parser._peek().coord)
    deleted, awaiting = ahead(parser), False
    from pcc.frontends.cpp.pending_signatures import await_class, awaited_argument
    for _, dtype in params:
        await_class(parser, dtype, name.coord)
        if contains_function(dtype):
            from pcc.frontends.cpp.function_pointers import require_class_operands
            signature = unqualified(dtype)
            while not function_type(signature):  # Pointers, arrays and references can stand in front of it.
                signature = unqualified(signature.referent if isinstance(signature, ReferenceType)
                                        else signature.element if array_type(signature) else signature.pointee)
            require_class_operands(parser, (signature.result, *signature.parameters), name.coord, used=False)
        from pcc.frontends.cpp.empty_values import left_out
        plain = unqualified(dtype)
        specialized = is_class_type(dtype) and awaited_argument(
            dtype, declared=parser._peek().value not in (":", "{")) is not None
        if (is_class_type(dtype) and (specialized or not left_out(parser, dtype, name.coord)) and not plain.complete
                and plain is not owner and (deleted or parser._peek().value in (";", *(":", "{") * specialized))
                and not (specialized and outside) and (specialized or getattr(plain, "complete_layout", None) is None)):
            awaiting = awaiting or not deleted  # [dcl.fct]/9
        elif is_class_type(dtype) and not left_out(parser, dtype, name.coord):
            _require_value_parameter(parser, owner, dtype, name.coord, used=not outside and parser._peek().value in (":", "{")
                                     and getattr(owner, "template_origin", None) is None or outside)
    defaulted = not deleted and parser._peek().value == "="
    copied = False
    if defaulted and outside:
        from pcc.frontends.cpp.defaulted_copies import empty_body, require_copy
        copied = bool(params) and require_copy(parser, owner, [dtype for _, dtype in params], name.coord)
        empty_body(parser)
        defaulted = False
    if defaulted:
        if exception_specification is False:
            raise CppDiagnostic("cpp.unsupported.exceptions",
                                "a defaulted constructor declared noexcept(false) is not implemented", name.coord)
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
    if outside and not deleted and parser._peek().value not in (":", "{"):
        raise CppDiagnostic("cpp.member-definition-required", "out-of-class constructor declaration requires a body", name.coord)
    signature = tuple(unqualified(dtype) for _, dtype in params)
    group = definition.constructors
    previous = next((item for item in group.overloads if item.parameters == signature), None)
    if outside:
        if previous is None:
            raise CppDiagnostic("cpp.no-matching-member", "constructor definition does not match a declaration", name.coord)
        from pcc.frontends.cpp.members import take_definition
        take_definition(definition, previous, name.coord)
        if previous.defined:
            raise CppDiagnostic("cpp.redefinition", "constructor is already defined", name.coord)
        # A user-provided constructor with no specification is potentially
        # throwing ([except.spec]/3), unlike a destructor.
        if previous.nonthrowing != bool(exception_specification):
            raise CppDiagnostic("cpp.conflicting-exception-specification",
                                "constructor declarations have different exception specifications", name.coord)
        if previous.constexpr != constexpr:
            raise CppDiagnostic("cpp.conflicting-constexpr", "function declarations must agree on constexpr", name.coord)
        symbol = previous
        symbol.defined = True
    else:
        if previous is not None:
            raise CppDiagnostic("cpp.redeclaration", "constructor cannot be redeclared within its class", name.coord)
        symbol = declare_constructor(definition, signature, name.coord, explicit=explicit, constexpr=constexpr,
                                     exception_specification=exception_specification)
        record(parser, symbol, exception_specification)
        symbol.constructor_user_provided = not defaulted and not deleted
        symbol.in_class_body = inline_definition
        symbol.constructor_defaulted = defaulted
        symbol.constructor_defaulted_on_first_declaration = defaulted
        symbol.c_name = _complete_name(owner, signature)
        symbol.explicit_inline = inline or constexpr  # [dcl.constexpr]/1
        group.overloads.append(symbol)
    from pcc.frontends.cpp.default_arguments import merge
    merge(parser, symbol, default_arguments, definition.scope)
    if deleted:
        finish(parser, symbol, name.coord, redeclaration=outside)
        symbol.constructor_deleted = True
        return None
    parser.function_projection_names.add(symbol.c_name)
    if awaiting:
        from pcc.frontends.cpp.pending_signatures import DeferredDefinition, defer
        if inline_definition:
            for parameter in filter(None, parameter_symbols):
                parameter.c_name = parser._local_projection_name(parameter.name)
            DeferredDefinition(parser, definition, symbol, parameter_scope, parameter_symbols,
                               [dtype for _, dtype in params])
            return None
        defer(symbol)
        parser._expect(";")
        return None
    for parameter in parameter_symbols:
        if parameter is not None:
            parameter.c_name = parser._local_projection_name(parameter.name)
    declaration, this = _declaration(parser, symbol, params, parameter_symbols, outside or inline_definition)
    if defaulted:
        from pcc.frontends.cpp.default_constructors import defer_definition
        defer_definition(definition, symbol, parameter_scope, declaration, this)
        return declaration
    if inline_definition:
        from pcc.frontends.cpp.inline_constructors import DeferredConstructor, collect_definition
        tokens = collect_definition(parser)
        own_definition(symbol)
        add_definition(parser, definition, DeferredConstructor(
            symbol, parameter_scope, declaration, this, tokens, name.coord,
        ))
        return declaration
    if not outside:
        parser._expect(";")
        return declaration
    if parser.kept_definition is not None:
        from pcc.frontends.cpp.inline_constructors import DeferredConstructor, collect_definition
        from pcc.frontends.cpp.outside_members import keep
        return keep(parser, DeferredConstructor(
            symbol, parameter_scope, declaration, this, collect_definition(parser), name.coord))
    define_outside(parser, symbol, declaration, inline, name.coord)
    if copied:
        from pcc.frontends.cpp.implicit_members import define_defaulted
        return define_defaulted(parser, definition, symbol, declaration, this, params[0][1])
    return bind_constructor_body(parser, definition, symbol, parameter_scope, declaration, this, name.coord)


def lower_member_initializers(parser, definition, this, initializers):
    """Initialize concrete fields in declaration order, without zeroing omissions.

    An exception after a subobject is complete destroys it ([except.ctor]/3).
    """
    from pcc.frontends.cpp.lifetimes import subobject_region
    from pcc.frontends.cpp.mem_initializers import ArrayList, delegated
    if definition.dtype in initializers:
        return delegated(parser, definition.dtype, this, initializers[definition.dtype])
    from pcc.frontends.cpp.inheritance import base_slots
    from pcc.frontends.cpp.virtual_tables import if_complete, joined, stores as table_stores
    stores, slots = [], base_slots(definition)
    if any([slot.virtual for slot in slots]):
        # [class.cdtor]/2: the initializer of a base can use a virtual base of the object.
        stores.extend(table_stores(parser, definition, this, this.coord, own=True))
    for slot in slots:
        # [class.base.init]/13: the bases are initialized before the members, first the virtual ones.
        initialized = lower_base_initializer(parser, definition, this, slot, initializers.get(slot.key))
        stores.extend([if_complete(definition.dtype, initialized, slot.coord)] if slot.virtual and initialized else initialized)
        stores.extend(subobject_region(parser, slot, this))
    stores = joined(stores)
    if definition.dynamic:
        # [class.cdtor]/4: after the base subobjects, before any member, the
        # tables of this class (the base constructors stored theirs).
        stores.extend(table_stores(parser, definition, this, this.coord))
    from pcc.frontends.cpp.anonymous_unions import field as member_field, initialized_in_place
    from pcc.frontends.cpp.class_arrays import constructed as constructed_array, member as array_member
    from pcc.frontends.cpp.class_temporaries import end_statement
    from pcc.frontends.cpp.implicit_members import CopiedStorage
    from pcc.frontends.cpp.variant_members import initialized as initialized_members
    members = []
    for member in initialized_members(definition, initializers):
        members += ([member] if isinstance(initializers.get(member), CopiedStorage)
                    else initialized_in_place(definition, member, initializers))
    for member in members:
        given = initializers.get(member)
        if isinstance(given, CopiedStorage):
            field = member_field(c_ast.ID(this.c_name, member.coord), "->", member, member.coord)
            stores.extend(given.stores(parser, member.dtype, field, member.coord))
            stores.extend(subobject_region(parser, member, this))
            continue
        if array_type(member.dtype):
            from pcc.frontends.cpp.arrays import const_array_elements, zero_array_member
            if constructed_array(member.dtype):
                stores.extend(array_member(parser, member, this, initializers))
                stores.extend(subobject_region(parser, member, this))
                continue
            if member not in initializers and getattr(member, 'default_initializer_tokens', None) is None:
                if const_array_elements(member.dtype):
                    raise CppDiagnostic('cpp.const-initializer',
                                        'const array elements require initialization', member.coord)
                # Default-initialization of scalar elements emits no stores.
                continue
            if isinstance(initializers.get(member), ArrayList):
                stores.extend(initializers[member].stores(parser, member, this))
                continue
            if member not in initializers:
                from pcc.frontends.cpp.default_member_initializers import array_stores
                stores.extend(array_stores(parser, member, this))
                continue
            field = member_field(c_ast.ID(this.c_name, member.coord), "->", member, member.coord)
            stores.append(zero_array_member(parser, member.dtype, field, member.coord))
            continue
        if is_class_type(member.dtype):
            from pcc.frontends.cpp.default_member_initializers import arguments as default_arguments
            from pcc.frontends.cpp.member_initialization import initialize
            given = (initializers[member] if member in initializers
                     else default_arguments(parser, member, this))
            store = initialize(parser, member, this, given)
            if store is not None:
                stores.append(end_statement(parser, store, member.coord))
            stores.extend(subobject_region(parser, member, this))
            continue
        if member not in initializers and getattr(member, 'default_initializer_tokens', None) is not None:
            from pcc.frontends.cpp.default_member_initializers import value as default_value
            value = default_value(parser, member, this)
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


def lower_base_initializer(parser, definition, this, slot, initializer):
    """Construct the base subobject at its address; never copy or zero it."""
    from pcc.frontends.cpp.inherited_constructors import Passed
    base = slot.dtype
    if isinstance(initializer, Passed):
        return [initializer.call(parser, slot.subobject_address(this, slot.coord), slot.coord,
                                 slot.arguments(slot.coord))]
    copied = initializer is not None and len(initializer.expressions) == 1 and (
        unqualified(initializer.expressions[0].dtype) is base
        # `B({...})`: the implicit copy constructor takes an object that the list initializes ([over.match.list]).
        or not initializer.direct_list and getattr(initializer.expressions[0].dtype, "cpp_braced_list", False))
    if not base.definition.constructors.overloads and not copied:
        if initializer is not None and not initializer.expressions and base.definition.aggregate:
            from pcc.frontends.cpp.aggregate_construction import empty_base
            return empty_base(parser, base, slot.subobject_address(this, slot.coord), slot.coord)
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
                            direct_list=initializer is not None and initializer.direct_list,
                            initialization_kind="value" if initializer is not None and not arguments else "default",
                            object_type=base, access_object=definition.dtype, temporaries=True,
                            tables=slot.arguments(slot.coord))
    return [end_statement(parser, call, slot.coord)]


def literal_type(dtype):
    """[basic.types]/10: whether a constant expression can hold an object of this type."""
    dtype = unqualified(dtype)
    while array_type(dtype):
        dtype = unqualified(dtype.element)
    if not is_class_type(dtype):
        return True
    definition = dtype.definition
    if definition is None or not dtype.complete or definition.calls_destructor():
        return False
    return ((definition.aggregate or any(constructor.constexpr and not is_copy_constructor(constructor, dtype)
                                                  for constructor in definition.constructors.overloads))
            and not any([specifier.virtual for specifier in definition.bases])
            and all(literal_type(specifier.dtype) for specifier in definition.bases)
            and all(literal_type(member.dtype) for member in definition.members))


def _check_constexpr_constructor(parser, definition, symbol, declaration, stores, body, initializers):
    """[dcl.constexpr], [class.base.init]: the member values of a constant object.

    /4.1 requires literal parameter types; any of them can stay unused.
    Check the bound initializers, including defaults, after class completion.
    A constructor is modeled when its body is empty and every member is
    integral and gets a literal or a by-value parameter. Keep the bound
    parameter positions and constant facts for required static initialization.
    Any other constructor has no such facts: an object that needs its value in
    a constant expression reports the gap, and an ordinary object calls it.
    """
    from pcc.frontends.cpp.anonymous_unions import initialized_in_place, left_out, unnamed_path
    from pcc.frontends.cpp.empty_values import passed_parameters
    passed = passed_parameters(parser, symbol.parameters, symbol.coord)
    members = [target for member in definition.members for target in initialized_in_place(definition, member, initializers)]
    if any(not literal_type(symbol.parameters[index]) for index in passed):
        raise CppDiagnostic("cpp.unsupported.classes",
                            "a parameter of a constexpr constructor requires a literal type", symbol.coord)
    delegating = definition.dtype in initializers
    if not delegating and not definition.dtype.is_union and (left_out(definition, initializers) or any(
            member not in initializers and element_class(member.dtype) is None
            and getattr(member, "default_initializer_tokens", None) is None for member in members)):
        raise CppDiagnostic("cpp.unsupported.classes",
                            "a constexpr constructor that leaves a member uninitialized is not implemented", symbol.coord)
    from pcc.frontends.cpp.constants import NOT_CONSTEXPR_CALL, converted_fact, known
    for expression in initializers.values():
        node = getattr(expression, "node", None)
        while isinstance(node, c_ast.Cast):
            node = node.expr
        if isinstance(node, c_ast.FuncCall):
            fact = parser._constant_fact(expression)
            if fact is not None and fact.reason == NOT_CONSTEXPR_CALL:
                # [dcl.constexpr]/5: no argument gives a constant expression.
                raise CppDiagnostic("cpp.unsupported.classes", "a constexpr constructor calls a function "
                                    "that is not constexpr", node.coord or symbol.coord)
    if (definition.bases or definition.dynamic or delegating
            or definition.calls_destructor() or definition.dtype.is_union
            or body.block_items or len(stores) != len(definition.members)
            or any(not parser.types.integral(m.dtype) for m in members)):
        return
    parameters = {p.name for p in declaration.type.args.params[1:]}
    for store in stores:
        value = store.rvalue
        while isinstance(value, c_ast.Cast):
            value = value.expr
        if isinstance(value, c_ast.Constant) and value.type in ("int", "char"):
            continue
        if isinstance(value, c_ast.ID) and value.name in parameters:
            continue
        return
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
    previous_function, previous_jumps = parser.current_function, parser.function_jumps
    from pcc.frontends.cpp.class_temporaries import FullExpression
    from pcc.frontends.cpp.jumps import FunctionJumps
    from pcc.frontends.cpp.mem_initializers import parse
    # [class.temporary]/4: each mem-initializer is a full-expression. A store
    # takes the temporaries that its own tree constructs.
    enclosing = parser.full_expression, parser.temporary_storage
    parser.full_expression, parser.temporary_storage = FullExpression(), []
    parser.scope = parameter_scope
    parser.member_function, parser.this_symbol, parser.return_type = symbol, this, "void"
    parser.current_function = parameter_scope.function_symbol = symbol
    parser.function_jumps = FunctionJumps()
    try:
        initializers = parse(parser, definition)
        stores = lower_member_initializers(parser, definition, this, initializers)
        storage = parser.temporary_storage
        parser.full_expression, parser.temporary_storage = enclosing
        body = parser._block(new_scope=False)
        parser.function_jumps.finish(parser)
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
        parser.current_function, parser.function_jumps = previous_function, previous_jumps
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    declare_nonthrowing(parser, symbol)
    return parser.lowered.define(symbol, c_ast.FuncDef(declaration, None, body, coord))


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

    def noexcept_tokens():
        from pcc.frontends.cpp.retained_templates import attribute_end
        tokens, start = parser.cursor.tokens, parser.cursor.position
        parser.cursor.position = attribute_end(tokens, start) if tokens[start + 1].value == "(" else start + 1
        return True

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
                                      member_owner=OwnerReader(parser), parse_noexcept=noexcept_tokens)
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
    arguments = argument(parser, dtype, arguments, symbol.coord, direct=not copy_initialization, braces=direct_list)
    from pcc.frontends.cpp.braced_lists import list_element
    if direct_list and list_element(dtype) is not None and not (
            len(arguments) == 1 and unqualified(arguments[0].dtype) is dtype):
        # [dcl.init.list]/3.5: the elements live as long as this object.
        from pcc.frontends.cpp.braced_lists import initialized, listed_again
        arguments = [initialized(parser, listed_again(arguments, symbol.coord), dtype, symbol.coord)]
        direct_list = False
    if len(arguments) == 1 and is_class_type(arguments[0].dtype):
        from pcc.frontends.cpp.class_values import same_class_value
        copied = same_class_value(parser, arguments[0], dtype, direct=direct_list or not copy_initialization)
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
    symbol.jump_entry = "initialized" if arguments or direct_list or copy_initialization else "class-default"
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
                     temporaries=False, prvalue=False, tables=None):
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
    given, arguments = arguments, argument(parser, dtype, arguments, coord, direct=not copy_initialization,
                                           braces=direct_list)
    if arguments is not given and arguments[0] is not given[0] and unqualified(arguments[0].dtype) is dtype:
        from pcc.frontends.cpp.class_result_guards import pending_node
        if access_object is None and pending_node(arguments[0].node):
            # [dcl.init]/17.6.1: the result of the conversion function is the object itself, but no base (CWG2403).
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
            from pcc.frontends.cpp.class_result_guards import pending_node
            if temporaries and pending_node(arguments[0].node):
                from pcc.frontends.cpp.class_temporaries import materialize
                held, construction = materialize(parser, arguments[0], coord)
                return c_ast.StmtExpr(c_ast.Compound(
                    [construction, copied(parser, dtype, address, held, coord)], coord), coord)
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
        from pcc.frontends.cpp.empty_values import omitted
        converted = []
        for argument, target in zip(arguments, selected.parameters):
            converted += (omitted(target, coord) if argument is None else
                          [convert_constructor_argument(parser, argument, target, coord)])
    from pcc.frontends.cpp.default_constructors import value_initialization_prefix
    zeroing, address = value_initialization_prefix(parser, selected, address, coord, initialization_kind)
    preparation.extend(zeroing)
    if tables is None:
        from pcc.frontends.cpp.virtual_tables import complete_arguments
        tables = complete_arguments(dtype, coord)
    from pcc.frontends.cpp.constant_calls import NOT_CONSTEXPR_CALL
    from pcc.frontends.cpp.lowered_unit import constexpr
    if not constexpr(selected):
        parser.lowered.excluded[selected.c_name] = NOT_CONSTEXPR_CALL
    call = c_ast.FuncCall(c_ast.ID(selected.c_name, coord), c_ast.ExprList([address, *tables, *converted], coord), coord)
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
        from pcc.frontends.cpp.class_values import constructs, same_class_value
        _require_value_parameter(parser, None, dtype, coord, used=True)
        value = same_class_value(parser, expression, dtype)
        if value is None:
            if constructs(parser, expression, dtype):
                return parser._convert(expression, dtype, coord)  # As the argument of another function.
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
