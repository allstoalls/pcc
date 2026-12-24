"""Single non-virtual base classes.

N4659 [class.derived], [class.member.lookup], [class.access.base],
[conv.ptr]/3, [dcl.init.ref]/5 and [class.protected]; Itanium C++ ABI 2.4
(a primary non-virtual base at offset 0 and the empty-base optimization).

One direct base per class, so every base subobject is at offset 0 of its
derived object and a Derived* converts to Base* without adjustment. A base
is a leading C field (base_layout.py); an empty base is allocated no storage.
A dynamic base is the primary base and shares its table pointer
(virtual_functions.py). A nonempty non-dynamic base after a new table pointer
remains an explicit capability boundary.

[temp.dep]/3: the base of a class template may be a template parameter, a member
type of one or a template-id of the parameters. retained_class_templates.py
parses it for each specialization, where it is a class like any other, but
unqualified lookup in the class does not examine it (visible_base).
"""
from dataclasses import dataclass

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.base_layout import BASE_FIELD, base_address, reuses_tail_padding
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import PointerType, const_qualified, retains_qualifiers, unqualified

ACCESS_ORDER = {"public": 0, "protected": 1, "private": 2}
MAX_DEPENDENT_BASE_DEPTH = 16


def unsupported(message, coord):
    raise CppDiagnostic("cpp.unsupported.base-classes", message, coord)


@dataclass(frozen=True)
class BaseSpecifier:
    dtype: object
    access: str
    coord: object
    # Whether the base-specifier names a template parameter ([temp.dep]/3).
    dependent: bool = False


def visible_base(definition, name):
    """The base in which unqualified lookup of `name` in this class continues, or None.

    [temp.dep]/3: it does not examine a dependent base. A using-declaration
    makes one member of it visible.
    """
    specifier = base_specifier(definition)
    if specifier is None or specifier.dependent and all(
            name != member for member, _ in definition.using_declarations):
        return None
    return specifier.dtype


def base_specifier(definition):
    return getattr(definition, "base", None)


def direct_base(dtype):
    dtype = unqualified(dtype)
    definition = getattr(dtype, "definition", None)
    specifier = base_specifier(definition) if definition is not None else None
    return None if specifier is None else specifier.dtype


def base_chain(dtype):
    """The proper bases of a class, nearest first."""
    chain = []
    current = direct_base(dtype)
    while current is not None:
        chain.append(current)
        current = direct_base(current)
    return chain


def converted_chain(dtype):
    """The bases that a conversion of this class can reach. It completes a specialization ([temp.inst]/2,7)."""
    dtype = unqualified(dtype)
    if getattr(dtype, "layout_state", None) == "incomplete":
        pattern = dtype.layout_pattern
        if pattern.base is not None or pattern.retained_body and pattern.retained_body[0].value == ":":
            dtype.complete_layout(None)
    return base_chain(dtype)


def is_proper_base(base, derived):
    base = unqualified(base)
    return any(item is base for item in base_chain(derived))


def is_empty_class(dtype):
    """Itanium empty class: no data members, virtual functions or nonempty bases."""
    definition = unqualified(dtype).definition
    if definition.members or definition.polymorphic:
        return False
    base = direct_base(dtype)
    return base is None or is_empty_class(base)


def parse_base_clause(parser, definition_keyword, dtype):
    """`: [virtual] [access] class-name` with exactly one base."""
    colon = parser.cursor.take()
    if parser._peek().value == "virtual":
        unsupported("virtual base classes are not implemented", parser._peek().coord)
    access = "private" if definition_keyword == "class" else "public"
    if parser._peek().value in ACCESS_ORDER:
        access = parser.cursor.take().value
        if parser._peek().value == "virtual":
            unsupported("virtual base classes are not implemented", parser._peek().coord)
    from pcc.frontends.cpp.retained_class_templates import names_argument
    dependent = names_argument(parser, parser.cursor.position, ("{", ","))
    from pcc.frontends.cpp.classes import ClassType, require_complete
    if parser._peek().value == "decltype":
        from pcc.frontends.cpp.template_id_members import member_follows, nested_type
        from pcc.frontends.cpp.type_queries import parse_decltype
        coord, base = parser._peek().coord, parse_decltype(parser)
        base = unqualified(nested_type(parser, base) if member_follows(parser) else base)
        if not isinstance(base, ClassType):
            raise CppDiagnostic("cpp.invalid-base", "a base specifier requires a class name", coord)
        return _concrete_base(parser, base, access, coord, dependent)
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
            return _concrete_base(parser, base, access, name.coord, dependent)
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
            _require_single_base(parser)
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
    del colon
    return _concrete_base(parser, base, access, name.coord, dependent)


def _concrete_base(parser, base, access, coord, dependent):
    from pcc.frontends.cpp.classes import require_complete
    require_complete(base, coord)
    if base.is_final:
        raise CppDiagnostic("cpp.derive-final-class", "cannot derive from final class '" + base.name + "'", coord)
    _require_single_base(parser)
    return BaseSpecifier(base, access, coord, dependent)


def using_declaration(parser, definition):
    """`using Base::member;` ([namespace.udecl]), where it changes no meaning.

    Lookup in the class already finds the members of its base. The declaration
    then only matters for access, and for another member of the same name.
    Those uses stay explicit gaps; check_using_declarations() finds the latter.
    """
    keyword = parser._expect("using")
    parser._accept("typename")
    from pcc.frontends.cpp.declarators import _scope_separator
    name = parser._name()
    owner, member, constructors = None, None, False
    if parser._peek().value == "<":
        from pcc.frontends.cpp.class_templates import specialize
        symbol = parser.scope.resolve_name(name)
        if symbol is not None and symbol.kind == "class-template":
            owner = specialize(parser, symbol, name.coord)
            if _scope_separator(parser.cursor) is not None:
                member = parser._identifier().value
                constructors = member == name.parts[-1]
    elif len(name.parts) > 1:
        from pcc.frontends.cpp.declarators import QualifiedName
        symbol = parser.scope.resolve_name(QualifiedName(name.tokens[:-1], name.global_scope, name.coord),
                                           qualifier_only=True)
        owner, member = None if symbol is None else unqualified(symbol.dtype), name.parts[-1]
        constructors = member == name.parts[-2] or owner is not None and member == owner.name  # [class.qual]/2
    specifier = base_specifier(definition)
    if owner is None or member is None or parser._peek().value != ";":
        unsupported("this class using-declaration is not implemented", keyword.coord)
    parser._expect(";")
    if constructors and specifier is not None and owner is unqualified(specifier.dtype):
        definition.inherits_constructors = name.coord  # inherited_constructors.py
        return
    if constructors or specifier is None or owner not in [unqualified(specifier.dtype)] + base_chain(specifier.dtype):
        raise CppDiagnostic("cpp.invalid-using-declaration", "a class using-declaration must name a member of a base",
                            name.coord)
    found, _ = find_member(owner, member)
    if found is None:
        raise CppDiagnostic("cpp.no-member", "class '" + owner.name + "' has no member '" + member + "'", name.coord)
    if (specifier.access != "public" or definition.access != "public"
            or any(getattr(item, "access", "public") != "public" for item in [found] + (found.overloads or []))):
        unsupported("a class using-declaration that can change access is not implemented", name.coord)
    definition.using_declarations.append((member, name.coord))


def check_using_declarations(definition):
    for name, coord in definition.using_declarations:
        if name in definition.scope.names:
            unsupported("a class using-declaration together with a member of the same name is not implemented", coord)


def _require_single_base(parser):
    if parser._peek().value == ",":
        unsupported("multiple base classes are not implemented", parser._peek().coord)
    if parser._peek().value == "...":
        unsupported("base pack expansions are not implemented", parser._peek().coord)


def _require_trivial_empty_base(base, coord):
    from pcc.frontends.cpp.classes import require_complete, trivial_special_members
    require_complete(base, coord)
    if not is_empty_class(base) or not trivial_special_members(base, True):
        unsupported("concrete template-id bases currently require trivial empty specializations", coord)


def instantiate_base(parser, specifier, arguments, instance):
    """The base of one specialization, for a base that depends on its arguments."""
    from pcc.frontends.cpp.class_templates import substitute_member
    depth = getattr(parser, "base_instantiation_depth", 0)
    if depth == MAX_DEPENDENT_BASE_DEPTH:
        # `template<class T> struct B : B<T *> {};` never ends.
        unsupported("dependent base classes are instantiated too deeply", specifier.coord)
    parser.base_instantiation_depth = depth + 1
    try:
        base = substitute_member(specifier.dtype, arguments, instance, specifier.coord, parser)
        _require_trivial_empty_base(base, specifier.coord)
    finally:
        parser.base_instantiation_depth = depth
    return BaseSpecifier(base, specifier.access, specifier.coord)


def _leading_classes(dtype):
    """The classes of the subobjects at offset 0 of an object, itself included."""
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.types import array_type
    dtype = unqualified(dtype)
    while array_type(dtype):
        dtype = unqualified(dtype.element)
    if not is_class_type(dtype):
        return []
    found, owners = [dtype, *base_chain(dtype)], [dtype, *base_chain(dtype)]
    if dtype.definition.polymorphic:
        return found  # Its table pointer is there.
    members = next((owner.definition.members for owner in reversed(owners) if owner.definition.members), [])
    for member in members if dtype.is_union else members[:1]:
        found += _leading_classes(member.dtype)
    return found


def check_derived_definition(definition):
    """Reject derived shapes whose semantics or layout are not modeled."""
    specifier = base_specifier(definition)
    if specifier is None:
        return
    coord = specifier.coord
    base = specifier.dtype
    if definition.polymorphic and not base.definition.polymorphic and not is_empty_class(base):
        # Itanium 2.4: the new table pointer takes offset 0 and moves a
        # nonempty non-dynamic base after it; conversions would need an offset.
        unsupported("a nonempty non-polymorphic base of a polymorphic class is not at offset 0", coord)
    if is_empty_class(base):
        # An empty base has no leading storage field, but its alignment
        # still constrains this record and any further derived classes.
        definition.dtype.empty_base_alignment = max(
            base.requested_alignment, base.empty_base_alignment,
        )
        # [intro.object]/8: two distinct objects of the same type cannot share
        # an address, which Itanium resolves by moving the member.
        bases = [base, *base_chain(base)]
        if definition.members and any(leading is empty for leading in _leading_classes(definition.members[0].dtype)
                                      for empty in bases):
            unsupported("an empty base at the address of a same-typed member is not implemented", coord)


class BaseSlot:
    """The base subobject as a construction/destruction target of `this`."""

    def __init__(self, definition):
        specifier = base_specifier(definition)
        self.definition = definition
        self.dtype = specifier.dtype
        self.coord = specifier.coord
        self.name = self.dtype.name
        self.c_name = BASE_FIELD
        self.empty = is_empty_class(self.dtype)

    def subobject_address(self, this, coord):
        this_node = c_ast.ID(this.c_name, coord)
        if self.empty:
            from pcc.frontends.cpp.classes import c_class_type
            typename = c_ast.Typename(None, [], c_ast.PtrDecl([], c_class_type(None, self.dtype, coord), coord), coord)
            return c_ast.Cast(typename, this_node, coord)
        field = c_ast.StructRef(this_node, "->", c_ast.ID(BASE_FIELD, coord), coord)
        return base_address(self.definition, field, self.dtype, coord)


def base_slot(definition):
    return None if base_specifier(definition) is None else BaseSlot(definition)


def find_member(dtype, name):
    """[class.member.lookup] for a single-base chain: (symbol, declaring class)."""
    current = unqualified(dtype)
    while current is not None:
        symbol = current.definition.scope.names.get(name)
        if symbol is not None:
            return symbol, current
        current = direct_base(current)
    return None, None


def effective_access(derived, owner, declared):
    """Access of a member of `owner` named through `derived` ([class.access.base]/1)."""
    access = declared
    current = unqualified(derived)
    while current is not unqualified(owner):
        specifier = base_specifier(current.definition)
        if access == "private":
            return None  # Private members of a base are inaccessible as members of the derived class.
        if ACCESS_ORDER[specifier.access] > ACCESS_ORDER[access]:
            access = specifier.access
        current = unqualified(specifier.dtype)
    return access


def base_subobject(parser, expression, base, coord):
    """An lvalue of the `base` subobject of a class lvalue, preserving cv."""
    from pcc.frontends.cpp.classes import c_class_type
    from pcc.frontends.cpp.types import ConstType
    result = expression
    for step in base_chain(expression.dtype):
        qualified = ConstType(step) if const_qualified(result.dtype) else step
        if is_empty_class(step):
            pointer = PointerType(qualified)
            address = parser._unary_expression("&", result, coord)
            typename = c_ast.Typename(None, [], c_ast.PtrDecl([], c_class_type(None, qualified, coord), coord), coord)
            node = c_ast.UnaryOp("*", c_ast.Cast(typename, address.node, coord), coord)
            del pointer
        else:
            owner = unqualified(result.dtype).definition
            node = c_ast.StructRef(result.node, ".", c_ast.ID(BASE_FIELD, coord), coord)
            if reuses_tail_padding(owner, owner.layout_types, coord):
                node = c_ast.UnaryOp("*", base_address(owner, node, qualified, coord), coord)
        result = type(expression)(node, qualified, lvalue=True)
        result.discarded_known = expression.discarded_known
        result.discarded_node = expression.discarded_node
        result.discarded_fact = expression.discarded_fact
        result.rvalue_object = expression.rvalue_object
        if step is unqualified(base):
            return result
    raise ValueError("base_subobject requires a proper base")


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
        self.classes, self.functions = lexical_classes(scope), []
        while scope is not None:
            if scope.function_symbol is not None:
                self.functions.append(scope.function_symbol)
            scope = scope.parent


def member_or_friend(context, dtype):
    if any(item is dtype for item in context.classes):
        return True
    from pcc.frontends.cpp.friend_classes import befriends
    return befriends(dtype.definition, context)


def friend_of_derived(context, base):
    """Whether a class derived from `base` names one of these classes or functions as a friend."""
    from pcc.frontends.cpp.friend_classes import befriending
    return any(is_proper_base(base, dtype) for dtype in befriending(context))


def member_accessible(scope, owner, declared, naming, object_class=None, context=None):
    """[class.access.base]/5 and [class.protected] for a single-base chain.

    `declared` is the access of the member in its declaring class `owner`;
    `naming` is the class in which it is named. `object_class` is the class of
    the object expression for a non-static member, if any.
    """
    if context is None:
        context = AccessContext(scope)
    naming, owner = unqualified(naming), unqualified(owner)
    path = [naming] + [item for item in base_chain(naming)]
    for current in path:
        access = effective_access(current, owner, declared)
        if access is None:
            if current is owner:
                break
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
        if current is owner:
            break
    return False


def base_accessible(scope, derived, base, context=None):
    """[class.access.base]/4: an invented public member of `base` named in `derived`."""
    derived, base = unqualified(derived), unqualified(base)
    if derived is base:
        return True
    if context is None:
        context = AccessContext(scope)
    current = derived
    while current is not base:
        specifier = base_specifier(current.definition)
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


def base_pointer(expression, base, coord):
    """D cv* to B cv*: offset 0 for a single non-virtual base, so a C cast."""
    from pcc.frontends.cpp.classes import c_class_type
    from pcc.frontends.cpp.types import ConstType
    pointee = unqualified(expression.dtype).pointee
    target = ConstType(unqualified(base)) if const_qualified(pointee) else unqualified(base)
    typename = c_ast.Typename(None, [], c_ast.PtrDecl([], c_class_type(None, target, coord), coord), coord)
    return type(expression)(c_ast.Cast(typename, expression.node, coord), PointerType(target))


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
