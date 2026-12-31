"""Functions whose result type is deduced from their return statements.

N4659 [dcl.spec.auto]/2-14: `auto`, `const auto &`, `auto *` and `decltype(auto)` without
a trailing result type. The first `return` that the body binds gives the type.
The conversion of its operand, the ABI of the function and the C declaration
follow from there, so a body is read once, and the closures and local classes
in it keep one identity. Each later `return` must give the same type.

The body of a template or of a member function is bound when a use needs the
type (`Symbol.result_binder`), and the definition that comes out of that is the
one that the unit emits. Overload resolution alone does not need it
([temp.over], [dcl.spec.auto]/10).
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    ConstType, PlaceholderType, PointerType, ReferenceType, VolatileType, const_qualified, qualify_const, qualify_volatile,
    unqualified, volatile_qualified,
)

AUTO, DECLTYPE_AUTO = PlaceholderType(False), PlaceholderType(True)


def ahead(parser, *specifiers):
    """Whether `auto name(` or `decltype(auto) name(` follows, with a trailing result type or without one."""
    from pcc.frontends.cpp.operators import name_end
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value in ("const", "volatile", *specifiers):
        index += 1
    if [token.value for token in tokens[index:index + 4]] == ["decltype", "(", "auto", ")"]:
        index += 4
    elif tokens[index].value == "auto":
        index += 1
        while tokens[index].value in ("const", "volatile", "*", "&", "&&"):
            index += 1
    else:
        return False
    while tokens[index].value != "operator" and (tokens[index].kind == "ID" or tokens[index].value in (":", "::")):
        index += 1
    if tokens[index].value == "operator":
        index = name_end(tokens, index)
    return tokens[index].value == "("


def take(parser):
    """`auto` with the qualifiers around it, or `decltype(auto)`."""
    if parser._accept("decltype"):
        for value in ("(", "auto", ")"):
            parser._expect(value)
        return DECLTYPE_AUTO
    from pcc.frontends.cpp.declarators import parse_cv_qualifiers
    qualifiers = parse_cv_qualifiers(parser.cursor)
    parser._expect("auto")
    qualifiers = {*qualifiers, *parse_cv_qualifiers(parser.cursor)}
    dtype = qualify_volatile(AUTO) if "volatile" in qualifiers else AUTO
    return qualify_const(dtype) if "const" in qualifiers else dtype


def _placeholder(dtype):
    while not isinstance(dtype, PlaceholderType):
        if isinstance(dtype, ReferenceType):
            dtype = dtype.referent
        elif isinstance(dtype, PointerType):
            dtype = dtype.pointee
        elif isinstance(dtype, (ConstType, VolatileType)):
            dtype = dtype.base
        else:
            return None
    return dtype


def pending(dtype):
    """Whether no return statement has given this result type yet."""
    return _placeholder(dtype) is not None


def _replaced(pattern, dtype):
    from pcc.frontends.cpp.references import collapsed
    if isinstance(pattern, PlaceholderType):
        return dtype
    if isinstance(pattern, ConstType):
        return qualify_const(_replaced(pattern.base, dtype))
    if isinstance(pattern, VolatileType):
        return qualify_volatile(_replaced(pattern.base, dtype))
    if isinstance(pattern, PointerType):
        return PointerType(_replaced(pattern.pointee, dtype))
    referent = _replaced(pattern.referent, dtype)
    return collapsed(referent, pattern.rvalue) if isinstance(referent, ReferenceType) else type(pattern)(referent)


def _of_return(parser, pattern, expression, coord):
    """The type that one return statement deduces."""
    from pcc.frontends.cpp.placeholder_types import deduce
    if expression is None or expression.dtype == "void":
        if isinstance(unqualified(pattern), PlaceholderType):
            return "void"
        raise CppDiagnostic("cpp.invalid-placeholder", "this result type cannot be deduced from void", coord)
    if _placeholder(pattern).exact:
        from pcc.frontends.cpp.type_queries import type_of
        return type_of(expression, coord)
    operators, leaf = [], pattern
    if isinstance(leaf, ReferenceType):
        operators, leaf = ["&&" if leaf.rvalue else "&"], leaf.referent
    while isinstance(unqualified(leaf), PointerType):
        operators[:0], leaf = ["*", "const"] if isinstance(leaf, ConstType) else ["*"], unqualified(leaf).pointee
    qualifiers = [name for name, held in (("const", const_qualified(leaf)), ("volatile", volatile_qualified(leaf))) if held]
    return unqualified_result(_replaced(pattern, deduce(parser, operators, expression, qualifiers, coord)))


def unqualified_result(dtype):
    """[expr]/6: a prvalue of a type that is no class has no const."""
    return dtype if getattr(unqualified(dtype), "cpp_class_type", False) else unqualified(dtype)


def settle(parser, expression, coord):
    """Take the type of the return statement that is being bound."""
    from pcc.frontends.cpp.templates import same_type
    symbol = parser.current_function
    dtype = _of_return(parser, symbol.deduced_result, expression, coord)
    if not pending(symbol.dtype):
        if not same_type(dtype, symbol.dtype):
            raise CppDiagnostic("cpp.invalid-placeholder", "the return statements of '" + symbol.name
                                + "' deduce different types", coord)
        return
    from pcc.frontends.cpp.class_result_declarations import plan_specialization
    from pcc.frontends.cpp.references import check_result, ordinary_class_result_context
    check_result(dtype, coord, allow_class=ordinary_class_result_context(parser))
    symbol.dtype = parser.return_type = dtype
    plan_specialization(parser, symbol, coord)
    plan = getattr(symbol, "class_result_abi", None)
    if plan is not None:
        symbol.class_result_hidden_name = parser._fresh_projection_name("__pcc_cpp_result_dest_")
        parser.class_result_projection = plan, symbol.class_result_hidden_name


def finish(parser, symbol, declaration, coord):
    """Complete the C declaration after the body, which without a return statement gives void."""
    if pending(symbol.dtype):
        settle(parser, None, coord)
    plan = getattr(symbol, "class_result_abi", None)
    if plan is None:
        declaration.type.type = parser._decl(symbol.c_name, symbol.dtype, coord).type
    else:
        parameters = declaration.type.args.params
        declaration.type = plan.declaration(parser, parameters, symbol.class_result_hidden_name, coord).type


def use(selected, coord):
    """Make the result type of a selected function known. A member can stand in overload resolution for itself."""
    member = getattr(selected, "member_origin", None)
    if member is not None:
        use(member, coord)
        selected.dtype = member.dtype
        return
    declared = getattr(selected, "template_origin", None) or selected
    if declared.deduced_result is None:
        return
    if declared.require_order is not None:
        declared.require_order(coord)
    if not pending(selected.dtype):
        return
    if declared.result_binder is None:
        _undeduced(selected, coord)
    declared.result_binder(selected, coord)


def bind_template(parser, origin):
    """Let uses of the template `origin`, whose tokens are retained, bind the specialization."""
    if origin.deduced_result is None:
        return

    def bind(selected, coord):
        from pcc.frontends.cpp.retained_class_templates import enter, leave
        if getattr(origin, "class_owner", None) is None:
            from pcc.frontends.cpp.retained_templates import instantiate_body, require_specialization
            require_specialization(parser, selected, coord)
        else:
            from pcc.frontends.cpp.retained_member_templates import instantiate_body
        instance = parser.instance_registry.request((origin, selected.template_arguments), selected, context=coord).value
        if pending(instance.dtype):
            _once(instance, coord)
            instance.deduced_result = origin.deduced_result
            saved = enter(parser, origin.retained_body, origin.definition_scope, None, origin.definition_serial)
            try:
                instance.bound_definition = instantiate_body(parser, instance, coord)
            finally:
                leave(parser, saved)
        selected.dtype = instance.dtype
    origin.result_binder = bind


def _undeduced(symbol, coord):
    raise CppDiagnostic("cpp.undeduced-result", "'" + symbol.name + "' is used before its result type is deduced", coord)


def _once(symbol, coord):
    if symbol.binding_result:
        _undeduced(symbol, coord)
    symbol.binding_result = True


def bind_method(parser, definition, pending, body):
    """Let uses in the bodies that follow bind the body of a member function of an ordinary class."""
    symbol, names, horizon = pending.symbol, parser.retained_parameters, parser.scope.global_scope().definition_horizon

    def require_order(coord):
        user = parser.member_function
        if user is not None and user.serial <= symbol.serial:
            _undeduced(symbol, coord)

    def bind(selected, coord):
        from pcc.frontends.cpp.retained_class_templates import enter, leave
        _once(symbol, coord)
        saved = enter(parser, pending.tokens, pending.parameter_scope.parent, names, horizon)
        try:
            body(parser, definition, pending)
        finally:
            leave(parser, saved)
        selected.dtype = symbol.dtype
    symbol.result_binder, symbol.require_order = bind, require_order


def bind_member(parser, member):
    """Let uses of a member function of a class template specialization bind the body."""
    symbol = member.pending.symbol
    if symbol.deduced_result is None:
        return

    def bind(selected, coord):
        _once(symbol, coord)
        member.request(parser, coord)
        member.bind(parser)
    symbol.result_binder = bind
