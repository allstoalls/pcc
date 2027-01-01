"""The check of function bodies: the type of every expression (Reference: expressions, statements)."""
from __future__ import annotations

from .inference import Adjustment, Merge
from .items import (elaborate, fields, generics, identity, item_bounds, parsed, predicates,
                    signature, substitute_predicate, type_of)
from .names import TYPES, VALUES, Def, Primitive, resolve
from .parser import Parser
from .patterns import Patterns
from .syntax import *
from .tokens import RustError, Unsupported
from .traits import MAYBE, NO, Closure as ClosureOf
from .types import (BOOL, CHAR, F64, I32, NEVER, PRIMITIVES, STR, U8, UNIT, USIZE, VARIABLES, Type,
                    array_of, describe, function, make, pointer, rebuild, reference, slice_of, substitute,
                    substitute_all, tuple_of, variable)

_OPERATORS = {"+": "add", "-": "sub", "*": "mul", "/": "div", "%": "rem", "&": "bitand", "|": "bitor", "^": "bitxor",
              "<<": "shl", ">>": "shr"}
_COMPARISONS = {"==": ("eq", "eq"), "!=": ("eq", "ne"), "<": ("partial_ord", "lt"), "<=": ("partial_ord", "le"),
                ">": ("partial_ord", "gt"), ">=": ("partial_ord", "ge")}
_CALLS = (("fn", "call", "ref"), ("fn_mut", "call_mut", "ref mut"), ("fn_once", "call_once", None))
_FUNCTION_KINDS = {"fn": 0, "fn_mut": 1, "fn_once": 2}


class Target:
    """A loop or a block that `break` can leave."""
    __slots__ = ("label", "merge", "loop", "left", "node", "depth")

    def __init__(self, label, merge, loop, node, depth):
        self.label, self.merge, self.loop, self.node, self.depth = label, merge, loop, node, depth
        self.left = False


class Body(Patterns):
    """The check of one body with the closures in it."""

    def __init__(self, item, module=None):
        super().__init__(item, module)
        self.targets, self.diverges, self.returns, self.casts, self.hidden = [], False, None, [], {}
        self.calls, self.closures, self.trying, self.defining = [], [], [], {}

    # Entry points

    def function(self):
        """Check the body of a function."""
        item = self.item
        found, node = signature(item), item.node
        self.defining = dict.fromkeys(defined_aliases(item), ())
        inputs = [self.normalize(self.own_opaque(t, node.pos), node.pos) for t in found.inputs]
        output = self.normalize(self.own_opaque(found.output, node.pos), node.pos)
        tables = self.tables
        trees = []
        if node.receiver is not None:
            local = self.declare("self", 0, inputs[0], node.receiver.mutable and not node.receiver.reference, node.pos)
            tables.parameters.append(local)
            inputs = inputs[1:]
        for parameter, type in zip([p for p in node.parameters if p.type is not None], inputs):
            trees.append((parameter.pattern, type))
        for pattern, type in trees:
            tables.parameters.append((pattern, type))
            self.bind_pattern(pattern, type)
        body = body_of(item)
        self.returned(body, output)
        return self.finish()

    def returned(self, body, output):
        """Check the value of a function or a closure against its result type."""
        self.returns = Merge(self, output)
        self.returns.type = output
        found = self.expression(body, output)
        if not self.known(found).kind == "never":
            self.coerce(body, found, output)
        else:
            self.coerce(body, NEVER, output)

    def constant(self, expression, type):
        """Check the value of a constant."""
        type = self.normalize(type, expression.pos)
        self.tables.value = expression
        self.tables.result = type
        found = self.expression(expression, type)
        self.coerce(expression, found, type)
        return self.finish()

    def own_opaque(self, type, pos):
        """The type with the opaque types that this function decides replaced by variables."""
        if type.kind == "opaque" and (type.item.item is self.item or type.item.item in self.defining):
            found = self.hidden.get(type.item)
            if found is None:
                found = self.hidden[type.item] = variable("type", pos)
                if type.item.item is not self.item:
                    self.defining[type.item.item] = type.args
                for predicate in item_bounds(type):
                    self.require(self.replaced(predicate, pos), pos)
            return found
        if not type.args and type.kind != "dyn":
            return type
        return rebuild(type, lambda t: self.own_opaque(t, pos))

    def replaced(self, predicate, pos):
        args = tuple([self.own_opaque(a, pos) for a in predicate[2]])
        if predicate[0] == "trait":
            return "trait", predicate[1], args
        return "type", predicate[1], args, self.own_opaque(predicate[3], pos)

    # The end

    def finish(self):
        """Decide what is left open and write the types down."""
        self.progress()
        self.fall_back()
        self.progress()
        for node, found, target in self.casts:
            self.cast_now(node, found, target)
        self.progress()
        self.fall_back()
        self.progress()
        tables = self.tables
        self.write()
        from .captures import analyze
        for closure in self.closures:
            analyze(closure, tables, self)
            for wanted in closure.needed:
                if closure.kind > wanted:
                    self.error("the closure implements `" + ("Fn", "FnMut", "FnOnce")[closure.kind] + "`, but `" + (
                        "Fn", "FnMut")[wanted] + "` is needed", closure.node.pos)
        self.progress()
        for predicate, pos, _ in self.waiting:
            answer = self.engine.evaluate(predicate, 0, ())
            if answer == NO:
                self.unproved(predicate, pos)
            if answer == MAYBE:
                self.error("type annotations needed: cannot decide " + repr(predicate), pos)
        for opaque, found in self.hidden.items():
            opaque.hidden = self.engine.resolve(found)
            if opaque.item is not self.item:  # In terms of the parameters of the alias.
                places = {a: p for a, p in zip(self.defining[opaque.item], identity(opaque.item)) if a.kind == "param"}
                opaque.hidden = renamed(opaque.hidden, places)
        if self.closures:  # What was found out about them holds only until their signatures were known.
            for environment in (self.engine.environment, self.program.concrete):
                environment.cache.clear()
                environment.normal.clear()
        return tables

    def fall_back(self):
        """What a type that nothing decides becomes."""
        for found in self.numbers:
            if found.item.value is None:
                self.engine.bind(found.item, I32 if found.item.kind == "integer" else F64)
        self.numbers = []
        for found in self.diverging:
            found = self.engine.shallow(found)
            if found.kind == "infer":
                self.engine.bind(found.item, UNIT if self.module.crate.edition < 2024 else NEVER)
        self.diverging = []

    def write(self):
        """Replace the variables in the tables by what they stand for."""
        tables, final = self.tables, self.final
        for node, found in tables.types.items():
            tables.types[node] = final(found, node)
        for node, steps in tables.adjustments.items():
            for step in steps:
                step.type = final(step.type, node)
        for node, steps in tables.implicit.items():
            tables.implicit[node] = [final(t, node) for t in steps]
        for local in tables.locals:
            local.type = final(local.type, local)
        for node, found in tables.resolved.items():
            if type(found) is tuple:
                tables.resolved[node] = tuple([
                    tuple([final(t, node) for t in part]) if type(part) is tuple else
                    final(part, node) if isinstance(part, Type) else part for part in found])
        for closure in self.closures:
            closure.inputs = tuple([final(t, closure.node) for t in closure.inputs])
            closure.output = final(closure.output, closure.node)
        for node, found in tables.extra.items():
            if isinstance(found, Type):
                tables.extra[node] = final(found, node)

    def final(self, type, node):
        if not type.flags & VARIABLES:
            return type
        found = self.engine.resolve(type)
        if found.flags & VARIABLES:
            self.error("type annotations needed: `" + describe(found) + "`", node.pos)
        return found

    # Expressions

    def expression(self, node, expected=None):
        """The type of an expression before its adjustments. `expected` is a hint."""
        found = _CHECK[node.__class__](self, node, expected)
        self.tables.types[node] = found
        if found.kind == "infer":
            found = self.engine.shallow(found)
        if found.kind == "never":
            self.diverges = True
        return found

    def checked(self, node, target):
        """Check an expression and make its value one of type `target`."""
        return self.coerce(node, self.expression(node, target), target)

    def hint(self, type, *kinds):
        """The expected type if it is known to be of one of these kinds."""
        if type is None:
            return None
        type = self.engine.shallow(type)
        return type if type.kind in kinds else None

    def literal(self, node, expected):
        kind = node.kind
        if kind == "integer":
            if node.suffix:
                return PRIMITIVES[node.suffix]
            found = self.hint(expected, "int", "char", "pointer", "item", "function", "infer")
            if found is not None:
                if found.kind == "int" or found.kind == "infer" and found.item.kind == "integer":
                    return found
                if found.kind == "char":
                    return U8
                if found.kind != "infer":
                    return USIZE
            return self.number("integer", node.pos)
        if kind == "float":
            if node.suffix:
                return PRIMITIVES[node.suffix]
            return self.hint(expected, "float") or self.number("float", node.pos)
        if kind == "bool":
            return BOOL
        if kind == "char":
            return CHAR
        if kind == "byte":
            return U8
        if kind == "string":
            return reference(STR)
        if kind == "bytes":
            return reference(array_of(U8, len(node.value)))
        return reference(make("adt", self.lang["CStr"], ()))

    def parenthesized(self, node, expected):
        return self.expression(node.value, expected)

    # Paths

    def path(self, node, expected):
        path = node.path
        segments = path.segments
        if len(segments) == 1 and path.qself is None and not path.absolute and path.crate is None:
            first = segments[0]
            local = self.local(first.name, first.mark)
            if local is not None:
                if local.depth < self.depth:
                    local.captured = True
                    for closure in self.enclosing[local.depth:]:
                        closure.mentions = True
                self.tables.resolved[node] = local
                return local.type
        found = self.resolve_value(path, node.pos)
        self.tables.resolved[node] = found
        return self.value_type(found, node.pos)

    def value_type(self, found, pos):
        kind, item = found[0], found[1]
        if kind == "parameter":
            return item.extra[1]
        args = found[2]
        if kind in ("fn", "constructor"):
            return make("item", item, args)
        if kind == "unit":
            return make("adt", item.parent if item.kind == "variant" else item, args)
        return self.normalize(substitute(type_of(item), args), pos)

    def resolve_value(self, path, pos):
        """What a path means as a value: its kind, the item and the generic arguments."""
        segments = path.segments
        if path.qself is not None:
            own = self.type(path.qself)
            if path.through:
                trait = self.lowering.trait(Path(path.pos, segments[:path.through], path.absolute, None, 0, path.crate))
                self.lowering.defaults = True
                parent = self.lowering.arguments(trait, segments[path.through - 1], own)
                self.lowering.defaults = False
                return self.trait_member(trait, parent, segments[path.through:], pos)
            return self.type_member(own, segments, pos)
        first = segments[0]
        if path.crate is None and not path.absolute:
            if first.name == "Self" and self.item is not None:
                own = self.lowering.self_type(first.pos)
                if len(segments) == 1:
                    return self.constructor(own.item, own.args, pos)
                return self.type_member(self.normalize(own, pos), segments[1:], pos)
            param = generics(self.item).names.get(first.name) if self.item is not None else None
            if param is not None:
                if param.kind == "const" and len(segments) == 1:
                    from .items import const_parameter_type, parameter_type
                    own = parameter_type(param)
                    return "parameter", make("constant", param.index, (), (param.name, const_parameter_type(
                        self.item, param)))
                if param.kind == "type" and len(segments) > 1:
                    return self.type_member(make("param", param.index, (), param.name), segments[1:], pos)
        entity, used = resolve(path, VALUES, self.module)
        segment = segments[used - 1] if used else None
        if isinstance(entity, Def):
            if entity.kind == "variant":
                enum = segments[used - 2] if used > 1 else None
                written = segment if segment.arguments is not None or enum is None else enum
                args = self.lowering.arguments(entity.parent, written)
                if used != len(segments):
                    self.error("`" + str(path) + "` is not a value", pos)
                return self.constructor(entity, args, pos)
            if used == len(segments):
                if entity.kind == "struct":
                    return self.constructor(entity, self.lowering.arguments(entity, segment), pos)
                return self.instantiated(entity, segment, (), pos)
            if entity.kind == "trait":
                own = variable("type", pos)
                return self.trait_member(entity, self.lowering.arguments(entity, segment, own), segments[used:], pos)
        if isinstance(entity, Primitive) and used < len(segments):
            return self.type_member(PRIMITIVES[entity.name], segments[used:], pos)
        if isinstance(entity, Def) and used < len(segments):
            own = self.normalize(self.lowering.entity(entity, segment, path), pos)
            return self.type_member(own, segments[used:], pos)
        self.error("expected a value, found `" + str(path) + "`", pos)

    def constructor(self, item, args, pos):
        """A struct or a variant as a value: a function if it has fields."""
        node = item.node
        if node.shape == "named" or item.kind == "enum":
            self.error("expected a value, found `" + repr(item) + "`", pos)
        if item.kind == "struct" and node.shape == "tuple":
            for field in fields(item):
                self.accessible(field, pos)
        self.require_bounds(item, args, pos)
        return ("constructor" if node.shape == "tuple" else "unit"), item, tuple(args)

    def require_bounds(self, item, args, pos):
        found = predicates(item)
        if found:
            self.require_all([substitute_predicate(p, args) for p in found], pos)

    def instantiated(self, item, segment, parent, pos):
        """An item that is a value, with new variables for the arguments that are not written."""
        args = tuple([self.normalize(a, pos) for a in self.lowering.arguments(item, segment, None, parent)])
        self.require_bounds(item, args, pos)
        return item.kind, item, args

    def trait_member(self, trait, parent, segments, pos):
        """`<args[0] as trait>::name`."""
        name = segments[0]
        for predicate in elaborate([("trait", trait, parent)]):
            if predicate[0] == "trait" and predicate[2][0] is parent[0]:
                item = predicate[1].members.get((VALUES, name.name))
                if item is not None and len(segments) == 1:
                    return self.instantiated(item, name, predicate[2], pos)
        if len(segments) > 1:
            own = self.normalize(self.lowering.associated(trait, parent, name), pos)
            return self.type_member(own, segments[1:], pos)
        self.error("cannot find `" + name.name + "` in the trait `" + trait.name + "`", pos)

    def type_member(self, own, segments, pos):
        """`own::name`: a variant, an associated function or an associated constant."""
        while len(segments) > 1:
            known = self.known(own)
            variant = known.kind == "adt" and known.item.kind == "enum" and known.item.members.get(segments[0].name)
            if variant:
                self.error("`" + segments[-1].name + "` is not a member of a variant", pos)
            own, segments = self.normalize(self.lowering.member(own, segments[0]), pos), segments[1:]
        segment = segments[0]
        known = self.known(own)
        if known.kind == "adt" and known.item.kind == "enum":
            variant = known.item.members.get(segment.name)
            if variant is not None:
                return self.constructor(variant, known.args, pos)
        item, parent = self.find_associated(own, segment)
        return self.instantiated(item, segment, parent, pos)

    # Operators

    def unary(self, node, expected):
        operator, operand = node.operator, node.operand
        if operator == "*":
            hint = None
            found = self.expression(operand, hint)
            step = self.dereference(found, True)
            if step is None:
                self.error("type `" + repr(self.engine.resolve(self.known(found))) + "` cannot be dereferenced",
                           node.pos)
            if step.kind == "overloaded":
                self.waiting += [(p, node.pos, None) for p in step.nested]
                self.tables.resolved[node] = "deref", self.engine.resolve(found)
                self.tables.extra[node] = "shared"
            return step.type
        found = self.known(self.expression(operand, expected))
        kind = found.kind
        if operator == "!" and kind in ("bool", "int") or operator == "-" and kind in ("int", "float") or (
                kind == "infer" and found.item.kind in ("integer", "float")):
            return found
        if kind == "never":
            return found
        self.must_know(found, node.pos)
        name = "neg" if operator == "-" else "not"
        trait = self.lang[name]
        self.require(("trait", trait, (found,)), node.pos)
        self.tables.resolved[node] = "fn", trait.members[VALUES, name], (found,)
        return self.projected(name + ".Output", node.pos, found)

    def scalar(self, type):
        return type.kind in ("int", "float", "bool", "char") or type.kind == "infer" and type.item.kind != "type"

    def builtin_binary(self, operator, left, right):
        """Whether the language itself defines an operator for the types."""
        if not (self.scalar(left) and self.scalar(right)):
            return False
        numeric = lambda t: t.kind in ("int", "float", "infer")
        whole = lambda t: t.kind == "int" or t.kind == "infer" and t.item.kind == "integer"
        if operator in ("<<", ">>"):
            return whole(left) and whole(right)
        if operator in ("&", "|", "^"):
            return whole(left) and whole(right) or left.kind == right.kind == "bool"
        if operator in _COMPARISONS:
            return True
        return numeric(left) and numeric(right)

    def binary(self, node, expected):
        operator, left, right = node.operator, node.left, node.right
        if operator in ("&&", "||"):
            self.condition(left)
            before = self.diverges
            self.condition(right)
            self.diverges = before
            return BOOL
        comparison = _COMPARISONS.get(operator)
        a = self.known(self.expression(left))
        if a.kind == "never":
            self.expression(right)
            return BOOL if comparison else a
        if self.scalar(a) or a.kind == "infer":
            same = operator not in ("<<", ">>")
            b = self.known(self.expression(right, a if same and a.kind != "infer" else None))
            a = self.known(a)
            if self.builtin_binary(operator, a, b):
                if same:
                    self.equal(a, b, right.pos)
                return BOOL if comparison else a
            if b.kind == "never":
                return BOOL if comparison else a
            return self.overloaded(node, operator, a, b, comparison)
        other = variable("type", right.pos)
        if comparison and a.kind == "pointer":
            b = self.known(self.expression(right, a))
            if b.kind == "pointer" and self.fits(a, b):
                return BOOL
            self.coerce(right, b, a)
            return BOOL
        name, method = comparison or (_OPERATORS[operator],) * 2
        self.require_trait(name, node.pos, a, other)
        self.progress()
        self.checked(right, other)
        return self.overloaded(node, operator, a, other, comparison, False)

    def overloaded(self, node, operator, a, b, comparison, require=True):
        """An operator that a trait defines for the types."""
        name, method = comparison or (_OPERATORS[operator],) * 2
        trait = self.lang[name]
        if require:
            self.require(("trait", trait, (a, b)), node.pos)
        self.tables.resolved[node] = "operator", trait.members[VALUES, method], (a, b)
        if comparison:
            return BOOL
        return self.projected(name + ".Output", node.pos, a, b)

    def assign_operator(self, node, expected):
        operator, target, right = node.operator, node.target, node.value
        a = self.known(self.expression(target))
        if self.scalar(a) or a.kind == "infer":
            same = operator not in ("<<", ">>")
            b = self.known(self.expression(right, a if same and a.kind != "infer" else None))
            a = self.known(a)
            if self.builtin_binary(operator, a, b):
                if same:
                    self.equal(a, b, right.pos)
                self.mutate(target)
                return UNIT
            other, checked = b, True
        else:
            other, checked = variable("type", right.pos), False
        name = _OPERATORS[operator] + "_assign"
        trait = self.lang[name]
        self.require(("trait", trait, (a, other)), node.pos)
        if not checked:
            self.progress()
            self.checked(right, other)
        self.mutate(target)
        self.tables.resolved[node] = "operator", trait.members[VALUES, name], (a, other)
        return UNIT

    def mutate(self, node, borrowed=False):
        """The place is changed or borrowed mutably: overloaded dereferences and indexing use the mutable method."""
        tables = self.tables
        while True:
            kind = node.__class__
            for step in tables.adjustments.get(node, ()):
                if step.kind == "overloaded":
                    step.mutable = True
                elif step.kind == "borrow" and not step.mutable:
                    return
            if kind is Parenthesized:
                node = node.value
            elif kind is Field:
                node = node.base
            elif kind is Index:
                if node in tables.resolved:
                    found = tables.resolved[node]
                    if found[0] == "index":
                        tables.resolved[node] = "index_mut", *found[1:]
                        for step in tables.adjustments.get(node.base, ()):
                            if step.kind == "borrow":
                                step.mutable, step.type = True, reference(step.type.args[0], True)
                            elif step.kind == "unsize" and step.type.kind == "ref":
                                step.type = reference(step.type.args[0], True)
                            elif step.kind == "overloaded":
                                step.mutable = True
                node = node.base
            elif kind is Unary and node.operator == "*":
                if node in tables.resolved:
                    tables.extra[node] = "mutable"
                else:
                    operand = self.engine.shallow(tables.types[node.operand])
                    if operand.kind in ("ref", "pointer") and not tables.adjustments.get(node.operand):
                        return
                node = node.operand
            else:
                return

    def borrow(self, node, expected):
        hint = self.hint(expected, "ref", "pointer")
        inner = None
        if hint is not None:
            inner = self.engine.shallow(hint.args[0])
            if inner.kind in ("str", "slice", "dyn") and not is_place(node.operand):
                # Only a hint: an array becomes a slice through a coercion.
                inner = array_hint(inner, node.operand)
            elif inner.kind == "adt" and self.engine.is_unsized(inner) and not is_place(node.operand):
                inner = None  # The value has another type, which is turned into this one.
        found = self.expression(node.operand, inner)
        if node.mutable:
            self.mutate(node.operand, True)
        return (pointer if node.raw else reference)(found, node.mutable)

    def cast(self, node, expected):
        target = self.type(node.type)
        known = self.known(target)
        hint = {"int": known, "float": known, "char": U8, "pointer": known, "function": known, "ref": known,
                "bool": known}.get(known.kind)
        inside = node.value
        while inside.__class__ is Parenthesized or inside.__class__ is Unary and inside.operator != "*":
            inside = inside.value if inside.__class__ is Parenthesized else inside.operand
        found = self.known(self.expression(node.value, hint if inside.__class__ is Literal else None))
        if found.kind == "never":
            self.coerce(node.value, found, target)
        else:
            self.casts.append((node, found, target))
        return target

    def cast_now(self, node, found, target):
        """Decide what `value as Type` does. The steps are those of a coercion or one numeric conversion."""
        found, target = self.must_know(found, node.pos), self.must_know(target, node.pos)
        steps = self.attempt(self.coercion, node.value, found, target)
        if steps is not None:
            self.adjust(node.value, steps[0])
            self.waiting += [(p, node.pos, None) for p in steps[1]]
            return
        a, b = found.kind, target.kind
        enum = a == "adt" and found.item.kind == "enum"
        fine = False
        if b in ("int", "float"):
            fine = a in ("int", "float", "infer") or b == "int" and (a in ("bool", "char") or enum)
        if b == "int" and a in ("pointer", "function", "item"):
            fine = True
        elif b == "char":
            fine = found is U8 or a == "infer"
        elif b == "pointer":
            if a in ("int", "infer"):
                fine = True
            elif a == "pointer":
                inner = self.known(found.args[0]), self.known(target.args[0])
                fine = True
                if inner[1].kind == "infer":
                    self.equal(*inner, node.pos)
            elif a == "ref":
                inner = self.known(found.args[0])
                fine = inner.kind == "array" and self.fits(inner.args[0], target.args[0]) or (
                    not target.extra or found.extra)
                self.adjust(node.value, [Adjustment("deref", inner), Adjustment("raw", pointer(
                    inner, target.extra), target.extra)])
            elif a in ("function", "item", "closure"):
                fine = True
        if a == "item" and fine or a == "closure" and fine:
            self.adjust(node.value, [Adjustment("function", self.function_pointer(found, node.pos))])
        if not fine:
            self.error("non-primitive cast: `" + describe(self.engine.resolve(found)) + "` as `" + describe(
                self.engine.resolve(target)) + "`", node.pos)

    def function_pointer(self, found, pos):
        if found.kind == "closure":
            return function(found.item.inputs, found.item.output)
        return self.normalize(signature(found.item).substituted(found.args).pointer(), pos)

    # Assignments

    def assign(self, node, expected):
        target = node.target
        while isinstance(target, Parenthesized):
            target = target.value
        if isinstance(target, (Tuple, Array, StructExpression, Call, Underscore)) or (
                isinstance(target, PathExpression) and self.is_unit_path(target)):
            found = self.expression(node.value)
            self.tables.extra[node] = "destructure"
            self.destructure(target, found)
            return UNIT
        type = self.expression(target)
        self.mutate(target)
        self.checked(node.value, type)
        return UNIT

    def is_unit_path(self, node):
        return False

    def destructure(self, node, type):
        """`(a, b.c, _) = value`: the parts of the value go to places."""
        kind = node.__class__
        self.tables.types[node] = type
        if kind is Underscore:
            return
        if kind is Parenthesized:
            self.destructure(node.value, type)
        elif kind is Tuple:
            known = self.known(type)
            rest = _rest(node.elements)
            if known.kind != "tuple":
                known = tuple_of([variable("type", e.pos) for e in node.elements])
                self.equal(type, known, node.pos)
            self.destructure_all(node, node.elements, known.args, rest)
        elif kind is Array:
            known = self.must_know(type, node.pos)
            if known.kind not in ("array", "slice"):
                self.error("expected an array, found `" + repr(self.engine.resolve(known)) + "`", node.pos)
            for element in node.elements:
                if not is_rest(element):
                    self.destructure(element, known.args[0])
        elif kind is Call:
            found = self.resolve_value(node.function.path, node.pos)
            if found[0] != "constructor":
                self.error("invalid left-hand side of an assignment", node.pos)
            owner = found[1].parent if found[1].kind == "variant" else found[1]
            self.equal(type, make("adt", owner, found[2]), node.pos)
            self.tables.resolved[node] = found
            self.destructure_all(node, node.arguments, self.field_types(found[1], found[2], node.pos),
                                 _rest(node.arguments))
        elif kind is StructExpression:
            item, args = self.struct_path(node.path)
            owner = item.parent if item.kind == "variant" else item
            self.equal(type, make("adt", owner, args), node.pos)
            self.tables.resolved[node] = "struct", item, args
            table = {f.name: f for f in fields(item)}
            for one in node.fields:
                found = table[one.name]
                self.tables.resolved[one] = found.index
                self.destructure(one.value, self.normalize(substitute(found.type, args), one.pos))
        else:
            place = self.expression(node)
            self.mutate(node)
            self.equal(place, type, node.pos)

    def destructure_all(self, node, elements, types, rest):
        if rest is None and len(elements) != len(types) or rest is not None and len(elements) - 1 > len(types):
            self.error("the left-hand side has %d parts, but the value has %d" % (len(elements), len(types)), node.pos)
        for number, element in enumerate(elements):
            if number != rest:
                index = number if rest is None or number < rest else number - len(elements) + len(types)
                self.destructure(element, types[index])

    # Calls

    def call(self, node, expected):
        callee = node.function
        found = self.expression(callee)
        for type, steps in self.dereferences(found):
            kind = type.kind
            if kind in ("item", "function"):
                self.adjust(callee, steps)
                if kind == "item":
                    if "rustc_legacy_const_generics" in type.item.attributes:
                        self.legacy_constants(node, type)
                    declared = signature(type.item).substituted(type.args)
                    inputs = [self.normalize(t, node.pos) for t in declared.inputs]
                    output = self.normalize(declared.output, node.pos)
                    variadic = declared.variadic
                else:
                    inputs, output, variadic = list(type.args[:-1]), type.args[-1], type.extra[2]
                self.arguments(node, node.arguments, inputs, output, variadic, expected)
                return output
            if kind == "closure":
                self.adjust(callee, steps)
                closure = type.item
                self.tables.resolved[node] = "closure", type
                self.arguments(node, node.arguments, list(substitute_all(closure.inputs, type.args)),
                               substitute(closure.output, type.args), False, expected)
                return substitute(closure.output, type.args)
            if kind == "infer":
                self.error("type annotations needed: the function that is called is not known", node.pos)
            if kind in ("never", "int", "bool", "char", "float", "str", "tuple", "array", "slice"):
                continue
            result = self.call_trait(node, type, steps, expected)
            if result is not None:
                return result
        if self.known(found).kind == "never":
            for argument in node.arguments:
                self.expression(argument)
            return NEVER
        self.error("expected a function, found `" + repr(self.engine.resolve(self.known(found))) + "`", node.pos)

    def legacy_constants(self, node, type):
        """`f(a, 1)` for `f::<1>(a)`, which some vector functions allow."""
        item, table = type.item, self.program.legacy
        if node not in table:
            if len(node.arguments) == len(signature(item).inputs):
                return
            tokens = item.attributes.get("rustc_legacy_const_generics")[0].tokens[0].items
            places = [t.value[1] for t in tokens if t.text != ","]
            table[node] = [node.arguments[p] for p in places if p < len(node.arguments)]
            node.arguments = [a for n, a in enumerate(node.arguments) if n not in places]
        from .items import const_parameter_type
        own = generics(item).own
        for param, given, value in zip(own[-len(table[node]):], type.args[-len(table[node]):], table[node]):
            constant = self.lowering.constant(Lazy(value.pos, [], None, value), const_parameter_type(item, param))
            self.equal(given, constant, value.pos)

    def call_trait(self, node, type, steps, expected):
        """A call through `Fn`, `FnMut` or `FnOnce`."""
        inputs = [variable("type", a.pos) for a in node.arguments]
        given = tuple_of(inputs)
        for name, method, how in _CALLS:
            trait = self.lang.get(name)
            if trait is None:
                continue
            if self.engine.evaluate(("trait", trait, (type, given)), 0, ()) == NO:
                continue
            self.require(("trait", trait, (type, given)), node.pos)
            self.progress()
            steps = list(steps)
            if how is not None:
                steps.append(Adjustment("borrow", reference(type, how == "ref mut"), how == "ref mut"))
            self.adjust(node.function, steps)
            if how == "ref mut":
                for step in steps:
                    if step.kind == "overloaded":
                        step.mutable = True
                self.mutate(node.function, True)
            self.tables.resolved[node] = "overloaded", trait.members[VALUES, method], (type, given)
            output = self.projected("fn_once.Output", node.pos, type, given)
            self.arguments(node, node.arguments, [self.engine.shallow(i) for i in inputs], output, False, expected)
            return output
        return None

    def arguments(self, node, given, inputs, output, variadic, expected):
        """Check the arguments of a call, closures last: the others can tell the types of their parameters."""
        if len(given) != len(inputs) and not (variadic and len(given) > len(inputs)):
            self.error("this function takes %d arguments, but %d were supplied" % (len(inputs), len(given)), node.pos)
        wanted = inputs
        if expected is not None and output.flags & VARIABLES:
            target = self.engine.shallow(expected)
            if target.kind != "infer":
                mark = self.engine.mark()
                if self.engine.unify(output, target):
                    wanted = [self.engine.resolve(t) for t in inputs]
                self.engine.undo(mark)
        later = False
        for round in (0, 1):
            if round and not later:
                break
            if round:
                self.progress()
            for number, argument in enumerate(given):
                inside = argument
                while inside.__class__ is Parenthesized:
                    inside = inside.value
                is_closure = inside.__class__ is Closure
                if is_closure != bool(round):
                    later = later or is_closure
                    continue
                if number >= len(inputs):
                    found = self.known(self.expression(argument))
                    if found.kind == "item":
                        self.coerce(argument, found, self.function_pointer(found, argument.pos))
                    continue
                target = wanted[number]
                found = self.expression(argument, target)
                if target is not inputs[number]:
                    steps = self.attempt(self.expected_argument, argument, found, target, inputs[number])
                    if steps is not None:
                        self.adjust(argument, steps[0])
                        self.waiting += [(p, argument.pos, None) for p in steps[1]]
                        continue
                self.coerce(argument, found, self.settled(inputs[number]))

    def expected_argument(self, node, found, target, declared):
        steps = self.coercion(node, found, target)
        return steps if steps is not None and self.engine.unify(declared, target) else None

    def method_call(self, node, expected):
        receiver, segment = node.receiver, node.segment
        found = self.expression(receiver)
        type = self.known(found)
        if type.kind == "never":
            for argument in node.arguments:
                self.expression(argument)
            return NEVER
        item, args, declared = self.find_method(receiver, type, segment)
        self.tables.resolved[node] = "fn", item, args
        self.arguments(node, node.arguments, list(declared.inputs[1:]), declared.output, declared.variadic, expected)
        return declared.output

    # Fields and elements

    def field(self, node, expected):
        base, name = node.base, node.name
        found = self.expression(base)
        for type, steps in self.dereferences(found):
            if type.kind == "tuple" and name.isdigit() and int(name) < len(type.args):
                self.adjust(base, steps)
                self.tables.resolved[node] = int(name)
                return type.args[int(name)]
            if type.kind == "adt" and type.item.kind in ("struct", "union"):
                for one in fields(type.item):
                    if one.name == name and (one.visibility is None or self.module.within(one.visibility)):
                        self.adjust(base, steps)
                        self.tables.resolved[node] = one.index
                        return self.normalize(substitute(one.type, type.args), node.pos)
            if type.kind == "never":
                return NEVER
        self.must_know(type, node.pos)
        self.error("no field `" + name + "` on type `" + repr(self.engine.resolve(self.known(found))) + "`", node.pos)

    def index(self, node, expected):
        base, index = node.base, node.index
        found = self.expression(base)
        given = self.known(self.expression(index))
        if given.kind == "never":
            return NEVER
        steps = list(self.dereferences(found))
        last, path = steps[-1]
        for type, before in steps:
            if type.kind in ("array", "slice") and (given is USIZE or given.kind == "infer" and (
                    given.item.kind == "integer")):
                self.equal(USIZE, given, index.pos)
                self.adjust(base, before)
                return type.args[0]
            forms = [(type, before, False)]
            if type is last and type.kind == "array":
                forms.append((slice_of(type.args[0]), before, True))
            for own, before, unsized in forms:
                if own.kind in ("int", "bool", "char", "float", "tuple", "never", "infer") or (
                        own.kind == "array" and not unsized and not self.array_index(own, given)):
                    continue
                other = variable("type", index.pos)
                trait = self.lang["index"]
                if self.engine.evaluate(("trait", trait, (own, other)), 0, ()) == NO:
                    continue
                self.require(("trait", trait, (own, other)), node.pos)
                self.progress()
                if not self.fits(other, given):
                    self.coerce(index, given, other)
                before = list(before)
                if unsized:
                    before += [Adjustment("borrow", reference(type)), Adjustment("unsize", reference(own))]
                else:
                    before.append(Adjustment("borrow", reference(own)))
                self.adjust(base, before)
                self.tables.resolved[node] = "index", own, other
                return self.projected("index.Output", node.pos, own, other)
        self.error("cannot index into a value of type `" + repr(self.engine.resolve(self.known(found))) + "`", node.pos)

    def array_index(self, own, given):
        """Arrays implement `Index` for what slices take, so that `array[range]` stays an array operation."""
        return True

    # Values with parts

    def tuple(self, node, expected):
        hint = self.hint(expected, "tuple")
        wanted = hint.args if hint is not None and len(hint.args) == len(node.elements) else None
        types = []
        for number, element in enumerate(node.elements):
            if wanted is not None:
                found = self.expression(element, wanted[number])
                target = self.engine.shallow(wanted[number])
                steps = None
                if target.kind not in ("infer", "str", "slice", "dyn"):
                    steps = self.coercion(element, found, target)
                if steps is not None:
                    self.adjust(element, steps[0])
                    self.waiting += [(p, element.pos, None) for p in steps[1]]
                    found = target
                elif self.known(found).kind == "never":
                    target = variable("type", element.pos)
                    self.coerce(element, NEVER, target)
                    found = target
            else:
                found = self.expression(element)
                if self.known(found).kind == "never":
                    target = variable("type", element.pos)
                    self.coerce(element, NEVER, target)
                    found = target
            types.append(found)
        return tuple_of(types)

    def array(self, node, expected):
        hint = self.hint(expected, "array", "slice")
        target = hint.args[0] if hint is not None else None
        merge = Merge(self, target)
        for element in node.elements:
            merge.add(element, self.expression(element, target))
        element = merge.type if node.elements else merge.target
        return array_of(element, len(node.elements))

    def repeat(self, node, expected):
        hint = self.hint(expected, "array", "slice")
        target = hint.args[0] if hint is not None else variable("type", node.pos)
        self.checked(node.element, target)
        length = self.lowering.constant(node.length, USIZE)
        return array_of(target, length)

    def range(self, node, expected):
        name = ("RangeFull" if node.high is None else "RangeToInclusive" if node.inclusive else "RangeTo") if (
            node.low is None) else "RangeFrom" if node.high is None else (
                "RangeInclusive" if node.inclusive else "Range")
        item = self.lang[name]
        ends = [e for e in (node.low, node.high) if e is not None]
        args = ()
        if ends:
            hint = self.hint(expected, "adt")
            hint = hint.args[0] if hint is not None and hint.item is item else None
            merge = Merge(self, hint)
            for end in ends:
                merge.add(end, self.expression(end, hint if merge.type is None else merge.type))
            args = merge.type,
        self.tables.resolved[node] = "struct", item, args
        return make("adt", item, args)

    def struct_path(self, path):
        """The struct or the variant that a struct expression or pattern names, with its arguments."""
        segments, lowering = path.segments, self.lowering
        if path.qself is None:
            first = segments[0]
            is_self = first.name == "Self" and path.crate is None and not path.absolute
            if not is_self and not (first.name in generics(self.item).names and path.crate is None if (
                    self.item is not None) else False):
                entity, used = resolve(path, TYPES, self.module)
                if isinstance(entity, Def) and entity.kind == "variant" and used == len(segments):
                    enum = segments[used - 2] if used > 1 else None
                    written = segments[-1] if segments[-1].arguments is not None or enum is None else enum
                    return entity, tuple([self.normalize(a, path.pos) for a in lowering.arguments(
                        entity.parent, written)])
                if isinstance(entity, Def) and used < len(segments) and entity.kind != "trait":
                    own = self.normalize(lowering.entity(entity, segments[used - 1], path), path.pos)
                    return self.struct_member(own, segments[used:], path)
            elif is_self:
                return self.struct_member(self.normalize(lowering.self_type(path.pos), path.pos), segments[1:], path)
        own = self.known(self.normalize(lowering.path(path), path.pos))
        return self.struct_member(own, [], path)

    def struct_member(self, own, segments, path):
        for segment in segments:
            own = self.known(own)
            if own.kind == "adt" and own.item.kind == "enum" and segment.name in own.item.members:
                return own.item.members[segment.name], own.args
            own = self.normalize(self.lowering.member(own, segment), path.pos)
        own = self.known(own)
        if own.kind != "adt" or own.item.kind == "enum":
            self.error("expected a struct, a variant or a union, found `" + str(path) + "`", path.pos)
        return own.item, own.args

    def struct(self, node, expected):
        item, args = self.struct_path(node.path)
        owner = item.parent if item.kind == "variant" else item
        found = make("adt", owner, args)
        hint = self.hint(expected, "adt")
        if hint is not None and hint.item is owner:
            self.fits(found, hint)
        self.require_bounds(item, args, node.pos)
        self.tables.resolved[node] = "struct", item, args
        table, seen = {f.name: f for f in fields(item)}, set()
        for one in node.fields:
            field = table.get(one.name)
            if field is None:
                self.error("`" + repr(item) + "` has no field named `" + one.name + "`", one.pos)
            if one.name in seen:
                self.error("the field `" + one.name + "` is specified more than once", one.pos)
            seen.add(one.name)
            self.accessible(field, one.pos)
            self.tables.resolved[one] = field.index
            self.checked(one.value, self.normalize(substitute(field.type, args), one.pos))
        rest = node.rest
        if rest is not None and rest is not True:
            self.checked(rest, found)
        elif rest is True:
            raise Unsupported("a struct expression with default field values", node.pos)
        elif item.kind == "union":
            if len(seen) != 1:
                self.error("a union expression needs exactly one field", node.pos)
        elif len(seen) != len(table):
            left = [n for n in table if n not in seen]
            self.error("missing field `" + left[0] + "` in the initializer of `" + repr(item) + "`", node.pos)
        return found

    # Blocks and statements

    def block(self, node, expected):
        kind = node.kind
        if kind == "const":
            return self.constant_block(node, expected)
        if kind == "async":
            raise Unsupported("an async block", node.pos)
        if kind == "try":
            return self.try_block(node, expected)
        module, scope = self.module, self.scope
        if node.items is not None:
            self.enter(node.items)
        target = None
        if node.label is not None:
            merge = Merge(self, self.target_of(expected))
            target = Target(node.label, merge, False, node, self.depth)
            self.targets.append(target)
        before, self.diverges = self.diverges, False
        for statement in node.statements:
            self.statement(statement)
        if node.value is not None:
            if target is not None:
                target.merge.add(node.value, self.expression(node.value, expected))
                found = target.merge.result()
            else:
                found = self.expression(node.value, expected)
                wanted = self.target_of(expected)
                if wanted is not None:
                    found = self.settle(node.value, found, wanted)
        elif self.diverges:
            found = target.merge.result() if target is not None and target.left else NEVER
        else:
            found = UNIT
            if target is not None:
                target.merge.add(None, UNIT)
                found = target.merge.result()
        if target is not None:
            self.targets.pop()
            self.diverges = self.diverges and not target.left
        self.diverges = self.diverges or before
        if node.items is not None:
            self.enter(module)
        self.scope = scope
        return found

    def enter(self, module):
        self.module = self.lowering.module = module

    def target_of(self, expected):
        """The expected type if a value can be coerced to it."""
        if expected is None:
            return None
        known = self.engine.shallow(expected)
        return None if known.kind in ("str", "slice", "dyn") else expected

    def settle(self, node, found, wanted):
        """Coerce the value of a block where that is possible. The place around it reports what does not fit."""
        steps = self.coercion(node, found, wanted)
        if steps is None:
            return found
        self.adjust(node, steps[0])
        self.waiting += [(p, node.pos, None) for p in steps[1]]
        return wanted

    def constant_block(self, node, expected):
        """`const { ... }`: a constant of its own that can use the generic parameters."""
        lazy = node.value
        inner = parsed(lazy) if isinstance(lazy, Lazy) else lazy
        targets, self.targets = self.targets, []
        scope, self.scope = self.scope, None
        found = self.expression(inner, expected)
        wanted = self.target_of(expected)
        if wanted is not None:
            found = self.settle(inner, found, wanted)
        self.targets, self.scope = targets, scope
        return found

    def try_block(self, node, expected):
        result = self.target_of(expected) or variable("type", node.pos)
        self.trying.append((result, self.depth))
        inner = Block(node.pos, node.statements, node.value, "", None, node.items, node.end)
        self.tables.extra[node] = inner
        found = self.expression(inner)
        self.trying.pop()
        output = self.projected("Try.Output", node.pos, result)
        self.require_trait("Try", node.pos, result)
        self.coerce(inner, found, output)
        self.diverges = False
        self.tables.resolved[node] = "fn", self.lang["from_output"], (result,)
        return result

    def statement(self, node):
        kind = node.__class__
        if kind is ExpressionStatement:
            found = self.known(self.expression(node.expression, None if node.semicolon else UNIT))
            if not node.semicolon and found.kind != "never":
                self.coerce(node.expression, found, UNIT)
        elif kind is Let:
            self.let(node)
        elif isinstance(node.item, MacroCall):
            self.scope = None, node.item.pos, self.scope

    def let(self, node):
        target = self.type(node.type) if node.type is not None else None
        if node.value is not None:
            if target is not None:
                self.checked(node.value, target)
            else:
                target = self.expression(node.value)
                if self.known(target).kind == "never":
                    target = variable("type", node.pos)
                    self.coerce(node.value, NEVER, target)
        elif target is None:
            target = variable("type", node.pos)
        self.tables.types[node] = target
        if node.otherwise is not None:
            before = self.diverges
            found = self.expression(node.otherwise)
            if self.known(found).kind != "never":
                self.error("the `else` block of `let` must not end normally", node.otherwise.pos)
            self.diverges = before
        self.bind_pattern(node.pattern, target)

    # Control flow

    def condition(self, node):
        """A condition, which can bind variables with `let`."""
        kind = node.__class__
        if kind is Let:
            found = self.expression(node.value)
            self.bind_pattern(node.pattern, found)
            self.tables.types[node] = BOOL
            return
        if kind is Binary and node.operator == "&&":
            self.condition(node.left)
            before = self.diverges
            self.condition(node.right)
            self.diverges = before
            self.tables.types[node] = BOOL
            return
        self.checked(node, BOOL)

    def let_condition(self, node, expected):
        self.condition(node)
        return BOOL

    def if_(self, node, expected):
        scope = self.scope
        self.condition(node.condition)
        outside, self.diverges = self.diverges, False
        if node.otherwise is None:
            found = self.expression(node.then, UNIT)
            if self.known(found).kind != "never":
                self.coerce(node.then, found, UNIT)
            else:
                self.coerce(node.then, NEVER, UNIT)
            self.scope, self.diverges = scope, outside
            return UNIT
        merge = Merge(self, self.target_of(expected))
        merge.add(node.then, self.expression(node.then, expected))
        self.scope = scope
        first, self.diverges = self.diverges, False
        merge.add(node.otherwise, self.expression(node.otherwise, expected))
        self.diverges = outside or first and self.diverges
        return self.merged(merge)

    def merged(self, merge):
        """The type of branches: `!` if none of them ends."""
        nodes = merge.nodes
        if nodes and all(merge.never(n) for n in nodes) and self.engine.shallow(merge.type).kind == "infer":
            for node in nodes:
                self.tables.adjustments[node].pop()
            return NEVER
        return merge.result()

    def match(self, node, expected):
        found = self.expression(node.value)
        if self.known(found).kind == "never" and node.arms:
            pass
        outside, all_diverge = self.diverges, True
        merge = Merge(self, self.target_of(expected))
        scope = self.scope
        for arm in node.arms:
            self.bind_pattern(arm.pattern, found)
            self.tables.extra[arm] = self.scope
            self.scope = scope
        for arm in node.arms:
            self.scope = self.tables.extra.pop(arm)
            self.diverges = False
            if arm.guard is not None:
                self.condition(arm.guard)
                self.diverges = False
            merge.add(arm.body, self.expression(arm.body, expected))
            all_diverge = all_diverge and self.diverges
            self.scope = scope
        if not node.arms:
            self.diverges = True
            return NEVER
        self.diverges = outside or all_diverge
        return self.merged(merge)

    def loop(self, node, expected):
        merge = Merge(self, self.target_of(expected))
        target = Target(node.label, merge, True, node, self.depth)
        self.targets.append(target)
        outside, self.diverges = self.diverges, False
        self.checked(node.body, UNIT)
        self.targets.pop()
        self.diverges = outside or not target.left
        return merge.result() if target.left else NEVER

    def while_(self, node, expected):
        scope = self.scope
        target = Target(node.label, None, True, node, self.depth)
        self.targets.append(target)
        self.condition(node.condition)
        outside = self.diverges
        self.checked(node.body, UNIT)
        self.targets.pop()
        self.scope, self.diverges = scope, outside
        return UNIT

    def for_(self, node, expected):
        found = self.expression(node.value)
        into, iterator = self.lang["into_iter"], self.lang["iterator"]
        trait = into.parent
        self.require(("trait", trait, (found,)), node.value.pos)
        own = self.normalize(make("projection", trait.members[TYPES, "IntoIter"], (found,)), node.value.pos)
        element = self.normalize(make("projection", iterator.members[TYPES, "Item"], (own,)), node.value.pos)
        self.tables.resolved[node] = "for", into, (found,), self.lang["next"], (own,), (element,)
        scope, outside = self.scope, self.diverges
        self.bind_pattern(node.pattern, element)
        target = Target(node.label, None, True, node, self.depth)
        self.targets.append(target)
        self.checked(node.body, UNIT)
        self.targets.pop()
        self.scope, self.diverges = scope, outside
        return UNIT

    def find_target(self, node, loop):
        label = node.label
        for target in reversed(self.targets):
            if target.depth != self.depth:
                break
            if label is None and target.loop or label is not None and target.label is not None and (
                    self.same_label(label, target.label)):
                if loop and not target.loop:
                    self.error("`continue` needs the label of a loop", node.pos)
                return target
        self.error("`" + ("continue" if loop else "break") + "` outside of a loop" if label is None else
                   "use of the undeclared label `" + label[0] + "`", node.pos)

    def same_label(self, used, declared):
        from .macros import outer_mark
        if used[0] != declared[0]:
            return False
        mark = used[1]
        while mark != declared[1]:
            if not mark:
                return False
            mark = outer_mark(mark)[0]
        return True

    def break_(self, node, expected):
        target = self.find_target(node, False)
        target.left = True
        self.tables.resolved[node] = target.node
        merge = target.merge
        if node.value is not None:
            if merge is None:
                self.error("`break` with a value is only possible in `loop` and in a labelled block", node.pos)
            found = self.expression(node.value, self.engine.shallow(merge.target))
            merge.add(node.value, found)
        elif merge is not None:
            merge.add(None, UNIT)
        return NEVER

    def continue_(self, node, expected):
        self.tables.resolved[node] = self.find_target(node, True).node
        return NEVER

    def return_(self, node, expected):
        output = self.returns.target
        if node.value is not None:
            self.checked(node.value, output)
        else:
            self.equal(output, UNIT, node.pos)
        return NEVER

    def try_(self, node, expected):
        """`value?`"""
        found = self.expression(node.value)
        self.must_know(found, node.pos)
        self.require_trait("Try", node.pos, found)
        residual = self.projected("Try.Residual", node.pos, found)
        target = self.returns.target if self.returns is not None else None
        if self.trying and self.trying[-1][1] == self.depth:
            target = self.trying[-1][0]
        if target is None:
            self.error("the `?` operator can only be used in a function that returns `Result` or `Option`", node.pos)
        back = self.lang["from_residual"]
        self.require(("trait", back.parent, (target, residual)), node.pos)
        self.tables.resolved[node] = "try", self.lang["branch"], (found,), back, (target, residual)
        self.tables.extra[node] = residual
        output = self.projected("Try.Output", node.pos, found)
        wanted = self.target_of(expected)
        if wanted is not None:  # The value goes through an arm of a `match`, which takes it to the expected type.
            known = self.engine.shallow(output)
            if known.kind == "infer" and known.item.kind == "type":
                self.engine.unify(wanted, known)
        return output

    def await_(self, node, expected):
        raise Unsupported("`await`", node.pos)

    # Closures

    def closure(self, node, expected):
        if node.kind == "async":
            raise Unsupported("an async closure", node.pos)
        kind, inputs, output = self.expected_call(expected)
        if inputs is not None and len(inputs) != len(node.parameters):
            inputs = output = None
        types = []
        for number, parameter in enumerate(node.parameters):
            type = self.type(parameter.type) if parameter.type is not None else None
            wanted = inputs[number] if inputs is not None else None
            if type is None:
                type = wanted if wanted is not None else variable("type", parameter.pos)
            elif wanted is not None:
                self.fits(type, wanted)
            types.append(type)
        if node.result is not None:
            result = self.type(node.result)
        else:
            result = output if output is not None else variable("type", node.pos)
        found = ClosureOf(node, self.item, len(self.tables.closures), tuple(types), result, self.module)
        found.tables = self.tables
        found.kind = None
        self.tables.closures.append(found)
        self.tables.resolved[node] = found
        if kind is not None:
            found.needed.append(kind)
        saved = self.targets, self.scope, self.returns, self.diverges
        self.targets, self.diverges = [], False
        self.depth += 1
        found.depth = self.depth
        self.enclosing.append(found)
        for parameter, type in zip(node.parameters, types):
            self.bind_pattern(parameter.pattern, type)
        self.returned(node.body, result)
        self.enclosing.pop()
        self.depth -= 1
        self.targets, self.scope, self.returns, self.diverges = saved
        self.closures.append(found)
        return make("closure", found, identity(self.item) if self.item is not None else ())

    def expected_call(self, expected):
        """What the place around a closure says: the kind, the parameters and the result."""
        if expected is None:
            return None, None, None
        known = self.engine.shallow(expected)
        if known.kind == "function":
            return None, known.args[:-1], known.args[-1]
        if known.kind == "infer":
            found = [p for p, _, _ in self.waiting if self.engine.shallow(p[2][0]) is known]
        elif known.kind == "dyn" and known.item is not None:
            found = [("trait", known.item, (known, *known.args))]
            found += [("type", item, (known, *inner), bound) for (item, inner), bound in known.extra[0]]
        elif known.kind == "param":
            found = [p for p in self.engine.environment.predicates if p[2][0] is known]
        else:
            return None, None, None
        kind = inputs = output = None
        for predicate in elaborate(found):
            if predicate[0] == "trait":
                own = _FUNCTION_KINDS.get(self.program.lang_name(predicate[1]))
                if own is not None:
                    kind = own if kind is None else min(kind, own)
                    given = self.engine.shallow(predicate[2][1])
                    if given.kind == "tuple" and inputs is None:
                        inputs = given.args
            elif self.program.lang_name(predicate[1].parent) == "fn_once":
                output = predicate[3]
                given = self.engine.shallow(predicate[2][1])
                if given.kind == "tuple" and inputs is None:
                    inputs = given.args
        if output is None and inputs is None:
            return kind, None, None
        return kind, inputs, output

    # Forms of built-in macros

    def format(self, node, expected):
        types = [self.expression(a) for a in node.arguments]
        for piece in node.pieces:
            if not isinstance(piece, str):
                name = {"debug": "Debug", "display": "Display", "lower_hex": "LowerHex", "upper_hex": "UpperHex",
                        "octal": "Octal", "binary": "Binary", "lower_exp": "LowerExp", "upper_exp": "UpperExp",
                        "pointer": "Pointer"}[piece.trait]
                trait = self.format_module().find(name, TYPES).entity
                self.require(("trait", trait, (types[piece.argument],)), node.arguments[piece.argument].pos)
                for count in (piece.width, piece.precision):
                    if count.__class__ is tuple:
                        found = self.known(types[count[1]])
                        while found.kind == "ref":
                            found = self.known(found.args[0])
                        self.equal(USIZE, found, node.arguments[count[1]].pos)
        return make("adt", self.lang["format_arguments"], ())

    def format_module(self):
        return self.lang["format_arguments"].module.normal

    def builtin(self, node, expected):
        name, operands = node.name, node.operands
        if name == "type_ascribe":
            return self.checked(operands[0], self.type(operands[1]))
        if name == "offset_of":
            self.tables.extra[node] = self.type(operands[0])
            return USIZE
        if name == "unreachable":
            return NEVER
        raise Unsupported("`builtin # " + name + "`", node.pos)

    def assembly(self, node, expected):
        if node.name != "asm":
            raise Unsupported("`" + node.name + "!`", node.pos)
        for operand in node.operands:
            if operand.value is not None:
                self.expression(operand.value)
            if operand.target is not None:
                if not is_place(operand.target):
                    self.error("invalid asm output", operand.target.pos)
                if operand.target is not operand.value:
                    self.expression(operand.target)
                self.mutate(operand.target)
        return NEVER if "noreturn" in node.options else UNIT

    def underscore(self, node, expected):
        self.error("`_` can only be used on the left-hand side of an assignment", node.pos)


_CHECK = {
    Literal: Body.literal, PathExpression: Body.path, Unary: Body.unary, Binary: Body.binary, Assign: Body.assign,
    AssignOperator: Body.assign_operator, Borrow: Body.borrow, Call: Body.call, MethodCall: Body.method_call,
    Field: Body.field, Index: Body.index, Range: Body.range, Tuple: Body.tuple, Array: Body.array,
    Repeat: Body.repeat, StructExpression: Body.struct, Block: Body.block, Let: Body.let_condition, If: Body.if_,
    Match: Body.match, Loop: Body.loop, While: Body.while_, For: Body.for_, Closure: Body.closure,
    Return: Body.return_, Break: Body.break_, Continue: Body.continue_, Try: Body.try_, Await: Body.await_,
    Cast: Body.cast, Parenthesized: Body.parenthesized, Underscore: Body.underscore, FormatArguments: Body.format,
    Builtin: Body.builtin, Assembly: Body.assembly,
}


def is_place(node):
    """Whether an expression denotes a place in memory."""
    while node.__class__ is Parenthesized:
        node = node.value
    return node.__class__ in (PathExpression, Field, Index) or node.__class__ is Unary and node.operator == "*"


def array_hint(type, node):
    """What `[T]` says about an expression that is an array, and `dyn Fn()` about a closure."""
    while node.__class__ is Parenthesized:
        node = node.value
    return type if type.kind == "slice" or type.kind == "dyn" and node.__class__ is Closure else None


def is_rest(node):
    return isinstance(node, Range) and node.low is None and node.high is None


def _rest(elements):
    for number, element in enumerate(elements):
        if is_rest(element):
            return number
    return None


def body_of(item):
    """The parsed body of a function."""
    data = item.__dict__
    found = data.get("body")
    if found is None:
        from .parser import Parser
        group = item.node.body
        context = item.node.context
        found = data["body"] = Parser([group], context, group.close).block()
    return found


def check(item):
    """The tables of a function, a constant or a static."""
    data = item.__dict__
    found = data.get("tables", data)
    if found is None:
        raise RustError("the type of `" + repr(item) + "` depends on itself", item.pos)
    if found is data:
        data["tables"] = None
        try:
            if item.kind == "fn":
                found = Body(item).function()
            else:
                found = Body(item).constant(parsed(item.node.value), type_of(item))
            data["tables"] = found
        except BaseException:
            del data["tables"]
            raise
    return found


def check_anonymous(constant):
    """The tables of an expression in a type."""
    if constant.item is None or not hasattr(constant.item, "node"):
        body = Body(constant.item, constant.module)
    else:
        body = Body(constant.item, constant.module)
    return body.constant(parsed(constant.lazy), constant.type)


def defined_aliases(item):
    """The type aliases in `#[define_opaque(...)]`: the function decides the opaque types in them."""
    found = []
    for attribute in item.attributes.get("define_opaque"):
        parser = Parser(attribute.tokens[0].items, item.context, attribute.tokens[0].close)
        for path in parser.separated(lambda: parser.path("module")):
            found.append(resolve(path, TYPES, item.module)[0])
    return found


def renamed(type, places):
    """The type with some generic parameters replaced by others."""
    if type.kind == "param":
        return places.get(type, type)
    return rebuild(type, lambda t: renamed(t, places))


def hidden_type(opaque):
    """The type behind an `impl Trait` in the result of a function or in a type alias."""
    if opaque.hidden is None:
        if opaque.active:
            raise RustError("cannot resolve an opaque type that depends on itself", opaque.item.pos)
        opaque.active = True
        try:
            if opaque.item.kind == "fn":
                check(opaque.item)
            for item in opaque.item.crate.items if opaque.item.kind == "type" else ():
                if opaque.item in defined_aliases(item):
                    check(item)
                    break
        finally:
            opaque.active = False
        if opaque.hidden is None:
            raise RustError("the function does not decide its opaque type", opaque.item.pos)
    return opaque.hidden
