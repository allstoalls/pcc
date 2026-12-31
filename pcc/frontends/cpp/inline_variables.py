"""Inline variables, and constexpr objects that are not scalars, at namespace scope.

N4659 [dcl.inline]/6, [basic.def.odr]/6, [dcl.constexpr]/9. Each unit that
uses an inline variable with external linkage has a definition of it, and the
linker keeps one. A constant scalar has an object only where its address is
needed (static_data_members.py). Any other variable gets its declaration and
its definition with the first use, and none without one.

A class object needs a constant initializer: the braced list of an aggregate,
the value-initialization of a class with a trivial default constructor, or a
constexpr constructor that constant_objects.py can run. So does an array of
such objects.

An inline variable without constexpr is initialized like any other object of
static storage duration. Each unit that has code for it runs that code before
main, and the guard variable of the Itanium C++ ABI 3.3.3, which the units share
like the object, lets the first of them initialize it. An `inline static` data
member is such a variable. One of a class template is instantiated with its
first use ([temp.inst]/3). A thread_local inline variable stays diagnosed.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import constinit, floating_constants
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.constants import KNOWN, POINTER, converted_fact
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.static_data_members import has_inline_definitions
from pcc.frontends.cpp.types import (
    array_type, const_qualified, member_pointer_type, pointer_type, qualify_const, unqualified,
)


def _gap(message, coord):
    raise CppDiagnostic("cpp.unsupported.inline-variables", message, coord)


def owns(parser, dtype, storage, inline, constexpr):
    """Whether this module defines the variable; objects.py defines the others."""
    if constexpr and (is_class_type(dtype) or array_type(dtype) or pointer_type(dtype) or member_pointer_type(dtype)):
        return True
    return inline and not (storage is not None and storage.value == "static" or parser.scope.internal_linkage)


def define_variable(parser, name, dtype, storage, implicit_extern=False, *, inline, constexpr):
    """Declare `name` from the initializer ahead, up to the end of the declaration or a comma.

    `extern "C" inline T x;` implies extern ([dcl.link]/7), `extern "C" { inline T x; }` does not.
    """
    coord = name.coord
    specifier = storage.value if storage is not None else "extern" if implicit_extern else None
    if specifier == "extern" and not inline:
        _gap("a constexpr class object, array or pointer with external linkage is not implemented", coord)
    if specifier == "extern" and parser._peek().value in (";", ","):
        _gap("a declaration of an inline variable that does not define it is not implemented", coord)
    if constexpr:
        dtype = qualify_const(dtype)
    fresh = Symbol(name.value, "value", coord, dtype=dtype)
    fresh.requested_language_linkage, fresh.inline_variable = parser.language_linkage, inline
    symbol = parser.scope.declare_namespace_object(fresh, True, specifier)
    if symbol is not fresh:
        _gap("an inline or constexpr definition of a variable declared before is not implemented", coord)
    symbol.object_declaration, symbol.constant_node = None, None
    if not constexpr:
        return initialize(parser, symbol, coord, ("=", "{", "("))
    constinit.claim(parser)  # Such a variable always has a constant initializer.
    initializer, proof = _initializer(parser, symbol, dtype, coord)
    symbol.initialization_complete = symbol.constexpr_object = True
    if proof is not None:
        symbol.constexpr_variable = symbol.value_only_constant = True
        symbol.constant_fact = proof
    else:
        symbol.inline_object = initializer
    if parser._peek().value != ",":
        parser._expect(";")


def _initializer(parser, symbol, dtype, coord):
    from pcc.frontends.cpp.block_constexpr import constant_array
    if is_class_type(dtype) or array_type(dtype):
        return (constant_array(parser, symbol) if array_type(dtype) else constant_object(parser, symbol, dtype)), None
    return _scalar(parser, symbol, dtype, coord)


def pointer_object(parser, symbol, dtype, coord):
    """The C initializer of the constant pointer `symbol`, whose initializer is ahead."""
    return _scalar(parser, symbol, dtype, coord)[0]


def _scalar(parser, symbol, dtype, coord):
    from pcc.frontends.cpp.objects import define
    dynamic = len(parser.dynamic_initializers)
    if parser._peek().value not in ("=", "{", "("):
        raise CppDiagnostic("cpp.invalid-constexpr-object", "a constexpr object requires an initializer", coord)
    parser._check_object_type(dtype, coord)
    initializer, symbol.dtype, proof = define(parser, symbol.c_name, dtype, True, True, coord)
    if len(parser.dynamic_initializers) != dynamic:
        _gap("a constexpr variable whose initializer is not a constant is not implemented", coord)
    if proof is not None and proof.status == POINTER:
        symbol.evaluated_value = proof  # The object keeps its initializer; a constant expression reads this.
    return initializer, None if proof is not None and proof.status not in (KNOWN, floating_constants.FLOATING) else proof


def initialize(parser, symbol, coord, starts):
    """Give the inline variable `symbol`, which is not constexpr, the initializer that one of `starts` begins.

    The end of the declaration is read, or a comma is ahead.
    """
    from pcc.frontends.cpp.class_arrays import static_construction
    from pcc.frontends.cpp.classes import require_complete
    from pcc.frontends.cpp.objects import check_static_array, construct_static, define
    dtype, proof, before = symbol.dtype, None, len(parser.dynamic_initializers)
    symbol.constinit = constinit.claim(parser) is not None or symbol.constinit
    has_initializer = parser._peek().value in starts
    if is_class_type(dtype):
        require_complete(dtype, coord)
    constructed = static_construction(dtype, coord)
    if constructed:
        initializer = construct_static(parser, symbol, dtype)
    else:
        if array_type(dtype):
            check_static_array(parser, dtype, has_initializer, coord)
        elif not is_class_type(dtype):
            parser._check_object_type(dtype, coord)
        initializer, symbol.dtype, proof = define(parser, symbol.c_name, dtype, has_initializer, False, coord)
    if parser._peek().value != "," and not (constructed and _last(parser).value == ";"):
        parser._expect(";")
    statements = parser.dynamic_initializers[before:]
    del parser.dynamic_initializers[before:]
    constinit.require_constant(symbol, bool(statements), coord)
    symbol.initialization_complete = True
    if proof is not None and proof.status in (KNOWN, floating_constants.FLOATING) and const_qualified(symbol.dtype):
        symbol.constant_fact = proof
    if statements:
        _initialize_once(parser, symbol, initializer, statements, coord)
    else:
        symbol.inline_object = c_ast.InitList([], coord) if initializer is None else initializer


def _last(parser):
    return parser.cursor.tokens[parser.cursor.position - 1]


def _initialize_once(parser, symbol, initializer, statements, coord):
    """Define an object that code initializes before main, in the first unit that gets there."""
    from pcc.frontends.cpp.local_static_objects import shared_once
    from pcc.frontends.cpp.objects import mutable
    from pcc.frontends.cpp.static_data_members import emit_object
    emit_object(parser, symbol, c_ast.InitList([], coord) if initializer is None else initializer,
                mutable(symbol.dtype), coord)
    parser.dynamic_initializers += (
        statements if symbol.internal_linkage else [shared_once(parser, symbol, statements, coord)])


def define_member(parser, symbol, dtype, inline, coord):
    """`[inline] constexpr T C::m = ...;` for a member that the class declares const, without an initializer."""
    if not is_class_type(dtype):
        _gap("a constexpr definition of a member that the class declares without constexpr is implemented for "
             "class types only", coord)
    initializer = constant_object(parser, symbol, dtype, coord)
    parser._expect(";")
    symbol.defined = symbol.initialization_complete = True
    definition = parser._decl(symbol.c_name, symbol.dtype, coord, initializer)
    if not inline:
        return definition
    if not has_inline_definitions(parser):
        _gap("an inline variable requires a target with coalesced data definitions", coord)
    # Functions defined before it can name it, so its uses are known at the end of the unit.
    definition.definition_linkage = "external_odr_data"
    parser.inline_constant_objects.append(definition)
    return None


def constant_object(parser, symbol, dtype, coord=None):
    """The C initializer of the constant class object `symbol`, whose initializer is ahead.

    The members come from constant facts where these describe them, and from
    an evaluation of the constructor otherwise.
    """
    from pcc.frontends.cpp.constant_objects import evaluated
    from pcc.frontends.cpp.list_objects import static_object
    coord = symbol.coord if coord is None else coord
    listed, initializer = static_object(parser, symbol, dtype, constant=True)
    if listed:
        return initializer
    cursor = parser.cursor
    start, halved = cursor.position, cursor.halved
    uninitialized = parser._peek().value not in ("=", "{", "(")
    try:
        return _modeled_object(parser, dtype, coord)
    except CppDiagnostic as error:
        if not _evaluable(dtype):
            raise
        first = error
    cursor.position, cursor.halved = start, halved
    try:
        return evaluated(parser, symbol, dtype, complete=True)
    except CppDiagnostic as error:
        if _gap_in(first) and _gap_in(error):
            raise CppDiagnostic(first.code, first.message + " (" + error.message + ")", first.coord)
        constructed = uninitialized and unqualified(dtype).definition.constructors.overloads
        raise error if _gap_in(first) or constructed else first


def _gap_in(error):
    return error.code.startswith("cpp.unsupported.")


def _evaluable(dtype):
    """[basic.types]/10: a literal type has a trivial destructor."""
    definition = unqualified(dtype).definition
    return definition is not None and not definition.calls_destructor()


def _modeled_object(parser, dtype, coord):
    from pcc.frontends.cpp.classes import require_complete, trivial_special_members
    from pcc.frontends.cpp.initializers import lower_aggregate_initializer, parse_initializer_list
    from pcc.frontends.cpp.objects import braced_clauses, static_element
    owner = unqualified(dtype)
    require_complete(dtype, coord)
    if owner.is_union or owner.definition.calls_destructor():
        _gap("a constant object of this class type is not implemented", coord)
    token = parser._peek()
    if token.value not in ("=", "{", "("):
        raise CppDiagnostic("cpp.invalid-constexpr-object", "a constexpr object requires an initializer", coord)
    if owner.definition.aggregate and trivial_special_members(owner) and token.value != "(":
        clauses = braced_clauses(parser, owner, coord)
        return lower_aggregate_initializer(dtype, clauses, parser.types, static_element(parser), scope=parser.scope)
    copied = parser._accept("=") is not None
    if copied and parser._peek().value != "{":
        from pcc.frontends.cpp.constructors import parse_constructor_argument
        from pcc.frontends.cpp.retained_templates import _named_type
        named = _named_type(parser, parser.cursor.position)
        if named is None or named.kind not in ("type", "class-template"):
            # [dcl.init]/17.6.3: a converting constructor takes the value.
            return _constructed(parser, dtype, [parse_constructor_argument(parser)], coord, listed=False, copied=True)
        if unqualified(parser._type(check_lowering=False)) is not owner:
            _gap("a constant object of class type requires an initializer of the same type", coord)
        copied = False
    if parser._peek().value == "{":
        arguments = [_element(parser, item) for item in parse_initializer_list(parser).clauses]
        return _constructed(parser, dtype, arguments, coord, listed=True, copied=copied)
    parser._expect("(")
    return _constructed(parser, dtype, parser._call_arguments(), coord, listed=False, copied=copied)


def constant_construction(parser, dtype, coord):
    """The constant initializer ahead for an object that code can modify, or None.

    [basic.start.static]/2: such an object has its value before any code runs.
    None leaves the initializer to dynamic_initialization.py, which reports the
    errors in it and the constexpr constructors that have no modeled values.
    """
    definition = unqualified(dtype).definition
    if definition.calls_destructor() or not any(
            getattr(constructor, "constexpr", False) for constructor in definition.constructors.overloads):
        return None
    cursor = parser.cursor
    start, halved = cursor.position, cursor.halved
    try:
        if parser._peek().value in (";", ","):
            return _constructed(parser, dtype, [], coord, listed=False, copied=False)
        initializer = _modeled_object(parser, dtype, coord)
        if parser._peek().value in (";", ","):
            return initializer
    except CppDiagnostic:
        pass
    cursor.position, cursor.halved = start, halved
    return None


def _element(parser, item):
    from pcc.frontends.cpp.parser import Expression
    if not isinstance(item, Expression):
        _gap("a nested list in the initializer of this constant object is not implemented", item.coord)
    return parser._decay_array(item)


def _constructed(parser, dtype, arguments, coord, *, listed, copied):
    """The members that a constexpr constructor gives a constant object, [expr.const]/2."""
    from pcc.frontends.cpp.default_arguments import expand
    from pcc.frontends.cpp.default_constructors import require_usable
    from pcc.frontends.cpp.initializers import check_list_conversion
    from pcc.frontends.cpp.objects import static_value
    from pcc.frontends.cpp.sema import resolve_overload
    definition = unqualified(dtype).definition
    selected = resolve_overload(definition.constructors, [argument.dtype for argument in arguments], parser.types,
                                coord, [argument.null_pointer for argument in arguments],
                                [argument.lvalue or argument.assignment_result for argument in arguments])
    parser.scope.check_member_access(selected, coord)
    require_usable(selected, coord, object_type=unqualified(dtype))
    if copied and selected.constructor_explicit:
        raise CppDiagnostic("cpp.explicit-constructor", "copy initialization cannot use an explicit constructor", coord)
    if not arguments and getattr(selected, "constructor_trivial", False):
        return c_ast.InitList([], coord)  # [dcl.init]/8: zero-initialized.
    retained = getattr(selected, "class_template_instance", None)
    if selected.constexpr and hasattr(retained, "bind"):
        retained.bind(parser)  # [temp.inst]/7: constant evaluation needs the definition.
    bindings = getattr(selected, "constexpr_member_initializers", None)
    if not selected.constexpr or bindings is None or len(bindings) != len(definition.members):
        _gap("a constant object needs a constexpr constructor whose member values are modeled", coord)
    if listed:
        for argument, parameter in zip(arguments, selected.parameters):
            check_list_conversion(argument, parameter, parser.types, coord)
    # Every argument is evaluated, including one that no member uses.
    values = [static_value(parser, argument, parameter, coord)[1]
              for argument, parameter in zip(expand(parser, selected, arguments, coord), selected.parameters)]
    members = []
    for member, (index, fact) in zip(definition.members, bindings):
        if index is not None:
            fact = converted_fact(values[index], member.dtype, parser.types, member.coord)
        if fact is None or fact.status != KNOWN:
            _gap("a member of this constant object has no modeled value", member.coord)
        members.append(parser._enum_constant_expression(member.dtype, fact.value, coord).node)
    return c_ast.InitList(members, coord)
