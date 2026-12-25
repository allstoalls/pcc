"""Namespace objects with checked identity, linkage and initialization.

Static initialization takes target-proven integral, enumeration and floating
values, zero, null pointers, addresses of functions, declared namespace objects
and static data members (also after a cast to another pointer type), and
ordinary string literals (a `const char*` initialized with the literal's static
array, [conv.array]). A class with trivial special members that holds such
scalars, or an array of either, takes explicit braces, which can complete its
bound. dynamic_initialization.py owns a value that is proven not to be constant.
Pure C++-linkage extern declarations of complete ordinary classes and external
array declarations without initializers create no storage.
A thread_local object uses a constant template with no dynamic initialization or
thread-exit cleanup. Code accesses an external one directly, not through the wrapper
function that the C++ ABI has for initialization by another compiler's unit. Inline
TLS, block extern/static and dependent declarations stay explicit gaps.

Rules: N4659 [basic.def], [basic.link], [basic.start.static], [dcl.init].
ABI: https://itanium-cxx-abi.github.io/cxx-abi/abi.html#mangling
Original implementation; no upstream compiler source is copied.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import constinit
from pcc.frontends.cpp.classes import is_class_type, require_complete, trivial_special_members
from pcc.frontends.cpp import floating_constants
from pcc.frontends.cpp.constants import KNOWN, POINTER, converted_fact, not_constant
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.dynamic_initialization import Elements, NotStatic, initialize, not_static
from pcc.frontends.cpp.lowered_unit import full_expression, required_fact
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import (
    ConstType, array_type, is_enum_type, member_pointer_type, pointer_type, unqualified,
)


_EXPRESSION_KEYWORDS = ("this", "sizeof", "alignof", "new", "true", "false", "nullptr", "static_cast",
                        "reinterpret_cast", "const_cast", "dynamic_cast", "noexcept", "not", "compl")


def parenthesized_ahead(parser):
    """Whether `declarator ( expression` declares an object, and not a function.

    [dcl.ambig.res]/1: a clause that can be a parameter list is one. A name
    that nothing declares keeps the diagnostic of a parameter type.
    """
    from pcc.frontends.cpp.constructors import _function_declaration_ahead
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value in ("*", "&", "&&", "const"):
        index += 1
    if tokens[index].kind != "ID" or tokens[index + 1].value != "(":
        return False
    first, second = tokens[index + 2], tokens[index + 3]
    if first.value in (")", "...", "__attribute__") or first.kind == "EOF":
        return False
    parent = parser.scope
    with parser.cursor.tentative():
        parser.cursor.position = index + 2
        # Which function this declares, if any, decides later whether it can name private members.
        parser.scope = Scope(parent)
        parser.scope.deferred_member_access = []
        try:
            if parser._is_type(first):
                return second.value in ("(", "{", "<", ":") and not _function_declaration_ahead(parser)
        finally:
            parser.scope = parent
    if first.value in ("enum", "struct", "class", "union", "register"):
        return False  # An elaborated type or a storage class starts a parameter.
    return (first.kind != "ID" or first.value in _EXPRESSION_KEYWORDS
            or parser.scope.lookup(first.value) is not None)


def static_initializer(parser, dtype, coord):
    """The initializer ahead of a scalar with static storage duration ([basic.start.static]).

    It is `= expression`, `(expression)`, `{expression}` or `= {expression}`.
    Returns the projected constant initializer and, for arithmetic and enum
    types, its proof. Raises NotStatic for any other value.
    """
    equals = parser._accept("=")
    if parser._peek().value == "{":
        if member_pointer_type(dtype):
            raise CppDiagnostic("cpp.unsupported.namespace-object-initialization",
                                "list initialization of a member pointer with static storage is not implemented",
                                parser._peek().coord)
        from pcc.frontends.cpp.braced_lists import scalar_element
        return static_value(parser, scalar_element(parser, dtype, copied=equals is not None), dtype, coord)
    direct = None if equals is not None else parser._expect("(")
    from pcc.frontends.cpp.function_pointers import select
    expression = select(parser, parser._expression(), dtype, coord)
    from pcc.frontends.cpp.conversion_functions import converted
    expression = converted(parser, expression, unqualified(dtype), coord, direct=direct is not None)
    parser._require_value(expression)
    if direct is not None:
        parser._expect(")")
    return static_value(parser, expression, dtype, coord)


def static_value(parser, expression, dtype, coord):
    """One checked scalar value with static storage: the object or an element."""
    if member_pointer_type(dtype):
        from pcc.frontends.cpp.member_pointers import constant_fields
        return constant_fields(parser, expression, dtype, coord), None
    if array_type(expression.dtype) and expression.symbol is not None:
        expression = parser._decay_array(expression)
    converted = parser._convert(expression, dtype, coord)
    if unqualified(dtype) == "nullptr":
        # Its only value is a constant. An operand that has to be evaluated may not be one.
        if not expression.null_pointer:
            raise not_static(parser, expression, converted, "cpp.unsupported.static-initialization-analysis",
                             "a nullptr_t static initializer requires a null pointer constant", coord)
        return converted, None
    if pointer_type(dtype):
        from pcc.frontends.cpp.function_pointers import names_function
        proof = converted_fact(required_fact(parser, expression), dtype, parser.types, coord)
        proof = proof if proof.status == POINTER else None
        if (expression.null_pointer or expression.static_address is not None
                or names_function(parser, expression, dtype, coord)):
            # A null pointer is a target pointer constant, not a host int.
            return converted, proof
        if proof is not None and proof.value is None:  # the result of a constexpr function
            typename = c_ast.Typename(None, [], parser._scalar_type(None, unqualified(dtype), coord), coord)
            return c_ast.Cast(typename, c_ast.Constant("int", "0", coord), coord), proof
        node = expression.node
        if isinstance(node, c_ast.Constant) and node.type in ("string", "wstring"):
            # The literal's array object has static storage; its decayed
            # address is an address constant ([expr.const]/6).
            return converted, None
        from pcc.frontends.cpp.constant_objects import scalar_initializer
        evaluated = scalar_initializer(parser, expression, dtype, coord)
        if evaluated is not None:
            return evaluated, proof
        raise not_static(parser, expression, converted, "cpp.unsupported.static-initialization-analysis",
                         "pointer static initializer requires a null constant, a string literal or a namespace object address", coord)
    if parser.types.integral(dtype) or is_enum_type(dtype):
        proof = converted_fact(required_fact(parser, expression), dtype, parser.types, coord)
        if proof.status != KNOWN:
            raise not_static(parser, expression, converted, "cpp.unsupported.dynamic-initialization",
                             "initializer is not a modeled target constant, and dynamic initialization is not "
                             "implemented here", coord)
        # Static storage needs a typed constant initializer. This does not
        # fold executable expressions or publish a mutable object's proof.
        return parser._enum_constant_expression(dtype, proof.value, coord).node, proof
    proof = converted_fact(required_fact(parser, expression), dtype, parser.types, coord)
    if proof.status != floating_constants.FLOATING:
        raise not_static(parser, expression, converted, "cpp.unsupported.static-initialization-analysis",
                         "this floating initializer is not a modeled constant", coord)
    return floating_constants.node(proof.value, dtype, coord), proof


def require_internal_definitions(parser, unit):
    """[basic.def.odr]/4: no other unit can define an object with internal linkage that this one uses."""
    missing = {symbol.c_name: symbol for symbol in parser.namespace_objects
               if symbol.internal_linkage and not symbol.defined}
    pending = [unit] if missing else []
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.UnaryOp) and node.op in ("sizeof", "_Alignof"):
            continue
        if isinstance(node, c_ast.ID) and node.name in missing:
            raise CppDiagnostic("cpp.undefined-object", "'" + missing[node.name].name
                                + "' has internal linkage, and this unit uses it without a definition", node.coord)
        pending += [child for _, child in node.children()]


def static_array_initializer(parser, dtype, coord, element=None):
    """`= { ... }`, `{ ... }` or `= "text"` of an array with static storage.

    [dcl.init.aggr], [dcl.init.string]: each scalar is a static_value and
    omitted elements are zero-initialized by the shared C aggregate owner. An
    unknown outer bound is completed by the list. Returns (init, dtype).
    """
    from pcc.frontends.cpp.arrays import (
        deduce_list_bound, lower_array_initializer, parse_string_initializer, string_initializer_ahead,
    )
    from pcc.frontends.cpp.initializers import parse_initializer_list
    if string_initializer_ahead(parser):
        return parse_string_initializer(parser, dtype, coord)
    parser._accept("=")
    if parser._peek().value != "{":
        raise CppDiagnostic("cpp.unsupported.static-initialization-analysis",
                            "static arrays require explicit brace initialization", parser._peek().coord)
    initializer = parse_initializer_list(parser)
    if dtype.bound is None:
        dtype = deduce_list_bound(dtype, initializer, parser.types)
        if not is_class_type(dtype.element):
            parser._check_object_type(dtype, coord)
    return lower_array_initializer(dtype, initializer, parser.types, element or static_element(parser),
                                   parser.scope), dtype


def braced_clauses(parser, owner, coord):
    """`= {...}`, `{...}` or `= T{...}` as the list that initializes the class `owner`."""
    from pcc.frontends.cpp.initializers import parse_initializer_list
    from pcc.frontends.cpp.constant_calls import returned_list, returns_list_ahead
    parser._accept("=")
    if parser._peek().value == "{":
        return parse_initializer_list(parser)
    expression = returned_list(parser) if returns_list_ahead(parser) else parser._expression()
    if unqualified(expression.dtype) is not owner or expression.list_value is None:
        raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                            "this initializer of a static class object is not implemented", coord)
    return expression.list_value


def _record_initializer(parser, dtype, has_initializer, element, coord):
    from pcc.frontends.cpp.initializers import lower_aggregate_initializer
    if has_initializer:
        clauses = braced_clauses(parser, unqualified(dtype), coord)
        return lower_aggregate_initializer(dtype, clauses, parser.types, element, scope=parser.scope)
    _check_default_initialization(dtype, coord)
    # Zero-initialized by the shared C aggregate owner.
    return c_ast.InitList([], coord)


def _check_default_initialization(dtype, coord):
    """[dcl.init]/7: an object without initializer needs a default constructor."""
    definition = unqualified(dtype).definition
    if definition.default_constructor_deleted:
        raise CppDiagnostic("cpp.deleted-default-constructor",
                            "default constructor of '" + definition.dtype.name + "' is deleted", coord)
    if isinstance(dtype, ConstType) and not definition.const_default_constructible:
        raise CppDiagnostic("cpp.const-initializer", "const class requires initialization of its subobjects", coord)


def _scalar(parser, name, dtype, constexpr, coord):
    """The constant initializer ahead and its proof. Code before main stores any other value."""
    from pcc.frontends.cpp.class_temporaries import end_value
    try:
        return static_initializer(parser, dtype, coord)
    except NotStatic as error:
        if constexpr or not error.proven:
            raise
        parser.dynamic_initializers += parser.temporary_storage
        initialize(parser, name, dtype, end_value(parser, error.value, dtype, coord), coord)
        return None, None


def define(parser, name, dtype, has_initializer, constexpr, coord):
    """The initializer ahead of a checked object with static storage duration.

    Returns (C initializer, completed type, proof of a scalar's value). A value
    that is proven not constant is stored before main, except for a constexpr
    object, which must have a constant one.
    """
    if array_type(dtype) or is_class_type(dtype):
        elements = Elements(static_element(parser))
        if array_type(dtype):
            init, dtype = array_initializer(parser, dtype, has_initializer, coord, elements.convert)
        else:
            init = _record_initializer(parser, dtype, has_initializer, elements.convert, coord)
        if not elements.finish():
            return init, dtype, None
        initialize(parser, name, dtype, init, coord)
        return c_ast.InitList([], coord), dtype, None
    if not has_initializer:
        return zero_initializer(parser, dtype, coord), dtype, None
    init, proof = full_expression(parser, lambda: _scalar(parser, name, dtype, constexpr, coord))
    if init is not None:
        return init, dtype, proof
    # Its value is no constant for later initializers either.
    fact = not_constant(unqualified(dtype), "read of a dynamically initialized object", coord)
    return zero_initializer(parser, unqualified(dtype), coord), dtype, fact


def static_element(parser):
    """The conversion of one scalar element of an aggregate with static storage."""
    from pcc.frontends.cpp.function_pointers import select

    def element(expression, target, coord):
        if is_class_type(target):
            raise CppDiagnostic("cpp.unsupported.static-initialization-analysis",
                                "a static class subobject requires explicit braces or a braced temporary", coord)
        expression = select(parser, expression, target, coord)
        from pcc.frontends.cpp.conversion_functions import converted
        expression = converted(parser, expression, unqualified(target), coord)
        parser._require_value(expression)
        return static_value(parser, expression, target, coord)[0]

    return element


def zero_initializer(parser, dtype, coord):
    """[dcl.init]/6: a definition without an initializer is zero-initialized."""
    if isinstance(dtype, ConstType):
        raise CppDiagnostic("cpp.const-initializer", "const objects require an initializer", coord)
    zero = c_ast.Constant("int", "0", coord)
    target = c_ast.Typename(None, [], parser._scalar_type(None, dtype, coord), coord)
    return c_ast.Cast(target, zero, coord)


def is_record_array(dtype):
    while array_type(dtype):
        dtype = dtype.element
    return is_class_type(dtype)


def check_static_array(parser, dtype, has_initializer, coord):
    """Whether an array of this type can have static storage here."""
    from pcc.frontends.cpp.arrays import check_array_element
    if is_record_array(dtype):
        _check_record_array(dtype, has_initializer, coord)
        return
    check_array_element(dtype.element, coord)
    if dtype.bound is not None:
        parser._check_object_type(dtype, coord)


def array_initializer(parser, dtype, has_initializer, coord, element=None):
    """The definition `T a[N] = { ... };` or `T a[N];` of a checked array."""
    from pcc.frontends.cpp.arrays import const_array_elements, require_complete_array
    if has_initializer:
        return static_array_initializer(parser, dtype, coord, element)
    if dtype.bound is None:
        raise CppDiagnostic("cpp.incomplete-array", "an array definition without an initializer requires its bound", coord)
    require_complete_array(dtype, coord)
    if const_array_elements(dtype) and not _const_default_elements(dtype):
        raise CppDiagnostic("cpp.const-initializer", "const array elements require initialization", coord)
    # Zero-initialized by the shared C aggregate owner.
    return c_ast.InitList([], coord), dtype


def _check_record_array(dtype, has_initializer, coord):
    """Elements of a complete class whose special members are all trivial.

    Such an array needs no code before `main` and none at exit. Its members
    are initialized as static_array_initializer describes, or zeroed.
    """
    from pcc.frontends.cpp.arrays import const_array_elements, require_trivial_record_array
    element = dtype
    while array_type(element):
        element = element.element
    require_complete(element, coord)
    if not trivial_special_members(element):
        raise CppDiagnostic("cpp.unsupported.class-array-lifetime",
                            "a static array requires a class with trivial special members", coord)
    if not has_initializer:
        if dtype.bound is not None and const_array_elements(dtype) and not _const_default_elements(dtype):
            raise CppDiagnostic("cpp.const-initializer", "const array elements require initialization", coord)
        require_trivial_record_array(dtype, coord)


def _const_default_elements(dtype):
    while array_type(dtype):
        dtype = dtype.element
    return is_class_type(dtype) and unqualified(dtype).definition.const_default_constructible


def _constant_class_initializer(parser, owner, coord):
    """C++17 same-type prvalue initialization, with no temporary or copy."""
    from pcc.frontends.cpp.constructors import parse_constructor_argument
    from pcc.frontends.cpp.default_arguments import expand
    from pcc.frontends.cpp.default_constructors import require_usable
    from pcc.frontends.cpp.sema import resolve_overload

    parser._expect("=")
    constructed = parser._type(check_lowering=False)
    if unqualified(constructed) is not owner:
        raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                            "constant construction requires a same-type initializer", coord)
    parser._expect("(")
    args = []
    if parser._peek().value != ")":
        while True:
            args.append(parse_constructor_argument(parser))
            if not parser._accept(","):
                break
    parser._expect(")")
    definition = owner.definition
    selected = resolve_overload(definition.constructors, [arg.dtype for arg in args],
                                parser.types, coord, [arg.null_pointer for arg in args],
                                [arg.lvalue or arg.assignment_result for arg in args])
    parser.scope.check_member_access(selected, coord)
    require_usable(selected, coord, object_type=owner)
    bindings = getattr(selected, "constexpr_member_initializers", None)
    if (not selected.constexpr or bindings is None or len(bindings) != len(definition.members)
            or definition.calls_destructor()):
        raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                            "constant construction needs a proven constructor and trivial destruction", coord)
    args = expand(parser, selected, args, coord)
    # Every argument is evaluated, including ones unused by any member.
    arguments = [static_value(parser, arg, target, coord)[1]
                 for arg, target in zip(args, selected.parameters)]
    values = []
    for member, (index, fact) in zip(definition.members, bindings):
        if index is not None:
            fact = converted_fact(arguments[index], member.dtype, parser.types, member.coord)
        if fact is None or fact.status != KNOWN:
            raise CppDiagnostic("cpp.unsupported.static-initialization-analysis",
                                "member value is not a target constant", member.coord)
        values.append(parser._enum_constant_expression(member.dtype, fact.value, coord).node)
    return c_ast.InitList(values, coord)


_THREAD_SPECIFIERS = ("constinit", "static", "thread_local")


def constinit_thread_local_ahead(parser):
    """Whether `constinit` and `thread_local` start this declaration of no class member."""
    from pcc.frontends.cpp.member_pointers import separator_at
    tokens, index = parser.cursor.tokens, parser.cursor.position
    found = set()
    while tokens[index].value in _THREAD_SPECIFIERS:
        found.add(tokens[index].value)
        index += 1
    if not found >= {"constinit", "thread_local"}:
        return False
    while tokens[index].value not in ("=", ";", "{", "(", "[") and tokens[index].kind != "EOF":
        index += 1
    # `T C::m`
    return not (tokens[index - 1].kind == "ID" and tokens[index - 2].value in ("::", ":") and (
        separator_at(tokens, index - 2) or separator_at(tokens, index - 3)))


def parse_constinit_thread_local(parser):
    """[basic.stc.thread], [dcl.constinit]: a definition in a namespace.

    Only admit definitions with constant data and no exit action, and keep
    thread duration distinct from ordinary static storage.
    Without an initializer a scalar is zero ([basic.start.static]/2).
    """
    first, specifiers = parser._peek(), set()
    while parser._peek().value in _THREAD_SPECIFIERS:
        specifier = parser.cursor.take()
        if specifier.value in specifiers:
            raise CppDiagnostic("cpp.duplicate-specifier", "duplicate " + specifier.value, specifier.coord)
        specifiers.add(specifier.value)
    if parser.language_linkage == "C":
        raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                            "a constinit thread_local object with C linkage is not implemented", first.coord)
    dtype = parser._type(check_lowering=False)
    name, dtype = parser._declarator(dtype)
    coord = name.coord
    if is_class_type(dtype):
        require_complete(dtype, coord)
    elif array_type(dtype):
        raise CppDiagnostic("cpp.unsupported.static-initialization-analysis",
                            "a constinit thread_local array is not implemented", coord)
    else:
        parser._check_object_type(dtype, coord)
    symbol = Symbol(name.value, "value", coord, dtype=dtype)
    symbol.thread_local = True
    symbol.requested_language_linkage = parser.language_linkage
    fresh, symbol = symbol, parser.scope.declare_namespace_object(symbol, True, "static" if "static" in specifiers else None)
    declaration = parser._decl(symbol.c_name, dtype, coord)
    if symbol is fresh:
        symbol.object_declaration = declaration
        parser.namespace_objects.append(symbol)
    if is_class_type(dtype):
        if parser._peek().value != "=":
            raise CppDiagnostic("cpp.unsupported.static-initialization-analysis",
                                "a thread_local class object requires an explicit initializer", coord)
        declaration.init = _constant_class_initializer(parser, unqualified(dtype), coord)
    elif parser._peek().value == ";":
        declaration.init = zero_initializer(parser, dtype, coord)
    else:
        declaration.init, _ = static_initializer(parser, dtype, coord)
    parser._expect(";")
    declaration.storage = _storage(symbol)
    symbol.initialization_complete = True
    return declaration


def _storage(symbol):
    """The storage class of this object's C definition."""
    return (["static"] if symbol.internal_linkage else []) + (["thread_local"] if symbol.thread_local else [])


def parse_namespace_object(parser, name, dtype, storage, implicit_extern=False, constexpr=False, thread=False):
    """Bind before initialization; merge declarations of the same entity.

    A prior extern declaration and its later definition retain source order,
    sharing one C++ identity and C name. A later initializer must not be moved
    before the declarations it references. Every C++ definition has an initializer,
    so C tentative-definition rules cannot weaken C++'s one-definition check.
    """
    coord = name.coord
    if name.value == "main" and not parser.scope.namespace_path():
        raise CppDiagnostic("cpp.main-object", "main cannot name a global object", coord)
    has_initializer = parser._peek().value in ("=", "{", "(")
    specifier = storage.value if storage is not None else ("extern" if implicit_extern else None)
    definition = specifier != "extern" or has_initializer
    if array_type(dtype):
        if definition:
            check_static_array(parser, dtype, has_initializer, coord)
        else:
            # [dcl.array] Only the outermost bound can be omitted. There is
            # no aggregate initialization or tentative definition here.
            from pcc.frontends.cpp.arrays import check_array_element
            leaf = dtype
            while array_type(leaf):
                leaf = leaf.element
                check_array_element(leaf, coord, allow_class_element=True)
            if not is_class_type(leaf):
                parser._check_object_type(leaf, coord)
    elif is_class_type(dtype):
        owner = unqualified(dtype)
        # [basic.def]: an extern declaration without an initializer does not
        # define an object. Bind its real class/cv/name identity without
        # allocating storage or requesting initialization/destruction. Neither
        # constructor accessibility, abstractness nor completeness constrains
        # this declaration ([basic.types]/5), and it completes no template
        # specialization. Internal types and dependent contexts retain their
        # separate owners.
        if (parser.scope.kind != "namespace" or parser.parsing_template or parser.template_function is not None
                or parser.instantiating_template or not definition and (
                    owner.internal_linkage or parser.scope.internal_linkage)):
            raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                                "namespace class objects require lifetime/static initialization semantics", coord)
        if definition:
            require_complete(dtype, coord)
    else:
        parser._check_object_type(dtype, coord)
    fresh = Symbol(name.value, "value", coord, dtype=dtype)
    fresh.thread_local = thread
    fresh.requested_language_linkage = parser.language_linkage
    symbol = parser.scope.declare_namespace_object(fresh, definition, specifier)
    first = symbol is fresh
    if first:
        symbol.object_declaration = parser._decl(symbol.c_name, dtype, coord)
        parser.namespace_objects.append(symbol)
    elif (array_type(dtype) and symbol.object_declaration.type.dim is None
          and symbol.dtype.bound is not None):
        symbol.object_declaration.type = parser._scalar_type(symbol.c_name, symbol.dtype, coord)
    decl = (parser._decl(symbol.c_name, dtype, coord)
            if definition and not first else symbol.object_declaration)
    init = None
    proof = None
    symbol.constexpr_object = constexpr
    required = constinit.claim(parser)
    symbol.constinit = symbol.constinit or required is not None
    dynamic = len(parser.dynamic_initializers)
    if definition:
        # [dcl.array]/3: an omitted bound is that of an earlier declaration.
        # Otherwise the initializer completes it.
        if is_class_type(dtype) and not trivial_special_members(dtype):
            from pcc.frontends.cpp.dynamic_initialization import define_object
            from pcc.frontends.cpp.inline_variables import constant_construction
            decl.init = constant_construction(parser, dtype, coord)
            if decl.init is None:
                decl.init = define_object(parser, symbol, dtype)
                if thread and len(parser.dynamic_initializers) != dynamic:
                    raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                                        "a thread_local class object that needs code at the start or end of a thread "
                                        "is not implemented", coord)
            symbol.initialization_complete = True
            parser.constinit = required if parser._peek().value == "," else None
            return defined(parser, symbol, decl, unqualified(dtype), first)
        init, completed, proof = define(parser, symbol.c_name, symbol.dtype if array_type(dtype) else dtype,
                                        has_initializer, constexpr, coord)
        constinit.require_constant(symbol, len(parser.dynamic_initializers) != dynamic, coord)
        if completed is not dtype:
            dtype = symbol.dtype = completed
            symbol.object_declaration.type = parser._scalar_type(symbol.c_name, dtype, coord)
            decl.type = parser._scalar_type(symbol.c_name, dtype, coord)
        if thread and len(parser.dynamic_initializers) != dynamic:
            raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                                "dynamic initialization of a thread_local object is not implemented", coord)
    # A `,` is left for the caller: the next declarator is its own declaration.
    if parser._peek().value != ",":
        parser._expect(";")
    else:
        parser.constinit = required
    if definition:
        decl.init = init
        decl.storage = _storage(symbol)
        symbol.initialization_complete = True
        parser.lowered.publish(symbol, init)
        if isinstance(dtype, ConstType) and proof is not None:
            symbol.constant_fact = proof
    elif first:
        decl.storage = ["extern", "thread_local"] if thread else ["extern"]
    return decl if first or definition else None


def defined(parser, symbol, decl, dtype, first=False):
    """The zero-initialized definition of an object that the unit constructs before main."""
    # A const object is not in read-only storage: its constructor writes it.
    decl.type = parser._scalar_type(symbol.c_name, dtype, symbol.coord)
    if first:
        symbol.object_declaration.type = decl.type
    if decl.init is None:
        decl.init = c_ast.InitList([], symbol.coord)
    decl.storage = _storage(symbol)
    return decl
