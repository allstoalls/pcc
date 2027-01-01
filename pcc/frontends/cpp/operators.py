"""Operator functions: their names, declarations and calls ([over.oper]).

An operator expression with a class operand calls an operator function. Its
candidates are the members of the left operand's class, and the functions that
unqualified lookup and argument-dependent lookup find outside classes
([over.match.oper]/3). Another operand can convert to a class by one of its
constructors. Classes with conversion functions are not implemented, so
built-in operators give no candidate. C++20 rewrites a comparison that another
operator function implements (rewritten_comparisons.py). A call of `&&` or `||`
evaluates both operands, the left one first ([over.match.oper]/2). `,`, unary `&`
and operators with only enumeration parameters remain gated, and so are
template Patterns of every form but member comparisons.
"""

from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import OPERATOR_CODES


COMPARISONS = ('==', '!=', '<', '>', '<=', '>=')
ALLOCATION_FUNCTIONS = ('operator new', 'operator new[]', 'operator delete', 'operator delete[]')
COMPOUND_ASSIGNMENTS = ('+=', '-=', '*=', '/=', '%=', '&=', '|=', '^=', '<<=', '>>=')


def declaration_name(parser):
    if parser._peek().value != 'operator':
        return parser._identifier()
    from pcc.frontends.cpp.parser import CppToken
    token = parser.cursor.take()
    from pcc.frontends.cpp import user_literals
    if user_literals.name_length(parser.cursor.tokens, parser.cursor.position - 1):
        return CppToken('OPERATOR_FUNCTION_ID', user_literals.operator_name(parser), token.coord)
    operation = parser.cursor.take()
    if operation.value in ('[', '('):
        symbol = operation.value + parser._expect(']' if operation.value == '[' else ')').value
        return CppToken('OPERATOR_FUNCTION_ID', 'operator' + symbol, token.coord)
    if 'operator' + operation.value in OPERATOR_CODES:
        return CppToken('OPERATOR_FUNCTION_ID', 'operator' + operation.value, token.coord)
    if operation.value not in ('new', 'delete'):
        parser._unsupported(operation, 'operator-function semantics are not implemented')
    name = 'operator ' + operation.value
    if parser._accept('['):
        parser._expect(']')
        name += '[]'
    return CppToken('OPERATOR_FUNCTION_ID', name, token.coord)


def global_function_ahead(parser, token):
    """Whether `token`, which was just taken, starts `::operator`."""
    if token.value not in (':', '::'):
        return False
    return parser.cursor.tokens[parser.cursor.position + (token.value == ':')].value == 'operator'


def named_function(parser, keyword):
    """`operator@(arguments)`, `operator@ <T>(arguments)` or the function itself ([over.oper]/4).

    Returns its token, its path and what lookup finds: unqualified, or in the
    global namespace for `::operator@`.
    """
    from pcc.frontends.cpp.declarators import QualifiedName
    from pcc.frontends.cpp.references import ordinary_class_result_context
    if not ordinary_class_result_context(parser):
        parser._unsupported(keyword)
    qualified = keyword.value != 'operator'
    if keyword.value == ':':
        parser.cursor.take()
    elif not qualified:
        parser.cursor.position -= 1
    token = declaration_name(parser)
    name = QualifiedName([token], qualified, keyword.coord)
    symbol = parser.scope.resolve_name(name)
    if token.value in ALLOCATION_FUNCTIONS and symbol is None:
        from pcc.frontends.cpp.class_allocation import implicit_declaration
        symbol = implicit_declaration(parser, token.value, token.coord)
    if token.value.startswith('operator ') and token.value not in ALLOCATION_FUNCTIONS or (
            parser._peek().value != '(' and (symbol is None or symbol.kind != 'function')
            or symbol is None and token.value == 'operator='):
        raise CppDiagnostic('cpp.unsupported.class-operators',
                            'this use of ' + token.value + ' by name is not implemented', token.coord)
    return token, name, symbol


def qualified_identifier(parser, first):
    """An identifier of a qualified name that starts at the position `first`, or `operator@` after a `::`."""
    from pcc.frontends.cpp.references import ordinary_class_result_context
    if (parser._peek().value == 'operator' and parser.cursor.position != first
            and ordinary_class_result_context(parser)):
        return declaration_name(parser)
    return parser._identifier()


def named_assignment(parser, naming, receiver, coord):
    """`C::operator=(argument)`, for the C subobject of the class lvalue `receiver` or of `*this`.

    Each class has an `operator=`, so the name never means that of a base.
    """
    from pcc.frontends.c.ast import c_ast
    from pcc.frontends.cpp.class_values import assign
    from pcc.frontends.cpp.classes import require_complete
    from pcc.frontends.cpp.inheritance import base_subobject, require_accessible_base
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.types import unqualified
    naming = unqualified(naming)
    require_complete(naming, coord)
    if receiver is None:
        this = parser._implicit_object(naming, coord)
        receiver = Expression(c_ast.UnaryOp('*', this.node, coord), unqualified(this.dtype).pointee, True,
                              discarded_known=True)
    owner = unqualified(receiver.dtype)
    if owner is not naming:
        require_accessible_base(parser.scope, owner, naming, coord)
        receiver = base_subobject(parser, receiver, naming, coord)
        receiver.object_class = owner
    receiver.exact_object = True
    parser._expect('(')
    arguments = parser._call_arguments()
    if len(arguments) != 1:
        raise CppDiagnostic('cpp.no-viable-overload', "'operator=' takes one argument", coord)
    # Explicit calls sequence the receiver before the argument. An overload
    # set with templates needs normal member deduction and the original
    # receiver category, not the capture order of infix assignment.
    group = naming.definition.scope.names.get('operator=')
    if group is not None and any(method.template_parameters for method in group.overloads):
        from pcc.frontends.cpp.members import call_member
        require_explicit_assignment_candidates(naming, group, arguments, coord)
        address = parser._unary_expression('&', receiver, coord)
        return call_member(parser, group, address, arguments, coord, address_available=True, object_class=owner)
    if _observable(receiver.node) or getattr(arguments[0].dtype, 'cpp_braced_list', False):
        raise CppDiagnostic('cpp.unsupported.class-operators',
                            'this call of operator= by its qualified name is not implemented', coord)
    result = assign(parser, receiver, arguments[0], coord)
    if result is None:
        raise CppDiagnostic('cpp.unsupported.class-assignment', 'class copy/move assignment is not implemented', coord)
    return result


def callable_object(dtype):
    """A function, a pointer to one or a class object: `x(...)` is no call of a function named x."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.function_pointers import callable_value
    from pcc.frontends.cpp.types import ReferenceType
    referent = dtype.referent if isinstance(dtype, ReferenceType) else dtype
    return callable_value(referent) or is_class_type(referent)


def name_end(tokens, index):
    """The token after the operator-function-id whose `operator` is at `index`."""
    from pcc.frontends.cpp.user_literals import name_length
    return index + 1 + (name_length(tokens, index) or (2 if tokens[index + 1].value in ('(', '[') else 1))


def invalid_declaration(name, coord):
    code = {'operator=': 'cpp.invalid-assignment-operator', 'operator[]': 'cpp.invalid-subscript-operator'}.get(
        name, 'cpp.invalid-comparison-operator' if name[len('operator'):] in COMPARISONS
        else 'cpp.invalid-operator-function')
    raise CppDiagnostic(code, name + ' must declare a function', coord)


def validate(name, parameters, *, member, static=False, variadic=False, defaults=()):
    """[over.oper]/6-8, [over.unary], [over.binary], [over.inc]."""
    if name.kind != 'OPERATOR_FUNCTION_ID' or name.value not in OPERATOR_CODES:
        return
    operator, count = name.value[len('operator'):], len(parameters)
    if operator == '[]' and (not member or static or variadic or count != 1 or any(defaults)):
        raise CppDiagnostic('cpp.invalid-subscript-operator',
                            'C++17 operator[] requires a non-static member with one parameter and no defaults', name.coord)
    if operator == '=' and (not member or static or variadic or count != 1):
        raise CppDiagnostic('cpp.invalid-assignment-operator',
                            'assignment operator requires a non-static member with one parameter', name.coord)
    if operator in (*COMPARISONS, '<=>') and (static or variadic or count != (1 if member else 2) or any(defaults)):
        raise CppDiagnostic('cpp.invalid-comparison-operator',
                            'a comparison operator is a non-static member with one parameter, or has two, '
                            'and no default', name.coord)
    if operator in ('[]', '='):
        return
    if static or operator in ('()', '->') and not member:
        raise CppDiagnostic('cpp.invalid-operator-function', name.value + ' requires a non-static member', name.coord)
    if operator == '()':
        return
    unary, binary = OPERATOR_CODES[name.value]
    operands = count + member
    if variadic or any(defaults) or not 1 <= operands <= 2 or (unary, binary)[operands - 1] is None and (
            operator != '&'):
        raise CppDiagnostic('cpp.invalid-operator-function',
                            name.value + ' has an invalid number of parameters', name.coord)
    if operator == '&' and operands == 1:
        raise CppDiagnostic('cpp.unsupported.class-operators', 'an overloaded unary & is not implemented', name.coord)
    if operator in ('++', '--') and operands == 2 and parameters[-1] != 'int':
        raise CppDiagnostic('cpp.invalid-operator-function',
                            'the parameter of a postfix ' + name.value + ' is int', name.coord)
    if not member:
        _require_class_parameter(name, parameters)


def _require_class_parameter(name, parameters):
    """[over.oper]/6. The operands bind a parameter of a dependent type later."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.class_templates import TemplateIdPattern
    from pcc.frontends.cpp.templates import dependent
    from pcc.frontends.cpp.types import ReferenceType, is_enum_type, unqualified
    plain = [unqualified(dtype.referent) if isinstance(dtype, ReferenceType) else unqualified(dtype)
             for dtype in parameters]
    if any([is_class_type(dtype) or is_enum_type(dtype) or isinstance(dtype, TemplateIdPattern) or dependent(dtype)
            for dtype in plain]):
        return
    raise CppDiagnostic('cpp.invalid-operator-function',
                        name.value + ' needs a parameter of class or enumeration type', name.coord)


def _functions(parser, name, operands, coord):
    """[over.match.oper]/3: unqualified lookup that ignores member functions."""
    from pcc.frontends.cpp.sema import argument_dependent_lookup
    ordinary = parser.scope.lookup(name, coord, members=False)
    return argument_dependent_lookup(name, [operand.dtype for operand in operands], ordinary, coord)


def _observable(node, this=None):
    """Whether evaluating this address can have an effect or see one. The pointer named `this` cannot change."""
    from pcc.frontends.c.ast import c_ast
    while isinstance(node, (c_ast.UnaryOp, c_ast.StructRef, c_ast.Cast)):
        if isinstance(node, c_ast.Cast):
            node = node.expr
        elif isinstance(node, c_ast.StructRef):
            if node.type == '->':
                return not (isinstance(node.name, c_ast.ID) and node.name.name == this)
            node = node.name
        elif (node.op in ('*', '&')
                and isinstance(node.expr, (c_ast.ID, c_ast.UnaryOp, c_ast.StructRef, c_ast.Cast))):
            node = node.expr
        else:
            return True
    return not isinstance(node, c_ast.ID)


def call(parser, operator, operands, coord, candidates=None):
    """The operator function that this expression calls, or None for a built-in one.

    `candidates` has the one member or the one other function that is selected already.
    """
    from pcc.frontends.cpp.class_result_guards import pending_node
    from pcc.frontends.cpp.class_temporaries import through_object
    from pcc.frontends.cpp.class_values import available, through_temporary
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.empty_values import empty_value
    from pcc.frontends.cpp.inheritance import find_member
    from pcc.frontends.cpp.references import ordinary_class_result_context
    from pcc.frontends.cpp.types import unqualified
    name = 'operator' + operator
    if name not in OPERATOR_CODES or not ordinary_class_result_context(parser):
        return None
    for operand in operands:
        owner = unqualified(operand.dtype)
        if is_class_type(owner) and owner.definition is None and getattr(owner, 'complete_layout', None) is not None:
            owner.complete_layout(coord)
    from pcc.frontends.cpp.rewritten_comparisons import OPERATIONS, call as rewritten_call
    if parser.cpp20 and candidates is None and operator in OPERATIONS:
        return rewritten_call(parser, operator, operands, coord)
    receiver, arguments = operands[0], operands[1:]
    owner = unqualified(receiver.dtype)
    if candidates is not None:
        group, functions = candidates
    else:
        # Use the ordinary member lookup, including hiding. Keep the
        # original receiver for overload ranking and access checks in call_member.
        group = None
        if is_class_type(owner) and owner.definition is not None:
            group, _declaring_class = find_member(owner, name)
        functions = None if operator == '->' else _functions(parser, name, operands, coord)
        if group is None and functions is None:
            return None
        if _prefers_builtin(parser, operator, operands, group, functions, coord):
            return None
        if group is not None and functions is not None:
            # [over.match.oper]/3: members and other functions are the candidates of one overload resolution.
            from pcc.frontends.cpp.rewritten_comparisons import _call as call_selected, _found
            from pcc.frontends.cpp.sema import best_viable
            selected = best_viable(name, _found(parser, operator, operands, coord), parser.types, coord)
            return call_selected(parser, operator, operands, selected, coord)
    if group is not None and receiver.xvalue_object is not None:
        from pcc.frontends.cpp.references import object_of_xvalue
        return call(parser, operator, (object_of_xvalue(receiver), *arguments), coord, candidates)
    if group is not None and pending_node(receiver.node):
        return through_object(parser, receiver, coord,
                              lambda held: call(parser, operator, (held, *arguments), coord, candidates))
    if group is not None and not receiver.lvalue:
        if not available(parser, owner) and not empty_value(owner):
            return None
        return through_temporary(parser, receiver, coord,
                                 lambda held: call(parser, operator, (held, *arguments), coord, candidates))
    if operator in COMPOUND_ASSIGNMENTS and _observable(receiver.node):
        return _right_operand_first(parser, arguments[0], coord,
                                    lambda held: _call(parser, operator, receiver, (held,), group, functions, coord))
    return _call(parser, operator, receiver, arguments, group, functions, coord)


def enumeration_call(parser, operator, operands, coord):
    """The operator function for operands without a class, or None for the built-in operator.

    [over.match.oper]/3: a candidate has a parameter of the type of an operand
    of enumeration type, or a reference to it. This parameter is better than
    the promotion for the built-in operator, so only another operand can make
    the two ambiguous.
    """
    from pcc.frontends.cpp.array_references import argument_types
    from pcc.frontends.cpp.conversion_functions import builtin_operand, object_lvalue
    from pcc.frontends.cpp.references import compare, ordinary_class_result_context
    from pcc.frontends.cpp.rewritten_comparisons import OPERATIONS, _call as call_selected, _candidates
    from pcc.frontends.cpp.sema import best_viable, viable_candidates
    from pcc.frontends.cpp.types import ReferenceType, is_enum_type, unqualified
    name = 'operator' + operator
    if name not in OPERATOR_CODES or not ordinary_class_result_context(parser):
        return None
    rewritten = parser.cpp20 and operator in OPERATIONS
    if rewritten:
        found = _candidates(parser, operator, operands, coord)
    else:
        functions = _functions(parser, name, operands, coord)
        found = None if functions is None else viable_candidates(
            functions, argument_types(operands), parser.types, coord, [operand.null_pointer for operand in operands],
            [operand.lvalue or operand.assignment_result for operand in operands])
    if found is None:
        return None
    dtypes = [unqualified(operand.dtype) for operand in operands]

    def names_enumeration(candidate):
        plain = [unqualified(dtype.referent if isinstance(dtype, ReferenceType) else dtype)
                 for dtype in candidate.parameters]
        return any([is_enum_type(dtype) and dtype is parameter for dtype, parameter in zip(dtypes, plain)])
    found.viable[:] = [(candidate, ranks) for candidate, ranks in found.viable if names_enumeration(candidate)]
    if not found.viable:
        return None
    selected = best_viable(name, found, parser.types, coord)
    if not any([is_enum_type(dtype) and dtype.scoped for dtype in dtypes]) and any(
            [compare(operand.dtype, parameter, builtin_operand(dtype, parser.types, object_lvalue(operand)), parser.types,
                     operand.null_pointer) > 0
             for operand, parameter, dtype in zip(operands, selected.parameters, dtypes)]):
        raise CppDiagnostic('cpp.ambiguous-overload',
                            "'" + name + "' and the built-in operator match equally well", coord)
    return call(parser, operator, operands, coord) if rewritten else call_selected(
        parser, operator, operands, selected, coord)


def surrogate_call(parser, function, coord):
    """[over.call.object]/2: the function pointer that a class object without operator() converts to for a call.

    None if the class has an operator(). A conversion to a function pointer
    beside an operator() is not a candidate here.
    """
    from pcc.frontends.cpp.classes import require_complete
    from pcc.frontends.cpp.conversion_functions import converted, function_pointers, object_lvalue
    from pcc.frontends.cpp.inheritance import find_member
    from pcc.frontends.cpp.types import function_type, unqualified
    owner = unqualified(function.dtype)
    require_complete(owner, coord)
    if owner.definition is None or find_member(owner, 'operator()')[0] is not None:
        return None
    targets = function_pointers(function.dtype, object_lvalue(function))
    if not targets:
        raise CppDiagnostic('cpp.not-callable', "class '" + owner.name + "' has no operator()", coord)
    if len(targets) > 1 or function_type(targets[0]):
        raise CppDiagnostic('cpp.unsupported.class-operators',
                            'a call through a conversion to a function reference, or one of several conversions, is not '
                            'implemented', coord)
    return converted(parser, function, targets[0], coord)


def reject_without_candidate(parser, operator, operands, coord):
    """After `call` found nothing: [over.match.oper]/3 leaves the built-in operators.

    No operand here has a conversion function for one. A closure without
    captures can become a function pointer, which is not implemented.
    """
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.references import ordinary_class_result_context
    from pcc.frontends.cpp.types import unqualified
    owners = [owner for owner in (unqualified(operand.dtype) for operand in operands) if is_class_type(owner)]
    if ('operator' + operator in OPERATOR_CODES and ordinary_class_result_context(parser)
            and all(owner.definition is not None and owner.closure is None for owner in owners)):
        raise CppDiagnostic('cpp.no-viable-overload',
                            "no viable 'operator" + operator + "' for these operands", coord)


def _call(parser, operator, receiver, arguments, group, functions, coord):
    if group is not None:
        from pcc.frontends.cpp.members import call_member
        return call_member(parser, group, parser._unary_expression('&', receiver, coord), list(arguments), coord)
    return parser._call_expression(functions, [receiver, *arguments], coord)


def _prefers_builtin(parser, operator, operands, group, functions, coord):
    """[over.match.best]: whether the built-in operator wins over the operator functions.

    A class operand reaches the built-in one by its conversion function, which
    is worse than binding a parameter of its class. Another operand can prefer
    the promoted type of the built-in one.
    """
    from pcc.frontends.cpp.members import object_pointer_type, select_member_overload
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.sema import resolve_overload
    from pcc.frontends.cpp.types import PointerType, ReferenceType
    receiver, arguments = operands[0], [parser._decay_array(operand) for operand in operands[1:]]
    selected = parameters = None
    # [over.ics.rank] A viable unary member takes the receiver by a
    # standard conversion. Every built-in arithmetic or indirection
    # candidate needs a user-defined conversion of that same operand.
    unary = group is not None and not arguments and operator in ('+', '-', '~', '!', '*')
    if not unary:
        builtin = builtin_operands(parser, operator, operands)
        if builtin is None and operator != ',':
            return False
    if group is not None:
        address = Expression(receiver.node, PointerType(receiver.dtype))
        address.rvalue_object = receiver.rvalue_object or not receiver.lvalue
        selected = _selected(lambda: select_member_overload(parser, group, address, arguments, coord))
        if unary:
            if selected is not None:
                return False
            builtin = builtin_operands(parser, operator, operands)
            if builtin is None:
                return False
        if selected is not None:
            parameters = [ReferenceType(object_pointer_type(selected).pointee), *selected.parameters]
    if selected is None and functions is not None:
        decayed = [parser._decay_array(operand) for operand in operands]
        selected = _selected(lambda: resolve_overload(
            functions, [operand.dtype for operand in decayed], parser.types, coord,
            [operand.null_pointer for operand in decayed],
            [operand.lvalue or operand.assignment_result for operand in decayed]))
        if selected is not None:
            parameters = list(selected.parameters)
    if selected is None or builtin is None:
        return selected is None  # [over.match.oper]/9: a comma is the built-in one if no function is viable.
    return builtin_wins(parser, operator, operands, parameters, selected.template_origin is not None, builtin, coord)


def builtin_operands(parser, operator, operands):
    """The types that a built-in operator would take these operands as, or None without one."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.conversion_functions import builtin_operand, object_lvalue
    from pcc.frontends.cpp.types import is_enum_type, unqualified
    owners = [unqualified(operand.dtype) for operand in operands if is_class_type(operand.dtype)]
    if operator in ('=', '()', '->', '[]', '++', '--', ',') or operator in COMPOUND_ASSIGNMENTS and is_class_type(
            operands[0].dtype) or not any(owner.definition is not None and owner.definition.conversion_functions
                                          or owner.definition is not None and owner.definition.bases
                                          for owner in owners):
        return None
    if operator in ('!', '&&', '||'):
        # [over.built]/25, [conv]/4: the parameters are bool, to which explicit conversion functions convert, too.
        # The contextual conversion itself diagnoses a missing or ambiguous function.
        dtypes = [unqualified(operand.dtype) for operand in operands]
        if any(is_enum_type(dtype) and dtype.scoped for dtype in dtypes):
            return None
        return ['bool'] * len(operands)
    builtin = [builtin_operand(operand.dtype, parser.types, object_lvalue(operand)) for operand in operands]
    return None if any(dtype is None for dtype in builtin) else builtin


def builtin_wins(parser, operator, operands, parameters, yields, builtin, coord):
    """Whether the built-in operator is better than a function with these parameters, which `yields` in a tie."""
    from pcc.frontends.cpp.references import compare
    orders = [compare(operand.dtype, parameter, dtype, parser.types, operand.null_pointer)
              for operand, parameter, dtype in zip(operands, parameters, builtin)]
    better, worse = any(order < 0 for order in orders), any(order > 0 for order in orders)
    if better and worse or not better and not worse and not yields:
        raise CppDiagnostic('cpp.ambiguous-overload',
                            "'operator" + operator + "' and the built-in operator match equally well", coord)
    return not better


def _selected(resolve):
    """The candidate that overload resolution selects, or None without a viable one."""
    try:
        return resolve()
    except CppDiagnostic as error:
        if error.code == 'cpp.no-viable-overload':
            return None
        raise


def assigned_in_order(parser, receiver, argument, coord, use):
    """`use(argument)`, which evaluates `receiver`, sequenced after the evaluation of `argument`."""
    if _observable(receiver.node, getattr(parser.this_symbol, 'c_name', None)):
        return _right_operand_first(parser, argument, coord, use)
    return use(argument)


def _right_operand_first(parser, argument, coord, use):
    """[expr.ass]/1: the right operand of an assignment is sequenced before the left one.

    The operand is evaluated into a local: the address of its object, its
    value, or the object that a class prvalue creates.
    """
    from pcc.frontends.c.ast import c_ast
    from pcc.frontends.cpp.class_result_guards import pending_node
    from pcc.frontends.cpp.class_temporaries import after, through_object
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.references import xvalue
    from pcc.frontends.cpp.types import PointerType, array_type, function_type, unqualified
    if pending_node(argument.node):
        return through_object(parser, argument, coord, lambda held: use(xvalue(held, coord)))
    if function_type(argument.dtype):
        return use(argument)  # The name of a function has no side effect.
    if getattr(argument.dtype, 'cpp_braced_list', False):
        raise CppDiagnostic('cpp.unsupported.class-operators',
                            'the right operand of this assignment must be evaluated before the left one', coord)
    denoted = argument if argument.xvalue_object is None else argument.xvalue_object
    name = parser._fresh_projection_name('__pcc_cpp_right_operand_')
    held = c_ast.ID(name, coord)
    if denoted.lvalue and not argument.by_value and not argument.bit_field:
        node = denoted.node
        address = (node.expr if isinstance(node, c_ast.UnaryOp) and node.op == '*'
                   else c_ast.UnaryOp('&', node, coord))
        capture = parser._decl(name, PointerType(argument.dtype), coord, address)
        value = Expression(c_ast.UnaryOp('*', held, coord), argument.dtype, True,
                           constant_fact=argument.constant_fact)
        if denoted is not argument:
            value = xvalue(value, coord)
    elif is_class_type(argument.dtype) or array_type(argument.dtype):
        capture = parser._decl(name, unqualified(argument.dtype), coord, argument.node)
        value = xvalue(Expression(held, unqualified(argument.dtype), True, discarded_known=True), coord)
    else:
        dtype = unqualified(argument.dtype)
        capture = parser._decl(name, dtype, coord, argument.node)
        value = Expression(held, dtype, null_pointer=argument.null_pointer, constant_fact=argument.constant_fact)
    return after(parser, capture, use(value), coord)


def arrow_receiver(parser, expression, coord):
    """Apply each selected member once until built-in -> can take over."""
    from pcc.frontends.cpp.classes import is_class_type

    # [over.ref] repeats the operator on *its result*. The cv-qualified
    # receiver type and value category determine the next overload.
    seen = []
    while is_class_type(expression.dtype):
        state = (expression.dtype, expression.lvalue)
        if state in seen:
            raise CppDiagnostic('cpp.circular-arrow', 'circular operator-> delegation', coord)
        seen.append(state)
        selected = call(parser, '->', (expression,), coord)
        if selected is None:
            raise CppDiagnostic('cpp.invalid-member-access',
                                "'->' requires a class pointer or a viable operator->", coord)
        expression = selected
    return expression


def require_explicit_assignment_candidates(owner, group, arguments, coord):
    """Do not mistake an unsynthesized implicit copy for invalid overloads.

    An ordinary non-copy operator= does not suppress implicit copy assignment.
    Scalar/pointer calls cannot select that implicit candidate in this subset;
    a same-class argument must not enter an incomplete candidate set instead.
    """
    from pcc.frontends.cpp.types import ReferenceType, unqualified
    if len(arguments) != 1 or unqualified(arguments[0].dtype) is not owner:
        return
    for method in group.overloads:
        parameter, = method.parameters  # Declaration admission requires one.
        if isinstance(parameter, ReferenceType) and unqualified(parameter.referent) is owner:
            return
    raise CppDiagnostic('cpp.unsupported.class-assignment',
                        'explicit copy assignment requires an owned implicit special-member candidate', coord)
