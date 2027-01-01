"""What closures capture, and how they can be called (Reference: closure types, capture precision).

A place is a variable with the steps that lead from it to a part. The uses of the places outside a closure decide
what it holds: a reference, a mutable reference or the value itself.
"""
from __future__ import annotations

from .bodies import is_rest
from .inference import Local
from .items import fields, representation
from .syntax import *
from .types import reference, substitute

REF, MUTABLE, MOVE = 0, 1, 2


class Place:
    """`steps` are ("deref", what it goes through), ("field", number, variant or None) and ("index",).

    `types` has the type before each step, and `type` that of the place itself.
    """
    __slots__ = ("local", "steps", "types", "type")

    def __init__(self, local, type, steps=(), types=()):
        self.local, self.type, self.steps, self.types = local, type, steps, types

    def step(self, step, type):
        return Place(self.local, type, (*self.steps, step), (*self.types, self.type))

    def shortened(self, length):
        if length >= len(self.steps):
            return self
        return Place(self.local, self.types[length], self.steps[:length], self.types[:length])


class Capture:
    """A field of a closure. `type` is that of the field, a reference unless `mode` is MOVE."""
    __slots__ = ("place", "mode", "type")

    def __init__(self, place, mode):
        self.place, self.mode = place, mode
        self.type = place.type if mode == MOVE else reference(place.type, mode == MUTABLE)

    def __repr__(self):
        return ("&", "&mut ", "")[self.mode] + self.place.local.name + "".join(
            "." + str(s[1]) if s[0] == "field" else ".*" for s in self.place.steps)


def analyze(closure, tables, body):
    """Decide the captures and the kind of a closure. Those inside it are known already."""
    uses = _Uses(closure, tables, body)
    uses.use(closure.node.body)
    kind, precise = 0, body.module.crate.edition >= 2021
    captures = []
    for place, mode in uses.found:
        kind = max(kind, mode)
        place = _limited(place, mode, closure.node.move, precise, body)
        if closure.node.move:
            mode = MOVE
        merged = False
        for number, (other, known) in enumerate(captures):
            if other.local is not place.local:
                continue
            common = min(len(other.steps), len(place.steps))
            if other.steps[:common] == place.steps[:common]:
                shorter = other if len(other.steps) == common else place
                captures[number] = [shorter, max(mode, known)]
                merged = True
                place, mode = shorter, max(mode, known)
                captures = [c for n, c in enumerate(captures) if n <= number or not _covers(shorter, c[0])]
                break
        if not merged:
            captures.append([place, mode])
    order = {}
    for place, _ in captures:
        order.setdefault(place.local, len(order))
    captures.sort(key=lambda c: (order[c[0].local], [s[1] if s[0] == "field" else -1 for s in c[0].steps]))
    # A place that is moved cannot be reached through a reference, so what holds it is captured.
    closure.captures = [Capture(_limited(p, m, closure.node.move, precise, body), m) for p, m in captures]
    closure.kind = kind


def _covers(place, other):
    return other.local is place.local and other.steps[:len(place.steps)] == place.steps


def _limited(place, mode, move, precise, body):
    """The part of a place that a closure can capture."""
    if not precise:
        return place.shortened(0)
    # Behind a shared reference the fields make no difference to borrows, and all of the value is captured.
    for number in range(len(place.steps) - 1, -1, -1):
        if place.steps[number][0] == "deref":
            if place.steps[number][1] == "ref":
                place = place.shortened(number + 1)
            break
    for number, step in enumerate(place.steps):
        before = place.types[number]
        if step[0] == "index" or step[0] == "deref" and (move or mode == MOVE or step[1] == "pointer"):
            return place.shortened(number)
        if step[0] == "field" and before.kind == "adt":
            if before.item.kind == "union" or representation(before.item).packed and mode != MOVE and not move:
                return place.shortened(number)
            if (move or mode == MOVE) and "drop" in body.lang and body.program.impls_of(body.lang["drop"], before):
                return place.shortened(number)
    return place


class _Uses:
    """The uses of outer variables in the body of a closure."""

    def __init__(self, closure, tables, body):
        self.tables, self.body, self.found, self.closure = tables, body, [], closure

    # Uses of places

    def record(self, place, mode):
        if place is None or place.local.depth >= self.closure.depth:
            return
        if any(s[0] == "deref" and s[1] == "pointer" for s in place.steps):
            mode = REF
        self.found.append((place, mode))

    def consume(self, place):
        if place is not None:
            self.record(place, REF if self.is_copy(place.type) else MOVE)

    def is_copy(self, type):
        engine = self.body.engine
        return engine.holds(self.body.lang["copy"], type)

    # Expressions as values

    def use(self, node):
        """The value of an expression is taken."""
        place = self.adjusted(node)
        if place is not None:
            self.consume(place)

    def adjusted(self, node):
        """Walk an expression with its adjustments. It gives the place, None if the result is a new value."""
        steps = self.tables.adjustments.get(node)
        place = self.place(node)
        type = self.tables.types[node]
        for step in steps or ():
            kind = step.kind
            if kind == "deref":
                place = self.dereferenced(place, type, step.type)
            elif kind == "overloaded":
                self.record(place, MUTABLE if step.mutable else REF)
                place = None
            elif kind in ("borrow", "raw"):
                self.record(place, MUTABLE if step.mutable else REF)
                place = None
            else:
                self.consume(place)
                place = None
            type = step.type
        return place

    def dereferenced(self, place, type, target):
        if place is None:
            return None
        how = {"ref": "ref mut" if type.extra else "ref", "pointer": "pointer"}.get(type.kind, "box")
        return place.step(("deref", how), target)

    def place(self, node):
        """Walk an expression without its adjustments."""
        kind = node.__class__
        if kind is PathExpression:
            found = self.tables.resolved.get(node)
            if found is not None and type(found) is not tuple:
                return Place(found, found.type)
            return None
        if kind is Parenthesized:
            return self.adjusted(node.value)
        own = self.tables.types[node]
        if kind is Field:
            place = self.adjusted(node.base)
            number = self.tables.resolved.get(node)
            return place.step(("field", number, None), own) if place is not None and number is not None else None
        if kind is Index:
            if node in self.tables.resolved:
                self.use(node.base)
                self.use(node.index)
                return None
            place = self.adjusted(node.base)
            self.use(node.index)
            return place.step(("index",), own) if place is not None else None
        if kind is Unary and node.operator == "*":
            if node in self.tables.resolved:
                self.record(self.adjusted(node.operand),
                            MUTABLE if self.tables.extra.get(node) == "mutable" else REF)
                return None
            place = self.adjusted(node.operand)
            if place is None:
                return None
            steps = self.tables.adjustments.get(node.operand)
            before = steps[-1].type if steps else self.tables.types[node.operand]
            return self.dereferenced(place, before, own)
        _WALK[kind](self, node)
        return None

    # Kinds

    def nothing(self, node):
        pass

    def operands(self, node):
        for name in ("operand", "left", "right", "value", "low", "high", "element"):
            child = getattr(node, name, None)
            if child is not None:
                self.use(child)

    def unary(self, node):
        self.use(node.operand)

    def binary(self, node):
        found = self.tables.resolved.get(node)
        if found is not None and self.tables.types[node].kind == "bool" and node.operator in (
                "==", "!=", "<", "<=", ">", ">="):
            self.record(self.adjusted(node.left), REF)
            self.record(self.adjusted(node.right), REF)
            return
        self.condition(node.left)
        self.condition(node.right)

    def assign(self, node):
        self.use(node.value)
        self.target(node.target)

    def target(self, node):
        kind = node.__class__
        if kind in (Tuple, Array):
            for element in node.elements:
                self.target(element)
        elif kind is Call:
            for element in node.arguments:
                self.target(element)
        elif kind is StructExpression:
            for one in node.fields:
                self.target(one.value)
        elif kind is Parenthesized:
            self.target(node.value)
        elif kind is not Underscore and not is_rest(node):
            self.record(self.adjusted(node), MUTABLE)

    def borrow(self, node):
        self.record(self.adjusted(node.operand), MUTABLE if node.mutable else REF)

    def call(self, node):
        found = self.tables.resolved.get(node)
        if found is not None and found[0] == "closure":
            place = self.adjusted(node.function)
            kind = found[1].item.kind
            if kind == MOVE:
                self.consume(place)
            else:
                self.record(place, kind)
        else:
            self.use(node.function)
        for argument in node.arguments:
            self.use(argument)

    def method_call(self, node):
        self.use(node.receiver)
        for argument in node.arguments:
            self.use(argument)

    def elements(self, node):
        for element in node.elements:
            self.use(element)

    def repeat(self, node):
        self.use(node.element)

    def struct(self, node):
        for one in node.fields:
            self.use(one.value)
        rest = node.rest
        if rest is None or rest is True:
            return
        place = self.adjusted(rest)
        if place is None:
            return
        _, item, args = self.tables.resolved[node]
        given = {self.tables.resolved[one] for one in node.fields}
        for field in fields(item):
            if field.index not in given:
                type = self.body.normalize(substitute(field.type, args), node.pos)
                self.consume(place.step(("field", field.index, None), type))

    def block(self, node):
        if node.kind == "const":
            return
        if node.kind == "try":
            self.use(self.tables.extra[node])
            return
        for statement in node.statements:
            kind = statement.__class__
            if kind is ExpressionStatement:
                # The value is dropped, but `x;` still moves it.
                self.use(statement.expression)
            elif kind is Let:
                self.let(statement)
        if node.value is not None:
            self.use(node.value)

    def let(self, node):
        if node.value is not None:
            place = self.adjusted(node.value)
            self.pattern(node.pattern, place)
        if node.otherwise is not None:
            self.use(node.otherwise)

    def condition(self, node):
        if node.__class__ is Let:
            self.let(node)
        else:
            self.use(node)

    def if_(self, node):
        self.condition(node.condition)
        self.use(node.then)
        if node.otherwise is not None:
            self.use(node.otherwise)

    def match(self, node):
        place = self.adjusted(node.value)
        for arm in node.arms:
            self.pattern(arm.pattern, place)
            if arm.guard is not None:
                self.condition(arm.guard)
            self.use(arm.body)

    def loop(self, node):
        self.use(node.body)

    def while_(self, node):
        self.condition(node.condition)
        self.use(node.body)

    def for_(self, node):
        self.use(node.value)
        self.use(node.body)

    def closure_(self, node):
        found = self.tables.resolved[node]
        for capture in found.captures:
            if capture.mode == MOVE:
                self.consume(capture.place)
            else:
                self.record(capture.place, capture.mode)

    def value(self, node):
        if node.value is not None:
            self.use(node.value)

    def format(self, node):
        for argument in node.arguments:
            self.record(self.adjusted(argument), REF)

    def assembly(self, node):
        for operand in node.operands:
            if operand.value is not None:
                self.use(operand.value)
        for operand in node.operands:
            if operand.target is not None:
                self.target(operand.target)

    def builtin(self, node):
        for operand in node.operands:
            if operand in self.tables.types:
                self.use(operand)

    # Patterns

    def pattern(self, node, place):
        """The uses of a place that a pattern looks at. A place of None is a new value."""
        if place is None:
            return
        tables = self.tables
        for type in tables.implicit.get(node, ()):
            place = self.dereferenced(place, type, type.args[0])
        kind = node.__class__
        found = tables.resolved.get(node)
        if kind is BindingPattern and isinstance(found, Local):
            mode = tables.modes[node]
            if mode == "move":
                self.consume(place)
            else:
                self.record(place, MUTABLE if mode == "ref mut" else REF)
            if node.inner is not None:
                self.pattern(node.inner, place)
        elif kind in (LiteralPattern, RangePattern, PathPattern, BindingPattern):
            if kind in (LiteralPattern, RangePattern) or found[0] == "const" or self.is_refutable(found[1]):
                self.record(place, REF)
        elif kind is RefPattern:
            type = tables.types[node]
            self.pattern(node.inner, self.dereferenced(place, type, type.args[0]))
        elif kind is TuplePattern:
            self.parts(node.elements, place, tables.types[node].args, None)
        elif kind is TupleStructPattern:
            item, args = found[1], found[2]
            if self.is_refutable(item):
                self.record(place, REF)
            self.parts(node.elements, place, self.field_types(item, args), item)
        elif kind is StructPattern:
            item, args = found[1], found[2]
            if self.is_refutable(item):
                self.record(place, REF)
            types = self.field_types(item, args)
            for one in node.fields:
                number = tables.resolved[one]
                self.pattern(one.pattern, place.step(("field", number, _variant(item)), types[number]))
        elif kind is SlicePattern:
            if tables.types[node].kind == "slice":
                self.record(place, REF)
            for element in node.elements:
                if not isinstance(element, RestPattern):
                    bound = tables.extra.get(element, element)
                    self.pattern(bound, place.step(("index",), tables.types[element]))
        elif kind is OrPattern:
            for one in node.alternatives:
                self.pattern(one, place)
        elif kind is BoxPattern:
            type = tables.types[node]
            self.pattern(node.inner, place.step(("deref", "box"), type.args[0]))

    def field_types(self, item, args):
        return [self.body.normalize(substitute(f.type, args), item.pos) for f in fields(item)]

    def parts(self, elements, place, types, item):
        rest = self.body.rest_of(elements)
        for number, element in enumerate(elements):
            if number != rest:
                index = number if rest is None or number < rest else number - len(elements) + len(types)
                self.pattern(element, place.step(("field", index, _variant(item)), types[index]))

    def is_refutable(self, item):
        return item.kind == "variant" and len(item.parent.members) > 1


def _variant(item):
    return item if item is not None and item.kind == "variant" else None


_WALK = {
    Literal: _Uses.nothing, Unary: _Uses.unary, Binary: _Uses.binary, Assign: _Uses.assign,
    AssignOperator: _Uses.assign, Borrow: _Uses.borrow, Call: _Uses.call, MethodCall: _Uses.method_call,
    Range: _Uses.operands, Tuple: _Uses.elements, Array: _Uses.elements, Repeat: _Uses.repeat,
    StructExpression: _Uses.struct, Block: _Uses.block, Let: _Uses.let, If: _Uses.if_, Match: _Uses.match,
    Loop: _Uses.loop, While: _Uses.while_, For: _Uses.for_, Closure: _Uses.closure_, Return: _Uses.value,
    Break: _Uses.value, Continue: _Uses.nothing, Try: _Uses.value, Cast: _Uses.value,
    Underscore: _Uses.nothing, FormatArguments: _Uses.format, Builtin: _Uses.builtin,
    Assembly: _Uses.assembly,
}
