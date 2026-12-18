"""Complete-object destructors with owned declaration/access rules.

N4659 [class.dtor]; Itanium ABI D1 complete-object destructor encoding. There
is no D0 delete, D2 base destruction or unwind claim. A destructor is virtual
if declared so or if its base's destructor is (virtual_functions.py); the
destructor of a polymorphic class stores its own table pointer on entry.
In-class bodies use the existing completed-class external-ODR method owner.
Explicit member D1 calls share the normal-exit cleanup owner; implicit D1
synthesis, unknown effects and exception cleanup remain explicit boundaries.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type, require_complete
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

    The supported class layout has ordinary members and at most one direct
    non-virtual base. Destruction of an array uses its element type; pointer
    and reference members do not destroy the referred-to object. The child
    classes have already completed, including their own explicit or implicit
    destructor specification.
    """
    base = definition.base
    return ((base is None or subobject_destructor_nonthrowing(base.dtype))
            and all(subobject_destructor_nonthrowing(member.dtype) for member in definition.members))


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
    # Missing support for implicitly synthesized virtual D1 bodies remains a
    # separate lowering boundary in complete_class.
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
        # Empty member-name encoding is the fixed suffix 0Ev. Keep the same
        # namespace/type prefix as other members but encode complete-object D1.
        symbol.c_name = mangle_member(owner, "", ())[:-3] + "D1Ev"
    definition.destructor = symbol
    return symbol


def declaration(parser, symbol):
    """Project a concrete complete-object D1 and its non-const this parameter."""
    coord = symbol.coord
    this = Symbol("this", "value", coord, dtype=PointerType(symbol.class_owner),
                  c_name=parser._local_projection_name("this"))
    result = parser._decl(symbol.c_name, "void", coord)
    result.type = c_ast.FuncDecl(c_ast.ParamList([
        parser._decl(this.c_name, this.dtype, coord)], coord), result.type, coord)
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


def parse_destructor(parser, definition=None, *, virtual_token=None):
    parent = parser.scope
    outside = definition is None
    if outside:
        qualifier, name = _qualified_name(parser)
        target = parent.resolve_name(qualifier)
        if target is None or target.kind != "type" or not is_class_type(target.dtype):
            raise CppDiagnostic("cpp.invalid-destructor", "destructor owner must name a class", name.coord)
        owner = unqualified(target.dtype)
        require_complete(owner, name.coord)
        definition = owner.definition
        enclosing = owner.declaration_scope
        while enclosing is not None and enclosing is not parent:
            enclosing = enclosing.parent
        if enclosing is None:
            raise CppDiagnostic("cpp.member-definition-namespace", "destructor definition must be in an enclosing namespace", name.coord)
    else:
        parser._expect("~")
        name = parser._identifier()
        owner = definition.dtype
    parameter_scope, exception_specification = parse_parameters(parser, definition, name)
    specifiers = () if outside else parse_virt_specifiers(parser)
    from pcc.frontends.cpp.deleted_functions import ahead, finish
    deleted = ahead(parser)
    defaulted = not deleted and parser._peek().value == "="
    if defaulted:
        if outside:
            raise CppDiagnostic("cpp.unsupported.inline-member-functions",
                                "later destructor defaulting requires user-provided special-member semantics", name.coord)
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
    if deleted:
        if virtual_token is not None or specifiers or definition.base is not None:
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
                                   defaulted, name.coord)
    if defaulted:
        from pcc.frontends.cpp.default_destructors import defer_definition
        defer_definition(definition, symbol, parameter_scope, function_declaration, this)
        return function_declaration
    if inline_definition:
        if owner.internal_linkage:
            raise CppDiagnostic("cpp.unsupported.class-linkage",
                                "in-class destructors of internal-linkage classes require distinct definition ownership", name.coord)
        from pcc.frontends.cpp.inline_constructors import collect_body
        from pcc.frontends.cpp.inline_methods import DeferredMethod
        symbol.definition_linkage = "external_odr"
        definition.inline_methods.append(DeferredMethod(
            symbol, "void", parameter_scope, [], function_declaration, this,
            collect_body(parser), name.coord,
        ))
        return function_declaration
    if not outside:
        parser._expect(";")
        return function_declaration
    return bind_destructor_body(parser, definition, symbol, parameter_scope, function_declaration, this, name.coord)


def member_destructors(definition, scope=None, *, parser=None):
    """Select declared member D1s in construction order, without synthesis."""
    from pcc.frontends.cpp.member_initialization import requires_destruction
    selected = []
    from pcc.frontends.cpp.inheritance import base_slot
    slot = base_slot(definition)
    if slot is not None:
        # [class.dtor]/9: the base subobject is destroyed after every member.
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
    for member in definition.members:
        owner = unqualified(member.dtype)
        destructor = owner.definition.destructor if is_class_type(owner) else None
        # Even a trivial declared D1 is potentially invoked, so its access
        # and deletion constraints cannot disappear with an omitted call.
        if destructor is not None and scope is not None:
            check_usable(scope, destructor, member.coord)
        elif is_class_type(owner) and scope is not None:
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


def require_direct_cleanup_effects(symbol, coord):
    if not symbol.nonthrowing and not getattr(symbol, "closed_destruction_body", False):
        raise CppDiagnostic("cpp.unsupported.placement-constructor-effects",
                            "potentially-throwing destruction needs exception/cleanup integration", coord)


def request_body(parser, symbol, coord):
    from pcc.frontends.cpp.default_destructors import request_definition
    request_definition(parser, symbol, coord)
    from pcc.frontends.cpp.class_template_members import request_body as request_template_body
    request_template_body(parser, symbol, coord)


def _closed_destruction_body(body, cleanup_destructors, direct_helpers):
    """Prove a finite chain of bound bodies, not merely absence of throw syntax.

    Only exact cleanup-call nodes emitted by our lifetime owner may recurse
    into a previously proven D1. A direct helper must have been bound to a
    proven TU-local leaf at call selection, not guessed by emitted name.
    """
    pending = [body]
    while pending:
        node = pending.pop()
        if isinstance(node, c_ast.FuncCall):
            selected = cleanup_destructors.get(node)
            if (node not in direct_helpers
                    and (selected is None or not getattr(selected, "closed_destruction_body", False))):
                return False
        pending.extend(child for _name, child in node.children())
    return True


def _direct_member_effect_edge(caller, selected):
    owner = getattr(caller, "class_owner", None)
    return (owner is not None and getattr(selected, "class_owner", None) is owner
            and not getattr(selected, "method_virtual", False)
            and not getattr(selected, "constructor", False)
            and not getattr(selected, "destructor", False)
            and not selected.variadic and selected.template_origin is None
            and not selected.template_parameters)


def record_direct_member_effect(parser, call, selected):
    if parser.unevaluated_depth or not _direct_member_effect_edge(parser.current_function, selected):
        return
    observer = parser.lifetimes.direct_destructor_helpers
    if observer is not None and observer[0] is parser.current_function:
        observer[2][call] = selected
    member_graph = parser.direct_destruction_member_graph
    if member_graph is not None and member_graph[0] is parser.current_function:
        member_graph[1][call] = selected


def bind_direct_member_effects(symbol, body, edges):
    """Retain exact calls only if the entire emitted body has no unknown edge."""
    if _closed_destruction_body(body, {}, edges):
        symbol.direct_destruction_member_edges = tuple(edges.values())


def queue_explicit_destruction_members(parser, destructor, coord):
    members = getattr(destructor, "explicit_destruction_member_candidates", ())
    if not members:
        return False
    parser.pending_explicit_destruction_members.append((members, coord))
    return True


def resolve_explicit_destruction_members(parser):
    """No projection leaves the TU unless all recorded member bodies are proved."""
    for members, coord in parser.pending_explicit_destruction_members:
        pending = list(members)
        visited = set()
        while pending:
            member = pending.pop()
            if member in visited:
                continue
            edges = getattr(member, "direct_destruction_member_edges", None)
            if edges is None:
                raise CppDiagnostic("cpp.unsupported.placement-constructor-effects",
                                    "explicit destruction requires a bound direct member effect graph", coord)
            # A repeated identity covers a recursive edge, not an unknown
            # call. Every reachable selected body still has to be bound.
            visited.add(member)
            pending.extend(edges)


def complete_body(parser, definition, symbol, scope, this, coord, bind_body):
    """One cleanup/proof owner for parsed bodies and concretely replayed Patterns."""
    selected = member_destructors(definition, scope, parser=parser)
    previous_calls = parser.lifetimes.cleanup_destructors
    previous_helpers = parser.lifetimes.direct_destructor_helpers
    parser.lifetimes.cleanup_destructors = {}
    direct_helpers = {}
    member_helpers = {}
    if not getattr(symbol, "method_virtual", False) or getattr(symbol, "method_final", False):
        parser.lifetimes.direct_destructor_helpers = (symbol, direct_helpers, member_helpers)
    else:
        parser.lifetimes.direct_destructor_helpers = None
    parser.lifetimes.enter()
    try:
        parser.lifetimes.register_members(this, selected)
        body = bind_body()
        if definition.polymorphic:
            # [class.cdtor]/4: a derived destructor left this subobject's
            # table pointer at its own table; restore the class's before the body.
            from pcc.frontends.cpp.virtual_functions import vptr_store
            body.block_items.insert(0, vptr_store(definition, this, coord))
        body.block_items.extend(parser.lifetimes.current_cleanup(coord))
        closed = _closed_destruction_body(body, parser.lifetimes.cleanup_destructors, direct_helpers)
        if not closed and member_helpers:
            candidates = dict(direct_helpers)
            candidates.update(member_helpers)
            if _closed_destruction_body(body, parser.lifetimes.cleanup_destructors, candidates):
                # This is not a general D1 closure certificate. Only explicit
                # destruction can consume it, by registering a TU obligation.
                symbol.explicit_destruction_member_candidates = tuple(member_helpers.values())
    finally:
        parser.lifetimes.leave()
        parser.lifetimes.cleanup_destructors = previous_calls
        parser.lifetimes.direct_destructor_helpers = previous_helpers
    # The declaration's nonthrowing contract and the bound body proof
    # are different facts. Keep the proof for potentially-throwing calls
    # and other owners that still require exact effect closure.
    symbol.closed_destruction_body = closed
    from pcc.frontends.cpp.constructors import call_free_body
    symbol.closed_normal_body = call_free_body(body)
    return body


def bind_destructor_body(parser, definition, symbol, parameter_scope, declaration, this, coord):
    """Body locals die before members on both fallthrough and early return."""
    body = complete_body(
        parser, definition, symbol, parameter_scope, this, coord,
        lambda: parser._bind_function_body(
            symbol, "void", parameter_scope, [], declaration, this, definition, coord,
        ).body,
    )
    return c_ast.FuncDef(declaration, None, body, coord)
