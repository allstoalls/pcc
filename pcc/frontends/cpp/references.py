"""Reference binding, N4659 [dcl.ref], [dcl.init.ref].

Reference identity survives overload selection and declaration matching. Only
projection to C uses an address parameter; source names denote the referent.
Selected constructor parameters, ordinary call parameters and local aliases
may borrow class lvalues. Free class-argument calls require explicit qualification
until their separate unqualified-call capability is admitted.
Ordinary reference results borrow existing scalar/pointer/class lvalues.
A result of type `T &&` and `static_cast<T &&>` give an xvalue: an expression
that is no lvalue, with the object that it denotes in `xvalue_object`.
A `const T &` parameter of a free function, or of the constructor of a declared
local object, and a local reference can bind to a temporary object. Arithmetic arguments of a
reference-returning call have storage for the enclosing full-expression.
class_temporaries.py owns the temporaries of classes that are not copied
trivially, and the implicit conversions by constructor that make them.
Other temporary materialization remains a gap and
class-reference results in template patterns/replay remain separate.
"""

from pcc.frontends.cpp.array_references import referenced
from pcc.frontends.cpp.class_result_guards import reject_pending
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    ReferenceType, RvalueReferenceType, array_type, const_qualified, function_type, retains_qualifiers,
    unqualified, volatile_qualified,
)


def rvalue_reference(referent, coord):
    """Form the type of an rvalue reference without binding an object."""
    return RvalueReferenceType(lvalue_reference(referent, coord).referent)


def substitute_reference(pattern, referent, coord):
    """Rebuild the reference kind carried by a dependent declaration.

    [dcl.ref]/6: a reference to a reference type refers to the same object. It
    is an rvalue reference only if both are.
    """
    if isinstance(referent, ReferenceType):
        return collapsed(referent, pattern.rvalue)
    make_reference = rvalue_reference if pattern.rvalue else lvalue_reference
    return make_reference(referent, coord)


def collapsed(dtype, rvalue):
    """[dcl.ref]/6: a reference declarator applied to a name that denotes a reference type."""
    return dtype if rvalue else ReferenceType(dtype.referent)


def lvalue_reference(referent, coord):
    """Construct reference identity, retaining unsupported collapsing provenance."""
    if isinstance(referent, ReferenceType):
        raise CppDiagnostic('cpp.unsupported.references', 'reference collapsing requires declaration provenance', coord)
    if unqualified(referent) == 'void':
        raise CppDiagnostic('cpp.invalid-reference-type', 'a reference cannot refer to void', coord)
    if function_type(referent) and referent.member_only:
        raise CppDiagnostic('cpp.invalid-function-type', 'a reference cannot refer to a function type with '
                            'cv-qualifiers or a ref-qualifier', coord)
    return ReferenceType(referent)


def ordinary_class_result_context(parser):
    return not (parser.parsing_template or parser.template_function is not None
                or parser.instantiating_template
                or getattr(parser, 'class_template_method', None) is not None)


def check_result(dtype, coord, *, allow_class=False):
    """No temporary, class-value or callback ABI is implied.

    A reference to an array is the address of the array in C.
    """
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.types import array_type, contains_array
    if not isinstance(dtype, ReferenceType):
        return
    if ((is_class_type(dtype.referent) and not allow_class)
            or contains_array(dtype.referent) and not array_type(dtype.referent)):
        raise CppDiagnostic('cpp.unsupported.references', 'reference results require scalar or object-pointer referents', coord)


def call_result(node, dtype, coord, *, allow_class=False, selected=None, constant_fact=None):
    """A reference call returns an address in C and a referent lvalue in C++.

    `constant_fact` is the value of a call that constant_calls.py evaluates.
    """
    from pcc.frontends.cpp.constants import NOT_CONSTEXPR_CALL, POINTER_CALL, not_constant, unmodeled
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.lowered_unit import constexpr
    from pcc.frontends.cpp.parser import Expression
    if isinstance(dtype, ReferenceType):
        check_result(dtype, coord, allow_class=allow_class)
        no_fetch = is_class_type(dtype.referent) or unqualified(dtype.referent) == 'nullptr'
        status = unmodeled if selected is not None and constexpr(selected) else not_constant
        denoted = Expression(c_ast.UnaryOp('*', node, coord), dtype.referent, True,
                             discarded_known=no_fetch, discarded_node=node if no_fetch else None,
                             constant_fact=status(unqualified(dtype.referent), 'reference call', coord))
        return xvalue(denoted, coord) if dtype.rvalue else denoted
    constant_object = is_class_type(dtype) and const_qualified(dtype)
    dtype = unqualified(dtype)
    if constant_fact is not None:
        result = Expression(node, dtype, constant_fact=constant_fact)
        result.constant_object = constant_object
        return result
    if selected is not None and constexpr(selected):
        fact = unmodeled(dtype, 'constexpr function evaluation is not implemented', coord)
    else:
        through_pointer = selected is not None and selected.called_through_pointer
        fact = not_constant(dtype, POINTER_CALL if through_pointer else NOT_CONSTEXPR_CALL, coord)
    result = Expression(node, dtype, constant_fact=fact)
    result.constant_object = constant_object
    return result


def xvalue(denoted, coord):
    """[expr.call]/11, [expr.static.cast]/3: the xvalue that refers to the object of this lvalue.

    Its node is that object, which a scalar use reads. A class value is copied
    only by the owners that check for a trivial copy.
    """
    if unqualified(denoted.dtype) == 'nullptr':
        # [conv.lval]/3.1: its value is nullptr, whatever the object holds.
        from pcc.frontends.cpp.parser import CppParser
        target = c_ast.Typename(None, [], CppParser._scalar_type(None, 'nullptr', coord), coord)
        node = c_ast.Cast(target, c_ast.Constant('int', '0', coord), coord)
        evaluated = denoted.discarded_node if denoted.discarded_known else c_ast.UnaryOp('&', denoted.node, coord)
        result = type(denoted)(node if evaluated is None else c_ast.ExprList([evaluated, node], coord), 'nullptr',
                               constant_fact=denoted.constant_fact, null_pointer=True)
        result.xvalue_object = denoted
        return result
    result = type(denoted)(denoted.node, denoted.dtype, constant_fact=denoted.constant_fact,
                           discarded_known=denoted.discarded_known, discarded_node=denoted.discarded_node)
    result.xvalue_object = denoted
    return result


def object_of_xvalue(expression):
    """The lvalue of the object that an xvalue denotes, as the object of a member function call."""
    from copy import copy
    denoted = copy(expression.xvalue_object)
    denoted.rvalue_object = True
    return denoted


def directly_compatible(source, destination, lvalue):
    referent = destination.referent
    if lvalue and function_type(source) and function_type(referent):
        from pcc.frontends.cpp.function_pointers import same_function
        return same_function(source, referent)  # CWG 2352
    return (lvalue and unqualified(source) == unqualified(referent)
            and retains_qualifiers(source, referent))


def direct_binding(expression, destination):
    """Whether the reference refers to the object of this lvalue or to its base subobject."""
    return (directly_compatible(expression.dtype, destination, expression.lvalue)
            or base_compatible(expression.dtype, destination, expression.lvalue))


def referred_object(expression, destination):
    """[dcl.init.ref]/5.2.1: an xvalue gives its own object to a `const T &` or a `T &&`."""
    from pcc.frontends.cpp.bit_fields import referred_value
    expression = referred_value(referenced(expression, destination), destination)
    denoted = expression.xvalue_object
    if denoted is None or not (destination.rvalue or binds_temporary(destination.referent)) or not direct_binding(
            denoted, ReferenceType(destination.referent)):
        return expression
    held = type(expression)(denoted.node, denoted.dtype, True, constant_fact=denoted.constant_fact,
                            discarded_known=denoted.discarded_known, discarded_node=denoted.discarded_node)
    held.materialized = True
    return held


def binds_temporary(referent):
    """[dcl.init.ref]/5: only a reference to a non-volatile const type."""
    return const_qualified(referent) and not volatile_qualified(referent)


def base_compatible(source, destination, lvalue):
    """[dcl.init.ref]/4-5: cv1 B reference-compatible with a cv2 D lvalue."""
    from pcc.frontends.cpp.inheritance import derived_to_base
    referent = destination.referent
    return (lvalue and derived_to_base(source, referent)
            and retains_qualifiers(source, referent))


def conversion_rank(source, destination, lvalue, types, null_pointer=False, *, user_conversions=True):
    if getattr(source, "cpp_braced_list", False):
        from pcc.frontends.cpp.braced_lists import rank as list_rank
        return list_rank(source.initializer, destination, types, user_conversions=user_conversions,
                         excluded=source.excluded)
    if getattr(source, "cpp_overload_set", False):
        from pcc.frontends.cpp.overload_sets import rank as overload_rank
        return overload_rank(source, destination)
    if destination.rvalue and not function_type(destination.referent):  # [dcl.init.ref]/5.2.1: a function is an lvalue.
        # [over.ics.ref]/3, [dcl.init.ref]/5.4: an rvalue reference does not
        # bind to an lvalue of its type or remove a const. It binds to the
        # temporary that any other conversion gives.
        from pcc.frontends.cpp.inheritance import derived_to_base
        referent = destination.referent
        if (unqualified(source) == unqualified(referent) or derived_to_base(source, referent)) and (
                lvalue or not retains_qualifiers(source, referent)):
            return None
        if array_type(source) and unqualified(source) == unqualified(referent):
            return 0
        return value_conversion_rank(source, referent, types, null_pointer,
                                     lvalue=lvalue, user_conversions=user_conversions)
    if directly_compatible(source, destination, lvalue):
        return 0
    if base_compatible(source, destination, lvalue):
        return 2  # [over.ics.ref]/1: a derived-to-base Conversion
    if binds_temporary(destination.referent):
        if (array_type(source) and not lvalue and unqualified(source) == unqualified(destination.referent)
                and retains_qualifiers(source, destination.referent)):
            return 0
        # Keep otherwise-valid temporary bindings in overload resolution. If
        # selected, bind() rejects their missing lifetime implementation; do
        # not silently select a worse by-value overload by dropping them here.
        return value_conversion_rank(source, destination.referent, types, null_pointer,
                                     lvalue=lvalue, user_conversions=user_conversions)
    if user_conversions:
        from pcc.frontends.cpp.conversion_functions import select_referent
        if select_referent(source, destination, lvalue=lvalue):
            return USER_CONVERSION
    return None


# Viable, and worse than each standard conversion sequence ([over.ics.rank]/2).
USER_CONVERSION = 4


def value_conversion_rank(source, destination, types, null_pointer=False, *, lvalue=False, user_conversions=True):
    """[over.best.ics]/6: the rank of initializing a parameter or a temporary."""
    if getattr(source, "cpp_braced_list", False) or getattr(source, "cpp_overload_set", False):
        return conversion_rank(source, destination, lvalue, types, null_pointer, user_conversions=user_conversions)
    from pcc.frontends.cpp.inheritance import derived_to_base
    if derived_to_base(source, destination):
        return 2
    rank = types.conversion_rank(source, destination, null_pointer)
    if rank is None and user_conversions:
        from pcc.frontends.cpp.class_temporaries import converts
        from pcc.frontends.cpp.conversion_functions import select
        if select(source, destination, types, lvalue=lvalue) or converts(source, destination, lvalue, types, null_pointer):
            return USER_CONVERSION
    return rank


def compare(source, first, second, types, null_pointer=False):
    if getattr(source, "cpp_braced_list", False):
        from pcc.frontends.cpp.braced_lists import compare as compare_lists
        return compare_lists(source, first, second, types)
    if getattr(source, "cpp_overload_set", False):
        return 0
    first_ref, second_ref = isinstance(first, ReferenceType), isinstance(second, ReferenceType)
    a = first.referent if first_ref else first
    b = second.referent if second_ref else second
    if first_ref and second_ref and first.rvalue != second.rvalue and unqualified(a) == unqualified(b):
        # [over.ics.rank]/3.2.3-4: both bind to an rvalue here, or to a function, which is an lvalue.
        return -1 if first.rvalue is not function_type(a) else 1
    if first_ref and second_ref and unqualified(a) == unqualified(b):
        # [over.ics.rank]/3.2.6: the less cv-qualified referent is better.
        return int(retains_qualifiers(b, a)) - int(retains_qualifiers(a, b))
    from pcc.frontends.cpp.inheritance import is_proper_base
    from pcc.frontends.cpp.classes import is_class_type
    if is_class_type(source) and is_class_type(a) and is_class_type(b):
        # [over.ics.rank]/4.4: the nearer base (or the exact class) is better.
        if unqualified(a) is unqualified(b):
            return 0
        if all(unqualified(dtype) is unqualified(source) or is_proper_base(unqualified(dtype), unqualified(source))
               for dtype in (a, b)):
            if unqualified(a) is unqualified(source) or is_proper_base(unqualified(b), unqualified(a)):
                return -1
            if unqualified(b) is unqualified(source) or is_proper_base(unqualified(a), unqualified(b)):
                return 1
    first_user, second_user = (
        value_conversion_rank(source, dtype, types, null_pointer, user_conversions=False) is None for dtype in (a, b))
    if first_user and second_user:
        # [over.ics.rank]/3.3: only two conversions by one function have an order.
        from pcc.frontends.cpp.conversion_functions import select
        chosen, other = select(source, a, types), select(source, b, types)
        if len(chosen) == 1 and len(other) == 1 and chosen[0] is other[0]:
            from pcc.frontends.cpp.conversion_functions import result_type
            return compare(result_type(chosen[0].conversion_type), a, b, types)
        return 0
    if first_user or second_user:
        return int(first_user) - int(second_user)
    # A reference and a by-value exact match do not gain a fictitious ordering.
    return types.compare_conversions(source, a, b, null_pointer)


def bind(parser, expression, destination, coord, *, allow_class=False):
    from pcc.frontends.cpp.conversion_functions import referent
    expression = referent(parser, expression, destination, coord)
    reject_pending('reference binding', coord, expression)
    if function_type(destination.referent):
        from pcc.frontends.cpp.function_pointers import select
        expression = select(parser, expression, destination, coord)
    expression = referred_object(expression, destination)
    if expression.only_value is not None and directly_compatible(expression.dtype, destination, expression.lvalue):
        from pcc.frontends.cpp.static_data_members import no_outer_object
        no_outer_object(expression, coord)
    if destination.rvalue and not function_type(destination.referent):
        if not expression.lvalue:
            if conversion_rank(expression.dtype, destination, False, parser.types, expression.null_pointer) is None:
                raise CppDiagnostic('cpp.invalid-reference-binding',
                                    'this value does not convert to the type of the reference', coord)
            raise CppDiagnostic('cpp.unsupported.references',
                                'binding an rvalue reference needs temporary lifetime tracking', coord)
        if not expression.materialized:
            raise CppDiagnostic('cpp.invalid-reference-binding',
                                'an rvalue reference cannot bind directly to an lvalue', coord)
    if expression.bit_field and expression.lvalue:
        if binds_temporary(destination.referent):
            raise CppDiagnostic('cpp.unsupported.reference-temporaries',
                                'binding a bit-field requires a separate temporary', coord)
        raise CppDiagnostic('cpp.invalid-reference-binding',
                            'a non-const lvalue reference cannot bind to a bit-field', coord)
    from pcc.frontends.cpp.assignment_results import lvalue
    from pcc.frontends.cpp.classes import is_class_type
    expression = lvalue(parser, expression, coord)
    if is_class_type(destination.referent) and not allow_class:
        raise CppDiagnostic('cpp.unsupported.class-reference-values',
                            'class-reference declarations do not implement class value/copy calls', coord)
    if base_compatible(expression.dtype, destination, expression.lvalue):
        # Direct binding to the base subobject ([dcl.init.ref]/5.1.1).
        from pcc.frontends.cpp.inheritance import base_subobject, require_accessible_base
        require_accessible_base(parser.scope, unqualified(expression.dtype), unqualified(destination.referent), coord)
        expression = base_subobject(parser, expression, unqualified(destination.referent), coord)
    if not directly_compatible(expression.dtype, destination, expression.lvalue):
        if binds_temporary(destination.referent) and value_conversion_rank(
                expression.dtype, destination.referent, parser.types, expression.null_pointer) is not None:
            raise CppDiagnostic('cpp.unsupported.reference-temporaries',
                                'reference binding that materializes a temporary requires lifetime support', coord)
        raise CppDiagnostic('cpp.invalid-reference-binding',
                            'lvalue reference requires a compatible lvalue without discarding const', coord)
    # Taking this address evaluates an effectful subscript/dereference once;
    # it never fetches the referent or manufactures a new source pointer value.
    node = expression.node
    return node.expr if isinstance(node, c_ast.UnaryOp) and node.op == '*' else c_ast.UnaryOp('&', node, coord)


def convert_call_argument(parser, expression, dtype, coord):
    """Bind a selected ordinary class-reference formal without an object copy.

Overload selection and the call owner retain by-value, variadic and template
gates. This is argument conversion, not general class value conversion.
"""
    reject_pending('argument conversion', coord, expression)
    if expression.parameter_object:
        from pcc.frontends.cpp.class_parameters import passed
        return passed(expression, coord)
    from pcc.frontends.cpp.classes import is_class_type
    if isinstance(dtype, ReferenceType) and is_class_type(dtype.referent):
        if not ordinary_class_result_context(parser):
            raise CppDiagnostic('cpp.unsupported.class-reference-values',
                                'class-reference argument replay requires its own template owner', coord)
        return bind(parser, expression, dtype, coord, allow_class=True)
    return parser._convert(expression, dtype, coord)


def convert_call_arguments(parser, arguments, parameters, coord):
    from pcc.frontends.cpp.classes import is_class_type
    for index, argument in enumerate(arguments):
        if argument is not None and is_class_type(argument.dtype) and not argument.parameter_object:
            target = parameters[index] if index < len(parameters) else None
            if isinstance(target, ReferenceType) and is_class_type(target.referent):
                continue
            from pcc.frontends.cpp.class_values import constructs, same_class_value
            if target is None:
                continue  # varargs.py
            if not is_class_type(
                    target.referent if isinstance(target, ReferenceType) else target):
                continue  # [over.match.conv]
            if same_class_value(parser, argument, target) is None and not constructs(parser, argument, target):
                raise CppDiagnostic('cpp.unsupported.class-value-abi',
                                    'class arguments require an explicit reference parameter', coord)
    from pcc.frontends.cpp.empty_values import omitted
    result = []
    for argument, dtype in zip(arguments, parameters):
        result += omitted(dtype, coord) if argument is None else [convert_call_argument(parser, argument, dtype, coord)]
    return result


def materialize_arguments(parser, arguments, parameters, coord, *, result_type=None):
    """[dcl.init.ref]/5.2: a temporary object for each argument of a `const T &`
    or `T &&` parameter that cannot bind directly. Returns their declarations and the arguments.
    An argument of an empty class, whose value is not passed, becomes None, and
    its evaluation joins the declarations.

    A temporary whose address can be returned needs storage outside the
    nested call. Keep initialization at its evaluation point, including
    short-circuit paths. Initializing these arguments first is one of the
    orders that [expr.call]/5 permits for the arguments of a call.
    """
    from pcc.frontends.cpp.class_values import (
        full_expression_storage, may_refer_to_object, same_class_value, trivially_copied,
    )
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.empty_values import accepts, empty_value, evaluation, left_out
    from pcc.frontends.cpp.inheritance import derived_to_base
    from pcc.frontends.cpp.parser import Expression
    declarations, result = [], []
    for index, argument in enumerate(arguments):
        target = parameters[index] if index < len(parameters) else None
        if getattr(argument.dtype, "cpp_braced_list", False):
            if target is None:
                raise CppDiagnostic("cpp.invalid-conversion", "a braced list cannot initialize a variadic argument", coord)
            from pcc.frontends.cpp.braced_lists import initialized
            argument = initialized(parser, argument.dtype.initializer,
                                   target.referent if isinstance(target, ReferenceType) else target, coord)
        if target is not None:
            from pcc.frontends.cpp.conversion_functions import converted, referent
            if isinstance(target, ReferenceType):
                argument = referent(parser, argument, target, coord)
            if not isinstance(target, ReferenceType) or target.rvalue or binds_temporary(target.referent):
                argument = converted(parser, argument, unqualified(
                    target.referent if isinstance(target, ReferenceType) else target), coord)
        if (is_class_type(target) and unqualified(argument.dtype) is not unqualified(target)
                and left_out(parser, target, coord)):
            from pcc.frontends.cpp.class_values import converted_value, value as class_value
            made = converted_value(parser, argument, target, coord)
            argument = argument if made is None else class_value(made, unqualified(target), coord)
        if target is not None and accepts(parser, argument, target, coord):
            evaluated = evaluation(argument, coord)
            if evaluated is not None:
                declarations.append(evaluated)
            result.append(None)
            continue
        from pcc.frontends.cpp.class_parameters import materialize
        made = materialize(parser, argument, target, coord)
        if made is not None:
            result.append(made[0])
            declarations.append(made[1])
            continue
        if is_class_type(target) and is_class_type(argument.dtype) and unqualified(argument.dtype) is not unqualified(target):
            from pcc.frontends.cpp.class_result_guards import pending_node
            if pending_node(argument.node):  # The object that a constructor of the parameter's class refers to.
                from pcc.frontends.cpp.class_temporaries import materialize as materialize_temporary
                held, construction = materialize_temporary(parser, argument, coord)
                declarations.append(construction)
                argument = xvalue(held, coord)
        value = None
        if isinstance(target, ReferenceType):
            argument = referred_object(argument, target)
        if (isinstance(target, ReferenceType) and (target.rvalue or binds_temporary(target.referent))
                and not (argument.materialized and unqualified(argument.dtype) == unqualified(target.referent))
                and ordinary_class_result_context(parser) and not argument.assignment_result
                and not directly_compatible(argument.dtype, target, argument.lvalue)
                and not base_compatible(argument.dtype, target, argument.lvalue)):
            referent = unqualified(target.referent)
            if is_class_type(referent) or is_class_type(argument.dtype):
                if derived_to_base(argument.dtype, referent):
                    referent = unqualified(argument.dtype)  # bind() then names its base subobject.
                from pcc.frontends.cpp.class_temporaries import bound_argument
                bound = bound_argument(parser, argument, referent, coord)
                if bound is not None:
                    held, construction = bound
                    declarations.append(construction)
                    result.append(held)
                    continue
                if not argument.lvalue and empty_value(referent) and unqualified(argument.dtype) is referent:
                    value = argument.node
                elif not argument.lvalue:
                    value = same_class_value(parser, argument, referent)
            elif parser.types.conversion_rank(argument.dtype, referent, argument.null_pointer) is not None:
                value = parser._convert(argument, referent, coord)
        if value is None:
            result.append(argument)
            continue
        name = parser._fresh_projection_name("__pcc_cpp_bound_")
        storage = None
        if result_type is not None and may_refer_to_object(result_type) and (
                not is_class_type(referent) or trivially_copied(referent) or empty_value(referent)):
            storage = full_expression_storage(parser)
        if storage is None:
            declarations.append(parser._decl(name, referent, coord, value))
        else:
            # These objects need no cleanup. Each site owns a distinct cell so
            # two live references can be compared in the same expression.
            storage.append(parser._decl(name, referent, coord))
            declarations.append(value if empty_value(referent) else
                                c_ast.Assignment("=", c_ast.ID(name, coord), value, coord))
        held = Expression(c_ast.ID(name, coord), referent, True)
        held.materialized = True
        result.append(held)
    return declarations, result


def check_bound_temporaries(bound, dtype, coord):
    """Reject a result that may name storage still local to the nested call."""
    from pcc.frontends.cpp.class_values import may_refer_to_object
    if any(isinstance(item, c_ast.Decl) for item in bound) and may_refer_to_object(dtype):
        raise CppDiagnostic("cpp.unsupported.reference-temporaries",
                            "a result that can refer to a temporary argument requires its full-expression lifetime",
                            coord)


def declare_local(parser, name, dtype):
    """Bind an automatic reference without owning the referent.

    The binding captures its address once. There is no temporary, object copy
    or new destructor obligation; the existing object's lifetime owner remains
    responsible for cleanup. `= e`, `(e)` and `{e}` are implemented: [dcl.init.list]/3.9
    binds to the only element of a list as `(e)` does.
    """
    from pcc.frontends.cpp.sema import Symbol

    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        raise CppDiagnostic('cpp.unsupported.references',
                            'local reference template replay requires binding patterns', name.coord)
    # [basic.scope.pdecl]: the reference hides any outer spelling during its
    # initializer. In particular, do not silently bind a self-reference to it.
    symbol = parser.scope.declare(Symbol(
        name.value, 'value', name.coord, dtype=dtype,
        c_name=parser._object_projection_name(name.value),
    ))
    closing = None
    if not parser._accept('='):
        if parser._peek().value not in ('(', '{'):
            raise CppDiagnostic('cpp.reference-initializer-required',
                                'a local reference requires an initializer', name.coord)
        closing = {'(': ')', '{': '}'}[parser.cursor.take().value]
        if parser._peek().value in (closing, '{'):
            raise CppDiagnostic('cpp.unsupported.references',
                                'this initializer of a reference is not implemented', name.coord)
    from pcc.frontends.cpp.function_pointers import select
    expression = select(parser, parser._expression(), dtype, name.coord)
    if closing is not None:
        parser._expect(closing)
    parser._require_value(expression, allow_class=True, object_address=True)
    from pcc.frontends.cpp.class_temporaries import end_value, extended
    statements = []
    if binds_temporary(dtype.referent) or dtype.rvalue:
        # [class.temporary]/6: the object lives as long as the reference.
        expression, statements = extended(parser, expression, dtype, name.coord)
    initializer = end_value(parser, bind(parser, expression, dtype, name.coord, allow_class=True),
                            dtype, name.coord)
    parser._end_init_declarator()
    symbol.initialization_complete = True
    symbol.jump_entry = 'initialized'
    declaration = parser._decl(symbol.c_name, dtype, name.coord, initializer)
    return [*statements, declaration] if statements else declaration
