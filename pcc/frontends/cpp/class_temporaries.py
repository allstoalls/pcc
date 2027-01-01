"""Temporary objects of classes that have a destructor or a copy of their own.

N4659 [class.temporary]/2,4, [dcl.init.ref]/5, [over.match.copy]. The object of
a class prvalue that a `const T &` parameter binds, that a member function is
called on, or that nothing uses gets storage around the full-expression. It is
constructed where the expression needs it. When the full-expression ends, the
destructors run in the reverse order of the constructions.

An operand of `&&`, `||` or `?:` that is not evaluated constructs nothing, so
such an object has a flag. A full-expression that has no owner here, such as a
default argument, is diagnosed. Trivially copied classes need none of this;
class_values owns them.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.class_result_guards import pending_node
from pcc.frontends.cpp.class_values import trivially_copied
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import ConstType, PointerType, ReferenceType, array_type, function_type, unqualified

ALWAYS, SOMETIMES, REPEATED = 0, 1, 2


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.class-temporaries", message, coord)


class FullExpression:
    """The temporaries of the statement that the parser reads."""

    def __init__(self):
        self.objects = {}  # The construction statement of each symbol.


def _copied_to_functions(parser):
    """Whether the nodes being bound are a default that several functions copy."""
    binding = getattr(parser, "default_argument_binding", None)
    if binding is not None and not binding.at_call:
        binding.owns_objects = True  # Each call binds this default again.
    return getattr(parser, "default_initializer_receivers", None) is not None


def materialize(parser, expression, coord):
    """The object that holds a class prvalue, and the statement that constructs it."""
    from pcc.frontends.cpp.class_result_lifetimes import construct
    from pcc.frontends.cpp.parser import Expression
    owner = parser.full_expression
    evaluated = not parser.unevaluated_depth
    if evaluated and (owner is None or _copied_to_functions(parser)):
        unsupported(coord, "a class temporary here has no full-expression that destroys it")
    dtype = unqualified(expression.dtype)
    symbol = Symbol("<temporary>", "value", coord, dtype=dtype,
                    c_name=parser._fresh_projection_name("__pcc_cpp_temporary_"))
    address = Expression(c_ast.UnaryOp("&", c_ast.ID(symbol.c_name, coord), coord), PointerType(dtype))
    construction = c_ast.Compound([construct(parser, expression, dtype, address, coord)], coord)
    if evaluated:
        own(parser, construction, symbol)
    held = Expression(c_ast.ID(symbol.c_name, coord), dtype, True, discarded_known=True)
    held.materialized = True
    return held, construction


def own(parser, construction, symbol):
    """The full-expression destroys `symbol` after `construction` made it."""
    if parser.unevaluated_depth:
        return
    owner = parser.full_expression
    if owner is None or _copied_to_functions(parser):
        unsupported(symbol.coord, "a class temporary here has no full-expression that destroys it")
    owner.objects[construction] = symbol
    parser.open_temporaries[construction] = symbol


def through_object(parser, expression, coord, use):
    """`use` the object of a class prvalue inside its full-expression."""
    held, construction = materialize(parser, expression, coord)
    held.rvalue_object = True
    if expression.constant_object:
        held.dtype = ConstType(held.dtype)
    return after(parser, construction, use(held), coord)


def after(parser, statement, result, coord):
    """`result`, evaluated after `statement`, which constructs the object it uses."""
    from pcc.frontends.cpp.class_result_calls import CallResultPlan
    # Both a temporary receiver and a captured right operand can precede
    # a call returning a class. Preserve the destination and cleanup plan
    # until the full-expression supplies storage for the returned object.
    if isinstance(result.node, CallResultPlan):
        result.node.preparation.insert(0, statement)
        return result
    if pending_node(result.node):
        unsupported(coord, "this use of a class temporary is not implemented")
    from pcc.frontends.cpp.assignment_results import lvalue
    from pcc.frontends.cpp.constants import unmodeled
    from pcc.frontends.cpp.parser import Expression
    if result.xvalue_object is not None and is_class_type(result.dtype):
        from pcc.frontends.cpp.references import object_of_xvalue, xvalue
        return xvalue(after(parser, statement, object_of_xvalue(result), coord), coord)
    if result.assignment_result and is_class_type(result.dtype):
        result = lvalue(parser, result, coord)
    fact = unmodeled(unqualified(result.dtype), "use of a class temporary", coord)
    # A data member of a prvalue is an xvalue ([expr.ref]/4.2), which gives
    # its value here. A reference member and a function result can be lvalues.
    from pcc.frontends.cpp.references import xvalue
    expiring = isinstance(result.node, c_ast.StructRef)
    in_place = array_type(result.dtype) or is_class_type(result.dtype) and not trivially_copied(result.dtype)
    if not result.lvalue or expiring and not in_place:
        return Expression(c_ast.StmtExpr(c_ast.Compound([statement, result.node], coord), coord),
                          unqualified(result.dtype), null_pointer=False, constant_fact=fact)
    node = result.node
    address = (node.expr if isinstance(node, c_ast.UnaryOp) and node.op == "*"
               else c_ast.UnaryOp("&", node, coord))
    body = c_ast.StmtExpr(c_ast.Compound([statement, address], coord), coord)
    no_fetch = is_class_type(result.dtype)
    referred = Expression(c_ast.UnaryOp("*", body, coord), result.dtype, True, discarded_known=no_fetch,
                          discarded_node=body if no_fetch else None, constant_fact=fact)
    return xvalue(referred, coord) if expiring else referred


SelectedObject = object()  # `c ? S().a : S().b`: a condition selects which temporary object there is.


def kept_object(expression, coord):
    """What makes the temporary object of this expression, the reference that it binds, and what names the part."""
    if expression.temporary_object is SelectedObject:
        unsupported(coord, "the life of a temporary object that a condition selects cannot be extended yet")
    return expression.temporary_object


def keep_object(result, expression, use, coord):
    """Let a local reference that binds `result`, a part of the object of `expression`, extend that object's life.

    `use` names the part again for the object that the block then owns ([class.temporary]/6).
    """
    from pcc.frontends.cpp.references import xvalue
    from pcc.frontends.cpp.types import RvalueReferenceType
    if expression.temporary_object is not None:
        operand, inner, named = kept_object(expression, coord)
    elif is_class_type(expression.dtype) and not expression.lvalue and expression.xvalue_object is None:
        operand, inner, named = expression, RvalueReferenceType(expression.dtype), lambda held: held
    else:
        return

    def part(held):
        whole = named(held)
        return use(whole if whole.xvalue_object is not None else xvalue(whole, coord))

    result.temporary_object = operand, inner, part


def extended(parser, expression, reference, coord):
    """The temporary object that a local reference binds, and its statements.

    The enclosing block destroys it. An expression that the reference binds
    directly stays as it is.
    """
    from pcc.frontends.cpp.class_result_lifetimes import initialize_local
    from pcc.frontends.cpp.class_result_prvalues import converted
    from pcc.frontends.cpp.inheritance import derived_to_base
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.conversion_functions import converted as converted_scalar
    referent = unqualified(reference.referent)
    if expression.temporary_object is not None:
        operand, inner, use = kept_object(expression, coord)
        held, before = extended(parser, operand, inner, coord)
        expression, statements = extended(parser, use(held), reference, coord)
        return expression, [*before, *statements]
    expression = converted_scalar(parser, expression, referent, coord)
    dtype = unqualified(expression.dtype)
    if not pending_node(expression.node):
        held = _extended_value(parser, expression, referent, coord)
        if held is not None:
            return held
        if not converts(dtype, referent, expression.lvalue, parser.types, expression.null_pointer):
            return _extended_scalar(parser, expression, reference, coord)
        expression = converted(parser, referent, [parser._decay_array(expression)], coord, copy_initialization=True)
        dtype = referent
    elif not (dtype is referent or derived_to_base(dtype, referent)):
        return expression, []
    symbol = Symbol("<temporary>", "value", coord, dtype=dtype,
                    c_name=parser._fresh_projection_name("__pcc_cpp_temporary_"))
    statements = initialize_local(parser, symbol, expression, coord)
    parser.lifetimes.register(parser, symbol)
    held = Expression(c_ast.ID(symbol.c_name, coord), dtype, True, discarded_known=True)
    held.materialized = True
    return held, statements


def _extended_value(parser, expression, referent, coord):
    """The object of a class prvalue that is a C value, and its declaration, or None. It needs no destructor."""
    from pcc.frontends.cpp.class_values import available
    from pcc.frontends.cpp.empty_values import empty_value
    from pcc.frontends.cpp.inheritance import derived_to_base
    from pcc.frontends.cpp.parser import Expression
    dtype = unqualified(expression.dtype)
    if (expression.lvalue or expression.xvalue_object is not None or expression.assignment_result
            or not is_class_type(dtype) or not (dtype is referent or derived_to_base(dtype, referent))
            or not (available(parser, dtype) or empty_value(dtype))):
        return None
    if getattr(expression, "holds_temporaries", False):
        unsupported(coord, "a reference to an object whose std::initializer_list member has temporaries is not implemented")
    name = parser._fresh_projection_name("__pcc_cpp_temporary_")
    held = Expression(c_ast.ID(name, coord), dtype, True, discarded_known=True)
    held.materialized = True
    return held, [parser._decl(name, dtype, coord, end_value(parser, expression.node, dtype, coord))]


def _extended_scalar(parser, expression, reference, coord):
    """[dcl.init.ref]/5.2.2: a scalar that is no lvalue of the referent's type gets an object."""
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.bit_fields import referred_value
    from pcc.frontends.cpp.references import conversion_rank, direct_binding, referred_object
    referent, expression = unqualified(reference.referent), referred_value(expression, reference)
    if (is_class_type(referent) or is_class_type(expression.dtype) or expression.assignment_result
            or referred_object(expression, reference) is not expression
            or direct_binding(expression, ReferenceType(reference.referent))
            or conversion_rank(expression.dtype, reference, expression.lvalue, parser.types,
                               expression.null_pointer) is None):
        return expression, []
    name = parser._fresh_projection_name("__pcc_cpp_temporary_")
    value = end_value(parser, parser._convert(expression, referent, coord), referent, coord)
    held = Expression(c_ast.ID(name, coord), referent, True)
    held.materialized = True
    return held, [parser._decl(name, referent, coord, value)]


def bound_argument(parser, argument, referent, coord):
    """The object and construction of an argument that a reference to `referent` binds, or None."""
    from pcc.frontends.cpp.class_result_prvalues import converted
    from pcc.frontends.cpp.references import xvalue
    source = None
    if pending_node(argument.node):
        convertible = converts(argument.dtype, referent, False, parser.types)
        held, source = materialize(parser, argument, coord)
        if not convertible:
            return held, source
        argument = xvalue(held, coord)
    elif not takes(argument, referent, parser.types):
        return None
    held, construction = materialize(parser, converted(parser, referent, [parser._decay_array(argument)], coord,
                                                       copy_initialization=True), coord)
    return held, construction if source is None else c_ast.Compound([source, construction], coord)


def _deduced(template, source, lvalue, types, array=None):
    """The specialization of a constructor template for one argument of type `source`, or None.

    `array` is the array or function type that a reference parameter sees instead.
    """
    from pcc.frontends.cpp.sema import function_specialization
    from pcc.frontends.cpp.templates import deduce, names_member_types
    try:
        bindings = deduce(template, [source], None, types, lvalues=[lvalue], arrays=[array],
                          omitted_arguments=len(template.parameters) > 1)
        if bindings is None or not names_member_types(template, bindings):
            return None
        return function_specialization(template, bindings)
    except CppDiagnostic as error:
        if error.code.startswith("cpp.unsupported."):
            raise
        return None  # [temp.deduct]/8


def converts(source, destination, lvalue, types, null_pointer=False):
    """[over.best.ics]/4, [over.match.copy]: a converting constructor takes the argument.

    Its own parameter gets a standard conversion only.
    """
    from pcc.frontends.cpp.array_references import ArrayArgument, separate, source_type
    from pcc.frontends.cpp.constructor_lists import converting_candidates
    from pcc.frontends.cpp.constructors import is_copy_constructor
    from pcc.frontends.cpp.inheritance import derived_to_base
    from pcc.frontends.cpp.parameter_packs import expanded
    from pcc.frontends.cpp.references import conversion_rank, value_conversion_rank
    destination = unqualified(destination)
    if array_type(source) or function_type(source):
        source = ArrayArgument(source, lvalue)
    array_lvalue = lvalue or getattr(source, "array", None) is not None and source.lvalue
    (source,), (array,) = separate([source])
    if (not is_class_type(destination) or unqualified(source) is destination
            or is_class_type(source) and derived_to_base(source, destination)):
        return False
    complete_layout = getattr(destination, "complete_layout", None)
    if not destination.complete and complete_layout is not None:
        complete_layout(None)
    if destination.definition is None or not destination.complete:
        return False
    for constructor in expanded(converting_candidates(destination.definition.constructors), [source]).overloads:
        if not constructor.parameters or is_copy_constructor(constructor, destination):
            continue
        defaults = getattr(constructor, "default_arguments", ())
        if len(constructor.parameters) > 1 and (len(defaults) != len(constructor.parameters)
                                                or any(value is None for value in defaults[1:])):
            continue
        if constructor.template_parameters:
            constructor = _deduced(constructor, source, array_lvalue, types, array)
            if constructor is None:
                continue
        first = constructor.parameters[0]
        if isinstance(first, ReferenceType):
            offered = source_type(source, array, first)
            rank = conversion_rank(offered, first, lvalue if offered is source else array_lvalue, types, null_pointer,
                                   user_conversions=False)
        else:
            rank = value_conversion_rank(source, first, types, null_pointer, user_conversions=False)
        if rank is not None:
            return True
    return False


def takes(expression, destination, types):
    """Whether a converting constructor of `destination` takes this expression."""
    from pcc.frontends.cpp.array_references import argument_type
    return converts(argument_type(expression), destination, expression.lvalue, types, expression.null_pointer)


def end_statement(parser, node, coord):
    """The statement `node`, followed by the destruction of its temporaries."""
    constructed = _constructed(parser, node)
    if not constructed:
        return node
    storage, cleanup = _objects(parser, constructed, coord)
    return c_ast.Compound([*storage, node, *cleanup], coord)


def end_discarded(parser, node, coord):
    """As end_statement, where C needs an expression."""
    statement = end_statement(parser, node, coord)
    return node if statement is node else c_ast.StmtExpr(statement, coord)


def end_value(parser, node, dtype, coord):
    """The C value of a full-expression, which outlives its temporaries."""
    constructed = _constructed(parser, node)
    if not constructed:
        return node
    storage, cleanup = _objects(parser, constructed, coord)
    name = parser._fresh_projection_name("__pcc_cpp_value_")
    value = parser._decl(name, dtype if isinstance(dtype, ReferenceType) else unqualified(dtype), coord, node)
    return c_ast.StmtExpr(c_ast.Compound([*storage, value, *cleanup, c_ast.ID(name, coord)], coord), coord)


def _objects(parser, constructed, coord):
    """Declarations for the storage, and the destructor calls in reverse order.

    An exception destroys the objects that are complete when it is thrown.
    """
    from pcc.frontends.cpp.lifetimes import destruction, selected_destructor
    storage, cleanup, regions = [], [], []
    for construction, symbol, frequency in constructed:
        storage.append(parser._decl(symbol.c_name, symbol.dtype, coord))
        destructor = selected_destructor(parser, symbol)
        if destructor is None:
            continue

        def destroy(flag=None):
            call = destruction(parser, symbol, destructor, coord)
            return call if flag is None else c_ast.If(c_ast.ID(flag, coord), call, None, coord)
        flag = None
        if frequency == SOMETIMES:
            flag = parser._fresh_projection_name("__pcc_cpp_constructed_")
            storage.append(parser._decl(flag, "int", coord, c_ast.Constant("int", "0", coord)))
            construction.block_items.append(c_ast.Assignment(
                "=", c_ast.ID(flag, coord), c_ast.Constant("int", "1", coord), coord))
        region = c_ast.UnwindRegion(destroy(flag), flag is not None, coord)
        if flag is None:
            construction.block_items.append(c_ast.UnwindArm(region, coord))
        regions.append(region)
        cleanup.insert(0, c_ast.UnwindLeave(region, destroy(flag), coord))
    return storage + regions, cleanup


def _constructed(parser, root):
    """The temporaries of this tree in evaluation order.

    A construction that a repeated parse or an unevaluated operand left behind
    is not in the tree and needs no storage.
    """
    owner = parser.full_expression
    if owner is None or not owner.objects:
        return []
    found, pending = [], [(root, ALWAYS, False)]
    while pending:
        node, frequency, finished = pending.pop()
        if finished:
            symbol = owner.objects.pop(node, None)
            if symbol is None or frequency == REPEATED:
                unsupported(node.coord, "a class temporary that is constructed more than once is not implemented")
            del parser.open_temporaries[node]
            found.append((node, symbol, frequency))
            continue
        if node in parser.open_temporaries or any(node is item for item, _, _ in found):
            pending.append((node, frequency, True))
        operands = [(child, max(frequency, _frequency(node, name)), False) for name, child in node.children()]
        if isinstance(node, c_ast.Assignment) and all(_holds(owner, child) for child, _, _ in operands):
            unsupported(node.coord, "class temporaries on both sides of an assignment are not implemented")
        pending.extend(reversed(operands))
    return found


def _holds(owner, root):
    pending = [root]
    while pending:
        node = pending.pop()
        if node in owner.objects:
            return True
        pending.extend(child for _, child in node.children())
    return False


def _frequency(node, name):
    """How often this operand is evaluated when `node` is."""
    if isinstance(node, (c_ast.For, c_ast.While, c_ast.DoWhile, c_ast.Switch)):
        return REPEATED
    if (isinstance(node, c_ast.BinaryOp) and node.op in ("&&", "||") and name == "right"
            or isinstance(node, (c_ast.TernaryOp, c_ast.If)) and name != "cond"):
        return SOMETIMES
    return ALWAYS
