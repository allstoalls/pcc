"""Special members that a class does not define, where they call other functions.

N4659 [class.ctor]/4-7, [class.copy.ctor]/6-14, [class.copy.assign]/2-12. An
implicit or defaulted copy, move or default constructor and an implicit
assignment apply the same operation to the base and to each member. If none of
these has such a function, the operation is trivial or a C structure copy and
no function exists: `copy_candidates` and `assignment_candidates` return None.

Otherwise the class gets a function of its own. A copy or a move is declared
when something first names it, outside the overload set that the class
declares. The default constructor is declared when the class is complete
(default_constructors.py), and only its body is made here. A function that would
use a deleted or inaccessible member is deleted; a deleted move is no candidate
at all ([class.copy.ctor]/10). Bodies are made by the shared worklist, for
members that evaluated code uses.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import defaulted_copies as names
from pcc.frontends.cpp.arrays import element_type
from pcc.frontends.cpp.classes import element_class, is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.reference_members import rvalue_reference
from pcc.frontends.cpp.retained_class_templates import DeferredMember, enter, leave
from pcc.frontends.cpp.sema import Scope, Symbol, resolve_overload
from pcc.frontends.cpp.variant_members import copy_deleted
from pcc.frontends.cpp.types import (
    ConstType, PointerType, ReferenceType, RvalueReferenceType, array_type, qualify_const, unqualified,
    volatile_qualified,
)

# What makes the function that would do it deleted, not the program ill-formed.
_DELETING = (
    "cpp.no-viable-overload", "cpp.ambiguous-overload", "cpp.use-of-deleted-function", "cpp.deleted-function",
    "cpp.member-access", "cpp.invalid-destructor", "cpp.deleted-default-constructor", "cpp.const-assignment",
)


def _parts(definition, assignment=False):
    """The bases and the members, in the order of initialization. An assignment leaves indirect bases out."""
    from pcc.frontends.cpp.inheritance import base_slots
    direct = [specifier.dtype for specifier in definition.bases]
    return [slot for slot in base_slots(definition)
            if not assignment or any([slot.dtype is base for base in direct])] + list(definition.members)


def _declared(definition):
    """The copy and move members that the user declares, as names of defaulted_copies."""
    from pcc.frontends.cpp.constructors import is_copy_constructor
    owner = definition.dtype
    found = set(definition.defaulted_copies)
    for constructor in definition.constructors.overloads:
        if is_copy_constructor(constructor, owner):
            found.add(names.MOVE_CONSTRUCTOR if constructor.parameters[0].rvalue else names.COPY_CONSTRUCTOR)
    group = definition.scope.names.get("operator=")
    for method in group.overloads if group is not None else ():
        if method.template_parameters or len(method.parameters) != 1:
            continue
        operand = method.parameters[0]
        if unqualified(operand) is owner:
            found.add(names.COPY_ASSIGNMENT)
        elif isinstance(operand, ReferenceType) and unqualified(operand.referent) is owner:
            found.add(names.MOVE_ASSIGNMENT if operand.rvalue else names.COPY_ASSIGNMENT)
    return found


def _declares_destructor(definition):
    destructor = definition.destructor
    return destructor is not None and not getattr(destructor, "destructor_implicit", False)


def copies_memory(definition, assignment):
    """Whether the implicit copy or assignment of this class is a C structure copy."""
    return (not _copy_deleted(definition, assignment) and not copy_deleted(definition, assignment)
            and not names.restricted(definition, assignment) and _copies_memory(definition, assignment))


def trivially_copies(definition, assignment):
    """[class.copy.ctor]/11, [class.copy.assign]/9: whether the copy or assignment of this class is trivial.

    Other `operator=` functions do not change that, but overload resolution has to choose the copy.
    """
    kind = "assignment" if assignment else "constructor"
    return (not _copy_deleted(definition, assignment) and not copy_deleted(definition, assignment)
            and not definition.dynamic
            and not any(name.endswith(kind) for name in _declared(definition) - set(definition.defaulted_copies))
            and _parts_copy(definition, assignment))


def _copies_memory(definition, assignment):
    if definition.dynamic:
        return False
    if (definition.scope.names.get("operator=") is not None if assignment
            else any(name.endswith("constructor") for name in _declared(definition) - set(definition.defaulted_copies))):
        return False
    return _parts_copy(definition, assignment)


def _parts_copy(definition, assignment):
    copies = trivially_copies if definition.dtype.is_union else copies_memory
    for part in _parts(definition, assignment):
        owner = element_class(part.dtype)
        if owner is not None and (not copies(owner.definition, assignment)
                                  or names.restricted(owner.definition, assignment)):
            return False
        if _const_part(part.dtype) if assignment else rvalue_reference(part.dtype):
            return False
    return True


def _trivial_function(definition, assignment):
    """Whether a copy or move that this class does not define is trivial although it is not a structure copy here."""
    kind = "assignment" if assignment else "constructor"
    if definition.dynamic or any([name.endswith(kind)
                                  for name in _declared(definition) - set(definition.defaulted_copies)]):
        return False
    owners = [element_class(part.dtype) for part in _parts(definition, assignment)]
    return all([owner is None or _trivial_function(owner.definition, assignment) for owner in owners])


class PassingFunctions:
    """The trivial functions that initialize an object of a class from another one in a call."""

    def __init__(self, copy, move, deleted):
        self.copy = copy
        self.usable = copy or move  # Whether a copy or move constructor is not deleted.
        # Overload resolution ignores a defaulted move that is deleted ([over.match.funcs]/8).
        self.from_rvalue = not deleted and (move or copy)


def passing_functions(definition, base=False):
    """The PassingFunctions of a class, or None if one of them or the destructor is not trivial."""
    from pcc.frontends.cpp.constructors import is_copy_constructor
    from pcc.frontends.cpp.member_initialization import requires_destruction
    owner = definition.dtype
    if definition.dynamic or (requires_destruction(owner) if base else definition.calls_destructor()) or (
            getattr(owner, "template_origin", None) is not None and getattr(owner, "instantiation", None) is None):
        return None
    deleted = set()
    for constructor in definition.constructors.overloads:
        if is_copy_constructor(constructor, owner):
            if not getattr(constructor, "constructor_deleted", False):
                return None
            deleted.add(names.MOVE_CONSTRUCTOR if constructor.parameters[0].rvalue else names.COPY_CONSTRUCTOR)
    copy = names.COPY_CONSTRUCTOR not in deleted and not _copy_deleted(definition, False)
    move = names.MOVE_CONSTRUCTOR not in deleted and _moves(definition, names.MOVE_CONSTRUCTOR)
    for part in (*definition.bases, *definition.members):
        inherited = part in definition.bases
        element = element_class(part.dtype)
        if element is None:
            copy = copy and not rvalue_reference(part.dtype)
            continue
        found = passing_functions(element.definition, inherited)
        if found is None:
            return None
        copied = found.copy and names.accessible(definition, element, names.COPY_CONSTRUCTOR, inherited)
        moved = copied if _const_part(part.dtype) else found.from_rvalue and names.accessible(
            definition, element, names.MOVE_CONSTRUCTOR, inherited)
        copy, move = copy and copied, move and moved
    return PassingFunctions(copy, move, names.MOVE_CONSTRUCTOR in deleted)


def _const_part(dtype):
    """[class.copy.assign]/7: such a member deletes the assignment."""
    while array_type(dtype):
        dtype = dtype.element
    return isinstance(dtype, (ConstType, ReferenceType))


def _copy_deleted(definition, assignment):
    """[class.copy.ctor]/6, [class.copy.assign]/4: a declared move deletes the implicit copies."""
    declared = _declared(definition)
    copy = names.COPY_ASSIGNMENT if assignment else names.COPY_CONSTRUCTOR
    return copy not in declared and (names.MOVE_CONSTRUCTOR in declared or names.MOVE_ASSIGNMENT in declared)


def _implicit(parser, definition, assignment):
    """The functions that the class has and does not define, or None for a structure copy."""
    if copies_memory(definition, assignment):
        return None
    declared = _declared(definition)
    user = declared - set(definition.defaulted_copies)
    variant = copy_deleted(definition, assignment)
    copy, move = ((names.COPY_ASSIGNMENT, names.MOVE_ASSIGNMENT) if assignment
                  else (names.COPY_CONSTRUCTOR, names.MOVE_CONSTRUCTOR))
    make = _assignment if assignment else _constructor
    found = []
    if copy not in user:
        found.append(make(parser, definition, False, variant or _copy_deleted(definition, assignment)))
    if move not in user and _moves(definition, move):
        moving = make(parser, definition, True, variant)
        if moving is not None:
            found.append(moving)
    return found


def _candidates(parser, definition, assignment):
    if assignment not in definition.implicit_copies:
        definition.implicit_copies[assignment] = _implicit(parser, definition, assignment)
    return definition.implicit_copies[assignment]


def copy_candidates(parser, dtype):
    """The constructors that can take an object of the class itself, or None.

    None stands for an implicit copy or move that is a C structure copy.
    """
    definition = unqualified(dtype).definition
    implicit = _candidates(parser, definition, False)
    return None if implicit is None else _merged(definition.constructors, implicit)


def assignment_candidates(parser, dtype):
    """The `operator=` functions of the class, or None where assignment is a C structure copy."""
    owner = unqualified(dtype)
    implicit = _candidates(parser, owner.definition, True)
    if implicit is None:
        return None
    group = owner.definition.scope.names.get("operator=")
    if group is None:
        group = Symbol("operator=", "function", owner.coord)
        group.class_owner, group.access = owner, "public"
    return _merged(group, implicit)


def structure_copies(owner):
    """Candidates for an implicit copy and move assignment that are C structure copies."""
    operands = [ReferenceType(ConstType(owner))]
    if _moves(owner.definition, names.MOVE_ASSIGNMENT):
        operands.append(RvalueReferenceType(owner))
    found = []
    for operand in operands:
        symbol = Symbol("operator=", "function", owner.coord, dtype=ReferenceType(owner), parameters=(operand,))
        symbol.class_owner, symbol.access, symbol.c_name = owner, "public", None
        symbol.method_static = symbol.method_const = False
        symbol.copy_trivial = True
        found.append(symbol)
    return found


def _merged(group, implicit):
    if not implicit:
        return group
    merged = Symbol(group.name, "function", group.coord)
    merged.class_owner, merged.access = getattr(group, "class_owner", None), "public"
    merged.overloads = list(group.overloads) + implicit
    return merged


def _operand(dtype, move, const):
    if move:
        return RvalueReferenceType(dtype)
    return ReferenceType(ConstType(dtype) if const else dtype)


def _selected(parser, definition, part, owner, group, move, const, *, receiver=False):
    """The function of `owner` that copies this part, usable where `definition` is a member's class."""
    from pcc.frontends.cpp.inheritance import BaseSlot, require_member_access
    from pcc.frontends.cpp.member_template_calls import selected_member
    from pcc.frontends.cpp.parser import Expression
    coord = definition.dtype.coord
    element = element_type(part.dtype)
    source = element if not const or getattr(part, "mutable", False) else qualify_const(element)
    if receiver:
        selected = selected_member(parser, group, Expression(None, PointerType(element)),
                                   [Expression(None, source, not move)], coord)
    else:
        selected = resolve_overload(group, [source], parser.types, coord, [False], [not move])
    if getattr(selected, "deleted", False) or getattr(selected, "constructor_deleted", False):
        raise CppDiagnostic("cpp.deleted-function", "a member cannot be copied", coord)
    if isinstance(part, BaseSlot):
        require_member_access(definition.scope, selected, owner, definition.dtype, coord)
    else:
        definition.scope.check_member_access(selected, coord)
    return selected


def _plan(parser, definition, move, const, assignment):
    """The functions that the parts select. Raises one of _DELETING if it would be deleted."""
    from pcc.frontends.cpp.default_destructors import require_implicit_usable
    selected = []
    if not assignment:
        require_implicit_usable(definition, definition.dtype.coord, constructing=True)
    for part in _parts(definition, assignment):
        owner = element_class(part.dtype)
        if assignment and _const_part(part.dtype):
            raise CppDiagnostic("cpp.const-assignment", "a const or reference member cannot be assigned", definition.dtype.coord)
        if not (assignment or move) and rvalue_reference(part.dtype):
            raise CppDiagnostic("cpp.deleted-function", "a member of rvalue reference type cannot be copied",
                                definition.dtype.coord)
        if owner is None:
            continue
        group = assignment_candidates(parser, owner) if assignment else copy_candidates(parser, owner)
        if group is not None:
            selected.append(_selected(parser, definition, part, owner, group, move, const, receiver=assignment))
    return selected


def _planned(parser, definition, move, assignment):
    """(whether the operand is const, the functions), or None for a deleted function."""
    for const in (True, False):
        try:
            return const, _plan(parser, definition, move, const and not move, assignment)
        except CppDiagnostic as error:
            if error.code not in _DELETING:
                raise
        if move:
            break
    return None


def _constructor(parser, definition, move, deleted):
    """Declare the copy or move constructor; None for a deleted move."""
    from pcc.frontends.cpp.constructors import _complete_name, _declaration
    from pcc.frontends.cpp.parser import CppToken
    owner, coord = definition.dtype, definition.dtype.coord
    plan = None if deleted else _planned(parser, definition, move, False)
    if plan is None and move:
        return None
    parameter = _operand(owner, move, plan is None or plan[0])
    symbol = Symbol(owner.name, "function", coord, dtype="void", parameters=(parameter,))
    symbol.constructor = symbol.constructor_implicit = True
    symbol.constructor_explicit = symbol.constructor_user_provided = symbol.constructor_trivial = False
    symbol.constructor_defaulted = symbol.constructor_defaulted_on_first_declaration = True
    symbol.constructor_deleted = plan is None
    symbol.c_name = _complete_name(owner, symbol.parameters)
    _own(parser, definition, symbol, plan, names.MOVE_CONSTRUCTOR if move else names.COPY_CONSTRUCTOR)
    if plan is not None:
        other = Symbol("other", "value", coord, c_name=parser._local_projection_name("other"), dtype=parameter)
        declaration, this = _declaration(parser, symbol, [(CppToken("ID", "other", coord), parameter)], [other], True)
        CopyMember(parser, definition, symbol, declaration, this, other, move)
    return symbol


def _assignment(parser, definition, move, deleted):
    """Declare the copy or move assignment operator; None for a deleted move."""
    from pcc.frontends.cpp.members import mangle_member
    owner, coord = definition.dtype, definition.dtype.coord
    plan = None if deleted else _planned(parser, definition, move, True)
    if plan is None and move:
        return None
    parameter, result = _operand(owner, move, plan is None or plan[0]), ReferenceType(owner)
    symbol = Symbol("operator=", "function", coord, dtype=result, parameters=(parameter,))
    symbol.c_name = mangle_member(owner, symbol.name, symbol.parameters)
    symbol.assignment_defaulted = True
    _own(parser, definition, symbol, plan, names.MOVE_ASSIGNMENT if move else names.COPY_ASSIGNMENT)
    if plan is not None:
        this = Symbol("this", "value", coord, dtype=PointerType(owner), c_name=parser._local_projection_name("this"))
        other = Symbol("other", "value", coord, c_name=parser._local_projection_name("other"), dtype=parameter)
        declaration = parser._decl(symbol.c_name, result, coord)
        declaration.type = c_ast.FuncDecl(c_ast.ParamList([
            parser._decl(this.c_name, this.dtype, coord), parser._decl(other.c_name, parameter, coord),
        ], coord), declaration.type, coord)
        if symbol.internal_linkage:
            declaration.storage = ["static"]
        CopyMember(parser, definition, symbol, declaration, this, other, move)
    return symbol


def _own(parser, definition, symbol, plan, name):
    """The identity of an implicit member: inline, defined, and public unless its declaration is not.

    [except.spec]/7: it can throw what the functions it calls can, unless the
    defaulted declaration says that it does not.
    """
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    from pcc.frontends.cpp.inline_methods import own_definition
    symbol.class_owner, symbol.owner = definition.dtype, definition.scope
    symbol.access = definition.defaulted_copy_access.get(name, "public")
    symbol.method_static = symbol.method_const = False
    symbol.internal_linkage = definition.dtype.internal_linkage
    symbol.defined, symbol.deleted = True, plan is None
    symbol.copy_trivial = plan is not None and _trivial_function(definition, name.endswith("assignment"))
    symbol.nonthrowing = plan is not None and (
        name in definition.nonthrowing_copies or all(selected.nonthrowing for selected in plan[1]))
    declare_nonthrowing(parser, symbol)
    own_definition(symbol)


def define_defaulted(parser, definition, symbol, declaration, this, parameter):
    """The definition of a copy or move that is defaulted after its class ([dcl.fct.def.default]/5)."""
    for punctuator in "{}":
        parser._expect(punctuator)
    coord, assignment = symbol.coord, not getattr(symbol, "constructor", False)
    symbol.assignment_defaulted = assignment
    _plan(parser, definition, parameter.rvalue, isinstance(parameter.referent, ConstType), assignment)
    member = CopyMember.__new__(CopyMember)
    member.definition, member.symbol, member.this, member.move, member.coord = (
        definition, symbol, this, parameter.rvalue, coord)
    member.other = Symbol("other", "value", coord, c_name=declaration.type.args.params[1].name, dtype=parameter)
    make = member._assign if assignment else member._construct
    return c_ast.FuncDef(declaration, None, in_class(parser, definition, symbol, lambda: make(parser)), coord)


class CopyMember(DeferredMember):
    """The body of an implicit copy or move, made when something uses it."""

    def __init__(self, parser, definition, symbol, declaration, this, other, move):
        self.definition, self.symbol, self.declaration = definition, symbol, declaration
        self.this, self.other, self.move = this, other, move
        self.coord = symbol.coord
        self.definition_linkage = "external_odr"
        self.function = None
        symbol.class_template_instance = self
        parser.function_projection_names.add(symbol.c_name)
        parser.class_template_declarations.append(declaration)

    def request(self, parser, coord):
        parser.instance_registry.request((self.symbol, ()), self.symbol, self)

    def bind(self, parser):
        from pcc.frontends.cpp.inline_constructors import project_definition

        def body():
            if getattr(self.symbol, "constructor", False):
                return self._construct(parser)
            return self._assign(parser)
        self.function = c_ast.FuncDef(self.declaration, None, in_class(parser, self.definition, self.symbol, body),
                                      self.coord)
        return project_definition(parser, self)

    def _source(self, parser, part):
        """The part of the operand, as an lvalue or an xvalue."""
        from pcc.frontends.cpp.anonymous_unions import field
        from pcc.frontends.cpp.inheritance import BaseSlot, slot_subobject
        from pcc.frontends.cpp.parser import Expression
        from pcc.frontends.cpp.references import xvalue
        operand = Expression(c_ast.UnaryOp("*", c_ast.ID(self.other.c_name, self.coord), self.coord),
                             self.other.dtype.referent, True, discarded_known=True)
        if isinstance(part, BaseSlot):
            result = slot_subobject(parser, operand, part, self.coord)
        else:
            const = isinstance(operand.dtype, ConstType) and not part.mutable
            result = Expression(field(operand.node, ".", part, self.coord),
                                qualify_const(part.dtype) if const else part.dtype, True, discarded_known=True)
        return xvalue(result, self.coord) if self.move and is_class_type(result.dtype) else result

    def _construct(self, parser):
        from pcc.frontends.cpp.constructors import lower_member_initializers
        from pcc.frontends.cpp.inheritance import BaseSlot
        from pcc.frontends.cpp.member_initialization import MemberArguments
        from pcc.frontends.cpp.reference_members import reference
        initializers = {}
        for part in _parts(self.definition):
            source = self._source(parser, part)
            if array_type(part.dtype) or getattr(part, "unnamed_object", False) or reference(part.dtype):
                initializers[part] = CopiedStorage(source.node, isinstance(self.other.dtype.referent, ConstType)
                                                   and not getattr(part, "mutable", False), self.move)
            elif is_class_type(part.dtype):
                key = part.key if isinstance(part, BaseSlot) else part
                initializers[key] = MemberArguments([source])
            else:
                initializers[part] = source
        return c_ast.Compound(lower_member_initializers(parser, self.definition, self.this, initializers), self.coord)

    def _assign(self, parser):
        from pcc.frontends.cpp.anonymous_unions import field
        from pcc.frontends.cpp.base_layout import overlaps, store
        from pcc.frontends.cpp.inheritance import BaseSlot, slot_subobject
        from pcc.frontends.cpp.parser import Expression
        coord, statements = self.coord, []
        for part in _parts(self.definition, True):
            source = self._source(parser, part)
            if isinstance(part, BaseSlot):
                if part.empty and assignment_candidates(parser, part.dtype) is None:
                    continue  # It can share its byte with a member.
                assigned = c_ast.UnaryOp("*", c_ast.ID(self.this.c_name, coord), coord)
                target = slot_subobject(parser, Expression(assigned, self.definition.dtype, True, discarded_known=True),
                                        part, coord).node
            else:
                target = field(c_ast.ID(self.this.c_name, coord), "->", part, coord)
            if array_type(part.dtype):
                statements.append(copy_array(parser, unqualified(part.dtype), target, source.node, coord,
                                             lambda to, of: self._assign_element(parser, part, source, to, of)))
            elif is_class_type(part.dtype) and assignment_candidates(parser, part.dtype) is not None:
                receiver = Expression(target, part.dtype, True, discarded_known=True)
                if isinstance(part, BaseSlot):  # [class.protected], [class.copy.assign]/12.1
                    receiver.object_class, receiver.exact_object = self.definition.dtype, True
                statements.append(_assigned(parser, receiver,
                                         source, coord))
            elif is_class_type(part.dtype) and overlaps(part.dtype, parser.types, coord):
                statements.append(store(parser, part.dtype, target, source.node, coord))
            else:
                statements.append(c_ast.Assignment("=", target, source.node, coord))
        statements.append(c_ast.Return(c_ast.ID(self.this.c_name, coord), coord))
        return c_ast.Compound(statements, coord)


    def _assign_element(self, parser, part, source, target, value):
        """[class.copy.assign]/12: one element of an array member."""
        from pcc.frontends.cpp.parser import Expression
        from pcc.frontends.cpp.references import xvalue
        owner = element_class(part.dtype)
        if owner is None or assignment_candidates(parser, owner) is None:
            return c_ast.Assignment("=", target, value, self.coord)
        const = isinstance(self.other.dtype.referent, ConstType) and not part.mutable
        operand = Expression(value, qualify_const(owner) if const else owner, True, discarded_known=True)
        return _assigned(parser, Expression(target, owner, True, discarded_known=True),
                         xvalue(operand, self.coord) if self.move else operand, self.coord)


class CopiedStorage:
    """The initializer of an array, an anonymous union or a reference: the storage of another one."""

    def __init__(self, node, const=False, move=False):
        self.node, self.const, self.move = node, const, move

    def stores(self, parser, dtype, field, coord):
        from pcc.frontends.cpp.class_arrays import constructed, copy
        if constructed(dtype):
            return copy(parser, dtype, field, self.node, coord, const=self.const, move=self.move)
        if array_type(dtype):
            return [copy_array(parser, dtype, field, self.node, coord)]
        return [c_ast.Assignment("=", field, self.node, coord)]


def copy_array(parser, dtype, target, source, coord, assign=None):
    """Copy the elements in order, each with `assign` or as in C."""
    from pcc.frontends.c.c_abi_layout import c_size_type_name
    name = parser._fresh_projection_name("__pcc_cpp_array_copy_")
    declaration = parser._decl(name, c_size_type_name(parser.types.target_triple), coord,
                               c_ast.Constant("int", "0", coord))
    to = c_ast.ArrayRef(target, c_ast.ID(name, coord), coord)
    of = c_ast.ArrayRef(source, c_ast.ID(name, coord), coord)
    if array_type(dtype.element):
        body = copy_array(parser, unqualified(dtype.element), to, of, coord, assign)
    else:
        body = c_ast.Assignment("=", to, of, coord) if assign is None else assign(to, of)
    condition = c_ast.BinaryOp("<", c_ast.ID(name, coord), parser._sizeof_result(dtype.bound, coord).node, coord)
    step = c_ast.UnaryOp("p++", c_ast.ID(name, coord), coord)
    return c_ast.Compound([declaration, c_ast.For(None, condition, step, body, coord)], coord)


def in_class(parser, definition, symbol, body):
    """Make the statements of a member outside any other function."""
    from pcc.frontends.cpp.parser import CppToken
    saved = enter(parser, (CppToken("EOF", "", symbol.coord),), Scope(definition.scope), None, None)
    parser.member_function, parser.return_type = symbol, symbol.dtype
    try:
        return body()
    finally:
        leave(parser, saved)


def _assigned(parser, target, source, coord):
    """The statement `target = source` for a class with assignment functions."""
    from pcc.frontends.cpp.class_values import assign
    result = assign(parser, target, source, coord)
    if result is None:
        raise CppDiagnostic("cpp.unsupported.class-assignment",
                            "this assignment of a member is not implemented", coord)
    return result.node if result.discarded_node is None else result.discarded_node


def copying_constructors(parser, dtype, argument, coord, *, direct=True):
    """The overload set for an argument of the class itself or of a derived class, or None for a structure copy.

    [over.match.copy]/1: explicit constructors take part in a `direct` initialization only.
    """
    owner = unqualified(dtype)
    candidates = copy_candidates(parser, owner)
    if candidates is not None:
        return candidates
    if not any(_takes_class(item) for item in owner.definition.constructors.overloads):
        if volatile_qualified(argument.dtype):
            raise CppDiagnostic("cpp.no-viable-overload", "no copy constructor takes a volatile object", coord)
        return None
    copies = _structure_copies(owner, coord)
    from pcc.frontends.cpp.constructor_lists import converting_candidates
    group = _merged(owner.definition.constructors, copies)
    selected = resolve_overload(group if direct else converting_candidates(group), [argument.dtype], parser.types, coord,
                                [False], [argument.lvalue or argument.assignment_result])
    return None if any(selected is copy for copy in copies) else owner.definition.constructors


def _structure_copies(owner, coord):
    """Candidates for an implicit copy and move construction that are C structure copies."""
    operands = [ReferenceType(ConstType(owner))]
    if _moves(owner.definition, names.MOVE_CONSTRUCTOR):
        operands.append(RvalueReferenceType(owner))
    return [Symbol(owner.name, "function", coord, dtype="void", parameters=(operand,)) for operand in operands]


def listed_object(parser, dtype, argument, coord):
    """The argument of `T({ ... })`: the T that the list makes if a copy or move constructor takes it, or the list.

    [over.match.ctor]/1: these constructors are candidates like the others, and a reference
    to T binds to an object that the list initializes ([over.ics.list]/9). The selected one
    must be usable. Clang and GCC then leave the call out and construct the object in place.
    """
    owner = unqualified(dtype)
    group = copy_candidates(parser, owner) or _merged(owner.definition.constructors, _structure_copies(owner, coord))
    selected = resolve_overload(group, [argument.dtype], parser.types, coord, [False], [False])
    operand = selected.parameters[0]
    if not isinstance(operand, ReferenceType) or unqualified(operand.referent) is not owner:
        return argument
    if getattr(selected, "class_owner", None) is not None:  # not a structure copy
        from pcc.frontends.cpp.default_constructors import require_usable
        parser.scope.check_member_access(selected, coord)
        require_usable(selected, coord, object_type=owner, initialization_kind="default")
    from pcc.frontends.cpp.class_values import listed
    return listed(parser, owner, argument.dtype.initializer, coord, copy_initialization=True)


def _moves(definition, move):
    """[class.copy.ctor]/8, [class.copy.assign]/4: whether the class has this move without a definition of its own."""
    declared = _declared(definition)
    return move in definition.defaulted_copies or not declared and not _declares_destructor(definition)


def _takes_class(constructor):
    if not constructor.parameters:
        return False
    first = constructor.parameters[0]
    return bool(constructor.template_parameters) or is_class_type(
        first.referent if isinstance(first, ReferenceType) else first)


def copied(parser, dtype, address, source, coord):
    """The C structure copy of the object `source` into the storage at `address`."""
    from pcc.frontends.cpp.inheritance import base_subobject, is_empty_class
    if source.xvalue_object is not None:
        source = source.xvalue_object
    if unqualified(source.dtype) is not unqualified(dtype):
        source = base_subobject(parser, source, unqualified(dtype), coord)
    if is_empty_class(dtype):
        # A base class subobject can share its byte with a member.
        node = c_ast.UnaryOp("&", source.node, coord) if source.lvalue else source.node
        void = c_ast.TypeDecl(None, [], c_ast.IdentifierType(["void"], coord), coord)
        return c_ast.Cast(c_ast.Typename(None, [], void, coord), node, coord)
    return c_ast.Assignment("=", c_ast.UnaryOp("*", address, coord), source.node, coord)


def declare(parser, definition):
    """The destructor and the default constructor that this class needs and does not declare."""
    from pcc.frontends.cpp.default_constructors import declare_implicit_default_constructor
    from pcc.frontends.cpp.default_destructors import declare_implicit_destructor
    from pcc.frontends.cpp.member_initialization import requires_destruction
    from pcc.frontends.cpp.virtual_functions import base_without_destructor
    declarations = []
    if definition.destructor is None:
        virtual = definition.dynamic and base_without_destructor(definition)
        if not definition.dtype.member_union and (
                virtual or any(requires_destruction(part.dtype) for part in _parts(definition))):
            declarations.append(declare_implicit_destructor(parser, definition, virtual=virtual))
    if _needs_default_constructor(definition):
        declarations.append(declare_implicit_default_constructor(parser, definition))
    return declarations


def _needs_default_constructor(definition):
    """Whether the implicit default constructor has a default member initializer or calls another constructor.

    The one of a dynamic class also stores the table pointers; virtual_functions declares it.
    """
    if (definition.constructors.overloads or definition.dynamic
            or names.COPY_CONSTRUCTOR in definition.defaulted_copies
            or names.MOVE_CONSTRUCTOR in definition.defaulted_copies):
        return False
    if any(getattr(member, "default_initializer_tokens", None) is not None for member in definition.members):
        return True
    if definition.dtype.is_union:  # An unnamed one is initialized by the class around it.
        return definition.default_constructor_deleted and not definition.dtype.member_union
    owners = [element_class(part.dtype) for part in _parts(definition)]
    return any(owner is not None and owner.definition.constructors.overloads for owner in owners)


def value_initializes(definition):
    """Whether `{}` runs the implicit default constructor of an aggregate after it zeroes the object.

    [dcl.init.aggr]/8: `{}` initializes each member that has no initializer of its own.
    """
    return any(getattr(constructor, "constructor_implicit", False) and not constructor.constructor_deleted
               and not constructor.constructor_trivial for constructor in definition.constructors.overloads)


def plan_default(parser, definition, symbol):
    """Whether a defaulted default constructor is deleted, trivial, or can throw."""
    from pcc.frontends.cpp.default_constructors import decide
    from pcc.frontends.cpp.default_destructors import require_implicit_usable
    from pcc.frontends.cpp.default_member_initializers import nonthrowing as initializer_nonthrowing
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    from pcc.frontends.cpp.inheritance import BaseSlot, require_member_access
    coord, initialized = definition.dtype.coord, []
    symbol.constructor_trivial, symbol.nonthrowing = not definition.dynamic, True
    symbol.constructor_deleted = (
        definition.default_constructor_deleted if getattr(symbol, "constructor_inherited", None) is None
        else definition.default_initialization_deleted(definition.inherits_constructors[0]))
    try:
        if not symbol.constructor_deleted:
            require_implicit_usable(definition, coord, constructing=True)
        for part in [] if symbol.constructor_deleted else _parts(definition):
            if getattr(part, "default_initializer_tokens", None) is not None:
                symbol.constructor_trivial = False
                initialized.append(part)
                continue
            owner = element_class(part.dtype)
            if owner is None or not owner.definition.constructors.overloads:
                continue
            selected = None
            if isinstance(part, BaseSlot) and getattr(symbol, "constructor_inherited", None) is not None:
                specifier, _coord = definition.inherits_constructors
                if owner is unqualified(specifier.dtype):  # [class.inhctor.init]/1: the others as if defaulted.
                    selected = symbol.constructor_inherited
            if selected is None:
                selected = resolve_overload(owner.definition.constructors, [], parser.types, coord, [], [])
            decide(parser, selected)
            if getattr(selected, "constructor_deleted", False):
                raise CppDiagnostic("cpp.deleted-default-constructor", "a member has no default constructor", coord)
            if isinstance(part, BaseSlot):
                require_member_access(definition.scope, selected, owner, definition.dtype, coord)
            else:
                definition.scope.check_member_access(selected, coord)
            symbol.constructor_trivial = symbol.constructor_trivial and getattr(selected, "constructor_trivial", False)
            symbol.nonthrowing = symbol.nonthrowing and selected.nonthrowing
    except CppDiagnostic as error:
        if error.code not in _DELETING:
            raise
        symbol.constructor_deleted = True
    if symbol.constructor_deleted:
        symbol.constructor_trivial = symbol.nonthrowing = False
    elif getattr(symbol, "constructor_exception_specification", None):
        symbol.nonthrowing = True  # Declared, even if a member can throw.
    elif symbol.nonthrowing and initialized:
        symbol.nonthrowing_condition = lambda: all([initializer_nonthrowing(parser, part) for part in initialized])
        if getattr(definition.dtype, "instantiation", None) is not None:
            return  # [temp.inst]/3: a use needs the initializers.
    declare_nonthrowing(parser, symbol)


def bind_default(parser, pending):
    """The body of a defaulted default constructor, made when something uses it."""
    from pcc.frontends.cpp.class_temporaries import FullExpression
    from pcc.frontends.cpp.constructors import lower_member_initializers
    from pcc.frontends.cpp.inherited_constructors import initializers
    symbol = pending.symbol
    definition = symbol.class_owner.definition

    def body():
        # Each default member initializer is a full-expression.
        enclosing = parser.full_expression, parser.temporary_storage
        parser.full_expression, parser.temporary_storage = FullExpression(), []
        try:
            stores = lower_member_initializers(parser, definition, pending.this, initializers(pending))
            return parser.temporary_storage + stores
        finally:
            parser.full_expression, parser.temporary_storage = enclosing
    statements = in_class(parser, definition, symbol, body)
    pending.function = c_ast.FuncDef(pending.declaration, None, c_ast.Compound(statements, pending.coord), pending.coord)
