"""Base classes: the base-clause, conversions to a base and access to its members.

N4659 [class.derived], [class.mi], [class.access.base], [conv.ptr]/3,
[dcl.init.ref]/5 and [class.protected]; Itanium C++ ABI 2.4.

base_graph.py has the questions about the class hierarchy and base_layout.py
the place of the subobjects. A conversion adds the offset of the subobject to
the address. The place of a virtual base depends on the complete object, so a
conversion to one reads its offset from the table of the object.

[temp.dep]/3: the base of a class template may be a template parameter, a member
type of one or a template-id of the parameters. retained_class_templates.py
parses it for each specialization, where it is a class like any other, but
unqualified lookup in the class does not examine it (visible_member).
"""
from contextlib import contextmanager

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.base_graph import (
    ACCESS_ORDER, BaseSpecifier, base_chain, find_member, is_proper_base, route, route_access, routes, virtual_bases,
)
from pcc.frontends.cpp.base_layout import base_address, storage
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import PointerType, retains_qualifiers, unqualified, with_qualifiers


def unsupported(message, coord):
    raise CppDiagnostic("cpp.unsupported.base-classes", message, coord)


def visible_member(definition, name):
    """What unqualified lookup of `name` in this class finds in its bases, or None.

    [temp.dep]/3: it does not examine a dependent base. A using-declaration
    makes one member of it visible.
    """
    bases = definition.bases
    if not any([specifier.dependent for specifier in bases]) or any(
            [name == item.member for item in definition.using_declarations]):
        return find_member(definition, name)[0]
    return find_member(definition, name, [specifier for specifier in bases if not specifier.dependent])[0]


def injected_base(definition, name, coord, *, qualified=False):
    """[class.qual], [temp.local]/3: the base whose injected-class-name lookup in this class finds, as a type, or None.

    Several specializations of one template share the name, which then only names the template (/4).
    A name after `C::` is `qualified`: lookup then sees the bases that depend on template parameters too.
    """
    found = []
    pending = [specifier.dtype for specifier in definition.bases if qualified or not specifier.dependent]
    if qualified and definition.dtype.name == name:
        pending = [definition.dtype]  # Its own name hides that of a base.
    while pending:
        base = pending.pop(0)
        origin = getattr(base, "template_origin", None)
        if name == (base.name if origin is None else origin.name):
            if base not in found:
                found.append(base)
        elif base.definition is not None:
            pending += [specifier.dtype for specifier in base.definition.bases]
    if not found:
        return None
    origins = {id(getattr(base, "template_origin", None)): getattr(base, "template_origin", None) for base in found}
    origin, = origins.values() if len(origins) == 1 else (None,)
    if len(found) > 1:
        if origin is None:
            raise CppDiagnostic("cpp.ambiguous-name", "'" + name + "' names several base classes", coord)
        return origin
    symbol = Symbol(name, "type", coord, dtype=found[0])
    symbol.class_declaration, symbol.injected_template = True, origin
    # The name is a public member of the base ([class]/2), found through this class.
    symbol.class_owner, symbol.access, symbol.found_through = found[0], "public", definition.dtype
    return symbol


def find_qualified(owner, name, coord):
    """What `owner::name` names, with the class that declares it: a member, or a base by its own name."""
    symbol, declaring = find_member(owner, name)
    if symbol is None and owner.definition is not None:
        symbol = injected_base(owner.definition, name, coord, qualified=True)
        declaring = getattr(symbol, "class_owner", None)
    return symbol, declaring


def converted_chain(dtype):
    """The bases that a conversion of this class can reach. It completes a specialization ([temp.inst]/2,7)."""
    dtype = unqualified(dtype)
    if getattr(dtype, "layout_state", None) == "incomplete":
        pattern = dtype.selected_pattern()
        if pattern.bases or pattern.retained_body and pattern.retained_body[0].value in (":", "final"):
            dtype.complete_layout(None)
    return base_chain(dtype)


def is_empty_class(dtype):
    """Itanium empty class: no data members, virtual functions or nonempty bases."""
    definition = unqualified(dtype).definition
    return (not definition.members and not definition.dynamic
            and all([is_empty_class(specifier.dtype) for specifier in definition.bases]))


def parse_base_clause(parser, definition_keyword, dtype):
    """`: base-specifier-list` as a tuple of BaseSpecifiers."""
    from pcc.frontends.cpp.class_templates import InjectedClassPattern
    parser._expect(":")
    found = []
    while True:
        specifier = _parse_base(parser, definition_keyword, dtype)
        if any([specifier.dtype is known.dtype for known in found]):
            raise CppDiagnostic("cpp.duplicate-base", "a class cannot have the same direct base twice", specifier.coord)
        found.append(specifier)
        if parser._peek().value == "...":
            unsupported("base pack expansions are not implemented", parser._peek().coord)
        if isinstance(dtype, InjectedClassPattern) and (parser._peek().value == "," or specifier.virtual):
            unsupported("several bases of a class template with typed members are not implemented", parser._peek().coord)
        if not parser._accept(","):
            return tuple(found)


def _parse_base(parser, definition_keyword, dtype):
    """`[virtual] [access] class-name`, with the first two in any order."""
    access, virtual = "private" if definition_keyword == "class" else "public", False
    seen = []
    while parser._peek().value in ("virtual", *ACCESS_ORDER):
        token = parser.cursor.take()
        kind = "virtual" if token.value == "virtual" else "access"
        if kind in seen:
            raise CppDiagnostic("cpp.invalid-base", "a base specifier repeats '" + token.value + "'", token.coord)
        seen.append(kind)
        if kind == "virtual":
            virtual = True
        else:
            access = token.value
    from pcc.frontends.cpp.retained_class_templates import names_argument
    dependent = names_argument(parser, parser.cursor.position, ("{", ","))
    from pcc.frontends.cpp.classes import ClassType
    if parser._peek().value == "decltype":
        from pcc.frontends.cpp.template_id_members import member_follows, nested_type
        from pcc.frontends.cpp.type_queries import parse_decltype
        coord, base = parser._peek().coord, parse_decltype(parser)
        base = unqualified(nested_type(parser, base) if member_follows(parser) else base)
        if not isinstance(base, ClassType):
            raise CppDiagnostic("cpp.invalid-base", "a base specifier requires a class name", coord)
        return _concrete_base(base, access, coord, dependent, virtual)
    name = parser._name()
    symbol = parser._template_named(parser.scope.resolve_name(name))
    from pcc.frontends.cpp.templates import TypeParameter
    from pcc.frontends.cpp.class_templates import InjectedClassPattern
    if (name.template_arguments if hasattr(name, "template_arguments") else False) or parser._peek().value == "<":
        # [temp.dep]/3: a concrete simple-template-id base has the same
        # definition-point binding as an ordinary nondependent named base.
        if symbol is None or symbol.kind != "class-template" or parser._peek().value != "<":
            unsupported("this template-id base is not implemented", name.coord)
        from pcc.frontends.cpp.class_templates import specialize
        if not isinstance(dtype, InjectedClassPattern):
            from pcc.frontends.cpp.template_id_members import member_type_if_present
            base = specialize(parser, symbol, name.coord)
            # [temp.res]/5: `typename` is implicit here.
            member = member_type_if_present(parser, base, name.coord, requires_typename=False)
            if member is not None:
                base = unqualified(member)
                if not isinstance(base, ClassType):
                    raise CppDiagnostic("cpp.invalid-base", "a base specifier requires a class name", name.coord)
            return _concrete_base(base, access, name.coord, dependent, virtual)
        previous = getattr(parser, 'class_template_member_declaration', False)
        previous_alias = getattr(parser, 'class_template_member_alias', False)
        parser.class_template_member_declaration = True
        parser.class_template_member_alias = dtype.owner
        try:
            try:
                base = specialize(parser, symbol, name.coord)
            except CppDiagnostic as error:
                if error.code != 'cpp.unsupported.class-templates':
                    raise
                unsupported("dependent class template-id bases require dependent lookup", name.coord)
        finally:
            parser.class_template_member_declaration = previous
            parser.class_template_member_alias = previous_alias
        if not isinstance(base, ClassType):
            if not getattr(base, "cpp_template_id_pattern", False):
                unsupported("dependent class template-id bases require dependent lookup", name.coord)
            if parser._peek().value == "{" and parser.cursor.tokens[parser.cursor.position + 1].value != "}":
                unsupported("a class template with a dependent base and members is not implemented", name.coord)
            return BaseSpecifier(base, access, name.coord)
        _require_trivial_empty_base(base, name.coord)
    else:
        if symbol is not None and (symbol.kind == "class-template"
                                   or isinstance(unqualified(symbol.dtype), (TypeParameter, InjectedClassPattern))):
            raise CppDiagnostic("cpp.unsupported.class-templates",
                                "dependent base classes require dependent name lookup", name.coord)
        base = None if symbol is None else unqualified(symbol.dtype)
        if symbol is None or symbol.kind != "type" or not isinstance(base, ClassType):
            raise CppDiagnostic("cpp.invalid-base", "a base specifier requires a class name", name.coord)
    if base is dtype:
        raise CppDiagnostic("cpp.invalid-base", "a class cannot be its own base", name.coord)
    return _concrete_base(base, access, name.coord, dependent, virtual)


def _concrete_base(base, access, coord, dependent, virtual):
    from pcc.frontends.cpp.classes import require_complete
    require_complete(base, coord)
    if base.is_final:
        raise CppDiagnostic("cpp.derive-final-class", "cannot derive from final class '" + base.name + "'", coord)
    return BaseSpecifier(base, access, coord, dependent, virtual)


def _require_trivial_empty_base(base, coord):
    from pcc.frontends.cpp.classes import require_complete, trivial_special_members
    require_complete(base, coord)
    if not is_empty_class(base) or not trivial_special_members(base, True):
        unsupported("concrete template-id bases currently require trivial empty specializations", coord)


def check_derived_definition(definition):
    """Reject derived shapes whose layout is not modeled."""
    # An empty base has no storage field, but its alignment still constrains this record and further derived classes.
    empty = [specifier.dtype for specifier in definition.bases if is_empty_class(specifier.dtype)]
    empty += [base for base in virtual_bases(definition) if is_empty_class(base)]
    definition.dtype.empty_base_alignment = max(
        [definition.dtype.empty_base_alignment]
        + [min(max(base.requested_alignment, base.empty_base_alignment), definition.dtype.pack_limit or 4096)
           for base in empty])


class BaseSlot:
    """A direct or a virtual base subobject as a construction and destruction target of `*this`.

    The place of a virtual one is that in an object of this class itself.
    """

    def __init__(self, definition, dtype, coord, virtual, key):
        self.definition, self.dtype, self.coord, self.virtual = definition, dtype, coord, virtual
        # What names this base among the initializers of a constructor.
        self.key = key
        self.name = dtype.name
        self.empty = is_empty_class(dtype)

    def subobject_address(self, this, coord):
        this_node = c_ast.ID(this.c_name, coord)
        item = storage(self.definition, self.dtype, virtual=self.virtual)
        if item is None:
            return _pointer_cast(this_node, self.dtype, coord)
        return base_address(item, this_node, "->", self.dtype, coord)

    def arguments(self, coord):
        """What a constructor or the destructor of this base takes after the object."""
        from pcc.frontends.cpp.virtual_tables import base_arguments
        return base_arguments(self.definition.dtype, self.dtype, self.virtual, coord)


def base_slots(definition):
    """The bases that a complete object of the class initializes, in this order."""
    from pcc.frontends.cpp.base_graph import construction_order
    coord = definition.dtype.coord
    found = [BaseSlot(definition, base, coord, True, base) for base in construction_order(definition)]
    return found + [BaseSlot(definition, unqualified(specifier.dtype), specifier.coord, False, specifier)
                    for specifier in definition.bases if not specifier.virtual]


def _pointer_cast(node, dtype, coord):
    from pcc.frontends.cpp.classes import c_class_type
    return c_ast.Cast(c_ast.Typename(None, [], c_ast.PtrDecl([], c_class_type(None, dtype, coord), coord), coord),
                      node, coord)


def effective_access(derived, owner, declared):
    """Access of a member of `owner` named through `derived` ([class.access.base]/1), the best over all paths."""
    if unqualified(derived) is unqualified(owner):
        return declared
    found = [route_access(path, declared) for path in routes(derived, owner)]
    return min([access for access in found if access is not None], key=ACCESS_ORDER.get, default=None)


def base_subobject(parser, expression, base, coord):
    """An lvalue of the `base` subobject of a class lvalue, preserving cv."""
    return _along(parser, expression, route(expression.dtype, base, coord), coord)


def slot_subobject(parser, expression, slot, coord):
    """The same for a BaseSlot of the class, whose type can name another subobject too."""
    return _along(parser, expression, (slot,), coord)


def _along(parser, expression, steps, coord):
    result = expression
    for step in steps:
        dtype = unqualified(step.dtype)
        qualified = with_qualifiers(dtype, result.dtype)
        owner = unqualified(result.dtype).definition
        item = None if step.virtual else storage(owner, dtype)
        if step.virtual:
            from pcc.frontends.cpp.virtual_tables import subobject_address
            node = _address_once(parser, result, coord, lambda address: subobject_address(
                owner.dtype, (step,), address, coord, result.dtype))
        elif item is None:
            node = c_ast.UnaryOp("*", _pointer_cast(parser._unary_expression("&", result, coord).node, qualified, coord),
                                 coord)
        elif item.opaque:
            node = c_ast.UnaryOp("*", base_address(item, result.node, ".", qualified, coord), coord)
        else:
            node = c_ast.StructRef(result.node, ".", c_ast.ID(item.name, coord), coord)
        result = type(expression)(node, qualified, lvalue=True)
        result.discarded_known = expression.discarded_known
        result.discarded_node = expression.discarded_node
        result.discarded_fact = expression.discarded_fact
        result.rvalue_object = expression.rvalue_object
    return result


def _simple(node):
    """Whether an address can be evaluated more than once."""
    while isinstance(node, (c_ast.Cast, c_ast.UnaryOp, c_ast.StructRef)):
        if isinstance(node, c_ast.UnaryOp) and node.op not in ("&", "*"):
            return False
        node = node.name if isinstance(node, c_ast.StructRef) else node.expr
    return isinstance(node, c_ast.ID)


def _address_once(parser, expression, coord, use):
    """`*use(address)` for the address of a class lvalue, which is evaluated once."""
    pointer = parser._unary_expression("&", expression, coord)
    if _simple(pointer.node):
        return c_ast.UnaryOp("*", use(pointer.node), coord)
    name = parser._fresh_projection_name("__pcc_cpp_derived_")
    held = parser._decl(name, pointer.dtype, coord, pointer.node)
    return c_ast.UnaryOp("*", c_ast.StmtExpr(c_ast.Compound([held, use(c_ast.ID(name, coord))], coord), coord), coord)


def lexical_classes(scope):
    """Classes whose member (or member-function body) contains this scope."""
    classes = []
    while scope is not None:
        current = getattr(scope, "class_type", None)
        if current is not None and current not in classes:
            classes.append(current)
        scope = scope.parent
    return classes


class AccessContext:
    """The classes and the functions that contain a scope."""

    def __init__(self, scope):
        self.classes, self.functions, self.unchecked = lexical_classes(scope), [], False
        while scope is not None:
            self.unchecked = self.unchecked or scope.unchecked_access
            if scope.function_symbol is not None:
                self.functions.append(scope.function_symbol)
            scope = scope.parent


@contextmanager
def unchecked_access(parser):
    """[temp.explicit]/12, [temp.spec] (P0692): the names in the declarator of an explicit instantiation or of a
    specialization are not subject to access control.
    """
    parent = parser.scope
    parser.scope = Scope(parent)
    parser.scope.unchecked_access = True
    try:
        yield
    finally:
        parser.scope = parent


def member_or_friend(context, dtype):
    if context.unchecked or any(item is dtype for item in context.classes):
        return True
    from pcc.frontends.cpp.friend_classes import befriends
    return befriends(dtype.definition, context)


def friend_of_derived(context, base):
    """Whether a class derived from `base` names one of these classes or functions as a friend."""
    from pcc.frontends.cpp.friend_classes import befriending
    return any(is_proper_base(base, dtype) for dtype in befriending(context))


def member_accessible(scope, owner, declared, naming, object_class=None, context=None):
    """[class.access.base]/5 and [class.protected].

    `declared` is the access of the member in its declaring class `owner`;
    `naming` is the class in which it is named. `object_class` is the class of
    the object expression for a non-static member, if any.
    """
    if context is None:
        context = AccessContext(scope)
    naming, owner = unqualified(naming), unqualified(owner)
    for current in [naming, *base_chain(naming)]:
        access = effective_access(current, owner, declared)
        if access is None:
            continue
        if current is not naming and not base_accessible(scope, naming, current, context):
            continue
        if access == "public" or member_or_friend(context, current):
            return True
        if access == "protected":
            for lexical in context.classes:
                if is_proper_base(current, lexical) and (
                        object_class is None or unqualified(object_class) is lexical
                        or is_proper_base(lexical, object_class)):
                    return True
    return False


def base_accessible(scope, derived, base, context=None):
    """[class.access.base]/4: an invented public member of `base` named in `derived`."""
    derived, base = unqualified(derived), unqualified(base)
    if derived is base:
        return True
    if context is None:
        context = AccessContext(scope)
    return any([_accessible_route(derived, path, context) for path in routes(derived, base)])


def _accessible_route(derived, path, context):
    current = derived
    for specifier in path:
        if specifier.access != "public" and not member_or_friend(context, current) and not (
                specifier.access == "protected"
                and (any(is_proper_base(current, lexical) for lexical in context.classes)
                     or friend_of_derived(context, current))):
            return False
        current = unqualified(specifier.dtype)
    return True


def require_member_access(scope, symbol, naming, object_class, coord):
    if not member_accessible(scope, symbol.class_owner, getattr(symbol, "access", "public"), naming, object_class):
        raise CppDiagnostic("cpp.member-access", "'" + symbol.name + "' is inaccessible as a member of '"
                            + unqualified(naming).name + "'", coord)


def require_accessible_base(scope, derived, base, coord):
    if not base_accessible(scope, derived, base):
        raise CppDiagnostic("cpp.inaccessible-base", "'" + unqualified(base).name + "' is an inaccessible base of '"
                            + unqualified(derived).name + "'", coord)


def base_pointer(parser, expression, base, coord, *, nullable=False):
    """D cv* to B cv*. With `nullable` a null pointer stays null ([conv.ptr]/3)."""
    from pcc.frontends.cpp.virtual_tables import static_offset, subobject_address
    pointee = unqualified(expression.dtype).pointee
    derived, base = unqualified(pointee), unqualified(base)
    target = with_qualifiers(base, pointee)
    path = route(derived, base, coord)
    virtual, node = any([step.virtual for step in path]), expression.node
    if not virtual and not static_offset(derived, path):
        return type(expression)(_pointer_cast(node, target, coord), PointerType(target))
    if isinstance(node, c_ast.UnaryOp) and node.op == "&" and not virtual:
        # The address of an object is not null. This form is a constant expression.
        held = type(expression)(node.expr, pointee, lvalue=True)
        found = base_subobject(parser, held, base, coord).node
        found = found.expr if isinstance(found, c_ast.UnaryOp) and found.op == "*" else c_ast.UnaryOp("&", found, coord)
        return type(expression)(found, PointerType(target))
    nullable = nullable and not (isinstance(node, c_ast.UnaryOp) and node.op == "&")
    declarations = []
    if (virtual or nullable) and not _simple(node):
        name = parser._fresh_projection_name("__pcc_cpp_derived_")
        declarations.append(parser._decl(name, PointerType(pointee), coord, node))
        node = c_ast.ID(name, coord)
    value = subobject_address(derived, path, node, coord, pointee)
    if nullable:
        value = c_ast.TernaryOp(node, value, _pointer_cast(c_ast.Constant("int", "0", coord), target, coord), coord)
    if declarations:
        value = c_ast.StmtExpr(c_ast.Compound([*declarations, value], coord), coord)
    return type(expression)(value, PointerType(target))


def derived_pointer(parser, expression, target, coord, *, nullable=True):
    """[expr.static.cast]/11: B cv* to the pointer type `target` to a class derived from B."""
    from pcc.frontends.cpp.virtual_tables import moved, static_offset
    base, derived = unqualified(unqualified(expression.dtype).pointee), unqualified(target.pointee)
    path, node = route(derived, base, coord), expression.node
    if any([step.virtual for step in path]):
        raise CppDiagnostic("cpp.invalid-conversion", "a cast from a virtual base class to a derived class", coord)
    typename = c_ast.Typename(None, [], parser._scalar_type(None, target, coord), coord)
    distance = static_offset(derived, path)
    if not distance:
        return c_ast.Cast(typename, node, coord)
    distance, declarations = c_ast.UnaryOp("-", c_ast.Constant("int", str(distance), coord), coord), []
    if not nullable:
        return moved(node, distance, typename, coord)
    if not _simple(node):
        name = parser._fresh_projection_name("__pcc_cpp_base_")
        declarations.append(parser._decl(name, expression.dtype, coord, node))
        node = c_ast.ID(name, coord)
    value = moved(node, distance, typename, coord)
    value = c_ast.TernaryOp(node, value, c_ast.Cast(typename, c_ast.Constant("int", "0", coord), coord), coord)
    return c_ast.StmtExpr(c_ast.Compound([*declarations, value], coord), coord) if declarations else value


def related_pointer(parser, expression, target, coord):
    """The node of a cast between pointers to a class and to its base in either direction, or None."""
    source = unqualified(expression.dtype)
    if not isinstance(source, PointerType) or not isinstance(target, PointerType):
        return None
    if derived_to_base(source.pointee, target.pointee):
        found = base_pointer(parser, expression, target.pointee, coord, nullable=True).node
        typename = c_ast.Typename(None, [], parser._scalar_type(None, target, coord), coord)
        return c_ast.Cast(typename, found, coord)
    if derived_to_base(target.pointee, source.pointee):
        return derived_pointer(parser, expression, target, coord)
    return None


def derived_to_base(source, destination):
    """Whether these are a class and one of its proper bases."""
    from pcc.frontends.cpp.classes import ClassType
    source, destination = unqualified(source), unqualified(destination)
    return (isinstance(source, ClassType) and isinstance(destination, ClassType) and source is not destination
            and any([base is destination for base in converted_chain(source)]))


def derived_to_base_pointer(source, destination):
    """[conv.ptr]/3 with [conv.qual]: D cv1* to B cv2* where cv2 covers cv1."""
    source, destination = unqualified(source), unqualified(destination)
    if not isinstance(source, PointerType) or not isinstance(destination, PointerType):
        return False
    from pcc.frontends.cpp.classes import ClassType
    derived, base = unqualified(source.pointee), unqualified(destination.pointee)
    if not isinstance(derived, ClassType) or not isinstance(base, ClassType):
        return False
    if derived is base or not retains_qualifiers(source.pointee, destination.pointee):
        return False
    return any([item is base for item in converted_chain(derived)])
