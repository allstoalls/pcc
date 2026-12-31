"""Constant evaluation of lowered C++ code.

N4659 [expr.const]/2, [dcl.constexpr]. The parser lowers each function to C
declarations, statements and expressions with explicit conversions, constructor
calls and temporary objects. This module runs that code for a constant
expression, so loops, assignments, class objects, arrays and pointers follow
the one lowering that the compiled program uses.

An object is a set of scalar cells at the offsets of the target's layout. A
read has to name a cell of the same type that something stored: an object
without a value, the inactive member of a union and a pointer past the end are
no constants. An evaluation can change only the objects that it creates. Of the
other objects it reads those that are constexpr, or const with an integral
type and a constant initializer.

`NotConstant` means that the rules forbid the operation in a constant
expression. `Unmodeled` means that this module does not know: exceptions that
are caught, allocation, virtual calls, `goto`, member pointers and most builtin
functions.
"""
import sys

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import floating_constants
from pcc.frontends.cpp.constants import (
    KNOWN, NOT_CONSTANT, POINTER, ConstantFact, binary_fact, converted_fact, floating, known, unary_fact,
)
from pcc.frontends.cpp.floating_constants import FLOATING
from pcc.frontends.cpp.types import (
    ArrayType, FunctionType, MemberPointerType, PointerType, VolatileType, array_type, c_type_names, function_type, pointer_type,
    unqualified, volatile_qualified,
)

# [implimits] recommends 512 nested calls and 1048576 evaluated subexpressions. The evaluator uses the host stack.
# A step is a statement of the lowered code, which has up to three for one of the source: Clang's limit of
# 1048576 source statements has to fit.
MAX_DEPTH = 512  # Annex B.
FRAMES = 16  # The Python calls that one nested call and its expressions take.
MAX_STEPS = 1 << 22

_BREAK, _CONTINUE, _RETURN = "break", "continue", "return"
_CHARACTERS = ("char", "signed char", "unsigned char")


class NotConstant(Exception):
    """An operation that no constant expression can have."""

    def __init__(self, reason, coord=None):
        self.reason, self.coord = reason, coord


def _holds_label(node):
    """Whether a label of the switch around this statement is in it."""
    if isinstance(node, (c_ast.Case, c_ast.Default)):
        return True
    return not isinstance(node, (c_ast.Switch, c_ast.Decl)) and any(_holds_label(child) for _, child in node.children())


class Unmodeled(Exception):
    """An operation whose rules this module does not have."""

    def __init__(self, reason, coord=None):
        self.reason, self.coord = reason, coord


class Memory:
    """One object: scalar cells by offset, and the ranges that were filled with zeros."""

    def __init__(self, name, size, symbol=None, local=False):
        self.name, self.size, self.symbol = name, size, symbol
        self.local = local  # The evaluation that created the object can change it.
        self.readable = local
        self.alive = True
        self.cells = {}
        self.zeros = []
        self.text = None  # The C literal, for the array of a string literal.
        self.initializer = None  # The C initializer of an object of the unit.

    def clear(self, start, end):
        """Forget what the object holds in this range."""
        for key in [key for key in self.cells if start <= key[0] < end]:
            del self.cells[key]
        kept = []
        for low, high in self.zeros:
            if high <= start or low >= end:
                kept.append((low, high))
                continue
            if low < start:
                kept.append((low, start))
            if high > end:
                kept.append((end, high))
        self.zeros = kept


class Place:
    """An address: an offset in an object, and the range of the array or object that arithmetic can reach."""

    def __init__(self, memory, offset, low, high):
        self.memory, self.offset, self.low, self.high = memory, offset, low, high


class FunctionPlace:
    """The address of a function."""

    def __init__(self, name):
        self.name = name


class TablePlace:
    """The address of a virtual table, which only the C expression `node` names."""

    def __init__(self, node):
        self.node = node


# The records of virtual tables (virtual_tables.py). No constant expression of C++17 reads one.
_TABLE = "virtual table"


class Field:
    """A member of a lowered record."""

    def __init__(self, dtype, offset, bit=None, storage=None):
        self.dtype, self.offset = dtype, offset
        self.bit = bit  # (first bit, width) of a bit-field in the unit at `offset`.
        self.storage = storage  # The length of the array of bytes that the record has for a base.


class Aggregate:
    """The value of a class object: its cells relative to its start."""

    def __init__(self, dtype, size, cells, zeros):
        self.dtype, self.size, self.cells, self.zeros = dtype, size, cells, zeros


def _same_storage(first, second):
    """Whether C gives two scalar types one representation and the program can read one as the other."""
    first, second = unqualified(first), unqualified(second)
    if isinstance(first, PointerType) or isinstance(second, PointerType):
        return isinstance(first, PointerType) and isinstance(second, PointerType)
    return first == second


# The record of each pointer to a member function (member_pointers.py). Its class makes no difference here.
_MEMBER_FUNCTION = MemberPointerType(None, FunctionType("void", ()))


def _is_record(dtype):
    from pcc.frontends.cpp.classes import is_class_type
    return is_class_type(dtype) or dtype is _MEMBER_FUNCTION


# The method of the evaluator for each kind of expression.
_VALUES = {
    c_ast.Constant: "_literal", c_ast.ID: "_read", c_ast.StructRef: "_read", c_ast.ArrayRef: "_read",
    c_ast.CompoundLiteral: "_read", c_ast.Cast: "_cast", c_ast.BinaryOp: "_binary", c_ast.UnaryOp: "_unary",
    c_ast.FuncCall: "_call", c_ast.StmtExpr: "_statement_expression", c_ast.Assignment: "_assign",
    c_ast.TernaryOp: "_selected", c_ast.ExprList: "_sequence",
}


class Evaluator:
    """One constant evaluation in a translation unit."""

    def __init__(self, parser):
        self.parser = parser
        self.types = parser.types
        self.unit = parser.lowered
        self.steps = 0
        self.depth = 0
        self.scopes = [{}]
        self.storage = {}  # The declarations of the temporary objects of a full-expression.
        self.returned = None
        self.result_type = None

    # Types

    def _type(self, node):
        """The type that a C declarator names."""
        cached = self.unit.types.get(id(node))
        if cached is not None and cached[0] is node:
            return cached[1]
        dtype = self._declared(node)
        self.unit.types[id(node)] = (node, dtype)
        return dtype

    def _declared(self, node):
        if isinstance(node, (c_ast.Typename, c_ast.Decl)):
            return self._type(node.type)
        if isinstance(node, c_ast.TypeDecl):
            dtype = self._type(node.type)
            return VolatileType(dtype) if "volatile" in (node.quals or ()) else dtype
        if isinstance(node, c_ast.IdentifierType):
            name = " ".join(node.names)
            return "bool" if name == "_Bool" else "__fp16" if name == "_Float16" else name
        if isinstance(node, c_ast.PtrDecl):
            dtype = PointerType(self._type(node.type))
            return VolatileType(dtype) if "volatile" in (node.quals or ()) else dtype
        if isinstance(node, c_ast.ArrayDecl):
            element = self._type(node.type)
            if node.dim is None:
                return ArrayType(element, None)
            return ArrayType(element, self._integer(self.value(node.dim), node.coord))
        if isinstance(node, (c_ast.Struct, c_ast.Union)):
            from pcc.frontends.cpp.member_pointers import RECORD
            from pcc.frontends.cpp.virtual_functions import TABLE_TAG
            if (node.name or "").startswith(TABLE_TAG):
                return _TABLE
            dtype = _MEMBER_FUNCTION if node.name == RECORD else self.unit.records.get(node.name)
            if dtype is None:
                raise Unmodeled("this record has no modeled layout", node.coord)
            return dtype
        if isinstance(node, c_ast.FuncDecl):
            return FunctionType("void", ())
        raise Unmodeled("this type is not modeled in constant expressions", getattr(node, "coord", None))

    def _size(self, dtype, coord):
        key = dtype if isinstance(dtype, str) else "pointer" if isinstance(dtype, PointerType) else None
        found = None if key is None else self.unit.sizes.get(key)
        if found is None:
            from pcc.frontends.cpp.size_queries import object_layout
            found = object_layout(dtype, self.types, coord).size
            if key is not None:
                self.unit.sizes[key] = found
        return found

    def _fields(self, dtype, coord):
        """The members of a record by their C names, in the order of the declaration."""
        dtype = unqualified(dtype)
        found = self.unit.fields.get(dtype)
        if found is not None:
            return found
        if dtype is _MEMBER_FUNCTION:
            size = self._size(PointerType("void"), coord)
            self.unit.fields[dtype] = {"function": Field(PointerType("void"), 0), "adjustment": Field("long", size)}
            return self.unit.fields[dtype]
        from pcc.frontends.cpp.base_layout import record
        from pcc.frontends.cpp.classes import is_class_type
        from pcc.frontends.cpp.types import ReferenceType
        from pcc.frontends.cpp.virtual_functions import VPTR_FIELD, owns_vptr
        if not is_class_type(dtype) or dtype.definition is None:
            raise Unmodeled("a member of this type is not modeled", coord)
        definition, fields = dtype.definition, {}
        if owns_vptr(definition):
            fields[VPTR_FIELD] = Field(PointerType(_TABLE), 0)
        if dtype.is_union:
            offsets = [0] * len(definition.members)
            bits = [(0, member.bit_width) if member.bit_width else None for member in definition.members]
        else:
            laid_out = record(dtype, self.types, coord)
            offsets, bits = laid_out.members, laid_out.bits
            for item in laid_out.bases:
                if not item.virtual and item.name is not None:
                    fields[item.name] = Field(item.dtype, item.offset, storage=item.size if item.opaque else None)
        for member, offset, bit in zip(definition.members, offsets, bits):
            declared = member.dtype
            if isinstance(unqualified(declared), ReferenceType):
                declared = PointerType(unqualified(declared).referent)
            fields[member.c_name] = Field(self._stored(declared), offset, bit)
        self.unit.fields[dtype] = fields
        return fields

    def _stored(self, dtype):
        """The type of the C object for a C++ type: an enumeration has its underlying type."""
        if array_type(dtype):
            plain = unqualified(dtype)
            return ArrayType(self._stored(plain.element), plain.bound)
        volatile, dtype = volatile_qualified(dtype), unqualified(dtype)
        from pcc.frontends.cpp.classes import is_class_type
        if not (is_class_type(dtype) or isinstance(dtype, (PointerType, FunctionType))):
            if dtype == "nullptr":
                dtype = PointerType("void")
            elif isinstance(dtype, MemberPointerType):
                dtype = _MEMBER_FUNCTION if function_type(dtype.function) else "long"
            elif getattr(dtype, "underlying", None) is not None or isinstance(dtype, str):
                name = " ".join(c_type_names(dtype))
                dtype = "bool" if name == "_Bool" else "__fp16" if name == "_Float16" else name
            else:
                raise Unmodeled("this member type is not modeled in constant expressions")
        return VolatileType(dtype) if volatile else dtype

    # Objects

    def _new(self, name, dtype, coord):
        return Memory(name, self._size(dtype, coord), local=True)

    def whole(self, memory):
        return Place(memory, 0, 0, memory.size)

    def _check(self, place, size, coord):
        if place is None:
            raise NotConstant("access through a null pointer", coord)
        if isinstance(place, FunctionPlace):
            raise NotConstant("access to a function as an object", coord)
        if isinstance(place, TablePlace):
            raise NotConstant("a virtual call", coord)
        if not place.memory.alive:
            raise NotConstant("access to an object after its lifetime", coord)
        if place.offset < place.low or place.offset + size > place.high:
            raise NotConstant("access outside the bounds of an object", coord)

    def load(self, place, dtype, coord, bit=None):
        """[conv.lval]: the value of the object at `place`."""
        if isinstance(dtype, str) and isinstance(place, Place) and place.memory.readable:
            self._check(place, self._size(dtype, coord), coord)
            cell = place.memory.cells.get((place.offset, bit))
            if cell is not None and cell.dtype == dtype:
                return cell
        if volatile_qualified(dtype):
            raise NotConstant("read of a volatile object", coord)
        plain = unqualified(dtype)
        size = self._size(plain, coord)
        self._check(place, size, coord)
        memory = place.memory
        if not memory.readable:
            self.unit.fill(self, memory, coord)
        if _is_record(plain):
            start, end = place.offset, place.offset + size
            cells = {(key[0] - start, key[1]): cell for key, cell in memory.cells.items() if start <= key[0] < end}
            zeros = [(max(low, start) - start, min(high, end) - start)
                     for low, high in memory.zeros if low < end and high > start]
            return Aggregate(plain, size, cells, zeros)
        cell = memory.cells.get((place.offset, bit))
        if cell is None:
            if any([low <= place.offset and place.offset + size <= high for low, high in memory.zeros]):
                return self.zero(plain, coord)
            raise NotConstant("read of an object without a value", coord)
        if not _same_storage(cell.dtype, plain):
            both = self.types.integral(cell.dtype) and self.types.integral(plain)
            if both and self.types.width(cell.dtype) == self.types.width(plain) and "bool" not in (cell.dtype, plain):
                # [basic.lval]/8: the signed and the unsigned type of one width can name one object.
                return converted_fact(cell, plain, self.types, coord)
            raise NotConstant("read of an object through another type", coord)
        return cell if not pointer_type(plain) else ConstantFact(POINTER, plain, cell.value, coord=coord)

    def zero(self, dtype, coord):
        plain = unqualified(dtype)
        if pointer_type(plain):
            return ConstantFact(POINTER, plain, None, coord=coord)
        return converted_fact(known("int", 0, coord), plain, self.types, coord)

    def store(self, place, dtype, value, coord, bit=None):
        plain = unqualified(dtype)
        size = self._size(plain, coord)
        self._check(place, size, coord)
        memory = place.memory
        if not memory.local:
            raise NotConstant("change of an object that the evaluation did not create", coord)
        if isinstance(value, Aggregate):
            if value.size != size:
                raise Unmodeled("a copy between different records is not modeled", coord)
            memory.clear(place.offset, place.offset + size)
            for key, cell in value.cells.items():
                memory.cells[(key[0] + place.offset, key[1])] = cell
            memory.zeros.extend([(low + place.offset, high + place.offset) for low, high in value.zeros])
            return value
        value = self.converted(value, plain, coord)
        if bit is None and size == memory.size:
            memory.cells.clear()
        elif bit is None:
            for key in [key for key in memory.cells
                        if place.offset <= key[0] + (key[1][0] // 8 if key[1] else 0) < place.offset + size]:
                del memory.cells[key]
        elif plain != "bool" and value.status == KNOWN:
            # [conv.integral]/3: what the bit-field can hold.
            held = value.value & (1 << bit[1]) - 1
            if held >> bit[1] - 1 and not self.types.unsigned(plain):
                held -= 1 << bit[1]
            value = known(plain, held, coord)
        memory.cells[(place.offset, bit)] = value
        return value

    # Values

    def _proved(self, fact, coord):
        if fact.status in (KNOWN, FLOATING, POINTER):
            return fact
        error = NotConstant if fact.status == NOT_CONSTANT else Unmodeled
        raise error(fact.reason, fact.coord if fact.coord is not None else coord)

    def _integer(self, value, coord):
        if not isinstance(value, ConstantFact) or value.status != KNOWN:
            raise Unmodeled("an integral value is not modeled here", coord)
        return value.value

    def converted(self, value, dtype, coord):
        """The implicit or explicit conversion of a scalar value in C."""
        plain = unqualified(dtype)
        if plain == "void":
            return None
        if isinstance(value, Aggregate):
            if value.dtype is plain:
                return value
            raise Unmodeled("a conversion of a class value is not modeled", coord)
        if value is None:
            raise Unmodeled("a void expression has no value", coord)
        if value.status in (KNOWN, FLOATING) and isinstance(plain, str) and value.dtype == plain:
            return value
        if value.status == POINTER:
            if plain == "bool":
                return known("bool", int(value.value is not None), coord)
            if isinstance(plain, PointerType):
                return self._pointer(value, plain, coord)
            raise NotConstant("conversion of a pointer to an integer", coord)
        if isinstance(plain, PointerType):
            if value.status == KNOWN and value.value == 0:
                return ConstantFact(POINTER, plain, None, coord=coord)
            raise NotConstant("conversion of an integer to a pointer", coord)
        return self._proved(converted_fact(value, plain, self.types, coord), coord)

    def _pointer(self, value, dtype, coord):
        place, target = value.value, unqualified(dtype.pointee)
        from pcc.frontends.cpp.classes import is_class_type
        if isinstance(place, Place) and is_class_type(target) and target.complete:
            source = unqualified(value.dtype.pointee) if isinstance(value.dtype, PointerType) else "void"
            if is_class_type(source) and source is not target:
                # A base class subobject, or the object around one.
                end = min(place.offset + self._size(target, coord), place.memory.size)
                place = Place(place.memory, place.offset, place.offset, end)
        return ConstantFact(POINTER, dtype, place, coord=coord)

    def truth(self, node):
        value = self.value(node)
        if isinstance(value, ConstantFact) and value.status == POINTER:
            return value.value is not None
        return bool(self.converted(value, "bool", node.coord).value)

    def value(self, node):
        """The value of an expression: a fact, an Aggregate, or None for void."""
        method = _VALUES.get(type(node))
        if method is None:
            raise Unmodeled("this expression is not modeled in constant expressions", getattr(node, "coord", None))
        return getattr(self, method)(node)

    def _cast(self, node):
        dtype = self._type(node.to_type)
        if isinstance(dtype, PointerType) and dtype.pointee == _TABLE:
            return ConstantFact(POINTER, dtype, TablePlace(node), coord=node.coord)
        return self.converted(self.value(node.expr), dtype, node.coord)

    def _selected(self, node):
        return self.value(node.iftrue if self.truth(node.cond) else node.iffalse)

    def _sequence(self, node):
        result = None
        for item in node.exprs:
            result = self.value(item)
        return result

    def _literal(self, node):
        coord = node.coord
        if node.type == "int":
            name, _spelling, number = self.types.integer_literal_info(node.value)
            return known(name, number, coord)
        if node.type == "float":
            name = {"f": "float", "l": "long double"}.get(node.value[-1:].lower(), "double")
            if node.value[:2].lower() == "0x" and "p" not in node.value.lower():
                raise Unmodeled("this floating literal is not modeled", coord)
            return self._proved(floating(name, floating_constants.literal(node.value, name, self.types), coord), coord)
        if node.type in ("string", "wstring"):
            place, dtype = self._string(node)
            return ConstantFact(POINTER, PointerType(dtype.element), place, coord=coord)
        raise Unmodeled("this literal is not modeled in constant expressions", coord)

    def _string(self, node):
        """The array object of a string literal."""
        memory = self.unit.strings.get(id(node))
        if memory is None or memory.text is not node:
            from pcc.frontends.cpp.string_literals import decode
            if node.type != "string":
                raise Unmodeled("a wide string literal is not modeled in constant expressions", node.coord)
            memory = Memory("a string literal", 0)
            memory.text, memory.readable = node, True
            for data in bytes(decode(node.value, node.coord)) + b"\0":
                value = converted_fact(known("int", data), "char", self.types, node.coord)
                memory.cells[(memory.size, None)] = value
                memory.size += 1
            self.unit.strings[id(node)] = memory
        return self.whole(memory), ArrayType("char", memory.size)

    def _read(self, node):
        place, dtype, bit = self.place(node)
        plain = unqualified(dtype)
        if array_type(plain):
            size = self._size(plain, node.coord) if plain.bound is not None else place.high - place.offset
            decayed = Place(place.memory, place.offset, place.offset, place.offset + size)
            return ConstantFact(POINTER, PointerType(plain.element), decayed, coord=node.coord)
        if function_type(plain):
            return ConstantFact(POINTER, PointerType(plain), place, coord=node.coord)
        return self.load(place, dtype, node.coord, bit)

    def _materialized(self, node):
        """A temporary object that holds the value of a class expression."""
        value = self.value(node)
        if not isinstance(value, Aggregate):
            raise Unmodeled("this lvalue is not modeled in constant expressions", node.coord)
        memory = self._new("a temporary object", value.dtype, node.coord)
        self.store(self.whole(memory), value.dtype, value, node.coord)
        return self.whole(memory), value.dtype, None

    def place(self, node):
        """(place, type, bit) of an lvalue."""
        coord = getattr(node, "coord", None)
        if isinstance(node, c_ast.ID):
            for index in range(len(self.scopes) - 1, -1, -1):
                found = self.scopes[index].get(node.name)
                if found is not None:
                    return Place(found[0], 0, 0, found[0].size), found[1], None
            if node.name in self.storage:
                dtype = self._type(self.storage.pop(node.name).type)
                memory = self._new("a temporary object", dtype, coord)
                self.scopes[0][node.name] = memory, dtype
                return self.whole(memory), dtype, None
            if self.unit.function(node.name) is not None:
                return FunctionPlace(node.name), FunctionType("void", ()), None
            return self.unit.object(self, node.name, coord)
        if isinstance(node, c_ast.StructRef):
            if node.type == "->":
                value = self.value(node.name)
                place, dtype = self._target(value, coord)
                if isinstance(place, TablePlace):
                    raise NotConstant("a virtual call", coord)
            else:
                place, dtype, _bit = self.place(node.name)
            field = self._fields(dtype, coord).get(node.field.name)
            if field is None:
                raise Unmodeled("this member is not modeled in constant expressions", coord)
            if place is None:
                raise NotConstant("member of a null pointer", coord)
            start = place.offset + field.offset
            return Place(place.memory, start, start, start + self._size(field.dtype, coord)), field.dtype, field.bit
        if isinstance(node, c_ast.UnaryOp) and node.op == "*":
            place, dtype = self._target(self.value(node.expr), coord)
            return place, dtype, None
        if isinstance(node, c_ast.ArrayRef):
            moved = self._moved(self.value(node.name), self._integer(self.value(node.subscript), coord), coord)
            place, dtype = self._target(moved, coord)
            return place, dtype, None
        if isinstance(node, c_ast.Constant) and node.type in ("string", "wstring"):
            place, dtype = self._string(node)
            return place, dtype, None
        if isinstance(node, c_ast.CompoundLiteral):
            dtype = self._type(node.type)
            memory = self._new("a compound literal", dtype, coord)
            self.initialize(self.whole(memory), dtype, node.init, coord)
            return self.whole(memory), dtype, None
        if isinstance(node, c_ast.TernaryOp):
            return self.place(node.iftrue if self.truth(node.cond) else node.iffalse)
        return self._materialized(node)

    def _target(self, value, coord):
        """The object or function that a pointer denotes."""
        if not isinstance(value, ConstantFact) or value.status != POINTER or not isinstance(value.dtype, PointerType):
            raise Unmodeled("this pointer is not modeled in constant expressions", coord)
        if value.value is None:
            raise NotConstant("dereference of a null pointer", coord)
        return value.value, value.dtype.pointee

    def _moved(self, value, count, coord):
        """[expr.add]/4: pointer arithmetic inside one array."""
        if value.status == POINTER and value.value is None and count == 0:
            return value
        place, pointee = self._target(value, coord)
        if isinstance(place, FunctionPlace):
            raise NotConstant("arithmetic on a function pointer", coord)
        offset = place.offset + count * self._size(pointee, coord)
        if not place.low <= offset <= place.high:
            raise NotConstant("pointer arithmetic outside an array", coord)
        return ConstantFact(POINTER, value.dtype, Place(place.memory, offset, place.low, place.high), coord=coord)

    def _unary(self, node):
        operator, coord = node.op, node.coord
        if operator == "*":
            return self._read(node)
        if operator == "&":
            place, dtype, bit = self.place(node.expr)
            if bit is not None:
                raise Unmodeled("the address of a bit-field is not modeled", coord)
            return ConstantFact(POINTER, PointerType(dtype), place, coord=coord)
        if operator in ("++", "--", "p++", "p--"):
            return self._increment(node)
        if operator == "sizeof":
            named = isinstance(node.expr, (c_ast.ID, c_ast.StructRef))
            dtype = self.place(node.expr)[1] if named else self._type(node.expr)
            from pcc.frontends.c.c_abi_layout import c_size_type_name
            return known(c_size_type_name(self.types.target_triple), self._size(dtype, coord), coord)
        operand = self.value(node.expr)
        if not isinstance(operand, ConstantFact):
            raise Unmodeled("this operand is not modeled in constant expressions", coord)
        if operator == "!":
            if operand.status == POINTER:
                return known("int", int(operand.value is None), coord)
            return known("int", int(not self.converted(operand, "bool", coord).value), coord)
        promoted = self.types.promote(operand.dtype)
        return self._proved(unary_fact(operator, operand, promoted, promoted, self.types, coord), coord)

    def _increment(self, node):
        coord = node.coord
        place, dtype, bit = self.place(node.expr)
        old = self.load(place, dtype, coord, bit)
        step = 1 if "++" in node.op else -1
        if old.status == POINTER:
            new = self._moved(old, step, coord)
        else:
            new = self._arithmetic("+" if step > 0 else "-", old, known("int", 1, coord), coord)
        new = self.store(place, dtype, new, coord, bit)
        return old if node.op[0] == "p" else new

    def _binary(self, node):
        operator, coord = node.op, node.coord
        if operator in ("&&", "||"):
            left = self.truth(node.left)
            if left == (operator == "||"):
                return known("int", int(left), coord)
            return known("int", int(self.truth(node.right)), coord)
        left, right = self.value(node.left), self.value(node.right)
        return self._operate(operator, left, right, coord)

    def _operate(self, operator, left, right, coord):
        if not isinstance(left, ConstantFact) or not isinstance(right, ConstantFact):
            raise Unmodeled("this operand is not modeled in constant expressions", coord)
        if left.status == POINTER or right.status == POINTER:
            return self._pointers(operator, left, right, coord)
        return self._arithmetic(operator, left, right, coord)

    def _arithmetic(self, operator, left, right, coord):
        types = self.types
        if operator in ("<<", ">>"):
            first, second = types.promote(left.dtype), types.promote(right.dtype)
            result = first
        else:
            pair = left.dtype, right.dtype
            result = self.unit.common.get(pair)
            if result is None:
                result = self.unit.common[pair] = types.common(left.dtype, right.dtype)
            first = second = result
            if operator in ("==", "!=", "<", "<=", ">", ">="):
                result = "int"
        return self._proved(binary_fact(operator, left, right, first, second, result, types, coord), coord)

    def _pointers(self, operator, left, right, coord):
        if operator in ("+", "-") and right.status == KNOWN:
            return self._moved(left, right.value if operator == "+" else -right.value, coord)
        if operator == "+" and left.status == KNOWN:
            return self._moved(right, left.value, coord)
        places = []
        for operand in (left, right):
            if operand.status != POINTER and not (operand.status == KNOWN and operand.value == 0):
                raise Unmodeled("this pointer operation is not modeled", coord)
            places.append(operand.value if operand.status == POINTER else None)
        first, second = places
        if operator in ("==", "!="):
            return known("int", int(self._equal(first, second, coord) == (operator == "==")), coord)
        if operator == "-" and first is None and second is None:
            return self._difference(0, coord)
        if not (isinstance(first, Place) and isinstance(second, Place) and first.memory is second.memory):
            raise NotConstant("comparison of pointers into different objects", coord)
        distance = first.offset - second.offset
        if operator == "-":
            return self._difference(distance // self._size(left.dtype.pointee, coord), coord)
        if (first.low, first.high) != (second.low, second.high):
            # [expr.rel]/3 orders the members of one class; two bounds do not show whether these are.
            raise Unmodeled("this comparison of pointers is not modeled", coord)
        answers = {"<": distance < 0, "<=": distance <= 0, ">": distance > 0, ">=": distance >= 0}
        if operator not in answers:
            raise Unmodeled("this pointer operation is not modeled", coord)
        return known("int", int(answers[operator]), coord)

    def _difference(self, count, coord):
        wide = self.types.width("long") == self.types.width("unsigned long long")
        return known("long" if wide else "long long", count, coord)

    def _equal(self, first, second, coord):
        """[expr.eq]/3."""
        if first is None or second is None:
            return first is second
        if isinstance(first, FunctionPlace) or isinstance(second, FunctionPlace):
            return (isinstance(first, FunctionPlace) and isinstance(second, FunctionPlace)
                    and first.name == second.name)
        if first.memory is second.memory:
            return first.offset == second.offset
        for one, other in ((first, second), (second, first)):
            if one.offset == one.memory.size and other.offset == 0:
                raise NotConstant("comparison of a pointer past the end of an object with another object", coord)
        if first.memory.text is not None or second.memory.text is not None:
            raise NotConstant("comparison of the addresses of string literals", coord)
        return False

    def _assign(self, node):
        coord = node.coord
        value = self.value(node.rvalue)
        place, dtype, bit = self.place(node.lvalue)
        if node.op != "=":
            value = self._operate(node.op[:-1], self.load(place, dtype, coord, bit), value, coord)
        return self.store(place, dtype, value, coord, bit)

    # Calls

    def _call(self, node):
        coord, arguments = node.coord, node.args.exprs if node.args is not None else []
        name = node.name.name if isinstance(node.name, c_ast.ID) else None
        if name is not None and any([name in scope for scope in self.scopes]):
            name = None
        if name is not None and self.unit.function(name) is None:
            if name.startswith("__builtin_") or name in ("strlen", "memcmp", "memcpy", "memmove", "memset"):
                return self._builtin(name.replace("__builtin_", ""), arguments, coord)
            if name.startswith("__pcc_cxx_"):
                raise NotConstant("an exception leaves the constant expression", coord)
            raise self.unit.missing(name, coord)
        if name is None:
            value = self.value(node.name)
            place, _dtype = self._target(value, coord)
            if not isinstance(place, FunctionPlace):
                raise Unmodeled("this call is not modeled in constant expressions", coord)
            name = place.name
        self.unit.require_constexpr(name, coord)  # Also where an argument has no model here.
        values = [self.value(argument) for argument in arguments]
        return self.call(name, values, coord)

    def call(self, name, values, coord):
        """Run a function with these argument values."""
        if self.depth:
            return self._run(name, values, coord)
        limit = sys.getrecursionlimit()
        sys.setrecursionlimit(limit + MAX_DEPTH * FRAMES)
        try:
            return self._run(name, values, coord)
        except RecursionError:
            raise Unmodeled("constant evaluation exceeds the implementation limit of nested expressions", coord) from None
        finally:
            sys.setrecursionlimit(limit)

    def _run(self, name, values, coord):
        definition = self.unit.definition(name, coord)
        declaration = definition.decl.type
        parameters = [item for item in (declaration.args.params if declaration.args is not None else [])
                      if isinstance(item, c_ast.Decl)]
        if len(parameters) != len(values):
            raise Unmodeled("a call with these arguments is not modeled in constant expressions", coord)
        if self.depth == MAX_DEPTH:
            raise Unmodeled("constant evaluation exceeds the implementation limit of nested calls", coord)
        saved = self.scopes, self.returned, self.result_type
        self.depth += 1
        self.scopes, self.returned = [{}], None
        self.result_type = self._type(declaration.type)
        try:
            for parameter, value in zip(parameters, values):
                dtype = self._type(parameter.type)
                memory = self._new(parameter.name, dtype, coord)
                self.store(self.whole(memory), dtype, value, coord)
                self.scopes[0][parameter.name] = (memory, dtype)
            if self._block(definition.body, True) != _RETURN and unqualified(self.result_type) != "void":
                raise NotConstant("control reaches the end of a function without a return", coord)
            return self.returned
        finally:
            self.depth -= 1
            self.scopes, self.returned, self.result_type = saved

    def _builtin(self, name, arguments, coord):
        if name == "expect":
            value = self.value(arguments[0])
            self.value(arguments[1])
            return value
        if name == "constant_p":
            return known("int", int(self._is_constant(arguments[0])), coord)
        if name in ("unreachable", "trap"):
            raise NotConstant("control reaches code that must not run", coord)
        if name == "is_constant_evaluated":
            return known("bool", 1, coord)
        if name in ("memcpy", "memmove"):
            return self._copy([self.value(argument) for argument in arguments], coord)
        if name == "memset":
            return self._fill([self.value(argument) for argument in arguments], coord)
        if name in ("strlen", "memcmp"):
            return self._characters(name, [self.value(argument) for argument in arguments], coord)
        base = name.rstrip("l")
        if base in ("clz", "ctz", "popcount"):
            dtype = {0: "unsigned int", 1: "unsigned long", 2: "unsigned long long"}[len(name) - len(base)]
            operand = self.converted(self.value(arguments[0]), dtype, coord).value
            if base == "popcount":
                return known("int", bin(operand).count("1"), coord)
            if operand == 0:
                raise NotConstant("this builtin function has no result for zero", coord)
            if base == "clz":
                return known("int", self.types.width(dtype) - operand.bit_length(), coord)
            return known("int", (operand & -operand).bit_length() - 1, coord)
        raise Unmodeled("__builtin_" + name + " is not modeled in constant expressions", coord)

    def _is_constant(self, node):
        """Whether the operand has a value here and no side effect."""
        pending = [node]
        while pending:
            item = pending.pop()
            if isinstance(item, c_ast.Assignment) or isinstance(item, c_ast.UnaryOp) and item.op in ("++", "--", "p++", "p--"):
                return False
            pending += [child for _, child in item.children()]
        try:
            place = self.value(node).value
        except NotConstant:
            return False
        if isinstance(place, Place):  # Of all addresses, only that of a string literal counts, as in GCC.
            return place.memory.text is not None and place.offset == 0
        return not isinstance(place, (FunctionPlace, TablePlace))

    def _range(self, value, count, coord):
        place, dtype = self._target(value, coord)
        whole = Place(place.memory, place.offset, place.low, place.high) if isinstance(place, Place) else place
        self._check(whole, count, coord)
        return whole, dtype

    def _copy(self, values, coord):
        """memcpy between objects of one layout: the cells keep their types."""
        count = self._integer(values[2], coord)
        target, _dtype = self._range(values[0], count, coord)
        source, _dtype = self._range(values[1], count, coord)
        if not target.memory.local:
            raise NotConstant("change of an object that the evaluation did not create", coord)
        if not source.memory.readable:
            self.unit.fill(self, source.memory, coord)
        start, end = source.offset, source.offset + count
        moved = [(key, cell) for key, cell in source.memory.cells.items() if start <= key[0] < end]
        zeros = [(max(low, start), min(high, end)) for low, high in source.memory.zeros if low < end and high > start]
        shift = target.offset - start
        target.memory.clear(target.offset, target.offset + count)
        for key, cell in moved:
            target.memory.cells[(key[0] + shift, key[1])] = cell
        target.memory.zeros.extend([(low + shift, high + shift) for low, high in zeros])
        return values[0]

    def _fill(self, values, coord):
        count = self._integer(values[2], coord)
        if self._integer(values[1], coord) != 0:
            raise Unmodeled("memset with this value is not modeled in constant expressions", coord)
        target, _dtype = self._range(values[0], count, coord)
        if not target.memory.local:
            raise NotConstant("change of an object that the evaluation did not create", coord)
        target.memory.clear(target.offset, target.offset + count)
        target.memory.zeros.append((target.offset, target.offset + count))
        return values[0]

    def _characters(self, name, values, coord):
        """strlen and memcmp of character arrays."""
        def character(value, index):
            moved = self._moved(value, index, coord)
            place, dtype = self._target(moved, coord)
            if unqualified(dtype) not in _CHARACTERS:
                raise Unmodeled("this builtin function is modeled for characters only", coord)
            return self.converted(self.load(place, dtype, coord), "unsigned char", coord).value
        if name == "strlen":
            length = 0
            while character(values[0], length):
                length += 1
                self._step(coord)
            return known("unsigned long", length, coord)
        for index in range(self._integer(values[2], coord)):
            self._step(coord)
            first, second = character(values[0], index), character(values[1], index)
            if first != second:
                return known("int", 1 if first > second else -1, coord)
        return known("int", 0, coord)

    # Statements

    def _step(self, coord):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise Unmodeled("constant evaluation exceeds the implementation limit of steps", coord)

    def _block(self, body, lifetime):
        """The statements of a block. With `lifetime`, its objects end with it."""
        scope = {}
        self.scopes.append(scope)
        try:
            for item in body.block_items or []:
                ended = self.statement(item)
                if ended is not None:
                    return ended
            return None
        finally:
            self.scopes.pop()
            if lifetime:
                for memory, _dtype in scope.values():
                    memory.alive = False

    def _statement_expression(self, node):
        """`({ ...; value; })`. Its objects live as long as the code around it, as the lowering expects."""
        items = node.stmt.block_items or []
        self.scopes.append({})
        try:
            for item in items[:-1]:
                if self.statement(item) is not None:
                    raise Unmodeled("a jump out of an expression is not modeled", node.coord)
            if not items:
                return None
            last = items[-1]
            if self._is_statement(last):
                if self.statement(last) is not None:
                    raise Unmodeled("a jump out of an expression is not modeled", node.coord)
                return None
            return self.value(last)
        finally:
            self.scopes.pop()

    @staticmethod
    def _is_statement(node):
        return isinstance(node, (
            c_ast.Decl, c_ast.DeclList, c_ast.Compound, c_ast.If, c_ast.For, c_ast.While, c_ast.DoWhile, c_ast.Switch,
            c_ast.Return, c_ast.Break, c_ast.Continue, c_ast.EmptyStatement, c_ast.UnwindRegion, c_ast.UnwindArm,
            c_ast.UnwindLeave, c_ast.UnwindTry, c_ast.UnwindNext, c_ast.Goto, c_ast.Label, c_ast.AsmStatement))

    def statement(self, node):
        """Run one statement. Returns how it left the code around it, or None."""
        self._step(getattr(node, "coord", None))
        if isinstance(node, c_ast.Decl):
            return self._declare(node)
        if isinstance(node, c_ast.Compound):
            return self._block(node, True)
        if isinstance(node, c_ast.Return):
            if node.expr is not None:
                value = self.value(node.expr)
                self.returned = None if value is None else self.converted(value, self.result_type, node.coord)
            return _RETURN
        if isinstance(node, c_ast.If):
            chosen = node.iftrue if self.truth(node.cond) else node.iffalse
            return None if chosen is None else self.statement(chosen)
        if isinstance(node, (c_ast.For, c_ast.While, c_ast.DoWhile)):
            return self._loop(node)
        if isinstance(node, c_ast.Switch):
            return self._switch(node)
        if isinstance(node, c_ast.Break):
            return _BREAK
        if isinstance(node, c_ast.Continue):
            return _CONTINUE
        if isinstance(node, (c_ast.EmptyStatement, c_ast.UnwindRegion, c_ast.UnwindArm)):
            return None  # Cleanup for an exception, which would end the evaluation.
        if isinstance(node, c_ast.UnwindLeave):
            return None if node.stmt is None else self.statement(node.stmt)
        if isinstance(node, c_ast.UnwindTry):
            return self.statement(node.body)
        if isinstance(node, c_ast.DeclList):
            for item in node.decls:
                self._declare(item)
            return None
        if isinstance(node, c_ast.AsmStatement):
            raise NotConstant("an asm statement", node.coord)
        if self._is_statement(node):
            raise Unmodeled("this statement is not modeled in constant expressions", node.coord)
        self.value(node)
        return None

    def _declare(self, node):
        if node.name is None or any([kind in (node.storage or ()) for kind in ("static", "extern")]):
            raise Unmodeled("this declaration is not modeled in constant expressions", node.coord)
        dtype = self._type(node.type)
        if array_type(dtype) and dtype.bound is None:
            raise Unmodeled("an array of unknown bound is not modeled in constant expressions", node.coord)
        memory = self._new(node.name, dtype, node.coord)
        # The scope of the name starts before its initializer ([basic.scope.pdecl]).
        self.scopes[-1][node.name] = (memory, dtype)
        if node.init is not None:
            self.initialize(self.whole(memory), dtype, node.init, node.coord)
        return None

    def initialize(self, place, dtype, init, coord):
        """The initializer of a C declaration."""
        plain, init = unqualified(dtype), self.unit.bases.get(init, init)
        if array_type(plain):
            if isinstance(init, c_ast.InitList) and len(init.exprs or ()) == 1 and self._is_string(init.exprs[0]):
                init = init.exprs[0]
            if self._is_string(init) and unqualified(plain.element) in _CHARACTERS:
                return self._initialize_text(place, plain, init, coord)
        if not isinstance(init, c_ast.InitList):
            if array_type(plain):
                raise Unmodeled("this array initializer is not modeled in constant expressions", coord)
            self.store(place, dtype, self.value(init), coord)
            return None
        clauses = init.exprs or []
        if not array_type(plain) and not _is_record(plain):
            value = self.value(clauses[0]) if clauses else self.zero(plain, coord)
            self.store(place, dtype, value, coord)
            return None
        size = self._size(plain, coord)
        place.memory.clear(place.offset, place.offset + size)
        place.memory.zeros.append((place.offset, place.offset + size))
        if array_type(plain):
            step = self._size(plain.element, coord)
            parts = [Field(plain.element, index * step) for index in range(len(clauses))]
        else:
            fields = self._fields(plain, coord)
            if clauses and isinstance(clauses[0], c_ast.NamedInitializer):
                parts = [fields.get(clause.name[0].name) for clause in clauses]
                clauses = [clause.expr for clause in clauses]
            else:
                parts = list(fields.values())
                if getattr(plain, "is_union", False):
                    parts = parts[:1]
            if not parts and len(clauses) == 1:
                return None  # The byte of an empty class.
        if len(clauses) > len(parts) or any([part is None for part in parts[:len(clauses)]]):
            raise Unmodeled("this initializer list is not modeled in constant expressions", coord)
        for part, clause in zip(parts, clauses):
            start = place.offset + part.offset
            nested = Place(place.memory, start, start, start + self._size(part.dtype, coord))
            if part.bit is not None:
                self.store(nested, part.dtype, self.value(clause), coord, part.bit)
            else:
                self.initialize(nested, part.dtype, clause, coord)
        return None

    @staticmethod
    def _is_string(node):
        return isinstance(node, c_ast.Constant) and node.type in ("string", "wstring")

    def _initialize_text(self, place, dtype, init, coord):
        source, literal = self._string(init)
        element = unqualified(dtype.element)
        for index in range(dtype.bound):
            cell = source.memory.cells.get((index, None))
            value = known("char", 0, coord) if cell is None else cell
            start = place.offset + index
            self.store(Place(place.memory, start, start, start + 1), element, value, coord)
        return None

    def _loop(self, node):
        coord, body = node.coord, node.stmt
        first = isinstance(node, c_ast.DoWhile)
        scope = {}
        self.scopes.append(scope)
        try:
            if isinstance(node, c_ast.For) and node.init is not None:
                self.statement(node.init)
            while True:
                self._step(coord)
                if not first and node.cond is not None and not self.truth(node.cond):
                    return None
                first = False
                ended = None if body is None else self.statement(body)
                if ended == _BREAK:
                    return None
                if ended == _RETURN:
                    return ended
                if isinstance(node, c_ast.For) and node.next is not None:
                    self.value(node.next)
        finally:
            self.scopes.pop()
            for memory, _dtype in scope.values():
                memory.alive = False

    def _labeled(self, items, found):
        """The statements of a switch body with the labels before them."""
        for item in items or []:
            if isinstance(item, (c_ast.Case, c_ast.Default)):
                found.append((item, None))
                self._labeled(item.stmts, found)
            else:
                if _holds_label(item):
                    raise Unmodeled("a case label inside a statement of the switch body is not modeled", item.coord)
                found.append((None, item))
        return found

    def _switch(self, node):
        coord = node.coord
        value = self._integer(self.value(node.cond), coord)
        body = node.stmt.block_items if isinstance(node.stmt, c_ast.Compound) else [node.stmt]
        items = self._labeled(body, [])
        start = None
        for index, (label, _statement) in enumerate(items):
            if isinstance(label, c_ast.Case) and self._integer(self.value(label.expr), coord) == value:
                start = index
                break
            if isinstance(label, c_ast.Default) and start is None:
                start = index
        if start is None:
            return None
        scope = {}
        self.scopes.append(scope)
        try:
            for label, statement in items[start:]:
                if label is not None:
                    continue
                ended = self.statement(statement)
                if ended == _BREAK:
                    return None
                if ended is not None:
                    return ended
            return None
        finally:
            self.scopes.pop()
            for memory, _dtype in scope.values():
                memory.alive = False
