"""Patterns as tests and bindings (Reference: patterns, match expressions).

A pattern first becomes a tree that does not depend on how it was written:

    ("any",)                            matches everything
    ("bind", variable, how, inner)      how: "move", "ref" or "ref mut"
    ("deref", through, inner)           what a reference or a `Box` refers to
    ("parts", ((number, inner), ...))   fields of a struct or a tuple
    ("variant", item, parts)
    ("is", value)                       an integer, a `bool` or a `char`
    ("range", low, high)                the same, with both ends or None
    ("between", low, high, inclusive)   operands, for floating-point numbers and unknown constants
    ("equal", operand, type)            compared with `==`
    ("slice", first, rest, last, length)    lists of patterns; `rest` is None without `..`; the length of an array
    ("or", patterns)

The arms of a `match` are tried in order. As long as neighbouring arms look at the same place, one switch decides
between them.
"""
from __future__ import annotations

from .inference import Local
from .items import fields, variants
from .names import VALUES
from .syntax import *
from .tokens import Unsupported
from .types import BOOL, USIZE, array_of, reference, substitute

ANY = "any",
_WHOLE = frozenset(("int", "bool", "char"))


class Arm:
    __slots__ = ("node", "entry", "locals")

    def __init__(self, node, entry):
        self.node, self.entry, self.locals = node, entry, []


class Candidate:
    """One way into an arm: what is left to test, as (place, pattern), and the variables that are bound by then."""
    __slots__ = ("pairs", "binds", "arm")

    def __init__(self, pairs, binds, arm):
        self.pairs, self.binds, self.arm = pairs, binds, arm


class Matching:
    # Patterns

    def simple_binding(self, node):
        """The variable if the pattern only gives a name to the whole value."""
        while node.__class__ is Parenthesized:
            node = node.value
        if node.__class__ is BindingPattern and node.inner is None:
            found = self.resolved[node]
            if found.__class__ is Local and self.tables.modes[node] == "move":
                return found
        return None

    def has_reference(self, node):
        kind = node.__class__
        if kind is BindingPattern:
            return self.tables.modes.get(node, "move") != "move" and node.reference is not None or (
                node.inner is not None and self.has_reference(node.inner))
        if kind in (TuplePattern, SlicePattern, TupleStructPattern):
            return any(map(self.has_reference, node.elements))
        if kind is StructPattern:
            return any(self.has_reference(f.pattern) for f in node.fields)
        if kind is OrPattern:
            return any(map(self.has_reference, node.alternatives))
        return kind is BoxPattern and self.has_reference(node.inner)

    def pattern(self, node):
        table = self.tables.extra.setdefault("patterns", {})
        found = table.get(node)
        if found is None:
            found = _PATTERN[node.__class__](self, node)
            if found != ANY:
                for type in reversed(self.tables.implicit.get(node, ())):
                    found = "deref", type, found
            table[node] = found
        return found

    def wild_pattern(self, node):
        return ANY

    def binding_pattern(self, node):
        found = self.resolved[node]
        if found.__class__ is not Local:
            return self.constant_pattern(node, found)
        inner = self.pattern(node.inner) if node.inner is not None else ANY
        return "bind", found, self.tables.modes[node], inner

    def path_pattern(self, node):
        return self.constant_pattern(node, self.resolved[node])

    def constant_pattern(self, node, found):
        kind, item, args = found
        type = self.types[node]
        if kind == "unit":
            return ("variant", item, ()) if item.kind == "variant" else ANY
        return self.compared(("constant", ("const", item, args), type), type, node.pos)

    def compared(self, operand, type, pos):
        """The pattern that a constant stands for."""
        from .evaluation import pattern_value
        found = pattern_value(operand, self)
        if found is not None:
            return found
        if type.kind == "float":
            return "between", operand, operand, True
        return "equal", operand, type

    def literal_pattern(self, node):
        value, type = node.value, self.types[node]
        operand = self.constant(value)
        if operand is None:
            operand = "constant", ("inline", self.inline(value)), type
        elif operand[1][0] == "scalar" and type.kind in _WHOLE:
            return "is", operand[1][1]
        elif operand[1][0] == "bytes" and self.types[value].args[0].kind != "str":
            data = [("is", b) for b in operand[1][1]]
            inner = self.types[value].args[0]
            return "deref", type, ("slice", data, None, [], len(data) if inner.kind == "array" else None)
        elif operand[1][0] == "bytes":
            return "equal", operand, type
        return self.compared(operand, type, node.pos)

    def end_of_range(self, node, type):
        from .evaluation import pattern_value
        operand = self.constant(node)
        if operand is None:
            operand = "constant", ("inline", self.inline(node)), type
        if operand[1][0] == "scalar" and type.kind in _WHOLE:
            return operand[1][1], operand
        found = pattern_value(operand, self)
        return found[1] if found is not None and found[0] == "is" else None, operand

    def range_pattern(self, node):
        type = self.types[node]
        low, first = self.end_of_range(node.low, type) if node.low is not None else (None, None)
        high, last = self.end_of_range(node.high, type) if node.high is not None else (None, None)
        if (low is None) != (first is None) or (high is None) != (last is None):
            return "between", first, last, node.inclusive
        return "range", low, high - (not node.inclusive) if high is not None else None

    def ref_pattern(self, node):
        inner = self.pattern(node.inner)
        return ANY if inner == ANY else ("deref", self.types[node], inner)

    def parts(self, elements, count):
        rest = self.rest_position(elements)
        found = []
        for number, element in enumerate(elements):
            if number != rest:
                inner = self.pattern(element)
                if inner != ANY:
                    found.append((number if rest is None or number < rest else number - len(elements) + count, inner))
        return tuple(found)

    @staticmethod
    def rest_position(elements):
        for number, element in enumerate(elements):
            if element.__class__ is RestPattern or element.__class__ is BindingPattern and (
                    element.inner.__class__ is RestPattern):
                return number
        return None

    def tuple_pattern(self, node):
        found = self.parts(node.elements, len(self.types[node].args))
        return ("parts", found) if found else ANY

    def tuple_struct_pattern(self, node):
        item = self.resolved[node][1]
        found = self.parts(node.elements, len(fields(item)))
        return self.whole(item, found)

    def whole(self, item, found):
        if item.kind == "variant":
            return "variant", item, found
        return ("parts", found) if found else ANY

    def struct_pattern(self, node):
        found = [(self.resolved[f], self.pattern(f.pattern)) for f in node.fields]
        return self.whole(self.resolved[node][1], tuple([f for f in found if f[1] != ANY]))

    def slice_pattern(self, node):
        type, elements = self.types[node], node.elements
        rest = self.rest_position(elements)
        inner = [self.pattern(e) if n != rest else None for n, e in enumerate(elements)]
        middle, last = None, []
        if rest is not None:
            one = elements[rest]
            middle = ANY
            if one.__class__ is BindingPattern:
                bound = self.tables.extra[one]
                middle = "bind", self.resolved[bound], self.tables.modes[bound], ANY
            inner, last = inner[:rest], inner[rest + 1:]
        length = type.args[1].item if type.kind == "array" and type.args[1].kind == "value" else (
            -1 if type.kind == "array" else None)
        return "slice", inner, middle, last, length

    def or_pattern(self, node):
        return "or", tuple([self.pattern(a) for a in node.alternatives])

    def box_pattern(self, node):
        inner = self.pattern(node.inner)
        return ANY if inner == ANY else ("deref", self.types[node], inner)

    def unsupported_pattern(self, node):
        raise Unsupported("this pattern", node.pos)

    # Candidates

    def simplified(self, candidate):
        """Take everything from the pairs that needs no test. The alternatives of `|` become candidates."""
        work, pairs, binds = list(reversed(candidate.pairs)), [], list(candidate.binds)
        while work:
            place, pattern = work.pop()
            kind = pattern[0]
            if kind == "any":
                continue
            if kind == "bind":
                binds.append((pattern[1], pattern[2], place))
                work.append((place, pattern[3]))
            elif kind == "deref":
                work.append((self.deref(place, pattern[1]), pattern[2]))
            elif kind == "parts":
                work += [(self.field(place, n), inner) for n, inner in reversed(pattern[1])]
            elif kind == "variant" and len(variants(pattern[1].parent)) == 1:
                work += [(self.field(place, n, pattern[1]), inner) for n, inner in reversed(pattern[2])]
            elif kind == "slice" and (pattern[4] is not None and pattern[4] >= 0 or pattern[2] is not None and not (
                    pattern[1] or pattern[3])):
                work += reversed(self.elements(place, pattern))
            else:
                pairs.append((place, pattern))
        for number, (place, pattern) in enumerate(pairs):
            if pattern[0] == "or":
                if any(p == ANY for p in pattern[1]):
                    return self.simplified(Candidate(pairs[:number] + pairs[number + 1:], binds, candidate.arm))
                found = []
                for one in pattern[1]:
                    found += self.simplified(Candidate(pairs[:number] + [(place, one)] + pairs[number + 1:], binds,
                                                       candidate.arm))
                return found
        return [Candidate(pairs, binds, candidate.arm)]

    def elements(self, place, pattern):
        _, first, rest, last, length = pattern
        found = [(self.step_into(place, ("at", n, False)), p) for n, p in enumerate(first) if p != ANY]
        if rest is not None and rest != ANY:
            found.append((self.step_into(place, ("slice", len(first), len(last))), rest))
        return found + [(self.step_into(place, ("at", len(last) - n, True)), p) for n, p in enumerate(last) if p != ANY]

    def decide(self, candidates, otherwise):
        """Go to the first candidate that fits, or to the block `otherwise`."""
        found = []
        for candidate in candidates:
            found += self.simplified(candidate)
        candidates = found
        while candidates:
            first = candidates[0]
            if not first.pairs:
                if first.arm.node is None or first.arm.node.guard is None:
                    self.reached(first, None)
                    return
                following = self.fresh()
                self.reached(first, following)
                self.block, candidates = following, candidates[1:]
                continue
            place, pattern = first.pairs[0]
            if pattern[0] in ("is", "variant"):
                candidates = self.switch(candidates, place, pattern[0], otherwise)
            else:
                rest = candidates[1:]
                following = self.fresh() if rest else otherwise
                more = self.single(place, pattern, following)
                self.decide([Candidate(more + first.pairs[1:], first.binds, first.arm)], following)
                if not rest:
                    return
                self.block, candidates = following, rest
        self.goto(otherwise)

    def switch(self, candidates, place, kind, otherwise):
        """Tell the candidates at the start apart that test the same place. It gives those that are left."""
        cases, count = {}, 0
        for candidate in candidates:
            for number, (where, pattern) in enumerate(candidate.pairs):
                if where == place and pattern[0] == kind:
                    break
            else:
                break
            key, more = pattern[1], []
            if kind == "variant":
                more = [(self.field(place, n, key), inner) for n, inner in pattern[2]]
                key = self.variant_number(key)
            if key not in cases:
                cases[key] = []
            cases[key].append(Candidate(more + candidate.pairs[:number] + candidate.pairs[number + 1:],
                                        candidate.binds, candidate.arm))
            count += 1
        rest = candidates[count:]
        following = self.fresh() if rest else otherwise
        if kind == "variant":
            which = self.local(USIZE)
            self.set(which, ("variant", place))
            tested = "copy", which
        else:
            tested = "copy", place
        targets = [(key, self.fresh()) for key in cases]
        self.end(("switch", tested, tuple(targets), following))
        for key, block in targets:
            self.block = block
            self.decide(cases[key], following)
        if rest:
            self.block = following
        else:
            self.dead()
            self.goto(otherwise)
            self.dead()
        return rest

    def single(self, place, pattern, wrong):
        """Test one pattern, and go to `wrong` if it does not fit. It gives what is left to test after that."""
        kind = pattern[0]
        if kind == "range":
            _, low, high = pattern
            type = self.place_type(place)
            for operator, end in ((">=", low), ("<=", high)):
                if end is not None:
                    self.compare(operator, ("copy", place), ("constant", ("scalar", end), type), wrong)
            return []
        if kind == "between":
            _, low, high, inclusive = pattern
            for operator, end in ((">=", low), ("<=" if inclusive else "<", high)):
                if end is not None:
                    self.compare(operator, ("copy", place), end, wrong)
            return []
        if kind == "equal":
            _, operand, type = pattern
            self.equal_values(place, operand, type, wrong)
            return []
        _, first, rest, last, _ = pattern
        length = self.local(USIZE)
        self.set(length, ("length", place))
        self.compare("==" if rest is None else ">=", ("copy", length),
                     ("constant", ("scalar", len(first) + len(last)), USIZE), wrong)
        return self.elements(place, pattern)

    def compare(self, operator, a, b, wrong):
        found, fine = self.local(BOOL), self.fresh()
        self.set(found, ("binary", operator, a, b))
        self.end(("switch", ("copy", found), ((0, wrong),), fine))
        self.block = fine

    def equal_values(self, place, operand, type, wrong):
        """`place == constant` through `PartialEq`."""
        kept = self.local(type)
        self.set(kept, ("use", operand))
        own = type
        one, two = place, kept
        while own.kind == "ref":
            own = own.args[0]
            one, two = self.deref(one, type), self.deref(two, type)
        arguments = []
        for part in (one, two):
            found = self.local(reference(own))
            self.set(found, ("ref", part, False))
            arguments.append(("move", found))
        answer, fine = self.local(BOOL), self.fresh()
        self.call(answer, self.lang["eq"].members[VALUES, "eq"], (own, own), arguments, 0)
        self.end(("switch", ("copy", answer), ((0, wrong),), fine))
        self.block = fine

    def place_type(self, place):
        """The type of a real place."""
        local, steps = place
        type, variant = self.mir.locals[local].type, None
        for step in steps:
            kind = step[0]
            if kind == "variant":
                variant = variants(type.item)[step[1]]
                continue
            if kind == "field":
                if type.kind == "tuple":
                    type = type.args[step[1]]
                elif type.kind == "closure":
                    type = self.normal(substitute(type.item.captures[step[1]].type, type.args))
                else:
                    type = self.normal(substitute(fields(variant or type.item)[step[1]].type, type.args))
            elif kind == "slice":
                if type.kind == "array":
                    type = array_of(type.args[0], type.args[1].item - step[1] - step[2])
            else:
                type = type.args[0]
            variant = None
        return type

    # Results

    def reached(self, candidate, otherwise):
        """A candidate fits: bind its variables, look at the guard, and go to the arm."""
        arm = candidate.arm
        guard = arm.node.guard if arm.node is not None else None
        if guard is not None:
            late = []
            for bind in candidate.binds:
                local, how, place = bind
                if how == "move" and not self.is_copy(local.type):
                    self.aliases[local] = place
                    late.append(bind)
                else:
                    self.bind(bind, None)
            outside, self.temporaries = self.temporaries, self.push()
            self.condition(guard, (otherwise, len(self.scopes) - 1))
            if self.has_let(guard):
                # The variables of a `let` in the guard belong to the arm.
                scope = self.scopes[-1]
                bound = {p[0] for p in self.slots.values()}
                for local in scope.drops:
                    if local in bound and local not in arm.locals:
                        arm.locals.append(local)
                scope.drops = [d for d in scope.drops if d not in bound]
            self.pop()
            self.temporaries = outside
            for bind in late:
                self.aliases.pop(bind[0], None)
                self.bind(bind, None)
        else:
            for bind in candidate.binds:
                self.bind(bind, None)
        self.goto(arm.entry)
        self.dead()

    def bind(self, bind, scope):
        local, how, place = bind
        target = self.slot(local)
        if how == "move":
            self.set(target, ("use", self.take(place, local.type, local.pos)), local.pos)
            if scope is not None:
                self.schedule(target, local.type, scope)
        else:
            self.set(target, ("ref", place, how == "ref mut"), local.pos)

    def test(self, place, node, wrong, scope):
        """Go on with the variables of a pattern bound, or leave to `wrong`."""
        arm = Arm(None, self.fresh())
        candidate = Candidate([(place, self.pattern(node))], [], arm)
        self.decide([candidate], self.way_out(wrong))
        self.block = arm.entry
        self.declare_all(node, scope)

    def declare_all(self, node, scope):
        """Destroy the variables of a pattern at the end of a scope."""
        for local in self.variables(self.pattern(node), {}):
            self.schedule(self.slot(local), local.type, scope)

    def variables(self, pattern, found):
        """The variables of a pattern that hold values of their own, in order."""
        kind = pattern[0]
        if kind == "bind":
            found.setdefault(pattern[1])
            self.variables(pattern[3], found)
        elif kind == "deref":
            self.variables(pattern[2], found)
        elif kind == "parts":
            for _, inner in pattern[1]:
                self.variables(inner, found)
        elif kind == "variant":
            for _, inner in pattern[2]:
                self.variables(inner, found)
        elif kind == "slice":
            for inner in pattern[1] + ([pattern[2]] if pattern[2] is not None else []) + pattern[3]:
                self.variables(inner, found)
        elif kind == "or":
            self.variables(pattern[1][0], found)
        return found

    def bind_irrefutable(self, place, node, scope):
        """A pattern that always fits, or that no value can fail."""
        candidate = Candidate([(place, self.pattern(node))], [], Arm(None, None))
        found = self.simplified(candidate)
        if len(found) == 1 and not found[0].pairs:
            for bind in found[0].binds:
                self.bind(bind, scope)
            return
        never = self.fresh()
        candidate.arm.entry = self.fresh()
        self.decide([candidate], never)
        self.block = never
        self.end(("unreachable",))
        self.block = candidate.arm.entry
        self.declare_all(node, scope)

    def match(self, place, node):
        value = self.place(node.value)
        if not node.arms:
            self.end(("unreachable",))
            return self.dead()
        arms, candidates = [], []
        for one in node.arms:
            arm = Arm(one, self.fresh())
            arms.append(arm)
            candidates.append(Candidate([(value, self.pattern(one.pattern))], [], arm))
        never = self.fresh()
        self.decide(candidates, never)
        self.block = never
        self.end(("unreachable",))
        after = self.fresh()
        for arm in arms:
            self.block = arm.entry
            outside, self.temporaries = self.temporaries, self.push()
            self.declare_all(arm.node.pattern, len(self.scopes) - 1)
            self.scopes[-1].drops += arm.locals
            if arm.node.guard is not None:  # It was evaluated before this scope, with these variables.
                for local in (*[self.slot(v)[0] for v in self.variables(self.pattern(arm.node.pattern), {})], *arm.locals):
                    self.homes[local] = self.scopes[-2] if len(self.scopes) > 1 else None
            self.push()
            self.temporaries = len(self.scopes) - 1
            self.into(place, arm.node.body)
            self.pop()
            self.pop()
            self.temporaries = outside
            self.goto(after)
        self.block = after


_PATTERN = {
    WildPattern: Matching.wild_pattern, BindingPattern: Matching.binding_pattern, PathPattern: Matching.path_pattern,
    LiteralPattern: Matching.literal_pattern, RangePattern: Matching.range_pattern, RefPattern: Matching.ref_pattern,
    TuplePattern: Matching.tuple_pattern, TupleStructPattern: Matching.tuple_struct_pattern,
    StructPattern: Matching.struct_pattern, SlicePattern: Matching.slice_pattern, OrPattern: Matching.or_pattern,
    BoxPattern: Matching.box_pattern, DerefPattern: Matching.unsupported_pattern,
    GuardPattern: Matching.unsupported_pattern, RestPattern: Matching.wild_pattern,
}
