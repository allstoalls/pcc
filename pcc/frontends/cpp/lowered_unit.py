"""What constant evaluation finds in the C declarations of the unit so far.

constant_evaluation.py runs lowered code, which names functions, records and
objects by their C names. This module maps these names back to the symbols that
the parser has, and binds a definition that nothing has needed yet: the body
of a specialization or of a member of one ([temp.inst]/2).
"""
from copy import copy
from weakref import WeakKeyDictionary

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constant_evaluation import Evaluator, Memory, NotConstant, Place, Unmodeled
from pcc.frontends.cpp.constants import (
    EVALUATED, KNOWN, NOT_CONSTANT, POINTER, UNMODELED, ConstantFact, not_constant, unmodeled,
)
from pcc.frontends.cpp.floating_constants import FLOATING
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import ConstType, PointerType, ReferenceType, is_enum_type, unqualified, volatile_qualified


class _Records:
    """The classes of the unit by their C tags, which can change until a class is complete.

    A pointer can also name a class that has no definition.
    """

    def __init__(self):
        self.classes, self._tags = {}, {}

    def add(self, dtype):
        self.classes[dtype] = True

    def get(self, tag):
        found = self._tags.get(tag)
        if found is None or found.c_tag != tag:
            self._tags = {dtype.c_tag: dtype for dtype in self.classes}
            found = self._tags.get(tag)
        return found


class LoweredUnit:
    """The C names of one translation unit, for its constant expressions."""

    def __init__(self, parser):
        self.parser = parser
        self.types, self.fields, self.strings, self.sizes = {}, {}, {}, {}
        self.common = {}  # The type of the usual arithmetic conversions by the types of the operands.
        self.bases = WeakKeyDictionary()  # The value of a base for the initializer that gives its bytes.
        self.records = _Records()
        self.functions = {}  # The definitions that were bound outside the instance registry: (symbol, FuncDef).
        self.selected = {}  # What makes the definition of a function that only constant expressions name.
        self.addressed = {}  # The functions that an expression names without a call.
        self.excluded = {}  # Why a constant expression cannot call a function: by its name.
        self._entries, self._seen = {}, 0
        self._objects, self._known = {}, 0
        self._memories = {}

    # Functions

    def define(self, symbol, function):
        """A definition that the parser has bound."""
        self.functions[symbol.c_name] = symbol, function
        return function

    def select(self, symbol, request):
        """A call in a constant expression names `symbol`; `request` asks the registry for its definition."""
        self.selected[symbol.c_name] = symbol, request

    def _entry(self, name):
        registry = self.parser.instance_registry
        if self._seen != len(registry):
            for entry in registry.pending[self._seen:]:
                if isinstance(entry.value, Symbol) and entry.value.kind == "function":
                    self._entries[entry.value.c_name] = entry
            self._seen = len(registry)
        return self._entries.get(name)

    def function(self, name):
        """The symbol of a function that this unit defines, or can."""
        found = self.functions.get(name) or self.selected.get(name)
        if found is not None:
            return found[0]
        entry = self._entry(name)
        return self.addressed.get(name) if entry is None else entry.value

    def require_constexpr(self, name, coord):
        """[expr.const]/2.2: the symbol of a function that a constant expression can call."""
        symbol = self.function(name)
        if not constexpr(symbol):
            raise NotConstant("call to a non-constexpr function", coord)
        return symbol

    def definition(self, name, coord):
        """The C definition of a function that a constant expression calls."""
        symbol = self.require_constexpr(name, coord)
        if not bodies_usable(getattr(symbol, "class_owner", None)):
            raise NotConstant("call to the undefined constexpr function '" + symbol.name + "'", coord)
        if name not in self.functions:
            entry = self._entry(name)
            if entry is None and name in self.selected:
                self.selected[name][1](coord)
                entry = self._entry(name)
            if entry is None:
                raise Unmodeled("'" + symbol.name + "' has no definition here", coord)
            self.define(entry.value, self.parser.bind_instance(entry, coord))
        function = self.functions[name][1]
        if getattr(function, "body", None) is None:
            raise NotConstant("call to the undefined constexpr function '" + symbol.name + "'", coord)
        return function

    # Objects

    def publish(self, symbol, initializer):
        """The C initializer of an object whose C name code can use from here on."""
        self._objects[symbol.c_name] = symbol, initializer

    def initializer(self, symbol):
        """The published C initializer of the object, or None."""
        found, initializer = self._objects.get(symbol.c_name, (None, None))
        return initializer if found is symbol else None

    def object(self, evaluator, name, coord):
        """(place, type, bit) of an object that the evaluation did not create."""
        symbol, initializer = self._object(name)
        if symbol is None:
            raise Unmodeled("'" + name + "' is not modeled in constant expressions", coord)
        dtype = evaluator._stored(_object_type(symbol.dtype))
        memory = self._memories.get(name)
        if memory is None or memory.symbol is not symbol:
            memory = self._memories[name] = Memory(symbol.name, evaluator._size(dtype, coord), symbol)
            memory.initializer = initializer
        return Place(memory, 0, 0, memory.size), dtype, None

    def _object(self, name):
        found = self._objects.get(name)
        if found is not None:
            return found
        scope = self.parser.scope
        while scope is not None and scope.kind != "namespace":
            for symbol in scope.names.values():
                if symbol.kind == "value" and symbol.c_name == name:
                    return symbol, None
            scope = scope.parent
        objects = self.parser.namespace_objects
        for symbol in objects[self._known:]:
            self._objects.setdefault(symbol.c_name, (symbol, None))
        self._known = len(objects)
        return self._objects.get(name, (None, None))

    def fill(self, evaluator, memory, coord):
        """[expr.const]/2.7: the value of a constant object that the evaluation reads."""
        symbol = memory.symbol
        dtype = _object_type(symbol.dtype)
        plain = unqualified(dtype)
        constant = getattr(symbol, "constexpr_object", False) or getattr(symbol, "constexpr_member", False)
        if volatile_qualified(dtype) or not (constant or isinstance(symbol.dtype, ConstType) and (
                evaluator.types.integral(plain) or is_enum_type(plain))):
            raise NotConstant("read of an object that is not constexpr", coord)
        if not symbol.initialization_complete:
            raise NotConstant("read of an object before its initialization", coord)
        stored, place, fact = evaluator._stored(dtype), evaluator.whole(memory), symbol.constant_fact
        if fact is not None and fact.status in (KNOWN, FLOATING):
            value = ConstantFact(fact.status, stored, fact.value, coord=coord)
            self._store(memory, lambda: evaluator.store(place, stored, value, coord))
        elif fact is not None and fact.status == NOT_CONSTANT:
            raise NotConstant(fact.reason, fact.coord or coord)
        elif memory.initializer is None:
            raise Unmodeled("the value of '" + symbol.name + "' is not modeled", coord)
        else:
            self._store(memory, lambda: Evaluator(self.parser).initialize(place, stored, memory.initializer, coord))

    @staticmethod
    def _store(memory, write):
        memory.local = True
        try:
            write()
        except BaseException:
            memory.cells.clear()
            memory.zeros.clear()
            raise
        finally:
            memory.local = False
        memory.readable = True

    def missing(self, name, coord):
        """The error for a call of a function that this unit has not defined."""
        if name in self.excluded:
            return NotConstant(self.excluded[name], coord)
        return Unmodeled("'" + name + "' has no definition that this constant expression can use", coord)


def _object_type(dtype):
    """A reference is a pointer in the C code."""
    return PointerType(unqualified(dtype).referent) if isinstance(unqualified(dtype), ReferenceType) else dtype


def constexpr(symbol):
    """[dcl.constexpr]/3,4,7. The body of an implicit or inherited function shows what it calls."""
    declared = symbol
    if symbol.template_origin is not None and not symbol.explicitly_specialized:
        declared = symbol.template_origin
    if symbol.constexpr_function or symbol.constexpr or declared.constexpr_function or declared.constexpr:
        return True
    owner = getattr(symbol, "class_owner", None)
    return (getattr(symbol, "constructor_defaulted", False) or getattr(symbol, "destructor_defaulted", False)
            or getattr(symbol, "assignment_defaulted", False)
            or getattr(symbol, "constructor_inherited", None) is not None
            or owner is not None and getattr(owner, "closure", None) is not None)


def full_expression(parser, parse):
    """`parse` a constant expression that belongs to no statement, with storage for its temporary objects."""
    from pcc.frontends.cpp.class_temporaries import FullExpression
    previous = parser.full_expression, parser.temporary_storage, parser.open_temporaries
    parser.full_expression, parser.temporary_storage, parser.open_temporaries = FullExpression(), [], {}
    try:
        return parse()
    finally:
        parser.full_expression, parser.temporary_storage, parser.open_temporaries = previous


def bodies_usable(dtype):
    """Whether the bodies of the functions that this class defines can be used.

    [class.mem]/6: they follow the outermost class around them. [temp.inst]/3: a
    specialization of a class template has each one when something uses it.
    """
    while dtype is not None:
        instantiation = getattr(dtype, "instantiation", None)
        if not dtype.complete and (instantiation is None or instantiation.pattern.full_specialization):
            return False
        dtype = getattr(dtype, "enclosing_class", None)
    return True


def constant_argument(parser, parse, coord):
    """A converted constant expression of integral type ([expr.const]/4) that `parse` reads, with its value."""
    return full_expression(parser, lambda: _constant_argument(parser, parse(), coord))


def _constant_argument(parser, expression, coord):
    from pcc.frontends.cpp.conversion_functions import constant_operand
    from pcc.frontends.cpp.object_arguments import static_object
    named, expression = expression, constant_operand(parser, expression, coord)
    if expression is not named and named.lvalue and static_object(named.symbol):
        expression.converted_object = named  # The parameter can be a reference to the object.
    dtype = unqualified(expression.dtype)
    if expression.constant_fact is None or not (parser.types.integral_operand(dtype) or is_enum_type(dtype)):
        return expression
    expression = copy(expression)
    expression.constant_fact = required_fact(parser, expression)
    return expression


def temporaries(parser):
    """The declarations of the temporary objects that the expression being parsed can name."""
    found = {declaration.name: declaration for declaration in parser.temporary_storage or []
             if isinstance(declaration, c_ast.Decl)}
    for symbol in parser.full_expression.objects.values() if parser.full_expression is not None else []:
        # [basic.types]/10: a literal type has a trivial destructor.
        if not unqualified(symbol.dtype).definition.calls_destructor():
            found[symbol.c_name] = parser._decl(symbol.c_name, symbol.dtype, symbol.coord)
    return found


def required_fact(parser, expression):
    """The value of an expression where only a constant is allowed ([expr.const]/2-5)."""
    fact = parser._constant_fact(expression)
    # An object that the evaluation creates can be read, const or not.
    undecided = fact.status == UNMODELED or fact.status == NOT_CONSTANT and fact.reason in EVALUATED
    if not undecided or parser.template_function is not None or parser.parsing_template:
        return fact
    dtype, coord = unqualified(expression.dtype), expression.node.coord
    evaluator = Evaluator(parser)
    evaluator.storage = temporaries(parser)
    try:
        value = evaluator.converted(evaluator.value(expression.node), evaluator._stored(dtype), coord)
    except NotConstant as error:
        return not_constant(dtype, error.reason, error.coord or coord)
    except Unmodeled as error:
        return fact if fact.status == NOT_CONSTANT else unmodeled(dtype, error.reason, error.coord or coord)
    if not isinstance(value, ConstantFact):
        return fact
    if value.status == POINTER and value.value is not None:
        place = value.value
        symbol = place.memory.symbol if isinstance(place, Place) else None
        if symbol is None or place.offset or place.high - place.low != place.memory.size:
            return unmodeled(dtype, "this address constant is not modeled", coord)
        return ConstantFact(POINTER, dtype, symbol, coord=coord)
    return ConstantFact(value.status, dtype, value.value, coord=coord)
