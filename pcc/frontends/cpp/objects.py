"""Namespace objects with checked identity, linkage and initialization.

Static initialization takes target-proven integral, enumeration and floating
values, zero, null pointers, addresses of functions, declared namespace objects
and static data members (also after a cast to another pointer type), and
ordinary string literals (a `const char*` initialized with the literal's static
array, [conv.array]). A class with trivial special members that holds such
scalars, or an array of either, takes explicit braces, which can complete its
bound. dynamic_initialization.py owns a value that is proven not to be constant,
and an object or array of any other class.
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
from pcc.frontends.cpp.class_arrays import static_construction
from pcc.frontends.cpp.classes import is_class_type, require_complete, trivial_special_members
from pcc.frontends.cpp import floating_constants
from pcc.frontends.cpp.constants import KNOWN, POINTER, converted_fact, not_constant
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.dynamic_initialization import Elements, NotStatic, initialize, not_static
from pcc.frontends.cpp.lowered_unit import full_expression, required_fact
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import (
    ArrayType, ConstType, ReferenceType, array_type, is_enum_type, member_pointer_type, pointer_type, unqualified,
    vector_type,
)
from pcc.frontends.cpp.vector_types import elements as vector_elements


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
        from pcc.frontends.cpp.member_pointers import constant_fields, designated
        try:
            return constant_fields(parser, expression, dtype, coord), designated(expression, dtype, coord)
        except CppDiagnostic as error:
            if error.code != "cpp.unsupported.dynamic-initialization":
                raise
            raise not_static(parser, expression, parser._convert(expression, dtype, coord), error.code, error.message, coord)
    if array_type(expression.dtype) and expression.symbol is not None:
        expression = parser._decay_array(expression)
    converted = parser._convert(expression, dtype, coord)
    if vector_type(dtype):
        # [basic.start.static]/3 leaves it open whether a constant is stored by code.
        raise NotStatic("cpp.unsupported.static-initialization-analysis",
                        "a vector with static storage requires a braced list here", coord, converted, True)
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
        from pcc.frontends.cpp.data_member_pointers import data_pointer, null
        return null(coord) if data_pointer(dtype) else None, None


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
    if vector_type(dtype) and _list_ahead(parser):
        from pcc.frontends.cpp.initializers import parse_initializer_list
        parser._accept("=")
        elements = Elements(static_element(parser))
        init = vector_elements(dtype, parse_initializer_list(parser), parser.types, elements.convert)
        if not elements.finish():
            return init, dtype, None
        initialize(parser, name, dtype, init, coord)
        return c_ast.InitList([c_ast.Constant("int", "0", coord)], coord), dtype, None
    init, proof = full_expression(parser, lambda: _scalar(parser, name, dtype, constexpr, coord))
    if init is not None:
        return init, dtype, proof
    # Its value is no constant for later initializers either.
    fact = not_constant(unqualified(dtype), "read of a dynamically initialized object", coord)
    return zero_initializer(parser, unqualified(dtype), coord), dtype, fact


def _list_ahead(parser):
    tokens, index = parser.cursor.tokens, parser.cursor.position
    return tokens[index + (tokens[index].value == "=")].value == "{"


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
    if member_pointer_type(dtype):
        from pcc.frontends.cpp.data_member_pointers import data_pointer, null
        return null(coord) if data_pointer(dtype) else c_ast.InitList([], coord)
    if vector_type(dtype):
        return c_ast.InitList([zero], coord)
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


def _define_storage(symbol, decl):
    """Give the C definition of this object its storage class."""
    decl.storage = (["static"] if symbol.internal_linkage else []) + (["thread_local"] if symbol.thread_local else [])
    if symbol.internal_linkage and symbol.object_declaration is not None:
        # In C an earlier `extern` declaration would have external linkage.
        symbol.object_declaration.storage = list(decl.storage)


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
            if not static_construction(dtype, coord):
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
        # [basic.def]: an extern declaration without an initializer does not
        # define an object. Bind its real class/cv/name identity without
        # allocating storage or requesting initialization/destruction. Neither
        # constructor accessibility, abstractness nor completeness constrains
        # this declaration ([basic.types]/5), and it completes no template
        # specialization. Dependent contexts retain their separate owners.
        if (parser.scope.kind != "namespace" or parser.parsing_template or parser.template_function is not None
                or parser.instantiating_template):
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
    if thread and definition:
        from pcc.frontends.cpp.thread_objects import define as define_thread_object
        gnu = parser.constinit is not None and parser.constinit.kind == constinit.GNU_THREAD
        return define_thread_object(parser, symbol, lambda: _namespace_object(
            parser, name, dtype, specifier, symbol, fresh, definition, constexpr, thread), gnu)
    return _namespace_object(parser, name, dtype, specifier, symbol, fresh, definition, constexpr, thread)


def _namespace_object(parser, name, dtype, specifier, symbol, fresh, definition, constexpr, thread):
    """The declaration of `symbol`, whose initializer or end is ahead."""
    coord = name.coord
    has_initializer = parser._peek().value in ("=", "{", "(")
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
        constructed = static_construction(dtype, coord)
        if not constructed:
            defines = lambda: define(parser, symbol.c_name, symbol.dtype if array_type(dtype) else dtype,
                                     has_initializer, constexpr, coord)
            found = _members_ahead(parser, dtype, defines) if has_initializer and not constexpr else defines()
        if constructed or found is None:
            decl.init = construct_static(parser, symbol, symbol.dtype if array_type(dtype) else dtype,
                                         strict=not constructed)
            symbol.initialization_complete = True
            parser.constinit = required if parser._peek().value == "," else None
            return defined(parser, symbol, decl, symbol.dtype, first)
        init, completed, proof = found
        constinit.require_constant(symbol, len(parser.dynamic_initializers) != dynamic, coord)
        if completed is not dtype:
            dtype = symbol.dtype = completed
            symbol.object_declaration.type = parser._scalar_type(symbol.c_name, dtype, coord)
            decl.type = parser._scalar_type(symbol.c_name, dtype, coord)
    # A `,` is left for the caller: the next declarator is its own declaration.
    if parser._peek().value != ",":
        parser._expect(";")
    else:
        parser.constinit = required
    if definition:
        decl.init = init
        _define_storage(symbol, decl)
        symbol.initialization_complete = True
        parser.lowered.publish(symbol, init)
        if isinstance(dtype, ConstType) and proof is not None:
            symbol.constant_fact = proof
    elif first:
        decl.storage = ["extern", "thread_local"] if thread else ["extern"]
    return decl if first or definition else None


def _members_ahead(parser, dtype, define):
    """What `define` makes of the initializer ahead, or None when that is no list of the members of an aggregate."""
    from pcc.frontends.cpp.arrays import element_type
    from pcc.frontends.cpp.constant_calls import returns_list_ahead
    if not is_class_type(element_type(dtype)):
        return define()
    tokens, position = parser.cursor.tokens, parser.cursor.position
    if not array_type(dtype) and tokens[position].value != "{" and tokens[position + 1].value != "{":
        index = position + 1
        while tokens[index].value not in (";", "(", ")", "{", "}", ",", "["):
            index += 1
        with parser.cursor.tentative():
            parser.cursor.position = position + 1
            listed = tokens[index].value == "{" or returns_list_ahead(parser)
        if tokens[position].value == "(" or not listed:
            return None
    halved, code = parser.cursor.halved, len(parser.dynamic_initializers)
    try:
        return define()
    except CppDiagnostic as error:
        if not error.code.startswith("cpp.unsupported."):
            raise
    parser.cursor.position, parser.cursor.halved = position, halved
    del parser.dynamic_initializers[code:]
    return None


def construct_static(parser, symbol, dtype, *, strict=False):
    """The C initializer of a class object or array, or None for one that code constructs before main.

    With `strict`, it has to be known whether the initializer is a constant expression.
    """
    from pcc.frontends.cpp.dynamic_initialization import define_object
    from pcc.frontends.cpp.inline_variables import constant_construction
    from pcc.frontends.cpp.list_objects import static_object
    listed, initializer = (False, None) if array_type(dtype) else static_object(parser, symbol, dtype)
    if listed:
        parser._end_init_declarator()
        return initializer
    initializer = None if array_type(dtype) else constant_construction(parser, dtype, symbol.coord)
    return define_object(parser, symbol, dtype, strict=strict) if initializer is None else initializer


def mutable(dtype):
    """The type of the storage, which the initialization writes also for a const object."""
    if array_type(dtype):
        return ArrayType(mutable(dtype.element), dtype.bound)
    return dtype if isinstance(dtype, ReferenceType) else unqualified(dtype)


def defined(parser, symbol, decl, dtype, first=False):
    """The definition of an object that the unit constructs before main, or zeros for it."""
    # A const object is not in read-only storage: its constructor writes it.
    decl.type = parser._scalar_type(symbol.c_name, mutable(dtype), symbol.coord)
    if first:
        symbol.object_declaration.type = decl.type
    if decl.init is None:
        decl.init = c_ast.InitList([], symbol.coord)
    _define_storage(symbol, decl)
    return decl
