"""Conversion functions.

N4659 [class.conv.fct], [over.match.conv], [over.match.copy], [over.best.ics]/4,
[conv]/3-6, [expr.static.cast]/4 and [over.built]. An implicit conversion of a
class value to a scalar calls the function whose result converts best to that
type. A direct-initialization can also call an `explicit` function for its exact
type, and so can a contextual conversion to bool. A conversion to another class
competes with the converting constructors of that class.

A built-in operator accepts the promoted result of the only function that a
class has. The choice between several depends on the ranking of all built-in
candidates and is diagnosed. An operator function competes with the built-in
operator, whose operand needs the user-defined conversion.

A function that gives a reference converts to the value of the object that it
denotes. A reference to a type that is not const binds to that object itself
([over.match.ref]).
Itanium ABI 5.1.5.3 names a conversion function `cv <type>`.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import complete_if_defined, is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.exception_specifications import parse_exception_specification
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, RvalueReferenceType, Substitutions, _mangle_type, array_type, const_qualified,
    function_type, is_enum_type, pointer_type, unqualified,
    volatile_qualified,
)


def _unsupported(message, coord):
    raise CppDiagnostic("cpp.unsupported.classes", message, coord)


def name_for(dtype):
    """The scope's name of the function. A type that is no name gives its encoding."""
    return "operator " + (dtype if isinstance(dtype, str) else _mangle_type(dtype, Substitutions()))


def result_type(dtype):
    """The type of the value that a conversion function with this conversion-type-id gives."""
    return unqualified(dtype.referent if isinstance(dtype, ReferenceType) else dtype)


def _declarator(parser):
    """The type, the const qualifier and the exception specification after `operator`."""
    coord = parser._expect("operator").coord
    dtype = unqualified(parser._abstract_pointer_type(parser._type(check_lowering=False)))
    given = result_type(dtype)
    if not (given == "nullptr" or parser.types.arithmetic_operand(given) or is_enum_type(given) or is_class_type(given)
            or pointer_type(given) or isinstance(dtype, ReferenceType) and function_type(given)):
        _unsupported("conversion functions are implemented for arithmetic, enumeration, nullptr, pointer and class types only",
                     coord)
    parser._expect("(")
    if parser._peek().value != ")":
        raise CppDiagnostic("cpp.invalid-conversion-function", "a conversion function has no parameters", coord)
    parser._expect(")")
    const = parser._accept("const") is not None
    qualifier = parser.cursor.take().value if parser._peek().value in ("&", "&&") else None
    return dtype, const, qualifier, parse_exception_specification(parser) is True, coord


def _declaration(parser, symbol, coord):
    from pcc.frontends.cpp.members import object_pointer_type
    parser.function_projection_names.add(symbol.c_name)
    this = Symbol("this", "value", coord, c_name=parser._local_projection_name("this"),
                  dtype=object_pointer_type(symbol))
    parameters = [parser._decl(this.c_name, this.dtype, coord)]
    if is_class_type(symbol.conversion_type):
        from pcc.frontends.cpp.class_result_declarations import DeferredClassResultDeclaration
        return DeferredClassResultDeclaration(symbol, parameters, coord), this
    declaration = parser._decl(symbol.c_name, symbol.conversion_type, coord)
    declaration.type = c_ast.FuncDecl(c_ast.ParamList(parameters, coord), declaration.type, coord)
    return declaration, this


def parse(parser, definition, explicit, constexpr, inline=False, virtual=None):
    from pcc.frontends.cpp.inline_constructors import collect_body
    from pcc.frontends.cpp.inline_methods import DeferredMethod, add_definition, own_definition
    from pcc.frontends.cpp.members import declare_member_function
    from pcc.frontends.cpp.virtual_functions import declare_virtual, parse_member_specifiers

    dtype, const, qualifier, nonthrowing, coord = _declarator(parser)
    specifiers, pure = parse_member_specifiers(parser)
    if is_class_type(dtype):
        parser._complete_value_types((dtype,), definition)
    declared_only = parser._peek().value == ";"
    # The class itself is complete where one of its functions is defined or called.
    awaiting = is_class_type(dtype) and not dtype.complete and unqualified(dtype) is not definition.dtype
    from pcc.frontends.cpp.pending_signatures import DeferredDefinition, defer, later_member
    if awaiting and not declared_only and not later_member(parser, unqualified(dtype), definition):
        _unsupported("a conversion function to a class that is incomplete here is not implemented", coord)
    if parser._peek().value != "{" and not declared_only:
        _unsupported("this declaration of a conversion function is not implemented", parser._peek().coord)
    symbol = Symbol(name_for(dtype), "function", coord, arity=0, dtype=dtype, parameters=())
    symbol.conversion_type = dtype
    symbol.method_ref_qualifier = qualifier
    symbol.conversion_explicit = explicit
    symbol.constexpr = symbol.constexpr_function = constexpr
    symbol = declare_member_function(definition, symbol, const)
    declare_virtual(definition, symbol, virtual, specifiers, pure, coord)
    symbol.nonthrowing, symbol.explicit_inline = nonthrowing, inline or constexpr  # [dcl.constexpr]/1
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    declare_nonthrowing(parser, symbol)
    definition.conversion_functions.append(symbol)
    if declared_only:
        parser._expect(";")
        if awaiting:
            defer(symbol)
            return None
        symbol.virtual_prototype = _declaration(parser, symbol, coord)[0]
        return symbol.virtual_prototype
    if awaiting:
        DeferredDefinition(parser, definition, symbol, Scope(parser.scope), [], [])
        return None
    own_definition(symbol)
    declaration, this = _declaration(parser, symbol, coord)
    symbol.virtual_prototype = declaration
    add_definition(parser, definition, DeferredMethod(
        symbol, dtype, Scope(parser.scope), [], declaration, this, collect_body(parser), coord))
    return declaration


def _owner(parser, accesses=None):
    """The class that `C::` before `operator` names, or None. `accesses` receives what to check from that class."""
    from pcc.frontends.cpp.declarators import QualifiedName, _scope_separator
    cursor = parser.cursor
    global_scope = _scope_separator(cursor) is not None
    parts = []
    while cursor.peek().kind == "ID" and cursor.peek().value != "operator":
        parts.append(cursor.take())
        if _scope_separator(cursor) is None:
            return None
    if not parts or cursor.peek().value != "operator":
        return None
    target, accessed = parser.scope.declarator_qualifier(QualifiedName(parts, global_scope, parts[0].coord))
    if target is None or target.kind != "type" or not is_class_type(target.dtype):
        return None
    if accesses is not None:
        accesses.extend(accessed)
    return unqualified(target.dtype)


def definition_ahead(parser):
    with parser.cursor.tentative():
        return _owner(parser) is not None


def parse_definition(parser, inline=False, constexpr=False):
    """`C::operator T() const {...}`, whose type is looked up in the class."""
    from pcc.frontends.cpp.inline_methods import define_outside
    from pcc.frontends.cpp.members import declare_member_function
    from pcc.frontends.cpp.classes import require_complete, require_enclosing_scope
    parent, coord = parser.scope, parser._peek().coord
    accesses = []
    owner = _owner(parser, accesses)
    require_complete(owner, coord)
    require_enclosing_scope(parser, owner, parent, coord)
    definition = owner.definition
    for access in accesses:
        definition.scope.check_named_member_access(*access)
    parser.scope = Scope(definition.scope)
    try:
        dtype, const, qualifier, nonthrowing, coord = _declarator(parser)
        if parser._peek().value != "{":
            raise CppDiagnostic("cpp.member-definition-required",
                                "an out-of-class member declaration must be a definition", coord)
        from pcc.frontends.cpp.pending_signatures import await_class
        await_class(parser, dtype, coord)
        symbol = Symbol(name_for(dtype), "function", coord, arity=0, dtype=dtype, parameters=())
        symbol.constexpr_function = constexpr
        symbol.method_ref_qualifier = qualifier
        symbol = declare_member_function(definition, symbol, const, outside=True)
        if symbol.nonthrowing != nonthrowing:
            raise CppDiagnostic("cpp.conflicting-exception-specification",
                                "the definition has a different exception specification", coord)
        scope = parser.scope
    finally:
        parser.scope = parent
    declaration, this = _declaration(parser, symbol, coord)
    if is_class_type(dtype):
        declaration = declaration.materialize(parser)
    if parser.kept_definition is not None:
        from pcc.frontends.cpp.outside_members import keep_function
        return keep_function(parser, symbol, dtype, scope, [], declaration, this, coord)
    define_outside(parser, symbol, declaration, inline, coord)
    from pcc.frontends.cpp.constant_calls import bind_body
    return bind_body(parser, symbol, scope.parent, [], lambda: parser._bind_function_body(
        symbol, dtype, scope, [], declaration, this, definition, coord))


def _declared(dtype):
    """The conversion functions of a class that no function of a nearer class hides."""
    from pcc.frontends.cpp.base_graph import direct_bases
    found, pending = [], [(unqualified(dtype), ())]
    while pending:
        current, hidden = pending.pop()
        if current.definition is None:
            continue
        functions = current.definition.conversion_functions
        found.extend([function for function in functions if function.name not in hidden
                      and not any([function is known for known in found])])
        hidden = (*hidden, *[function.name for function in functions])
        pending.extend([(base, hidden) for base in direct_bases(current)[::-1]])
    return found


def object_lvalue(expression):
    """A materialized temporary is still an rvalue for its member functions."""
    return (expression.lvalue or getattr(expression, "assignment_result", False)) and not getattr(
        expression, "rvalue_object", False)


def _callable(source, lvalue=None):
    """The declared functions that this object can call, each with the rank of its object parameter."""
    if not is_class_type(source) or volatile_qualified(source):
        return []
    complete_if_defined(source)
    constant = const_qualified(source)
    candidates = [f for f in _declared(source) if f.method_const or not constant]
    if lvalue is not None and any(f.method_ref_qualifier for f in candidates):
        from pcc.frontends.cpp.members import accepting_object
        # Reference binding breaks ties only among conversions to the same type.
        groups = {}
        for function in candidates:
            groups.setdefault(function.name, []).append(function)
        candidates = [f for group in groups.values() for f in accepting_object(group, not lvalue)]
    return [(f, int(f.method_const and not constant)) for f in candidates]


def function_pointers(source, lvalue=None):
    """The types of functions and pointers to them that this object converts to without a template ([over.call.object]/2)."""
    found = []
    for function, _rank in _callable(source, lvalue):
        dtype = result_type(function.conversion_type)
        if (not function.template_parameters and not function.conversion_explicit and dtype not in found
                and function_type(unqualified(dtype.pointee) if pointer_type(dtype) else dtype)):
            found.append(dtype)
    return found


def _specialized(source, needed, lvalue):
    """_callable() with the conversion function that each template gives for the type `needed`."""
    found = []
    for function, rank in _callable(source, lvalue):
        if function.template_parameters:
            from pcc.frontends.cpp.conversion_templates import specialize
            function = specialize(function, needed)
        if function is not None:
            found.append((function, rank))
    return found


def _preferred(functions):
    """[over.match.best]/1.6-1.7: a function that no template gives is better, then the more specialized template."""
    if len(functions) < 2:
        return functions
    plain = [function for function in functions if getattr(function, "template_origin", None) is None]
    if plain:
        return plain
    from pcc.frontends.cpp.conversion_templates import more_specialized
    return more_specialized(functions)


def _result_rank(result, destination, types):
    """The standard conversion after the function. [over.match.copy]/1.2: a class only from itself or a derived class."""
    if not is_class_type(destination):
        return types.conversion_rank(result, destination)
    from pcc.frontends.cpp.inheritance import derived_to_base
    return 0 if result is destination else 2 if derived_to_base(result, destination) else None


def select(source, destination, types, *, direct=False, lvalue=None):
    """[over.match.conv]: the best functions for this conversion. More than one are ambiguous."""
    best, best_rank = [], None
    destination = unqualified(destination)
    for function, object_rank in _specialized(source, destination, lvalue):
        result = result_type(function.conversion_type)
        rank = _result_rank(result, destination, types)
        if rank is None or function.conversion_explicit and not (direct and (rank == 0 or is_class_type(destination))):
            continue
        # [over.match.best]/1: the object parameter decides before the conversion of the result.
        rank = 8 * object_rank + 2 * rank + int(pointer_type(result) and destination == "bool")
        if best_rank is None or rank < best_rank:
            best, best_rank = [function], rank
        elif rank == best_rank:
            best.append(function)
    return _preferred(best)


def select_referent(source, reference, *, direct=False, lvalue=None):
    """[over.match.ref]: the best functions whose result this lvalue reference to a non-const type can refer to."""
    from pcc.frontends.cpp.references import base_compatible, directly_compatible
    found = []
    for function, object_rank in _specialized(source, reference.referent, lvalue):
        result = function.conversion_type
        if isinstance(result, ReferenceType) and not result.rvalue and (direct or not function.conversion_explicit):
            if directly_compatible(result.referent, reference, True):
                found.append((object_rank, 0, function))
            elif base_compatible(result.referent, reference, True):
                found.append((object_rank, 1, function))
    best = min((rank[:2] for rank in found), default=None)
    return _preferred([function for *rank, function in found if tuple(rank) == best])


def referent(parser, expression, reference, coord, *, direct=False):
    """The object that a conversion function of a class gives to a reference, or the expression itself."""
    from pcc.frontends.cpp.references import binds_temporary, direct_binding
    if (reference.rvalue or binds_temporary(reference.referent) or not is_class_type(expression.dtype)
            or direct_binding(expression, reference) or not _known(parser, expression.dtype)):
        return expression
    functions = select_referent(expression.dtype, reference, direct=direct, lvalue=object_lvalue(expression))
    if len(functions) > 1:
        raise CppDiagnostic("cpp.ambiguous-conversion", "several conversion functions convert equally well", coord)
    return _call(parser, expression, functions[0], coord) if functions else expression


def _known(parser, dtype):
    """Whether the frontend sees each conversion of this class, so that finding none is an error."""
    from pcc.frontends.cpp.references import ordinary_class_result_context
    from pcc.frontends.cpp.closure_pointers import modeled
    owner = complete_if_defined(dtype)
    return owner.definition is not None and modeled(owner) and ordinary_class_result_context(parser)


def _call(parser, expression, function, coord, dispatch=True):
    from pcc.frontends.cpp.class_result_guards import pending_node
    from pcc.frontends.cpp.class_temporaries import through_object
    from pcc.frontends.cpp.class_values import available, through_temporary
    from pcc.frontends.cpp.empty_values import empty_value
    from pcc.frontends.cpp.closure_pointers import pointer
    from pcc.frontends.cpp.members import call_member, single_overload
    held = pointer(parser, expression, function, coord)
    if held is not None:
        return held
    if pending_node(expression.node):
        return through_object(parser, expression, coord, lambda held: _call(parser, held, function, coord, dispatch))
    if expression.xvalue_object is not None:
        from pcc.frontends.cpp.references import object_of_xvalue
        expression = object_of_xvalue(expression)
    if not expression.lvalue:
        if not available(parser, expression.dtype) and not empty_value(unqualified(expression.dtype)):
            raise CppDiagnostic("cpp.unsupported.class-conversions",
                                "a conversion of this class temporary is not implemented", coord)
        return through_temporary(parser, expression, coord, lambda held: _call(parser, held, function, coord, dispatch))
    return call_member(parser, single_overload(function, function, coord),
                       parser._unary_expression("&", expression, coord), [], coord, virtual_dispatch=dispatch)


def named_ahead(parser, index=None):
    """Whether `operator T` with a type, the name of a conversion function, starts here or at `index`."""
    from pcc.frontends.cpp.operators import OPERATOR_CODES
    from pcc.frontends.cpp.user_literals import name_length
    tokens, index = parser.cursor.tokens, parser.cursor.position if index is None else index
    following = tokens[index + 1].value
    return (tokens[index].value == "operator" and following not in ("[", "(", "new", "delete")
            and "operator" + following not in OPERATOR_CODES and not name_length(tokens, index))


def named(parser, expression, coord, qualified=False):
    """The call `object.operator T()`, [class.conv.fct]/1, with the cursor at `operator`.

    With `qualified`, a class before it names the function, which is then no virtual call.
    """
    from pcc.frontends.cpp.templates import same_type
    if not _known(parser, expression.dtype):
        raise CppDiagnostic("cpp.unsupported.class-conversions",
                            "a call of this conversion function by name is not implemented", coord)
    parser._expect("operator")
    dtype = unqualified(parser._abstract_pointer_type(parser._type(check_lowering=False)))
    found = [(rank, function) for function, rank in _specialized(
        expression.dtype, result_type(dtype), object_lvalue(expression))
             if same_type(function.conversion_type, dtype)]
    if not found:
        raise CppDiagnostic("cpp.no-member", "the class has no conversion function to this type", coord)
    parser._expect("(")
    if parser._peek().value != ")":
        raise CppDiagnostic("cpp.no-viable-overload", "a conversion function takes no argument", coord)
    parser._expect(")")
    nearest = min([rank for rank, _ in found])
    functions = _preferred([function for rank, function in found if rank == nearest])
    if len(functions) > 1:
        raise CppDiagnostic("cpp.ambiguous-overload", "several conversion functions have this name", coord)
    return _call(parser, expression, functions[0], coord, dispatch=not qualified)


def _constructed(parser, expression, owner, function, coord, direct):
    """Whether a constructor of `owner` takes this value rather than `function` ([over.match.copy], [over.match.ctor])."""
    from pcc.frontends.cpp.constructor_lists import converting_candidates
    from pcc.frontends.cpp.sema import resolve_overload
    lvalue = expression.lvalue or expression.assignment_result
    group = owner.definition.constructors
    candidates = Symbol(group.name, "function", coord)
    candidates.overloads = list(group.overloads if direct else converting_candidates(group).overloads)
    view = None
    if not direct:
        # In a direct-initialization, `function` gives the operand of a copy
        # constructor, which is worse than a standard conversion.
        receiver = (ReferenceType(ConstType(function.class_owner)) if function.method_const else
                    ReferenceType(function.class_owner) if lvalue else RvalueReferenceType(function.class_owner))
        view = Symbol(function.name, "function", function.coord, dtype=owner, parameters=(receiver,))
        candidates.overloads.append(view)
    try:
        return resolve_overload(candidates, [expression.dtype], parser.types, coord, [expression.null_pointer],
                                [lvalue], user_conversions=False) is not view
    except CppDiagnostic as error:
        if error.code == "cpp.no-viable-overload":
            return False
        raise


def converted(parser, expression, destination, coord, *, direct=False):
    """The value that a conversion function of a class gives on its way to `destination`.

    Another expression, and a class whose conversions are not modeled here,
    stays as it is. So does a value that the class `destination` takes itself.
    The standard conversion to `destination` is left to the caller.
    """
    if not is_class_type(expression.dtype) or destination == "void" or not _known(parser, expression.dtype):
        return expression
    if is_class_type(destination):
        return _converted_class(parser, expression, unqualified(destination), coord, direct)
    functions = select(expression.dtype, destination, parser.types, direct=direct, lvalue=object_lvalue(expression))
    if not functions:
        raise CppDiagnostic("cpp.invalid-conversion", "the class has no conversion function for this type", coord)
    if len(functions) > 1:
        raise CppDiagnostic("cpp.ambiguous-conversion", "several conversion functions convert equally well", coord)
    return _call(parser, expression, functions[0], coord)


def _converted_class(parser, expression, owner, coord, direct):
    from pcc.frontends.cpp.class_values import _completed
    from pcc.frontends.cpp.inheritance import derived_to_base
    source = unqualified(expression.dtype)
    if source is owner or not _callable(expression.dtype) or derived_to_base(source, owner):
        return expression
    functions = select(expression.dtype, owner, parser.types, direct=direct, lvalue=object_lvalue(expression))
    if not functions or _completed(owner, coord).definition is None or _constructed(
            parser, expression, owner, functions[0], coord, direct):
        return expression
    if len(functions) > 1:
        raise CppDiagnostic("cpp.ambiguous-conversion", "several conversion functions convert equally well", coord)
    return _call(parser, expression, functions[0], coord)


def argument(parser, owner, arguments, coord, *, direct, braces=False):
    """The arguments that initialize an object of the class `owner`, after the conversion of a single one.

    With `braces` they are the clauses of a list, and constructors that take the whole list come first.
    """
    from pcc.frontends.cpp.braced_lists import braced
    if direct and not braces and len(arguments) == 1 and braced(arguments[0].dtype) and arguments[0].dtype.excluded is None:
        from pcc.frontends.cpp.implicit_members import listed_object
        return [listed_object(parser, owner, arguments[0], coord)]
    if len(arguments) != 1 or not is_class_type(arguments[0].dtype):
        return arguments
    return [converted(parser, arguments[0], owner, coord, direct=direct)]


def _only(source, types, accepted=None, lvalue=None):
    """The function that a built-in operator uses, None, or a diagnosed choice.

    Each result type is the parameter of some built-in candidate. If all of
    them select one function, no other candidate can be better.
    """
    chosen = None
    for function, _rank in _callable(source, lvalue):
        result = result_type(function.conversion_type)
        if function.template_parameters and not getattr(result, "cpp_template_id_pattern", False):
            raise CppDiagnostic("cpp.unsupported.class-operators",
                                "a built-in operator for a class with a conversion function template is not implemented",
                                function.coord)
        if (function.template_parameters or function.conversion_explicit or is_class_type(result)
                or accepted is not None and not accepted(result)):
            continue
        best = select(source, result, types, lvalue=lvalue)
        if len(best) != 1 or chosen is not None and best[0] is not chosen:
            raise CppDiagnostic("cpp.unsupported.class-operators",
                                "a built-in operator for a class with several conversion functions is not implemented",
                                function.coord)
        chosen = best[0]
    return chosen


def operand(parser, expression, coord, accepted=None):
    """[over.match.oper]/3: the scalar operand that a class value gives a built-in operator.

    An expression without one stays as it is.
    """
    if not is_class_type(expression.dtype) or not _known(parser, expression.dtype):
        return expression
    function = _only(expression.dtype, parser.types, accepted, object_lvalue(expression))
    return expression if function is None else _call(parser, expression, function, coord)


def constant_operand(parser, expression, coord):
    """[expr.const]/4: the integral value that a class gives a converted constant expression."""
    return operand(parser, expression, coord,
                   lambda dtype: parser.types.integral(dtype) or is_enum_type(dtype))


def builtin_operand(dtype, types, lvalue=None):
    """The parameter type of the built-in candidate for this operand, or None."""
    if array_type(dtype):
        return PointerType(dtype.element)
    dtype = unqualified(dtype)
    if is_class_type(dtype):
        function = _only(dtype, types, lvalue=lvalue)
        return None if function is None else builtin_operand(result_type(function.conversion_type), types)
    if is_enum_type(dtype) and dtype.scoped or not types.arithmetic_operand(dtype):
        return dtype
    return types.promote(dtype)


def explicit(parser, expression, target, coord):
    """The explicit conversion of a class value to the scalar `target`, or None."""
    from pcc.frontends.cpp.constants import converted_fact
    from pcc.frontends.cpp.parser import Expression
    target = unqualified(target)
    if not is_class_type(expression.dtype) or is_class_type(target) or target == "void":
        return None
    result = converted(parser, expression, target, coord, direct=True)
    if result is expression or unqualified(result.dtype) == target:
        return None if result is expression else result
    return Expression(parser._convert(result, target, coord, force=True), target,
                      constant_fact=converted_fact(parser._constant_fact(result), target, parser.types, coord,
                                                   allow_scoped=True))
