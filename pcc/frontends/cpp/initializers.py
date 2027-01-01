"""Checked C++17 explicit-brace aggregate initialization over the shared C AST.

This layer retains typed initializer clauses in source order and adds only
list-initialization constraints to the existing arithmetic/pointer conversion
owner. Constructor overloads, user-defined conversions and floating/object
constant evaluation remain explicit capability boundaries. No host floating
point or C constant evaluator substitutes for missing C++ constexpr semantics.

Rules: WG21 N4659 [dcl.init.aggr], [dcl.init.list], [expr.const], with P1957R2's
pointer-to-bool narrowing defect correction against C++17. Rule tests are
original PCC inputs, not copied GCC or Clang test-suite sources.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import (
    check_aggregate_destructor_access,
    empty_list_initialize,
    is_class_type,
    require_complete,
)
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.constants import KNOWN, NOT_CONSTANT
from pcc.frontends.cpp.floating_constants import (
    FLOATING, converted as floating_converted, width as floating_width,
)
from pcc.frontends.cpp.types import (
    FLOAT_RANKS, PointerType, ReferenceType, array_type, function_type, is_enum_type, member_pointer_type, unqualified,
    vector_type,
)
from pcc.frontends.cpp.vector_types import elements as vector_elements

# The bits of a value's binary significand, with the implicit one.
_SIGNIFICANDS = {"__fp16": 11, "float": 24, "double": 53}


class ListInitializer:
    """One braced list; children are lists or existing typed Expressions."""

    def __init__(self, clauses, coord, designators=None):
        self.values = tuple(clauses)
        self.coord = coord
        self.designators = designators  # The tokens of the names in `{.member = value}`.
        self.union_member = None  # The one that a designator names, if this is the list of a union.

    @property
    def clauses(self):
        """What the list holds in order. `designated_initializers.ordered` gives a designated one this form."""
        if self.designators is not None:
            raise CppDiagnostic("cpp.invalid-designator", "designators need an aggregate class", self.coord)
        return self.values


def parse_initializer_list(parser):
    """Consume exactly one braced list, without conversions.

    Only the pattern of a pack expansion is read more than once.
    """
    if parser.template_function is not None:
        raise CppDiagnostic(
            "cpp.unsupported.class-templates",
            "class list-initializers in templates are not implemented",
            parser._peek().coord,
        )
    from pcc.frontends.cpp.function_pointers import overloaded
    opening = parser._expect("{")
    clauses, designators = [], []
    if parser._accept("}"):
        return ListInitializer(clauses, opening.coord)
    designated = parser._peek().value == "."

    def parse_designator():
        if not designated and parser._peek().value != ".":
            return
        if not parser._accept("."):
            raise CppDiagnostic("cpp.invalid-designator", "a list has a designator for every clause or for none",
                                parser._peek().coord)
        designators.append(parser._identifier())
        if not designated or parser._peek().value not in ("=", "{"):
            raise CppDiagnostic("cpp.invalid-designator", "a designator is '.member' before an initializer, "
                                "and a list has one for every clause or for none", parser._peek().coord)
        parser._accept("=")

    def parse_clause():
        if parser._peek().value == "{":
            clauses.append(parse_initializer_list(parser))
            return
        clause = parser._expression()
        # Retain the type of a class leaf so Sema can reject class-copy
        # paths rather than accidentally brace-eliding or casting them.
        # An overloaded function name waits for its element's type.
        if not overloaded(clause):
            parser._require_value(clause, allow_class=True, object_address=is_class_type(clause.dtype))
        clauses.append(clause)

    from pcc.frontends.cpp.variadic_templates import reject_expansion
    while True:
        parse_designator()
        parse_clause()
        if parser._peek().value == "...":
            reject_expansion(parser)
        if parser._accept("}") or parser._expect(",") and parser._accept("}"):
            return ListInitializer(clauses, opening.coord, designators if designated else None)


def _integral_range(dtype, types):
    if is_enum_type(dtype):
        return unqualified(dtype).value_range
    if dtype == "bool":
        return (0, 1)
    width = types.width(dtype)
    if types.unsigned(dtype):
        return (0, (1 << width) - 1)
    return (-(1 << (width - 1)), (1 << (width - 1)) - 1)


def check_list_conversion(expression, dtype, types, coord):
    """Check a copy-initialized aggregate element without evaluating it.

    Value-dependent conversions consume the shared typed constant proof.
    Unmodeled constants retain a capability diagnostic.
    A const-looking source spelling, host float conversion, or C constant
    evaluator is not a substitute.
    This is not general direct-list-initialization: e.g. nullptr-to-bool has a
    special direct-initialization rule, but is not an implicit conversion for
    an aggregate element. Reuse the shared implicit conversion owner here.
    """
    # List constraints see the standard array-to-pointer transformation too;
    # otherwise a bool element would bypass the pointer-narrowing rule below.
    # Preserve the original array's element qualifiers before stripping cv.
    source = (PointerType(expression.dtype.element) if array_type(expression.dtype)
              else PointerType(expression.dtype) if function_type(expression.dtype)
              else unqualified(expression.dtype))
    destination = unqualified(dtype)
    from pcc.frontends.cpp.conversion_functions import object_lvalue, result_type, select
    functions = select(source, destination, types, lvalue=object_lvalue(expression))
    if len(functions) > 1:
        raise CppDiagnostic("cpp.ambiguous-conversion", "several conversion functions convert equally well", coord)
    if functions:
        # The result of the function is the source of the standard conversion.
        from pcc.frontends.cpp.references import call_result
        if is_class_type(destination):
            return
        result = result_type(functions[0].conversion_type)
        return check_list_conversion(call_result(None, result, coord, selected=functions[0]), dtype, types, coord)
    from pcc.frontends.cpp.function_pointers import overloaded, pointer_to_function
    if overloaded(expression):
        if pointer_to_function(destination) or member_pointer_type(destination):
            return  # [over.over]: the conversion itself selects the function
        raise CppDiagnostic("cpp.invalid-conversion", "an overloaded function name has no conversion to this type", coord)
    if is_class_type(source) or is_class_type(destination):
        raise CppDiagnostic(
            "cpp.unsupported.class-initialization",
            "class-copy and user-defined list conversions are not implemented", coord,
        )
    if types.conversion_rank(source, destination, expression.null_pointer) is None:
        raise CppDiagnostic("cpp.invalid-conversion", "invalid list-initialization conversion", coord)
    if source == destination:
        return
    # P1957R2 is a defect correction against C++17. A pointer's bool conversion
    # exists, but does not make its use in a list non-narrowing.
    if isinstance(source, PointerType) and destination == "bool":
        raise CppDiagnostic("cpp.narrowing-conversion", "pointer-to-bool list conversion narrows", coord)
    source_integral = types.integral_operand(source)
    destination_integral = types.integral(destination)
    if source in FLOAT_RANKS and destination_integral:
        raise CppDiagnostic("cpp.narrowing-conversion", "floating-to-integral list conversion narrows", coord)
    needs_constant = False
    if source_integral and destination_integral:
        source_min, source_max = _integral_range(source, types)
        destination_min, destination_max = _integral_range(destination, types)
        needs_constant = source_min < destination_min or source_max > destination_max
    elif source_integral and destination in FLOAT_RANKS:
        # Even short -> double requires the constant-expression exception; the
        # rule is not relaxed merely because every short value is representable.
        needs_constant = True
    elif source in FLOAT_RANKS and destination in FLOAT_RANKS:
        needs_constant = FLOAT_RANKS[source] > FLOAT_RANKS[destination]
    if needs_constant:
        fact = expression.constant_fact
        # Only the typed C++ proof owner may discharge this exception.
        # An arbitrary C Constant node or a source spelling is not proof.
        if fact is not None and fact.dtype == source:
            if fact.status == NOT_CONSTANT:
                raise CppDiagnostic(
                    "cpp.narrowing-conversion",
                    "this list conversion requires a constant expression: " + fact.reason, coord,
                )
            if source_integral and destination_integral and fact.status == KNOWN:
                if destination_min <= fact.value <= destination_max:
                    return
                raise CppDiagnostic("cpp.narrowing-conversion",
                                    "constant value is not representable in the destination type", coord)
            if fact.status == FLOATING and floating_width(destination, types) is not None:
                # [dcl.init.list]/7.2: the value must be in range, but it can be rounded.
                if floating_converted(fact.value, destination, types) is not None:
                    return
                raise CppDiagnostic("cpp.narrowing-conversion",
                                    "constant value is not in the range of the destination type", coord)
        if (source_integral and destination in _SIGNIFICANDS
                and fact is not None and fact.dtype == source and fact.status == KNOWN):
            # [dcl.init.list]/7.3: the value must survive the round trip, so
            # its significant bits must fit the binary significand.
            magnitude = abs(fact.value)
            if magnitude:
                magnitude //= magnitude & -magnitude
            if (magnitude.bit_length() <= _SIGNIFICANDS[destination]
                    and floating_converted(fact.value, destination, types) is not None):
                return
            raise CppDiagnostic("cpp.narrowing-conversion",
                                "constant value is not representable in the destination type", coord)
        raise CppDiagnostic(
            "cpp.unsupported.narrowing-analysis",
            "this list conversion requires typed constant-expression analysis", coord,
        )


def _zero_initializer(dtype, coord):
    if isinstance(dtype, ReferenceType):
        raise CppDiagnostic("cpp.reference-initializer-required", "a reference member needs an initializer", coord)
    if array_type(dtype):
        from pcc.frontends.cpp.arrays import zero_array_initializer
        return zero_array_initializer(dtype, coord)
    if is_class_type(dtype):
        raise CppDiagnostic(
            "cpp.unsupported.class-initialization",
            "class value-initialization requires the scoped aggregate owner", coord,
        )
    from pcc.frontends.cpp.data_member_pointers import data_pointer, null
    if data_pointer(dtype):
        return null(coord)
    # This is value-initialization, not a narrowing conversion from a user
    # clause. The existing C initializer owner performs target scalar zeroing.
    return c_ast.Constant("int", "0", coord)


def _lower_scalar(dtype, initializer, types, convert, coord):
    if vector_type(dtype):
        if isinstance(initializer, ListInitializer):
            return vector_elements(dtype, initializer, types, convert)
        return convert(initializer, dtype, coord)
    if isinstance(initializer, ListInitializer):
        if not initializer.clauses:
            return _zero_initializer(dtype, initializer.coord)
        if len(initializer.clauses) != 1:
            raise CppDiagnostic(
                "cpp.too-many-initializers", "a scalar subobject takes at most one initializer",
                initializer.coord,
            )
        clause = initializer.clauses[0]
        # [dcl.init.list]/3.8 requires a single element of a type E. A nested
        # braced-init-list has no type; recursively peeling it would accept
        # invalid scalar forms such as int{{1}} or int{{}}.
        if isinstance(clause, ListInitializer):
            raise CppDiagnostic(
                "cpp.invalid-scalar-initializer",
                "a scalar initializer list cannot contain another braced list",
                clause.coord,
            )
        return _lower_scalar(dtype, clause, types, convert, initializer.coord)
    check_list_conversion(initializer, dtype, types, coord)
    return convert(initializer, dtype, coord)


def _copies(source, dtype):
    from pcc.frontends.cpp.inheritance import derived_to_base
    return unqualified(source) is unqualified(dtype) or derived_to_base(unqualified(source), unqualified(dtype))


def same_object(initializer, dtype):
    """[dcl.init.list]/3.1: the only clause of a list for an aggregate class, if it is an object of that class.

    The object of a derived class counts too. It initializes the whole aggregate, not the first member.
    """
    if (initializer.designators is not None  # `{.member = object}` is never a copy.
            or len(initializer.clauses) != 1 or isinstance(initializer.clauses[0], ListInitializer)
            or initializer.union_member is not None or not unqualified(dtype).definition.aggregate):
        return None
    clause = initializer.clauses[0]
    return clause if is_class_type(clause.dtype) and _copies(clause.dtype, dtype) else None


def lower_aggregate_initializer(dtype, initializer, types, convert, *, scope):
    """Return ordered C InitList storage only after C++ list Sema succeeds.

    ``convert`` is the existing bound parser._convert callback. No other
    implicit conversion policy is introduced by this module. Both direct-list
    and copy-list initialization of an aggregate copy-initialize its elements;
    no direct-init-only nullptr-to-bool exception is introduced for a field.
    """
    if not is_class_type(dtype):
        raise TypeError("aggregate initializer lowering requires a class type")
    if not isinstance(initializer, ListInitializer):
        raise TypeError("aggregate initializer lowering requires a braced initializer tree")
    from pcc.frontends.cpp.designated_initializers import ordered
    initializer = ordered(initializer, dtype)
    require_complete(dtype, initializer.coord)
    from pcc.frontends.cpp.default_member_initializers import has_initializers, unsupported
    initialized = has_initializers(unqualified(dtype).definition)
    if initialized and not unqualified(dtype).definition.aggregate:
        unsupported(initializer.coord)
    if not initializer.clauses and not initialized:
        return empty_list_initialize(dtype, initializer.coord, scope=scope)
    definition = unqualified(dtype).definition
    if not definition.aggregate:
        raise CppDiagnostic(
            "cpp.unsupported.class-constructors",
            "nonempty initialization of a nonaggregate requires constructor semantics",
            initializer.coord,
        )
    # An aggregate initialized from a single same-type class expression uses
    # copy semantics rather than an element list.
    if same_object(initializer, dtype) is not None:
        raise CppDiagnostic(
            "cpp.unsupported.class-initialization",
            "class-expression initializer clauses require copy/conversion semantics",
            initializer.coord,
        )
    check_aggregate_destructor_access(definition, scope)
    clauses = InitializerClauses(initializer)
    result = _aggregate_members(dtype, clauses, types, convert, scope)
    if clauses.peek() is not None:
        raise CppDiagnostic(
            "cpp.too-many-initializers", "too many aggregate initializer clauses", initializer.coord
        )
    return result


class InitializerClauses:
    """The clauses of one list, which nested subaggregates without braces share."""

    def __init__(self, initializer):
        self.values, self.index, self.coord = initializer.clauses, 0, initializer.coord
        self.union_member = initializer.union_member

    def peek(self):
        return self.values[self.index] if self.index < len(self.values) else None

    def skip_omitted(self):
        """Whether the next member has no clause."""
        from pcc.frontends.cpp.designated_initializers import Omitted
        if isinstance(self.peek(), Omitted):
            self.index += 1
            return True
        return self.peek() is None

    def take(self):
        self.index += 1
        return self.values[self.index - 1]


def _aggregate_members(dtype, clauses, types, convert, scope):
    """Initialize the members from the next clauses, then the rest from `{}`."""
    definition = unqualified(dtype).definition
    members = definition.members
    if unqualified(dtype).is_union:
        # [dcl.init.aggr]/16: a union's list initializes its first member.
        chosen, clauses.union_member = clauses.union_member, None
        if chosen is not None:
            value = initialize_element(chosen.dtype, clauses, types, convert, scope)
            return c_ast.InitList([c_ast.NamedInitializer([c_ast.ID(chosen.c_name, clauses.coord)], value)],
                                  clauses.coord)
        members = members[:1]
    from pcc.frontends.cpp.default_member_initializers import has_initializers, omitted

    def element(member):
        without = clauses.skip_omitted()
        if without and getattr(member, "default_initializer_tokens", None) is not None:
            return omitted(member, clauses.coord)
        if without and is_class_type(member.dtype) and has_initializers(unqualified(member.dtype).definition):
            return lower_aggregate_initializer(member.dtype, ListInitializer([], clauses.coord), types, convert,
                                               scope=scope)
        if without:
            return (empty_list_initialize(member.dtype, clauses.coord, scope=scope) if is_class_type(member.dtype)
                    else _zero_initializer(member.dtype, clauses.coord))
        return initialize_element(member.dtype, clauses, types, convert, scope)
    values = []
    for base in definition.elements[:len(definition.bases)]:
        values += _base_value(definition, base, clauses, element)
    values += [element(member) for member in members]
    if definition.bases:  # The record can have fields in between that no element initializes.
        names = [None] * (len(values) - len(members)) + [member.c_name for member in members]
        values = [value if name is None else c_ast.NamedInitializer([c_ast.ID(name, clauses.coord)], value)
                  for name, value in zip(names, values)]
    if not values:
        values.append(c_ast.Constant("int", "0", clauses.coord))
    return c_ast.InitList(values, clauses.coord)


def _base_value(definition, base, clauses, element):
    """The initializers of the C field of this base from the next clause: one, or none for an empty base."""
    from pcc.frontends.cpp.base_layout import storage
    from pcc.frontends.cpp.operators import _observable
    field, clause = storage(definition, base.dtype), clauses.peek()
    if field is not None and field.opaque:
        raise CppDiagnostic("cpp.unsupported.class-initialization",
                            "a list for a base whose padding holds members is not implemented here", clauses.coord)
    value = element(base)
    if field is not None and field.name is not None:
        return [c_ast.NamedInitializer([c_ast.ID(field.name, clauses.coord)], value)]
    if not (clause is None or isinstance(clause, ListInitializer)) and _observable(clause.node, None):
        raise CppDiagnostic("cpp.unsupported.class-initialization",
                            "an expression that initializes an empty base is not implemented here", clauses.coord)
    return []


def elides(clause, dtype, types):
    """[dcl.init.aggr]/15: whether this clause of a list cannot initialize the whole subaggregate `dtype`."""
    from pcc.frontends.cpp.braced_lists import _clause_rank
    return unqualified(dtype).definition.aggregate and (
        not is_class_type(clause.dtype) or _clause_rank(clause, unqualified(dtype), types) is None)


def initialize_element(dtype, clauses, types, convert, scope):
    """[dcl.init.aggr]/12-15: copy-initialize one element from the next clause.

    A subaggregate without its own braces takes as many clauses as it has
    elements. The C initializer always gets a nested list, so the C frontend
    makes no such decision.
    """
    from pcc.frontends.cpp.arrays import (
        array_elements, lower_array_initializer, string_initializer, takes_string,
    )
    clause = clauses.peek()
    if isinstance(dtype, ReferenceType):
        if isinstance(clause, ListInitializer):
            raise CppDiagnostic("cpp.unsupported.references",
                                "this initializer of a reference member of an aggregate is not implemented",
                                clauses.coord)
        clauses.take()
        return convert(clause, dtype, clause.node.coord)
    if isinstance(clause, ListInitializer):
        clauses.take()
        if array_type(dtype):
            return lower_array_initializer(dtype, clause, types, convert, scope)
        if is_class_type(dtype):
            copied = same_object(clause, dtype)
            if copied is not None:
                return initialize_element(dtype, InitializerClauses(ListInitializer([copied], clause.coord)), types,
                                          convert, scope)
            return lower_aggregate_initializer(dtype, clause, types, convert, scope=scope)
        return _lower_scalar(dtype, clause, types, convert, clauses.coord)
    if array_type(dtype):
        if takes_string(dtype, clause):
            return string_initializer(dtype, clauses.take(), clause.node.coord)[1]
        return array_elements(dtype, clauses, types, convert, scope)
    if not is_class_type(dtype):
        return _lower_scalar(dtype, clauses.take(), types, convert, clauses.coord)
    if is_class_type(clause.dtype) and not elides(clause, dtype, types):
        clauses.take()
        if clause.list_value is not None and unqualified(clause.dtype) is unqualified(dtype):
            # [dcl.init]/17.6.1: the list of the prvalue initializes the element.
            return lower_aggregate_initializer(dtype, clause.list_value, types, convert, scope=scope)
        return convert(clause, dtype, clause.node.coord)
    definition = unqualified(dtype).definition
    if definition.aggregate and not definition.elements:
        raise CppDiagnostic("cpp.unsupported.aggregate-brace-elision",
                            "an empty class requires its own braces here", clause.node.coord)
    if not definition.aggregate:
        clauses.take()
        return convert(clause, dtype, clause.node.coord)
    check_aggregate_destructor_access(definition, scope)
    return _aggregate_members(dtype, clauses, types, convert, scope)
