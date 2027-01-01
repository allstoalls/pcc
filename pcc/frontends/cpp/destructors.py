"""Complete-object destructors with owned declaration/access rules.

N4659 [class.dtor]; Itanium ABI D1 complete-object destructor encoding. There
is no D0 delete, and D1 also destroys a base subobject; with virtual bases it has
a parameter for that (virtual_tables.py). A destructor is virtual
if declared so or if a base's destructor is (virtual_functions.py); the
destructor of a dynamic class stores its own table pointers on entry.
In-class bodies use the existing completed-class external-ODR method owner.
Explicit member D1 calls share the cleanup owner of lifetimes.py. A class
without a declared destructor gets one from implicit_members.py if it needs it.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import element_class, is_class_type, require_complete, require_enclosing_scope
from pcc.frontends.cpp.declarators import QualifiedName, _scope_separator
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.exception_specifications import parse_exception_specification
from pcc.frontends.cpp.members import mangle_member
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import PointerType, unqualified


def _qualified_name(parser):
    global_scope = _scope_separator(parser.cursor) is not None
    tokens = [parser._identifier()]
    while _scope_separator(parser.cursor) is not None:
        if parser._accept("~"):
            name = parser._identifier()
            return QualifiedName(tokens, global_scope), name
        tokens.append(parser._identifier())
    raise CppDiagnostic("cpp.invalid-destructor", "out-of-class destructor requires qualified ~class-name", parser._peek().coord)


def destructor_ahead(parser):
    with parser.cursor.tentative():
        try:
            _qualified_name(parser)
            return True
        except CppDiagnostic:
            return False


def parse_parameters(parser, definition, name, *, check_lowering=True):
    """The same destructor declaration rules apply to primary Patterns and D1s."""
    if name.value != definition.dtype.name:
        raise CppDiagnostic("cpp.invalid-destructor", "destructor name must match its class", name.coord)
    parent = parser.scope
    parameter_scope = Scope(definition.scope)
    parser.scope = parameter_scope
    try:
        parser._expect("(")
        params = parser._parameter_clause(check_lowering=check_lowering)
        parser._expect(")")
        if params:
            raise CppDiagnostic("cpp.destructor-parameters", "destructors take no arguments", name.coord)
        if parser._peek().value in ("const", "volatile"):
            raise CppDiagnostic("cpp.destructor-cv", "destructors cannot have cv-qualifiers", parser._peek().coord)
        exception_specification = parse_exception_specification(parser)
    finally:
        parser.scope = parent
    return parameter_scope, exception_specification


def subobject_destructor_nonthrowing(dtype):
    from pcc.frontends.cpp.types import array_type

    dtype = unqualified(dtype)
    while array_type(dtype):
        dtype = unqualified(dtype.element)
    if not is_class_type(dtype):
        return True
    return dtype.definition.destructor_nonthrowing


def implicit_exception_specification(definition):
    """[except.spec]/8: the destructor's potentially constructed subobjects.

    Destruction of an array uses its element type; pointer
    and reference members do not destroy the referred-to object. The child
    classes have already completed, including their own explicit or implicit
    destructor specification.
    """
    return all(subobject_destructor_nonthrowing(part.dtype) for part in (*definition.bases, *definition.members))


def check_override_exception_specification(overridden, nonthrowing, coord):
    if overridden is not None and overridden.nonthrowing and not nonthrowing:
        raise CppDiagnostic("cpp.looser-exception-specification",
                            "overriding destructor has a looser exception specification", coord)


def bind_exception_specification(definition):
    """Bind once, after all members, not at the destructor's source position."""
    implicit = implicit_exception_specification(definition)
    symbol = definition.destructor
    explicit = None if symbol is None else symbol.destructor_exception_specification
    nonthrowing = implicit if explicit is None else explicit
    definition.destructor_nonthrowing = nonthrowing
    if symbol is not None:
        symbol.nonthrowing = nonthrowing
    # Even an implicitly-declared destructor overrides a virtual base D1.
    from pcc.frontends.cpp.virtual_functions import overridden_destructor
    check_override_exception_specification(overridden_destructor(definition), nonthrowing,
                                           definition.dtype.coord if symbol is None else symbol.coord)


def declare_destructor(definition, name, *, encode_name=True, exception_specification=None):
    """Retain one declaration identity; primary Patterns have no concrete ABI yet."""
    if definition.destructor is not None:
        raise CppDiagnostic("cpp.redeclaration", "destructor cannot be redeclared in its class", name.coord)
    owner = definition.dtype
    symbol = Symbol("~" + owner.name, "function", name.coord, dtype="void", parameters=())
    symbol.class_owner, symbol.access = owner, definition.access
    symbol.owner = definition.scope
    symbol.destructor = True
    symbol.destructor_user_provided = True
    symbol.destructor_trivial = False
    symbol.destructor_exception_specification = exception_specification
    symbol.nonthrowing = exception_specification is True
    symbol.method_static = symbol.method_const = False
    symbol.internal_linkage = owner.internal_linkage
    if encode_name:
        symbol.c_name = mangle_member(owner, "", (), special="D1")
    definition.destructor = symbol
    return symbol


def declaration(parser, symbol):
    """Project a concrete complete-object D1 and its non-const this parameter."""
    coord = symbol.coord
    this = Symbol("this", "value", coord, dtype=PointerType(symbol.class_owner),
                  c_name=parser._local_projection_name("this"))
    result = parser._decl(symbol.c_name, "void", coord)
    from pcc.frontends.cpp.virtual_tables import hidden_parameters
    result.type = c_ast.FuncDecl(c_ast.ParamList([
        parser._decl(this.c_name, this.dtype, coord), *hidden_parameters(symbol.class_owner, coord)], coord),
        result.type, coord)
    if symbol.internal_linkage:
        result.storage = ["static"]
    return result, this


def parse_virt_specifiers(parser):
    """[class.mem]: an in-class destructor declarator may end with override/final."""
    specifiers = []
    while parser._peek().kind == "ID" and parser._peek().value in ("override", "final"):
        token = parser.cursor.take()
        if token.value in specifiers:
            raise CppDiagnostic("cpp.duplicate-virt-specifier", "a virt-specifier may occur only once", token.coord)
        specifiers.append(token.value)
    return tuple(specifiers)


def parse_destructor(parser, definition=None, *, virtual_token=None, inline=False):
    from pcc.frontends.cpp.virtual_functions import overridden_destructor
    parent = parser.scope
    outside = definition is None
    if outside:
        qualifier, name = _qualified_name(parser)
        target, accessed = parent.declarator_qualifier(qualifier)
        if target is None or target.kind != "type" or not is_class_type(target.dtype):
            raise CppDiagnostic("cpp.invalid-destructor", "destructor owner must name a class", name.coord)
        owner = unqualified(target.dtype)
        require_complete(owner, name.coord)
        definition = owner.definition
        for access in accessed:
            definition.scope.check_named_member_access(*access)
        require_enclosing_scope(parser, owner, parent, name.coord)
    else:
        parser._expect("~")
        name = parser._identifier()
        owner = definition.dtype
    parameter_scope, exception_specification = parse_parameters(parser, definition, name)
    specifiers = () if outside else parse_virt_specifiers(parser)
    from pcc.frontends.cpp.deleted_functions import ahead, finish
    deleted = ahead(parser)
    pure = (not outside and parser._peek().value == "="
            and parser.cursor.tokens[parser.cursor.position + 1].value == "0")
    if pure:
        parser.cursor.position += 2
        if virtual_token is None and overridden_destructor(definition) is None:
            raise CppDiagnostic("cpp.invalid-pure-specifier", "a pure-specifier requires a virtual function", name.coord)
        if parser._peek().value != ";":
            raise CppDiagnostic("cpp.invalid-pure-specifier",
                                "a function definition cannot have a pure-specifier", parser._peek().coord)
    defaulted = not deleted and parser._peek().value == "="
    if defaulted:
        if outside:
            from pcc.frontends.cpp.defaulted_copies import empty_body
            empty_body(parser)
            defaulted = False
        else:
            parser._expect("=")
            parser._expect("default")
            parser._expect(";")
    inline_definition = not outside and parser._peek().value == "{"
    if not outside and not defaulted and not deleted and not inline_definition and parser._peek().value != ";":
        raise CppDiagnostic("cpp.unsupported.inline-member-functions", "defaulted/deleted destructors require special-member rules", name.coord)
    if outside and not deleted and parser._peek().value != "{":
        raise CppDiagnostic("cpp.member-definition-required", "out-of-class destructor requires a body", name.coord)
    previous = definition.destructor
    if outside:
        if previous is None:
            raise CppDiagnostic("cpp.no-matching-member", "destructor definition has no matching declaration", name.coord)
        from pcc.frontends.cpp.members import take_definition
        take_definition(definition, previous, name.coord)
        if previous.defined:
            raise CppDiagnostic("cpp.redefinition", "destructor is already defined", name.coord)
        # A definition that omits the specifier uses the same implicit
        # rule as a declaration; it does not erase a previous explicit one.
        nonthrowing = (implicit_exception_specification(definition)
                       if exception_specification is None else exception_specification)
        if nonthrowing != previous.nonthrowing:
            raise CppDiagnostic("cpp.conflicting-exception-specification",
                                "destructor definition has a different exception specification", name.coord)
        symbol = previous
        symbol.defined = True
    else:
        symbol = declare_destructor(definition, name, exception_specification=exception_specification)
        symbol.explicit_inline, symbol.in_class_body = inline, inline_definition
    if deleted:
        overridden = overridden_destructor(definition)
        if overridden is not None and not getattr(overridden, "destructor_deleted", False):  # [class.virtual]/16
            raise CppDiagnostic("cpp.invalid-override",
                                "a deleted destructor cannot override one that is not deleted", name.coord)
        if virtual_token is not None or specifiers or overridden is not None:
            raise CppDiagnostic("cpp.unsupported.inline-member-functions",
                                "a deleted destructor of this class is not implemented", name.coord)
        finish(parser, symbol, name.coord, redeclaration=outside)
        symbol.destructor_user_provided, symbol.destructor_deleted = False, True
        return None
    parser.function_projection_names.add(symbol.c_name)
    function_declaration, this = declaration(parser, symbol)
    if not outside:
        from pcc.frontends.cpp.virtual_functions import declare_destructor as declare_virtual_destructor
        declare_virtual_destructor(definition, symbol, function_declaration, virtual_token, specifiers,
                                   name.coord, pure)
    if defaulted:
        from pcc.frontends.cpp.default_destructors import defer_definition
        defer_definition(definition, symbol, parameter_scope, function_declaration, this)
        return function_declaration
    if inline_definition:
        from pcc.frontends.cpp.inline_methods import DeferredMethod, add_definition, own_definition
        from pcc.frontends.cpp.inline_constructors import collect_body
        own_definition(symbol)
        add_definition(parser, definition, DeferredMethod(
            symbol, "void", parameter_scope, [], function_declaration, this,
            collect_body(parser), name.coord,
        ))
        return function_declaration
    if not outside:
        parser._expect(";")
        symbol.defined_elsewhere = True  # Until a definition outside the class follows.
        return function_declaration
    if parser.kept_definition is not None:
        from pcc.frontends.cpp.outside_members import keep_function
        return keep_function(parser, symbol, "void", parameter_scope, [], function_declaration, this, name.coord)
    from pcc.frontends.cpp.inline_methods import define_outside
    define_outside(parser, symbol, function_declaration, inline, name.coord)
    return bind_destructor_body(parser, definition, symbol, parameter_scope, function_declaration, this, name.coord)


def member_destructors(definition, scope=None, *, parser=None):
    """Select declared member D1s in construction order, without synthesis."""
    from pcc.frontends.cpp.member_initialization import requires_destruction
    selected = []
    from pcc.frontends.cpp.inheritance import base_slots
    for slot in base_slots(definition):
        # [class.dtor]/9: the base subobjects are destroyed after every member, the virtual ones last.
        base_definition = slot.dtype.definition
        destructor = base_definition.destructor
        if destructor is not None and scope is not None:
            # Named from the derived class: its implicit object is the derived this.
            scope.check_named_member_access(destructor, slot.coord)
            from pcc.frontends.cpp.default_destructors import require_usable
            require_usable(destructor, slot.coord)
        elif scope is not None:
            from pcc.frontends.cpp.default_destructors import require_implicit_usable
            require_implicit_usable(base_definition, slot.coord)
        if requires_destruction(slot.dtype):
            if destructor is None:
                raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                                    "implicit base destruction requires special-member synthesis", slot.coord)
            if parser is not None:
                request_body(parser, destructor, slot.coord)
            selected.append((slot, destructor))
    from pcc.frontends.cpp.variant_members import destroyed
    for member in destroyed(definition):
        owner = element_class(member.dtype)
        destructor = owner.definition.destructor if owner is not None else None
        # Even a trivial declared D1 is potentially invoked, so its access
        # and deletion constraints cannot disappear with an omitted call.
        if destructor is not None and scope is not None:
            check_usable(scope, destructor, member.coord)
        elif owner is not None and scope is not None:
            from pcc.frontends.cpp.default_destructors import require_implicit_usable
            require_implicit_usable(owner.definition, member.coord)
        if not requires_destruction(member.dtype):
            continue
        if destructor is None:
            raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                                "implicit member destruction requires special-member synthesis", member.coord)
        if parser is not None:
            request_body(parser, destructor, member.coord)
        selected.append((member, destructor))
    return selected


def check_usable(scope, symbol, coord):
    scope.check_member_access(symbol, coord)
    from pcc.frontends.cpp.default_destructors import require_usable
    require_usable(symbol, coord)


def request_body(parser, symbol, coord):
    from pcc.frontends.cpp.default_destructors import request_definition
    request_definition(parser, symbol, coord)
    from pcc.frontends.cpp.class_template_members import request_body as request_template_body
    request_template_body(parser, symbol, coord)


def complete_body(parser, definition, symbol, scope, this, coord, bind_body):
    """Parsed bodies and replayed Patterns both destroy the members and the base here."""
    from pcc.frontends.cpp.exceptions import declare_nonthrowing
    selected = member_destructors(definition, scope, parser=parser)
    declare_nonthrowing(parser, symbol)
    if getattr(symbol, "method_virtual", False):  # [class.dtor]/13, as if for `delete this`.
        from pcc.frontends.cpp.heap_allocation import deallocator
        deallocator(parser, definition.dtype, False, False, coord, definition.scope)
    parser.lifetimes.enter()
    try:
        regions = parser.lifetimes.register_members(parser, this, selected, coord)
        body = bind_body()
        if definition.dynamic:
            # [class.cdtor]/4: a derived destructor left the table pointers of
            # this subobject at its own tables; restore the class's before the body.
            from pcc.frontends.cpp.virtual_tables import stores
            body.block_items[:0] = stores(parser, definition, this, coord)
        body.block_items[:0] = regions
        from pcc.frontends.cpp.virtual_tables import joined
        body.block_items.extend(joined(parser.lifetimes.current_cleanup(coord)))
    finally:
        parser.lifetimes.leave()
    return body


def bind_destructor_body(parser, definition, symbol, parameter_scope, declaration, this, coord):
    """Body locals die before members on both fallthrough and early return."""
    body = complete_body(
        parser, definition, symbol, parameter_scope, this, coord,
        lambda: parser._bind_function_body(
            symbol, "void", parameter_scope, [], declaration, this, definition, coord,
        ).body,
    )
    return parser.lowered.define(symbol, c_ast.FuncDef(declaration, None, body, coord))
