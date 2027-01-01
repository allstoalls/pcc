"""Class values whose copies are trivial, as C structure and union values.

N4659 [class.copy.ctor]/11, [class.temporary], [dcl.init], [expr.ass].
Itanium ABI 3.1.1: a class with a trivial copy constructor and destructor is
passed and returned as the C aggregate with the same members. A class belongs
here when each copy and move constructor that is not deleted is trivial, there
is one, its destructor is trivial, and its bases and members are of this kind
too. An empty class has no C counterpart of the same size and stays outside.

The object of a class prvalue is created where the value is needed: in the
declared object, the parameter or the returned object ([dcl.init]/17.6.1). A
member of a prvalue is named through one temporary object that holds it. When
the result could refer to that object, its storage belongs to the enclosing
block, which outlives the full-expression ([class.temporary]/4). Expressions
outside a block, such as default arguments, have no such storage, so such a
result is rejected there.

Template definitions keep their own owners. Classes with user-provided copies
or destructors use the separate class_result_* modules.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import ClassType, is_class_type
from pcc.frontends.cpp.constants import not_constant, operands_fact, unmodeled
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    ConstType, ReferenceType, array_type, function_type, is_enum_type, pointer_type, unqualified,
    volatile_qualified,
)


def trivially_copied(dtype):
    """A complete nonempty class that the target ABI copies as a C aggregate."""
    owner = unqualified(dtype)
    if not isinstance(owner, ClassType) or not owner.complete:
        return False
    from pcc.frontends.cpp.inheritance import is_empty_class
    return not is_empty_class(owner) and passed_by_value(owner.definition) and _whole_fields(owner.definition)


def passed_by_value(definition):
    """Itanium ABI 3.1.1: a copy or move constructor is not deleted, and each of these and the destructor is trivial."""
    from pcc.frontends.cpp.implicit_members import passing_functions
    if definition.calls_destructor():
        return False
    functions = passing_functions(definition)
    return functions is not None and functions.usable


def _whole_fields(definition):
    """Whether the C record has each nonempty base as a field of its own type, and the class of each member too.

    The ABI classifies that field like the base. It would not do so with the
    bytes that stand for a base with a member of this class in its tail padding.
    """
    from pcc.frontends.cpp.base_layout import record
    from pcc.frontends.cpp.classes import element_class
    from pcc.frontends.cpp.inheritance import is_empty_class
    owners = [element_class(part.dtype) for part in (*definition.bases, *definition.members)]
    if any([specifier.virtual for specifier in definition.bases]) or not all(
            [owner is None or _whole_fields(owner.definition) for owner in owners]):
        return False
    if not definition.bases or not definition.members and all(
            [is_empty_class(specifier.dtype) for specifier in definition.bases]):
        return True
    laid_out = record(definition.dtype, definition.layout_types, definition.dtype.coord)
    if laid_out.padding and not definition.layout_types.target_triple.startswith(("arm64", "aarch64")):
        return False  # The x86-64 ABI does not classify the bytes between two fields.
    return bool(definition.members or laid_out.bases) and not any(base.opaque for base in laid_out.bases)


def declares_move_assignment(definition):
    """[class.copy.ctor]/6: this deletes the implicit copy constructor."""
    group = definition.scope.names.get("operator=")
    if group is None:
        return False
    first = [method.parameters[0] for method in group.overloads if method.parameters]
    return any(isinstance(dtype, ReferenceType) and dtype.rvalue
               and unqualified(dtype.referent) is unqualified(definition.dtype) for dtype in first)


def available(parser, dtype):
    from pcc.frontends.cpp.references import ordinary_class_result_context
    return ordinary_class_result_context(parser) and trivially_copied(dtype)


def same_class_value(parser, expression, dtype, *, direct=False):
    """The C value that initializes a `dtype` object as a structure copy, or None."""
    value = _same_class(parser, expression, dtype)
    if value is not None and (expression.lvalue or expression.xvalue_object is not None or expression.assignment_result
                              or unqualified(expression.dtype) is not unqualified(dtype)):  # [dcl.init]/17.6.1
        # A constructor such as `template<class U> T(U &&)` can fit the operand better than the implicit copy.
        from pcc.frontends.cpp.implicit_members import copying_constructors
        if copying_constructors(parser, dtype, expression, expression.node.coord, direct=direct) is not None:
            return None
    return value


def _same_class(parser, expression, dtype):
    if not is_class_type(expression.dtype) or not available(parser, dtype):
        return None
    if unqualified(expression.dtype) is unqualified(dtype):
        return expression.node
    from pcc.frontends.cpp.inheritance import base_subobject, derived_to_base, require_accessible_base
    source, owner = expression.xvalue_object or expression, unqualified(dtype)
    if not derived_to_base(source.dtype, owner) or not source.lvalue and not trivially_copied(source.dtype):
        return None
    # [class.copy.ctor]: the implicit copy of a derived object reads its base subobject.
    coord = expression.node.coord
    require_accessible_base(parser.scope, unqualified(source.dtype), owner, coord)
    if source.lvalue:
        return base_subobject(parser, source, owner, coord).node
    held = c_ast.ID(parser._fresh_projection_name("__pcc_cpp_derived_"), coord)
    part = base_subobject(parser, type(source)(held, unqualified(source.dtype), True), owner, coord)
    return c_ast.StmtExpr(c_ast.Compound(
        [parser._decl(held.name, unqualified(source.dtype), coord, source.node), part.node], coord), coord)


def may_refer_to_object(dtype):
    """Whether a value of this type can hold the address of a temporary."""
    dtype = unqualified(dtype)
    while array_type(dtype):
        dtype = unqualified(dtype.element)
    if is_class_type(dtype):
        return any(may_refer_to_object(part.dtype) for part in (*dtype.definition.members, *dtype.definition.bases))
    return pointer_type(dtype) or isinstance(dtype, ReferenceType)


def full_expression_storage(parser):
    """The block's declarations for temporaries of the expression being parsed, or None."""
    if parser.unevaluated_depth:
        return []
    default = getattr(parser, "default_argument_binding", None)
    if getattr(parser, "default_initializer_receivers", None) is not None:
        return None  # These nodes are copied to other functions.
    if default is not None and not default.at_call:
        parser.position_used = True  # Bind this default for each call, which then owns the storage.
        return []
    return parser.temporary_storage


def _temporary_fact(expression, dtype, coord):
    """The value read from a class prvalue, which can itself be a constant."""
    return operands_fact(dtype, (expression.constant_fact,), "use of a class temporary", coord)


def through_temporary(parser, expression, coord, use):
    """`use` the object that holds a class prvalue; return the prvalue result, or the xvalue of a class object."""
    from pcc.frontends.cpp.references import object_of_xvalue, xvalue
    expiring = []

    def named(held):
        result = use(held)
        if result.xvalue_object is None or not is_class_type(result.dtype):
            return result
        expiring.append(result)
        return object_of_xvalue(result)

    result = _through_temporary(parser, expression, coord, named)
    return xvalue(result, coord) if expiring and result.xvalue_object is None else result


def _through_temporary(parser, expression, coord, use):
    from pcc.frontends.cpp.parser import Expression
    if expression.assignment_result:
        from pcc.frontends.cpp.assignment_results import lvalue
        return use(lvalue(parser, expression, coord))
    name = parser._fresh_projection_name("__pcc_cpp_temporary_")
    declaration = parser._decl(name, expression.dtype, coord, expression.node)
    dtype = ConstType(expression.dtype) if expression.constant_object else expression.dtype
    held = Expression(c_ast.ID(name, coord), dtype, True, discarded_known=True)
    held.rvalue_object = True
    result = use(held)
    from pcc.frontends.cpp.empty_values import empty_value
    if getattr(expression, "list_value", None) is not None and empty_value(expression.dtype):
        # `T()` and `T{}` of an empty class evaluate nothing.
        fact = result.constant_fact
    else:
        fact = _temporary_fact(expression, unqualified(result.dtype), coord)
    # A data member's own value was stored before the temporary existed. Any
    # other result may be an address inside the temporary.
    member_value = isinstance(result.node, c_ast.StructRef) and not array_type(result.dtype)
    dtype = unqualified(result.dtype)
    from pcc.frontends.cpp.class_result_calls import CallResultPlan
    planned = isinstance(result.node, CallResultPlan)
    if not member_value and (planned or result.lvalue or may_refer_to_object(result.dtype)):
        storage = full_expression_storage(parser)
        if storage is None or result.assignment_result:
            raise CppDiagnostic("cpp.unsupported.class-temporaries",
                                "a result that can refer to a class temporary requires its full-expression lifetime",
                                coord)
        storage.append(parser._decl(name, unqualified(expression.dtype), coord))
        store = c_ast.Assignment("=", c_ast.ID(name, coord), expression.node, coord)
        if planned:
            result.node.preparation.insert(0, store)
            return result
        if not result.lvalue:
            return value(c_ast.StmtExpr(c_ast.Compound([store, result.node], coord), coord), dtype, coord)
        node = result.node
        address = (node.expr if isinstance(node, c_ast.UnaryOp) and node.op == "*"
                   else c_ast.UnaryOp("&", node, coord))
        body = c_ast.StmtExpr(c_ast.Compound([store, address], coord), coord)
        referred = Expression(c_ast.UnaryOp("*", body, coord), result.dtype, True,
                              discarded_known=is_class_type(dtype), discarded_node=body if is_class_type(dtype) else None,
                              constant_fact=fact)
        if isinstance(node, c_ast.StructRef):
            # [expr.ref]/4.2: a member of a prvalue is an xvalue; here it is an array.
            from pcc.frontends.cpp.references import xvalue
            return xvalue(referred, coord)
        return referred
    node = c_ast.StmtExpr(c_ast.Compound([declaration, result.node], coord), coord)
    return Expression(node, dtype, constant_fact=fact)


def temporary(parser, dtype, coord):
    """`T(arguments)` or `T{arguments}` as one initialized C object's value.

    A class that is not copied trivially gives a pending prvalue instead.
    """
    from pcc.frontends.cpp.constructors import parse_constructor_argument
    owner = _completed(dtype, coord)
    if not available(parser, owner):
        from pcc.frontends.cpp.class_result_prvalues import parse_prvalue
        from pcc.frontends.cpp.empty_values import temporary as empty_temporary
        return empty_temporary(parser, owner, coord) or parse_prvalue(parser, owner, coord)
    if parser._peek().value == "{":
        from pcc.frontends.cpp.initializers import parse_initializer_list
        return listed(parser, owner, parse_initializer_list(parser), coord)
    return from_arguments(parser, owner, parse_call_arguments(parser, parse_constructor_argument), coord)


def _completed(dtype, coord):
    owner = unqualified(dtype)
    complete_layout = getattr(owner, "complete_layout", None)
    if complete_layout is not None and not owner.complete:
        complete_layout(coord)
    return owner


def explicit_conversion(parser, dtype, expression, coord):
    """`static_cast<T>(expression)` or `(T)expression`: the value of `T(expression)` ([expr.static.cast]/4)."""
    from pcc.frontends.cpp.class_result_prvalues import construct
    from pcc.frontends.cpp.classes import require_complete
    from pcc.frontends.cpp.empty_values import empty_value
    owner = _completed(dtype, coord)
    require_complete(owner, coord)
    parser._require_value(expression, allow_class=True, object_address=is_class_type(expression.dtype))
    arguments = [parser._decay_array(expression)]
    if available(parser, owner) or empty_value(owner):
        return from_arguments(parser, owner, arguments, coord)
    return construct(parser, owner, arguments, coord)


def from_arguments(parser, owner, arguments, coord):
    """`owner(arguments)` of a class that is copied trivially."""
    from pcc.frontends.cpp.constructors import constructor_call
    from pcc.frontends.cpp.conversion_functions import argument
    from pcc.frontends.cpp.empty_values import copied as copied_empty, empty_value
    from pcc.frontends.cpp.inheritance import derived_to_base
    arguments = argument(parser, owner, arguments, coord, direct=True)
    definition = owner.definition
    if len(arguments) == 1 and empty_value(owner):
        copied = copied_empty(parser, arguments[0], owner, coord)
        if copied is not None:
            return copied
    name = parser._fresh_projection_name("__pcc_cpp_temporary_")
    initializer, statements = None, []
    if definition.constructors.overloads:
        copied = same_class_value(parser, arguments[0], owner, direct=True) if len(arguments) == 1 else None
        if copied is not None:
            return value(arguments[0].node, owner, coord)
        address = c_ast.UnaryOp("&", c_ast.ID(name, coord), coord)
        statements = [constructor_call(parser, owner, arguments, address, coord,
                                       initialization_kind="default" if arguments else "value",
                                       object_type=owner, temporaries=True, prvalue=True)]
    else:
        if arguments:
            copied = same_class_value(parser, arguments[0], owner, direct=True) if len(arguments) == 1 else None
            if copied is None and (empty_value(owner) or not (parser.cpp20 and definition.aggregate) and not any(
                    [derived_to_base(unqualified(argument.dtype), owner) for argument in arguments[:1]
                     if is_class_type(argument.dtype)])):
                raise CppDiagnostic("cpp.no-viable-overload",
                                    "no constructor of '" + owner.name + "' takes these arguments", coord)
            if copied is None:
                raise CppDiagnostic("cpp.unsupported.class-initialization",
                                    "this class has no constructor for a functional conversion", coord)
            return value(copied, owner, coord)
        from pcc.frontends.cpp.default_member_initializers import has_initializers, unsupported
        if has_initializers(definition):
            unsupported(coord)
        from pcc.frontends.cpp.classes import empty_list_initialize
        initializer = empty_list_initialize(owner, coord, scope=parser.scope)
    body = [parser._decl(name, owner, coord, initializer), *statements, c_ast.ID(name, coord)]
    return value(c_ast.StmtExpr(c_ast.Compound(body, coord), coord), owner, coord)


def listed(parser, owner, clauses, coord, *, copy_initialization=False):
    """The class prvalue that a braced list initializes ([dcl.init.list]/3)."""
    from pcc.frontends.cpp.braced_lists import initialized, list_element
    from pcc.frontends.cpp.designated_initializers import ordered
    from pcc.frontends.cpp.initializers import same_object
    clauses = ordered(clauses, owner)
    if list_element(owner) is not None:
        return initialized(parser, clauses, owner, coord)
    copied = same_object(clauses, owner)
    if copied is not None:
        return explicit_conversion(parser, owner, copied, coord)
    if not available(parser, owner):
        from pcc.frontends.cpp.class_result_prvalues import list_prvalue
        from pcc.frontends.cpp.empty_values import listed as empty_listed
        return empty_listed(parser, owner, clauses, coord,
                            copy_initialization=copy_initialization) or list_prvalue(parser, owner, clauses, coord, copy_initialization=copy_initialization)
    return constructed_from_list(parser, owner, clauses, coord, copy_initialization=copy_initialization)


def constructed_from_list(parser, owner, clauses, coord, *, copy_initialization=False):
    """The value of a class that C copies as a structure, or that is empty."""
    from pcc.frontends.cpp.constructor_lists import list_arguments
    from pcc.frontends.cpp.constructors import constructor_call
    name = parser._fresh_projection_name("__pcc_cpp_temporary_")
    initializer, statements = None, []
    from pcc.frontends.cpp.implicit_members import value_initializes
    if owner.definition.aggregate and not (not clauses.clauses and value_initializes(owner.definition)):
        from pcc.frontends.cpp.initializers import lower_aggregate_initializer
        from pcc.frontends.cpp.aggregate_construction import class_value, constructs
        from pcc.frontends.cpp.empty_values import element_conversion
        if constructs(owner, clauses):
            return class_value(parser, owner, clauses, coord)
        initializer = lower_aggregate_initializer(owner, clauses, parser.types, element_conversion(parser),
                                                  scope=parser.scope)
    else:
        arguments = list_arguments(parser, clauses)
        copied = same_class_value(parser, arguments[0], owner, direct=True) if len(arguments) == 1 else None
        if copied is not None:
            return value(copied, owner, coord)
        address = c_ast.UnaryOp("&", c_ast.ID(name, coord), coord)
        statements = [constructor_call(parser, owner, arguments, address, coord, direct_list=True,
                                       copy_initialization=copy_initialization,
                                       initialization_kind="default" if arguments else "value",
                                       object_type=owner, temporaries=True, prvalue=True)]
    body = [parser._decl(name, owner, coord, initializer), *statements, c_ast.ID(name, coord)]
    result = value(c_ast.StmtExpr(c_ast.Compound(body, coord), coord), owner, coord)
    if initializer is not None:
        result.list_value = clauses
    return result


def constructs(parser, expression, dtype):
    """Whether a constructor makes a `dtype` value from the operand that same_class_value does not take.

    It converts the operand, or is a better match than the implicit copy of this class or of its base.
    """
    from pcc.frontends.cpp.class_temporaries import takes
    from pcc.frontends.cpp.inheritance import is_proper_base
    owner = unqualified(dtype)
    if is_class_type(expression.dtype) and (
            unqualified(expression.dtype) is owner or is_proper_base(owner, expression.dtype)):
        return available(parser, owner)
    return takes(expression, owner, parser.types)


def converted_value(parser, expression, dtype, coord):
    """[over.match.copy]: the value that a constructor makes, or None."""
    from pcc.frontends.cpp.constructors import constructor_call
    from pcc.frontends.cpp.references import ordinary_class_result_context
    from pcc.frontends.cpp.empty_values import left_out
    owner = unqualified(dtype)
    if (not available(parser, owner) and not (ordinary_class_result_context(parser) and left_out(parser, owner, coord))
            or not constructs(parser, expression, owner)):
        return None
    name = parser._fresh_projection_name("__pcc_cpp_temporary_")
    call = constructor_call(parser, owner, [parser._decay_array(expression)],
                            c_ast.UnaryOp("&", c_ast.ID(name, coord), coord), coord,
                            copy_initialization=True, object_type=owner, temporaries=True, prvalue=True)
    return c_ast.StmtExpr(c_ast.Compound([parser._decl(name, owner, coord), call, c_ast.ID(name, coord)], coord), coord)


def value(node, dtype, coord):
    from pcc.frontends.cpp.parser import Expression
    return Expression(node, dtype, constant_fact=unmodeled(dtype, "class value", coord))


def parse_call_arguments(parser, parse_argument):
    parser._expect("(")
    arguments = []
    if not parser._accept(")"):
        while True:
            arguments.append(parse_argument(parser))
            if parser._accept(")"):
                break
            parser._expect(",")
    return arguments


def copy_initialize_local(parser, symbol, equals):
    """`= value` or `(value)` of a class without constructors, or raise.

    Returns the C initializer, or the statements that construct the object.
    """
    start = equals if equals is not None else parser._expect("(")
    if start.value == "(":
        from pcc.frontends.cpp.constructors import _function_declaration_ahead
        if _function_declaration_ahead(parser):
            raise CppDiagnostic("cpp.unsupported.block-function-declarations",
                                "function declaration ambiguity is not object construction", start.coord)
    if start.value == "(" and parser._peek().value == "{":
        from pcc.frontends.cpp.braced_lists import braced, parse_argument
        from pcc.frontends.cpp.implicit_members import listed_object
        expression = listed_object(parser, symbol.dtype, parse_argument(parser), start.coord)
        parser._expect(")")
        if braced(expression.dtype):
            return _constructed_local(parser, symbol, expression, equals)
        return copy_initialize(parser, symbol, expression, start, equals)
    expression = parser._expression()
    if start.value == "(":
        parser._expect(")")
    return copy_initialize(parser, symbol, expression, start, equals)


def copy_initialize(parser, symbol, expression, start, equals):
    """The same with the value that has been parsed."""
    from pcc.frontends.cpp.conversion_functions import converted
    expression = converted(parser, expression, unqualified(symbol.dtype), start.coord, direct=equals is None)
    from pcc.frontends.cpp.class_result_guards import pending_node
    if pending_node(expression.node):
        from pcc.frontends.cpp.class_result_lifetimes import initialize_local
        parser._end_init_declarator()
        return initialize_local(parser, symbol, expression, symbol.coord)
    from pcc.frontends.cpp.empty_values import initializer
    value = same_class_value(parser, expression, symbol.dtype)
    if value is None:
        value = initializer(parser, expression, symbol.dtype)
    from pcc.frontends.cpp.class_temporaries import end_value
    if value is not None:
        return end_value(parser, value, symbol.dtype, start.coord)
    from pcc.frontends.cpp.inheritance import derived_to_base
    owner = unqualified(symbol.dtype)
    if unqualified(expression.dtype) is not owner and not derived_to_base(expression.dtype, owner):
        raise CppDiagnostic("cpp.unsupported.class-initialization",
                            "class copy/direct initialization is not implemented", start.coord)
    return _constructed_local(parser, symbol, expression, equals)


def _constructed_local(parser, symbol, argument, equals):
    """The statements that construct the object from one argument."""
    from pcc.frontends.cpp.class_temporaries import end_statement
    from pcc.frontends.cpp.constructors import constructor_call
    address = c_ast.UnaryOp("&", c_ast.ID(symbol.c_name, symbol.coord), symbol.coord)
    call = constructor_call(parser, unqualified(symbol.dtype), [argument], address, symbol.coord,
                            copy_initialization=equals is not None, object_type=symbol.dtype, temporaries=True)
    parser._end_init_declarator()
    symbol.initialization_complete, symbol.jump_entry = True, "initialized"
    return [parser._decl(symbol.c_name, symbol.dtype, symbol.coord), end_statement(parser, call, symbol.coord)]


def assigned_trivially(dtype):
    """[class.copy.assign]/9, plus /7.2: a const or reference member deletes assignment."""
    definition = unqualified(dtype).definition
    from pcc.frontends.cpp.defaulted_copies import copy_assignment_deleted, restricted
    if "operator=" in definition.scope.names or copy_assignment_deleted(definition) or restricted(definition, True):
        return False
    if definition.dtype.is_union:  # No member function takes part, so a member's other `operator=` does not matter.
        from pcc.frontends.cpp.implicit_members import trivially_copies
        return trivially_copies(definition, True)
    for member in definition.members:
        element = member.dtype
        while array_type(element):
            element = element.element
        if (isinstance(element, (ConstType, ReferenceType))
                or is_class_type(element) and not assigned_trivially(element)):
            return False
    return True


def _assigned_as_memory(owner):
    """Whether C assigns this class as its implicit copy assignment does.

    Its constructors and its destructor have no part in that.
    """
    from pcc.frontends.cpp.implicit_members import copies_memory
    from pcc.frontends.cpp.inheritance import is_empty_class
    if (owner.definition is None or not owner.complete or getattr(owner, "template_origin", None) is not None
            and getattr(owner, "instantiation", None) is None):
        return False
    return not is_empty_class(owner) and copies_memory(owner.definition, True)


def assign_list(parser, lhs, coord):
    """`lhs = {...}` ([expr.ass]/9.2): the list initializes an aggregate or is the argument of an `operator=`."""
    from pcc.frontends.cpp.braced_lists import initialized, parse_argument
    from pcc.frontends.cpp.references import ordinary_class_result_context
    owner = unqualified(lhs.dtype)
    ordinary = ordinary_class_result_context(parser)
    if array_type(owner):
        raise CppDiagnostic("cpp.array-not-assignable", "builtin array assignment is not permitted", coord)
    if not is_class_type(owner):
        if not ordinary or not lhs.lvalue:
            raise CppDiagnostic("cpp.unsupported.list-assignment",
                                "assignment from a braced list to this type is not implemented", coord)
        # [expr.ass]/9.1: `x = {v}` is `x = T{v}`.
        value = initialized(parser, parse_argument(parser).dtype.initializer, owner, coord)
        return parser._assignment_expression(lhs, value, coord)
    complete_layout = getattr(owner, "complete_layout", None)
    if complete_layout is not None and not owner.complete:
        complete_layout(coord)
    if not available(parser, owner) or not owner.definition.aggregate or not assigned_trivially(owner):
        from pcc.frontends.cpp.implicit_members import assignment_candidates
        from pcc.frontends.cpp.member_template_calls import call, has_templates
        from pcc.frontends.cpp.members import call_member
        from pcc.frontends.cpp.operators import assigned_in_order
        group = assignment_candidates(parser, owner) if ordinary else None
        if group is None and ordinary and assigned_trivially(owner):
            listed_value = initialized(parser, parse_argument(parser).dtype.initializer, owner, coord)
            return assign(parser, lhs, listed_value, coord)
        if group is not None and lhs.lvalue:
            use = call if has_templates(group) else call_member
            argument = _object_of_list(parser, lhs, group, parse_argument(parser), coord)
            return assigned_in_order(parser, lhs, argument, coord, lambda held: use(
                parser, group, parser._unary_expression("&", lhs, coord), [held], coord))
        raise CppDiagnostic("cpp.unsupported.list-assignment",
                            "assignment from a braced list to this class is not implemented", coord)
    return assign(parser, lhs, temporary(parser, owner, coord), coord)


def _object_of_list(parser, lhs, group, argument, coord):
    """[expr.ass]/1: the object that the selected `operator=` gets, if it is initialized before `lhs` is evaluated."""
    from pcc.frontends.cpp.braced_lists import initialized
    from pcc.frontends.cpp.member_template_calls import selected_member
    from pcc.frontends.cpp.operators import _observable
    if not _observable(lhs.node, getattr(parser.this_symbol, "c_name", None)):
        return argument
    parameter, = selected_member(
        parser, group, parser._unary_expression("&", lhs, coord), [argument], coord).parameters
    dtype = unqualified(parameter.referent if isinstance(parameter, ReferenceType) else parameter)
    return initialized(parser, argument.dtype.initializer, dtype, coord)


def _scalar(parser, dtype):
    dtype = unqualified(dtype)
    return parser.types.arithmetic_operand(dtype) or is_enum_type(dtype)


def _user_assignment(parser, lhs, rhs, coord):
    """[expr.ass]/1, [over.ass]. Capture the RHS before evaluating the receiver."""
    from pcc.frontends.cpp.inheritance import derived_to_base
    from pcc.frontends.cpp.members import call_member, select_member_overload, single_overload
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.references import bind, call_result, ordinary_class_result_context, xvalue
    from pcc.frontends.cpp.types import PointerType

    owner = unqualified(lhs.dtype)
    if (not isinstance(owner, ClassType) or owner.definition is None or
            not ordinary_class_result_context(parser) or not lhs.lvalue):
        return None
    # Bind the parameter of the selected copy or move operator to the original
    # object. bind() checks access and cv before projecting the base subobject.
    denoted = rhs if rhs.xvalue_object is None else rhs.xvalue_object
    copied = denoted.lvalue and (unqualified(rhs.dtype) is owner or derived_to_base(rhs.dtype, owner))
    scalar = not copied and _scalar(parser, rhs.dtype)
    if not copied and is_class_type(rhs.dtype):
        rhs = _assigned_scalar(parser, lhs, rhs, coord)
        scalar = rhs is not None and _scalar(parser, rhs.dtype)
        if rhs is None:
            return None
    if not copied and not scalar:
        if not array_type(rhs.dtype) and not pointer_type(rhs.dtype):
            return None
        rhs = parser._decay_array(rhs)
    from pcc.frontends.cpp.implicit_members import assignment_candidates
    group = assignment_candidates(parser, owner)
    if group is None or not group.overloads or any(m.template_parameters for m in group.overloads):
        return None
    method = group.overloads[0]
    receiver = parser._unary_expression('&', lhs, coord)
    if scalar and all(is_class_type(m.parameters[0].referent if isinstance(m.parameters[0], ReferenceType)
                                    else m.parameters[0]) for m in group.overloads):
        return None  # A constructor converts the value.
    if len(group.overloads) > 1:
        # Rank on the original RHS before capturing its address. Instantiated
        # class templates can offer both a copy and an unrelated overload.
        method = select_member_overload(parser, group, receiver, [rhs], coord)
    if copied:
        from pcc.frontends.cpp.deleted_functions import require_usable
        require_usable(method, coord)
    if getattr(method, "deleted", False) or method.dtype != ReferenceType(owner):
        return None
    parameter, = method.parameters
    name = parser._fresh_projection_name("__pcc_cpp_rhs_address_")
    pointer_reference = isinstance(parameter, ReferenceType) and pointer_type(parameter.referent) and pointer_type(rhs.dtype)
    if scalar or pointer_reference:
        return _assign_scalar(parser, single_overload(group, method, coord), receiver, rhs, name, coord)
    if copied:
        if not isinstance(parameter, ReferenceType) or unqualified(parameter.referent) is not owner:
            return None
        # The receiver can change the object bound to the reference.
        source = bind(parser, rhs, parameter, coord, allow_class=True)
        capture = parser._decl(name, PointerType(parameter.referent), coord, source)
        argument = Expression(c_ast.UnaryOp('*', c_ast.ID(name, coord), coord), parameter.referent, True)
        if denoted is not rhs:
            argument = xvalue(argument, coord)
    elif pointer_type(parameter):
        # An ordinary pointer argument captures the pointer value itself.
        capture = parser._decl(name, rhs.dtype, coord, rhs.node)
        argument = Expression(c_ast.ID(name, coord), rhs.dtype)
    else:
        return None
    result = call_member(parser, group, receiver, [argument], coord)
    address = c_ast.StmtExpr(c_ast.Compound([capture, result.discarded_node], coord), coord)
    return call_result(address, method.dtype, coord, allow_class=True)


def _assigned_scalar(parser, lhs, rhs, coord):
    """The scalar that another class gives the operator= selected for it, or None."""
    from pcc.frontends.cpp.conversion_functions import converted
    from pcc.frontends.cpp.implicit_members import assignment_candidates
    from pcc.frontends.cpp.members import select_member_overload
    group = assignment_candidates(parser, unqualified(lhs.dtype))
    if group is None or not group.overloads or any(m.template_parameters for m in group.overloads):
        return None
    parameter, = select_member_overload(parser, group, parser._unary_expression("&", lhs, coord), [rhs],
                                        coord).parameters
    parameter = unqualified(parameter.referent if isinstance(parameter, ReferenceType) else parameter)
    if is_class_type(parameter):
        return None  # The caller converts the value.
    result = converted(parser, rhs, parameter, coord)
    return None if result is rhs else result


def _assign_prvalue(parser, lhs, rhs, coord):
    """`lhs = f()` where the class of `f()` is not copied trivially, or `lhs = 5`.

    Another type converts to the class of `lhs` by one of its constructors.
    """
    from pcc.frontends.cpp.class_result_prvalues import converted
    from pcc.frontends.cpp.class_temporaries import through_object
    from pcc.frontends.cpp.implicit_members import assignment_candidates
    from pcc.frontends.cpp.members import call_member
    from pcc.frontends.cpp.operators import assigned_in_order
    from pcc.frontends.cpp.references import ordinary_class_result_context

    def assigned(held):
        return assign(parser, lhs, held, coord)

    owner = unqualified(lhs.dtype)
    if not is_class_type(owner) or not lhs.lvalue or not ordinary_class_result_context(parser):
        return None
    group = assignment_candidates(parser, owner)
    if group is None:
        if unqualified(rhs.dtype) is not owner:
            rhs = converted(parser, owner, [parser._decay_array(rhs)], coord, copy_initialization=True)
        from pcc.frontends.cpp.empty_values import assigns_nothing
        plain = _assigned_as_memory(owner) or assigns_nothing(owner)
        return through_object(parser, rhs, coord, assigned) if plain else None
    return assigned_in_order(parser, lhs, rhs, coord, lambda held: call_member(
        parser, group, parser._unary_expression("&", lhs, coord), [held], coord))


def _memory_operand(parser, rhs, owner, coord):
    """The C value of an object of the class or of a derived class, for a structure copy, or None."""
    from pcc.frontends.cpp.inheritance import base_subobject, derived_to_base, require_accessible_base
    rhs = rhs if rhs.xvalue_object is None else rhs.xvalue_object
    same = unqualified(rhs.dtype) is owner
    if not rhs.lvalue or not (same or derived_to_base(rhs.dtype, owner)) or not _assigned_as_memory(owner):
        return None
    if same:
        return rhs.node
    require_accessible_base(parser.scope, unqualified(rhs.dtype), owner, coord)
    return base_subobject(parser, rhs, owner, coord).node


def _assign_scalar(parser, group, receiver, rhs, name, coord):
    """`object = value` with an `operator=` that is not a copy. `group` holds the selected function."""
    from pcc.frontends.cpp.members import call_member
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.references import bind, call_result
    from pcc.frontends.cpp.types import PointerType
    method, = group.overloads
    parameter, = method.parameters
    if is_class_type(parameter.referent if isinstance(parameter, ReferenceType) else parameter):
        return None
    if (isinstance(parameter, ReferenceType) and (rhs.lvalue or rhs.xvalue_object is not None)
            and unqualified(parameter.referent) == unqualified(rhs.dtype)):
        capture = parser._decl(name, PointerType(parameter.referent), coord, bind(parser, rhs, parameter, coord))
        argument = Expression(c_ast.UnaryOp('*', c_ast.ID(name, coord), coord), parameter.referent, True)
        if parameter.rvalue:
            from pcc.frontends.cpp.references import xvalue
            argument = xvalue(argument, coord)
    else:
        held = unqualified(parameter.referent if isinstance(parameter, ReferenceType) else parameter)
        capture = parser._decl(name, held, coord, parser._convert(rhs, held, coord))
        argument = Expression(c_ast.ID(name, coord), held)
    result = call_member(parser, group, receiver, [argument], coord)
    value = c_ast.StmtExpr(c_ast.Compound([capture, result.discarded_node], coord), coord)
    return call_result(value, method.dtype, coord, allow_class=True)


def _needs_object(parser, lhs, rhs):
    """Whether an `operator=` function takes this class value, which has no object yet."""
    from pcc.frontends.cpp.implicit_members import assignment_candidates
    owner = unqualified(lhs.dtype)
    return (is_class_type(owner) and owner.definition is not None and lhs.lvalue
            and is_class_type(rhs.dtype) and not rhs.lvalue and rhs.xvalue_object is None
            and available(parser, rhs.dtype) and assignment_candidates(parser, owner) is not None)


def _template_assignment(parser, lhs, rhs, coord):
    """`lhs = rhs` where the class has a member template `operator=`, which is never its copy assignment."""
    from pcc.frontends.cpp.implicit_members import assignment_candidates
    from pcc.frontends.cpp.member_template_calls import call, has_templates
    from pcc.frontends.cpp.operators import assigned_in_order
    from pcc.frontends.cpp.references import ordinary_class_result_context
    owner = unqualified(lhs.dtype)
    declared = getattr(getattr(owner, "definition", None), "scope", None)
    declared = None if declared is None else declared.names.get("operator=")
    if declared is None or not has_templates(declared) or not ordinary_class_result_context(parser):
        return None
    group = assignment_candidates(parser, owner)

    def assigned(target, held):
        return call(parser, group, parser._unary_expression("&", target, coord), [held], coord)

    def into_temporary(held):
        return through(parser, lhs, coord, lambda target: assigned(target, held))

    if lhs.lvalue:
        return assigned_in_order(parser, lhs, rhs, coord, lambda held: assigned(lhs, held))
    # An operator= without a ref-qualifier also assigns to a temporary object, as in `std::tie(a, b) = f()`.
    from pcc.frontends.cpp.class_result_guards import pending_node
    from pcc.frontends.cpp.class_temporaries import through_object
    if not pending_node(lhs.node) and not available(parser, lhs.dtype):
        return None
    through = through_object if pending_node(lhs.node) else through_temporary
    return assigned_in_order(parser, lhs, rhs, coord, into_temporary)


def _called_assignment(parser, lhs, rhs, coord):
    """`lhs = rhs` where an `operator=` takes a class by value that a constructor copies, or gives no `C &`.

    The same holds for an object of another class, which an `operator=` can take as it is.
    """
    from pcc.frontends.cpp.class_parameters import indirect
    from pcc.frontends.cpp.implicit_members import assignment_candidates
    from pcc.frontends.cpp.members import call_member
    from pcc.frontends.cpp.operators import assigned_in_order
    from pcc.frontends.cpp.references import ordinary_class_result_context
    owner = unqualified(lhs.dtype)
    if (not is_class_type(owner) or owner.definition is None or not owner.complete or not lhs.lvalue
            or not ordinary_class_result_context(parser)):
        return None
    from pcc.frontends.cpp.inheritance import derived_to_base
    group = assignment_candidates(parser, owner)
    other = (is_class_type(rhs.dtype) and unqualified(rhs.dtype) is not owner
             and not derived_to_base(rhs.dtype, owner))

    def called(method):
        parameter, = method.parameters
        taken = unqualified(parameter.referent if isinstance(parameter, ReferenceType) else parameter)
        return (indirect(parser, parameter, coord) or method.dtype != ReferenceType(owner)
                or other and is_class_type(taken) and taken is not owner)
    if group is None or not any(called(method) for method in group.overloads if not method.template_parameters):
        return None
    return assigned_in_order(parser, lhs, rhs, coord, lambda held: call_member(
        parser, group, parser._unary_expression("&", lhs, coord), [held], coord))


def _assign_to_rvalue(parser, lhs, rhs, coord):
    """`make() = rhs`: a member function call, whose object may be a temporary one."""
    from pcc.frontends.cpp.assignment_results import lvalue
    from pcc.frontends.cpp.class_result_guards import pending_node
    from pcc.frontends.cpp.class_temporaries import through_object
    from pcc.frontends.cpp.operators import assigned_in_order
    from pcc.frontends.cpp.references import object_of_xvalue
    if lhs.xvalue_object is not None:
        return assign(parser, object_of_xvalue(lhs), rhs, coord)
    use = through_object if pending_node(lhs.node) else through_temporary
    return assigned_in_order(parser, lhs, rhs, coord, lambda held: use(
        parser, lhs, coord, lambda target: lvalue(parser, assign(parser, target, held, coord), coord)))


def assign(parser, lhs, rhs, coord):
    """Ordinary user-defined or implicit trivial copy assignment."""
    from pcc.frontends.cpp.class_result_guards import pending_node
    from pcc.frontends.cpp.parser import Expression
    if is_class_type(lhs.dtype) and not unqualified(lhs.dtype).complete:
        # [temp.inst]/2: the assignment instantiates a specialization that only a reference named before.
        complete_layout = getattr(unqualified(lhs.dtype), "complete_layout", None)
        if complete_layout is not None:
            complete_layout(coord)
    if is_class_type(lhs.dtype) and not lhs.lvalue and not lhs.assignment_result:
        return _assign_to_rvalue(parser, lhs, rhs, coord)
    if is_class_type(lhs.dtype):
        from pcc.frontends.cpp.member_using import assign as assign_used
        used = assign_used(parser, lhs, rhs, coord)
        if used is not None:
            return used
    selected = _template_assignment(parser, lhs, rhs, coord) or _called_assignment(parser, lhs, rhs, coord)
    if selected is not None:
        return selected
    if pending_node(rhs.node):
        return _assign_prvalue(parser, lhs, rhs, coord)
    if is_class_type(lhs.dtype) and (array_type(rhs.dtype) or function_type(rhs.dtype)):
        rhs = parser._decay_array(rhs)
    explicit = _user_assignment(parser, lhs, rhs, coord)
    if explicit is not None:
        return explicit
    if is_class_type(lhs.dtype) and any(
            [is_class_type(operand.dtype) and volatile_qualified(operand.dtype) for operand in (lhs, rhs)]):
        raise CppDiagnostic("cpp.no-viable-overload", "no assignment operator takes a volatile object", coord)
    if _needs_object(parser, lhs, rhs):
        from pcc.frontends.cpp.references import xvalue
        return through_temporary(parser, rhs, coord, lambda held: assign(
            parser, lhs, held if rhs.assignment_result else xvalue(held, coord), coord))
    value = _same_class(parser, rhs, lhs.dtype) if is_class_type(lhs.dtype) else None
    if value is None and is_class_type(lhs.dtype) and is_class_type(rhs.dtype):
        value = _memory_operand(parser, rhs, unqualified(lhs.dtype), coord)
    if value is None and is_class_type(lhs.dtype):
        from pcc.frontends.cpp.class_temporaries import takes
        from pcc.frontends.cpp.conversion_functions import converted
        value = converted(parser, rhs, unqualified(lhs.dtype), coord)
        if value is not rhs:
            return assign(parser, lhs, value, coord)
        value = None
        if takes(rhs, lhs.dtype, parser.types):
            return _assign_prvalue(parser, lhs, rhs, coord)
    if value is None or not assigned_trivially(lhs.dtype):
        from pcc.frontends.cpp.empty_values import assign as assign_empty
        return assign_empty(parser, lhs, rhs, coord)
    from pcc.frontends.cpp.assignment_results import lvalue, record
    lhs = lvalue(parser, lhs, coord)
    if not lhs.lvalue:
        raise CppDiagnostic("cpp.unsupported.class-temporaries",
                            "assignment to a class temporary is not implemented", coord)
    if isinstance(lhs.dtype, ConstType):
        raise CppDiagnostic("cpp.const-assignment", "assignment requires a modifiable lvalue", coord)
    from pcc.frontends.cpp.base_layout import overlaps, store
    if isinstance(lhs.node, c_ast.ID):
        node = c_ast.Assignment("=", lhs.node, value, coord)
    elif overlaps(lhs.dtype, parser.types, coord):
        stored = store(parser, lhs.dtype, lhs.node, value, coord)
        return Expression(c_ast.UnaryOp("*", stored, coord), lhs.dtype, True, discarded_known=True, discarded_node=stored,
                          constant_fact=not_constant(unqualified(lhs.dtype), "modification of a runtime object", coord))
    else:
        # [expr.ass]/1 sequences the right operand first.
        name = parser._fresh_projection_name("__pcc_cpp_assigned_")
        node = c_ast.StmtExpr(c_ast.Compound([
            parser._decl(name, unqualified(lhs.dtype), coord, value),
            c_ast.Assignment("=", lhs.node, c_ast.ID(name, coord), coord),
        ], coord), coord)
    result = Expression(node, lhs.dtype, assignment_result=True,
                        constant_fact=not_constant(unqualified(lhs.dtype), "modification of a runtime object", coord))
    return record(result, lhs, value)
