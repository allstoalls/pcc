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
deallocation function ([expr.new]/22). class_allocation.py selects the functions
of a class and those with placement arguments. A type with a greater alignment
than `operator new` guarantees uses the functions with a std::align_val_t
([expr.new]/14, [expr.delete]/10), which Windows targets do not have yet.
An array of arrays is allocated and initialized as the array of its innermost
elements, which a cookie counts, too. A nonempty list for one is an explicit gap.
"""
from pcc.backend.self_backend_target_match import is_x86_64_windows_triple
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import c_size_type_name
from pcc.frontends.cpp.classes import element_class, is_class_type, require_complete
from pcc.frontends.cpp.constants import KNOWN, not_constant
from pcc.frontends.cpp.class_arrays import cookie, count_place
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, array_type, function_type, qualify_const, unqualified, vector_type,
)
from pcc.frontends.cpp.vector_types import listed as vector_value

ALLOCATION_NAMES = {
    ('new', False): '_Znwm', ('new', True): '_Znam',
    ('delete', False): '_ZdlPvm', ('delete', True): '_ZdaPv',
}
ALIGNED = 'St11align_val_t'
DEFAULT_ALIGNMENT = 16  # __STDCPP_DEFAULT_NEW_ALIGNMENT__


def allocation_name(operation, array, size_type):
    """The usual allocation function for a target's std::size_t."""
    name = ALLOCATION_NAMES[(operation, array)]
    if size_type == 'unsigned long long' and name[-1] == 'm':
        return name[:-1] + 'y'
    return name


def unsupported(coord, message):
    raise CppDiagnostic('cpp.unsupported.allocation', message, coord)


def declare_function(parser, c_name, result, parameters, coord):
    """Publish the C prototype of a library function that no declaration of the program names."""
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
    declare_function(parser, c_name, result, parameters, coord)
    return c_ast.FuncCall(c_ast.ID(c_name, coord), c_ast.ExprList(arguments, coord), coord)


def _cast(parser, node, dtype, coord):
    return c_ast.Cast(c_ast.Typename(None, [], parser._scalar_type(None, dtype, coord), coord), node, coord)


def check_new_type(parser, dtype, coord):
    """Require a type that a new-expression can allocate. Returns its alignment."""
    plain = unqualified(dtype)
    if isinstance(plain, ReferenceType) or plain == 'void' or function_type(plain):
        raise CppDiagnostic('cpp.invalid-new-type', 'new requires a complete object type', coord)
    if array_type(plain):
        unsupported(coord, 'new of an array type-id or multidimensional array-new is not implemented')
    require_complete(plain, coord)
    from pcc.frontends.cpp.virtual_functions import require_concrete
    require_concrete(plain, coord)
    from pcc.frontends.cpp.size_queries import object_layout
    return object_layout(plain, parser.types, coord).alignment


def innermost(dtype):
    """The type of the elements of `dtype` that are no arrays, and how many it has. Another type is its own element."""
    count = 1
    while array_type(dtype) and type(unqualified(dtype).bound) is int:
        count, dtype = count * unqualified(dtype).bound, _element(dtype)
    return dtype, count


def _element(dtype):
    """The element type of an array type, whose const is that of its elements ([basic.type.qualifier]/5)."""
    return qualify_const(unqualified(dtype).element) if isinstance(dtype, ConstType) else dtype.element


def _alignment(parser, alignment, coord):
    """The suffix of the function name, the parameter types and the arguments that a greater alignment adds."""
    if alignment <= DEFAULT_ALIGNMENT:
        return '', (), []
    if is_x86_64_windows_triple(parser.types.target_triple):
        unsupported(coord, 'over-aligned allocation is not implemented for this target')
    return ALIGNED, (c_size_type_name(parser.types.target_triple),), [parser._sizeof_result(alignment, coord).node]


def _allocate(parser, array, size_type, size, nothrow, alignment, coord):
    aligned, types, arguments = _alignment(parser, alignment, coord)
    name = allocation_name('new', array, size_type) + aligned
    if nothrow is None:
        return _call(parser, name, PointerType('void'), (size_type, *types), [size, *arguments], coord)
    # std::nothrow comes from <new>, which declares this function.
    argument = parser._unary_expression('&', nothrow, coord).node
    return c_ast.FuncCall(c_ast.ID(name + 'RKSt9nothrow_t', coord),
                          c_ast.ExprList([size, *arguments, argument], coord), coord)


def _deallocate(parser, address, size, coord, function=None, alignment=0, array=False):
    """Free the storage at the C node `address` with a usual function of the class, or with the global one."""
    pointer = _cast(parser, address, PointerType('void'), coord)
    if function is not None:
        from pcc.frontends.cpp.class_allocation import free
        return free(parser, function, pointer, size, alignment, coord)
    aligned, types, arguments = _alignment(parser, alignment, coord)
    if array:
        return _call(parser, ALLOCATION_NAMES[('delete', True)] + aligned, 'void', (PointerType('void'), *types),
                     [pointer, *arguments], coord)
    size_type = c_size_type_name(parser.types.target_triple)
    return _call(parser, allocation_name('delete', False, size_type) + aligned, 'void',
                 (PointerType('void'), size_type, *types), [pointer, size, *arguments], coord)


class _Storage:
    """What a new-expression calls for its storage, and to free it if the initialization throws ([expr.new]/22)."""

    def __init__(self, parser, dtype, array, global_only, coord, nothrow, place, allocation):
        from pcc.frontends.cpp.class_allocation import Allocation, class_functions, usual_deallocation
        self.parser, self.array, self.coord, self.nothrow, self.place = parser, array, coord, nothrow, place
        self.size_type, self.size = c_size_type_name(parser.types.target_triple), None
        self.alignment, self.allocation, self.release = check_new_type(parser, dtype, coord), allocation, None
        if allocation is None and place is None:
            suffix = '[]' if array else ''
            group, naming = class_functions(dtype, 'operator new' + suffix, global_only)
            if (group is None and nothrow is not None
                    and class_functions(dtype, 'operator delete' + suffix, global_only)[0] is not None):
                group = parser.scope.global_scope().names['operator new' + suffix]
            if group is not None:
                self.allocation = Allocation(parser, dtype, array, group, naming, [] if nothrow is None else [nothrow],
                                             self.alignment, global_only, coord)
            elif nothrow is None:
                self.release = usual_deallocation(parser, dtype, array, self.alignment, global_only, coord, required=False)
        self.nullable = (nothrow is not None or place is not None if self.allocation is None
                         else self.allocation.nonthrowing)

    def allocate(self, size, items):
        """The call for the C node `size`. What comes before it joins `items`."""
        if self.array:
            name = self.parser._fresh_projection_name('__pcc_cpp_new_size_')
            items.append(self.parser._decl(name, self.size_type, self.coord, size))
            size = c_ast.ID(name, self.coord)
        self.size = size
        if self.allocation is None:
            return _allocate(self.parser, self.array, self.size_type, size, self.nothrow, self.alignment, self.coord)
        declarations, call = self.allocation.call(size)
        items.extend(declarations)
        return call

    def guard(self, address, statements):
        """Free the storage at `address` if one of the statements throws."""
        freed = None if self.place is not None else self._freed(address)
        if freed is None:
            return statements
        region = c_ast.UnwindRegion(freed, True, self.coord)
        return [region, *statements, c_ast.UnwindLeave(region, None, self.coord)]

    def _freed(self, address):
        if self.allocation is not None:
            return self.allocation.release(_cast(self.parser, address, PointerType('void'), self.coord), self.size)
        if self.nothrow is None:
            return _deallocate(self.parser, address, self.size, self.coord, self.release, self.alignment, self.array)
        argument = self.parser._unary_expression('&', self.nothrow, self.coord).node
        aligned, _types, arguments = _alignment(self.parser, self.alignment, self.coord)
        name = ('_ZdaPv' if self.array else '_ZdlPv') + aligned + 'RKSt9nothrow_t'
        pointer = _cast(self.parser, address, PointerType('void'), self.coord)
        return c_ast.FuncCall(c_ast.ID(name, self.coord), c_ast.ExprList([pointer, *arguments, argument], self.coord),
                              self.coord)


def lower_new(parser, dtype, count, kind, arguments, global_only, coord, nothrow=None, place=None, allocation=None):
    """`new T`, `new T()`, `new T(args)`, `new E[count]` after Sema of the operands.

    ``kind`` is 'default', 'value', 'direct' or 'list'; ``count`` is None for a
    non-array new, and ``nothrow`` is the placement argument std::nothrow or
    None. ``place`` is the C address of the storage that the reserved
    `operator new[](size_t, void *)` returns: such an array has no cookie
    (Itanium C++ ABI 2.7), and nothing frees its storage. ``allocation`` is the
    function that other placement arguments selected (class_allocation.py).
    Returns the typed Expression of the new pointer.
    """
    from pcc.frontends.cpp.parser import Expression
    if count is None and array_type(dtype) and type(unqualified(dtype).bound) is int:
        # [expr.new]/5: `new T` for an array type `T` is the array form.
        count, dtype = parser._sizeof_result(unqualified(dtype).bound, coord), _element(dtype)
    result_type = PointerType(dtype)
    dtype, inner = innermost(dtype)
    storage = _Storage(parser, dtype, count is not None, global_only, coord, nothrow, place, allocation)
    from pcc.frontends.cpp.size_queries import sizeof_type
    size_type = c_size_type_name(parser.types.target_triple)
    element_size = sizeof_type(dtype, parser.types, coord)
    pointer_type = PointerType(dtype)
    name = parser._fresh_projection_name('__pcc_cpp_new_')
    items = []
    if count is None:
        size = parser._sizeof_result(element_size, coord).node
        raw = storage.allocate(size, items)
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
        element = element_class(dtype)
        if element is not None and element.definition.destructor is not None:  # [expr.new]/20: potentially invoked.
            from pcc.frontends.cpp.destructors import check_usable
            check_usable(parser.scope, element.definition.destructor, coord)
        from pcc.frontends.cpp.types import is_enum_type
        count_base = unqualified(count.dtype)
        count_base = count_base.underlying if is_enum_type(count_base) else count_base
        count_name = parser._fresh_projection_name('__pcc_cpp_new_count_')
        items.append(parser._decl(count_name, count.dtype, coord, count.node))
        count_id = c_ast.ID(count_name, coord)
        limit = (1 << parser.types.width(size_type)) - 1
        reserved, sized = cookie(parser, dtype, coord) if place is None else (0, False)
        maximum = parser._sizeof_result((limit - reserved) // (element_size * inner), coord).node
        all_ones = parser._sizeof_result(limit, coord).node
        as_size = _cast(parser, count_id, size_type, coord)
        too_large = c_ast.BinaryOp('>', as_size, maximum, coord)
        if not parser.types.unsigned(count_base):
            too_large = c_ast.BinaryOp('||', c_ast.BinaryOp('<', c_ast.ID(count_name, coord),
                                                             c_ast.Constant('int', '0', coord), coord), too_large, coord)
        clauses = arguments[0].clauses if kind == 'list' else ()
        if clauses and inner > 1:
            unsupported(coord, 'a nonempty list for an array of arrays is not implemented in a new-expression')
        if clauses:
            if fact is not None and fact.status == KNOWN and fact.value < len(clauses):
                raise CppDiagnostic('cpp.too-many-initializers', 'too many array initializer clauses', coord)
            too_large = c_ast.BinaryOp('||', too_large, c_ast.BinaryOp(
                '<', _cast(parser, c_ast.ID(count_name, coord), size_type, coord),
                parser._sizeof_result(len(clauses), coord).node, coord), coord)
        # [expr.new]/7: an invalid size makes allocation fail (Itanium: pass SIZE_MAX).
        size = c_ast.BinaryOp('*', _cast(parser, c_ast.ID(count_name, coord), size_type, coord),
                              parser._sizeof_result(element_size * inner, coord).node, coord)
        if reserved:
            size = c_ast.BinaryOp('+', size, parser._sizeof_result(reserved, coord).node, coord)
        if place is None:
            raw = storage.allocate(c_ast.TernaryOp(too_large, all_ones, size, coord), items)
        else:
            # [expr.new]/7: the function does not throw, so an invalid size gives a null pointer.
            null = _cast(parser, c_ast.Constant('int', '0', coord), PointerType('void'), coord)
            raw = c_ast.TernaryOp(too_large, null, place, coord)
        if inner > 1:  # The rest counts the innermost elements, and so does a cookie.
            total_name = parser._fresh_projection_name('__pcc_cpp_new_count_')
            items.append(parser._decl(total_name, size_type, coord, c_ast.BinaryOp(
                '*', _cast(parser, c_ast.ID(count_name, coord), size_type, coord),
                parser._sizeof_result(inner, coord).node, coord)))
            count_name = total_name
        items.extend(_new_elements(parser, dtype, count_name, kind, clauses, name, raw, reserved, sized, size_type,
                                   element_size, storage, coord))
        items.append(c_ast.ID(name, coord) if inner == 1 else _cast(parser, c_ast.ID(name, coord), result_type, coord))
        return Expression(c_ast.StmtExpr(c_ast.Compound(items, coord), coord), result_type,
                          constant_fact=not_constant(result_type, 'C++17 new-expression', coord))
    items.append(parser._decl(name, pointer_type, coord, _cast(parser, raw, pointer_type, coord)))
    pointer = c_ast.ID(name, coord)
    initialization = initialize(parser, dtype, kind, arguments, pointer, coord)
    if arguments or is_class_type(dtype) and initialization:
        initialization = storage.guard(c_ast.ID(name, coord), initialization)
    if storage.nullable and initialization:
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


def _new_elements(parser, dtype, count_name, kind, clauses, name, raw, reserved, sized, size_type, element_size, owner,
                  coord):
    """Declare the pointer `name` to the first element, and construct the elements."""
    from pcc.frontends.cpp.class_arrays import Construction, constructed_elements, zero_elements
    pointer_type, storage = PointerType(dtype), parser._fresh_projection_name('__pcc_cpp_storage_')
    items = [parser._decl(storage, PointerType('char'), coord, _cast(parser, raw, PointerType('char'), coord))]
    first = c_ast.BinaryOp('+', c_ast.ID(storage, coord), c_ast.Constant('int', str(reserved), coord), coord)
    if reserved and owner.nullable:
        first = c_ast.TernaryOp(c_ast.ID(storage, coord), first, c_ast.ID(storage, coord), coord)
    items.append(parser._decl(name, pointer_type, coord, _cast(parser, first, pointer_type, coord)))
    steps = []
    if reserved:
        steps.append(c_ast.Assignment('=', c_ast.UnaryOp('*', _bytes_before(
                                          parser, name, count_place(reserved, sized), coord), coord),
                                      _cast(parser, c_ast.ID(count_name, coord), size_type, coord), coord))
    if sized:
        steps.append(c_ast.Assignment('=', c_ast.UnaryOp('*', _bytes_before(parser, name, reserved, coord), coord),
                                      parser._sizeof_result(element_size, coord).node, coord))
    end = _cast(parser, c_ast.ID(count_name, coord), size_type, coord)
    if constructed_elements(dtype) or clauses:
        elements = parser._fresh_projection_name('__pcc_cpp_first_')
        plain = PointerType(unqualified(dtype))
        construction = Construction(parser, dtype, elements, coord)
        construction.begin()
        construction.clauses(clauses)
        construction.rest(end, kind)
        built = [parser._decl(elements, plain, coord, _cast(parser, c_ast.ID(name, coord), plain, coord)), *construction.end()]
        steps += owner.guard(c_ast.ID(storage, coord), built)
    elif kind != 'default':
        steps.append(zero_elements(c_ast.ID(name, coord), end, parser._sizeof_result(element_size, coord).node, coord))
    if owner.nullable and steps:
        steps = [c_ast.If(c_ast.ID(storage, coord), c_ast.Compound(steps, coord), None, coord)]
    return items + steps


def initialize(parser, dtype, kind, arguments, pointer, coord):
    """The statements that initialize the new object of type `dtype` at `pointer`."""
    from pcc.frontends.cpp.empty_values import empty_value
    plain = unqualified(dtype)
    if kind == 'default' and isinstance(dtype, ConstType) and not (
            is_class_type(plain) and plain.definition.const_default_constructible):
        raise CppDiagnostic('cpp.const-initializer', 'const objects require an initializer', coord)
    if is_class_type(plain):
        definition = plain.definition
        from pcc.frontends.cpp.braced_lists import braced
        if kind == 'direct' and len(arguments) == 1 and braced(arguments[0].dtype):
            from pcc.frontends.cpp.implicit_members import listed_object
            arguments = [listed_object(parser, plain, arguments[0], coord)]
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


def deallocator(parser, dtype, array, global_only, coord, scope=None):
    """[expr.delete]/9-10: a function that gives the call for an address and a size, both C nodes."""
    from pcc.frontends.cpp.class_allocation import usual_deallocation
    from pcc.frontends.cpp.size_queries import object_layout
    alignment = object_layout(unqualified(dtype), parser.types, coord).alignment
    function = usual_deallocation(parser, dtype, array, alignment, global_only, coord, scope=scope)
    if function is None:
        _alignment(parser, alignment, coord)
    return lambda address, size: _deallocate(parser, address, size, coord, function, alignment, array)


def free_after(parser, destructor, name, dtype, coord, deallocate):
    """Destroy the object that the pointer `name` designates, then free its storage."""
    from pcc.frontends.cpp.size_queries import sizeof_type

    def freed():
        return deallocate(c_ast.ID(name, coord), parser._sizeof_result(sizeof_type(dtype, parser.types, coord), coord).node)
    this = _cast(parser, c_ast.ID(name, coord), PointerType(dtype), coord)
    from pcc.frontends.cpp.virtual_tables import complete_arguments
    call = c_ast.FuncCall(c_ast.ID(destructor.c_name, coord),
                          c_ast.ExprList([this, *complete_arguments(dtype, coord)], coord), coord)
    if destructor.nonthrowing:
        return [call, freed()]
    # [expr.delete]/7: the storage is freed also when the destructor throws.
    region = c_ast.UnwindRegion(freed(), True, coord)
    return [region, call, c_ast.UnwindLeave(region, None, coord), freed()]


def _free_complete(parser, destructor, name, pointer_type, coord, deallocate, size):
    """`::delete p`: the final overrider destroys the object, and the global function frees the complete one."""
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.type_information import complete_object
    from pcc.frontends.cpp.virtual_functions import callee
    whole = parser._fresh_projection_name('__pcc_cpp_complete_')
    address = complete_object(parser, Expression(c_ast.ID(name, coord), pointer_type), coord)
    this = _cast(parser, c_ast.ID(name, coord), PointerType(unqualified(pointer_type.pointee)), coord)
    call = c_ast.FuncCall(callee(destructor, c_ast.ID(name, coord), coord), c_ast.ExprList([this], coord), coord)
    region = c_ast.UnwindRegion(deallocate(c_ast.ID(whole, coord), size), True, coord)
    return [parser._decl(whole, PointerType('void'), coord, address), region, call, c_ast.UnwindLeave(region, None, coord),
            deallocate(c_ast.ID(whole, coord), size)]


def lower_delete(parser, expression, global_only, array, coord):
    """`delete p` / `delete[] p` for a pointer to a complete object type."""
    from pcc.frontends.cpp.parser import Expression
    dtype = unqualified(expression.dtype)
    if dtype == 'nullptr':
        return Expression(c_ast.Cast(c_ast.Typename(None, [], c_ast.TypeDecl(None, [], c_ast.IdentifierType(['void'], coord), coord), coord),
                                     c_ast.Constant('int', '0', coord), coord), 'void')
    element = unqualified(innermost(dtype.pointee)[0] if array else dtype.pointee)
    require_complete(element, coord)
    from pcc.frontends.cpp.size_queries import sizeof_type
    size = parser._sizeof_result(sizeof_type(element, parser.types, coord), coord).node
    deallocate = deallocator(parser, element, array, global_only, coord)
    name = parser._fresh_projection_name('__pcc_cpp_delete_')
    pointer_type = PointerType(dtype.pointee)
    items = [parser._decl(name, pointer_type, coord, expression.node)]
    body, virtual = [], False
    if is_class_type(element):
        definition = element.definition
        if array:
            from pcc.frontends.cpp.class_arrays import destroy_elements
            reserved, sized = cookie(parser, element, coord)
            if reserved:
                from pcc.frontends.cpp.destructors import check_usable
                from pcc.frontends.cpp.member_initialization import requires_destruction
                size_type = c_size_type_name(parser.types.target_triple)

                def count():
                    return c_ast.UnaryOp('*', _bytes_before(parser, name, count_place(reserved, sized), coord), coord)
                size_name = parser._fresh_projection_name('__pcc_cpp_delete_size_')
                total = c_ast.BinaryOp('+', c_ast.BinaryOp('*', count(), size, coord),
                                       parser._sizeof_result(reserved, coord).node, coord)

                def freed():
                    return deallocate(_bytes_before(parser, name, reserved, coord), c_ast.ID(size_name, coord))
                body = [parser._decl(size_name, size_type, coord, total)]
                if requires_destruction(element):
                    check_usable(parser.scope, definition.destructor, coord)
                    elements, plain = parser._fresh_projection_name('__pcc_cpp_first_'), PointerType(element)
                    region = c_ast.UnwindRegion(freed(), True, coord)
                    body += [region, parser._decl(elements, plain, coord,
                                                  _cast(parser, c_ast.ID(name, coord), plain, coord)),
                             destroy_elements(parser, element, elements, count(), coord),
                             c_ast.UnwindLeave(region, None, coord)]
                body.append(freed())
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
                    body = free_after(parser, destructor, name, element, coord, deallocate)
                elif global_only:
                    body = _free_complete(parser, destructor, name, pointer_type, coord, deallocate, size)
    if body:
        pass
    elif virtual:
        # [expr.delete]/3: the final overrider knows the complete object.
        from pcc.frontends.cpp.virtual_functions import deleting_callee
        this = _cast(parser, c_ast.ID(name, coord), PointerType(element), coord)
        function = deleting_callee(destructor, c_ast.ID(name, coord), coord)
        if parser.unevaluated_depth and destructor.nonthrowing:
            parser.nonthrowing_entries.append(function)
        body.append(c_ast.FuncCall(function, c_ast.ExprList([this], coord), coord))
    else:
        body.append(deallocate(c_ast.ID(name, coord), size))
    items.append(c_ast.If(c_ast.BinaryOp('!=', c_ast.ID(name, coord), c_ast.Constant('int', '0', coord), coord),
                          c_ast.Compound(body, coord), None, coord))
    items.append(c_ast.Cast(c_ast.Typename(None, [], c_ast.TypeDecl(None, [], c_ast.IdentifierType(['void'], coord), coord), coord),
                            c_ast.Constant('int', '0', coord), coord))
    return Expression(c_ast.StmtExpr(c_ast.Compound(items, coord), coord), 'void')
