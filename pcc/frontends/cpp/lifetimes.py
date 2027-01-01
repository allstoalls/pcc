"""Destruction of automatic objects, on a normal exit and by an exception.

N4659 [stmt.jump]/2, [stmt.return]/3, [class.dtor], [except.ctor]. The normal
exits call the destructors in place. For an exception the declaration of each
object is followed by a mark (pcc.frontends.c.codegen.c_unwind): from there on
an exception runs the same destructor.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import array_type, unqualified


class Cleanup:
    """What the end of a scope does for one object, or for a caught exception."""

    def __init__(self, symbol, node, region):
        self.symbol = symbol
        self.node = node  # Builds the statement for a coordinate.
        self.region = region
        # The caller destroys the object, unless a jump goes back before its declaration.
        self.returned = getattr(symbol, "result_object", False)


class AutomaticLifetimes:
    def __init__(self):
        self.frames = []
        self.controls = []
        # The try blocks and handlers around the current statement.
        self.protected = []
        # The marks of declared objects that no statement list contains yet.
        self.marks = []

    def enter(self):
        self.frames.append([])

    def leave(self):
        self.frames.pop()

    def push_control(self, kind):
        self.controls.append((kind, len(self.frames)))

    def pop_control(self):
        self.controls.pop()

    def take_marks(self):
        marks, self.marks = self.marks, []
        return marks

    def register(self, parser, symbol, initializer=None, *, aggregate_initialization=False):
        """The declaration of `symbol` has just constructed it."""
        destructor = selected_destructor(parser, symbol, initializer, aggregate_initialization)
        if destructor is None or getattr(destructor, "destructor_trivial", False):
            return

        def destroy(coord):
            return destruction(parser, symbol, destructor, coord)
        region = c_ast.UnwindRegion(destroy(symbol.coord), True, symbol.coord)
        self.marks.append(region)
        symbol.jump_entry = "initialized"
        self.frames[-1].append(Cleanup(symbol, destroy, region))

    def register_call(self, name, coord):
        """The end of the scope calls this runtime function; returns the mark."""
        def end(at):
            return c_ast.FuncCall(c_ast.ID(name, at), c_ast.ExprList([], at), at)
        region = c_ast.UnwindRegion(end(coord), True, coord)
        self.frames[-1].append(Cleanup(None, end, region))
        return region

    def register_members(self, parser, this, selected, coord):
        """The members and the base that the destructor of `this` destroys; returns their marks."""
        # An enclosing frame outlives the body block and every loop/switch
        # boundary. Return consumes it; break/continue must not consume it.
        regions = []
        for member, destructor in selected:
            region = c_ast.UnwindRegion(destruction(parser, member, destructor, coord, this), True, coord)
            self.frames[-1].append(Cleanup(member, _member_destruction(parser, member, destructor, this), region))
            regions.append(region)
        return regions

    def cleanup(self, boundary, coord):
        return self.leave_objects([entry for frame in self.frames[boundary:] for entry in frame if not entry.returned], coord)

    @staticmethod
    def leave_objects(entries, coord):
        """The statements that destroy these objects, the last one first."""
        return [c_ast.UnwindLeave(entry.region, entry.node(coord), coord) for entry in reversed(entries)]

    def current_cleanup(self, coord):
        return self.cleanup(len(self.frames) - 1, coord)

    def jump(self, kind, node, coord):
        for control, boundary in reversed(self.controls):
            if kind == "break" or control == "loop":
                calls = self.cleanup(boundary, coord)
                return c_ast.Compound(calls + [node], coord) if calls else node
        raise AssertionError("validated jump has no structured control owner")

    def return_statement(self, parser, expression, coord):
        from pcc.frontends.cpp.class_temporaries import end_discarded, end_value
        calls = self.cleanup(0, coord)
        result_type = unqualified(parser.return_type)
        if expression is not None:
            expression = (end_discarded(parser, expression, coord) if result_type == "void"
                          else end_value(parser, expression, result_type, coord))
        if not calls:
            return c_ast.Return(expression, coord)
        if result_type == "void":
            before = [] if expression is None else [expression]
            return c_ast.Compound(before + calls + [c_ast.Return(None, coord)], coord)
        name = parser._fresh_projection_name("__pcc_cpp_return_")
        value = parser._decl(name, result_type, coord, expression)
        return c_ast.Compound([value] + calls + [c_ast.Return(c_ast.ID(name, coord), coord)], coord)


def selected_destructor(parser, symbol, initializer=None, aggregate_initialization=False):
    """The usable destructor of a complete object, or None if it needs none."""
    from pcc.frontends.cpp.destructors import check_usable, member_destructors, request_body
    owner = unqualified(symbol.dtype)
    while array_type(owner):
        owner = unqualified(owner.element)
    if not is_class_type(owner):
        return None
    # A real aggregate list potentially invokes its elements' D1s from
    # the caller (CWG2227), not from a nonexistent enclosing constructor.
    # Declared C1, DMI and implicit-default paths retain their own owner.
    member_scope = parser.scope if aggregate_initialization else owner.definition.scope
    selected = member_destructors(owner.definition, member_scope)
    destructor = owner.definition.destructor
    if destructor is None:
        if selected:
            raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                                "implicit enclosing destruction requires special-member synthesis", symbol.coord)
        return None
    if selected and initializer is not None and _calls(initializer):
        raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                            "aggregate initializer calls require partial member exception cleanup", symbol.coord)
    check_usable(parser.scope, destructor, symbol.coord)
    request_body(parser, destructor, symbol.coord)
    return destructor


def _calls(root):
    pending = [root]
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.FuncCall):
            return True
        pending.extend([child for _name, child in node.children()])
    return False


def destruction(parser, symbol, destructor, coord, this=None):
    """The destructor call for an object, or for a member or a base of `*this`."""
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    declare_nonthrowing(parser, destructor)
    from pcc.frontends.cpp.virtual_tables import complete_arguments, if_complete
    if this is not None and hasattr(symbol, "subobject_address"):  # A base subobject.
        call = c_ast.FuncCall(c_ast.ID(destructor.c_name, coord), c_ast.ExprList(
            [symbol.subobject_address(this, coord), *symbol.arguments(coord)], coord), coord)
        return if_complete(symbol.definition.dtype, [call], coord) if symbol.virtual else call
    else:
        from pcc.frontends.cpp.anonymous_unions import field
        node = (c_ast.ID(symbol.c_name, coord) if this is None
                else field(c_ast.ID(this.c_name, coord), "->", symbol, coord))
        if array_type(symbol.dtype):
            return _destroy_array(symbol, destructor, node, coord)
        address = c_ast.UnaryOp("&", node, coord)
    return c_ast.FuncCall(c_ast.ID(destructor.c_name, coord), c_ast.ExprList(
        [address, *complete_arguments(destructor.class_owner, coord)], coord), coord)


def _member_destruction(parser, member, destructor, this):
    return lambda coord: destruction(parser, member, destructor, coord, this)


def _destroy_array(symbol, destructor, array, coord):
    """[class.dtor]: the elements in the reverse order of their construction."""
    from pcc.frontends.cpp.virtual_tables import complete_arguments
    count, first = 1, array
    dtype = symbol.dtype
    while array_type(dtype):
        count *= dtype.bound
        first = c_ast.ArrayRef(first, c_ast.Constant("int", "0", coord), coord)
        dtype = unqualified(dtype.element)
    name = symbol.c_name + "_left"
    place = c_ast.BinaryOp("+", c_ast.UnaryOp("&", first, coord), c_ast.ID(name, coord), coord)
    call = c_ast.FuncCall(c_ast.ID(destructor.c_name, coord), c_ast.ExprList(
        [place, *complete_arguments(dtype, coord)], coord), coord)
    left = c_ast.TypeDecl(name, [], c_ast.IdentifierType(["unsigned", "long"], coord), coord)
    return c_ast.Compound([
        c_ast.Decl(name, [], [], [], left, c_ast.Constant("int", str(count), coord), None, coord),
        c_ast.While(c_ast.UnaryOp("p--", c_ast.ID(name, coord), coord), c_ast.Compound([call], coord), coord),
    ], coord)


def subobject_region(parser, member, this):
    """[except.ctor]/3: the mark after a constructor has initialized this member or base."""
    from pcc.frontends.cpp.destructors import request_body
    from pcc.frontends.cpp.member_initialization import requires_destruction
    if not requires_destruction(member.dtype):
        return []
    owner = unqualified(member.dtype)
    while array_type(owner):
        owner = unqualified(owner.element)
    destructor = owner.definition.destructor
    if destructor is None:
        raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                            "implicit member destruction requires special-member synthesis", member.coord)
    request_body(parser, destructor, member.coord)
    return [c_ast.UnwindRegion(destruction(parser, member, destructor, member.coord, this), True, member.coord)]
