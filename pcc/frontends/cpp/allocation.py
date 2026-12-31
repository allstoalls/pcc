"""Reserved nonallocating placement construction, not a heap/EH substitute.

N4659 [expr.new], [new.delete.placement], [class.cdtor], [basic.life].
The reserved (size_t, void*) form returns its pointer and does nothing else.
Other allocation functions retain their own identities and are never redirected
here. Initialization uses the existing complete-object constructor owner.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import c_size_type_name
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.constants import not_constant
from pcc.frontends.cpp.declarators import _scope_separator
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import resolve_overload
from pcc.frontends.cpp.operators import declaration_name
from pcc.frontends.cpp.types import (
    ALLOCATION_OPERATOR_CODES, ConstType, PointerType, ReferenceType, array_type, function_type, unqualified, vector_type,
)
from pcc.frontends.cpp.vector_types import functional as vector_value


OPERATOR_CODES = ALLOCATION_OPERATOR_CODES

def validate_declaration(parser, name, result, parameters, nonthrowing,
                         defining, member, storage, template_parameters, variadic):
    from pcc.frontends.cpp.operators import validate
    if name.value.startswith('operator""'):
        from pcc.frontends.cpp import user_literals
        if template_parameters:
            raise CppDiagnostic('cpp.unsupported.user-defined-literals',
                                'a literal operator template is not implemented', name.coord)
        user_literals.validate(name, parameters, member=member is not None, variadic=variadic,
                               linkage=parser.language_linkage)
        return
    validate(name, parameters, member=member is not None,
             static=member is not None and storage is not None, variadic=variadic)
    if name.value == 'operator=':
        from pcc.frontends.cpp.references import ordinary_class_result_context
        if defining and not template_parameters and not ordinary_class_result_context(parser):
            raise CppDiagnostic('cpp.unsupported.assignment-operators',
                                'assignment operator template bodies require their own semantic owner', name.coord)
        return
    if name.value not in OPERATOR_CODES:
        return
    if member is None and (parser.scope.namespace_path() or parser.scope.internal_linkage or parser.language_linkage == 'C'
                           or storage is not None and storage.value != 'extern'):
        raise CppDiagnostic('cpp.invalid-allocation-function',
                            'non-member allocation functions require global C++ linkage', name.coord)
    if template_parameters and member is None:
        raise CppDiagnostic('cpp.unsupported.allocation-templates',
                            'allocation function templates require dedicated overload rules', name.coord)
    size = c_size_type_name(parser.types.target_triple)
    allocation = name.value.startswith('operator new')
    expected_result = PointerType('void') if allocation else 'void'
    first = size if allocation else PointerType('void')
    if result != expected_result or not parameters or unqualified(parameters[0]) != first:
        raise CppDiagnostic('cpp.invalid-allocation-function',
                            'allocation/deallocation function has an invalid result or first parameter', name.coord)
    if member is not None:
        return  # class_allocation.py looks it up.
    reserved = not variadic and tuple(unqualified(p) for p in parameters) == (first, PointerType('void'))
    if reserved and not nonthrowing:
        raise CppDiagnostic('cpp.invalid-placement-function',
                            'the reserved placement function has a non-throwing exception specification', name.coord)
    if reserved and defining:
        raise CppDiagnostic('cpp.reserved-placement-definition',
                            'a program cannot replace a reserved standard placement function', name.coord)
    usual = {('operator new', (size,)), ('operator new[]', (size,)),
             ('operator delete', (PointerType('void'),)), ('operator delete', (PointerType('void'), size)),
             ('operator delete[]', (PointerType('void'),)), ('operator delete[]', (PointerType('void'), size))}
    if not allocation and nonthrowing is False and (name.value, tuple(unqualified(p) for p in parameters)) in usual:
        # [basic.stc.dynamic]/2: these are implicitly declared, and do not throw.
        raise CppDiagnostic('cpp.conflicting-exception-specification',
                            'function declarations have different exception specifications', name.coord)
    from pcc.frontends.cpp.class_allocation import alignment_type
    replaceable = any([alignment_type(p) or is_class_type(p.referent if isinstance(p, ReferenceType) else p) and unqualified(
        p.referent if isinstance(p, ReferenceType) else p).qualified_name == ('std', 'nothrow_t') for p in parameters[1:]])
    if defining and replaceable:
        # [replacement.functions]: the usual unaligned forms are replaceable and
        # called by new/delete-expressions (heap_allocation.py). Aligned and
        # nothrow replacements need their own selection rules. Another list of
        # parameters declares a function that no library provides.
        raise CppDiagnostic('cpp.unsupported.allocation-function-definitions',
                            'only the usual unaligned allocation functions can be replaced here', name.coord)


def global_new_ahead(parser):
    with parser.cursor.tentative():
        return _scope_separator(parser.cursor) is not None and parser._peek().value == 'new'


def global_delete_ahead(parser):
    with parser.cursor.tentative():
        return _scope_separator(parser.cursor) is not None and parser._peek().value == 'delete'


def _delete_operand(expression, coord):
    """Check known operand constraints without pretending to own deallocation."""
    from pcc.frontends.cpp.templates import dependent
    from pcc.frontends.cpp.types import FunctionType
    dtype = unqualified(expression.dtype)
    if dependent(dtype):
        return
    if dtype == 'nullptr':
        return
    if is_class_type(dtype):
        raise CppDiagnostic('cpp.unsupported.allocation',
                            'delete class conversions and deallocation lookup are not implemented', coord)
    if (not isinstance(dtype, PointerType) or unqualified(dtype.pointee) == 'void'
            or isinstance(unqualified(dtype.pointee), FunctionType)):
        raise CppDiagnostic('cpp.invalid-delete-operand', 'delete requires a pointer to an object', coord)


def lower_delete(parser, expression, global_only, array, coord):
    """Deallocation through the usual functions (heap_allocation.py)."""
    _delete_operand(expression, coord)
    from pcc.frontends.cpp.heap_allocation import lower_delete as lower_heap_delete
    return lower_heap_delete(parser, expression, global_only, array, coord)


def parse_delete(parser):
    """Retain dependent delete syntax/operand identity, never replay source tokens."""
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.templates import Pattern, dependent
    global_only = _scope_separator(parser.cursor) is not None
    token = parser._expect('delete')
    array = parser._accept('[') is not None
    if array:
        parser._expect(']')
    operand = parser._unary()
    parser._require_value(operand, allow_class=True)
    operand = parser._decay_array(operand)
    _delete_operand(operand, token.coord)
    if getattr(parser, 'class_template_method', None) is not None or (
            parser.template_function is not None and dependent(operand.dtype)):
        return Expression(Pattern('delete', token.coord, (global_only, array), [operand]), 'void')
    if parser.template_function is not None or parser.parsing_template or parser.instantiating_template:
        if not getattr(parser, 'class_template_instance', None):
            raise CppDiagnostic('cpp.unsupported.allocation-templates', 'dependent deallocation is not implemented',
                                token.coord)
    return lower_delete(parser, operand, global_only, array, token.coord)


def parse_allocating_new(parser, global_only, coord, nothrow=None):
    """`new type-id [count] new-initializer(opt)`, without a placement list or after `(std::nothrow)`."""
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.templates import Pattern, dependent
    in_class_template = getattr(parser, 'class_template_method', None) is not None and nothrow is None
    if (parser.template_function is not None or parser.parsing_template) and not in_class_template:
        raise CppDiagnostic('cpp.unsupported.allocation-templates', 'dependent allocation is not implemented', coord)
    if parser._peek().value == '(':
        raise CppDiagnostic('cpp.unsupported.new-type-id', 'parenthesized allocation type-ids are not implemented', coord)
    from pcc.frontends.cpp.deduction_guides import allocated_type
    dtype = allocated_type(parser) or parser._abstract_pointer_type(parser._type(check_lowering=False))
    if in_class_template and parser._peek().value == '[':
        from pcc.frontends.cpp.allocation_patterns import parse_array_new
        return parse_array_new(parser, global_only, coord, element=dtype)
    if parser._peek().value == '[':
        return _new_array(parser, dtype, global_only, coord, nothrow)
    if array_type(dtype) and not in_class_template and type(unqualified(dtype).bound) is int:
        # [expr.new]/5: `new A` for an array type `A` is the array form.
        plain = unqualified(dtype)
        return _new_array(parser, plain.element, global_only, coord, nothrow, count=parser._sizeof_result(plain.bound, coord))
    if in_class_template and parser._peek().value == '{':
        raise CppDiagnostic('cpp.unsupported.allocation', 'braced new-initializers are not implemented here', coord)
    kind, arguments = _new_initializer(parser, dtype, coord, pattern=in_class_template)
    if in_class_template:
        # Member Patterns are instantiated with the specialization's types.
        result = PointerType(dtype)
        return Expression(Pattern('new-object', coord, (global_only, dtype, kind), arguments),
                          result, constant_fact=not_constant(result, 'C++17 new-expression', coord))
    if dependent(dtype):
        raise CppDiagnostic('cpp.unsupported.allocation-templates', 'dependent allocation is not implemented', coord)
    from pcc.frontends.cpp.heap_allocation import lower_new
    return lower_new(parser, dtype, None, kind, arguments, global_only, coord, nothrow)


def _array_bound(parser, coord):
    """The value between the brackets of `new T[count]`, or None for `new T[]`."""
    from pcc.frontends.cpp.conversion_functions import constant_operand
    parser._expect('[')
    if parser._accept(']'):
        return None
    count = constant_operand(parser, parser._expression(), coord)
    parser._require_value(count)
    parser._expect(']')
    return count


def _element_bounds(parser, dtype, coord):
    """The element type of `new T[count][2][3]`, whose bounds after the first are ahead ([expr.new]/6)."""
    from pcc.frontends.cpp.constants import KNOWN, converted_fact
    from pcc.frontends.cpp.lowered_unit import constant_argument
    from pcc.frontends.cpp.types import ArrayType
    if parser._accept('[') is None:
        return dtype
    bound = constant_argument(parser, parser._expression, coord)
    parser._expect(']')
    fact = converted_fact(parser._constant_fact(bound), c_size_type_name(parser.types.target_triple), parser.types, coord)
    if not parser.types.integral_operand(bound.dtype) or fact.status != KNOWN or parser._constant_fact(bound).value <= 0:
        raise CppDiagnostic('cpp.invalid-new-array-bound',
                            'an array-new bound after the first is a positive integral constant', coord)
    return ArrayType(_element_bounds(parser, dtype, coord), fact.value)


def _new_array(parser, dtype, global_only, coord, nothrow=None, place=None, allocation=None, *, count=None):
    """The array form of a new-expression, from its `[` on, or after its type if `count` is given."""
    from pcc.frontends.cpp.heap_allocation import lower_new
    from pcc.frontends.cpp.templates import dependent, value_dependent
    if count is None:
        count = _array_bound(parser, coord)
        dtype = _element_bounds(parser, dtype, coord)
    if dependent(dtype) or count is not None and value_dependent(count):
        raise CppDiagnostic('cpp.unsupported.allocation-templates', 'dependent allocation is not implemented', coord)
    if count is None:
        return _new_listed_array(parser, dtype, global_only, coord, nothrow, place, allocation)
    if parser._peek().value == '{':
        from pcc.frontends.cpp.initializers import parse_initializer_list
        kind, arguments = 'list', [parse_initializer_list(parser)]
    else:
        kind, arguments = _new_initializer(parser, dtype, coord)
    return lower_new(parser, dtype, count, kind, arguments, global_only, coord, nothrow, place, allocation)


def _new_listed_array(parser, dtype, global_only, coord, nothrow, place=None, allocation=None):
    """`new T[]{...}`: the list gives the number of elements ([expr.new]/6 as of C++20, and P1009)."""
    from pcc.frontends.cpp.arrays import deduce_list_bound
    from pcc.frontends.cpp.heap_allocation import lower_new
    from pcc.frontends.cpp.initializers import parse_initializer_list
    from pcc.frontends.cpp.types import ArrayType
    if parser._peek().value != '{':
        raise CppDiagnostic('cpp.invalid-new-array-bound', 'an array-new without a bound requires a braced list', coord)
    initializer = parse_initializer_list(parser)
    bound = deduce_list_bound(ArrayType(dtype, None), initializer, parser.types).bound
    return lower_new(parser, dtype, parser._sizeof_result(bound, coord), 'list', [initializer], global_only, coord, nothrow,
                     place, allocation)


def _new_initializer(parser, dtype, coord, *, pattern=False):
    """The initialization of a new-initializer ([expr.new]/18), and its arguments.

    A braced list gives the value of `T{...}` as the only argument.
    """
    if parser._peek().value == '{':
        return 'list', [_list_value(parser, dtype, coord)]
    if parser._accept('(') is None:
        return 'default', []
    if parser._accept(')'):
        return 'value', []
    arguments = []
    while True:
        if is_class_type(dtype) and not pattern:
            from pcc.frontends.cpp.constructors import parse_constructor_argument
            arguments.append(parse_constructor_argument(parser))
        else:
            expression = parser._expression()
            if not pattern:
                from pcc.frontends.cpp.conversion_functions import converted
                expression = converted(parser, expression, unqualified(dtype), coord, direct=True)
            parser._require_value(expression)
            arguments.append(parser._decay_array(expression))
        if parser._accept(')'):
            return 'direct', arguments
        parser._expect(',')


def _list_value(parser, dtype, coord):
    """[dcl.init.list]/3: the value of `T{...}` for the allocated type."""
    from pcc.frontends.cpp.initializers import check_list_conversion
    from pcc.frontends.cpp.parser import Expression
    dtype = unqualified(dtype)
    if is_class_type(dtype):
        from pcc.frontends.cpp.class_values import temporary
        return temporary(parser, dtype, coord)
    if vector_type(dtype):
        return vector_value(parser, dtype, coord)
    parser._expect('{')
    if parser._peek().value == '}':
        zero = parser._literal('int', '0', 'nullptr' if dtype == 'nullptr' else 'int', coord, 0)
        node = parser._convert(zero, dtype, coord, force=True)
    else:
        if parser._peek().value == '{':
            raise CppDiagnostic('cpp.invalid-scalar-initializer',
                                'a scalar initializer list cannot contain another braced list', coord)
        from pcc.frontends.cpp.conversion_functions import converted
        expression = parser._decay_array(converted(parser, parser._expression(), dtype, coord))
        parser._require_value(expression)
        if parser.types.arithmetic_operand(dtype):
            check_list_conversion(expression, dtype, parser.types, coord)
        node = parser._convert(expression, dtype, coord)
        if parser._accept(',') and parser._peek().value != '}':
            raise CppDiagnostic('cpp.too-many-initializers', 'a scalar takes at most one initializer', coord)
    parser._expect('}')
    return Expression(node, dtype)


def _nothrow(expression):
    """Whether the placement argument is a `std::nothrow_t` object ([new.delete.single]/5)."""
    dtype = unqualified(expression.dtype)
    return is_class_type(dtype) and dtype.qualified_name == ('std', 'nothrow_t') and expression.lvalue


def instantiate_new(parser, pattern, bindings, environment):
    global_only, dtype, kind = pattern.value
    dtype = parser._substitute_pattern_type(dtype, bindings, pattern.coord)
    children = [parser._instantiate_expression(child, bindings, environment) for child in pattern.children]
    from pcc.frontends.cpp.heap_allocation import lower_new
    return lower_new(parser, dtype, None, kind, children, global_only, pattern.coord)


def _cast(parser, node, dtype, coord):
    return c_ast.Cast(c_ast.Typename(None, [], parser._scalar_type(None, dtype, coord), coord), node, coord)


def parse_new(parser):
    global_only = _scope_separator(parser.cursor) is not None
    token = parser._expect('new')
    coord = token.coord
    if parser._peek().value != '(':
        return parse_allocating_new(parser, global_only, coord)
    from pcc.frontends.cpp.member_placement_patterns import active_definition, capture_group, retain
    patterned = active_definition(parser)
    if (parser.template_function is not None or parser.parsing_template or parser.instantiating_template) and not patterned:
        raise CppDiagnostic('cpp.unsupported.allocation-templates', 'dependent allocation is not implemented', coord)
    allocation_group = capture_group(parser)
    parser._expect('(')
    if parser._is_type(parser._peek()):
        raise CppDiagnostic('cpp.unsupported.new-type-id', 'parenthesized allocation type-ids are not implemented', coord)
    placement = []
    while True:
        expression = parser._expression()
        if not placement and not patterned and parser._peek().value == ')' and _nothrow(expression):
            parser._expect(')')
            return parse_allocating_new(parser, global_only, coord, expression)
        parser._require_value(expression, allow_class=not patterned)
        placement.append(parser._decay_array(expression))
        if parser._accept(')'):
            break
        parser._expect(',')
    dtype = parser._abstract_pointer_type(parser._type(check_lowering=False))
    if parser._peek().value == '[' and not patterned:
        return _placed_array(parser, dtype, placement, global_only, coord)
    if parser._peek().value == '[' or array_type(dtype):
        raise CppDiagnostic('cpp.unsupported.array-new', 'placement new of this array type is not implemented here', coord)
    if not patterned:
        check_reserved_placement(parser, dtype, placement, global_only, allocation_group, coord)
    else:
        from pcc.frontends.cpp.templates import dependent, value_dependent
        if not dependent(dtype):
            # Concrete constraints are definition-time obligations even in a
            # never-instantiated member template. No lowering/evaluation here.
            check_placement_object(dtype, global_only, coord)
            if not any(value_dependent(arg) for arg in placement):
                check_reserved_placement(parser, dtype, placement, global_only, allocation_group, coord)
    if patterned and parser._peek().value == '{':
        raise CppDiagnostic('cpp.unsupported.placement-list-initialization', 'placement list initialization requires its distinct rules', coord)
    initialization_kind, arguments = _new_initializer(parser, dtype, coord, pattern=patterned)
    if patterned:
        initialization_kind = 'default' if initialization_kind == 'direct' else initialization_kind
        return retain(parser, dtype, placement, arguments, initialization_kind,
                      global_only, allocation_group, coord)
    return lower_reserved_placement(parser, dtype, placement, arguments,
                                    initialization_kind, global_only, allocation_group, coord)


def check_placement_object(dtype, global_only, coord):
    """Non-emitting complete allocated-object constraints."""
    if not is_class_type(dtype):
        if isinstance(dtype, ReferenceType) or unqualified(dtype) == 'void' or function_type(dtype):
            raise CppDiagnostic('cpp.invalid-new-type', 'new requires a complete object type', coord)
        return unqualified(dtype)
    complete_layout = getattr(unqualified(dtype), 'complete_layout', None)
    if complete_layout is not None and not unqualified(dtype).complete:
        complete_layout(coord)
    require_complete(dtype, coord)
    from pcc.frontends.cpp.virtual_functions import require_concrete
    require_concrete(dtype, coord)
    owner = unqualified(dtype)
    from pcc.frontends.cpp.arrays import require_trivial_member_array
    for member in owner.definition.members:
        if array_type(member.dtype):
            require_trivial_member_array(member.dtype, member.coord, allow_class=True)
    return owner


def check_reserved_placement(parser, dtype, placement, global_only, allocation_group, coord):
    """Pre-initializer validation. Returns the allocated type, and the function to call if it is no reserved one."""
    owner = check_placement_object(dtype, global_only, coord)
    allocation = _placement(parser, dtype, placement, global_only, allocation_group, False, coord)
    return owner, None if allocation.reserved() else allocation


def _placed_array(parser, dtype, placement, global_only, coord):
    """`new (place) T[count]`, with the storage that `operator new[](size_t, void *)` or another function returns."""
    check_placement_object(dtype, global_only, coord)
    allocation = _placement(parser, dtype, placement, global_only,
                            parser.scope.global_scope().names.get('operator new[]'), True, coord)
    if not allocation.reserved():
        return _new_array(parser, dtype, global_only, coord, allocation=allocation)
    return _new_array(parser, dtype, global_only, coord, place=allocation.place())


def _placement(parser, dtype, placement, global_only, group, array, coord):
    """The function that the placement arguments select, in the class of the object or among the global ones."""
    from pcc.frontends.cpp.class_allocation import Allocation, class_functions
    from pcc.frontends.cpp.size_queries import object_layout
    own, naming = class_functions(dtype, 'operator new[]' if array else 'operator new', global_only)
    if own is not None:
        group = own
    if group is None or group.kind != 'function':
        raise CppDiagnostic('cpp.undeclared-allocation-function', 'placement new requires its allocation function declaration', coord)
    alignment = object_layout(unqualified(dtype), parser.types, coord).alignment
    return Allocation(parser, dtype, array, group, naming, placement, alignment, global_only, coord)


def lower_reserved_placement(parser, dtype, placement, arguments, initialization_kind,
                             global_only, allocation_group, coord):
    """One reserved placement owner for ordinary and instantiated expressions."""
    from pcc.frontends.cpp.heap_allocation import initialize, lower_new
    from pcc.frontends.cpp.parser import Expression
    owner, allocation = check_reserved_placement(parser, dtype, placement, global_only, allocation_group, coord)
    if allocation is not None:
        kind = 'direct' if arguments and initialization_kind == 'default' else initialization_kind
        return lower_new(parser, dtype, None, kind, arguments, global_only, coord, allocation=allocation)
    name = parser._fresh_projection_name('__pcc_cpp_placement_')
    pointer_type = PointerType(dtype)
    storage = parser._convert(placement[0], PointerType('void'), coord)
    temporary = parser._decl(name, pointer_type, coord, _cast(parser, storage, pointer_type, coord))
    address = c_ast.ID(name, coord)
    # Initialization can write a const complete object; the returned pointer
    # retains const. This internal this conversion does not relax source casts.
    this_address = _cast(parser, address, PointerType(owner), coord) if isinstance(dtype, ConstType) else address
    # No initializer and () both select a default constructor but differ in
    # default/value initialization. Only a non-user-provided selected C1 can
    # require the preceding value-initialization zero phase.
    if arguments and initialization_kind == 'default':
        initialization_kind = 'direct'
    calls = initialize(parser, dtype, initialization_kind, arguments, this_address, coord)
    node = c_ast.StmtExpr(c_ast.Compound([temporary, *calls, c_ast.ID(name, coord)], coord), coord)
    return Expression(node, pointer_type, constant_fact=not_constant(pointer_type, 'placement construction', coord))


def qualified_pseudo_destructor(parser, expression, operator):
    """`p->T::~T()` and `p->n::T::~T()` for a scalar, or None if something else follows ([basic.lookup.qual]/6)."""
    from pcc.frontends.cpp.declarators import QualifiedName, separator_at
    tokens, index, names = parser.cursor.tokens, parser.cursor.position, []
    while tokens[index].kind == 'ID' and (tokens[index + 1].value == '::' or separator_at(tokens, index + 1)):
        names.append(tokens[index])
        index += 2 if tokens[index + 1].value == '::' else 3
    if not names or tokens[index].value != '~' or tokens[index + 1].kind != 'ID':
        return None
    coord = operator.coord
    if operator.value == '->' and not isinstance(unqualified(expression.dtype), PointerType):
        return None
    held = parser._unary_expression('*', expression, coord) if operator.value == '->' else expression
    if is_class_type(held.dtype) or not held.lvalue:
        return None
    parser.cursor.position = index + 2
    for last in (names[-1], tokens[index + 1]):
        name = QualifiedName((*names[:-1], last))
        _require_named(parser, name, held.dtype, coord)
    return _pseudo_destructor(parser, name, held.dtype, parser._unary_expression('&', held, coord).node, coord)


def _require_named(parser, name, dtype, coord):
    named = parser.scope.resolve_name(name)
    if named is None or named.kind != 'type' or unqualified(named.dtype) != unqualified(dtype):
        raise CppDiagnostic('cpp.destructor-type-mismatch', 'destructor name must denote the type of the object', coord)
    return named


def _pseudo_destructor(parser, name, dtype, address, coord):
    """[expr.pseudo]: the only effect is the evaluation of the operand."""
    from pcc.frontends.cpp.parser import Expression
    if array_type(dtype) or function_type(dtype):
        raise CppDiagnostic('cpp.invalid-destructor-receiver', 'a pseudo-destructor call requires a scalar', coord)
    named = _require_named(parser, name, dtype, coord)
    parser.scope.check_member_access(named, coord)
    parser._expect('(')
    parser._expect(')')
    return Expression(_cast(parser, address, 'void', coord), 'void',
                      constant_fact=not_constant('void', 'pseudo-destructor call', coord))


def explicit_destructor(parser, expression, operator, *, qualified=False):
    """`x.~T()` or `p->~T()`; a `qualified` name calls the destructor of its class ([class.dtor]/14)."""
    from pcc.frontends.cpp.parser import Expression
    coord = operator.coord
    parser._expect('~')
    name = parser._name()
    if name.global_scope or len(name.parts) != 1:
        raise CppDiagnostic('cpp.invalid-destructor-name', 'qualification must precede the destructor tilde', coord)
    if parser.template_function is not None or parser.instantiating_template:
        raise CppDiagnostic('cpp.unsupported.dependent-destruction', 'dependent destructor lookup is not implemented', coord)
    receiver = unqualified(expression.dtype)
    if operator.value == '->':
        if not isinstance(receiver, PointerType):
            raise CppDiagnostic('cpp.invalid-destructor-receiver', 'arrow destruction requires an object pointer', coord)
        dtype = receiver.pointee
        address = expression.node
    else:
        dtype = expression.dtype
        if not expression.lvalue:
            raise CppDiagnostic('cpp.unsupported.temporary-destruction', 'temporary explicit destruction is not implemented', coord)
        address = parser._unary_expression('&', expression, coord).node
    if not is_class_type(dtype):
        return _pseudo_destructor(parser, name, dtype, address, coord)
    owner = unqualified(dtype)
    complete_layout = getattr(owner, 'complete_layout', None)
    if complete_layout is not None and not owner.complete:
        complete_layout(coord)
    require_complete(dtype, coord)
    # [basic.lookup.classref]/3 requires both contexts, not class-first
    # hiding: an outer alias may name T even when a class member does not.
    context_name = parser.scope.resolve_name(name)
    # Class member lookup must not walk into the owner's enclosing namespace.
    # The current class model keeps the injected class declaration there, so
    # recover only that one nominal identity explicitly, not arbitrary names.
    class_name = owner.definition.scope.names.get(name.identifier.value)
    injected = class_name is None and name.identifier.value == owner.name
    if injected:
        class_name = owner.declaration_scope.names.get(owner.name)
    arguments = parser._peek().value == '<'

    def matches(candidate):
        return candidate is not None and (
            candidate.kind == 'type' and unqualified(candidate.dtype) == owner
            or candidate.kind == 'alias-template' and arguments
            or candidate is getattr(owner, 'template_origin', None))
    named = context_name if matches(context_name) else class_name
    if (not matches(named) and name.identifier.value == owner.name
            and class_name is not None and class_name.kind != 'type'):
        raise CppDiagnostic('cpp.unsupported.destructor-hidden-name',
                            'destructor type-only lookup with a hidden injected name is not implemented', coord)
    if not matches(named):
        raise CppDiagnostic('cpp.destructor-type-mismatch', 'destructor name must denote the receiver class', coord)
    # Owner lookup is not permission to use a private alias from the caller. [class]/2: the injected name is public.
    if not injected or named is not class_name:
        parser.scope.check_member_access(named, coord)
    if arguments:
        from pcc.frontends.cpp.alias_templates import named_type
        from pcc.frontends.cpp.class_templates import specialize
        template = getattr(owner, 'template_origin', None)
        if template is None and named.kind != 'alias-template':
            raise CppDiagnostic('cpp.invalid-destructor-name', 'the class is no specialization of a template', coord)
        given = (named_type(parser, named, coord).dtype if named.kind == 'alias-template'
                 else specialize(parser, template, coord))
        if unqualified(given) is not owner:
            raise CppDiagnostic('cpp.destructor-type-mismatch', 'destructor name must denote the receiver class', coord)
    parser._expect('(')
    parser._expect(')')
    destructor = owner.definition.destructor
    from pcc.frontends.cpp.member_initialization import requires_destruction
    if destructor is None and requires_destruction(owner):
        raise CppDiagnostic('cpp.unsupported.destructor-subobjects',
                            'implicit member destruction requires its lifetime owner', coord)
    if destructor is not None:
        from pcc.frontends.cpp.destructors import check_usable, request_body
        check_usable(parser.scope, destructor, coord)
        request_body(parser, destructor, coord)
        from pcc.frontends.cpp.exceptions import declare_nonthrowing
        declare_nonthrowing(parser, destructor)
    saved = parser._fresh_projection_name('__pcc_cpp_destroy_')
    temporary = parser._decl(saved, PointerType(dtype), coord, address)
    pointer = _cast(parser, c_ast.ID(saved, coord), PointerType(owner), coord)
    from pcc.frontends.cpp.virtual_tables import complete_arguments
    function = None if destructor is None else c_ast.ID(destructor.c_name, coord)
    if getattr(destructor, 'method_virtual', False) and not qualified:
        # [class.dtor]/14: an unqualified explicit call invokes the final overrider.
        from pcc.frontends.cpp.virtual_functions import callee
        function = callee(destructor, c_ast.ID(saved, coord), coord)
        if parser.unevaluated_depth and destructor.nonthrowing:
            parser.nonthrowing_entries.append(function)
    tables = [] if getattr(destructor, 'method_virtual', False) and not qualified else complete_arguments(owner, coord)
    effect = (c_ast.FuncCall(function, c_ast.ExprList([pointer, *tables], coord), coord)
              if destructor is not None else _cast(parser, c_ast.ID(saved, coord), 'void', coord))
    node = c_ast.StmtExpr(c_ast.Compound([temporary, effect], coord), coord)
    return Expression(node, 'void', constant_fact=not_constant('void', 'explicit destruction', coord))
