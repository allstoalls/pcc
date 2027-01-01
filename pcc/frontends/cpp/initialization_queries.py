"""Whether an initialization, an assignment or a destruction is well-formed.

N4659 [meta.unary.prop], [meta.rel]. `__is_constructible(T, A...)` asks about
`T t(declval<A>()...);`, `__is_assignable(T, U)` about `declval<T>() = declval<U>()`
and `__is_convertible(F, T)` about returning a `declval<F>()` as T. The answer comes from the
overload resolution and the conversion rules of the calls themselves
(sema.py, references.py, implicit_members.py). Access is checked from outside
every class. Each question also has a form that asks whether no function that
can throw is called, and one that asks whether only trivial functions are.

No code is made. A form that the rules do not decide keeps their diagnostic; it
never counts as false.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import element_class, is_class_type, require_complete
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol, resolve_overload
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, array_type, const_qualified, function_type, unqualified,
    volatile_qualified,
)

# The operation is ill-formed. Every other diagnostic leaves the question open.
_ILL_FORMED = ("cpp.no-viable-overload", "cpp.ambiguous-overload", "cpp.use-of-deleted-function",
               "cpp.deleted-function", "cpp.member-access")


def _unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.initialization-query", message, coord)


class Operation:
    """A well-formed operation."""

    def __init__(self, nonthrowing=True, trivial=True):
        self.nonthrowing, self.trivial = nonthrowing, trivial

    def then(self, other):
        """Both operations, or None if the other one is ill-formed."""
        return other and Operation(self.nonthrowing and other.nonthrowing, self.trivial and other.trivial)


def _value(parser, dtype, coord):
    """`declval<dtype>()`, or None for void."""
    from pcc.frontends.cpp.parser import Expression
    if unqualified(dtype) == "void":
        return None
    referent = dtype.referent if isinstance(dtype, ReferenceType) else dtype
    lvalue = isinstance(dtype, ReferenceType) and not dtype.rvalue or function_type(referent)
    expression = Expression(c_ast.ID("declval", coord), referent, lvalue)
    if array_type(referent):
        decayed = Expression(expression.node, PointerType(referent.element))
        decayed.array_object = expression
        return decayed
    return parser._decay_array(expression)


def _usable(symbol):
    return symbol.access == "public" and not (
        getattr(symbol, "deleted", False) or getattr(symbol, "constructor_deleted", False)
        or getattr(symbol, "destructor_deleted", False))


def _selected(parser, group, arguments, coord, user_conversions=True):
    """The usable function that overload resolution selects, or None."""
    from pcc.frontends.cpp.array_references import argument_types
    from pcc.frontends.cpp.default_constructors import decide
    try:
        selected = resolve_overload(group, argument_types(arguments), parser.types, coord,
                                    [False] * len(arguments), [argument.lvalue for argument in arguments],
                                    user_conversions=user_conversions)
    except CppDiagnostic as error:
        if error.code in _ILL_FORMED:
            return None
        raise
    decide(parser, selected)
    return selected if _usable(selected) else None


def _call(parser, function, arguments, coord):
    """The call of a selected function, with the conversions of its arguments."""
    result = Operation(function.nonthrowing, getattr(function, "copy_trivial", False))
    for argument, parameter in zip(arguments, function.parameters):
        result = result.then(converted(parser, argument, parameter, coord))
        if result is None:
            return None
    if result.nonthrowing and len(arguments) < len(function.parameters):
        _unsupported(coord, "whether a default argument can throw is not decided here")
    return result


def _complete(dtype, coord):
    owner = unqualified(dtype)
    complete_layout = getattr(owner, "complete_layout", None)
    if complete_layout is not None and not owner.complete:
        complete_layout(coord)
    require_complete(owner, coord)
    return owner.definition


def destroyed(parser, dtype, coord):
    """[meta.unary.prop]: `declval<T&>().~T()`, for each element of an array."""
    from pcc.frontends.cpp.default_destructors import require_implicit_usable
    from pcc.frontends.cpp.member_initialization import requires_destruction
    if isinstance(dtype, ReferenceType):
        return Operation()
    while array_type(dtype):
        if dtype.bound is None:
            return None
        dtype = dtype.element
    if unqualified(dtype) == "void" or function_type(dtype):
        return None
    if not is_class_type(dtype):
        return Operation()
    definition = _complete(dtype, coord)
    if definition.destructor is not None:
        if not _usable(definition.destructor):
            return None
    else:
        try:
            require_implicit_usable(definition, coord)
        except CppDiagnostic as error:
            if error.code != "cpp.invalid-destructor":
                raise
            return None
    return Operation(definition.destructor_nonthrowing, not requires_destruction(dtype))


def _default_class(parser, definition):
    """The implicit default constructor of a class without declared constructors."""
    from pcc.frontends.cpp.default_member_initializers import nonthrowing
    from pcc.frontends.cpp.implicit_members import _parts
    if definition.default_constructor_deleted:
        return None
    result = Operation(True, not definition.dynamic)
    for part in _parts(definition):
        owner = element_class(part.dtype)
        if getattr(part, "default_initializer_tokens", None) is not None:
            result = result.then(Operation(nonthrowing(parser, part), False))
        elif owner is not None and not owner.definition.constructors.overloads:
            result = result.then(_default_class(parser, owner.definition))
    return result


def _conversion(parser, argument, owner, coord, direct):
    """The conversion function that gives the `owner`, and whether several do so equally well."""
    from pcc.frontends.cpp.conversion_functions import _constructed, object_lvalue, select
    _complete(argument.dtype, coord)
    functions = select(argument.dtype, owner, parser.types, direct=direct, lvalue=object_lvalue(argument))
    if not functions or _constructed(parser, argument, owner, functions[0], coord, direct):
        return None, False
    return functions[0], len(functions) > 1


def _converted_result(parser, function, dtype, ended, coord):
    """The object that the result of a conversion function initializes: itself, or a copy of what it refers to."""
    called = Operation(function.nonthrowing, False)
    if isinstance(function.conversion_type, ReferenceType):
        called = called.then(_class(parser, dtype, [_value(parser, function.conversion_type, coord)], coord, True))
    return called and ended.then(called)


def _class(parser, dtype, arguments, coord, direct):
    from pcc.frontends.cpp.implicit_members import copying_constructors
    from pcc.frontends.cpp.inheritance import derived_to_base
    definition = _complete(dtype, coord)
    owner = unqualified(dtype)
    if definition.abstract:
        return None
    ended = destroyed(parser, dtype, coord)
    if ended is None:
        return None
    group, source = definition.constructors, arguments[0].dtype if len(arguments) == 1 else None
    copies = source is not None and is_class_type(source) and (
        unqualified(source) is owner or derived_to_base(source, owner))
    if copies:
        if volatile_qualified(source):
            return None
        try:
            group = copying_constructors(parser, owner, arguments[0], coord, direct=direct)
        except CppDiagnostic as error:
            if error.code in _ILL_FORMED:
                return None
            raise
        if group is None:
            return ended  # A structure copy.
    elif not arguments and not group.overloads:
        made = _default_class(parser, definition)
        return made and ended.then(made)
    elif source is not None and is_class_type(source):
        function, ambiguous = _conversion(parser, arguments[0], owner, coord, direct)
        if ambiguous or function is not None and not _usable(function):
            return None
        if function is not None:
            return _converted_result(parser, function, dtype, ended, coord)
    if not direct:
        converting = Symbol(group.name, "function", group.coord)
        converting.class_owner, converting.access = owner, "public"
        converting.overloads = [item for item in group.overloads if not getattr(item, "constructor_explicit", False)]
        group = converting
    selected = _selected(parser, group, arguments, coord, user_conversions=direct or copies) if group.overloads else None
    if selected is None:
        return None
    if getattr(selected, "constructor_trivial", False) and not arguments:
        return ended
    made = _call(parser, selected, arguments, coord)
    return made and ended.then(made)


def _scalar(parser, argument, dtype, coord, direct):
    from pcc.frontends.cpp.conversion_functions import object_lvalue, select
    if is_class_type(argument.dtype):
        _complete(argument.dtype, coord)
        functions = select(argument.dtype, dtype, parser.types, direct=direct, lvalue=object_lvalue(argument))
        if len(functions) != 1 or not _usable(functions[0]):
            return None
        return Operation(functions[0].nonthrowing, False)
    if unqualified(argument.dtype) == "nullptr" and unqualified(dtype) == "bool":
        return Operation() if direct else None  # [dcl.init]/17.8
    return None if parser.types.conversion_rank(argument.dtype, dtype) is None else Operation()


def _reference(parser, argument, dtype, coord):
    from pcc.frontends.cpp.references import base_compatible, conversion_rank, directly_compatible
    source, lvalue, referent = argument.dtype, argument.lvalue, dtype.referent
    if argument.array_object is not None and array_type(referent):
        source, lvalue = argument.array_object.dtype, argument.array_object.lvalue
    if conversion_rank(source, dtype, lvalue, parser.types) is None:
        return None
    plain = ReferenceType(referent)
    if directly_compatible(source, plain, True) or base_compatible(source, plain, True):
        return Operation()
    return converted(parser, argument, referent, coord)  # The reference binds to a temporary object.


def converted(parser, argument, dtype, coord, direct=False):
    """The initialization of a `dtype` from one argument."""
    if isinstance(dtype, ReferenceType):
        return _reference(parser, argument, dtype, coord)
    if unqualified(dtype) == "void" or array_type(dtype) or function_type(dtype):
        return None
    if is_class_type(dtype):
        return _class(parser, dtype, [argument], coord, direct)
    return _scalar(parser, argument, dtype, coord, direct)


def constructed(parser, dtype, sources, coord):
    """`T t(declval<A>()...);`"""
    arguments = [_value(parser, source, coord) for source in sources]
    if any(argument is None for argument in arguments) or unqualified(dtype) == "void" or function_type(dtype):
        return None
    if isinstance(dtype, ReferenceType):
        return converted(parser, arguments[0], dtype, coord) if len(arguments) == 1 else None
    if array_type(dtype):
        return None if arguments or dtype.bound is None else constructed(parser, dtype.element, (), coord)
    if is_class_type(dtype):
        return _class(parser, dtype, arguments, coord, True)
    if not arguments:
        return Operation()
    return converted(parser, arguments[0], dtype, coord, direct=True) if len(arguments) == 1 else None


def assigned(parser, dtype, source, coord):
    """`declval<T>() = declval<U>()`"""
    from pcc.frontends.cpp.implicit_members import assignment_candidates
    from pcc.frontends.cpp.member_template_calls import selected_member
    from pcc.frontends.cpp.member_using import used_assignments
    from pcc.frontends.cpp.parser import Expression
    argument = _value(parser, source, coord)
    referent = dtype.referent if isinstance(dtype, ReferenceType) else dtype
    if argument is None or unqualified(referent) == "void" or array_type(referent) or function_type(referent):
        return None
    if not is_class_type(referent):
        if not isinstance(dtype, ReferenceType) or dtype.rvalue or const_qualified(referent):
            return None
        return converted(parser, argument, unqualified(referent), coord)
    _complete(referent, coord)
    owner = unqualified(referent)
    group = used_assignments(parser, owner, coord) or assignment_candidates(parser, owner)
    if group is None:
        if const_qualified(referent) or volatile_qualified(referent):
            return None
        return converted(parser, argument, ReferenceType(ConstType(owner)), coord)
    try:
        selected = selected_member(parser, group, Expression(None, PointerType(referent)), [argument], coord)
    except CppDiagnostic as error:
        if error.code in _ILL_FORMED:
            return None
        raise
    return _call(parser, selected, [argument], coord) if _usable(selected) else None


def returned(parser, source, dtype, coord):
    """`T f() { return declval<F>(); }`"""
    if unqualified(source) == "void" or unqualified(dtype) == "void":
        return Operation() if unqualified(source) == unqualified(dtype) else None
    return converted(parser, _value(parser, source, coord), dtype, coord)


def trivially_copyable(parser, dtype, coord):
    """[class]/6: each copy and move operation is trivial or deleted, one is not deleted, and so is the destructor."""
    from pcc.frontends.cpp.constructors import is_copy_constructor
    from pcc.frontends.cpp.implicit_members import _parts, assignment_candidates, copy_candidates
    from pcc.frontends.cpp.member_initialization import requires_destruction
    definition = _complete(dtype, coord)
    owner = unqualified(dtype)
    if definition.dynamic or requires_destruction(dtype) or getattr(
            definition.destructor, "destructor_deleted", False):
        return False
    group = definition.scope.names.get("operator=")
    declared = [item for item in definition.constructors.overloads if is_copy_constructor(item, owner)]
    declared += [item for item in (group.overloads if group is not None else ())
                 if not item.template_parameters and len(item.parameters) == 1 and _operand(item.parameters[0]) is owner]
    if any(not getattr(item, "deleted", False) and not getattr(item, "constructor_deleted", False) for item in declared):
        return False
    for part in _parts(definition):
        member = element_class(part.dtype)
        if member is not None and not trivially_copyable(parser, member, coord):
            return False
    if not declared and not definition.defaulted_copies:
        return True
    groups = copy_candidates(parser, owner), assignment_candidates(parser, owner)
    return any([group is None or any([getattr(item, "copy_trivial", False) for item in group.overloads])
                for group in groups])  # The access does not matter.


def _operand(dtype):
    return unqualified(dtype.referent if isinstance(dtype, ReferenceType) else dtype)
