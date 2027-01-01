"""An aggregate class with members that C does not copy: `Entry{"name", 1}`.

N4659 [dcl.init.aggr]/3, [class.copy.elision]. The members are constructed in
order at their addresses, so the value is a class prvalue like that of a
constructor call. An exception destroys the members that are complete. The
temporaries of the clauses belong to the enclosing full-expression.
"""
from dataclasses import dataclass

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.class_result_guards import PendingClassResult, pending_node
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.initializers import InitializerClauses, ListInitializer, elides
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import PointerType, ReferenceType, array_type, unqualified


@dataclass(frozen=True, eq=False)
class AggregatePrvalue(PendingClassResult):
    dtype: object
    initializer: ListInitializer
    coord: object

    def emit_into(self, parser, destination, coord):
        """The statement that initializes the object at `destination`."""
        pointer = unqualified(destination.dtype)
        if not isinstance(pointer, PointerType) or pointer.pointee is not self.dtype:
            raise CppDiagnostic("cpp.class-result-destination",
                                "result destination must be a writable pointer to the exact class", coord)
        clauses = InitializerClauses(self.initializer)
        statements = _members(parser, self.dtype, destination.node, clauses, coord)
        if clauses.peek() is not None:
            raise CppDiagnostic("cpp.too-many-initializers", "too many aggregate initializer clauses", self.coord)
        return c_ast.StmtExpr(c_ast.Compound([*statements, c_ast.Constant("int", "0", coord)], coord), coord)


def constructed(dtype):
    """Whether a list for this aggregate class does more than a C initializer can."""
    return unqualified(dtype).definition.aggregate and constructed_members(dtype)


def constructs(dtype, initializer):
    """Whether this list for the aggregate class `dtype` calls a constructor for `{...}` or for an omitted member."""
    owner = unqualified(dtype)
    if constructed(owner):
        return True
    if owner.is_union:
        from pcc.frontends.cpp.designated_initializers import ordered
        initializer = ordered(initializer, owner)
    named = initializer.union_member
    if named is not None:
        return _constructed_member(named) or _nested(initializer)
    if _object_clause(initializer) and _uncopied(owner) or owner.definition.bases and _empty_base_objects(owner, initializer):
        return True
    return _calls_constructor(owner, _designated(initializer)) and (
        len(initializer.values) < len(_initialized(owner, not initializer.values)) or _nested(initializer))


def _object_clause(initializer):
    return any([_object_clause(clause) if isinstance(clause, ListInitializer) else is_class_type(clause.dtype)
                for clause in initializer.values])


def _uncopied(owner):
    """Whether an element, at any depth, is an object of a class that C does not copy, so that code makes it."""
    from pcc.frontends.cpp.arrays import element_type
    from pcc.frontends.cpp.class_values import trivially_copied
    from pcc.frontends.cpp.empty_values import empty_value
    for member in owner.definition.elements:
        element = unqualified(element_type(member.dtype))
        if is_class_type(element) and element.definition is not None and (
                not (trivially_copied(element) or empty_value(element)) or _uncopied(element)):
            return True
    return False


def _empty_base_objects(owner, initializer):
    """Whether an expression initializes an empty base, for which the C record has no field."""
    from pcc.frontends.cpp.inheritance import is_empty_class
    bases = owner.definition.elements[:len(owner.definition.bases)]
    return any([is_empty_class(base.dtype) and not isinstance(clause, ListInitializer) and is_class_type(clause.dtype)
                for base, clause in zip(bases, initializer.values)])


def _nested(initializer):
    return any(isinstance(clause, ListInitializer) for clause in initializer.values)


def _designated(initializer):
    """Whether a designator in the list can name another member of a union than the first."""
    return initializer.designators is not None or any(
        isinstance(clause, ListInitializer) and _designated(clause) for clause in initializer.values)


def _calls_constructor(dtype, designated):
    """Whether a member of this aggregate, at any depth, is an object of a class with constructors."""
    from pcc.frontends.cpp.arrays import element_type
    owner = unqualified(dtype)
    for member in owner.definition.elements if designated else _initialized(owner, False):
        element = unqualified(element_type(member.dtype))
        if is_class_type(element) and element.definition is not None and (
                _calls_constructor(element, designated) if element.definition.aggregate
                else bool(element.definition.constructors.overloads)):
            return True
    return False


def _initialized(owner, without):
    """The members that a list initializes: of a union the first one, or `without` clauses the one with a default."""
    members = owner.definition.members
    if not owner.is_union:
        return owner.definition.elements
    default = [member for member in members if getattr(member, "default_initializer_tokens", None) is not None]
    return default if without and default else members[:1]


def constructed_members(dtype):
    owner = unqualified(dtype)
    # Only a union has another member for a list without clauses. Two questions for each base would double with the depth.
    return any(_constructed_member(member) for without in ((False, True) if owner.is_union else (False,))
               for member in _initialized(owner, without))


def _constructed_member(member):
    from pcc.frontends.cpp.default_member_initializers import bound_anew
    from pcc.frontends.cpp.anonymous_unions import default_variant
    from pcc.frontends.cpp.inheritance import BaseSlot
    if isinstance(member, BaseSlot):
        from pcc.frontends.cpp.base_layout import storage
        field = storage(member.definition, member.dtype)
        return field is not None and field.opaque or _constructed_class(member.dtype)
    if default_variant(member) is not member:
        return _constructed_member(default_variant(member))
    if (bound_anew(member) or getattr(member, "default_initializer_receivers", ())
            or getattr(member, "default_initializer_requests", ())):
        return True
    dtype = unqualified(member.dtype)
    if array_type(dtype):
        from pcc.frontends.cpp.class_arrays import constructed as constructed_array
        return constructed_array(dtype)
    return is_class_type(dtype) and _constructed_class(dtype)


def _constructed_class(dtype):
    from pcc.frontends.cpp.class_values import trivially_copied
    from pcc.frontends.cpp.empty_values import empty_value
    if dtype.definition.aggregate:
        return constructed(dtype)
    return not (trivially_copied(dtype) or empty_value(dtype))


def prvalue(parser, dtype, initializer, coord, emitted=False):
    """The value of a braced list for the aggregate class `dtype`, which the caller has `emitted` in any case."""
    from pcc.frontends.cpp.classes import check_aggregate_destructor_access
    from pcc.frontends.cpp.designated_initializers import ordered
    from pcc.frontends.cpp.parser import Expression
    owner = unqualified(dtype)
    check_aggregate_destructor_access(owner.definition, parser.scope)
    parser.has_class_result_plans = True
    result = Expression(AggregatePrvalue(owner, ordered(initializer, owner), coord), owner)
    if parser.unevaluated_depth and not emitted:  # Nothing else checks the clauses: `decltype(T{1, 2, 3})`.
        nowhere = c_ast.Cast(c_ast.Typename(None, [], parser._scalar_type(None, PointerType(owner), coord), coord),
                             c_ast.Constant("int", "0", coord), coord)
        result.node.emit_into(parser, Expression(nowhere, PointerType(owner)), coord)
    return result


def class_value(parser, owner, initializer, coord):
    """The value of the list for a class that C copies as a structure."""
    from pcc.frontends.cpp.class_values import value
    from pcc.frontends.cpp.parser import Expression
    name = parser._fresh_projection_name("__pcc_cpp_temporary_")
    address = Expression(c_ast.UnaryOp("&", c_ast.ID(name, coord), coord), PointerType(owner))
    construction = prvalue(parser, owner, initializer, coord, emitted=True).node.emit_into(parser, address, coord)
    result = value(c_ast.StmtExpr(c_ast.Compound([
        parser._decl(name, owner, coord), construction, c_ast.ID(name, coord)], coord), coord), owner, coord)
    from pcc.frontends.cpp.list_objects import holds_temporaries
    result.holds_temporaries = holds_temporaries(owner)
    return result


def initialize_local(parser, symbol, initializer=None):
    """The statements of `T name{...}` or `T name = {...}`; the list is ahead unless it is given."""
    from pcc.frontends.cpp.class_result_lifetimes import initialize_local as initialize
    from pcc.frontends.cpp.initializers import parse_initializer_list
    initializer = parse_initializer_list(parser) if initializer is None else initializer
    parser._end_init_declarator()
    return initialize(parser, symbol, prvalue(parser, symbol.dtype, initializer, symbol.coord), symbol.coord)


def empty_base(parser, base, address, coord):
    """The statements of `B()` for a base subobject whose class is an aggregate."""
    if constructed(base):
        return _members(parser, base, address, InitializerClauses(ListInitializer([], coord)), coord)
    size = c_ast.UnaryOp("sizeof", c_ast.Typename(None, [], parser._scalar_type(None, base, coord), coord), coord)
    return [c_ast.FuncCall(c_ast.ID("__builtin_memset", coord), c_ast.ExprList(
        [address, c_ast.Constant("int", "0", coord), size], coord), coord)]


def _members(parser, owner, address, clauses, coord):
    """Initialize the bases and the members of the object at `address` from the next clauses."""
    from pcc.frontends.cpp.inheritance import BaseSlot
    from pcc.frontends.cpp.lifetimes import subobject_region
    pointer = PointerType(owner)
    this = Symbol("this", "value", coord, dtype=pointer, c_name=parser._fresh_projection_name("__pcc_cpp_aggregate_"))
    statements = [parser._decl(this.c_name, pointer, coord, address)]
    named, clauses.union_member = clauses.union_member, None
    for member in _initialized(owner, clauses.peek() is None) if named is None else (named,):
        if isinstance(member, BaseSlot):
            # The assignment of a whole base object can store in padding that holds members, which follow it.
            base = c_ast.UnaryOp("*", member.subobject_address(this, coord), coord)
            without, clause = clauses.skip_omitted(), clauses.peek()
            if not without and pending_node(getattr(clause, "node", None)) and (
                    unqualified(clause.dtype) is unqualified(member.dtype)):
                # An object made elsewhere is copied, since a base can share its padding (CWG2403).
                from pcc.frontends.cpp.constructors import constructor_call
                statements.append(constructor_call(
                    parser, member.dtype, [clauses.take()], member.subobject_address(this, coord), coord,
                    copy_initialization=True, object_type=member.dtype, temporaries=True))
            else:
                statements += class_member(parser, unqualified(member.dtype), base, clauses, without, coord)
        else:
            statements += _member(parser, member, this, clauses, coord)
        statements += [] if owner.is_union else subobject_region(parser, member, this)
    return statements


def _member(parser, member, this, clauses, coord):
    from pcc.frontends.cpp.anonymous_unions import default_variant, field as member_field
    from pcc.frontends.cpp.empty_values import element_conversion
    from pcc.frontends.cpp.initializers import _zero_initializer, initialize_element
    field = member_field(c_ast.ID(this.c_name, coord), "->", member, coord)
    without, dtype = clauses.skip_omitted(), unqualified(member.dtype)
    if without and getattr(member, "default_initializer_tokens", None) is not None:
        member = default_variant(member)
        return _default(parser, member, this, member_field(c_ast.ID(this.c_name, coord), "->", member, coord), coord)
    if is_class_type(dtype):
        return class_member(parser, dtype, field, clauses, without, coord)
    if array_type(dtype):
        from pcc.frontends.cpp.class_arrays import constructed as constructed_array, initialize_member
        if constructed_array(dtype):
            return initialize_member(parser, dtype, field, clauses, without, coord)
    if without and isinstance(dtype, ReferenceType):
        raise CppDiagnostic("cpp.reference-initializer-required", "a reference member needs an object to refer to", coord)
    if without:
        value = _zero_initializer(member.dtype, coord)
    else:
        value = initialize_element(member.dtype, clauses, parser.types, element_conversion(parser), parser.scope)
    if array_type(dtype):
        return copied_array(parser, field, dtype, value, coord)
    return [c_ast.Assignment("=", field, value, coord)]


def _default(parser, member, this, field, coord):
    """[dcl.init.aggr]/8: the default member initializer, whose temporaries end with it."""
    from pcc.frontends.cpp.class_temporaries import end_statement
    from pcc.frontends.cpp.default_member_initializers import arguments, value
    from pcc.frontends.cpp.member_initialization import initialize
    if array_type(member.dtype):
        from pcc.frontends.cpp.default_member_initializers import array_stores
        return array_stores(parser, member, this)
    if is_class_type(member.dtype):
        store = initialize(parser, member, this, arguments(parser, member, this))
    else:
        store = c_ast.Assignment("=", field, value(parser, member, this), coord)
    return [] if store is None else [end_statement(parser, store, coord)]


def class_member(parser, dtype, field, clauses, without, coord):
    from pcc.frontends.cpp.class_result_lifetimes import construct
    from pcc.frontends.cpp.class_result_prvalues import converted
    from pcc.frontends.cpp.class_values import converted_value, listed, same_class_value, trivially_copied
    from pcc.frontends.cpp.conversion_functions import argument
    from pcc.frontends.cpp.empty_values import empty_value
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.braced_lists import list_element
    from pcc.frontends.cpp import list_objects
    address = c_ast.UnaryOp("&", field, coord)
    clause = None if without else clauses.peek()
    if parser.list_owner is not None and not dtype.definition.aggregate:
        if list_element(dtype) is not None and isinstance(clause, ListInitializer) and clause.clauses:
            return list_objects.member(parser, dtype, field, clauses.take(), coord)
        with list_objects.owned(parser, by_declaration=False):
            return class_member(parser, dtype, field, clauses, without, coord)
    if without or isinstance(clause, ListInitializer):
        initializer = ListInitializer([], coord) if without else clauses.take()
        value = listed(parser, dtype, initializer, coord, copy_initialization=True)
    elif elides(clause, dtype, parser.types):
        # [dcl.init.aggr]/15: the clauses of a list without its own braces.
        if not dtype.definition.elements:
            raise CppDiagnostic("cpp.unsupported.aggregate-brace-elision",
                                "an empty class requires its own braces here", clause.node.coord)
        return _members(parser, dtype, address, clauses, coord)
    else:
        value = clauses.take()
    if pending_node(value.node) and unqualified(value.dtype) is dtype:
        return [construct(parser, value, dtype, Expression(address, PointerType(dtype)), coord)]
    if trivially_copied(dtype) or empty_value(dtype):
        node = same_class_value(parser, value, dtype)
        if node is None:
            node = converted_value(parser, value, dtype, coord)
        if node is not None:
            return [node] if empty_value(dtype) else [c_ast.Assignment("=", field, node, coord)]
    value, = argument(parser, dtype, [parser._decay_array(value)], coord, direct=False)
    if not pending_node(value.node) or unqualified(value.dtype) is not dtype:  # [dcl.init]/17.6.3
        value = converted(parser, dtype, [value], coord, copy_initialization=True)
    return [construct(parser, value, dtype, Expression(address, PointerType(dtype)), coord)]


def copied_array(parser, field, dtype, value, coord):
    """The member array gets the value of a C initializer."""
    local = parser._fresh_projection_name("__pcc_cpp_initial_")
    size = c_ast.UnaryOp("sizeof", c_ast.ID(local, coord), coord)
    copy = c_ast.FuncCall(c_ast.ID("__builtin_memcpy", coord), c_ast.ExprList([
        c_ast.UnaryOp("&", field, coord), c_ast.UnaryOp("&", c_ast.ID(local, coord), coord), size], coord), coord)
    return [c_ast.Compound([parser._decl(local, dtype, coord, value), copy], coord)]
