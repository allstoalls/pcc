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
parameter after the object, the address of an array of table addresses. The
caller that constructs a base subobject passes the array for it, whose tables
have the offsets of the enclosing object and the overriders of the base class
([class.cdtor]/4). The array of a complete object has a null word in front,
which tells the function to construct or destroy the virtual bases.

The unit that constructs or destroys a complete object defines its array, so a
class that is only a base of others needs none. A function that no class body
defines gets a null address instead and has the array in its own unit, since
another unit may not be able to name what the tables refer to.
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
REPEATED_STORES = 4  # So many table pointers in a row are stored in a loop.
WORD = ["long", "long"]  # Every word of a table has the size of an address, also where `long` is shorter.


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


def _extended(specifier, route):
    """A route to the same subobject from the class with this base. Only the steps from a virtual one on matter."""
    return route if any([step.virtual for step in route]) else (specifier, *route)


def _copied(table, specifier):
    return Table(_extended(specifier, table.route), [
        Entry(entry.introducer, entry.deleting, entry.overrider, _extended(specifier, entry.route), entry.ambiguous)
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
    found, known = [own], {}
    for specifier in definition.bases:
        for table in specifier.dtype.definition.virtual_tables:
            copied = _copied(table, specifier)
            if not specifier.virtual and specifier.dtype is primary and not table.route:
                own.entries = copied.entries
                continue
            first = known.setdefault(subobject(copied.route), copied)
            if first is copied:
                found.append(copied)
            else:
                _merge(first, copied)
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


def base_offset_position(dtype, base):
    """The number of this virtual base among the offsets in the table of the class."""
    known, slots = inherited(dtype), base_offset_slots(dtype)
    if known.slot_positions is None:
        known.slot_positions = {id(item): index for index, item in enumerate(slots)}
    return known.slot_positions[id(unqualified(base))]


class Placement:
    """Where the subobjects of a class are in an object of the class `complete`.

    `start` is the offset of the described class in that object.
    """

    def __init__(self, complete, start=0):
        self.complete, self.start = complete, start

    def virtual(self, base):
        """The offset of a virtual base in the complete object."""
        return offset(self.complete.definition, base, virtual=True)

    def offset(self, dtype, path):
        """The offset in the complete object of the subobject at the end of a route from `dtype`."""
        position, current = self.start, unqualified(dtype)
        for step in path:
            base = unqualified(step.dtype)
            if step.virtual:
                position = self.virtual(base)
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


def _as_word(address, coord):
    word = c_ast.TypeDecl(None, [], c_ast.IdentifierType(list(WORD), coord), coord)
    return c_ast.Cast(c_ast.Typename(None, [], word, coord), address, coord)


def _constants(name, element, length, coord, values):
    """`static const` array of this length, whose definition follows if it has no values."""
    dtype = c_ast.ArrayDecl(element, c_ast.Constant("int", str(length), coord), [], coord)
    return c_ast.Decl(name, ["const"], ["static"], [], dtype,
                      None if values is None else c_ast.InitList(values, coord), None, coord)


def _words(name, values, coord):
    """The record of tables, in which each address is a number too. A table can have many offsets."""
    word = c_ast.TypeDecl(name, ["const"], c_ast.IdentifierType(list(WORD), coord), coord)
    return _constants(name, word, len(values), coord, values)


def _addresses(name, length, coord, values=None):
    void = c_ast.TypeDecl(name, ["const"], c_ast.IdentifierType(["void"], coord), coord)
    return _constants(name, c_ast.PtrDecl(["const"], void, coord), length, coord, values)


def table_starts(definition):
    """The words in front of the first function of each table in the record of the tables."""
    known = inherited(definition)
    if known.table_starts is None:
        known.table_starts, position = [], 0
        for table in definition.virtual_tables:
            position += FIRST_BASE_OFFSET - 1 + len(base_offset_slots(owner_of(definition, table)))
            known.table_starts.append(position)
            position += max(len(table.entries), 1)
    return known.table_starts


class Group:
    """The words of the tables of `definition` for one placement, in the record `name` behind the words `before`."""

    def __init__(self, parser, definition, placement, name, before=0):
        self.parser, self.definition, self.placement, self.name = parser, definition, placement, name
        self.coord = definition.dtype.coord
        self.functions, self.values, self.before = [], [], before
        for table in definition.virtual_tables:
            self._table(table)

    def _table(self, table):
        coord, owner = self.coord, owner_of(self.definition, table)
        here = self.placement.offset(self.definition.dtype, table.route)
        distances = [self.placement.virtual(base) - here for base in reversed(base_offset_slots(owner))]
        self.values += [_node(distance, coord) for distance in [*distances, self.placement.start - here]]
        self.values.append(_as_word(record(self.parser, self.definition.dtype, coord), coord)
                           if available(self.parser.types.target_triple) else c_ast.Constant("int", "0", coord))
        self.values += [self._function(table, owner, position, entry, here)
                        for position, entry in enumerate(table.entries)] or [c_ast.Constant("int", "0", coord)]

    def _function(self, table, owner, position, entry, here):
        from pcc.frontends.cpp.virtual_functions import entry_function
        if entry.overrider.method_pure:
            return c_ast.Constant("int", "0", self.coord)
        there = self.placement.offset(self.definition.dtype, entry.route)
        name = entry_function(self.parser, entry, self.coord)
        if there == here:
            return _as_word(c_ast.ID(name, self.coord), self.coord)
        if entry.overrider.variadic:
            raise CppDiagnostic("cpp.unsupported.virtual-functions",
                                "a variadic virtual function of a base at another address is not implemented",
                                entry.overrider.coord)
        slot = owner.definition.virtual_entries[position].overrider
        key = name, there - here, slot.c_name
        thunk = self.parser.virtual_thunks.get(key)
        if thunk is None:
            thunk = self.parser.virtual_thunks[key] = self._thunk(slot, entry, name, there - here)
        return _as_word(c_ast.ID(thunk, self.coord), self.coord)

    def _thunk(self, slot, entry, function, adjustment):
        """A function for the entry that passes the object at this distance on."""
        from pcc.frontends.cpp.class_result_abi import in_memory
        from pcc.frontends.cpp.virtual_functions import _prototype, _rename
        parser, coord = self.parser, self.coord
        name = "%s_thunk_%d" % (self.name, self.before + len(self.functions))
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


def moved(address, distance, typename, coord):
    """`(T *)((char *)address + distance)`."""
    char = c_ast.TypeDecl(None, [], c_ast.IdentifierType(["char"], coord), coord)
    byte = c_ast.Cast(c_ast.Typename(None, [], c_ast.PtrDecl([], char, coord), coord), address, coord)
    return c_ast.Cast(typename, c_ast.BinaryOp("+", byte, distance, coord), coord)


def _word_address(name, position, coord):
    return c_ast.UnaryOp("&", c_ast.ArrayRef(c_ast.ID(name, coord), c_ast.Constant("int", str(position), coord), coord), coord)


class ArrayPlan:
    """Where the array of a class has those of its bases, counted from the address that its functions get."""

    def __init__(self, dtype):
        self.nested, self.virtual = {}, {}
        position = len(unqualified(dtype).definition.virtual_tables)
        for specifier in specifiers(dtype):
            # The direct bases that take an array of their own from the one of this class.
            if not specifier.virtual and virtual_bases(specifier.dtype):
                self.nested[id(unqualified(specifier.dtype))] = position
                position += array_plan(specifier.dtype).length
        self.length = position  # For a base subobject.
        for base in virtual_bases(dtype):  # Only a complete object needs theirs.
            if virtual_bases(base):
                self.virtual[id(base)] = position
                position += array_plan(base).length
        self.complete_length = position


def array_plan(dtype):
    known = inherited(dtype)
    if known.array_plan is None:
        known.array_plan = ArrayPlan(dtype)
    return known.array_plan


def array_name(dtype):
    from pcc.frontends.cpp.virtual_functions import table_object
    return table_object(dtype) + ARRAY_SUFFIX


def _complete_array(owner, coord):
    """The array of a complete object, behind its null word."""
    return c_ast.BinaryOp("+", c_ast.ID(array_name(owner), coord), c_ast.Constant("int", "1", coord), coord)


def tables_from_caller(definition):
    """Whether the class body defines each constructor and the destructor, so that their callers pass the array.

    Every unit sees the same class body, and a unit that uses such a function defines it too.
    """
    destructor = definition.destructor
    return all([getattr(constructor, "in_class_body", False) or getattr(constructor, "constructor_deleted", False)
                or not constructor.constructor_user_provided for constructor in definition.constructors.overloads]) and (
        destructor is None or getattr(destructor, "in_class_body", False) or not destructor.destructor_user_provided)


def declared(parser, definition):
    """(declarations, functions) of the tables of a complete class.

    The tables of a class with virtual bases follow at the end of a unit that needs its array (array_definitions).
    """
    from pcc.frontends.cpp.virtual_functions import table_object
    owner, coord = definition.dtype, definition.dtype.coord
    if virtual_bases(owner):
        name = array_name(owner)
        parser.virtual_table_arrays[name] = definition
        return [_addresses(name, 1 + array_plan(owner).complete_length, coord)], []
    name = table_object(owner)
    group = Group(parser, definition, Placement(owner), name)
    return [*(deepcopy(function.decl) for function in group.functions),
            _words(name, group.values, coord)], group.functions


def array_definitions(parser, definition):
    """The definition of the array of a class, behind those that it refers to and the unit does not have yet."""
    from pcc.frontends.cpp.virtual_functions import table_object
    owner, coord = definition.dtype, definition.dtype.coord
    name, values, functions, addresses = table_object(owner), [], [], [c_ast.Constant("int", "0", coord)]

    def add(dtype, start):
        """[class.cdtor]/4: the tables that the object has while this subobject is constructed."""
        inner, placement = unqualified(dtype).definition, Placement(owner, start)
        # An equal placement of the virtual bases gives equal tables, whatever the complete object is.
        key = id(inner), tuple([placement.virtual(base) - start for base in virtual_bases(dtype)])
        found = parser.virtual_table_groups.get(key)
        if found is None:
            group = Group(parser, inner, placement, name, len(functions))
            found = parser.virtual_table_groups[key] = name, len(values)
            values.extend(group.values)
            functions.extend(group.functions)
        addresses.extend([_word_address(found[0], found[1] + position, coord) for position in table_starts(inner)])
        for specifier in specifiers(dtype):
            if id(unqualified(specifier.dtype)) in array_plan(dtype).nested:
                add(specifier.dtype, placement.offset(dtype, (specifier,)))
    add(owner, 0)
    for base in virtual_bases(owner):
        if virtual_bases(base):
            add(base, offset(definition, base, virtual=True))
    return [*(deepcopy(function.decl) for function in functions),
            *([_words(name, values, coord)] if values else []),
            _addresses(array_name(owner), len(addresses), coord, addresses), *functions]


def _pointer_to_tables(coord, name=None, *, constant=True):
    """`const void *const *`, or `const void **`."""
    void = c_ast.TypeDecl(name, ["const"], c_ast.IdentifierType(["void"], coord), coord)
    return c_ast.PtrDecl([], c_ast.PtrDecl(["const"] if constant else [], void, coord), coord)


def hidden_parameters(owner, coord):
    """The parameter after the object of a constructor or destructor of this class."""
    if not virtual_bases(owner):
        return []
    return [c_ast.Decl(TABLES_PARAMETER, [], [], [], _pointer_to_tables(coord, TABLES_PARAMETER), None, None, coord)]


def complete_arguments(owner, coord):
    """The argument for it from code that constructs or destroys a complete object."""
    owner = unqualified(owner)
    if not virtual_bases(owner):
        return []
    return [_complete_array(owner, coord) if owner.definition.tables_from_caller else c_ast.Constant("int", "0", coord)]


def same_arguments(owner, coord):
    """The argument from a constructor that delegates to another one."""
    return [c_ast.ID(TABLES_PARAMETER, coord)] if virtual_bases(owner) else []


def _tables(owner, coord):
    """The array in a constructor or destructor: the parameter, or that of a complete object."""
    given = c_ast.ID(TABLES_PARAMETER, coord)
    return given if unqualified(owner).definition.tables_from_caller else c_ast.TernaryOp(
        given, c_ast.ID(TABLES_PARAMETER, coord), _complete_array(unqualified(owner), coord), coord)


def base_arguments(owner, base, virtual, coord):
    """The argument for the constructor or destructor of a base subobject of `*this`."""
    if not virtual_bases(base):
        return []
    plan = array_plan(owner)
    position = (plan.virtual if virtual else plan.nested)[id(unqualified(base))]
    return [c_ast.BinaryOp("+", _tables(owner, coord), c_ast.Constant("int", str(position), coord), coord)]


def if_complete(owner, statements, coord):
    """The statements that only the constructor or destructor of a complete object runs."""
    given = c_ast.ID(TABLES_PARAMETER, coord)
    if unqualified(owner).definition.tables_from_caller:
        given = c_ast.ArrayRef(given, c_ast.UnaryOp("-", c_ast.Constant("int", "1", coord), coord), coord)
    return c_ast.If(c_ast.UnaryOp("!", given, coord), c_ast.Compound(statements, coord), None, coord)


def _asks_for_complete(statement):
    """Whether if_complete made this statement. No other one asks for the parameter."""
    if not isinstance(statement, c_ast.If) or not isinstance(statement.cond, c_ast.UnaryOp):
        return False
    given = statement.cond.expr
    given = given.name if isinstance(given, c_ast.ArrayRef) else given
    return isinstance(given, c_ast.ID) and given.name == TABLES_PARAMETER


def joined(statements):
    """The statements with one condition for neighbours that only a complete object needs."""
    found = []
    for statement in statements:
        if found and _asks_for_complete(statement) and _asks_for_complete(found[-1]):
            found[-1].iftrue.block_items.extend(statement.iftrue.block_items)
        else:
            found.append(statement)
    return found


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


def stores(parser, definition, this, coord, *, own=False):
    """[class.cdtor]/4: `*this` and its base subobjects get the tables of this class, or only `*this` its own."""
    from pcc.frontends.cpp.virtual_functions import table_object, vptr_owner
    use(parser, definition)
    owner, found = definition.dtype, []
    shared = bool(virtual_bases(owner))
    array = parser._fresh_projection_name("__pcc_cpp_array_") if shared else None
    if shared:
        found.append(c_ast.Decl(array, [], [], [], _pointer_to_tables(coord, array), _tables(owner, coord), None, coord))
    repeated = {} if own or not shared else _repeated(definition)
    for index, table in enumerate(definition.virtual_tables[:1] if own else definition.virtual_tables):
        if index in repeated:
            if repeated[index]:
                found.append(_repeated_stores(parser, definition, index, repeated[index], this, array, coord))
            continue
        address = c_ast.ID(this.c_name, coord)
        if table.route:
            address = subobject_address(owner, table.route, address, coord)
        value = (c_ast.ArrayRef(c_ast.ID(array, coord), c_ast.Constant("int", str(index), coord), coord) if shared
                 else _word_address(table_object(owner), table_starts(definition)[index], coord))
        found.append(_store(vptr_owner(owner_of(definition, table)), address, value, coord))
    return [c_ast.Compound(found, coord)] if shared else found


def _repeated(definition):
    """The number of tables from an index on that belong to virtual bases with neighbouring offsets, and 0 for the others."""
    found, first, previous = {}, None, None
    for index, table in enumerate(definition.virtual_tables + [None]):
        position = (base_offset_position(definition.dtype, table.route[-1].dtype)
                    if table is not None and len(table.route) == 1 and table.route[0].virtual else None)
        if first is not None and position != previous + 1:
            if index - first >= REPEATED_STORES:
                found.update({item: 0 for item in range(first, index)})
                found[first] = index - first
            first = None
        if first is None and position is not None:
            first = index
        previous = position
    return found


def _repeated_stores(parser, definition, index, count, this, array, coord):
    """The same stores as those of the single tables, with the offsets from the table of `*this`."""
    left = parser._fresh_projection_name("__pcc_cpp_left_")
    base = definition.virtual_tables[index].route[-1].dtype
    address = moved(c_ast.ID(this.c_name, coord),
                    base_offset(c_ast.ID(this.c_name, coord), definition.dtype, base, coord, c_ast.ID(left, coord)),
                    c_ast.Typename(None, [], _pointer_to_tables(coord, constant=False), coord), coord)
    value = c_ast.ArrayRef(c_ast.ID(array, coord), c_ast.BinaryOp(
        "+", c_ast.Constant("int", str(index), coord), c_ast.ID(left, coord), coord), coord)
    word = c_ast.TypeDecl(left, [], c_ast.IdentifierType(list(WORD), coord), coord)
    return c_ast.Compound([
        c_ast.Decl(left, [], [], [], word, c_ast.Constant("int", str(count), coord), None, coord),
        c_ast.While(c_ast.UnaryOp("p--", c_ast.ID(left, coord), coord), c_ast.Compound(
            [c_ast.Assignment("=", c_ast.UnaryOp("*", address, coord), value, coord)], coord), coord)], coord)


def base_offset(address, owner, base, coord, following=None):
    """The distance from the object at `address` to its virtual base, from its table, or to the one `following` behind it."""
    position = base_offset_position(owner, base)
    word = c_ast.TypeDecl(None, ["const"], c_ast.IdentifierType(list(WORD), coord), coord)
    pointer = c_ast.PtrDecl([], c_ast.PtrDecl(["const"], word, coord), coord)
    table = c_ast.UnaryOp("*", c_ast.Cast(c_ast.Typename(None, [], pointer, coord), address, coord), coord)
    place = c_ast.UnaryOp("-", c_ast.Constant("int", str(FIRST_BASE_OFFSET + position), coord), coord)
    return c_ast.ArrayRef(table, place if following is None else c_ast.BinaryOp("-", place, following, coord), coord)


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
