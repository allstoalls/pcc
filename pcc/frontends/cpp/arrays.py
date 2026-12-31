"""Typed fixed-array bounds and explicit-brace initialization for C++17.

N4659 [dcl.array], [dcl.fct], [dcl.init.aggr], [conv.array], [expr.sub].
Bounds use C++ typed constant proofs, never C evaluation or source rewriting.
C array layout/emission remains the existing shared owner. Local explicit-list
initialization can complete an unknown outer bound. String initialization
remains an explicit dependency.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import c_size_type_name
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.constants import KNOWN, NOT_CONSTANT
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.initializers import ListInitializer
from pcc.frontends.cpp.types import ArrayType, ConstType, ReferenceType, array_type, function_type, unqualified


_CHARACTERS = ("char", "signed char", "unsigned char")
# allow_class_element for the array type of a parameter, which is adjusted to a pointer.
PARAMETER = "parameter"


def check_array_element(element, coord, allow_class_element=False):
    """Share element legality at definition time and after substitution."""
    if isinstance(element, ReferenceType):
        raise CppDiagnostic("cpp.invalid-array-element", "an array cannot have reference elements", coord)
    from pcc.frontends.cpp.data_member_pointers import require_storage
    require_storage(element, coord)
    if unqualified(element) == "void" or function_type(element):
        raise CppDiagnostic("cpp.invalid-array-element", "an array cannot have void or function elements", coord)
    if is_class_type(element):
        if not allow_class_element:
            raise CppDiagnostic("cpp.unsupported.class-array-lifetime", "class arrays require element lifetime semantics", coord)
        if allow_class_element != PARAMETER:
            require_complete(element, coord)
    if array_type(element) and element.bound is None:
        raise CppDiagnostic("cpp.incomplete-array-element", "an array element cannot have unknown bound", coord)


def make_array_type(element, bound_expression, types, coord, allow_class_element=False):
    check_array_element(element, coord, allow_class_element)
    if bound_expression is None:
        return ArrayType(element, None)
    if not types.integral_operand(bound_expression.dtype):
        raise CppDiagnostic("cpp.invalid-array-bound", "array bound requires an integral converted constant expression", coord)
    fact = bound_expression.constant_fact
    if fact is None or fact.status not in (KNOWN, NOT_CONSTANT):
        raise CppDiagnostic("cpp.unsupported.array-bound-analysis", "array bound constant proof is unmodeled", coord)
    if fact.status == NOT_CONSTANT:
        raise CppDiagnostic("cpp.nonconstant-array-bound", "C++ does not permit a variable-length array", coord)
    size_type = c_size_type_name(types.target_triple)
    if not 0 < fact.value < (1 << types.width(size_type)):
        raise CppDiagnostic("cpp.invalid-array-bound", "array bound must be positive and representable in target size_t", coord)
    return ArrayType(element, fact.value)


def bound_parameter(bound, types):
    """The ArrayBoundParameter of a bound that is one integral template parameter `N`, or None."""
    from pcc.frontends.cpp.templates import ArrayBoundParameter, Pattern, ValueParameter
    node = bound.node
    parameter = node.value if isinstance(node, Pattern) and node.kind == "template-value" else None
    if not isinstance(parameter, ValueParameter) or not types.integral(parameter.dtype):
        return None
    return ArrayBoundParameter(parameter, types.width(parameter.dtype), types.unsigned(parameter.dtype))


def array_type_argument(parser, dtype, partial_pattern):
    """The array type-id `T[]`, `T[4]` or, in a partial specialization, `T[N]`.

    It names a type and creates no object, so a class element needs neither
    completeness nor lifetime rules here.
    """
    from pcc.frontends.cpp.templates import TypeParameter, dependent, value_dependent
    bounds = []
    while parser._peek().value == "[":
        coord = parser.cursor.take().coord
        kept = None
        if partial_pattern and parser._peek().value != "]":
            from pcc.frontends.cpp.retained_types import bound_here
            kept = bound_here(parser)
        bound = kept if kept is not None or parser._peek().value == "]" else parser._expression()
        parser._expect("]")
        bounds.append((bound, coord))
    for bound, coord in reversed(bounds):
        if dependent(dtype) and not partial_pattern and not parser.function_template_type_patterns:
            raise CppDiagnostic("cpp.unsupported.template-type-arguments",
                                "dependent array template type arguments are not implemented", coord)
        if getattr(bound, "cpp_retained_argument", False):
            check_array_element(dtype, coord, True)
            dtype = ArrayType(dtype, bound)
            continue
        if bound is None or not value_dependent(bound):
            if isinstance(unqualified(dtype), TypeParameter):
                dtype = ArrayType(dtype, make_array_type("int", bound, parser.types, coord).bound)
            else:
                dtype = make_array_type(dtype, bound, parser.types, coord, PARAMETER)
            continue
        parameter = bound_parameter(bound, parser.types) if partial_pattern else None
        if parameter is None:
            raise CppDiagnostic("cpp.unsupported.template-type-arguments",
                                "this dependent array bound is not implemented in a template argument", coord)
        dtype = ArrayType(dtype, parameter)
    return dtype


def require_complete_array(dtype, coord):
    if not array_type(dtype):
        return
    if dtype.bound is None:
        raise CppDiagnostic("cpp.unsupported.array-bound-deduction", "array bound is not complete in this context", coord)
    if is_class_type(dtype.element):
        require_complete(dtype.element, coord)
    require_complete_array(dtype.element, coord)


def deduce_list_bound(dtype, initializer, types):
    """Complete only this object's outer bound, without mutating a type alias.

    A clause initializes one element, or the elements of a subaggregate take
    as many clauses as they need ([dcl.init.aggr]/12, /15).
    Called after parsing, so the name remains incomplete in its initializer.
    """
    element = dtype.element
    if _braced_string(dtype, initializer):
        return ArrayType(element, initializer.clauses[0].dtype.bound)
    count = len(initializer.clauses)
    if array_type(element) or is_class_type(element) and unqualified(element).definition.aggregate:
        count = _elided_count(element, initializer, types)
    size_type = c_size_type_name(types.target_triple)
    if not 0 < count < (1 << types.width(size_type)):
        raise CppDiagnostic('cpp.invalid-array-bound',
                            'a deduced array bound must be positive and representable in target size_t',
                            initializer.coord)
    return ArrayType(dtype.element, count)


def _elided_count(element, initializer, types):
    """The number of the elements that these clauses initialize."""
    from pcc.frontends.cpp.braced_lists import clauses_after, element_accepts
    clauses, index, count = initializer.clauses, 0, 0
    while index < len(clauses):
        if isinstance(clauses[index], ListInitializer) or element_accepts(clauses[index], element, types,
                                                                          initializer.coord):
            index += 1
        else:
            following = clauses_after(unqualified(element), clauses, index, types, initializer.coord)
            if following is None or following == index:
                raise CppDiagnostic("cpp.invalid-array-initializer",
                                    "this clause cannot initialize an element of the array", initializer.coord)
            index = following
        count += 1
    return count


def string_initializer(dtype, expression, coord):
    """(type, C initializer) of `char a[N] = "text"` ([dcl.init.string]).

    The literal supplies an omitted bound, and zeros fill a larger array. The
    terminating null character must fit, which C does not require.
    """
    if not _holds_string(dtype, expression):
        raise CppDiagnostic("cpp.invalid-array-initializer",
                            "a string literal initializes only an array of characters", coord)
    length = expression.dtype.bound
    if dtype.bound is None:
        dtype = ArrayType(dtype.element, length)
    elif length > dtype.bound:
        raise CppDiagnostic("cpp.too-many-initializers", "the string literal is too long for this array", coord)
    return dtype, expression.node


def string_initializer_ahead(parser):
    """Whether `= "text"` or `("text")`, and no larger expression, is ahead."""
    if parser.parsing_template or parser.template_function is not None or parser.instantiating_template:
        return False
    tokens, index = parser.cursor.tokens, parser.cursor.position
    if tokens[index].value not in ("=", "("):
        return False
    end = index + 1
    while tokens[end].kind in ("STRING_LITERAL", "WSTRING_LITERAL"):
        end += 1
    return end > index + 1 and tokens[end].value in ((";", ",") if tokens[index].value == "=" else (")",))


def parse_string_initializer(parser, dtype, coord):
    """The type and C initializer of the literal that string_initializer_ahead saw."""
    direct = parser.cursor.take().value == "("
    dtype, initializer = string_initializer(dtype, parser._expression(), coord)
    if direct:
        parser._expect(")")
    parser._check_object_type(dtype, coord)
    return initializer, dtype


def takes_string(dtype, clause):
    """Whether `clause`, a string literal, initializes the whole character array."""
    node = clause.node
    return (isinstance(node, c_ast.Constant) and node.type in ("string", "wstring") and array_type(clause.dtype)
            and _holds_string(dtype, clause))


def _holds_string(dtype, literal):
    """Whether an array of this element type can hold the characters of the literal."""
    element = unqualified(dtype.element)
    return element in _CHARACTERS if literal.node.type == "string" else element == "wchar_t"


def _braced_string(dtype, initializer):
    """[dcl.init.string]/1: the literal may be enclosed in braces."""
    return (len(initializer.clauses) == 1 and not isinstance(initializer.clauses[0], ListInitializer)
            and takes_string(dtype, initializer.clauses[0]))


def const_array_elements(dtype):
    while array_type(dtype):
        dtype = dtype.element
    return isinstance(dtype, ConstType)


def require_trivial_member_array(dtype, coord, allow_trivial_class=False, allow_class=False):
    """Admit complete scalar/pointer elements.

    Declaration, construction and destruction share this predicate. Completeness
    and the existing typed bound owner remain prerequisites to C projection.
    A member declaration may hold elements of a class whose special members
    are all trivial (no element lifetime actions); element-wise value and
    list initialization still require scalar elements. `allow_class` is for the
    owners that leave other elements to class_arrays.py.
    """
    if dtype.bound is None:
        raise CppDiagnostic('cpp.invalid-array-bound', 'an array data member requires a bound', coord)
    require_complete_array(dtype, coord)
    leaf = dtype
    while array_type(leaf):
        leaf = leaf.element
    if is_class_type(leaf):
        from pcc.frontends.cpp.classes import trivial_special_members
        if allow_class or allow_trivial_class and trivial_special_members(leaf):
            return leaf
        raise CppDiagnostic('cpp.unsupported.class-array-members',
                            'class array members require element special-member and lifetime semantics', coord)
    from pcc.frontends.cpp.types import is_enum_type
    if is_enum_type(leaf) and not unqualified(leaf).complete:
        raise CppDiagnostic('cpp.incomplete-enum', 'an array member requires a complete enum element', coord)
    return leaf


def zero_array_initializer(dtype, coord):
    """An explicit array subaggregate preserves all nested zero-init boundaries."""
    require_trivial_member_array(dtype, coord, allow_trivial_class=True)
    return c_ast.InitList([], coord)


def zero_array_member(parser, dtype, field, coord):
    """Value-initialize each scalar element without array assignment or runtime.

    Omitted member initialization does not call this owner. Bounded loops keep
    code size independent of the extent and reuse C's typed element addresses.
    The field is the constructor's pure, already-bound this/member projection.
    """
    require_trivial_member_array(dtype, coord)
    name = parser._fresh_projection_name('__pcc_cpp_array_zero_')
    index = c_ast.ID(name, coord)
    size_type = c_size_type_name(parser.types.target_triple)
    declaration = parser._decl(name, size_type, coord, c_ast.Constant('int', '0', coord))
    element = c_ast.ArrayRef(field, index, coord)
    if array_type(dtype.element):
        body = zero_array_member(parser, dtype.element, element, coord)
    else:
        # As with scalar member (), the shared C assignment owner converts
        # zero to the declared scalar storage type, including null pointers.
        body = c_ast.Assignment('=', element, c_ast.Constant('int', '0', coord), coord)
    condition = c_ast.BinaryOp('<', c_ast.ID(name, coord),
                               parser._sizeof_result(dtype.bound, coord).node, coord)
    loop = c_ast.For(None, condition, c_ast.UnaryOp('p++', c_ast.ID(name, coord), coord), body, coord)
    # Match the ordinary frontend's for-header scope projection. The C For
    # owner scopes its body, so the index belongs to a real enclosing compound.
    return c_ast.Compound([declaration, loop], coord)


def lower_array_initializer(dtype, initializer, types, convert, scope=None):
    from pcc.frontends.cpp.initializers import InitializerClauses
    if _braced_string(dtype, initializer):
        return string_initializer(dtype, initializer.clauses[0], initializer.coord)[1]
    clauses = InitializerClauses(initializer)
    result = array_elements(dtype, clauses, types, convert, scope)
    if clauses.peek() is not None:
        raise CppDiagnostic("cpp.too-many-initializers", "too many array initializer clauses", initializer.coord)
    return result


def array_elements(dtype, clauses, types, convert, scope):
    """Initialize the elements of an array from the next clauses."""
    from pcc.frontends.cpp.classes import trivial_special_members
    from pcc.frontends.cpp.initializers import initialize_element
    require_complete_array(dtype, clauses.coord)
    if is_class_type(dtype.element) and not trivial_special_members(dtype.element):
        raise CppDiagnostic("cpp.unsupported.class-array-initialization",
                            "array elements require a class with trivial special members", clauses.coord)
    values = []
    while clauses.peek() is not None and len(values) < dtype.bound:
        values.append(initialize_element(dtype.element, clauses, types, convert, scope))
    # Do not manufacture N expression nodes: C's aggregate initializer owner
    # zero-initializes omitted elements, including empty nested arrays.
    return c_ast.InitList(values, clauses.coord)


def element_type(dtype):
    """The type of the elements of an array of arrays, with its qualifiers."""
    while array_type(dtype):
        dtype = unqualified(dtype).element
    return dtype


def require_trivial_record_array(dtype, coord, initialized=False, allow_constructed=False):
    """No code is needed for a trivially default-initialized/destroyed array.

    This is a generic local storage capability, not a va_list type exception.
    An array with an initializer list needs no default initialization.
    """
    from pcc.frontends.cpp.classes import default_initialize, trivial_special_members
    require_complete_array(dtype, coord)
    if allow_constructed and not trivial_special_members(element_type(dtype)):
        return
    element = dtype
    while array_type(element):
        element = element.element
    require_complete(element, coord)
    if isinstance(element, ConstType) and not initialized or not trivial_special_members(
            element, derived=not initialized):
        raise CppDiagnostic('cpp.unsupported.class-array-lifetime',
                            'record arrays require trivial default initialization and destruction', coord)
    if not initialized:
        default_initialize(element, coord)
