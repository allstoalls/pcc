"""Static data members of classes.

N4659 [class.static.data], [basic.def]/2.3, [basic.link]/4, [basic.lookup.unqual]/13.
https://timsong-cpp.github.io/cppwp/n4659/class.static.data
A declaration in the class is not a definition: it declares one object with
static storage duration and the class's linkage, named `C::m` (Itanium
`_ZN1C1mE`), accessible under the member's access. Exactly one namespace-scope
definition `T C::m = init;` may follow; its initializer is looked up and
access-checked as if in a member function of C. Reads, writes and addresses
are those of an ordinary namespace object. The initializer reuses the
namespace-object owner (objects.py), also for a value that code stores before
main. A member of an explicit specialization of a class template is defined
like that of an ordinary class, without `template <>` ([temp.expl.spec]/5).

A member may be an array of scalar elements declared with its bound; the
definition may omit that major bound ([basic.link]/10) and initializes it
with explicit braces ([dcl.init.aggr]), omitted elements and a missing
initializer zero-filled. A member of class type can be incomplete where it is
declared; its definition requires trivial special members.

A `static constexpr` member ([dcl.constexpr]/9) is an inline variable. One of
arithmetic, enumeration or function pointer type is used by value only: its
definition is not emitted, so taking its address or binding a reference to it
stays an explicit gap. One of aggregate class type is an object that every unit
which uses it defines, and the linker keeps one copy of. It needs a target with
such definitions, and static constants as its elements. In a class with internal
linkage this object is `static` and needs no such target. C++17 still permits
the redundant namespace-scope declaration `constexpr T C::m;` ([depr.static_constexpr]).

A const member of integral or enumeration type can have its constant initializer in the class
([class.static.data]/3). That is no definition: reading it needs none, and any other use names the
object that the namespace-scope definition, which repeats no initializer, provides.

The members of a class with internal linkage are `static` objects of the unit.
One whose class has a constructor or a destructor is initialized before main
like a namespace object of that class (dynamic_initialization.py).

An `inline static` member has its definition in the class (inline_variables.py).

Explicit gaps: thread_local inline members, unions, and several
declarators in one declaration. A local class cannot have such members
([class.local]/4).
Original implementation; no upstream compiler source is copied.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.arrays import element_type
from pcc.frontends.cpp.class_arrays import static_construction
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp import constinit, floating_constants
from pcc.frontends.cpp.constants import KNOWN, converted_fact, unmodeled
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.function_pointers import pointer_to_function
from pcc.frontends.cpp.lowered_unit import required_fact
from pcc.frontends.cpp.members import mangle_member
from pcc.frontends.cpp.objects import define, static_initializer
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.templates import same_type
from pcc.frontends.cpp.types import ConstType, array_type, is_enum_type, qualify_const, unqualified


def _gap(message, coord):
    raise CppDiagnostic("cpp.unsupported.static-data-members", message, coord)


def _check_type(parser, dtype, coord, constexpr):
    if is_class_type(dtype):
        return  # [class.static.data]/2: it can be incomplete. A definition has its own rules.
    leaf = element_type(dtype)
    if not is_class_type(leaf):  # Neither has an array of them to be complete, nor to have a bound.
        parser._check_object_type(leaf if array_type(dtype) and dtype.bound is None else dtype, coord)


def parse_static_data_member(parser, name, dtype, storage, member_definition, owner, constexpr=None, inline=False,
                             thread=None):
    if member_definition is not None:
        return _declare(parser, name, dtype, storage, member_definition, constexpr, thread, inline)
    return _define(parser, name, dtype if constexpr is None else qualify_const(dtype), storage, owner, constexpr, inline,
                   thread)


def constant_value(parser, symbol, coord):
    """Read a constant member: [basic.def.odr]/3 needs no object for its value.

    The result keeps the member's lvalue identity. parser.constant_member_uses
    records the node, so a use of its address is found before C projection.
    """
    from pcc.frontends.cpp.parser import Expression
    if symbol.constant_node is not None:
        typename = c_ast.Typename(None, [], parser._scalar_type(None, unqualified(symbol.dtype), coord), coord)
        node = c_ast.Cast(typename, symbol.constant_node, coord)
        return used_by_value(parser, Expression(
            node, symbol.dtype, True, symbol, decltype_entity=symbol.dtype, discarded_known=True,
            constant_fact=unmodeled(symbol.dtype, "function address constant", coord)))
    fact = symbol.constant_fact
    if fact.status == floating_constants.FLOATING:
        typename = c_ast.Typename(None, [], parser._scalar_type(None, unqualified(symbol.dtype), coord), coord)
        node = c_ast.Cast(typename, floating_constants.node(fact.value, symbol.dtype, coord), coord)
    else:
        node = parser._enum_constant_projection(unqualified(symbol.dtype), fact.value, coord).node
    return used_by_value(parser, Expression(
        node, symbol.dtype, True, symbol, constant_fact=fact, decltype_entity=symbol.dtype, discarded_known=True))


def used_by_value(parser, expression):
    """Note an lvalue that has a value but no object, until its uses are known."""
    expression.by_value = True
    parser.constant_member_uses.append((expression.node, expression.symbol))
    return expression


def outer_value(parser, symbol, code, coord):
    """The value of a constant of an enclosing function, in a class there. Its object is out of reach."""
    expression = constant_value(parser, symbol, coord)
    expression.only_value = code
    return expression


def no_outer_object(expression, coord):
    raise CppDiagnostic(expression.only_value, "only the value of '" + expression.symbol.name
                        + "' can be used here, not its object in the enclosing function", coord)


def has_inline_definitions(parser):
    """Whether the target can emit one definition of an inline constant in
    several units. Without it, such a constant is used by value only."""
    from pcc.backend.definition_linkage import supports_external_odr_data_definitions
    return supports_external_odr_data_definitions(parser.types.target_triple)


def _constant_object(parser, symbol, declarations):
    """[dcl.constexpr]/1, [class.static.data]/3: a constexpr member is inline, so each unit can define it."""
    if getattr(symbol, "in_class_constant", False):
        return _constant_reference(parser, symbol, declarations)
    if not (getattr(symbol, "constexpr_member", False) or getattr(symbol, "constexpr_variable", False)) or (
            symbol.constant_node is not None) or (
            not has_inline_definitions(parser) or symbol.constant_fact.status == floating_constants.FLOATING):
        return False
    if symbol.object_declaration is None:
        declaration = parser._decl(symbol.c_name, symbol.dtype, symbol.coord)
        declaration.storage = ["static" if symbol.internal_linkage else "extern"]
        definition = parser._decl(symbol.c_name, symbol.dtype, symbol.coord,
                                  constant_value(parser, symbol, symbol.coord).node)
        if symbol.internal_linkage:
            definition.storage = ["static"]
        else:
            definition.definition_linkage = "external_odr_data"
        symbol.object_declaration = declaration
        declarations.append(declaration)
        parser.inline_constant_objects.append(definition)
    return True


def _constant_reference(parser, symbol, declarations):
    """[class.static.data]/3: the object of a constant with its initializer in the class has a definition elsewhere."""
    if symbol.internal_linkage and not symbol.defined:
        raise CppDiagnostic("cpp.undefined-object", "'" + symbol.name + "' has internal linkage, and this unit uses "
                            "its object without a definition", symbol.coord)
    if symbol.object_declaration is None:
        symbol.object_declaration = parser._decl(symbol.c_name, symbol.dtype, symbol.coord)
        symbol.object_declaration.storage = ["static" if symbol.internal_linkage else "extern"]
        declarations.append(symbol.object_declaration)
    return symbol.object_declaration is not None


def define_addressed_constants(parser, tree):
    """Give an object to each constant member whose address is used. Returns the declarations to put first."""
    values = {id(node): symbol for node, symbol in parser.constant_member_uses}
    declarations, pending = [], [tree] if values else []

    def object_of(node):
        if id(node) not in values:
            return node
        symbol = values[id(node)]
        if symbol is None:
            # A conditional expression between constants, cast to their type.
            chosen = node.expr
            return c_ast.UnaryOp("*", c_ast.TernaryOp(
                chosen.cond, c_ast.UnaryOp("&", object_of(chosen.iftrue), node.coord),
                c_ast.UnaryOp("&", object_of(chosen.iffalse), node.coord), node.coord), node.coord)
        if not _constant_object(parser, symbol, declarations):
            _gap("the address of this inline constant requires its definition", node.coord)
        return c_ast.ID(symbol.c_name, node.coord)

    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.UnaryOp) and node.op == "&":
            node.expr = object_of(node.expr)
        pending.extend(child for _, child in node.children())
    return declarations


def declare_placeholder(parser, definition):
    """`static constexpr auto m = value;` in a class, if it is ahead here."""
    from pcc.frontends.cpp.deduced_results import ahead as function_ahead
    from pcc.frontends.cpp.placeholder_types import ahead, deduced_type
    with parser.cursor.tentative():
        first = parser._peek()
        specifiers = []
        while parser._peek().value in ("static", "constexpr", "inline"):
            specifiers.append(parser.cursor.take().value)
        found = ahead(parser) and not function_ahead(parser)
    if not found:
        return False
    if sorted(specifiers) not in (["constexpr", "static"], ["constexpr", "inline", "static"]):
        _gap("a data member of placeholder type must be static and constexpr here", first.coord)
    storage = None
    for _ in specifiers:
        specifier = parser.cursor.take()
        storage = specifier if specifier.value == "static" else storage
    dtype = deduced_type(parser)
    _declare(parser, parser._identifier(), dtype, storage, definition, first)
    return True


def _declare_constant(parser, name, dtype, definition):
    """`static constexpr T m = value;` ([class.static.data]/3, [dcl.constexpr]/9)."""
    coord = name.coord
    dtype = qualify_const(dtype)
    if pointer_to_function(dtype):
        if parser._peek().value not in ("=", "{"):
            _gap("a constexpr static data member requires an equals or braced initializer here", parser._peek().coord)
        return dtype, None, static_initializer(parser, dtype, coord)[0]
    floating = floating_constants.width(dtype, parser.types) is not None
    if not floating and not parser.types.integral(unqualified(dtype)) and not is_enum_type(dtype):
        _gap("constexpr static data members are implemented for arithmetic, enumeration, function pointer and "
             "aggregate class types only", coord)
    equals = parser._accept("=")
    if parser._peek().value == "{":
        from pcc.frontends.cpp.braced_lists import scalar_element
        expression = scalar_element(parser, dtype, copied=equals is not None)
    elif equals is None:
        _gap("a constexpr static data member requires an equals or braced initializer here", parser._peek().coord)
    else:
        from pcc.frontends.cpp.conversion_functions import converted
        expression = converted(parser, parser._expression(), unqualified(dtype), coord)
    parser._require_value(expression)
    parser._convert(expression, dtype, coord)
    proof = converted_fact(required_fact(parser, expression), unqualified(dtype), parser.types, coord)
    if proof.status != (floating_constants.FLOATING if floating else KNOWN):
        _gap("this initializer has no modeled constant value", coord)
    return dtype, proof, None


def _declare_object(parser, name, dtype, definition, internal):
    """The constant initializer of `static constexpr T m` and its type. require_object() emits the definition."""
    from pcc.frontends.cpp.block_constexpr import constant_array
    from pcc.frontends.cpp.inline_variables import constant_object
    coord = name.coord
    if is_class_type(dtype):
        require_complete(dtype, coord)
    if not internal and not has_inline_definitions(parser):
        _gap("an inline constant of class type requires a target with coalesced data definitions", coord)
    if parser._peek().value == "(":  # [class.mem]: a brace-or-equal-initializer
        raise CppDiagnostic("cpp.invalid-member-initializer", "a member initializer cannot be in parentheses", coord)
    c_name = mangle_member(definition.dtype, name.value, ())[:-1]
    symbol = Symbol(name.value, "value", coord, dtype=dtype, c_name=c_name)
    initializer = constant_array(parser, symbol) if array_type(dtype) else constant_object(parser, symbol, dtype)
    return initializer, symbol.dtype


def require_object(parser, symbol, coord):
    """Emit the definition of an inline constant object, or of a class template's static member, for its first use."""
    if not parser.unevaluated_depth and symbol.template_definition is not None:
        symbol.template_definition()
    elif not parser.unevaluated_depth and not symbol.defined:
        symbol.used_before_definition = True
    if symbol.inline_object is None or parser.unevaluated_depth:
        return
    init, symbol.inline_object = symbol.inline_object, None
    parser.lowered.publish(symbol, init)
    emit_object(parser, symbol, init, symbol.dtype, coord)


def emit_object(parser, symbol, init, dtype, coord):
    """Declare and define the storage of an inline variable, which has the type `dtype`."""
    if not symbol.internal_linkage and not has_inline_definitions(parser):
        _gap("an inline variable requires a target with coalesced data definitions", coord)
    declaration = parser._decl(symbol.c_name, dtype, coord)
    declaration.storage = ["static" if symbol.internal_linkage else "extern"]
    parser.class_template_declarations.append(declaration)
    definition = parser._decl(symbol.c_name, dtype, coord, init)
    if symbol.internal_linkage:
        definition.storage = ["static"]
    else:
        definition.definition_linkage = "external_odr_data"
    parser.inline_constant_objects.append(definition)
    parser.retained_class_records = True


def object_expression(parser, symbol, coord):
    """The lvalue of a static data member that is an object."""
    from pcc.frontends.cpp.parser import Expression
    require_object(parser, symbol, coord)
    fact = parser._symbol_constant_fact(symbol, coord)
    return Expression(c_ast.ID(symbol.c_name, coord), symbol.dtype, True, symbol, constant_fact=fact,
                      discarded_known=is_class_type(symbol.dtype) or unqualified(symbol.dtype) == "nullptr",
                      discarded_fact=fact, decltype_entity=symbol.dtype)


def _is_constant(parser, dtype):
    return isinstance(dtype, ConstType) and (parser.types.integral(unqualified(dtype)) or is_enum_type(dtype))


def _declare(parser, name, dtype, storage, definition, constexpr, thread=None, inline=False):
    coord = name.coord
    if thread is not None and storage is None:
        raise CppDiagnostic("cpp.invalid-member-storage", "a thread_local data member must be static", thread.coord)
    if storage is None or storage.value != "static":
        raise CppDiagnostic("cpp.invalid-member-storage", "a data member cannot be declared extern",
                            storage.coord if storage is not None else coord)
    owner = definition.dtype
    internal = getattr(owner, "internal_linkage", False)
    inline = inline and constexpr is None
    required = not inline and constinit.claim(parser) is not None
    if getattr(parser, "class_template_instance", None) is not None or parser.parsing_template:
        _gap("static data members of class templates require per-specialization definitions", coord)
    if thread is not None and constexpr is not None:
        _gap("a constexpr thread_local data member is not implemented", thread.coord)
    _check_type(parser, dtype, coord, constexpr is not None)
    proof = node = inline_object = None
    in_class = False
    if constexpr is not None and (is_class_type(dtype) or array_type(dtype)):
        dtype = qualify_const(dtype)
        inline_object, dtype = _declare_object(parser, name, dtype, definition, internal)
    elif constexpr is not None:
        dtype, proof, node = _declare_constant(parser, name, dtype, definition)
    elif inline:
        if thread is not None:
            _gap("an inline thread_local data member is not implemented", thread.coord)
        if parser._peek().value == "(":  # [class.mem]: a brace-or-equal-initializer
            raise CppDiagnostic("cpp.invalid-member-initializer", "a member initializer cannot be in parentheses", coord)
    elif parser._peek().value in ("=", "{"):
        in_class = _is_constant(parser, dtype) and thread is None
        if not in_class:
            raise CppDiagnostic("cpp.invalid-member-initializer",
                                "only a const member of integral or enumeration type can have its initializer in the "
                                "class without constexpr or inline", parser._peek().coord)
        dtype, proof, node = _declare_constant(parser, name, dtype, definition)
    if not inline:
        _end(parser)
    if name.value in definition.scope.names or name.value == owner.name:
        raise CppDiagnostic("cpp.redeclaration", "static data member conflicts with a member", coord)
    symbol = Symbol(name.value, "value", coord, dtype=dtype)
    symbol.c_name = mangle_member(owner, name.value, ())[:-1]  # `_ZN..E`, no parameter list
    symbol.class_owner = owner
    symbol.access = definition.access
    symbol.static_data_member = True
    symbol.defined, symbol.constinit = False, required
    symbol.internal_linkage = internal
    definition.scope.declare(symbol)
    symbol.inline_object, symbol.constant_node = inline_object, node
    symbol.object_declaration = None
    symbol.in_class_constant = in_class
    symbol.thread_local = thread is not None
    if inline:
        symbol.defined = True
        return _initialize_inline(parser, symbol, definition)
    if constexpr is not None or in_class:
        symbol.constexpr_member = not in_class
        symbol.value_only_constant = inline_object is None
        symbol.constant_fact = proof
        symbol.initialization_complete = True
        return None
    # A member with internal linkage becomes static with its definition. A use without one stays undefined.
    declaration = parser._decl(symbol.c_name, dtype, coord)
    declaration.storage = ["extern"] if thread is None else ["extern", "thread_local"]
    symbol.object_declaration = declaration
    parser.namespace_objects.append(symbol)
    return declaration


def _end(parser):
    _single(parser)
    parser._expect(";")


def _single(parser):
    if parser._peek().value == ",":
        raise CppDiagnostic("cpp.unsupported.init-declarator-list",
                            "multiple object declarators require separate point-of-declaration processing",
                            parser._peek().coord)


def _initialize_inline(parser, symbol, definition):
    """The initializer of `inline static T m` is a definition, which an instantiation postpones to a use of `m`."""
    from pcc.frontends.cpp.default_member_initializers import collect
    from pcc.frontends.cpp.inline_variables import initialize
    from pcc.frontends.cpp.retained_class_templates import enter, leave
    instantiation = getattr(definition.dtype, "instantiation", None)

    def read():
        previous, parser.scope = parser.scope, Scope(definition.scope)
        try:
            initialize(parser, symbol, symbol.coord, ("=", "{"))
        finally:
            parser.scope = previous
        _single(parser)

    if instantiation is None or instantiation.pattern.full_specialization:
        return read()
    tokens, horizon = [*collect(parser), parser._peek()], parser.scope.global_scope().definition_horizon
    _end(parser)

    def instantiate():
        symbol.template_definition = None
        saved = enter(parser, tokens, definition.scope, instantiation.scope, horizon)
        try:
            read()
        finally:
            leave(parser, saved)

    symbol.template_definition = instantiate


def _redeclare_constant(parser, symbol, storage, coord):
    """`constexpr T C::m;` ([depr.static_constexpr]): its inline definition is in the class."""
    if storage is not None:
        raise CppDiagnostic("cpp.invalid-member-storage",
                            "a static data member definition cannot repeat a storage class", storage.coord)
    if parser._peek().value in ("=", "{"):
        raise CppDiagnostic("cpp.redefinition", "a constexpr static data member has its initializer in the class",
                            coord)
    parser._expect(";")


def _define(parser, name, dtype, storage, owner, constexpr, inline=False, thread=None):
    coord = name.coord
    if storage is not None:
        raise CppDiagnostic("cpp.invalid-member-storage",
                            "a static data member definition cannot repeat a storage class", storage.coord)
    symbol = owner.scope.names.get(name.value)
    if is_class_type(dtype) and constexpr is None:
        require_complete(dtype, coord)
    if symbol is None or not getattr(symbol, "static_data_member", False):
        raise CppDiagnostic("cpp.no-matching-member",
                            "definition does not match a declared static data member", coord)
    if (array_type(dtype) and dtype.bound is None and array_type(symbol.dtype)
            and same_type(symbol.dtype.element, dtype.element)):
        # [basic.link]/10: the definition may omit the declared major bound.
        dtype = symbol.dtype
    elif array_type(dtype) and array_type(symbol.dtype) and symbol.dtype.bound is None and same_type(
            symbol.dtype.element, dtype.element):
        symbol.dtype = dtype  # [class.static.data]/2: the definition completes it.
    if not same_type(unqualified(symbol.dtype), unqualified(dtype)) or not same_type(symbol.dtype, dtype):
        raise CppDiagnostic("cpp.conflicting-object-type",
                            "static data member definition has a different type", coord)
    instantiation = getattr(owner.dtype, "instantiation", None)
    if getattr(symbol, "template_static_constant", False) or (
            constexpr is not None and getattr(owner.dtype, "template_origin", None) is not None
            and (instantiation is None or not instantiation.pattern.full_specialization)):
        # A lazily instantiated inline definition already belongs to the
        # primary template. A plain qualified definition cannot replace it.
        raise CppDiagnostic("cpp.unsupported.class-template-static-constant",
                            "specializing a template member requires an explicit specialization", coord)
    if getattr(symbol, "constexpr_member", False):
        return _redeclare_constant(parser, symbol, storage, coord)
    if symbol.thread_local != (thread is not None):
        raise CppDiagnostic("cpp.conflicting-object-type",
                            "declarations of a static data member must agree on thread_local", coord)
    if getattr(symbol, "in_class_constant", False) and parser._peek().value in ("=", "{", "("):
        raise CppDiagnostic("cpp.redefinition", "this static data member has its initializer in the class", coord)
    if symbol.defined:
        raise CppDiagnostic("cpp.redefinition", "static data member has more than one definition", coord)
    symbol.constinit = constinit.claim(parser) is not None or symbol.constinit
    # [basic.lookup.unqual]/13: names after the declarator are looked up, and
    # access-checked, as in a member function of the class.
    previous, dynamic = parser.scope, len(parser.dynamic_initializers)
    parser.scope = Scope(owner.scope)
    try:
        if getattr(symbol, "in_class_constant", False) and constexpr is None:
            init, proof = constant_value(parser, symbol, coord).node, symbol.constant_fact
        elif constexpr is not None:
            from pcc.frontends.cpp.inline_variables import define_member
            return define_member(parser, symbol, dtype, inline, coord)
        elif inline:
            return _define_inline(parser, symbol, dtype, thread, coord)
        elif static_construction(dtype, coord):
            return _construct(parser, symbol, dtype, coord)
        else:
            starts = ("=", "{") if array_type(dtype) or is_class_type(dtype) else ("=", "{", "(")
            init, dtype, proof = define(parser, symbol.c_name, dtype, parser._peek().value in starts, False, coord)
            constinit.require_constant(symbol, len(parser.dynamic_initializers) != dynamic, coord)
    finally:
        parser.scope = previous
    _end(parser)
    if thread is not None and len(parser.dynamic_initializers) != dynamic:
        raise CppDiagnostic("cpp.unsupported.dynamic-initialization",
                            "dynamic initialization of a thread_local object is not implemented", coord)
    symbol.defined, symbol.dtype = True, dtype
    symbol.initialization_complete = True
    if proof is not None and dtype != unqualified(dtype):
        symbol.constant_fact = proof
    definition = parser._decl(symbol.c_name, dtype, coord)
    definition.init = init
    definition.storage = [] if thread is None else ["thread_local"]
    if symbol.internal_linkage:
        definition.storage = ["static", *definition.storage]
        if symbol.object_declaration is not None:  # Its type can lack the bound that the definition gives.
            symbol.object_declaration.type = parser._decl(symbol.c_name, dtype, coord).type
            symbol.object_declaration.storage = list(definition.storage)
    return definition


def _define_inline(parser, symbol, dtype, thread, coord):
    """`inline T C::m = ...;`: each unit that has it can define the object."""
    from pcc.frontends.cpp.inline_variables import initialize
    from pcc.frontends.cpp.objects import mutable
    if thread is not None:
        _gap("an inline thread_local data member is not implemented", thread.coord)
    declaration, symbol.dtype, symbol.defined = symbol.object_declaration, dtype, True
    initialize(parser, symbol, coord, ("=", "{", "("))
    _single(parser)
    if symbol.inline_object is None:  # Code writes the object, also a const one.
        declaration.type = parser._scalar_type(symbol.c_name, mutable(symbol.dtype), coord)
    else:
        declaration.type = parser._scalar_type(symbol.c_name, symbol.dtype, coord)
        require_object(parser, symbol, coord)
    if symbol.internal_linkage:
        declaration.storage = ["static"]
    return None


def _construct(parser, symbol, dtype, coord):
    """The definition of a member whose class has constructors or a destructor, as at namespace scope."""
    from pcc.frontends.cpp.objects import construct_static, defined, mutable
    if symbol.thread_local:
        raise CppDiagnostic("cpp.unsupported.static-class-lifetime",
                            "a thread_local member of a class with special members is not implemented", coord)
    symbol.defined = True
    definition = parser._decl(symbol.c_name, dtype, coord)
    definition.init = construct_static(parser, symbol, dtype)
    symbol.initialization_complete = True
    if symbol.internal_linkage:
        symbol.object_declaration.storage = ["static"]
    symbol.object_declaration.type = parser._scalar_type(symbol.c_name, mutable(symbol.dtype), coord)
    return defined(parser, symbol, definition, symbol.dtype)


def object_member_access(parser, expression, operator, symbol, member):
    """`x.m` / `p->m` naming a static data member ([expr.ref]/4.1).

    The object expression is still evaluated (discarded); the result is the
    static object itself, an lvalue: `*(base, &C::m)`.
    """
    if operator == ".":
        if not expression.lvalue:
            raise CppDiagnostic("cpp.unsupported.class-temporaries",
                                "class temporary materialization is not implemented", member.coord)
        if not expression.discarded_known:
            raise CppDiagnostic("cpp.unsupported.discarded-class-expression",
                                "class glvalue discarded evaluation is not modeled", member.coord)
        discarded = expression.discarded_node
    else:
        discarded = expression.node
    from pcc.frontends.cpp.parser import Expression
    if getattr(symbol, "template_static_constant", False):
        from pcc.frontends.cpp.class_template_static_constants import materialize
        materialize(parser, symbol, member.coord)
    if getattr(symbol, "value_only_constant", False):
        value = constant_value(parser, symbol, member.coord)
        if discarded is not None:
            value.node = c_ast.ExprList([discarded, value.node], member.coord)
            value.lvalue = False
            value.constant_fact = unmodeled(value.dtype, "evaluated object expression", member.coord)
        return value
    require_object(parser, symbol, member.coord)
    node = c_ast.ID(symbol.c_name, member.coord)
    if discarded is not None:
        address = c_ast.UnaryOp("&", node, member.coord)
        node = c_ast.UnaryOp("*", c_ast.ExprList([discarded, address], member.coord), member.coord)
    return Expression(node, symbol.dtype, True, symbol, decltype_entity=symbol.dtype)
