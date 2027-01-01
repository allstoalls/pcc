"""throw, try and catch, and the clean-up of automatic objects that they need.

N4659 [except], [expr.throw]. The frontend marks where an exception must run a
destructor or reach a handler (pcc.frontends.c.codegen.c_unwind). It calls the
runtime of pcc.frontends.cpp.exception_runtime to raise and match exceptions.

type_information.py makes the records of the types that are thrown or caught.

Not implemented: function-try-blocks of constructors and destructors,
over-aligned exception objects and dynamic exception
specifications.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.exception_runtime import available
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.type_information import record, records
from pcc.frontends.cpp.types import PointerType, ReferenceType, array_type, function_type, unqualified

# What the code of a unit calls and does not throw. [res.on.exception.handling]/2
# makes this promise for the C library functions.
NONTHROWING = ("__pcc_cxx_allocate_exception", "__pcc_cxx_free_exception", "__pcc_cxx_match",
               "__pcc_cxx_begin_catch", "__pcc_cxx_end_catch", "__pcc_cxx_terminate", "__pcc_cxx_dynamic_cast",
               "memcpy", "memmove", "memset", "memcmp", "strlen", "malloc", "free", "abort")


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.exceptions", message, coord)


def _require(parser, coord):
    if not available(parser.types.target_triple):
        unsupported(coord, "exceptions have no unwinder for " + parser.types.target_triple)
    if parser.template_function is not None or parser.instantiating_template:
        unsupported(coord, "exception handling in this template is not implemented")


def _id(name, coord):
    return c_ast.ID(name, coord)


def call(name, arguments, coord):
    return c_ast.FuncCall(_id(name, coord), c_ast.ExprList(arguments, coord), coord)


def declare_nonthrowing(parser, symbol):
    """[except.spec]/11: an exception does not leave a function that is declared not to throw."""
    owner = getattr(symbol, "class_owner", None)
    if symbol.nonthrowing_condition is not None and owner is not None and not owner.complete:
        return  # exception_specifications.bind_class() comes back to it.
    if symbol.nonthrowing:
        parser.nonthrowing_functions.add(symbol.c_name)


def _object_type(parser, dtype, coord, use):
    """[expr.throw]/3, [except.handle]/2: a complete object type, or a pointer to one or to void."""
    from pcc.frontends.cpp.virtual_functions import require_concrete
    if is_class_type(dtype):
        require_complete(dtype, coord)
        require_concrete(unqualified(dtype), coord)
    elif isinstance(dtype, ReferenceType) or unqualified(dtype) == "void":
        raise CppDiagnostic("cpp.invalid-exception-type", "an object of this type cannot be " + use, coord)
    elif isinstance(unqualified(dtype), PointerType):
        pointee = unqualified(dtype).pointee
        if is_class_type(pointee):
            require_complete(pointee, coord)


def throw_expression(parser):
    """`throw` and `throw E`, prvalues of type void."""
    from pcc.frontends.cpp.constants import not_constant
    from pcc.frontends.cpp.parser import Expression
    coord = parser._expect("throw").coord
    _require(parser, coord)
    fact = not_constant("void", "throw-expression", coord)
    # `throw ::T()` starts with two tokens `:`, and the end of `a ? throw : b` is one.
    following = parser.cursor.tokens[parser.cursor.position + 1].value
    if parser._peek().value in (";", ")", ",", "]", "}") or parser._peek().value == ":" and following != ":":
        records(parser).functions = True
        node = _never(call("__pcc_cxx_rethrow", [], coord), coord)
    else:
        node = _throw(parser, parser._expression(), coord)
    result = Expression(node, "void", constant_fact=fact)
    result.throws = True
    return result


def conditional_operand(parser, thrown, other, coord):
    """[expr.cond]/2.1: the throw operand of `?:`, with the type and category of the other one."""
    from pcc.frontends.cpp.constants import not_constant
    from pcc.frontends.cpp.heap_allocation import _cast
    from pcc.frontends.cpp.parser import Expression
    dtype = unqualified(other.dtype)
    lvalue = other.lvalue or other.assignment_result or is_class_type(dtype)
    # No value is made: the statement before it does not end.
    result = PointerType(other.dtype) if lvalue else dtype
    value = _cast(parser, c_ast.Constant("int", "0", coord), result, coord)
    node = c_ast.StmtExpr(c_ast.Compound([thrown.node, value], coord), coord)
    if lvalue:
        node = c_ast.UnaryOp("*", node, coord)
    return Expression(node, other.dtype if lvalue else dtype, lvalue,
                      constant_fact=not_constant(dtype, "throw-expression", coord))


def _never(raised, coord):
    return c_ast.StmtExpr(c_ast.Compound([raised, call("__builtin_unreachable", [], coord)], coord), coord)


def _throw(parser, expression, coord):
    from pcc.frontends.cpp.heap_allocation import _cast
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.size_queries import object_layout
    if not is_class_type(expression.dtype):
        expression = parser._decay_array(expression)
    dtype = unqualified(expression.dtype)
    _object_type(parser, dtype, coord, "thrown")
    layout = object_layout(dtype, parser.types, coord)
    if layout.alignment > 16:
        unsupported(coord, "an exception object with this alignment is not implemented")
    name = parser._fresh_projection_name("__pcc_cpp_exception_")
    records(parser).functions = True
    storage = Expression(_id(name, coord), PointerType(dtype))
    size = parser._sizeof_result(layout.size, coord).node
    allocated = _cast(parser, call("__pcc_cxx_allocate_exception", [size], coord), PointerType(dtype), coord)
    region = c_ast.UnwindRegion(call("__pcc_cxx_free_exception", [_id(name, coord)], coord), True, coord)
    destroy = c_ast.Constant("int", "0", coord)
    if is_class_type(dtype):
        construction = _construct(parser, expression, dtype, storage, coord)
        destructor = _destructor(parser, dtype, coord)
        if destructor is not None:
            from pcc.frontends.cpp.virtual_tables import complete_destructor_name
            void = c_ast.IdentifierType(["void"], coord)
            pointer = c_ast.Typename(None, [], c_ast.PtrDecl([], c_ast.TypeDecl(None, [], void, coord), coord), coord)
            result = c_ast.FuncDecl(c_ast.ParamList([pointer], coord), c_ast.TypeDecl(None, [], void, coord), coord)
            destroy = c_ast.Cast(c_ast.Typename(None, [], c_ast.PtrDecl([], result, coord), coord),
                                 _id(complete_destructor_name(destructor), coord), coord)
    else:
        parser._require_value(expression)
        construction = c_ast.Assignment("=", c_ast.UnaryOp("*", _id(name, coord), coord),
                                        parser._convert(expression, dtype, coord), coord)
    raised = call("__pcc_cxx_throw", [_id(name, coord), record(parser, dtype, coord), destroy], coord)
    return c_ast.StmtExpr(c_ast.Compound([
        parser._decl(name, PointerType(dtype), coord, allocated), region, construction,
        c_ast.UnwindLeave(region, _never(raised, coord), coord),
    ], coord), coord)


def _construct(parser, expression, dtype, storage, coord):
    """Copy, move or construct the exception object ([except.throw]/3,5)."""
    from pcc.frontends.cpp.class_result_copy import copy_into, eligible
    from pcc.frontends.cpp.class_result_guards import pending_node
    from pcc.frontends.cpp.class_result_lifetimes import construct
    if pending_node(expression.node):
        return construct(parser, expression, dtype, storage, coord)
    if eligible(expression):
        return copy_into(parser, expression, storage, coord)
    from pcc.frontends.cpp.class_values import same_class_value
    value = same_class_value(parser, expression, dtype)
    if value is None:
        unsupported(coord, "an exception object of this class cannot be initialized yet")
    return c_ast.Assignment("=", c_ast.UnaryOp("*", storage.node, coord), value, coord)


def _destructor(parser, dtype, coord):
    from pcc.frontends.cpp.destructors import check_usable, request_body
    from pcc.frontends.cpp.member_initialization import requires_destruction
    destructor = unqualified(dtype).definition.destructor
    if destructor is None or not requires_destruction(dtype):
        return None
    check_usable(parser.scope, destructor, coord)
    request_body(parser, destructor, coord)
    return destructor


def try_statement(parser):
    """`try { ... } catch (...) { ... }`."""
    coord = parser._expect("try").coord
    opening = parser.cursor.tokens[parser.cursor.position - 2]
    # [basic.scope.block]/2: the blocks of a function-try-block cannot redeclare a parameter.
    parameters = frozenset(parser.scope.names) if opening.value == "{" and opening.coord == coord else frozenset()
    _require(parser, coord)
    records(parser).functions = True
    parser.lifetimes.protected.append(coord)
    parent, parser.scope = parser.scope, Scope(parser.scope)
    parser.scope.forbidden_redeclarations = parameters
    try:
        body = parser._block(new_scope=False)
    finally:
        parser.scope = parent
        parser.lifetimes.protected.pop()
    if parser._peek().value != "catch":
        raise CppDiagnostic("cpp.try-without-handler", "a try block requires a handler", coord)
    exception = parser._fresh_projection_name("__pcc_cpp_caught_")
    handlers, last = [], None
    while parser._peek().value == "catch":
        handler_coord = parser.cursor.take().coord
        if last is not None:
            raise CppDiagnostic("cpp.handler-after-ellipsis", "catch (...) must be the last handler", handler_coord)
        parser.lifetimes.protected.append(handler_coord)
        try:
            condition, handled = _handler(parser, exception, handler_coord, parameters)
        finally:
            parser.lifetimes.protected.pop()
        if condition is None:
            last = handled
        else:
            handlers.append((condition, handled, handler_coord))
    chosen = c_ast.UnwindNext(coord) if last is None else last
    for condition, handled, handler_coord in reversed(handlers):
        chosen = c_ast.If(condition, handled, chosen, handler_coord)
    void = PointerType("void")
    return c_ast.UnwindTry(body, c_ast.Compound([
        parser._decl(exception, void, coord, call("__builtin_pcc_exception", [], coord)),
        parser._decl(exception + "_object", void, coord), chosen,
    ], coord), coord)


def open_function_try_block(parser):
    """[dcl.fct.def.general]: read the `try` ahead as the only statement of a function body.

    Only the handlers of a constructor or destructor do more than that ([except.handle]/14).
    The brace that opens the body has the position of the `try`.
    """
    tokens, start = parser.cursor.tokens, parser.cursor.position
    index = _closed(tokens, start + 1, "{", "}")
    while tokens[index].value == "catch":
        index = _closed(tokens, _closed(tokens, index + 1, "(", ")"), "{", "}")
    first, last = tokens[start], tokens[index - 1]
    parser.cursor.tokens = [*tokens[:start], type(first)(last.kind, "{", first.coord), *tokens[start:index],
                            type(last)(last.kind, "}", last.coord), *tokens[index:]]


def _closed(tokens, index, opening, closing):
    """The index after the bracket that closes the one at `index`."""
    if tokens[index].value != opening:
        raise CppDiagnostic("cpp.unsupported.syntax", "expected '" + opening + "' in a function-try-block", tokens[index].coord)
    depth = 0
    while tokens[index].kind != "EOF":
        depth += (tokens[index].value == opening) - (tokens[index].value == closing)
        index += 1
        if not depth:
            return index
    raise CppDiagnostic("cpp.unsupported.syntax", "expected '" + closing + "' in a function-try-block", tokens[index].coord)


def _handler(parser, exception, coord, parameters):
    """The condition of one handler, None for `...`, and its body."""
    parser._expect("(")
    parent = parser.scope
    parser.scope = Scope(parent)
    parser.scope.forbidden_redeclarations = parameters
    parser.lifetimes.enter()
    try:
        items, condition = [], None
        begin = call("__pcc_cxx_begin_catch", [_id(exception, coord)], coord)
        caught = _id(exception + "_object", coord)
        end = parser.lifetimes.register_call("__pcc_cxx_end_catch", coord)
        if not parser._accept("..."):
            name, dtype = _exception_declaration(parser, coord)
            matched = call("__pcc_cxx_match", [_id(exception, coord), record(
                parser, dtype.referent if isinstance(dtype, ReferenceType) else dtype, coord)], coord)
            condition = c_ast.BinaryOp("!=", c_ast.Assignment("=", caught, matched, coord),
                                       c_ast.Constant("int", "0", coord), coord)
            items = _parameter(parser, name, dtype, caught, coord)
        parser._expect(")")
        body = parser._block(new_scope=False)
        cleanup = parser.lifetimes.current_cleanup(coord)
    finally:
        parser.lifetimes.leave()
        parser.scope = parent
    return condition, c_ast.Compound([begin, end, *items, body, *cleanup], coord)


def _exception_declaration(parser, coord):
    dtype = parser._type()
    name, dtype = parser._parameter_declarator(dtype)
    if function_type(dtype):
        dtype = PointerType(dtype)
    elif array_type(dtype):
        dtype = PointerType(dtype.element)
    if isinstance(dtype, ReferenceType):
        if dtype.rvalue:
            raise CppDiagnostic("cpp.invalid-exception-type", "a handler cannot catch by rvalue reference", coord)
        if is_class_type(dtype.referent):
            # [except.handle]/2: a reference binds the complete base
            # subobject. No instance of the abstract class is created.
            require_complete(dtype.referent, coord)
        else:
            _object_type(parser, dtype.referent, coord, "caught")
    else:
        _object_type(parser, dtype, coord, "caught")
    return name, dtype


def _parameter(parser, name, dtype, caught, coord):
    """The declaration of a handler's parameter, initialized from the exception object."""
    from pcc.frontends.cpp.heap_allocation import _cast
    from pcc.frontends.cpp.parser import Expression
    referent = dtype.referent if isinstance(dtype, ReferenceType) else dtype
    if name is None and not (is_class_type(dtype)):
        return []
    spelled = "<exception>" if name is None else name.value
    symbol = Symbol(spelled, "value", coord if name is None else name.coord, dtype=dtype,
                    c_name=parser._local_projection_name("exception" if name is None else spelled))
    if name is not None:
        symbol = parser.scope.declare(symbol)
    symbol.initialization_complete = True
    symbol.jump_entry = "initialized"
    typed = _cast(parser, caught, PointerType(referent), coord)
    if isinstance(dtype, ReferenceType):
        return [parser._decl(symbol.c_name, dtype, coord, typed)]
    value = Expression(c_ast.UnaryOp("*", typed, coord), dtype, True)
    if not is_class_type(dtype):
        return [parser._decl(symbol.c_name, dtype, coord, parser._convert(value, dtype, coord))]
    # [except.terminate]/1.1: an exception from this copy terminates the program.
    storage = Expression(c_ast.UnaryOp("&", _id(symbol.c_name, coord), coord), PointerType(unqualified(dtype)))
    copy = _construct(parser, value, unqualified(dtype), storage, coord)
    if isinstance(copy, c_ast.FuncCall):
        parser.terminating_calls.add(copy)
    items = [parser._decl(symbol.c_name, unqualified(dtype), coord), copy]
    parser.lifetimes.register(parser, symbol)
    return items + parser.lifetimes.take_marks()


def finish(parser, unit):
    """Declare the runtime, and tell the code generator which calls can throw."""
    from pcc.frontends.c.codegen.c_unwind import Unwinding
    if parser.exception_types is not None:
        unit.ext[:0] = parser.exception_types.declarations(unit)
    if available(parser.types.target_triple):
        unit.unwinding = Unwinding(parser.terminating_calls, parser.nonthrowing_functions | set(NONTHROWING))
    return unit


def parse_operator(parser):
    """`noexcept ( expression )`, N4659 [expr.unary.noexcept]: whether the unevaluated expression cannot throw."""
    token = parser._expect("noexcept")
    if parser.parsing_template or parser.template_function is not None:
        unsupported(token.coord, "the noexcept operator in this template definition is not implemented")
    parser._expect("(")
    parser.unevaluated_depth += 1
    try:
        expression = parser._expression()
        node, throws = expression.node, False
        if is_class_type(expression.dtype) and not expression.lvalue and expression.xvalue_object is None:
            # The operand is a full-expression, so its destructor counts.
            throws = not unqualified(expression.dtype).definition.destructor_nonthrowing
        from pcc.frontends.cpp.class_result_guards import pending_node
        if pending_node(node):
            from pcc.frontends.cpp.parser import Expression
            result = Expression(_id("result", token.coord), PointerType(unqualified(expression.dtype)))
            node = node.emit_into(parser, result, token.coord)
    finally:
        parser.unevaluated_depth -= 1
    parser._expect(")")
    pending = [node]
    while pending and not throws:
        node = pending.pop()
        if isinstance(node, c_ast.FuncCall):
            throws = not _declared_nonthrowing(parser, node.name)
        pending.extend(child for _name, child in node.children())
    return parser._enum_constant_projection("bool", int(not throws), token.coord)


def _declared_nonthrowing(parser, callee):
    """Unlike `_nonthrowing_callee`, this admits only the library functions that compilers know as builtins."""
    if any(callee is entry for entry in parser.nonthrowing_entries):
        return True  # Every overrider makes the promise of the function that it overrides.
    return isinstance(callee, c_ast.ID) and (
        callee.name in parser.nonthrowing_functions or callee.name in ("memcpy", "memmove", "memset", "memcmp", "strlen")
        or callee.name.startswith(("__builtin_", "__atomic_", "__sync_")))


def _nonthrowing_callee(parser, callee):
    if not isinstance(callee, c_ast.ID):
        return False
    return (callee.name in parser.nonthrowing_functions or callee.name in NONTHROWING
            or callee.name.startswith(("__builtin_", "__atomic_", "__sync_")))


def calls_nonthrowing(parser, body):
    """Whether every call in this statement names a function that is declared not to throw."""
    pending = [body]
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.FuncCall) and not _nonthrowing_callee(parser, node.name):
            return False
        if not isinstance(node, c_ast.UnwindRegion):
            pending.extend([child for _name, child in node.children()])
    return True
