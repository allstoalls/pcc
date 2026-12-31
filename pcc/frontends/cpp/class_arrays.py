"""Arrays whose elements have a constructor or a destructor that does something.

N4659 [dcl.init]/7, [dcl.init.aggr], [except.ctor]/3, [expr.new], [expr.delete].
The elements are constructed in order at their addresses, and an exception
destroys those that are complete, the last one first. The temporaries of a
default argument end with the element ([class.temporary]/4); those of a list
end with the declaration. The destruction of a complete array belongs to its
owner, as for one object.

`new T[n]` keeps the number of elements before the first one if T has a
destructor to run (Itanium C++ ABI 2.7). Arm64 Darwin puts the element size
before that number.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.c.c_abi_layout import c_size_type_name
from pcc.frontends.cpp.arrays import element_type
from pcc.frontends.cpp.classes import is_class_type, trivial_special_members
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ConstType, PointerType, array_type, unqualified


def element_count(dtype):
    count = 1
    while array_type(dtype):
        count *= unqualified(dtype).bound
        dtype = unqualified(dtype).element
    return count


def constructed(dtype):
    """Whether C cannot initialize, copy or drop this array."""
    element = element_type(dtype)
    return array_type(dtype) and is_class_type(element) and not trivial_special_members(element)


def static_construction(dtype, coord):
    """Whether this static object or array has to be constructed, by a constant evaluation or by code."""
    from pcc.frontends.cpp.classes import require_complete
    element = element_type(dtype)
    if not is_class_type(element):
        return False
    require_complete(element, coord)
    return not trivial_special_members(element)


def construct(parser, symbol):
    """The declaration of the class object or array `symbol` and the statements that initialize it."""
    if not array_type(symbol.dtype):
        return parser._class_object(symbol)
    statements = initialize_local(parser, symbol, unqualified(symbol.dtype).bound is None)
    parser.lifetimes.register(parser, symbol)
    return statements


def constructed_elements(element):
    """Whether the elements of a `new` array need this module."""
    return is_class_type(element) and not trivial_special_members(element)


def zero_elements(pointer, count, size, coord):
    return c_ast.FuncCall(c_ast.ID("__builtin_memset", coord), c_ast.ExprList(
        [pointer, c_ast.Constant("int", "0", coord), c_ast.BinaryOp("*", count, size, coord)], coord), coord)


def cookie(parser, element, coord):
    """The bytes before the elements of a `new` array, and whether they have the element size.

    Itanium C++ ABI 2.7: the number of elements stands right before the first one. In the
    ARM form the element size and the number stand at the start of the storage.
    """
    from pcc.frontends.cpp.member_initialization import requires_destruction
    from pcc.frontends.cpp.size_queries import object_layout
    from pcc.frontends.cpp.class_allocation import takes_size
    if not requires_destruction(element) and not takes_size(parser, element):
        return 0, False
    target, alignment = parser.types.target_triple, object_layout(unqualified(element), parser.types, coord).alignment
    if "apple" in target and target.startswith(("arm64", "aarch64")):
        return max(16, alignment), True
    return max(8, alignment), False


def count_place(reserved, sized):
    """How many bytes before the elements their number stands."""
    return reserved - 8 if sized else 8


class Construction:
    """The construction of elements at `pointer`, the C name of a `T *`."""

    def __init__(self, parser, element, pointer, coord):
        self.parser, self.element, self.owner = parser, element, unqualified(element)
        self.pointer, self.coord = pointer, coord
        self.size_type = c_size_type_name(parser.types.target_triple)
        self.done = parser._fresh_projection_name("__pcc_cpp_elements_")
        self.statements = []

    def _done(self):
        return c_ast.ID(self.done, self.coord)

    def _number(self, value):
        return self.parser._sizeof_result(value, self.coord).node

    def _place(self, index):
        return c_ast.ArrayRef(c_ast.ID(self.pointer, self.coord), index, self.coord)

    def begin(self):
        from pcc.frontends.cpp.member_initialization import requires_destruction
        self.statements.append(self.parser._decl(self.done, self.size_type, self.coord, self._number(0)))
        self.region = None
        if requires_destruction(self.element):
            destroy = destroy_elements(self.parser, self.element, self.pointer, self._done(), self.coord)
            self.region = c_ast.UnwindRegion(destroy, True, self.coord)
            self.statements.append(self.region)

    def end(self):
        """The statements; from here on the owner of the array destroys it."""
        if self.region is not None:
            self.statements.append(c_ast.UnwindLeave(self.region, None, self.coord))
        return self.statements

    def _advance(self):
        return c_ast.UnaryOp("p++", self._done(), self.coord)

    def rest(self, end, kind):
        """Construct the elements up to the C value `end`, without a clause of a list."""
        from pcc.frontends.cpp.class_temporaries import FullExpression, end_statement
        parser, coord = self.parser, self.coord
        previous = parser.full_expression, parser.temporary_storage
        parser.full_expression, parser.temporary_storage = FullExpression(), []
        try:
            body = self._element(kind)
            body = [end_statement(parser, node, coord) for node in body]
            body = parser.temporary_storage + body
        finally:
            parser.full_expression, parser.temporary_storage = previous
        if not body:
            return
        self.statements.append(c_ast.While(c_ast.BinaryOp("<", self._done(), end, coord),
                                           c_ast.Compound([*body, self._advance()], coord), coord))

    def _element(self, kind):
        parser, coord, place = self.parser, self.coord, self._place(self._done())
        if not is_class_type(self.owner):
            zero = parser._literal("int", "0", "int", coord, 0)
            return [] if kind == "default" else [
                c_ast.Assignment("=", place, parser._convert(zero, self.owner, coord, force=True), coord)]
        definition = self.owner.definition
        if kind == "list":
            from pcc.frontends.cpp.aggregate_construction import class_member
            return class_member(parser, self.owner, place, None, True, coord)
        if definition.constructors.overloads:
            from pcc.frontends.cpp.constructors import constructor_call
            return [constructor_call(parser, self.owner, [], c_ast.UnaryOp("&", place, coord), coord,
                                     initialization_kind=kind, object_type=self.element, temporaries=True)]
        if kind == "default":
            if isinstance(self.element, ConstType) and not definition.const_default_constructible:
                raise CppDiagnostic("cpp.const-initializer", "const array elements require initialization", coord)
            return []
        size = c_ast.UnaryOp("sizeof", self._place(self._number(0)), coord)
        return [c_ast.FuncCall(c_ast.ID("__builtin_memset", coord), c_ast.ExprList(
            [c_ast.UnaryOp("&", place, coord), c_ast.Constant("int", "0", coord), size], coord), coord)]

    def clauses(self, clauses):
        """The first elements of a `new` array, each from one clause of its list."""
        from pcc.frontends.cpp.aggregate_construction import class_member
        from pcc.frontends.cpp.empty_values import element_conversion
        from pcc.frontends.cpp.initializers import InitializerClauses, ListInitializer, initialize_element
        for index, clause in enumerate(clauses):
            own, place = InitializerClauses(ListInitializer([clause], self.coord)), self._place(self._number(index))
            if is_class_type(self.owner):
                self.statements += class_member(self.parser, self.owner, place, own, False, self.coord)
            else:
                value = initialize_element(self.owner, own, self.parser.types, element_conversion(self.parser), self.parser.scope)
                self.statements.append(c_ast.Assignment("=", place, value, self.coord))
            self.statements.append(self._advance())

    def listed(self, dtype, clauses, start=0):
        """Construct the elements of the array type `dtype`, whose first one has the number `start`."""
        from pcc.frontends.cpp.aggregate_construction import class_member
        from pcc.frontends.cpp.initializers import InitializerClauses, ListInitializer
        inner, index = dtype.element, start
        for _ in range(dtype.bound):
            clause = clauses.peek()
            if clause is None:
                break
            if array_type(inner):
                if isinstance(clause, ListInitializer):
                    nested = InitializerClauses(clauses.take())
                    self.listed(inner, nested, index)
                    require_end(nested)
                else:
                    self.listed(inner, clauses, index)
                index += element_count(inner)
                continue
            self.statements += class_member(self.parser, self.owner, self._place(self._number(index)), clauses, False, self.coord)
            self.statements.append(self._advance())
            index += 1
        end = start + element_count(dtype)
        if index < end:
            self.rest(self._number(end), "list")


    def copied(self, end, source, const, move):
        """Construct each element from the one with the same number at the pointer `source`."""
        from pcc.frontends.cpp.constructors import constructor_call
        from pcc.frontends.cpp.parser import Expression
        from pcc.frontends.cpp.references import xvalue
        from pcc.frontends.cpp.types import qualify_const
        coord = self.coord
        node = c_ast.ArrayRef(c_ast.ID(source, coord), self._done(), coord)
        operand = Expression(node, qualify_const(self.owner) if const else self.owner, True, discarded_known=True)
        call = constructor_call(self.parser, self.owner, [xvalue(operand, coord) if move else operand],
                                c_ast.UnaryOp("&", self._place(self._done()), coord), coord, object_type=self.element,
                                temporaries=True)
        self.statements.append(c_ast.While(c_ast.BinaryOp("<", self._done(), end, coord),
                                           c_ast.Compound([call, self._advance()], coord), coord))


def require_end(clauses):
    if clauses.peek() is not None:
        raise CppDiagnostic("cpp.too-many-initializers", "too many array initializer clauses", clauses.coord)


def initialize(parser, dtype, array, kind, initializer, coord):
    """The statements that construct the array that the C lvalue `array` designates.

    `kind`: 'default' without an initializer, 'value' for `()`, or 'list'.
    """
    from pcc.frontends.cpp.initializers import InitializerClauses
    first, declaration = _first(parser, dtype, array, coord)
    construction = Construction(parser, element_type(dtype), first, coord)
    construction.begin()
    if kind == "list":
        clauses = InitializerClauses(initializer)
        construction.listed(unqualified(dtype), clauses)
        require_end(clauses)
    else:
        construction.rest(construction._number(element_count(dtype)), kind)
    return [declaration, *construction.end()]


def _first(parser, dtype, array, coord):
    """The name of a pointer to the first element, and its declaration."""
    pointer_type = PointerType(unqualified(element_type(dtype)))
    pointer = parser._fresh_projection_name("__pcc_cpp_first_")
    address = c_ast.Cast(c_ast.Typename(None, [], parser._scalar_type(None, pointer_type, coord), coord),
                         c_ast.UnaryOp("&", array, coord), coord)
    return pointer, parser._decl(pointer, pointer_type, coord, address)


def initialize_member(parser, dtype, field, clauses, without, coord):
    """The array member of an aggregate, from the next clauses of its list."""
    from pcc.frontends.cpp.initializers import ListInitializer
    if without:
        return initialize(parser, dtype, field, "list", ListInitializer([], coord), coord)
    if isinstance(clauses.peek(), ListInitializer):
        return initialize(parser, dtype, field, "list", clauses.take(), coord)
    first, declaration = _first(parser, dtype, field, coord)
    construction = Construction(parser, element_type(dtype), first, coord)
    construction.begin()
    construction.listed(unqualified(dtype), clauses)  # [dcl.init.aggr]/15: without its own braces.
    return [declaration, *construction.end()]


def member(parser, symbol, this, initializers):
    """The array member of `*this` in a constructor."""
    from pcc.frontends.cpp.anonymous_unions import field
    from pcc.frontends.cpp.class_temporaries import end_statement
    from pcc.frontends.cpp.default_member_initializers import array_list
    from pcc.frontends.cpp.mem_initializers import ArrayList
    coord, given, kind, initializer = symbol.coord, initializers.get(symbol), "default", None
    if isinstance(given, ArrayList):
        kind, initializer = "list", given.initializer
    elif symbol in initializers:
        kind = "value"
    elif getattr(symbol, "default_initializer_tokens", None) is not None:
        kind, initializer = "list", array_list(parser, symbol, this)
    place = field(c_ast.ID(this.c_name, coord), "->", symbol, coord)
    statements = initialize(parser, symbol.dtype, place, kind, initializer, coord)
    # The marks of the elements must not reach the other members.
    return [end_statement(parser, c_ast.Compound(statements, coord), coord)]


def copy(parser, dtype, target, source, coord, *, const, move):
    """[class.copy.ctor]/14: the array member of an implicit copy or move constructor."""
    first, declaration = _first(parser, dtype, target, coord)
    other, other_declaration = _first(parser, dtype, source, coord)
    construction = Construction(parser, element_type(dtype), first, coord)
    construction.begin()
    construction.copied(construction._number(element_count(dtype)), other, const, move)
    return [declaration, other_declaration, *construction.end()]


def initialize_local(parser, symbol, deducing):
    """The statements of `T a[n]`, `T a[n]{...}` or `T a[] = {...}` after the declarator."""
    from pcc.frontends.cpp.arrays import deduce_list_bound, require_complete_array
    from pcc.frontends.cpp.class_temporaries import end_statement
    from pcc.frontends.cpp.initializers import parse_initializer_list
    from pcc.frontends.cpp.list_objects import owned
    coord, initializer = symbol.coord, None
    equals = parser._accept("=")
    if parser._peek().value == "{":
        initializer = parse_initializer_list(parser)
        if deducing:
            symbol.dtype = deduce_list_bound(symbol.dtype, initializer, parser.types)
    elif equals is not None or parser._peek().value == "(":
        raise CppDiagnostic("cpp.invalid-array-initializer", "C++17 arrays require braced or string initialization",
                            parser._peek().coord)
    require_complete_array(symbol.dtype, coord)
    parser._end_init_declarator()
    with owned(parser):
        statements = initialize(parser, symbol.dtype, c_ast.ID(symbol.c_name, coord),
                                "default" if initializer is None else "list", initializer, coord)
    symbol.initialization_complete = True
    symbol.jump_entry = "class-default" if initializer is None else "initialized"
    return [parser._decl(symbol.c_name, symbol.dtype, coord),
            end_statement(parser, c_ast.Compound(statements, coord), coord)]


def destroy_elements(parser, element, pointer, count, coord):
    """Destroy the first `count` elements at `pointer`, the last one first."""
    from pcc.frontends.cpp.destructors import request_body
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    from pcc.frontends.cpp.virtual_tables import complete_arguments
    destructor = unqualified(element).definition.destructor
    if destructor is None:
        raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                            "implicit member destruction requires special-member synthesis", coord)
    request_body(parser, destructor, coord)
    declare_nonthrowing(parser, destructor)
    left = parser._fresh_projection_name("__pcc_cpp_left_")
    place = c_ast.BinaryOp("+", c_ast.ID(pointer, coord), c_ast.ID(left, coord), coord)
    call = c_ast.FuncCall(c_ast.ID(destructor.c_name, coord), c_ast.ExprList(
        [place, *complete_arguments(element, coord)], coord), coord)
    return c_ast.Compound([
        parser._decl(left, c_size_type_name(parser.types.target_triple), coord, count),
        c_ast.While(c_ast.UnaryOp("p--", c_ast.ID(left, coord), coord), c_ast.Compound([call], coord), coord)], coord)
