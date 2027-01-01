"""From checked bodies to control flow (Reference: expressions, destructors, temporary scopes).

The destruction of a variable or a temporary is written down for every way out of its scope as if it always had a
value. `drops` removes what has been moved by then.
"""
from __future__ import annotations

from .bodies import _rest, body_of, check
from .inference import Local, environment_of
from .items import fields, parsed, signature, variants
from .matching import Matching
from .mir import Block as BasicBlock, InlineConstant, Mir, Variable, simplify
from .names import VALUES
from .syntax import *
from .tokens import RustError, Unsupported
from .traits import Engine
from .types import (BOOL, NEVER, STR, U8, UNIT, USIZE, array_of, make, pointer, reference, substitute,
                    tuple_of, value)

_SCALARS = frozenset(("int", "float", "bool", "char"))
_COMPARISONS = frozenset(("==", "!=", "<", ">", "<=", ">="))
_PLAIN = frozenset(("int", "float", "bool", "char", "never", "ref", "pointer", "function", "item", "str", "pattern",
                    "foreign"))
TRUE, FALSE = ("constant", ("scalar", 1), BOOL), ("constant", ("scalar", 0), BOOL)


def nothing(type):
    return "constant", ("nothing",), type


def number(value, type=USIZE):
    return "constant", ("scalar", value), type


def bare(node):
    while node.__class__ is Parenthesized:
        node = node.value
    return node


class Scope:
    """`drops` are the locals to destroy at its end, the last one first."""
    __slots__ = ("drops", "number", "outer")

    def __init__(self, number, outer):
        self.drops, self.number, self.outer = [], number, outer


class Exit:
    """Where `break` and `continue` lead: blocks, the number of scopes that stay, and the place of the value."""
    __slots__ = ("after", "again", "depth", "place", "outer")

    def __init__(self, after, again, depth, place, outer=None):
        self.after, self.again, self.depth, self.place, self.outer = after, again, depth, place, outer


class Builder(Matching):
    def __init__(self, tables, item, module, owner, closure=None, pos=0):
        self.tables, self.item, self.module, self.closure = tables, item, module, closure
        self.types, self.adjustments, self.resolved = tables.types, tables.adjustments, tables.resolved
        self.program = module.crate.program
        self.lang = self.program.lang
        self.engine = Engine(self.program, environment_of(item))
        self.edition = module.crate.edition
        self.mir = Mir(owner, pos)
        self.scopes, self.temporaries = [], 0
        self.order = {}  # The locals that are destroyed, in the order in which their scopes got them.
        self.slots, self.aliases, self.exits = {}, {}, {}
        # The scope for the temporary with a value, and the scope for what the references in a value refer to.
        self.extended, self.extending = {}, {}
        # Where the locals have a value: the innermost scope around all places that name them, or the one that the
        # Reference gives a variable or a temporary. `ends` has the last scope inside each scope that is over.
        self.homes, self.scheduled, self.ends, self.opened = {}, set(), {}, 0
        self.trying = []
        self.block = self.fresh()
        self.unit = None
        self.finished = None

    # Blocks, locals and scopes

    def fresh(self):
        self.mir.blocks.append(BasicBlock())
        return len(self.mir.blocks) - 1

    def set(self, place, value, pos=0):
        if place[0].__class__ is Local or value[0] in ("ref", "raw") and value[1][0].__class__ is Local:
            raise RustError("internal error: a variable that the closure does not capture", pos)
        self.named(place)
        if value[0] in ("ref", "raw"):
            self.named(value[1], True)
        else:
            self.named_in(value)
        self.mir.blocks[self.block].statements.append(("set", place, value, pos))

    def end(self, end):
        self.named_in(end)
        self.mir.blocks[self.block].end = end

    def named_in(self, parts):
        """Look for places in a value or in the end of a block."""
        kind = parts[0]
        if kind in ("copy", "move", "variant", "discriminant", "length", "drop"):
            self.named(parts[1])
        elif kind == "call":
            self.named(parts[3])
            self.named_in(parts[1])
            for operand in parts[2]:
                self.named_in(operand)
        elif kind != "constant":
            for part in parts:
                if part.__class__ is tuple and part:
                    if part[0].__class__ is str:
                        self.named_in(part)
                    elif part[0].__class__ is tuple:
                        self.named_in(("parts", *part))

    def named(self, place, borrowed=False):
        """The local has a value here. What refers to one that is only borrowed here can live as long as a temporary."""
        number = place[0]
        home = self.homes.get(number)
        if home is not None:
            scope = self.scopes[-1] if self.scopes else None
            if borrowed and number not in self.scheduled and self.scopes:
                scope = self.scopes[min(self.temporaries, len(self.scopes) - 1)]
            while home is not None and (scope is None or not home.number <= scope.number <= self.ends.get(
                    home, self.opened)):
                home = home.outer
            self.homes[number] = home
        for step in place[1]:
            if step[0] == "index":
                self.named((step[1], ()))

    def goto(self, block):
        self.end(("goto", block))

    def dead(self):
        """What follows is never reached."""
        self.block = self.fresh()

    def local(self, type, name=None):
        number = len(self.mir.locals)
        self.mir.locals.append(Variable(type, name))
        self.homes[number] = self.scopes[-1] if self.scopes else None
        return number, ()

    def slot(self, local):
        found = self.slots.get(local)
        if found is None:
            found = self.slots[local] = self.local(local.type, local.name)
        return found

    def nowhere(self):
        """A place for values without content."""
        if self.unit is None:
            self.unit = self.local(UNIT)
        return self.unit

    def push(self):
        self.opened += 1
        self.scopes.append(Scope(self.opened, self.scopes[-1] if self.scopes else None))
        return len(self.scopes) - 1

    def pop(self):
        """End the innermost scope."""
        self.destroy(self.scopes[-1])
        self.ends[self.scopes.pop()] = self.opened

    def destroy(self, scope):
        for local in reversed(scope.drops):
            self.drop((local, ()))

    def drop(self, place):
        following = self.fresh()
        self.end(("drop", place, following))
        self.block = following

    def leave(self, depth):
        """Destroy what the scopes hold down to `depth`, on a way out."""
        for scope in reversed(self.scopes[depth:]):
            self.destroy(scope)

    def schedule(self, place, type, scope):
        self.scheduled.add(place[0])
        self.homes[place[0]] = self.scopes[scope]
        if self.droppable(type):
            self.scopes[scope].drops.append(place[0])
            self.order.setdefault(place[0], len(self.order) + 1)

    def way_out(self, target):
        """A block for a jump to `target`, a block and the number of scopes that stay."""
        block, depth = target
        if not any(s.drops for s in self.scopes[depth:]):
            return block
        here, self.block = self.block, self.fresh()
        found = self.block
        self.leave(depth)
        self.goto(block)
        self.block = here
        return found

    def terminating(self, action, *args):
        """Do something whose temporaries end with it."""
        outside, self.temporaries = self.temporaries, self.push()
        found = action(*args)
        self.pop()
        self.temporaries = outside
        return found

    # Types

    def normal(self, type):
        nested = []
        found = self.engine.normalize(type, nested)
        if nested:
            self.engine.fulfil(nested)
        return self.engine.resolve(found)

    def is_copy(self, type):
        if type.kind in ("adt", "tuple", "array", "param", "projection", "opaque", "closure", "dyn", "slice"):
            return self.engine.holds(self.lang["copy"], type)
        return type.kind not in ("ref",) or not type.extra

    def droppable(self, type):
        """Whether the destruction of a value can do anything."""
        kind = type.kind
        if kind in _PLAIN:
            return False
        table = self.engine.environment.__dict__.setdefault("droppable", {})
        found = table.get(type)
        if found is None:
            table[type] = False
            found = table[type] = self.find_droppable(type)
        return found

    def find_droppable(self, type):
        kind = type.kind
        if kind == "adt":
            item = type.item
            if item is self.lang.get("manually_drop") or item.kind == "union":
                return False
            if self.program.impls_of(self.lang["drop"], type):
                return True
            parts = [item] if item.kind == "struct" else variants(item)
            return any(self.droppable(self.normal(substitute(f.type, type.args))) for p in parts for f in fields(p))
        if kind == "tuple":
            return any(map(self.droppable, type.args))
        if kind in ("array", "slice"):
            return self.droppable(type.args[0])
        if kind == "closure":
            return any(self.droppable(self.normal(substitute(c.type, type.args))) for c in type.item.captures)
        return not self.is_copy(type)

    def is_quiet(self, type):
        """Whether a constant of the type can be used through a reference to one static object."""
        return not self.droppable(type) and self.engine.holds(self.lang["freeze"], type)

    def type_after(self, node, count=None):
        """The type of an expression after its first `count` adjustments."""
        steps = self.adjustments.get(node)
        if not steps or count == 0:
            return self.types[node]
        return steps[-1 if count is None else count - 1].type

    # Places

    def step_into(self, place, step, capture=None):
        """A part of a place. In a closure it becomes a real one as soon as it is what the closure holds."""
        local, steps = place
        if local.__class__ is not Local:
            return local, (*steps, step)
        return self.captured(local, (*steps, capture or step))

    def deref(self, place, type):
        return self.step_into(place, ("deref",), ("deref", "box" if type.kind == "adt" else type.kind))

    def field(self, place, number, variant=None):
        local, steps = place
        if local.__class__ is Local:
            return self.captured(local, (*steps, ("field", number, variant)))
        if variant is not None:
            steps = (*steps, ("variant", self.variant_number(variant)))
        return local, (*steps, ("field", number))

    def variant_number(self, item):
        return variants(item.parent).index(item)

    def captured(self, local, steps):
        """The place of an outer variable, or of a part of one, in the closure."""
        closure = self.closure
        for number, capture in enumerate(closure.captures):
            place = capture.place
            if place.local is local and self.same_steps(place.steps, steps):
                before = (("deref",),) if closure.kind < 2 else ()
                found = 1, (*before, ("field", number))
                return found if capture.mode == 2 else (1, (*found[1], ("deref",)))
        return local, steps

    @staticmethod
    def same_steps(one, other):
        return len(one) == len(other) and all(a[0] == b[0] and (
            a[0] != "field" or a[1] == b[1] and a[2] is b[2]) for a, b in zip(one, other))

    def variable(self, local):
        found = self.aliases.get(local)
        if found is not None:
            return found
        if self.closure is not None and local.depth < self.closure.depth:
            return self.captured(local, ())
        return self.slot(local)

    def is_place(self, node, count=None):
        """Whether the expression with its first adjustments denotes a place."""
        steps = self.adjustments.get(node, ())
        if steps if count is None else count:
            return steps[-1 if count is None else count - 1].kind in ("deref", "overloaded")
        kind = node.__class__
        if kind is Parenthesized:
            return self.is_place(node.value)
        if kind is PathExpression:
            found = self.resolved[node]
            return found.__class__ is Local or found[0] == "static"
        return kind in (Field, Index) or kind is Unary and node.operator == "*"

    def place(self, node, count=None):
        """The place of an expression: a new temporary if it is only a value."""
        steps = self.adjustments.get(node, ())
        if count is None:
            count = len(steps)
        if count:
            step = steps[count - 1]
            before = self.type_after(node, count - 1)
            if step.kind == "deref":
                return self.deref(self.place(node, count - 1), before)
            if step.kind == "overloaded":
                return self.overloaded_deref(self.place(node, count - 1), before, step.type, step.mutable, node.pos)
            return self.temporary(node, count)
        kind = node.__class__
        if kind is Parenthesized:
            if node in self.extended:
                self.extended[node.value] = self.extended[node]
            return self.place(node.value)
        if kind is PathExpression:
            found = self.resolved[node]
            if found.__class__ is Local:
                return self.variable(found)
            if found[0] == "static":
                item = found[1]
                address = self.local(pointer(self.types[node], True))
                self.set(address, ("use", ("constant", ("static", item), pointer(self.types[node], True))), node.pos)
                return address[0], (("deref",),)
        elif kind is Field:
            base = self.place(node.base)
            return self.field(base, self.resolved[node])
        elif kind is Index:
            return self.index(node)
        elif kind is Unary and node.operator == "*":
            before = self.type_after(node.operand)
            if node in self.resolved:
                mutable = self.tables.extra[node] == "mutable"
                return self.overloaded_deref(self.place(node.operand), before, self.types[node], mutable, node.pos)
            return self.deref(self.place(node.operand), before)
        return self.temporary(node, 0)

    def overloaded_deref(self, place, type, target, mutable, pos):
        name = "deref_mut" if mutable else "deref"
        method = self.lang[name].members[VALUES, name]
        argument = self.local(reference(type, mutable))
        self.set(argument, ("ref", place, mutable), pos)
        found = self.local(reference(target, mutable))
        self.call(found, method, (type,), [("move", argument)], pos)
        return found[0], (("deref",),)

    def index(self, node):
        base, index, pos = node.base, node.index, node.pos
        found = self.resolved.get(node)
        if found is not None:
            kind, own, other = found
            mutable = kind == "index_mut"
            receiver = self.operand(base, (index,))
            argument = self.operand(index)
            result = self.local(reference(self.types[node], mutable))
            self.call(result, self.lang[kind].members[VALUES, kind], (own, other), [receiver, argument], pos)
            return result[0], (("deref",),)
        place = self.place(base)
        position = self.local(USIZE)
        self.into(position, index)
        length = self.local(USIZE)
        self.set(length, ("length", place), pos)
        inside = self.local(BOOL)
        self.set(inside, ("binary", "<", ("copy", position), ("copy", length)), pos)
        self.unless(inside, "panic_bounds_check", [("copy", position), ("copy", length)], pos)
        return self.step_into(place, ("index", position[0]))

    def unless(self, condition, name, args, pos):
        """Go on if the condition holds, and panic otherwise."""
        fine, wrong = self.fresh(), self.fresh()
        self.end(("switch", ("copy", condition), ((0, wrong),), fine))
        self.block = wrong
        self.call(self.nowhere(), self.lang[name], (), args, pos, True)
        self.block = fine

    def temporary(self, node, count=None):
        """A temporary with the value of an expression, which lives as long as the Reference says."""
        type = self.type_after(node, count)
        found = self.local(type)
        self.into(found, node, count)
        self.schedule(found, type, self.extended.get(node, self.temporaries))
        return found

    # Operands

    def take(self, place, type, pos=0):
        if place[0].__class__ is Local:
            raise RustError("internal error: a variable that the closure does not capture", pos)
        return ("copy" if self.is_copy(type) else "move"), place

    def operand(self, node, later=(), count=None):
        """The value of an expression. `later` are the expressions that are evaluated before it is used."""
        if count is None:
            count = len(self.adjustments.get(node, ()))
        if not count:
            found = self.constant(node)
            if found is not None:
                return found
        if self.is_place(node, count):
            type = self.type_after(node, count)
            place = self.place(node, count)
            found = self.take(place, type, node.pos)
            if all(map(self.is_simple, later)):
                return found
            kept = self.local(type)
            self.set(kept, ("use", found), node.pos)
            self.schedule(kept, type, self.temporaries)
            return "move", kept
        return "move", self.temporary(node, count)

    def operands(self, nodes):
        nodes = list(nodes)
        return [self.operand(node, nodes[n + 1:]) for n, node in enumerate(nodes)]

    def is_simple(self, node):
        """Whether the evaluation of an expression changes no variable."""
        kind = node.__class__
        if any(s.kind == "overloaded" for s in self.adjustments.get(node, ())):
            return False
        if kind in (Literal, PathExpression):
            return True
        if kind in (Field, Borrow, Parenthesized, Cast):
            return self.is_simple({Field: "base", Borrow: "operand"}.get(kind) and getattr(
                node, {Field: "base", Borrow: "operand"}[kind]) or node.value)
        if kind is Unary:
            return node not in self.resolved and self.is_simple(node.operand)
        if kind is Binary:
            return node not in self.resolved and self.is_simple(node.left) and self.is_simple(node.right)
        return False

    def constant(self, node):
        """The operand for an expression that is a constant by itself, or None."""
        kind = node.__class__
        if kind is Parenthesized:
            return self.constant(node.value) if not self.adjustments.get(node.value) else None
        if kind is Literal:
            return self.literal(node, self.types[node])
        if kind is Unary and node.operator == "-" and node.operand.__class__ is Literal and node not in self.resolved:
            _, what, type = self.literal(node.operand, self.types[node])
            return "constant", ("scalar", "-" + what[1] if what[1].__class__ is str else -what[1]), type
        if kind is PathExpression:
            found = self.resolved[node]
            if found.__class__ is Local:
                return None
            type = self.types[node]
            if found[0] in ("fn", "constructor"):
                return nothing(type)
            if found[0] == "const":
                return "constant", ("const", found[1], found[2]), type
            if found[0] == "parameter":
                return "constant", ("parameter", found[1]), type
        if kind is Block and node.kind == "const":
            inner = parsed(node.value) if node.value.__class__ is Lazy else node.value
            return "constant", ("inline", self.inline(inner)), self.types[node]
        return None

    def literal(self, node, type):
        kind = node.kind
        if kind == "float":
            return "constant", ("scalar", str(node.value)), type
        if kind == "integer":
            if type.kind == "float":
                return "constant", ("scalar", str(node.value)), type
            return number(node.value, type)
        if kind in ("bool", "char", "byte"):
            return number(int(node.value) if kind != "char" or node.value.__class__ is int else ord(node.value), type)
        data = node.value
        if data.__class__ is str:
            data = data.encode("utf-8", "surrogatepass")
        if kind == "c string":
            data += b"\0"
        return "constant", ("bytes", bytes(data)), type

    def inline(self, node):
        table = self.tables.__dict__.setdefault("inline", {}) if hasattr(self.tables, "__dict__") else (
            self.tables.extra.setdefault("inline", {}))
        found = table.get(node)
        if found is None:
            found = table[node] = InlineConstant(self.tables, node, self.type_after(node), self.item, self.module,
                                                 self.closure)
        return found

    def is_promotable(self, node):
        """Whether the value of an expression is a constant that a reference can point to forever."""
        if any(s.kind in ("overloaded", "never") for s in self.adjustments.get(node, ())):
            return False
        kind, inner = node.__class__, self.is_promotable
        if kind is Literal:
            return True
        if kind is Parenthesized:
            return inner(node.value)
        if kind is PathExpression:
            found = self.resolved[node]
            if found.__class__ is Local or found[0] == "static":
                return False
            return found[0] in ("fn", "constructor", "unit", "parameter") or self.is_quiet(self.types[node])
        if kind is Block:
            return node.kind == "const"
        if kind is Unary:
            return node.operator != "*" and node not in self.resolved and inner(node.operand)
        if kind is Binary:
            return node not in self.resolved and node.operator not in ("/", "%", "&&", "||") and inner(
                node.left) and inner(node.right)
        if kind in (Tuple, Array):
            return all(map(inner, node.elements))
        if kind is Repeat:
            return inner(node.element)
        if kind is Borrow:
            return not node.raw and (not node.mutable or node.operand.__class__ is Array and not (
                node.operand.elements)) and not self.is_place(node.operand) and inner(node.operand)
        if kind is Call:
            found = node.function.__class__ is PathExpression and self.resolved[node.function]
            return found.__class__ is tuple and found[0] == "constructor" and all(map(inner, node.arguments))
        if kind is StructExpression:
            return node.rest is None and self.types[node].item.kind != "union" and all(
                inner(f.value) for f in node.fields)
        if kind is Range:
            return not node.inclusive and all(inner(e) for e in (node.low, node.high) if e is not None)
        if kind is Cast:
            return self.type_after(node.value).kind in _SCALARS and self.types[node].kind in _SCALARS and inner(
                node.value)
        return False

    # Values

    def into(self, place, node, count=None):
        """Evaluate an expression and store its value."""
        steps = self.adjustments.get(node, ())
        if count is None:
            count = len(steps)
        if count:
            step = steps[count - 1]
            kind = step.kind
            if kind in ("borrow", "raw"):
                self.borrow(place, node, count - 1, step.mutable, kind == "raw")
            elif kind == "never":
                self.into(self.local(self.type_after(node, count - 1)), node, count - 1)
                self.end(("unreachable",))
                self.dead()
            elif kind in ("deref", "overloaded"):
                self.set(place, ("use", self.take(self.place(node, count), step.type, node.pos)), node.pos)
            else:
                how = {"unsize": "unsize", "function": "function", "constant": "pointer"}[kind]
                self.set(place, ("cast", how, self.operand(node, (), count - 1), step.type), node.pos)
            return
        found = self.constant(node)
        if found is not None:
            self.set(place, ("use", found), node.pos)
        else:
            _INTO[node.__class__](self, place, node)

    def borrow(self, place, node, count, mutable, raw):
        """A reference to the place of an expression, or to a constant."""
        if not self.is_place(node, count) and not raw:
            if count == len(self.adjustments.get(node, ())) or not count:
                empty = node.__class__ is Array and not node.elements
                if (not mutable or empty) and self.is_promotable(node) and self.is_quiet(self.type_after(node, count)):
                    type = reference(self.type_after(node, count), mutable)
                    if count == len(self.adjustments.get(node, ())):
                        constant = self.inline(node)
                        self.set(place, ("use", ("constant", ("promoted", constant), type)), node.pos)
                        return
        self.set(place, ("raw" if raw else "ref", self.place(node, count), mutable), node.pos)

    def path(self, place, node):
        found = self.resolved[node]
        if found.__class__ is Local or found[0] == "static":
            self.set(place, ("use", self.take(self.place(node, 0), self.types[node], node.pos)), node.pos)
        else:
            self.set(place, ("adt", found[1], self.types[node], ()), node.pos)

    def value_of_place(self, place, node):
        self.set(place, ("use", self.take(self.place(node, 0), self.types[node], node.pos)), node.pos)

    def parenthesized(self, place, node):
        self.into(place, node.value)

    def unary(self, place, node):
        if node.operator == "*":
            return self.value_of_place(place, node)
        operand = self.operand(node.operand)
        type = self.type_after(node.operand)
        if type.kind == "never":
            return
        if type.kind in _SCALARS:
            self.set(place, ("unary", node.operator, operand), node.pos)
        else:
            _, method, args = self.resolved[node]
            self.call(place, method, args, [operand], node.pos)

    def binary(self, place, node):
        operator, left, right = node.operator, node.left, node.right
        if operator in ("&&", "||"):
            return self.lazy(place, node)
        a, b = self.type_after(left), self.type_after(right)
        found = self.resolved.get(node)
        if found is None or a.kind in _SCALARS and b.kind in _SCALARS:
            first = self.operand(left, (right,))
            second = self.operand(right)
            if "never" in (a.kind, b.kind):
                return
            self.operation(place, operator, first, second, a, node.pos)
            return
        _, method, args = found
        if operator in _COMPARISONS:
            one = self.local(reference(a))
            self.set(one, ("ref", self.place(left), False), node.pos)
            two = self.local(reference(b))
            self.set(two, ("ref", self.place(right), False), node.pos)
            self.call(place, method, args, [("move", one), ("move", two)], node.pos)
            return
        first = self.operand(left, (right,))
        self.call(place, method, args, [first, self.operand(right)], node.pos)

    def operation(self, place, operator, a, b, type, pos):
        """A built-in operator. A division checks for what it cannot divide."""
        if operator in ("/", "%") and type.kind == "int":
            known = b[1][1] if b[0] == "constant" and b[1][0] == "scalar" else None
            name = "div" if operator == "/" else "rem"
            if not known:
                fine = self.local(BOOL)
                self.set(fine, ("binary", "!=", b, number(0, type)), pos)
                self.unless(fine, "panic_const_" + name + "_by_zero", [], pos)
            if type.item.startswith("i") and known in (None, -1):
                from .evaluation import limits
                least, minus, both = self.local(BOOL), self.local(BOOL), self.local(BOOL)
                self.set(least, ("binary", "==", a, number(limits(type)[0], type)), pos)
                self.set(minus, ("binary", "==", b, number(-1, type)), pos)
                self.set(both, ("binary", "&", ("copy", least), ("copy", minus)), pos)
                self.set(both, ("unary", "!", ("copy", both)), pos)
                self.unless(both, "panic_const_" + name + "_overflow", [], pos)
        self.set(place, ("binary", operator, a, b), pos)

    def lazy(self, place, node):
        wrong, after = self.fresh(), self.fresh()
        self.condition(node, (wrong, len(self.scopes)))
        self.set(place, ("use", TRUE), node.pos)
        self.goto(after)
        self.block = wrong
        self.set(place, ("use", FALSE), node.pos)
        self.goto(after)
        self.block = after

    def borrowed(self, place, node):
        if node in self.extending:
            self.extend_operand(node.operand, self.extending[node])
        operand = node.operand
        self.borrow(place, operand, len(self.adjustments.get(operand, ())), node.mutable, node.raw)

    def cast(self, place, node):
        inner = node.value
        source, target = self.type_after(inner), self.types[node]
        if source is target:
            if node in self.extending:
                self.extend(inner, self.extending[node])
            return self.into(place, inner)
        a, b = source.kind, target.kind
        if a == "adt":  # An enum as its number.
            operand = self.local(self.discriminant_type(source))
            self.set(operand, ("discriminant", self.place(inner)), node.pos)
            if self.mir.locals[operand[0]].type is target:
                self.set(place, ("use", ("copy", operand)), node.pos)
                return
            operand = "copy", operand
            a = self.discriminant_type(source).kind
        else:
            operand = self.operand(inner)
        if a == "never":
            return
        kind = "number" if a in _SCALARS and b in _SCALARS else "pointer"
        self.set(place, ("cast", kind, operand, target), node.pos)

    def discriminant_type(self, type):
        from .traits import discriminant_type
        return discriminant_type(type)

    def assign(self, out, node):
        if self.tables.extra.get(node) == "destructure":
            value = self.place(node.value) if self.is_place(node.value) else self.temporary(node.value)
            self.destructure(bare(node.target), value)
        else:
            target = bare(node.target)
            type = self.type_after(target)
            if self.type_after(node.value).kind == "never":
                self.into(self.local(NEVER), node.value)
            elif self.droppable(type):
                operand = self.operand(node.value, (target,))
                place = self.place(target)
                self.drop(place)
                self.set(place, ("use", operand), node.pos)
            elif target.__class__ is PathExpression:
                operand = self.operand(node.value)
                self.set(self.place(target), ("use", operand), node.pos)
            else:
                operand = self.operand(node.value, (target,))
                self.set(self.place(target), ("use", operand), node.pos)
        self.set(out, ("use", nothing(UNIT)), node.pos)

    def destructure(self, node, value):
        kind = node.__class__
        type = self.types[node]
        if kind is Underscore:
            return
        if kind is Parenthesized:
            self.destructure(node.value, value)
        elif kind is Tuple:
            self.destructure_all(node.elements, value, None, len(type.args))
        elif kind is Call:
            _, item, _ = self.resolved[node]
            variant = item if item.kind == "variant" else None
            self.destructure_all(node.arguments, value, variant, len(fields(item)))
        elif kind is StructExpression:
            _, item, _ = self.resolved[node]
            for one in node.fields:
                self.destructure(one.value, self.field(value, self.resolved[one], item if (
                    item.kind == "variant") else None))
        elif kind is Array:
            rest = _rest(node.elements)
            for number, element in enumerate(node.elements):
                if number != rest:
                    after = rest is not None and number > rest
                    at = len(node.elements) - number if after else number
                    self.destructure(element, self.step_into(value, ("at", at, after)))
        else:
            target = self.place(node)
            if self.droppable(type):
                self.drop(target)
            self.set(target, ("use", self.take(value, type)), node.pos)

    def destructure_all(self, elements, value, variant, count):
        rest = _rest(elements)
        for number, element in enumerate(elements):
            if number != rest:
                index = number if rest is None or number < rest else number - len(elements) + count
                self.destructure(element, self.field(value, index, variant))

    def assign_operator(self, place, node):
        operator, target, right = node.operator, bare(node.target), node.value
        a, b = self.type_after(target), self.type_after(right)
        if node not in self.resolved or a.kind in _SCALARS and b.kind in _SCALARS:
            second = self.operand(right, (target,))
            if b.kind != "never":
                first = self.place(target)
                self.operation(first, operator, ("copy", first), second, a, node.pos)
        else:
            _, method, args = self.resolved[node]
            one = self.local(reference(a, True))
            self.set(one, ("ref", self.place(target), True), node.pos)
            self.call(self.nowhere(), method, args, [("move", one), self.operand(right)], node.pos)
        self.set(place, ("use", nothing(UNIT)), node.pos)

    # Calls

    def call(self, place, item, args, operands, pos, never=False):
        self.call_function(place, nothing(make("item", item, tuple(args))), operands, pos, never)

    def call_function(self, place, function, operands, pos, never=False):
        following = self.fresh()
        self.end(("call", function, tuple(operands), place, None if never else following, pos))
        self.block = following

    def calls(self, place, node):
        callee, type = node.function, self.type_after(node.function)
        found = self.resolved.get(node)
        never = self.types[node].kind == "never"
        if never:
            place = self.local(NEVER)
        if found is not None and found[0] == "closure":
            own = found[1]
            kind = own.item.kind
            if kind == 2:
                first = self.operand(callee, node.arguments)
            else:
                first = self.local(reference(own, kind == 1))
                self.set(first, ("ref", self.place(callee), kind == 1), node.pos)
                first = "move", first
            self.call_function(place, ("closure", own), [first, *self.operands(node.arguments)], node.pos, never)
        elif found is not None and found[0] == "overloaded":
            _, method, args = found
            first = self.operand(callee, node.arguments)
            packed = self.local(args[1])
            self.set(packed, ("tuple", tuple(self.operands(node.arguments))), node.pos)
            self.schedule(packed, args[1], self.temporaries)
            self.call(place, method, args, [first, ("move", packed)], node.pos, never)
        elif type.kind == "item" and type.item.kind != "fn":
            if node in self.extending:
                for argument in node.arguments:
                    self.extend(argument, self.extending[node])
            self.set(place, ("adt", type.item, self.types[node], tuple(self.operands(node.arguments))), node.pos)
        else:
            function = nothing(type) if type.kind == "item" else self.operand(callee, node.arguments)
            self.call_function(place, function, self.operands(node.arguments), node.pos, never)

    def method_call(self, place, node):
        if self.type_after(node.receiver).kind == "never" and node not in self.resolved:
            return self.into(self.local(NEVER), node.receiver)
        _, item, args = self.resolved[node]
        never = self.types[node].kind == "never"
        self.call(self.local(NEVER) if never else place, item, args, self.operands([node.receiver, *node.arguments]),
                  node.pos, never)

    # Values with parts

    def range(self, place, node):
        _, item, args = self.resolved[node]
        ends = [e for e in (node.low, node.high) if e is not None]
        if node in self.extending:
            for end in ends:
                self.extend(end, self.extending[node])
        operands = self.operands(ends)
        if node.inclusive and node.low is not None:
            operands.append(FALSE)
        self.set(place, ("adt", item, self.types[node], tuple(operands)), node.pos)

    def tuple(self, place, node):
        self.extend_all(node, node.elements)
        self.set(place, ("tuple", tuple(self.operands(node.elements))), node.pos)

    def array(self, place, node):
        self.extend_all(node, node.elements)
        self.set(place, ("array", tuple(self.operands(node.elements))), node.pos)

    def repeat(self, place, node):
        self.extend_all(node, [node.element])
        self.set(place, ("repeat", self.operand(node.element), self.types[node].args[1]), node.pos)

    def struct(self, place, node):
        _, item, args = self.resolved[node]
        self.extend_all(node, [f.value for f in node.fields])
        known = fields(item)
        operands = [None] * len(known)
        values = [f.value for f in node.fields]
        rest = node.rest if node.rest is not None and node.rest is not True else None
        after = [rest] if rest is not None else []
        for number, one in enumerate(node.fields):
            operands[self.resolved[one]] = self.operand(one.value, values[number + 1:] + after)
        if rest is not None:
            source = self.place(rest)
            for number, field in enumerate(known):
                if operands[number] is None:
                    type = self.normal(substitute(field.type, args))
                    operands[number] = self.take(self.field(source, number), type, node.pos)
        self.set(place, ("adt", item, self.types[node], tuple(operands)), node.pos)

    def closed(self, place, node):
        """A closure takes what it captures."""
        closure = self.resolved[node]
        operands = []
        for capture in closure.captures:
            source = self.variable(capture.place.local)
            for step, before in zip(capture.place.steps, capture.place.types):
                if step[0] == "deref":
                    source = self.deref(source, before)
                else:
                    source = self.field(source, step[1], step[2])
            type = self.normal(capture.type)
            if capture.mode == 2:
                operands.append(self.take(source, type, node.pos))
            else:
                one = self.local(type)
                self.set(one, ("ref", source, capture.mode == 1), node.pos)
                operands.append(("move", one))
        self.set(place, ("closure", self.types[node], tuple(operands)), node.pos)

    # Blocks

    def inner_block(self, place, node):
        kind = node.kind
        if kind == "try":
            return self.try_block(place, node)
        after = None
        if node.label is not None:
            after = self.fresh()
            self.exits[node] = Exit(after, None, len(self.scopes), place)
        self.push()
        for statement in node.statements:
            self.statement(statement)
        value = node.value
        if value is not None:
            if node in self.extending:
                self.extend(value, self.extending[node])
            if self.edition >= 2024:
                self.terminating(self.into, place, value)
            else:
                self.into(place, value)
        elif self.types[node].kind != "never":
            self.set(place, ("use", nothing(UNIT)), node.end or node.pos)
        self.pop()
        if after is not None:
            self.goto(after)
            self.block = after

    def try_block(self, place, node):
        inner = self.tables.extra[node]
        after = self.fresh()
        self.trying.append(Exit(after, None, len(self.scopes), place))
        type = self.type_after(inner)
        output = self.local(type)
        self.into(output, inner)
        self.schedule(output, type, self.temporaries)
        self.trying.pop()
        _, method, args = self.resolved[node]
        self.call(place, method, args, [("move", output)], node.pos)
        self.goto(after)
        self.block = after

    def statement(self, node):
        kind = node.__class__
        if kind is ExpressionStatement:
            self.terminating(self.discard, node.expression)
        elif kind is Let:
            self.let(node)

    def discard(self, node):
        type = self.type_after(node)
        if type is UNIT:
            self.into(self.nowhere(), node)
        else:
            self.temporary(node)

    def let(self, node):
        block = len(self.scopes) - 1
        pattern, value = node.pattern, node.value
        if value is None:
            return self.declare_all(pattern, block)
        if node.is_super:
            block = self.temporaries
        self.extend(value, block)
        outside, self.temporaries = self.temporaries, self.push()
        simple = self.simple_binding(pattern)
        if simple is not None and node.otherwise is None:
            place = self.slot(simple)
            self.into(place, value)
            self.pop()
            self.temporaries = outside
            self.schedule(place, simple.type, block)
            return
        if self.has_reference(pattern):
            self.extend_operand(value, block)
        if node.otherwise is None and pattern.__class__ is WildPattern and self.is_place(value):
            self.place(value)
        elif node.otherwise is None:
            place = self.place(value)
            self.bind_irrefutable(place, pattern, block)
        else:
            wrong = self.fresh()
            place = self.place(value)
            self.test(place, pattern, (wrong, len(self.scopes) - 1), block)
            here = self.block
        self.pop()
        self.temporaries = outside
        if node.otherwise is not None:
            here, self.block = self.block, wrong
            # The variables of the pattern have no value here, and `drops` finds that out.
            self.into(self.local(NEVER), node.otherwise)
            self.end(("unreachable",))
            self.block = here

    def extend_all(self, node, elements):
        if node in self.extending:
            for element in elements:
                self.extend(element, self.extending[node])

    def extend(self, node, scope):
        """The references in the value of a `let` keep what they refer to until the end of the block."""
        kind = node.__class__
        if kind is Borrow:
            self.extend_operand(node.operand, scope)
        elif kind in (Parenthesized, Cast):
            self.extend(node.value, scope)
        elif kind in (Tuple, Array, StructExpression, Repeat, Range, FormatArguments):
            self.extending[node] = scope
        elif kind is Call:
            if self.type_after(node.function).kind == "item" and self.type_after(node.function).item.kind != "fn":
                self.extending[node] = scope
        elif kind is Block:
            if node.kind in ("", "unsafe") and node.value is not None:
                self.extending[node] = scope
                self.extend(node.value, scope)
        elif kind is If:
            self.extending[node] = scope
            self.extend(node.then, scope)
            if node.otherwise is not None:
                self.extend(node.otherwise, scope)
        elif kind is Match:
            for arm in node.arms:
                self.extend(arm.body, scope)

    def extend_operand(self, node, scope):
        """The operand of an extended reference, and what it is a part of."""
        while True:
            self.extended[node] = scope
            kind = node.__class__
            if kind is Parenthesized:
                node = node.value
            elif kind is Field:
                node = node.base
            elif kind is Index:
                node = node.base
            elif kind is Unary and node.operator == "*":
                node = node.operand
            else:
                self.extend(node, scope)
                return

    # Control flow

    def condition(self, node, wrong):
        """Go on if a condition holds. `wrong` is where to go if not, and how many scopes stay there."""
        kind = node.__class__
        if kind is Let:
            place = self.place(node.value)
            self.test(place, node.pattern, wrong, len(self.scopes) - 1)
        elif kind is Binary and node.operator == "&&":
            self.condition(node.left, wrong)
            self.condition(node.right, wrong)
        elif kind is Binary and node.operator == "||" and not self.adjustments.get(node):
            fine, second = self.fresh(), self.fresh()
            self.condition(node.left, (second, len(self.scopes)))
            self.goto(fine)
            self.block = second
            self.condition(node.right, wrong)
            self.goto(fine)
            self.block = fine
        elif kind is Parenthesized and not self.adjustments.get(node):
            self.condition(node.value, wrong)
        elif kind is Unary and node.operator == "!" and not self.adjustments.get(node) and (
                self.type_after(node.operand) is BOOL):
            fine = self.fresh()
            self.condition(node.operand, (fine, len(self.scopes)))
            self.goto(self.way_out(wrong))
            self.block = fine
        else:
            found = self.terminating(self.kept_condition, node)
            if self.type_after(node).kind == "never":
                return
            fine = self.fresh()
            self.end(("switch", found, ((0, self.way_out(wrong)),), fine))
            self.block = fine

    def kept_condition(self, node):
        found = self.operand(node)
        if found[0] != "constant" and (found[1][1] or found[1][0] <= self.mir.parameters):
            kept = self.local(BOOL)
            self.set(kept, ("use", found), node.pos)
            found = "copy", kept
        return found

    def has_let(self, node):
        return node.__class__ is Let or node.__class__ is Binary and node.operator == "&&" and (
            self.has_let(node.left) or self.has_let(node.right))

    def if_(self, place, node):
        wrong, after = self.fresh(), self.fresh()
        early = self.edition >= 2024
        depth = len(self.scopes)
        outside, self.temporaries = self.temporaries, self.push()
        self.condition(node.condition, (wrong, depth if early else depth + 1))
        self.push()
        self.into(place, node.then)
        self.pop()
        if early:
            self.leave(depth)
        self.goto(after)
        self.block = wrong
        if early:
            self.ends[self.scopes.pop()] = self.opened
            self.temporaries = outside
        if node.otherwise is not None:
            self.into(place, node.otherwise)
        else:
            self.set(place, ("use", nothing(UNIT)), node.pos)
        self.goto(after)
        self.block = after
        if not early:
            self.pop()
            self.temporaries = outside

    def loop(self, place, node):
        again, after = self.fresh(), self.fresh()
        self.exits[node] = Exit(after, again, len(self.scopes), place)
        self.goto(again)
        self.block = again
        self.terminating(self.into, self.nowhere(), node.body)
        self.goto(again)
        self.block = after

    def while_(self, place, node):
        again, after, done = self.fresh(), self.fresh(), self.fresh()
        depth = len(self.scopes)
        self.exits[node] = Exit(after, again, depth, place)
        self.goto(again)
        self.block = again
        outside, self.temporaries = self.temporaries, self.push()
        self.condition(node.condition, (done, depth))
        self.terminating(self.into, self.nowhere(), node.body)
        self.pop()
        self.temporaries = outside
        self.goto(again)
        self.block = done
        self.set(place, ("use", nothing(UNIT)), node.pos)
        self.goto(after)
        self.block = after

    def for_(self, place, node):
        _, into, (source,), following, (own,), (element,) = self.resolved[node]
        pos = node.pos
        depth = len(self.scopes)
        outside, self.temporaries = self.temporaries, self.push()
        iterator = self.local(own)
        self.call(iterator, into, (source,), [self.operand(node.value)], pos)
        self.schedule(iterator, own, len(self.scopes) - 1)
        again, after, done, some = self.fresh(), self.fresh(), self.fresh(), self.fresh()
        self.exits[node] = Exit(after, again, len(self.scopes), place)
        self.goto(again)
        self.block = again
        self.push()
        self.temporaries = len(self.scopes) - 1
        self.exits[node].outer = depth
        borrowed = self.local(reference(own, True))
        self.set(borrowed, ("ref", iterator, True), pos)
        option = make("adt", self.lang["Option"], (element,))
        found = self.local(option)
        self.call(found, following, (own,), [("move", borrowed)], pos)
        self.schedule(found, option, len(self.scopes) - 1)
        which = self.local(USIZE)
        self.set(which, ("variant", found), pos)
        numbers = {v.name: n for n, v in enumerate(variants(option.item))}
        self.end(("switch", ("copy", which), ((numbers["Some"], some),), done))
        self.block = some
        item = found[0], (("variant", numbers["Some"]), ("field", 0))
        self.bind_irrefutable(item, node.pattern, len(self.scopes) - 1)
        self.terminating(self.into, self.nowhere(), node.body)
        self.pop()
        self.goto(again)
        self.block = done
        self.goto(after)
        self.block = after
        self.pop()
        self.temporaries = outside
        self.set(place, ("use", nothing(UNIT)), pos)

    def break_(self, place, node):
        target = self.exits[self.resolved[node]]
        if node.value is not None:
            self.into(target.place, node.value)
        else:
            self.set(target.place, ("use", nothing(UNIT)), node.pos)
        self.leave(target.depth)
        self.goto(target.after)
        self.dead()

    def continue_(self, place, node):
        target = self.exits[self.resolved[node]]
        self.leave(target.depth)
        self.goto(target.again)
        self.dead()

    def return_(self, place, node):
        if node.value is not None:
            self.into((0, ()), node.value)
        else:
            self.set((0, ()), ("use", nothing(UNIT)), node.pos)
        self.leave(0)
        self.goto(self.finished)
        self.dead()

    def try_(self, place, node):
        _, branch, args, back, (target, residual) = self.resolved[node]
        operand = self.operand(node.value)
        output, pos = self.types[node], node.pos
        flow = make("adt", signature(branch).output.item, (residual, output))
        found = self.local(flow)
        self.call(found, branch, args, [operand], pos)
        which = self.local(USIZE)
        self.set(which, ("variant", found), pos)
        numbers = {v.name: n for n, v in enumerate(variants(flow.item))}
        fine, wrong = self.fresh(), self.fresh()
        self.end(("switch", ("copy", which), ((numbers["Continue"], fine),), wrong))
        self.block = wrong
        part = found[0], (("variant", numbers["Break"]), ("field", 0))
        exit = self.trying[-1] if self.trying else Exit(self.finished, None, 0, (0, ()))
        self.call(exit.place, back, (target, residual), [self.take(part, residual)], pos)
        self.leave(exit.depth)
        self.goto(exit.after)
        self.block = fine
        if output.kind != "never":
            part = found[0], (("variant", numbers["Continue"]), ("field", 0))
            self.set(place, ("use", self.take(part, output)), pos)

    # Built-in macros

    def format(self, place, node):
        pos, lang = node.pos, self.lang
        if all(isinstance(p, str) for p in node.pieces):
            for argument in node.arguments:
                self.temporary(argument)
            text = "constant", ("bytes", "".join(node.pieces).encode("utf-8", "surrogatepass")), reference(STR)
            self.call(place, self.inherent(lang["format_arguments"], "from_str"), (), [text], pos)
            return
        code, table, following = bytearray(), {}, 0

        def position(argument, trait):
            return table.setdefault((argument, trait), len(table))

        for piece in node.pieces:
            if isinstance(piece, str):
                data = piece.encode("utf-8", "surrogatepass")
                while data:
                    size = min(len(data), 0xFFFF)
                    while size < len(data) and data[size] & 0xC0 == 0x80:
                        size -= 1
                    code += bytes((size,)) if size < 0x80 else b"\x80" + size.to_bytes(2, "little")
                    code += data[:size]
                    data = data[size:]
                continue
            at = len(code)
            code.append(0xC0)
            number_ = position(piece.argument, piece.trait)
            flags = ord(piece.fill) | (piece.sign == "+") << 21 | (piece.sign == "-") << 22 | piece.alternate << 23
            flags |= piece.zero << 24 | (piece.hexadecimal == "x") << 25 | (piece.hexadecimal == "X") << 26
            flags |= (piece.width is not None) << 27 | (piece.precision is not None) << 28
            flags |= {"<": 0, ">": 1, "^": 2, "": 3}[piece.align] << 29
            if flags != 0x60000020:
                code[at] |= 1
                code += flags.to_bytes(4, "little")
                for bit, count in ((1, piece.width), (2, piece.precision)):
                    if count is None:
                        continue
                    indirect = count.__class__ is tuple
                    if indirect:
                        count = position(count[1], "usize")
                    if indirect or count:
                        code[at] |= 1 << bit | indirect << bit + 3
                        code += count.to_bytes(2, "little")
            if number_ != following:
                code[at] |= 8
                code += number_.to_bytes(2, "little")
            following = number_ + 1
        code.append(0)
        scope = self.extending.get(node, self.temporaries)
        outside, self.temporaries = self.temporaries, scope
        places = [self.place(a) for a in node.arguments]
        self.temporaries = outside
        argument, operands = make("adt", lang["format_argument"], ()), []
        for index, trait in table:
            type, place_ = self.type_after(node.arguments[index]), places[index]
            while trait == "usize" and type.kind == "ref":
                place_, type = self.deref(place_, type), type.args[0]
            one = self.local(reference(type))
            self.set(one, ("ref", place_, False), pos)
            made = self.local(argument)
            if trait == "usize":
                self.call(made, self.inherent(argument.item, "from_usize"), (), [("move", one)], pos)
            else:
                self.call(made, self.inherent(argument.item, "new_" + trait), (type,), [("move", one)], pos)
            operands.append(("move", made))
        type = array_of(argument, len(operands))
        array = self.local(type)
        self.set(array, ("array", tuple(operands)), pos)
        self.schedule(array, type, scope)
        one = self.local(reference(type))
        self.set(one, ("ref", array, False), pos)
        template = "constant", ("bytes", bytes(code)), reference(array_of(U8, len(code)))
        self.call(place, self.inherent(lang["format_arguments"], "new"), (value(len(code), USIZE), type.args[1]),
                  [template, ("move", one)], pos)

    def inherent(self, item, name):
        """A function of the type itself."""
        self.program.index()
        for impl in self.program.inherent.get(("adt", item), ()):
            found = impl.members.get((VALUES, name))
            if found is not None:
                return found
        raise RustError("`" + repr(item) + "` has no function `" + name + "`")

    def builtin(self, place, node):
        name = node.name
        if name == "type_ascribe":
            return self.into(place, node.operands[0])
        if name == "offset_of":
            self.set(place, ("offset", self.tables.extra[node], self.offset_path(node)), node.pos)
        elif name == "unreachable":
            self.end(("unreachable",))
            self.dead()
        else:
            raise Unsupported("`builtin # " + name + "`", node.pos)

    def assembly(self, place, node):
        from .assembly import specification
        inputs = [self.operand(o.value) for o in node.operands if o.value is not None]
        targets = [bare(o.target) for o in node.operands if o.target is not None]
        found = self.local(tuple_of([self.type_after(t) for t in targets]))
        self.set(found, ("assembly", specification(node), tuple(inputs)), node.pos)
        if "noreturn" in node.options:
            self.end(("unreachable",))
            self.dead()
            return
        for number, target in enumerate(targets):
            self.set(self.place(target), ("use", ("copy", self.field(found, number))), node.pos)
        self.set(place, ("use", nothing(UNIT)), node.pos)

    def offset_path(self, node):
        """The names of the fields in `a.b.0`."""
        def text(token):
            return "".join(map(text, token.items)) if token.kind == "group" else token.text
        return tuple([n.removeprefix("r#") for n in "".join(map(text, node.operands[1])).split(".") if n])

    def let_condition(self, place, node):
        self.lazy(place, node)

    # Whole bodies

    def body(self, inputs, output, value, patterns):
        """`patterns` are the variables or the patterns of the parameters."""
        mir = self.mir
        self.local(output)
        mir.parameters = len(inputs)
        self.finished = self.fresh()
        self.push()
        for number, type in enumerate(inputs):
            found = patterns[number]
            self.local(type, found.name if isinstance(found, Local) else None)
            self.schedule((number + 1, ()), type, 0)
        for number, found in enumerate(patterns):
            if isinstance(found, Local):
                self.slots[found] = number + 1, ()
            elif found is not None:
                simple = self.simple_binding(found)
                if simple is not None:
                    self.slots[simple] = number + 1, ()
                else:
                    self.bind_irrefutable((number + 1, ()), found, 0)
        self.terminating(self.into, (0, ()), value)
        self.pop()
        self.goto(self.finished)
        self.block = self.finished
        self.end(("return",))
        for block in mir.blocks:
            if block.end is None:
                block.end = "unreachable",
        # The result and the parameters have a value from the start.
        mir.homes = {n: (h.number, self.ends[h]) for n, h in self.homes.items() if h is not None and n > mir.parameters}
        from .drops import elaborate
        return elaborate(simplify(mir), self)


def _unsupported(self, place, node):
    raise Unsupported("this expression", node.pos)


_INTO = {
    PathExpression: Builder.path, Unary: Builder.unary, Binary: Builder.binary, Assign: Builder.assign,
    AssignOperator: Builder.assign_operator, Borrow: Builder.borrowed, Call: Builder.calls,
    MethodCall: Builder.method_call, Field: Builder.value_of_place, Index: Builder.value_of_place,
    Range: Builder.range, Tuple: Builder.tuple, Array: Builder.array, Repeat: Builder.repeat,
    StructExpression: Builder.struct, Block: Builder.inner_block, Let: Builder.let_condition, If: Builder.if_,
    Match: Builder.match, Loop: Builder.loop, While: Builder.while_, For: Builder.for_, Closure: Builder.closed,
    Return: Builder.return_, Break: Builder.break_, Continue: Builder.continue_, Try: Builder.try_,
    Await: _unsupported, Cast: Builder.cast, Parenthesized: Builder.parenthesized,
    FormatArguments: Builder.format, Builtin: Builder.builtin, Assembly: Builder.assembly,
}


def lowered(item):
    """The control flow of a function, a constant or a static."""
    data = item.__dict__
    found = data.get("mir")
    if found is None:
        tables = check(item)
        builder = Builder(tables, item, item.module, item, None, item.pos)
        if item.kind == "fn":
            known = signature(item)
            inputs = [builder.normal(t) for t in known.inputs]
            output = builder.normal(known.output)
            parameters = tables.parameters
            patterns = [p if isinstance(p, Local) else p[0] for p in parameters]
            found = builder.body(inputs, output, body_of(item), patterns)
        else:
            found = builder.body([], tables.result, tables.value, [])
        data["mir"] = found
    return found


def lowered_closure(closure):
    """The control flow of a closure. Its first parameter is what it captured, or a reference to that."""
    if closure.mir is None:
        builder = Builder(closure.tables, closure.owner, closure.module, closure, closure, closure.node.pos)
        from .items import identity
        own = make("closure", closure, identity(closure.owner) if closure.owner is not None else ())
        if closure.kind < 2:
            own = reference(own, closure.kind == 1)
        patterns = [None] + [p.pattern for p in closure.node.parameters]
        closure.mir = builder.body([own, *closure.inputs], closure.output, closure.node.body, patterns)
    return closure.mir


def lowered_inline(constant):
    if constant.mir is None:
        builder = Builder(constant.tables, constant.item, constant.module, constant, constant.closure, constant.node.pos)
        constant.mir = builder.body([], constant.type, constant.node, [])
    return constant.mir
