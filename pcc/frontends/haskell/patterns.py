"""The types of patterns, and the values that a pattern takes apart later."""
from ..inference import Rigid, replace
from ..source_tree import Node, SourceError
from .core import (
    Apply, Bang, Binder, Bindings, Build, Choice, Deconstruct, Equals, Failure, Literal, Match, Number, Variable, View,
    Wildcard,
)
from .names import ConstructorName, PatternName, Value
from .types import (
    CHAR, STRING, UNIT, Polymorphic, applied, constant, function, functions, instantiated, is_quantified, is_state,
    list_of, tuple_of, unboxed_of, unsupported,
)


class Patterns:
    """The part of the elaborator that checks patterns."""

    def pattern(self, node, type_, scope, later):
        """The checked pattern. Its variables enter `scope`; lazy parts add bindings to `later`."""
        method = getattr(self, "pattern_" + node.kind.replace("-", "_"), None)
        if method is None:
            raise unsupported(node, f"a pattern of the form {node.kind}", "pattern-" + node.kind)
        if is_quantified(type_) and node.kind not in ("var", "wildcard", "paren", "bang", "as", "typed"):
            context, type_ = instantiated(type_, self.inference.fresh)
            if context:
                raise unsupported(node, "a pattern for a value that takes dictionaries", "overloaded-pattern")
        return method(node, type_, scope, later)

    def bind(self, name, type_, scope, node):
        if name in scope.values:
            raise SourceError(node.position, f"{name} is bound twice")
        unique = self.fresh("world" if is_state(type_) else name)
        scope.values[name] = Value(unique, Polymorphic((), (), type_), local=True)
        return unique

    def pattern_var(self, node, type_, scope, later):
        return Binder(self.bind(node.value, type_, scope, node))

    def pattern_wildcard(self, node, type_, scope, later):
        return Wildcard()

    def pattern_paren(self, node, type_, scope, later):
        return self.pattern(node.children[0], type_, scope, later)

    def pattern_as(self, node, type_, scope, later):
        name = self.bind(node.value, type_, scope, node)
        return Binder(name, self.pattern(node.children[0], type_, scope, later))

    def pattern_bang(self, node, type_, scope, later):
        return Bang(self.pattern(node.children[0], type_, scope, later))

    def pattern_lazy(self, node, type_, scope, later):
        known, inner = set(scope.values), []
        pattern = self.pattern(node.children[0], type_, scope, inner)
        if not inner and (isinstance(pattern, Wildcard) or
                          isinstance(pattern, Binder) and isinstance(pattern.pattern, Wildcard)):
            return pattern
        subject, visible = self.fresh("lazy"), []
        for name, value in scope.values.items():
            if name not in known:
                visible.append((self.fresh(name), value.name))
                scope.values[name] = Value(visible[-1][0], value.scheme, local=True)
        later.extend(self.projections(pattern, inner, Variable(subject), visible, node))
        return Binder(subject)

    def pattern_typed(self, node, type_, scope, later):
        inner, written = node.children
        for name in self.types.names(written, scope.variables):
            scope.variables = {**scope.variables, name: self.inference.fresh()}
        self.unify(self.written_type(written, scope), type_, node)
        return self.pattern(inner, type_, scope, later)

    def pattern_view(self, node, type_, scope, later):
        function, inner = node.children
        result = self.inference.fresh()
        core = self.expression(function, functions([type_], result), scope)
        subject = self.fresh("viewed")
        place = len(later)
        later.append(None)
        later[place] = View(Apply(core, (Variable(subject),)), self.pattern(inner, result, scope, later))
        return Binder(subject)

    def pattern_tuple(self, node, type_, scope, later):
        types = [self.inference.fresh() for _ in node.children]
        self.unify(tuple_of(types), type_, node)
        return Deconstruct(self.tuple_constructor(len(types)), (), tuple(
            self.pattern(item, item_type, scope, later) for item, item_type in zip(node.children, types)))

    def pattern_unboxed_tuple(self, node, type_, scope, later):
        if len(node.children) == 1:
            return self.pattern_paren(node, type_, scope, later)
        types = tuple(self.inference.fresh() for _ in node.children)
        self.unify(unboxed_of(types), type_, node)
        return Deconstruct(self.unboxed_constructor(len(types)), (), tuple(
            self.pattern(item, item_type, scope, later) for item, item_type in zip(node.children, types)), types)

    def pattern_primitive(self, node, type_, scope, later):
        kind, value = node.value
        if kind == "Char#":
            return self.pattern_char(Node("char", node.position, value), type_, scope, later)
        self.do_primitive(node, type_, scope)
        return self.pattern_integer(
            Node("integer" if isinstance(value, int) else "fraction", node.position, value), type_, scope, later)

    def pattern_list(self, node, type_, scope, later):
        item_type = self.inference.fresh()
        if "OverloadedLists" in self.extensions:
            convert = self.reference(self.from_module("GHC.IsList", "toList", node), function(type_, list_of(item_type)), node)
            subject, place = self.fresh("viewed"), len(later)
            later.append(None)
            items = self.listed([self.pattern(item, item_type, scope, later) for item in node.children])
            later[place] = View(Apply(convert, (Variable(subject),)), items)
            return Binder(subject)
        self.unify(list_of(item_type), type_, node)
        return self.listed([self.pattern(item, item_type, scope, later) for item in node.children])

    def listed(self, items):
        nil, cons = self.list_constructors
        result = Deconstruct(nil, (), ())
        for item in reversed(items):
            result = Deconstruct(cons, (), (item, result))
        return result

    def pattern_con(self, node, type_, scope, later):
        if node.value == "[]" and "OverloadedLists" in self.extensions:
            return self.pattern_list(Node("list", node.position), type_, scope, later)
        return self.deconstruct(node, node, [], type_, scope, later)

    def pattern_apply(self, node, type_, scope, later):
        head, *arguments = node.children
        while head.kind == "paren":
            head = head.children[0]
        return self.deconstruct(node, head, arguments, type_, scope, later)

    def pattern_operation(self, node, type_, scope, later):
        left, operator, right = node.children
        return self.deconstruct(node, operator, [left, right], type_, scope, later)

    def opened(self, head, type_, scope):
        """(constructor, names of its dictionaries, types of its fields)."""
        found = self.lookup(head.value, head, scope)
        if isinstance(found, PatternName):
            raise unsupported(head, "a pattern synonym with fields", "pattern-synonym-fields")
        if not isinstance(found, ConstructorName):
            raise SourceError(head.position, f"{head.value} is not a constructor")
        return self.entered(found.info, head, type_)

    def entered(self, info, head, type_):
        """What `opened` gives for a constructor whose value has this type."""
        count = len(info.data.parameters)
        mapping = {variable: self.inference.fresh() for variable in info.variables[:count]}
        for variable in info.variables[count:]:
            mapping[variable] = Rigid((self.fresh("a"),))
        self.unify(replace(info.result, mapping), type_, head)
        for left, right in info.equalities:
            self.inference.refine(replace(left, mapping), replace(right, mapping))
        if info.equalities:
            self.solver.reveal()
        names = self.solver.assume_context(info.context, mapping)
        return info, names, [replace(item, mapping) for item in info.parameters]

    def deconstruct(self, node, head, arguments, type_, scope, later):
        if head.kind not in ("con", "operator"):
            raise SourceError(node.position, "a pattern needs a constructor")
        found = self.lookup(head.value, head, scope)
        if isinstance(found, PatternName):
            return self.matched(found, node, head, arguments, type_, scope, later)
        info, names, types = self.opened(head, type_, scope)
        if len(arguments) != info.arity:
            raise SourceError(node.position, f"the constructor {head.value} has {info.arity} arguments")
        return Deconstruct(info, names, tuple(
            self.pattern(item, item_type, scope, later) for item, item_type in zip(arguments, types)))

    def matched(self, synonym, node, head, arguments, type_, scope, later):
        """A pattern synonym: `Just` the parts that its function finds."""
        if len(arguments) != synonym.arity:
            raise SourceError(node.position, f"the pattern {head.value} has {synonym.arity} arguments")
        carrier, types = synonym.carrier, [self.inference.fresh() for _ in arguments]
        parts = self.inference.fresh() if carrier else types[0] if len(types) == 1 else tuple_of(types) if types else UNIT
        just = self.basis["Just"].info
        core = self.reference(synonym.matcher, function(type_, applied(constant(just.data.name), parts)), head)
        subject, place = self.fresh("viewed"), len(later)
        later.append(None)
        if carrier:
            info, names, types = self.entered(carrier.info, head, parts)
        patterns = tuple(self.pattern(item, part, scope, later) for item, part in zip(arguments, types))
        inner = Deconstruct(info, names, patterns) if carrier else patterns[0] if len(types) == 1 else \
            Deconstruct(self.tuple_constructor(len(types)), (), patterns) if types else Wildcard()
        later[place] = View(Apply(core, (Variable(subject),)), Deconstruct(just, (), (inner,)))
        return Binder(subject)

    def pattern_record(self, node, type_, scope, later):
        head, *fields = node.children
        info, names, types = self.opened(head, type_, scope)
        found = {}
        for item in fields:
            if item.kind == "all-fields":
                for name in info.fields:
                    if name not in found:
                        found[name] = Node("var", item.position, name)
                continue
            short = item.value.rsplit(".", 1)[-1]
            if short not in info.fields:
                raise SourceError(item.position, f"{head.value} has no field {short}")
            found[short] = Node("var", item.position, short) if item.kind == "field-pun" else item.children[0]
        patterns = [Wildcard() for _ in types]
        for name, item in found.items():
            index = info.fields.index(name)
            patterns[index] = self.pattern(item, types[index], scope, later)
        return Deconstruct(info, names, tuple(patterns))

    def pattern_char(self, node, type_, scope, later):
        self.unify(CHAR, type_, node)
        return Equals(Number(ord(node.value)), None)

    def pattern_string(self, node, type_, scope, later):
        self.unify(STRING, type_, node)
        return self.listed([Equals(Number(ord(item)), None) for item in node.value])

    def pattern_integer(self, node, type_, scope, later, sign=1):
        return Equals(self.number(node, type_, sign), self.reference(self.built("=="), functions(
            [type_, type_], self.boolean), node))

    pattern_fraction = pattern_integer

    def pattern_negation(self, node, type_, scope, later):
        return self.pattern_integer(node.children[0], type_, scope, later, -1)

    def number(self, node, type_, sign=1):
        if node.kind == "integer":
            convert = self.reference(self.built("fromInteger"), functions([self.integer], type_), node)
            return Literal(sign * node.value, type_, convert)
        if node.kind != "fraction":
            raise SourceError(node.position, "a number was expected")
        convert = self.reference(self.built("fromRational"), functions([self.rational], type_), node)
        mantissa, base, exponent = node.value
        return Literal((sign * mantissa, base, exponent), type_, convert)

    # Taking a value apart later ------------------------------------------

    def projections(self, pattern, later, subject, visible, node):
        """Bindings for the variables of a pattern that is matched when one is needed.

        `visible` pairs the name that others use with the one inside of the pattern.
        """
        if any(isinstance(item, Deconstruct) and item.dictionaries for item in _inner(pattern)):
            raise SourceError(node.position, "a lazy pattern cannot bind existential types")
        failure = Failure(f"{node.position}: Non-exhaustive patterns")
        take = lambda body: Choice(Match((subject,), (((pattern,), self.after(later, body)),)), failure)
        if not visible:
            return [(self.fresh("parts"), take(Number(0)))]
        if len(visible) == 1:
            return [(visible[0][0], take(Variable(visible[0][1])))]
        whole, constructor = self.fresh("parts"), self.tuple_constructor(len(visible))
        result = [(whole, take(Build(constructor, tuple(Variable(name) for _, name in visible))))]
        for index, (name, _) in enumerate(visible):
            field = self.fresh("part")
            fields = tuple(Binder(field) if index == other else Wildcard() for other in range(len(visible)))
            result.append((name, Match((Variable(whole),), (((Deconstruct(constructor, (), fields),), Variable(field)),))))
        return result

    @staticmethod
    def after(later, body):
        """The body inside of the bindings of lazy patterns and the matches of view patterns."""
        for item in reversed(later):
            if isinstance(item, View):
                body = Match((item.function,), (((item.pattern,), body),))
            else:
                body = Bindings((item,), body)
        return body


def _inner(pattern):
    yield pattern
    for item in getattr(pattern, "fields", ()):
        yield from _inner(item)
    if isinstance(pattern, (Binder, Bang)):
        yield from _inner(pattern.pattern)

