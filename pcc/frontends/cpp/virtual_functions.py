"""Virtual functions, overriding and the primary-base table pointer.

N4659 [class.virtual], [class.abstract], [dcl.fct.spec]/1, [class.mem]/1
(pure-specifier), [class.base.init]/13, [class.cdtor]/4 and [class.dtor]/9;
Itanium C++ ABI 2.4 (the virtual pointer is at offset 0 of a dynamic class,
whose first dynamic base is the primary base sharing it) and 2.5.2 (the
primary base's virtual function pointers first, in its order, followed by
the new virtual functions in declaration order; a virtual destructor takes
the complete-object then the deleting entry).

The class that introduces dynamism projects a pointer to its virtual table
as the first C record field; a class with a primary base
shares it through the base subobject at offset 0. Each entry holds the final
overrider of its class, so a derived table has the base entries, overrider
replaced, then its own. Every declared constructor stores the class's table
after base construction and before member initialization, and every
destructor stores it on entry; calls during construction and destruction
therefore select the class's own overriders. Unqualified calls load the
callee from the table, viewed through the table type of the selected
member's class; qualified calls call the member directly.

Each translation unit that defines the class and stores its table pointer emits
one internal, read-only object with its tables (inline_functions.py drops the
others), so tables of different translation units are interchangeable but not
identical. virtual_tables.py has the tables of the other bases. A covariant
result that refers to a base at another address is a gap. Pure entries hold a
null pointer. The deleting destructor is a static function next to the table,
since a unit that has no table needs none.
"""
from copy import deepcopy

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.base_graph import virtual_bases
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ConstType, PointerType, ReferenceType, const_qualified, unqualified


VPTR_FIELD = "__pcc_cpp_vptr"
TABLE_TAG = "__pcc_cpp_vtable_"
TABLE_OBJECT = "__pcc_cpp_vtable_object_"
DELETING = "__pcc_cpp_deleting_"
COMPLETE = "__pcc_cpp_complete_destructor_"


def _unsupported(coord, detail):
    raise CppDiagnostic("cpp.unsupported.virtual-functions", detail, coord)


def primary_base(definition):
    """The dynamic direct base sharing this class's table pointer, if any. It is never a virtual one here."""
    for specifier in definition.bases:
        if not specifier.virtual and specifier.dtype.definition.dynamic:
            return specifier.dtype
    return None


def vptr_owner(dtype):
    """The class whose record holds the shared table pointer field."""
    current = unqualified(dtype)
    while True:
        base = primary_base(current.definition)
        if base is None:
            return current
        current = base


def _class_pointer(dtype, node, coord, const=False):
    from pcc.frontends.cpp.classes import c_class_type
    target = ConstType(dtype) if const else dtype
    typename = c_ast.Typename(None, [], c_ast.PtrDecl([], c_class_type(None, target, coord), coord), coord)
    return c_ast.Cast(typename, node, coord)


def _table_pointer(dtype, node, coord):
    pointee = c_ast.TypeDecl(None, ["const"], c_ast.Struct(table_tag(dtype), None, coord), coord)
    return c_ast.Cast(c_ast.Typename(None, [], c_ast.PtrDecl([], pointee, coord), coord), node, coord)


def table_tag(dtype):
    return TABLE_TAG + dtype.c_tag


def table_object(dtype):
    return TABLE_OBJECT + dtype.c_tag


def take_virtual(parser, previous):
    token = parser._expect("virtual")
    if previous is not None:
        raise CppDiagnostic("cpp.duplicate-virtual-specifier",
                            "virtual may occur only once in a declaration", token.coord)
    return token


def parse_member_specifiers(parser):
    """Parse an in-class virt-specifier-seq and pure-specifier, in that order."""
    specifiers = []
    while parser._peek().kind == "ID" and parser._peek().value in ("override", "final"):
        token = parser.cursor.take()
        if token.value in specifiers:
            raise CppDiagnostic("cpp.duplicate-virt-specifier",
                                "a virt-specifier may occur only once", token.coord)
        specifiers.append(token.value)
    pure = False
    tokens, position = parser.cursor.tokens, parser.cursor.position
    if (parser._peek().value == "=" and position + 1 < len(tokens)
            and tokens[position + 1].value == "0"):
        parser._expect("=")
        parser.cursor.take()
        pure = True
        if parser._peek().value == "{":
            raise CppDiagnostic("cpp.invalid-pure-specifier",
                                "a function definition cannot have a pure-specifier", parser._peek().coord)
    return tuple(specifiers), pure


def parse_virtual_member(parser, definition):
    """Route an in-class declaration beginning with virtual."""
    token = parser._peek()
    tokens, position = parser.cursor.tokens, parser.cursor.position
    following = tokens[position + 1] if position + 1 < len(tokens) else token
    if following.value == "~":
        parser.cursor.take()
        from pcc.frontends.cpp.destructors import parse_destructor
        return parse_destructor(parser, definition, virtual_token=token)
    if (following.value == definition.dtype.name and position + 2 < len(tokens)
            and tokens[position + 2].value == "("):
        raise CppDiagnostic("cpp.invalid-virtual", "a constructor cannot be virtual", token.coord)
    return parser._function(member_definition=definition)


def _same_signature(candidate, symbol):
    from pcc.frontends.cpp.templates import same_type
    return (len(candidate.parameters) == len(symbol.parameters)
            and all(same_type(left, right) for left, right in zip(candidate.parameters, symbol.parameters))
            and bool(getattr(candidate, "method_const", False)) == bool(getattr(symbol, "method_const", False))
            and candidate.method_ref_qualifier == symbol.method_ref_qualifier
            and candidate.variadic == symbol.variadic)


def overridden_member(definition, symbol):
    """[class.virtual]/2: the nearest base virtual function with the same signature.

    Hiding does not matter: the parameter-type-list, cv-qualification and
    name decide, through every base.
    """
    from pcc.frontends.cpp.inheritance import base_chain
    return overridden_in(base_chain(definition.dtype), symbol)


def static_override(coord):
    raise CppDiagnostic("cpp.invalid-virtual",
                        "a static member function cannot override a virtual function", coord)


def overridden_in(bases, symbol):
    for base in bases:
        group = base.definition.scope.names.get(symbol.name)
        if group is None or group.kind != "function":
            continue
        for candidate in group.overloads:
            if getattr(candidate, "method_virtual", False) and candidate.used_member is None and _same_signature(candidate, symbol):
                return candidate
    return None


def _all_overridden(definition, symbol):
    from pcc.frontends.cpp.inheritance import base_chain
    found = [overridden_in([base], symbol) for base in base_chain(definition.dtype)]
    return [other for other in found if other is not None]


def overridden_destructor(definition):
    for specifier in definition.bases:
        destructor = specifier.dtype.definition.destructor
        if getattr(destructor, "method_virtual", False):
            return destructor
    return None


def _check_final(overridden, coord):
    if getattr(overridden, "method_final", False):
        raise CppDiagnostic("cpp.override-final",
                            "'" + overridden.name + "' is final and cannot be overridden", coord)


def _check_return(definition, symbol, overridden, coord):
    """[class.virtual]/7-8: the same type, or a covariant class pointer/reference."""
    from pcc.frontends.cpp.templates import same_type
    if same_type(symbol.dtype, overridden.dtype):
        return
    derived, base = unqualified(symbol.dtype), unqualified(overridden.dtype)
    kinds = (PointerType, ReferenceType)
    if any(isinstance(derived, kind) and isinstance(base, kind) for kind in kinds):
        inner = derived.pointee if isinstance(derived, PointerType) else derived.referent
        outer = base.pointee if isinstance(base, PointerType) else base.referent
        from pcc.frontends.cpp.classes import ClassType
        from pcc.frontends.cpp.inheritance import base_accessible, is_proper_base
        if (isinstance(unqualified(inner), ClassType) and isinstance(unqualified(outer), ClassType)
                and is_proper_base(outer, inner)
                and (not const_qualified(inner) or const_qualified(outer))):
            if not base_accessible(definition.scope, inner, outer):
                raise CppDiagnostic("cpp.invalid-override-return",
                                    "covariant return requires an accessible base class", coord)
            from pcc.frontends.cpp.base_graph import route
            from pcc.frontends.cpp.virtual_tables import static_offset
            path = route(inner, outer, coord)
            if any([step.virtual for step in path]) or static_offset(inner, path):
                _unsupported(coord, "a covariant result that refers to a base at another address is not implemented")
            return
    raise CppDiagnostic("cpp.invalid-override-return",
                        "return type of overriding '" + symbol.name + "' differs from the overridden function", coord)


def declare_virtual(definition, symbol, virtual_token, specifiers, pure, coord):
    """Apply the declaration rules once the member's identity is known."""
    overridden = overridden_member(definition, symbol)
    if overridden is not None and getattr(symbol, "method_static", False):
        static_override(coord)
    if "override" in specifiers and overridden is None:
        raise CppDiagnostic("cpp.invalid-override",
                            "'" + symbol.name + "' is marked override but does not override a base member",
                            coord)
    if virtual_token is None and overridden is None:
        if pure:
            raise CppDiagnostic("cpp.invalid-pure-specifier",
                                "a pure-specifier requires a virtual function", coord)
        if specifiers:
            raise CppDiagnostic("cpp.invalid-virt-specifier",
                                "final requires a virtual function", coord)
        return
    if getattr(symbol, "method_static", False):
        raise CppDiagnostic("cpp.invalid-virtual", "a static member function cannot be virtual", coord)
    for other in _all_overridden(definition, symbol):
        _check_final(other, coord)
        _check_return(definition, symbol, other, coord)
    symbol.method_virtual = True
    symbol.method_pure = pure
    symbol.method_final = "final" in specifiers
    symbol.overridden = overridden
    definition.virtual_functions.append(symbol)


def declare_destructor(definition, symbol, declaration, virtual_token, specifiers, coord, pure=False):
    """A destructor is virtual if declared so or if a base destructor is virtual."""
    overridden = overridden_destructor(definition)
    if "override" in specifiers and overridden is None:
        raise CppDiagnostic("cpp.invalid-override",
                            "'" + symbol.name + "' is marked override but does not override a base member", coord)
    if virtual_token is None and overridden is None:
        if specifiers:
            raise CppDiagnostic("cpp.invalid-virt-specifier", "final requires a virtual function", coord)
        return
    if overridden is not None:
        _check_final(overridden, coord)
    symbol.method_virtual = True
    symbol.method_pure = pure
    symbol.method_final = "final" in specifiers
    symbol.virtual_prototype = declaration
    symbol.overridden = overridden
    definition.virtual_functions.append(symbol)


def require_concrete(dtype, coord):
    """[class.abstract]/3: no object of an abstract class is created here."""
    owner = unqualified(dtype)
    definition = getattr(owner, "definition", None)
    if definition is not None and getattr(definition, "abstract", False):
        raise CppDiagnostic("cpp.abstract-class",
                            "cannot create an object of abstract class '" + owner.name + "'", coord)


def _slot_name(index):
    return "__pcc_cpp_slot_" + str(index)


def _rename(node, name):
    while not isinstance(node, c_ast.TypeDecl):
        node = node.type
    node.declname = name


def _prototype(parser, symbol):
    """The C type of the function, whose class result can be complete only now."""
    from pcc.frontends.cpp.class_result_declarations import DeferredClassResultDeclaration
    from pcc.frontends.cpp.pending_signatures import _declaration
    prototype = getattr(symbol, "virtual_prototype", None)
    if prototype is None:  # Its signature has a member class, which is complete now but not declared to C yet.
        prototype = _declaration(parser, symbol)
    if isinstance(prototype, DeferredClassResultDeclaration):
        prototype = prototype.materialize(parser)
    result = deepcopy(prototype.type)
    if getattr(symbol, "destructor", False):
        result.args.params = result.args.params[:1]  # An entry destroys a complete object.
    return result


def _fill_type(parser, symbol, declaration, coord, *, pointer):
    """Give a C declaration the type of this function, or of a pointer to it.

    A class of the signature can be incomplete ([dcl.fct]/9). C has function
    types with incomplete structures, and nothing calls the function before the
    class is complete. The declaration then gets the type that the class needs.
    """
    from pcc.frontends.cpp.members import object_pointer_type
    from pcc.frontends.cpp.pending_signatures import when_complete

    def fill(function=None):
        function = _prototype(parser, symbol) if function is None else function
        _rename(function, declaration.name)
        declaration.type = c_ast.PtrDecl([], function, coord) if pointer else function
    if not when_complete(symbol, fill):
        parameters = [parser._decl(None, dtype, coord) for dtype in (object_pointer_type(symbol), *symbol.parameters)]
        if symbol.variadic:
            parameters.append(c_ast.EllipsisParam(coord))
        fill(c_ast.FuncDecl(c_ast.ParamList(parameters, coord), parser._decl(None, symbol.dtype, coord).type, coord))


def _awaiting_declarations(parser, definition, coord):
    """The C declarations of the functions in the tables that no declaration precedes yet."""
    from pcc.frontends.cpp.pending_signatures import _incomplete
    found = {}
    for table in definition.virtual_tables:
        for entry in table.entries:
            symbol = entry.overrider
            if not entry.deleting and not symbol.method_pure and _incomplete(symbol) is not None:
                found.setdefault(id(symbol), symbol)
    declarations = []
    for symbol in found.values():
        declaration = c_ast.Decl(symbol.c_name, [], ["static"] if symbol.internal_linkage else [], [], None, None, None,
                                 coord)
        _fill_type(parser, symbol, declaration, coord, pointer=False)
        declarations.append(declaration)
    return declarations


def entry_function(parser, entry, coord):
    """The function that destroys, or the member function, for an entry of a class that is not pure."""
    from pcc.frontends.cpp.virtual_tables import complete_destructor_name
    if entry.deleting:
        return DELETING + unqualified(entry.overrider.class_owner).c_tag
    if getattr(entry.overrider, "destructor", False):
        return complete_destructor_name(entry.overrider)
    return entry.overrider.c_name


def complete_class(parser, definition):
    """Check construction rules, then project the table type and the tables.

    Defaulted constructors are bound after completion, so a defaulted or
    implicit default constructor stores the table pointers there.
    """
    from pcc.frontends.cpp.virtual_tables import build, complete_destructor, declared, tables_from_caller
    coord, destructor = definition.dtype.coord, definition.destructor
    definition.virtual_tables = build(definition)
    definition.tables_from_caller = tables_from_caller(definition)
    entries = definition.virtual_entries = definition.virtual_tables[0].entries
    for symbol in definition.virtual_functions:
        symbol.virtual_index = next(index for index, entry in enumerate(entries) if entry.overrider is symbol)
        symbol.virtual_slot = _slot_name(symbol.virtual_index)
    if base_without_destructor(definition):
        _unsupported(coord, "the implicit virtual destructor of a derived class requires special-member synthesis")
    implicit = []
    if not definition.constructors.overloads:
        from pcc.frontends.cpp.default_constructors import declare_implicit_default_constructor
        implicit.append(declare_implicit_default_constructor(parser, definition))
    fields, functions = [], []
    for index, entry in enumerate(entries):
        field = c_ast.Decl(_slot_name(index), [], [], [], None, None, None, coord)
        _fill_type(parser, entry.overrider, field, coord, pointer=True)
        fields.append(field)
    if destructor is not None and definition.dynamic and virtual_bases(definition.dtype):
        functions.append(complete_destructor(parser, definition, destructor))
    if getattr(destructor, "method_virtual", False) and not destructor.method_pure:
        functions.append(_deleting_destructor(parser, definition, destructor))
    if not fields:
        fields.append(c_ast.Decl("empty", [], [], [], c_ast.TypeDecl(
            "empty", [], c_ast.IdentifierType(["long"], coord), coord), None, None, coord))
    table = c_ast.Decl(None, [], [], [], c_ast.Struct(table_tag(definition.dtype), fields, coord), None, None, coord)
    awaiting = _awaiting_declarations(parser, definition, coord)
    declarations, thunks = declared(parser, definition)
    return [table, *awaiting, *(deepcopy(function.decl) for function in functions), *declarations, *implicit,
            *functions, *thunks]


def _deleting_destructor(parser, definition, destructor):
    """[class.dtor]/12: destroy the complete object, then free its storage."""
    from pcc.frontends.cpp.heap_allocation import deallocator, free_after
    owner, coord = definition.dtype, definition.dtype.coord
    name = DELETING + owner.c_tag
    declaration = parser._decl(name, "void", coord)
    declaration.type = deepcopy(destructor.virtual_prototype.type)
    _rename(declaration.type, name)
    declaration.storage = ["static"]
    declaration.type.args.params = declaration.type.args.params[:1]
    this = declaration.type.args.params[0].name
    if this is None:
        raise ValueError("a destructor prototype names its object")
    try:
        deallocate = deallocator(parser, owner, False, False, coord, definition.scope)  # As in a function of the class.
    except CppDiagnostic as error:
        if error.code.startswith("cpp.unsupported") or not getattr(destructor, "defined_elsewhere", False):
            raise

        def deallocate(address, size):  # The definition of the destructor is ill-formed, so nothing gets here.
            return c_ast.FuncCall(c_ast.ID("__builtin_trap", coord), None, coord)
    body = free_after(parser, destructor, this, owner, coord, deallocate)
    return c_ast.FuncDef(declaration, None, c_ast.Compound(body, coord), coord)


def deleting_callee(destructor, this_node, coord):
    """Load the deleting destructor of the final overrider."""
    from copy import copy
    entry = copy(destructor)
    entry.virtual_slot = _slot_name(destructor.virtual_index + 1)
    return callee(entry, this_node, coord)


def base_without_destructor(definition):
    """A virtual base destructor whose derived final overrider would be implicit."""
    return definition.destructor is None and overridden_destructor(definition) is not None


def abstract(definition):
    """[class.abstract]/2: some entry's final overrider is pure."""
    if not definition.virtual_tables:
        # Before completion only the class's own declarations are known.
        return any(getattr(symbol, "method_pure", False) for symbol in definition.virtual_functions)
    return any([getattr(entry.overrider, "method_pure", False)
                for table in definition.virtual_tables for entry in table.entries])


def owns_vptr(definition):
    return definition.dynamic and primary_base(definition) is None


def vptr_field(definition):
    coord = definition.dtype.coord
    pointee = c_ast.TypeDecl(VPTR_FIELD, ["const"], c_ast.Struct(table_tag(definition.dtype), None, coord), coord)
    return c_ast.Decl(VPTR_FIELD, [], [], [], c_ast.PtrDecl([], pointee, coord), None, None, coord)


def callee(selected, this_node, coord):
    """Load the final overrider of an unqualified virtual call from the object.

    The entry is read through the table type of the selected member's class,
    whose slot has that class's final-overrider prototype.
    """
    owner = unqualified(selected.class_owner)
    root = vptr_owner(owner)
    if root is not owner:
        this_node = _class_pointer(root, this_node, coord, const=True)
    table = c_ast.StructRef(this_node, "->", c_ast.ID(VPTR_FIELD, coord), coord)
    if root is not owner:
        table = _table_pointer(owner, table, coord)
    return c_ast.StructRef(table, "->", c_ast.ID(selected.virtual_slot, coord), coord)
