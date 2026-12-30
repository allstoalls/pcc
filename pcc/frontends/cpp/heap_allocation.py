"""Allocating new/delete expressions over the global replaceable allocation functions.

N4659 [expr.new], [expr.delete], [basic.stc.dynamic]/2, [new.delete.single],
[new.delete.array]. Every translation unit implicitly declares the usual
global allocation and deallocation functions; their Itanium names are
_Znwm/_Znam/_ZdlPv/_ZdlPvm/_ZdaPv/_ZdaPvm on LP64 targets; on Windows, where
size_t is an unsigned long long, y stands in place of m. A new-expression
calls `operator new(sizeof(T))` (or `operator new[](n * sizeof(E))`) and then
initializes the object; a delete-expression of a non-null pointer destroys the
object and calls the sized `operator delete` ([expr.delete]/10 selects the
sized usual function for a complete type) or the unsized `operator delete[]`
for an array, whose elements class_arrays.py constructs and destroys. The allocation functions come from the program
(replacements) or from the owned default definitions linked by the driver.

The default allocation function throws std::bad_alloc if it fails, and an array
size that overflows (or a negative count) is passed as SIZE_MAX so that
allocation fails, as the Itanium ABI permits. `new (std::nothrow) T` calls the
allocation function that returns null instead, and then initializes nothing
([expr.new]/16). An exception from the initialization calls the matching
deallocation function ([expr.new]/22). Class-specific allocation functions,
placement forms other than the reserved one, over-aligned types and
multidimensional arrays remain explicit gaps.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import c_size_type_name
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.constants import KNOWN, not_constant
from pcc.frontends.cpp.class_arrays import cookie
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, array_type, function_type, unqualified, vector_type,
)
from pcc.frontends.cpp.vector_types import listed as vector_value

ALLOCATION_NAMES = {
    ('new', False): '_Znwm', ('new', True): '_Znam',
    ('delete', False): '_ZdlPvm', ('delete', True): '_ZdaPv',
}


def allocation_name(operation, array, size_type):
    """The usual allocation function for a target's std::size_t."""
    name = ALLOCATION_NAMES[(operation, array)]
    if size_type == 'unsigned long long' and name[-1] == 'm':
        return name[:-1] + 'y'
    return name


def unsupported(coord, message):
    raise CppDiagnostic('cpp.unsupported.allocation', message, coord)


def _prototype(parser, c_name, result, parameters, coord):
    """Publish one C prototype for an implicitly declared global allocation function."""
    published = parser.__dict__.setdefault('allocation_prototypes', set())
    if c_name in published:
        return
    published.add(c_name)
    declaration = parser._decl(c_name, result, coord)
    params = [parser._decl('__pcc_cpp_allocation_' + str(index), dtype, coord)
              for index, dtype in enumerate(parameters)]
    declaration.type = c_ast.FuncDecl(c_ast.ParamList(params, coord), declaration.type, coord)
    parser.class_template_declarations.append(declaration)


def _call(parser, c_name, result, parameters, arguments, coord):
    _prototype(parser, c_name, result, parameters, coord)
    return c_ast.FuncCall(c_ast.ID(c_name, coord), c_ast.ExprList(arguments, coord), coord)


def _cast(parser, node, dtype, coord):
    return c_ast.Cast(c_ast.Typename(None, [], parser._scalar_type(None, dtype, coord), coord), node, coord)


def _no_class_allocation_functions(dtype, global_only, coord):
    owner = unqualified(dtype)
    if not global_only and is_class_type(owner):
        names = owner.definition.scope.names
        if any(name in names for name in ('operator new', 'operator new[]', 'operator delete', 'operator delete[]')):
            raise CppDiagnostic('cpp.unsupported.class-allocation-functions',
                                'class-specific allocation lookup is not implemented', coord)


def check_new_type(parser, dtype, coord):
    plain = unqualified(dtype)
    if isinstance(plain, ReferenceType) or plain == 'void' or function_type(plain):
        raise CppDiagnostic('cpp.invalid-new-type', 'new requires a complete object type', coord)
    if array_type(plain):
        unsupported(coord, 'new of an array type-id or multidimensional array-new is not implemented')
    require_complete(plain, coord)
    from pcc.frontends.cpp.virtual_functions import require_concrete
    require_concrete(plain, coord)
    from pcc.frontends.cpp.size_queries import object_layout
    if object_layout(plain, parser.types, coord).alignment > 16:
        unsupported(coord, 'over-aligned allocation requires the align_val_t allocation functions')


def _allocate(parser, array, size_type, size, nothrow, coord):
    if nothrow is None:
        return _call(parser, allocation_name('new', array, size_type), PointerType('void'), (size_type,), [size], coord)
    # std::nothrow comes from <new>, which declares this function.
    argument = parser._unary_expression('&', nothrow, coord).node
    return c_ast.FuncCall(c_ast.ID(allocation_name('new', array, size_type) + 'RKSt9nothrow_t', coord),
                          c_ast.ExprList([size, argument], coord), coord)


def _deallocate(parser, name, size_type, element_size, nothrow, coord):
    """Free the storage of one object, also when its initialization threw ([expr.new]/22)."""
    pointer = _cast(parser, c_ast.ID(name, coord), PointerType('void'), coord)
    if nothrow is None:
        size = parser._sizeof_result(element_size, coord).node
        return _call(parser, allocation_name('delete', False, size_type), 'void', (PointerType('void'), size_type),
                     [pointer, size], coord)
    argument = parser._unary_expression('&', nothrow, coord).node
    return c_ast.FuncCall(c_ast.ID('_ZdlPvRKSt9nothrow_t', coord), c_ast.ExprList([pointer, argument], coord), coord)


def lower_new(parser, dtype, count, kind, arguments, global_only, coord, nothrow=None):
    """`new T`, `new T()`, `new T(args)`, `new E[count]` after Sema of the operands.

    ``kind`` is 'default', 'value', 'direct' or 'list'; ``count`` is None for a
    non-array new, and ``nothrow`` is the placement argument std::nothrow or
    None. Returns the typed Expression of the new pointer.
    """
    from pcc.frontends.cpp.parser import Expression
    check_new_type(parser, dtype, coord)
    _no_class_allocation_functions(dtype, global_only, coord)
    from pcc.frontends.cpp.size_queries import sizeof_type
    size_type = c_size_type_name(parser.types.target_triple)
    element_size = sizeof_type(dtype, parser.types, coord)
    pointer_type = PointerType(dtype)
    name = parser._fresh_projection_name('__pcc_cpp_new_')
    items = []
    if count is None:
        size = parser._sizeof_result(element_size, coord).node
        raw = _allocate(parser, False, size_type, size, nothrow, coord)
    else:
        if arguments and kind != 'list':
            raise CppDiagnostic('cpp.invalid-initializer', 'the elements of an array-new take no parenthesized values', coord)
        if not parser.types.integral_operand(count.dtype):
            raise CppDiagnostic('cpp.invalid-new-array-bound', 'an array-new bound must have integral or unscoped enum type',
                                coord)
        fact = count.constant_fact
        if fact is not None and fact.status == KNOWN and fact.value < 0:
            raise CppDiagnostic('cpp.invalid-new-array-bound', 'a constant array-new bound cannot be negative', coord)
        if kind == 'default' and isinstance(dtype, ConstType) and not (
                is_class_type(unqualified(dtype)) and unqualified(dtype).definition.const_default_constructible):
            raise CppDiagnostic('cpp.const-initializer', 'const objects require an initializer', coord)
        from pcc.frontends.cpp.types import is_enum_type
        count_base = unqualified(count.dtype)
        count_base = count_base.underlying if is_enum_type(count_base) else count_base
        count_name = parser._fresh_projection_name('__pcc_cpp_new_count_')
        items.append(parser._decl(count_name, count.dtype, coord, count.node))
        count_id = c_ast.ID(count_name, coord)
        limit = (1 << parser.types.width(size_type)) - 1
        reserved, sized = cookie(parser, dtype, coord)
        maximum = parser._sizeof_result((limit - reserved) // element_size, coord).node
        all_ones = parser._sizeof_result(limit, coord).node
        as_size = _cast(parser, count_id, size_type, coord)
        too_large = c_ast.BinaryOp('>', as_size, maximum, coord)
        if not parser.types.unsigned(count_base):
            too_large = c_ast.BinaryOp('||', c_ast.BinaryOp('<', c_ast.ID(count_name, coord),
                                                             c_ast.Constant('int', '0', coord), coord), too_large, coord)
        clauses = arguments[0].clauses if kind == 'list' else ()
        if clauses:
            if fact is not None and fact.status == KNOWN and fact.value < len(clauses):
                raise CppDiagnostic('cpp.too-many-initializers', 'too many array initializer clauses', coord)
            too_large = c_ast.BinaryOp('||', too_large, c_ast.BinaryOp(
                '<', _cast(parser, c_ast.ID(count_name, coord), size_type, coord),
                parser._sizeof_result(len(clauses), coord).node, coord), coord)
        # [expr.new]/7: an invalid size makes allocation fail (Itanium: pass SIZE_MAX).
        size = c_ast.BinaryOp('*', _cast(parser, c_ast.ID(count_name, coord), size_type, coord),
                              parser._sizeof_result(element_size, coord).node, coord)
        if reserved:
            size = c_ast.BinaryOp('+', size, parser._sizeof_result(reserved, coord).node, coord)
        raw = _allocate(parser, True, size_type, c_ast.TernaryOp(too_large, all_ones, size, coord), nothrow, coord)
        items.extend(_new_elements(parser, dtype, count_name, kind, clauses, name, raw, reserved, sized, size_type,
                                   element_size, nothrow, coord))
        items.append(c_ast.ID(name, coord))
        return Expression(c_ast.StmtExpr(c_ast.Compound(items, coord), coord), pointer_type,
                          constant_fact=not_constant(pointer_type, 'C++17 new-expression', coord))
    items.append(parser._decl(name, pointer_type, coord, _cast(parser, raw, pointer_type, coord)))
    pointer = c_ast.ID(name, coord)
    initialization = initialize(parser, dtype, kind, arguments, pointer, coord)
    if arguments or is_class_type(dtype) and initialization:
        region = c_ast.UnwindRegion(_deallocate(parser, name, size_type, element_size, nothrow, coord), True, coord)
        initialization = [region, *initialization, c_ast.UnwindLeave(region, None, coord)]
    if nothrow is not None and initialization:
        initialization = [c_ast.If(c_ast.ID(name, coord), c_ast.Compound(initialization, coord), None, coord)]
    items.extend(initialization)
    items.append(c_ast.ID(name, coord))
    node = c_ast.StmtExpr(c_ast.Compound(items, coord), coord)
    return Expression(node, pointer_type, constant_fact=not_constant(pointer_type, 'C++17 new-expression', coord))


def _bytes_before(parser, name, count, coord):
    """The address `count` bytes before the elements, as a `size_t *`."""
    size_type = c_size_type_name(parser.types.target_triple)
    start = _cast(parser, c_ast.ID(name, coord), PointerType('char'), coord)
    return _cast(parser, c_ast.BinaryOp('-', start, c_ast.Constant('int', str(count), coord), coord),
                 PointerType(size_type), coord)


def _new_elements(parser, dtype, count_name, kind, clauses, name, raw, reserved, sized, size_type, element_size, nothrow, coord):
    """Declare the pointer `name` to the first element, and construct the elements."""
    from pcc.frontends.cpp.class_arrays import Construction, constructed_elements, zero_elements
    pointer_type, storage = PointerType(dtype), parser._fresh_projection_name('__pcc_cpp_storage_')
    items = [parser._decl(storage, PointerType('char'), coord, _cast(parser, raw, PointerType('char'), coord))]
    first = c_ast.BinaryOp('+', c_ast.ID(storage, coord), c_ast.Constant('int', str(reserved), coord), coord)
    if reserved and nothrow is not None:
        first = c_ast.TernaryOp(c_ast.ID(storage, coord), first, c_ast.ID(storage, coord), coord)
    items.append(parser._decl(name, pointer_type, coord, _cast(parser, first, pointer_type, coord)))
    steps = []
    if reserved:
        steps.append(c_ast.Assignment('=', c_ast.UnaryOp('*', _bytes_before(parser, name, 8, coord), coord),
                                      _cast(parser, c_ast.ID(count_name, coord), size_type, coord), coord))
    if sized:
        steps.append(c_ast.Assignment('=', c_ast.UnaryOp('*', _bytes_before(parser, name, 16, coord), coord),
                                      parser._sizeof_result(element_size, coord).node, coord))
    end = _cast(parser, c_ast.ID(count_name, coord), size_type, coord)
    if constructed_elements(dtype) or clauses:
        elements = parser._fresh_projection_name('__pcc_cpp_first_')
        plain = PointerType(unqualified(dtype))
        construction = Construction(parser, dtype, elements, coord)
        construction.begin()
        construction.clauses(clauses)
        construction.rest(end, kind)
        region = c_ast.UnwindRegion(_deallocate_array(parser, c_ast.ID(storage, coord), nothrow, coord), True, coord)
        steps += [region, parser._decl(elements, plain, coord, _cast(parser, c_ast.ID(name, coord), plain, coord)),
                  *construction.end(), c_ast.UnwindLeave(region, None, coord)]
    elif kind != 'default':
        steps.append(zero_elements(c_ast.ID(name, coord), end, parser._sizeof_result(element_size, coord).node, coord))
    if nothrow is not None and steps:
        steps = [c_ast.If(c_ast.ID(storage, coord), c_ast.Compound(steps, coord), None, coord)]
    return items + steps


def _deallocate_array(parser, address, nothrow, coord):
    void_pointer = _cast(parser, address, PointerType('void'), coord)
    if nothrow is None:
        return _call(parser, ALLOCATION_NAMES[('delete', True)], 'void', (PointerType('void'),), [void_pointer], coord)
    argument = parser._unary_expression('&', nothrow, coord).node
    return c_ast.FuncCall(c_ast.ID(ALLOCATION_NAMES[('delete', True)] + 'RKSt9nothrow_t', coord),
                          c_ast.ExprList([void_pointer, argument], coord), coord)


def initialize(parser, dtype, kind, arguments, pointer, coord):
    """The statements that initialize the new object of type `dtype` at `pointer`."""
    from pcc.frontends.cpp.empty_values import empty_value
    plain = unqualified(dtype)
    if kind == 'default' and isinstance(dtype, ConstType) and not (
            is_class_type(plain) and plain.definition.const_default_constructible):
        raise CppDiagnostic('cpp.const-initializer', 'const objects require an initializer', coord)
    if is_class_type(plain):
        definition = plain.definition
        copied = len(arguments) == 1 and unqualified(arguments[0].dtype) is plain
        if copied and empty_value(plain) and not arguments[0].lvalue and arguments[0].xvalue_object is None:
            return [arguments[0].node]  # Such an object has no value to store.
        if copied:
            from pcc.frontends.cpp.class_result_guards import pending_node
            if pending_node(arguments[0].node):
                # [dcl.init]/17.6.1: the prvalue constructs the new object itself.
                from pcc.frontends.cpp.class_result_lifetimes import construct
                from pcc.frontends.cpp.parser import Expression
                return [construct(parser, arguments[0], plain, Expression(pointer, PointerType(plain)), coord)]
        if definition.constructors.overloads or copied:
            from pcc.frontends.cpp.constructors import constructor_call
            # Only value-initialization adds the zeroing phase before C1.
            initialization = 'value' if kind == 'value' else 'default'
            return [constructor_call(parser, plain, list(arguments), pointer, coord,
                                     initialization_kind=initialization, object_type=dtype,
                                     temporaries=True, prvalue=True)]
        if kind == 'direct':
            unsupported(coord, 'parenthesized aggregate initialization of a new object is not implemented')
        # A class whose implicit default constructor does something declares it
        # (implicit_members.py), so this one only has to become zero.
        if definition.dynamic:
            raise CppDiagnostic('cpp.unsupported.destructor-subobjects',
                                'implicit non-trivial construction of a new object requires special-member synthesis',
                                coord)
        if kind == 'default':
            return []
        from pcc.frontends.cpp.classes import empty_list_initialize
        value = empty_list_initialize(dtype, coord, scope=parser.scope)
        literal = c_ast.CompoundLiteral(c_ast.Typename(None, [], parser._scalar_type(None, plain, coord), coord),
                                        value, coord)
        return [c_ast.Assignment('=', c_ast.UnaryOp('*', pointer, coord), literal, coord)]
    if kind == 'default':
        return []
    if kind == 'value':
        from pcc.frontends.cpp.initializers import ListInitializer
        zero = parser._literal('int', '0', 'int', coord, 0)
        value = (vector_value(parser, plain, ListInitializer([], coord), coord).node if vector_type(plain)
                 else parser._convert(zero, plain, coord, force=True))
    else:
        if len(arguments) != 1:
            raise CppDiagnostic('cpp.invalid-initializer', 'a scalar new-initializer takes one expression', coord)
        value = parser._convert(arguments[0], plain, coord)
    return [c_ast.Assignment('=', c_ast.UnaryOp('*', pointer, coord), value, coord)]


def free_after(parser, destructor, name, dtype, coord):
    """Destroy the object that the pointer `name` designates, then free its storage."""
    from pcc.frontends.cpp.size_queries import sizeof_type
    size_type = c_size_type_name(parser.types.target_triple)

    def freed():
        return _deallocate(parser, name, size_type, sizeof_type(dtype, parser.types, coord), None, coord)
    this = _cast(parser, c_ast.ID(name, coord), PointerType(dtype), coord)
    from pcc.frontends.cpp.virtual_tables import complete_arguments
    call = c_ast.FuncCall(c_ast.ID(destructor.c_name, coord),
                          c_ast.ExprList([this, *complete_arguments(dtype, coord)], coord), coord)
    if destructor.nonthrowing:
        return [call, freed()]
    # [expr.delete]/7: the storage is freed also when the destructor throws.
    region = c_ast.UnwindRegion(freed(), True, coord)
    return [region, call, c_ast.UnwindLeave(region, None, coord), freed()]


def lower_delete(parser, expression, global_only, array, coord):
    """`delete p` / `delete[] p` for a pointer to a complete object type."""
    from pcc.frontends.cpp.parser import Expression
    dtype = unqualified(expression.dtype)
    if dtype == 'nullptr':
        return Expression(c_ast.Cast(c_ast.Typename(None, [], c_ast.TypeDecl(None, [], c_ast.IdentifierType(['void'], coord), coord), coord),
                                     c_ast.Constant('int', '0', coord), coord), 'void')
    element = unqualified(dtype.pointee)
    require_complete(element, coord)
    _no_class_allocation_functions(element, global_only, coord)
    from pcc.frontends.cpp.size_queries import object_layout, sizeof_type
    if object_layout(element, parser.types, coord).alignment > 16:
        unsupported(coord, 'over-aligned deallocation requires the align_val_t deallocation functions')
    size_type = c_size_type_name(parser.types.target_triple)
    name = parser._fresh_projection_name('__pcc_cpp_delete_')
    pointer_type = PointerType(dtype.pointee)
    items = [parser._decl(name, pointer_type, coord, expression.node)]
    body, virtual = [], False
    if is_class_type(element):
        definition = element.definition
        if array:
            from pcc.frontends.cpp.class_arrays import destroy_elements
            reserved, _sized = cookie(parser, element, coord)
            if reserved:
                from pcc.frontends.cpp.destructors import check_usable
                check_usable(parser.scope, definition.destructor, coord)
                elements = parser._fresh_projection_name('__pcc_cpp_first_')
                plain = PointerType(element)
                count = c_ast.UnaryOp('*', _bytes_before(parser, name, 8, coord), coord)
                region = c_ast.UnwindRegion(_deallocate_array(
                    parser, _bytes_before(parser, name, reserved, coord), None, coord), True, coord)
                body = [region, parser._decl(elements, plain, coord, _cast(parser, c_ast.ID(name, coord), plain, coord)),
                        destroy_elements(parser, element, elements, count, coord), c_ast.UnwindLeave(region, None, coord),
                        _deallocate_array(parser, _bytes_before(parser, name, reserved, coord), None, coord)]
        else:
            destructor = definition.destructor
            from pcc.frontends.cpp.member_initialization import requires_destruction
            if destructor is None and requires_destruction(element):
                raise CppDiagnostic('cpp.unsupported.destructor-subobjects',
                                    'implicit member destruction requires special-member synthesis', coord)
            if destructor is not None:
                from pcc.frontends.cpp.destructors import check_usable, request_body
                from pcc.frontends.cpp.exceptions import declare_nonthrowing
                check_usable(parser.scope, destructor, coord)
                request_body(parser, destructor, coord)
                declare_nonthrowing(parser, destructor)
                virtual = getattr(destructor, 'method_virtual', False)
                if not virtual:
                    body = free_after(parser, destructor, name, element, coord)
    if virtual:
        # [expr.delete]/3: the final overrider knows the complete object.
        from pcc.frontends.cpp.virtual_functions import deleting_callee
        this = _cast(parser, c_ast.ID(name, coord), PointerType(element), coord)
        function = deleting_callee(destructor, c_ast.ID(name, coord), coord)
        if parser.unevaluated_depth and destructor.nonthrowing:
            parser.nonthrowing_entries.append(function)
        body.append(c_ast.FuncCall(function, c_ast.ExprList([this], coord), coord))
    elif body:
        pass
    elif array:
        body.append(_deallocate_array(parser, c_ast.ID(name, coord), None, coord))
    else:
        body.append(_deallocate(parser, name, size_type, sizeof_type(element, parser.types, coord), None, coord))
    items.append(c_ast.If(c_ast.BinaryOp('!=', c_ast.ID(name, coord), c_ast.Constant('int', '0', coord), coord),
                          c_ast.Compound(body, coord), None, coord))
    items.append(c_ast.Cast(c_ast.Typename(None, [], c_ast.TypeDecl(None, [], c_ast.IdentifierType(['void'], coord), coord), coord),
                            c_ast.Constant('int', '0', coord), coord))
    return Expression(c_ast.StmtExpr(c_ast.Compound(items, coord), coord), 'void')
