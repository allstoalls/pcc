"""The static initializer of a class object that a constant evaluation constructs.

[basic.start.static]/2: an object whose initialization is a constant
expression has its value before any code runs. The initializer is lowered as
the one of a local object, constant_evaluation.py runs that code, and what the
object then holds becomes a C initializer list.
"""
from copy import deepcopy

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import floating_constants
from pcc.frontends.cpp.class_arrays import construct
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.constant_evaluation import (
    POINTER, Evaluator, FunctionPlace, Memory, NotConstant, Place, TablePlace, Unmodeled,
)
from pcc.frontends.cpp.constants import KNOWN
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.lowered_unit import temporaries
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import PointerType, array_type, pointer_type, unqualified


def evaluated(parser, symbol, dtype, *, complete):
    """The C initializer of `symbol`, whose initializer is ahead. It can complete the type of an array.

    With `complete`, each member needs a value ([dcl.constexpr]/9). Static
    storage has zeros before the initialization of any other object.
    """
    from pcc.frontends.cpp.class_temporaries import FullExpression
    coord = symbol.coord
    if parser.parsing_template or parser.template_function is not None:
        raise CppDiagnostic("cpp.unsupported.constant-evaluation",
                            "a constant object of this class in a template is not implemented", coord)
    local = Symbol(symbol.name, "value", coord, dtype=dtype, c_name=symbol.c_name)
    enclosing = parser.scope, parser.full_expression, parser.temporary_storage
    parser.scope, parser.full_expression, parser.temporary_storage = Scope(parser.scope), FullExpression(), []
    local.owner = parser.scope
    parser.scope.names[symbol.name] = local
    parser.lifetimes.enter()
    try:
        items = construct(parser, local)
        parser.lifetimes.take_marks()
        storage = parser.temporary_storage
        if parser.cursor.tokens[parser.cursor.position - 1].value == ";":
            parser.cursor.position -= 1  # The caller reads the end of the declaration.
    finally:
        parser.lifetimes.leave()
        parser.scope, parser.full_expression, parser.temporary_storage = enclosing
    symbol.dtype = local.dtype
    try:
        return _run(parser, symbol, local.dtype, [*storage, *(items if isinstance(items, list) else [items])], complete)
    except NotConstant as error:
        raise CppDiagnostic("cpp.invalid-constexpr-object",
                            "the initializer is not a constant expression: " + error.reason, error.coord or coord)
    except Unmodeled as error:
        raise CppDiagnostic("cpp.unsupported.inline-variables",
                            "the value of this constant object is not modeled: " + error.reason, error.coord or coord)


def constructed(parser, symbol, dtype, statements):
    """The C initializer that these statements amount to, or None, and whether [expr.const] decides it."""
    try:
        return _run(parser, symbol, dtype, statements, False), True
    except NotConstant:
        return None, True
    except Unmodeled:
        return None, False


def _run(parser, symbol, dtype, statements, complete):
    evaluator, coord = Evaluator(parser), symbol.coord
    plain = evaluator._stored(dtype)
    memory = Memory(symbol.name, evaluator._size(plain, coord), symbol, local=True)
    evaluator.scopes[-1][symbol.c_name] = memory, plain
    for statement in statements:
        if not (isinstance(statement, c_ast.Decl) and statement.name == symbol.c_name):
            evaluator.statement(statement)
        elif statement.init is not None:
            evaluator.initialize(evaluator.whole(memory), plain, statement.init, coord)
    return _Projection(parser, evaluator, complete).value(evaluator.whole(memory), plain, coord)


def scalar_initializer(parser, expression, dtype, coord):
    """The C initializer for a constant scalar value, or None for an expression that is not modeled as one."""
    evaluator = Evaluator(parser)
    evaluator.storage = temporaries(parser)
    try:
        stored = evaluator._stored(dtype)
        value = evaluator.converted(evaluator.value(expression.node), stored, coord)
        return _Projection(parser, evaluator, True).scalar(value, stored, coord)
    except (NotConstant, Unmodeled):
        return None


class _Projection:
    """The C initializer for what a memory holds."""

    def __init__(self, parser, evaluator, complete):
        self.parser, self.evaluator, self.complete = parser, evaluator, complete

    def value(self, place, dtype, coord, bit=None):
        plain, evaluator = unqualified(dtype), self.evaluator
        if array_type(plain):
            step = evaluator._size(plain.element, coord)
            return c_ast.InitList([self.value(self._part(place, index * step, step), plain.element, coord)
                                   for index in range(plain.bound)], coord)
        if is_class_type(plain):
            return self._record(place, plain, coord)
        if (place.offset, bit) not in place.memory.cells and not self.complete:
            return self.scalar(evaluator.zero(plain, coord), plain, coord)
        return self.scalar(evaluator.load(place, plain, coord, bit), plain, coord)

    @staticmethod
    def _part(place, offset, size):
        start = place.offset + offset
        return Place(place.memory, start, start, start + size)

    def _record(self, place, dtype, coord):
        evaluator = self.evaluator
        fields = evaluator._fields(dtype, coord)
        if not dtype.is_union:
            self._require_whole(dtype, coord)
        elif fields:
            fields = self._active(place, fields, coord)
        result = []
        for name, field in fields.items():
            part = self._part(place, field.offset, evaluator._size(field.dtype, coord))
            value = (self.value(part, field.dtype, coord, field.bit) if field.storage is None
                     else self._bytes(part, field, coord))
            result.append(c_ast.NamedInitializer([c_ast.ID(name, coord)], value))
        return c_ast.InitList(result, coord)

    def _bytes(self, place, field, coord):
        """The bytes of a base whose tail padding holds members of the derived class (base_layout.py)."""
        data = bytearray(self.evaluator._size(field.dtype, coord))
        self._write(data, 0, place, field.dtype, None, coord)
        result = c_ast.InitList([c_ast.Constant("int", str(byte), coord) for byte in data[:field.storage]], coord)
        self.evaluator.unit.bases[result] = self.value(place, field.dtype, coord)
        return result

    def _write(self, data, start, place, dtype, bit, coord):
        plain, evaluator = unqualified(dtype), self.evaluator
        if array_type(plain):
            step = evaluator._size(plain.element, coord)
            for index in range(plain.bound):
                self._write(data, start + index * step, self._part(place, index * step, step), plain.element, None, coord)
            return
        if is_class_type(plain):
            fields = evaluator._fields(plain, coord)
            if not plain.is_union:
                self._require_whole(plain, coord)
            elif fields:
                fields = self._active(place, fields, coord)
            for item in fields.values():
                self._write(data, start + item.offset, self._part(
                    place, item.offset, evaluator._size(item.dtype, coord)), item.dtype, item.bit, coord)
            return
        absent = (place.offset, bit) not in place.memory.cells and not self.complete
        fact = evaluator.zero(plain, coord) if absent else evaluator.load(place, plain, coord, bit)
        size = evaluator._size(plain, coord)
        if fact.status == KNOWN:
            value = fact.value
        elif fact.status == floating_constants.FLOATING and plain in ("float", "double"):
            value = fact.value.bits
        elif fact.status == POINTER and fact.value is None:
            value = 0
        else:
            raise Unmodeled("a constant base with this member in reused storage is not modeled", coord)
        first, width = bit or (0, size * 8)
        value = (int(value) & (1 << width) - 1) << first
        held = int.from_bytes(data[start:start + size], "little") | value
        data[start:start + size] = held.to_bytes(size, "little")

    def _require_whole(self, dtype, coord):
        """Each part of the record must have a field, or its value would be lost."""
        from pcc.frontends.cpp.base_layout import record
        laid_out = record(dtype, self.evaluator.types, coord)
        if any([base.virtual for base in laid_out.bases]):
            raise Unmodeled("a constant object of this class layout is not modeled", coord)

    def _active(self, place, fields, coord):
        """[class.union]/1: the one member of a union that has a value."""
        memory, size = place.memory, max([self.evaluator._size(field.dtype, coord) for field in fields.values()])
        cells = {key: cell for key, cell in memory.cells.items() if place.offset <= key[0] < place.offset + size}
        if not cells:
            name = next(iter(fields))  # Zeros, or no value: the first member stands for them.
            if self.complete and not any([low <= place.offset < high for low, high in memory.zeros]):
                raise NotConstant("a union without an active member in a constant object", coord)
            return {name: fields[name]}
        for name, field in fields.items():
            covered = self._scalars(field.dtype, place.offset, coord)
            if all([key[0] in covered and _same(cell.dtype, covered[key[0]]) for key, cell in cells.items()]):
                return {name: field}
        raise Unmodeled("the active member of this union is not modeled", coord)

    def _scalars(self, dtype, offset, coord):
        """The offset and the type of each scalar in an object of this type."""
        plain, evaluator = unqualified(dtype), self.evaluator
        if array_type(plain):
            step = evaluator._size(plain.element, coord)
            found = {}
            for index in range(plain.bound):
                found.update(self._scalars(plain.element, offset + index * step, coord))
            return found
        if is_class_type(plain):
            found = {}
            for field in evaluator._fields(plain, coord).values():
                found.update(self._scalars(field.dtype, offset + field.offset, coord))
            return found
        return {offset: plain}

    def scalar(self, fact, dtype, coord):
        parser = self.parser
        if fact.status == KNOWN:
            return parser._enum_constant_projection(dtype, fact.value, coord).node
        if fact.status == floating_constants.FLOATING:
            return floating_constants.node(fact.value, dtype, coord)
        return self._address(fact.value, dtype, coord)

    def _cast(self, dtype, node, coord):
        return c_ast.Cast(c_ast.Typename(None, [], self.parser._scalar_type(None, dtype, coord), coord), node, coord)

    def _address(self, place, dtype, coord):
        if place is None:
            return self._cast(dtype, c_ast.Constant("int", "0", coord), coord)
        if isinstance(place, FunctionPlace):
            return self._cast(dtype, c_ast.ID(place.name, coord), coord)
        if isinstance(place, TablePlace):
            return deepcopy(place.node)
        memory = place.memory
        if memory.text is not None:
            node = memory.text
        elif memory.symbol is None or not memory.alive or not _static(memory.symbol):
            raise NotConstant("a pointer to an object without static storage duration in a constant object", coord)
        else:
            node = c_ast.UnaryOp("&", c_ast.ID(memory.symbol.c_name, coord), coord)
        if place.offset:
            node = c_ast.BinaryOp("+", self._cast(PointerType("char"), node, coord),
                                  c_ast.Constant("int", str(place.offset), coord), coord)
        return self._cast(dtype, node, coord)


def _static(symbol):
    if getattr(symbol, "thread_local", False):  # [expr.const]/5.2: each thread has an object of its own.
        return False
    owner = symbol.owner
    return (owner is None or owner.kind in ("namespace", "class") or getattr(symbol, "jump_entry", None) == "static"
            or getattr(symbol, "inline_object", None) is not None)


def _same(first, second):
    first, second = unqualified(first), unqualified(second)
    return first == second or pointer_type(first) and pointer_type(second)
