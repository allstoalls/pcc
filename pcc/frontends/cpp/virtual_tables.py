"""The virtual tables of a class and of its base class subobjects.

N4659 [class.virtual], [class.mi], [class.cdtor]; Itanium C++ ABI 2.5 and 2.6.
A class has one table for itself and its primary bases, and one for each other
base class subobject with a table pointer. The entries hold the final
overriders. A function that expects another subobject than the one of the table
gets a thunk, which adjusts the object address and is a static function next to
the table.

Before the functions a table has, from the nearest to the farthest, the type,
the offset from the subobject to the start of the object, and the offsets of
the virtual bases, first those of the primary base. The offsets for calls
through a virtual base (vcall offsets) are not there, because each unit makes
the thunks for its tables. So a table of a class with virtual bases does not
have the layout of other compilers.

The constructors and destructors of a class with virtual bases have one more
parameter after the object, the address of an array of table addresses, or null
for a complete object. The caller that constructs a base subobject passes the
array for it, whose tables have the offsets of the enclosing object and the
overriders of the base class ([class.cdtor]/4). A null address also tells the
function to construct or destroy the virtual bases.
"""
from copy import deepcopy
from dataclasses import dataclass, field

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.base_graph import (
    inherited, routes, specifiers, subobject, virtual_bases,
)
from pcc.frontends.cpp.base_layout import offset
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.exception_runtime import available
from pcc.frontends.cpp.type_information import record
from pcc.frontends.cpp.types import PointerType, unqualified, with_qualifiers

# The words before the address that a table pointer holds: the type, the
# offset to the start of the object, then the offsets of virtual bases.
FIRST_BASE_OFFSET = 3
TABLES_PARAMETER = "__pcc_cpp_tables"
ARRAY_SUFFIX = "_array"


@dataclass
class Entry:
    """One table entry: the declaration that introduced it and its final overrider."""

    introducer: object
    deleting: bool
    overrider: object
    route: tuple = ()  # To the subobject of the class that declares the overrider.
    ambiguous: bool = False


@dataclass
class Table:
    """The functions of one subobject. The first table is that of the class itself."""

    route: tuple
    entries: list = field(default_factory=list)


def _copied(table, specifier):
    return Table((specifier, *table.route), [
        Entry(entry.introducer, entry.deleting, entry.overrider, (specifier, *entry.route), entry.ambiguous)
        for entry in table.entries])


def _dominates(first, second):
    """Whether the overrider of `first` overrides that of `second`."""
    target = subobject(second.route)
    return any([subobject((*first.route, *rest)) == target for rest in routes(first.overrider.class_owner)])


def _merge(known, table):
    """[class.virtual]/2: the final overriders of a shared virtual base class."""
    for index, entry in enumerate(table.entries):
        first = known.entries[index]
        if first.overrider is entry.overrider and subobject(first.route) == subobject(entry.route):
            continue
        if _dominates(entry, first):
            known.entries[index] = entry
        elif not _dominates(first, entry):
            first.ambiguous = True


def overrides(symbol, introducer):
    """Whether the member function `symbol` of a derived class overrides the function of an entry."""
    from pcc.frontends.cpp.virtual_functions import _same_signature
    if getattr(introducer, "destructor", False) or getattr(symbol, "destructor", False):
        return bool(getattr(introducer, "destructor", False)) and bool(getattr(symbol, "destructor", False))
    return symbol.name == introducer.name and _same_signature(introducer, symbol)


def build(definition):
    """The tables of a class whose bases are complete, the one of the class first."""
    from pcc.frontends.cpp.virtual_functions import primary_base
    primary, own = primary_base(definition), Table(())
    found = [own]
    for specifier in definition.bases:
        for table in specifier.dtype.definition.virtual_tables:
            copied = _copied(table, specifier)
            if not specifier.virtual and specifier.dtype is primary and not table.route:
                own.entries = copied.entries
                continue
            same = [known for known in found[1:] if subobject(known.route) == subobject(copied.route)]
            if same:
                _merge(same[0], copied)
            else:
                found.append(copied)
    for symbol in definition.virtual_functions:
        inherited = False
        for table in found:
            for entry in table.entries:
                if overrides(symbol, entry.introducer):
                    entry.overrider, entry.route, entry.ambiguous = symbol, (), False
                    inherited = inherited or table is own
        if not inherited:
            own.entries.append(Entry(symbol, False, symbol))
            if getattr(symbol, "destructor", False):
                own.entries.append(Entry(symbol, True, symbol))
    for table in found:
        for entry in table.entries:
            if entry.ambiguous:
                raise CppDiagnostic("cpp.ambiguous-overrider", "'" + entry.introducer.name
                                    + "' has more than one final overrider in '" + definition.dtype.name + "'",
                                    definition.dtype.coord)
    return found


def owner_of(definition, table):
    return unqualified(table.route[-1].dtype) if table.route else definition.dtype


def base_offset_slots(dtype):
    """The virtual base classes in the order of their offsets in the table of this class."""
    from pcc.frontends.cpp.virtual_functions import primary_base
    known = inherited(dtype)
    if known.offset_slots is None:
        primary = primary_base(unqualified(dtype).definition)
        found = [] if primary is None else base_offset_slots(primary)
        known.offset_slots = found + [base for base in known.virtual_bases if not any([item is base for item in found])]
    return known.offset_slots


class Placement:
    """Where the subobjects of a class are in an object of the class `complete`.

    `start` is the offset of the described class in that object.
    """

    def __init__(self, complete, start=0):
        self.complete, self.start = complete, start

    def offset(self, dtype, path):
        """The offset in the complete object of the subobject at the end of a route from `dtype`."""
        position, current = self.start, unqualified(dtype)
        for step in path:
            base = unqualified(step.dtype)
            if step.virtual:
                position = offset(self.complete.definition, base, virtual=True)
            else:
                position += offset(current.definition, base)
            current = base
        return position


def static_offset(derived, path):
    """The offset at the end of a route without a virtual step."""
    return Placement(None).offset(derived, path)


def _node(value, coord):
    return c_ast.Constant("int", str(value), coord) if value >= 0 else c_ast.UnaryOp(
        "-", c_ast.Constant("int", str(-value), coord), coord)


def _word(name, coord):
    return c_ast.Decl(name, [], [], [], c_ast.TypeDecl(name, [], c_ast.IdentifierType(["long"], coord), coord),
                      None, None, coord)


def _address_type(name, coord):
    void = c_ast.TypeDecl(name, ["const"], c_ast.IdentifierType(["void"], coord), coord)
    return c_ast.PtrDecl([], void, coord)


def table_member(index):
    return "table_" + str(index)


class Group:
    """The declarations of the tables of `definition` for one placement."""

    def __init__(self, parser, definition, placement, name):
        self.parser, self.definition, self.placement, self.name = parser, definition, placement, name
        self.coord = definition.dtype.coord
        self.functions, self.fields, self.values = [], [], []
        for index, table in enumerate(definition.virtual_tables):
            self._table(index, table)

    def _table(self, index, table):
        from pcc.frontends.cpp.virtual_functions import table_tag
        coord, owner = self.coord, owner_of(self.definition, table)
        here = self.placement.offset(self.definition.dtype, table.route)
        slots = base_offset_slots(owner)
        for position in reversed(range(len(slots))):
            there = offset(self.placement.complete.definition, slots[position], virtual=True)
            self.fields.append(_word("base_%d_%d" % (index, position), coord))
            self.values.append(_node(there - here, coord))
        self.fields.append(_word("top_" + str(index), coord))
        self.values.append(_node(self.placement.start - here, coord))
        name = "type_" + str(index)
        self.fields.append(c_ast.Decl(name, [], [], [], _address_type(name, coord), None, None, coord))
        if available(self.parser.types.target_triple):
            self.values.append(record(self.parser, self.definition.dtype, coord))
        else:
            self.values.append(c_ast.Constant("int", "0", coord))
        name = table_member(index)
        self.fields.append(c_ast.Decl(name, [], [], [], c_ast.TypeDecl(
            name, [], c_ast.Struct(table_tag(owner), None, coord), coord), None, None, coord))
        values = [self._function(table, owner, position, entry, here)
                  for position, entry in enumerate(table.entries)]
        self.values.append(c_ast.InitList(values or [c_ast.Constant("int", "0", coord)], coord))

    def _function(self, table, owner, position, entry, here):
        from pcc.frontends.cpp.virtual_functions import entry_function
        if entry.overrider.method_pure:
            return c_ast.Constant("int", "0", self.coord)
        there = self.placement.offset(self.definition.dtype, entry.route)
        name = entry_function(self.parser, entry, self.coord)
        if there == here:
            return c_ast.ID(name, self.coord)
        if entry.overrider.variadic:
            raise CppDiagnostic("cpp.unsupported.virtual-functions",
                                "a variadic virtual function of a base at another address is not implemented",
                                entry.overrider.coord)
        return c_ast.ID(self._thunk(owner, position, entry, name, there - here), self.coord)

    def _thunk(self, owner, position, entry, function, adjustment):
        """A function for the entry that passes the object at this distance on."""
        from pcc.frontends.cpp.class_result_abi import in_memory
        from pcc.frontends.cpp.virtual_functions import _prototype, _rename
        parser, coord = self.parser, self.coord
        name = "%s_thunk_%d" % (self.name, len(self.functions))
        slot = owner.definition.virtual_entries[position].overrider
        from pcc.frontends.cpp.pending_signatures import _incomplete
        if _incomplete(slot) is not None:
            raise CppDiagnostic("cpp.unsupported.virtual-functions",
                                "a virtual function of a base at another address with an incomplete class in its signature "
                                "is not implemented", entry.overrider.coord)
        prototype = _prototype(parser, slot)
        _rename(prototype, name)
        result = slot.dtype
        from pcc.frontends.cpp.classes import is_class_type
        this = 1 if is_class_type(result) and in_memory(result, coord) else 0
        arguments = []
        for index, parameter in enumerate(prototype.args.params if prototype.args is not None else ()):
            if parameter.name is None:
                parameter.name = "__pcc_cpp_argument_" + str(index)
                _rename(parameter.type, parameter.name)
            node = c_ast.ID(parameter.name, coord)
            if index == this:
                target = parser._scalar_type(None, PointerType(unqualified(entry.overrider.class_owner)), coord)
                node = moved(node, _node(adjustment, coord), c_ast.Typename(None, [], target, coord), coord)
            arguments.append(node)
        call = c_ast.FuncCall(c_ast.ID(function, coord), c_ast.ExprList(arguments, coord), coord)
        declaration = c_ast.Decl(name, [], ["static"], [], prototype, None, None, coord)
        body = call if getattr(slot, "destructor", False) or unqualified(result) == "void" else c_ast.Return(call, coord)
        self.functions.append(c_ast.FuncDef(declaration, None, c_ast.Compound([body], coord), coord))
        return name

    def declarations(self):
        coord, tag = self.coord, self.name + "_type"
        record = c_ast.Decl(None, [], [], [], c_ast.Struct(tag, self.fields, coord), None, None, coord)
        storage = c_ast.Decl(self.name, ["const"], ["static"], [],
                             c_ast.TypeDecl(self.name, ["const"], c_ast.Struct(tag, None, coord), coord),
                             c_ast.InitList(self.values, coord), None, coord)
        return [record, *(deepcopy(function.decl) for function in self.functions), storage], self.functions


def moved(address, distance, typename, coord):
    """`(T *)((char *)address + distance)`."""
    char = c_ast.TypeDecl(None, [], c_ast.IdentifierType(["char"], coord), coord)
    byte = c_ast.Cast(c_ast.Typename(None, [], c_ast.PtrDecl([], char, coord), coord), address, coord)
    return c_ast.Cast(typename, c_ast.BinaryOp("+", byte, distance, coord), coord)


def _table_address(name, index, coord):
    return c_ast.UnaryOp("&", c_ast.StructRef(c_ast.ID(name, coord), ".", c_ast.ID(table_member(index), coord), coord),
                         coord)


def _nested(dtype):
    """The direct bases that take an array of their own from the one of this class."""
    return [specifier for specifier in specifiers(dtype) if not specifier.virtual and virtual_bases(specifier.dtype)]


def _array_length(dtype):
    return len(unqualified(dtype).definition.virtual_tables) + sum(
        [_array_length(specifier.dtype) for specifier in _nested(dtype)])


def nested_position(dtype, base):
    """Where the array for the direct base `base` starts in that of the class."""
    position = len(unqualified(dtype).definition.virtual_tables)
    for specifier in _nested(dtype):
        if specifier.dtype is base:
            return position
        position += _array_length(specifier.dtype)
    raise ValueError("this base has no virtual base")


def _virtual_position(dtype, base):
    """Where the array for a virtual base starts, which only a complete object needs."""
    position = _array_length(dtype)
    for item in virtual_bases(dtype):
        if item is base:
            return position
        if virtual_bases(item):
            position += _array_length(item)
    raise ValueError("no virtual base of the class")


def array_name(dtype):
    from pcc.frontends.cpp.virtual_functions import table_object
    return table_object(dtype) + ARRAY_SUFFIX


def groups(parser, definition):
    """(declarations, functions) of the tables of a class and of the array for its constructors."""
    from pcc.frontends.cpp.virtual_functions import table_object
    owner, coord = definition.dtype, definition.dtype.coord
    name = table_object(owner)
    complete = Placement(owner)
    declarations, functions = Group(parser, definition, complete, name).declarations()
    if not virtual_bases(owner):
        return declarations, functions
    addresses, count = [], 0

    def add(dtype, placement, group):
        """[class.cdtor]/4: the tables that the object has while this subobject is constructed."""
        nonlocal count
        inner = unqualified(dtype).definition
        if group is None:
            count += 1
            group = name + "_during_" + str(count)
            found = Group(parser, inner, placement, group)
            more, thunks = found.declarations()
            declarations.extend(more)
            functions.extend(thunks)
        addresses.extend([_table_address(group, index, coord) for index in range(len(inner.virtual_tables))])
        for specifier in _nested(dtype):
            start = placement.offset(dtype, (specifier,))
            add(specifier.dtype, Placement(placement.complete, start), None)
    add(owner, complete, name)
    for base in virtual_bases(owner):
        if virtual_bases(base):
            add(base, Placement(owner, offset(definition, base, virtual=True)), None)
    array = array_name(owner)
    dtype = c_ast.ArrayDecl(c_ast.PtrDecl(["const"], c_ast.TypeDecl(
        array, ["const"], c_ast.IdentifierType(["void"], coord), coord), coord),
        c_ast.Constant("int", str(len(addresses)), coord), [], coord)
    declarations.append(c_ast.Decl(array, ["const"], ["static"], [], dtype, c_ast.InitList(addresses, coord), None, coord))
    return declarations, functions


def _pointer_to_tables(coord, name=None):
    """`const void *const *`."""
    void = c_ast.TypeDecl(name, ["const"], c_ast.IdentifierType(["void"], coord), coord)
    return c_ast.PtrDecl([], c_ast.PtrDecl(["const"], void, coord), coord)


def hidden_parameters(owner, coord):
    """The parameter after the object of a constructor or destructor of this class."""
    if not virtual_bases(owner):
        return []
    return [c_ast.Decl(TABLES_PARAMETER, [], [], [], _pointer_to_tables(coord, TABLES_PARAMETER), None, None, coord)]


def complete_arguments(owner, coord):
    """The argument for it from code that constructs or destroys a complete object."""
    return [c_ast.Constant("int", "0", coord)] if virtual_bases(owner) else []


def same_arguments(owner, coord):
    """The argument from a constructor that delegates to another one."""
    return [c_ast.ID(TABLES_PARAMETER, coord)] if virtual_bases(owner) else []


def _tables(owner, coord):
    """The array in a constructor or destructor: the parameter, or that of a complete object."""
    given = c_ast.ID(TABLES_PARAMETER, coord)
    return c_ast.TernaryOp(given, given, c_ast.Cast(
        c_ast.Typename(None, [], _pointer_to_tables(coord), coord), c_ast.ID(array_name(owner), coord), coord), coord)


def base_arguments(owner, base, virtual, coord):
    """The argument for the constructor or destructor of a base subobject of `*this`."""
    if not virtual_bases(base):
        return []
    position = _virtual_position(owner, base) if virtual else nested_position(owner, base)
    return [c_ast.BinaryOp("+", _tables(owner, coord), c_ast.Constant("int", str(position), coord), coord)]


def if_complete(statements, coord):
    """The statements that only the constructor or destructor of a complete object runs."""
    return c_ast.If(c_ast.UnaryOp("!", c_ast.ID(TABLES_PARAMETER, coord), coord),
                    c_ast.Compound(statements, coord), None, coord)


def _store(root, address, table, coord):
    from pcc.frontends.cpp.virtual_functions import VPTR_FIELD, _class_pointer, _table_pointer
    pointer = c_ast.StructRef(_class_pointer(root, address, coord), "->", c_ast.ID(VPTR_FIELD, coord), coord)
    return c_ast.Assignment("=", pointer, _table_pointer(root, table, coord), coord)


def use(parser, definition):
    """[basic.def.odr]/3, [class.dtor]/9: the functions that the emitted tables name need definitions.

    They are the implicit destructor and the members of a class template. A
    unit without a constructor or destructor of the class emits no table and
    can leave the class of a member incomplete, as other compilers let it.
    """
    if definition.uses_tables or parser.unevaluated_depth:
        return
    definition.uses_tables = True
    from pcc.frontends.cpp.class_template_members import request_body
    from pcc.frontends.cpp.default_destructors import request_definition
    for table in definition.virtual_tables:
        for entry in table.entries:
            selected = entry.overrider
            if entry.deleting or selected.method_pure:
                continue
            if getattr(selected, "destructor", False):
                request_definition(parser, selected, selected.coord)
            request_body(parser, selected, definition.dtype.coord, table_use=True)
    if virtual_bases(definition.dtype):  # The tables during construction name the functions of the bases.
        for specifier in definition.bases:
            use(parser, unqualified(specifier.dtype).definition)


def stores(parser, definition, this, coord):
    """[class.cdtor]/4: `*this` and its base subobjects get the tables of this class."""
    from pcc.frontends.cpp.virtual_functions import table_object, vptr_owner
    use(parser, definition)
    owner, found = definition.dtype, []
    shared = bool(virtual_bases(owner))
    array = parser._fresh_projection_name("__pcc_cpp_array_") if shared else None
    if shared:
        found.append(c_ast.Decl(array, [], [], [], _pointer_to_tables(coord, array), _tables(owner, coord), None, coord))
    for index, table in enumerate(definition.virtual_tables):
        address = c_ast.ID(this.c_name, coord)
        if table.route:
            address = subobject_address(owner, table.route, address, coord)
        value = (c_ast.ArrayRef(c_ast.ID(array, coord), c_ast.Constant("int", str(index), coord), coord) if shared
                 else _table_address(table_object(owner), index, coord))
        found.append(_store(vptr_owner(owner_of(definition, table)), address, value, coord))
    return [c_ast.Compound(found, coord)] if shared else found


def base_offset(address, owner, base, coord):
    """The distance from the object at `address` to its virtual base, from its table."""
    position = [item is base for item in base_offset_slots(owner)].index(True)
    word = c_ast.TypeDecl(None, ["const"], c_ast.IdentifierType(["long"], coord), coord)
    pointer = c_ast.PtrDecl([], c_ast.PtrDecl(["const"], word, coord), coord)
    table = c_ast.UnaryOp("*", c_ast.Cast(c_ast.Typename(None, [], pointer, coord), address, coord), coord)
    return c_ast.ArrayRef(table, c_ast.UnaryOp(
        "-", c_ast.Constant("int", str(FIRST_BASE_OFFSET + position), coord), coord), coord)


def subobject_address(derived, path, address, coord, qualified=None):
    """The address of the subobject at the end of a route from the object at `address`, which is evaluated once.

    With a virtual step `address` has to be free of effects, because the table is read through it.
    The result has the const and volatile of the type `qualified`.
    """
    from pcc.frontends.cpp.classes import c_class_type
    derived, target = unqualified(derived), unqualified(path[-1].dtype)
    pointee = target if qualified is None else with_qualifiers(target, qualified)
    typename = c_ast.Typename(None, [], c_ast.PtrDecl([], c_class_type(None, pointee, coord), coord), coord)
    last = max([index for index, step in enumerate(path) if step.virtual], default=None)
    if last is None:
        distance = static_offset(derived, path)
        if not distance:
            return c_ast.Cast(typename, address, coord)
        distance = _node(distance, coord)
    else:
        base = unqualified(path[last].dtype)
        distance = base_offset(address, derived, base, coord)
        rest = static_offset(base, path[last + 1:])
        if rest:
            distance = c_ast.BinaryOp("+", distance, _node(rest, coord), coord)
    return moved(address, distance, typename, coord)


def complete_destructor(parser, definition, destructor):
    """A function with the plain signature that destroys a complete object with virtual bases."""
    from pcc.frontends.cpp.virtual_functions import _rename
    owner, coord = definition.dtype, definition.dtype.coord
    name = complete_destructor_name(destructor)
    from pcc.frontends.cpp.destructors import declaration as declare
    declaration, this = declare(parser, destructor)
    declaration.name = name
    declaration.type.args.params = declaration.type.args.params[:1]
    _rename(declaration.type, name)
    declaration.storage = ["static"]
    call = c_ast.FuncCall(c_ast.ID(destructor.c_name, coord), c_ast.ExprList(
        [c_ast.ID(this.c_name, coord), *complete_arguments(owner, coord)], coord), coord)
    return c_ast.FuncDef(declaration, None, c_ast.Compound([call], coord), coord)


def complete_destructor_name(destructor):
    """The function that destroys a complete object, given its address alone."""
    from pcc.frontends.cpp.virtual_functions import COMPLETE
    owner = unqualified(destructor.class_owner)
    return COMPLETE + owner.c_tag if virtual_bases(owner) else destructor.c_name
