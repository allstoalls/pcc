"""Patterns: their types, the names they bind and what they test."""
from pcc.frontends.inference import Constructed
from pcc.frontends.source_tree import SourceError
from pcc.ir.functional import Call, Field, Global, If, Int, Primitive, Text
from pcc.ir.functional.matching import Any, Bind, Check, Constant, Construct, Either

from .types import list_of, module_at, tuple_of, unsupported


class Names:
    """What one pattern binds. The other side of `|` uses the same variables."""

    def __init__(self, shared=None):
        self.found = {}  # name -> (variable, type)
        self.shared = shared


class Patterns:
    def pattern(self, node, scope, expected, names):
        method = getattr(self, node.kind, None) if node.kind.startswith("pat_") else None
        if method is None:
            raise unsupported(node, "this pattern", node.kind.replace("_", "-"))
        return method(node, scope, expected, names)

    def bind_name(self, name, node, type_, names):
        if name in names.found:
            raise SourceError(node.position, f"variable {name} is bound several times in this matching")
        shared = names.shared.found.get(name) if names.shared is not None else None
        if shared is not None:
            self.unify(node, type_, shared[1])
        names.found[name] = shared or (self.fresh(name), type_)
        return names.found[name][0]

    def pat_any(self, node, scope, expected, names):
        return Any()

    def pat_var(self, node, scope, expected, names):
        return Bind(self.bind_name(node.value, node, expected, names))

    def pat_alias(self, node, scope, expected, names):
        inner = self.pattern(node.children[0], scope, expected, names)
        return Bind(self.bind_name(node.value, node, expected, names), inner)

    def pat_constraint(self, node, scope, expected, names):
        self.unify(node, self.types.read(node.children[1], scope, self.variables), expected)
        return self.pattern(node.children[0], scope, expected, names)

    def pat_open(self, node, scope, expected, names):
        return self.pattern(node.children[1], self.opened(scope, module_at(scope, node.children[0])), expected, names)

    def pat_constant(self, node, scope, expected, names):
        literal, unused = node.children[0], self.inference.fresh()
        term = self.expression(literal, scope, unused)
        self.unify(node, unused, expected)
        if isinstance(term, Int):
            return Constant(("int", term.value))
        if isinstance(term, Text):
            return Check(lambda value: Call(Global("string_equal"), (value, term)), ("text", term.data))
        return Check(lambda value: Primitive("float_equal", (value, term)))

    def pat_interval(self, node, scope, expected, names):
        low, high = (self.expression(item, scope, expected) for item in node.children)
        return Check(lambda value: If(Primitive("less_equal", (low, value)), Primitive("less_equal", (value, high)),
                                      Int(0)))

    def pat_tuple(self, node, scope, expected, names):
        if node.value is not None:
            raise unsupported(node, "an open tuple pattern", "labelled-tuple")
        types = [self.inference.fresh() for _ in node.children]
        self.unify(node, tuple_of(types), expected)
        return Construct(0, tuple(self.pattern(item, scope, type_, names)
                                  for item, type_ in zip(node.children, types)))

    def pat_list(self, node, scope, expected, names):
        item = self.inference.fresh()
        self.unify(node, list_of(item), expected)
        result = Constant(("int", 0), 2)
        for child in reversed([self.pattern(child, scope, item, names) for child in node.children]):
            result = Construct(0, (child, result), 2)
        return result

    def pat_cons(self, node, scope, expected, names):
        item = self.inference.fresh()
        self.unify(node, list_of(item), expected)
        return Construct(0, (self.pattern(node.children[0], scope, item, names),
                             self.pattern(node.children[1], scope, expected, names)), 2)

    def pat_array(self, node, scope, expected, names):
        item, count = self.inference.fresh(), len(node.children)
        self.unify(node, Constructed("array", (item,)), expected)
        return Check(lambda value: Primitive("equal", (Primitive("length", (value,)), Int(count))),
                     ("length", count), tuple(self.pattern(child, scope, item, names) for child in node.children))

    def pat_or(self, node, scope, expected, names):
        first = Names(names.shared)
        result = self.pattern(node.children[0], scope, expected, first)
        for child in node.children[1:]:
            other = Names(first)
            pattern = self.pattern(child, scope, expected, other)
            if set(other.found) != set(first.found):
                name = min(set(other.found) ^ set(first.found))
                raise SourceError(node.position, f"variable {name} must occur on both sides of this | pattern")
            result = Either(result, pattern)
        for name, (variable, type_) in first.found.items():
            if name in names.found:
                raise SourceError(node.position, f"variable {name} is bound several times in this matching")
            names.found[name] = variable, type_
        return result

    def pat_record(self, node, scope, expected, names):
        labels = self.record_labels(node, [child.children[0] for child in node.children], scope, expected)
        type_, types = self.record_type(labels[0], node, expected)
        fields = [Any()] * len(labels[0].names)
        for label, child in zip(labels, node.children):
            fields[label.index] = self.pattern(child.children[1], scope, types(label), names)
        return Construct(0, tuple(fields))

    def pat_constructor(self, node, scope, expected, names):
        return self.construct_pattern(node, None, scope, expected, names)

    def pat_construct(self, node, scope, expected, names):
        if len(node.children) != 2:
            raise unsupported(node, "a type parameter in a pattern", "gadt")
        return self.construct_pattern(node.children[0], node.children[1], scope, expected, names)

    def construct_pattern(self, node, argument, scope, expected, names):
        constructor = self.constructor_of(node, scope, expected)
        arguments, result = self.constructor_types(constructor)
        self.unify(node, result, expected)
        if argument is None:
            nodes = ()
        elif argument.kind == "pat_any":
            nodes = (argument,) * len(arguments)
        else:
            nodes = self.split(argument, "pat_tuple", len(arguments))
        self.check_arity(node, constructor, len(nodes), argument is not None)
        fields = tuple(self.pattern(item, scope, type_, names) for item, type_ in zip(nodes, arguments))
        if constructor.identity is not None:
            identity = constructor.identity
            return Check(lambda value: Primitive("identical", (Field(value, 0), identity)),
                         ("exception", identity.name), (Any(), *fields))
        if constructor.key[0] == "int":
            return Constant(constructor.key, constructor.total)
        return Construct(constructor.key[1], fields, constructor.total)
