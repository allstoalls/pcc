"""Braced lists that initialize a parameter, and std::initializer_list.

N4659 [dcl.init.list], [over.ics.list], [over.match.list]. A list has no type,
so an argument that is one has the placeholder type BracedType. Overload
resolution ranks it against each parameter with `rank`, and the selected
parameter's type decides with `initialized` what the list makes.

A std::initializer_list<E> refers to an array of its elements. The array has
the storage of a temporary: it belongs to the enclosing block, or to the
full-expression if its elements have destructors.

A declared object of the type keeps its elements as long as it lives itself
(list_objects.py).

Explicit gaps: aggregates whose subaggregates have no braces of their own as
arguments, arrays by reference, and templates that bind their body once.
"""
from pcc.frontends.cpp.array_references import argument_types
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.initializers import ListInitializer, check_list_conversion, parse_initializer_list
from pcc.frontends.cpp.sema import Symbol, resolve_overload
from pcc.frontends.cpp.types import (
    ArrayType, PointerType, ReferenceType, array_type, function_type, is_enum_type, unqualified, vector_type,
)
from pcc.frontends.cpp.vector_types import listed as vector_value


class BracedType:
    """Stands for the type of an argument that is a braced list."""

    cpp_braced_list = True

    def __init__(self, initializer, excluded=None):
        self.initializer = initializer
        # [over.best.ics]/4.5: the class whose only list element this is. The
        # list does not convert to it for the class's own copy constructor.
        self.excluded = excluded


def braced(dtype):
    return isinstance(dtype, BracedType)


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.braced-lists", message, coord)


def argument(initializer, excluded=None):
    """The argument expression of a list."""
    from pcc.frontends.cpp.parser import Expression
    return Expression(c_ast.InitList([], initializer.coord), BracedType(initializer, excluded))


def parse_argument(parser):
    """The argument at `{`, or None if no list starts here."""
    if parser._peek().value != "{":
        return None
    return argument(parse_initializer_list(parser))


def list_element(dtype):
    """E of std::initializer_list<E>, or None for another type."""
    dtype = unqualified(dtype.referent if isinstance(dtype, ReferenceType) else dtype)
    origin = getattr(dtype, "template_origin", None)
    if (origin is None or origin.name != "initializer_list" or not dtype.template_arguments
            or origin.owner is None or origin.owner.namespace_path() != ("std",)):
        return None
    return dtype.template_arguments[0]


def _decayed(clause):
    """What an array or a function is as an argument, for ranking only."""
    from pcc.frontends.cpp.parser import Expression
    if array_type(clause.dtype):
        return Expression(clause.node, PointerType(clause.dtype.element))
    if function_type(clause.dtype):
        return Expression(clause.node, PointerType(unqualified(clause.dtype)))
    return clause


def _clause_rank(clause, dtype, types, user_conversions=True):
    from pcc.frontends.cpp.references import conversion_rank, value_conversion_rank
    if isinstance(clause, ListInitializer):
        return rank(clause, dtype, types, user_conversions=user_conversions)
    if not isinstance(dtype, ReferenceType) or not (array_type(dtype.referent) or function_type(dtype.referent)):
        clause = _decayed(clause)
    convert = conversion_rank if isinstance(dtype, ReferenceType) else value_conversion_rank
    if convert is conversion_rank:
        return conversion_rank(clause.dtype, dtype, clause.lvalue, types, clause.null_pointer,
                               user_conversions=user_conversions)
    return value_conversion_rank(clause.dtype, dtype, types, clause.null_pointer, lvalue=clause.lvalue,
                                 user_conversions=user_conversions)


def _complete(dtype, coord):
    complete_layout = getattr(dtype, "complete_layout", None)
    if complete_layout is not None and not dtype.complete:
        complete_layout(coord)
    return dtype.complete and dtype.definition is not None


def rank(initializer, destination, types, *, user_conversions=True, excluded=None):
    """[over.ics.list]: the rank of the conversion of this list to a parameter's type, or None."""
    from pcc.frontends.cpp.references import USER_CONVERSION, binds_temporary
    if isinstance(destination, ReferenceType):
        if not destination.rvalue and not binds_temporary(destination.referent):
            return None
        destination = destination.referent
    dtype = unqualified(destination)
    if initializer.designators is not None:
        from pcc.frontends.cpp.designated_initializers import ordered
        if not is_class_type(dtype) or not user_conversions:
            return None
        try:
            initializer = ordered(initializer, dtype)
        except CppDiagnostic as error:
            if error.code != "cpp.invalid-designator":
                raise
            return None
    clauses = initializer.clauses
    element = list_element(dtype)
    if element is not None:
        worst = 0
        for clause in clauses:
            ranked = _clause_rank(clause, element, types, user_conversions)
            if ranked is None:
                return None
            worst = max(worst, ranked)
        return worst
    if array_type(dtype):
        return _array_rank(initializer, dtype, types, user_conversions)
    if function_type(dtype):
        return None
    if not is_class_type(dtype):
        if not clauses:
            return 0
        if len(clauses) != 1 or isinstance(clauses[0], ListInitializer):
            return None
        return _clause_rank(clauses[0], dtype, types, user_conversions)
    if len(clauses) == 1 and not isinstance(clauses[0], ListInitializer) and is_class_type(clauses[0].dtype):
        ranked = _clause_rank(clauses[0], dtype, types, False)
        if ranked is not None:
            return ranked  # [over.ics.list]/2, for the same class or a derived one.
    if not user_conversions or dtype is excluded or not _complete(dtype, initializer.coord):
        return None
    if dtype.definition.aggregate:
        return USER_CONVERSION if _aggregate_accepts(dtype, clauses, types, initializer.coord) else None
    constructors = dtype.definition.constructors.overloads
    if not clauses and (not constructors or dtype.definition.aggregate
                        or any(not candidate.parameters for candidate in constructors)):
        return USER_CONVERSION  # Without a declared constructor, the implicit one.
    try:
        arguments = [_decayed(clause) for clause in arguments_of(initializer)]
        select(dtype, dtype.definition.constructors, arguments, types, initializer.coord)
    except CppDiagnostic as error:
        if error.code == "cpp.no-viable-overload":
            return None
        if error.code not in ("cpp.ambiguous-overload", "cpp.use-of-deleted-function"):
            raise
    return USER_CONVERSION


def _array_rank(initializer, dtype, types, user_conversions):
    """[over.ics.list]/6: the worst conversion of an element. An element without a clause comes from `{}`."""
    clauses = initializer.clauses
    if type(dtype.bound) is not int:
        unsupported(initializer.coord, "a list for a reference to an array of unknown bound is not implemented")
    if len(clauses) == 1 and _string_for(clauses[0], dtype):
        unsupported(initializer.coord, "a string literal in the list for an array parameter is not implemented")
    if len(clauses) > dtype.bound:
        return None
    if len(clauses) < dtype.bound:
        clauses = [*clauses, ListInitializer([], initializer.coord)]
    ranks = [_clause_rank(clause, dtype.element, types, user_conversions) for clause in clauses]
    return None if None in ranks else max(ranks, default=0)


def _string_for(clause, dtype):
    """Whether this clause is an array of characters that initializes a whole array like `dtype`."""
    return (not isinstance(clause, ListInitializer) and array_type(clause.dtype)
            and unqualified(clause.dtype.element) == unqualified(dtype.element))


def _aggregate_accepts(dtype, clauses, types, coord):
    """[over.ics.list]/7: whether aggregate initialization from these clauses is possible."""
    return clauses_after(dtype, clauses, 0, types, coord) == len(clauses)


def clauses_after(dtype, clauses, index, types, coord):
    """The index after the clauses that the elements of this aggregate take, or None ([dcl.init.aggr]/12-16)."""
    if array_type(dtype):
        if type(dtype.bound) is not int:
            unsupported(coord, "a list for an array of unknown bound is not implemented")
        elements = [dtype.element] * min(dtype.bound, len(clauses) - index)
    else:
        members = dtype.definition.members[:1] if dtype.is_union else dtype.definition.elements
        elements = [member.dtype for member in members]
    for element in elements:
        if index == len(clauses):
            break
        clause, plain = clauses[index], unqualified(element)
        if element_accepts(clause, element, types, coord):
            index += 1
        elif isinstance(clause, ListInitializer) or not (
                array_type(plain) or is_class_type(plain) and _complete(plain, coord) and plain.definition.aggregate):
            return None
        else:  # The braces of a subaggregate can be left out.
            index = clauses_after(plain, clauses, index, types, coord)
            if index is None:
                return None
    return index


def element_accepts(clause, dtype, types, coord):
    """Whether this one clause can initialize the whole element."""
    if not array_type(dtype):
        return _clause_rank(clause, dtype, types) is not None
    if isinstance(clause, ListInitializer):
        if len(clause.clauses) != 1 or not _string_for(clause.clauses[0], dtype):
            return _aggregate_accepts(dtype, clause.clauses, types, coord)
        clause = clause.clauses[0]
    return _string_for(clause, dtype) and clause.dtype.bound <= dtype.bound


def deduction_pairs(parameter, source):
    """[temp.deduct.call]/1: the patterns and types that a list argument gives to deduction.

    A parameter std::initializer_list<P'> deduces P' from each element. So does an
    array of P', which also deduces its bound from the number of elements.
    """
    pattern = unqualified(parameter.referent if isinstance(parameter, ReferenceType) else parameter)
    if array_type(pattern) and source.initializer.clauses:
        bound = (ArrayType("char", pattern.bound), ArrayType("char", len(source.initializer.clauses)))
        return [bound] + _element_pairs(pattern.element, source)
    return _element_pairs(pattern.arguments[0], source) if _list_pattern(pattern) else []


def _list_pattern(dtype):
    """Whether this is std::initializer_list<P'> with a parameter of a function template in P'."""
    pattern = unqualified(dtype.referent if isinstance(dtype, ReferenceType) else dtype)
    symbol = getattr(pattern, "symbol", None)
    return (getattr(pattern, "cpp_template_id_pattern", False) and symbol.name == "initializer_list"
            and symbol.owner is not None and symbol.owner.namespace_path() == ("std",))


def _element_pairs(element, source):
    pairs = []
    for clause in source.initializer.clauses:
        if isinstance(clause, ListInitializer):
            continue
        dtype = clause.dtype
        if array_type(dtype):
            dtype = PointerType(dtype.element)
        elif function_type(dtype):
            dtype = PointerType(dtype)
        pairs.append((element, unqualified(dtype)))
    return pairs


def compare(source, first, second, types):
    """[over.ics.rank]/3 for a list: -1 if it converts better to `first`, 1 if to `second`."""
    from pcc.frontends.cpp.references import compare as compare_types
    lists = list_element(first) is not None, list_element(second) is not None
    if lists[0] != lists[1]:
        return -1 if lists[0] else 1
    a = rank(source.initializer, first, types, excluded=source.excluded)
    b = rank(source.initializer, second, types, excluded=source.excluded)
    if a != b:
        return -1 if a < b else 1
    referents = [unqualified(dtype.referent) if isinstance(dtype, ReferenceType) else None for dtype in (first, second)]
    if (all(array_type(dtype) for dtype in referents) and referents[0].bound != referents[1].bound
            and unqualified(referents[0].element) == unqualified(referents[1].element)):
        return -1 if referents[0].bound < referents[1].bound else 1  # [over.ics.rank]/3.1
    if source.initializer.designators is not None:
        return 0
    first_ref, second_ref = isinstance(first, ReferenceType), isinstance(second, ReferenceType)
    if first_ref and second_ref and unqualified(first.referent) == unqualified(second.referent):
        return 0 if first.rvalue == second.rvalue else -1 if first.rvalue else 1
    clauses = source.initializer.clauses
    if len(clauses) == 1 and not isinstance(clauses[0], ListInitializer) and not lists[0]:
        return compare_types(clauses[0].dtype, first, second, types, clauses[0].null_pointer)
    return 0


def arguments_of(initializer):
    """The clauses as the arguments of a constructor."""
    return [argument(clause) if isinstance(clause, ListInitializer) else clause for clause in initializer.clauses]


def listed_again(arguments, coord):
    """The list whose clauses these arguments are."""
    return ListInitializer([item.dtype.initializer if braced(item.dtype) else item for item in arguments], coord)


def _resolve(group, arguments, types, coord):
    return resolve_overload(group, argument_types(arguments), types, coord,
                            [item.null_pointer for item in arguments],
                            [item.lvalue or item.assignment_result for item in arguments])


def _takes_list(constructor):
    """[dcl.init.list]/2: an initializer-list constructor."""
    if not constructor.parameters or (list_element(constructor.parameters[0]) is None
                                      and not _list_pattern(constructor.parameters[0])):
        return False
    defaults = getattr(constructor, "default_arguments", ())
    return len(constructor.parameters) == 1 or (
        len(defaults) == len(constructor.parameters) and all(value is not None for value in defaults[1:]))


def select(owner, group, arguments, types, coord):
    """[over.match.list]: the constructor for a list and its arguments.

    The constructors that take a std::initializer_list come first, with the
    whole list as one argument. If none is viable, every constructor takes the
    clauses as its arguments.
    """
    lists = Symbol(group.name, group.kind, group.coord)
    lists.overloads = [candidate for candidate in group.overloads if _takes_list(candidate)]
    if lists.overloads:
        whole = [argument(listed_again(arguments, coord))]
        try:
            return _resolve(lists, whole, types, coord), whole
        except CppDiagnostic as error:
            if error.code != "cpp.no-viable-overload":
                raise
    if len(arguments) == 1 and braced(arguments[0].dtype):
        arguments = [argument(arguments[0].dtype.initializer, owner)]
    return _resolve(group, arguments, types, coord), arguments


def initialized(parser, initializer, dtype, coord):
    """The value that copy-list-initialization of a `dtype` object makes."""
    from pcc.frontends.cpp.class_values import listed, value
    from pcc.frontends.cpp.constants import converted_fact
    from pcc.frontends.cpp.initializers import _lower_scalar
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.designated_initializers import ordered
    dtype = unqualified(dtype)
    element = list_element(dtype)
    initializer = ordered(initializer, dtype)
    clauses = initializer.clauses
    if array_type(dtype):
        return _array(parser, dtype, clauses, coord)
    if element is not None and not copies(clauses, dtype):
        return value(_backed(parser, dtype, element, clauses, coord), dtype, coord)
    if is_class_type(dtype):
        if copies(clauses, dtype):
            return clauses[0]
        _complete(dtype, coord)
        return listed(parser, dtype, initializer, coord, copy_initialization=True)
    if vector_type(dtype):
        return vector_value(parser, dtype, initializer, coord)
    node = _lower_scalar(dtype, initializer, parser.types, parser._convert, coord)
    typename = c_ast.Typename(None, [], parser._scalar_type(None, dtype, coord), coord)
    fact = None
    if clauses:
        fact = converted_fact(parser._constant_fact(clauses[0]), dtype, parser.types, coord)
    return Expression(c_ast.Cast(typename, node, coord), dtype, constant_fact=fact)


def scalar_value(parser, dtype, *, copied=False):
    """The value that the list ahead gives a pointer, an enumeration or std::nullptr_t."""
    from pcc.frontends.cpp.parser import Expression
    dtype, coord = unqualified(dtype), parser._peek().coord
    expression = parser._decay_array(scalar_element(parser, dtype, copied=copied))
    fact = parser._constant_fact(expression) if is_enum_type(dtype) else None
    return Expression(parser._convert(expression, dtype, coord), dtype, constant_fact=fact)


def scalar_element(parser, dtype, *, copied=False):
    """The element of the list ahead, which initializes a scalar, or a zero for `{}`.

    [dcl.init.list]/3: `{}` value-initializes, and `{x}` converts x implicitly
    without narrowing. /3.8: unless the list is `copied`, an integer converts
    to an enumeration with a fixed underlying type.
    """
    from pcc.frontends.cpp.constants import converted_fact
    from pcc.frontends.cpp.conversion_functions import converted
    from pcc.frontends.cpp.function_pointers import select
    from pcc.frontends.cpp.parser import Expression
    dtype = unqualified(dtype)
    coord = parser._expect("{").coord
    if parser._accept("}"):
        if is_enum_type(dtype):
            return parser._enum_constant_expression(dtype, 0, coord)
        return parser._literal("int", "0", "nullptr" if dtype == "nullptr" else "int", coord, 0)
    if parser._peek().value == "{":
        raise CppDiagnostic("cpp.invalid-scalar-initializer",
                            "a scalar initializer list cannot contain another braced list", coord)
    expression = select(parser, parser._expression(), dtype, coord)
    expression = converted(parser, expression, dtype, coord, direct=not copied)
    parser._require_value(expression)
    if parser._accept(",") and parser._peek().value != "}":
        raise CppDiagnostic("cpp.too-many-initializers", "a scalar takes at most one initializer", coord)
    parser._expect("}")
    if not is_enum_type(dtype):
        check_list_conversion(expression, dtype, parser.types, coord)
        return expression
    if unqualified(expression.dtype) is dtype:
        return expression
    if copied or not dtype.fixed:
        raise CppDiagnostic("cpp.invalid-conversion", "a value of another type does not initialize this enumeration",
                            coord)
    check_list_conversion(expression, dtype.underlying, parser.types, coord)
    return Expression(parser._convert(expression, dtype, coord, force=True), dtype,
                      constant_fact=converted_fact(parser._constant_fact(expression), dtype, parser.types, coord,
                                                   allow_scoped=True))


def copies(clauses, dtype):
    """Whether the one clause is an object of this class or of a derived one."""
    from pcc.frontends.cpp.inheritance import derived_to_base
    return (len(clauses) == 1 and not isinstance(clauses[0], ListInitializer) and is_class_type(clauses[0].dtype)
            and (unqualified(clauses[0].dtype) is dtype or derived_to_base(clauses[0].dtype, dtype)))


def _backed(parser, dtype, element, clauses, coord):
    """[dcl.init.list]/5: the std::initializer_list<element> of an array with these elements."""
    members = dtype.definition.members if _complete(dtype, coord) else ()
    if len(members) != 2 or not isinstance(unqualified(members[0].dtype), PointerType):
        unsupported(coord, "this std::initializer_list does not hold a pointer and a size")
    count = c_ast.Constant("int", str(len(clauses)), coord)
    if not clauses:
        first = c_ast.Constant("int", "0", coord)
        return _object(parser, dtype, [], first, count, coord)
    statements, name = _elements(parser, unqualified(element), clauses, coord)
    return _object(parser, dtype, statements, c_ast.ID(name, coord), count, coord)


def array_prvalue(parser, dtype, initializer, coord):
    """[expr.type.conv] Materialize a list-initialized array of scalars.

    Each occurrence of an incomplete array alias deduces its own bound.
    The stores for a braced list run in clause order, including when the
    array is immediately discarded after a pack expansion.
    """
    from pcc.frontends.cpp.arrays import deduce_list_bound
    if array_type(dtype.element) or is_class_type(dtype.element):
        unsupported(coord, "an array prvalue with aggregate elements is not implemented")
    if dtype.bound is None:
        dtype = deduce_list_bound(dtype, initializer, parser.types)
    if len(initializer.clauses) > dtype.bound:
        raise CppDiagnostic("cpp.too-many-initializers", "too many array initializer clauses", coord)
    return _array(parser, dtype, initializer.clauses, coord)


def _array(parser, dtype, clauses, coord):
    """[dcl.init.list]/3.10: the temporary array that a reference parameter binds to."""
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.references import xvalue
    clauses = [*clauses, *(ListInitializer([], coord) for _ in range(dtype.bound - len(clauses)))]
    statements, name = _elements(parser, unqualified(dtype.element), clauses, coord)
    address = c_ast.StmtExpr(c_ast.Compound([*statements, c_ast.UnaryOp("&", c_ast.ID(name, coord), coord)], coord), coord)
    return xvalue(Expression(c_ast.UnaryOp("*", address, coord), dtype, True), coord)


def _elements(parser, stored, clauses, coord):
    """The statements that initialize an array of temporaries, and its name."""
    from pcc.frontends.cpp.class_values import full_expression_storage, trivially_copied
    name = parser._fresh_projection_name("__pcc_cpp_list_")
    if array_type(stored):
        unsupported(coord, "a list for an array of arrays is not implemented")
    if is_class_type(stored) and not trivially_copied(stored):
        return [_constructed(parser, stored, name, clauses, coord)], name
    storage = full_expression_storage(parser)
    if storage is None:
        unsupported(coord, "a list here has no block that owns its elements")
    storage.append(parser._decl(name, ArrayType(stored, len(clauses)), coord))
    return stores(parser, name, stored, clauses, coord), name


def stores(parser, name, stored, clauses, coord):
    """The assignments that give the elements of the array `name` their C values."""
    statements = []
    for index, clause in enumerate(clauses):
        target = c_ast.ArrayRef(c_ast.ID(name, coord), c_ast.Constant("int", str(index), coord), coord)
        statements.append(c_ast.Assignment("=", target, _element(parser, clause, stored, coord), coord))
    return statements


def _object(parser, dtype, statements, first, count, coord):
    name = parser._fresh_projection_name("__pcc_cpp_temporary_")
    declaration = parser._decl(name, dtype, coord, c_ast.InitList([first, count], coord))
    return c_ast.StmtExpr(c_ast.Compound([*statements, declaration, c_ast.ID(name, coord)], coord), coord)


def _element(parser, clause, dtype, coord):
    """The C value that copy-initializes one element."""
    from pcc.frontends.cpp.class_values import converted_value, same_class_value
    if isinstance(clause, ListInitializer):
        return initialized(parser, clause, dtype, coord).node
    if not is_class_type(dtype):
        check_list_conversion(clause, dtype, parser.types, coord)
        return parser._convert(clause, dtype, coord)
    node = same_class_value(parser, clause, dtype)
    if node is None:
        node = converted_value(parser, clause, dtype, coord)
    if node is None:
        unsupported(coord, "this conversion of a list element is not implemented")
    return node


def _constructed(parser, dtype, name, clauses, coord):
    """The statement that constructs an array of temporaries, which the full-expression destroys."""
    from pcc.frontends.cpp.class_arrays import initialize
    from pcc.frontends.cpp.class_temporaries import own
    array = ArrayType(dtype, len(clauses))
    construction = c_ast.Compound(initialize(parser, array, c_ast.ID(name, coord), "list",
                                             ListInitializer(clauses, coord), coord), coord)
    own(parser, construction, Symbol("<temporary>", "value", coord, dtype=array, c_name=name))
    return construction


def deduce_placeholder(parser, initializer, coord):
    """[dcl.spec.auto]: `auto x = {...}` declares a std::initializer_list."""
    from pcc.frontends.cpp.placeholder_types import initializer_type
    elements = []
    for clause in initializer.clauses:
        if isinstance(clause, ListInitializer):
            raise CppDiagnostic("cpp.invalid-placeholder", "a nested list has no type to deduce", clause.coord)
        elements.append(initializer_type(parser, clause, coord))
    if not elements or any(element != elements[0] for element in elements):
        raise CppDiagnostic("cpp.invalid-placeholder", "the elements of this list do not have one type", coord)
    return specialization(parser, elements[0], coord)


def specialization(parser, element, coord):
    """std::initializer_list<element>, whose template the unit must have declared."""
    std = parser.scope.global_scope().names.get("std")
    template = None if std is None or std.namespace_scope is None else std.namespace_scope.lookup_qualified(
        "initializer_list", coord, ("class-template",))
    if template is None:
        raise CppDiagnostic("cpp.missing-initializer-list", "a list needs the header <initializer_list>", coord)
    from pcc.frontends.cpp.class_templates import specialization as specialized
    return specialized(parser, template, (element,), coord)
