"""The types of patterns, and the values that a pattern takes apart later."""
from ..inference import Rigid, replace
from ..source_tree import Node, SourceError
from .core import (
    Apply, Bang, Binder, Bindings, Build, Choice, Deconstruct, Equals, Failure, Literal, Match, Number, Variable, View,
    Wildcard, bound_names,
)
from .names import ConstructorName, Value
from .types import (
    CHAR, STRING, Polymorphic, functions, instantiated, is_quantified, list_of, tuple_of, unsupported,
)


def rename(pattern, names):
    """The pattern with other names for its variables."""
    if isinstance(pattern, Binder):
        return Binder(names.get(pattern.name, pattern.name), rename(pattern.pattern, names))
    if isinstance(pattern, Deconstruct):
        return Deconstruct(pattern.constructor, pattern.dictionaries,
                           tuple(rename(field, names) for field in pattern.fields))
    if isinstance(pattern, Bang):
        return Bang(rename(pattern.pattern, names))
    return pattern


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
        unique = self.fresh(name)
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
        place = len(later)
        pattern = self.pattern(node.children[0], type_, scope, later)
        if isinstance(pattern, Wildcard) or isinstance(pattern, Binder) and isinstance(pattern.pattern, Wildcard):
            return pattern
        subject = self.fresh("lazy")
        # Lazy patterns further inside take their values from this one.
        later[place:place] = self.projections(pattern, Variable(subject), node)
        return Binder(subject)

    def pattern_typed(self, node, type_, scope, later):
        inner, written = node.children
        for name in self.types.names(written, scope.variables):
            scope.variables = {**scope.variables, name: self.inference.fresh()}
        self.unify(self.types.read(written, scope, scope.variables), type_, node)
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

    def pattern_list(self, node, type_, scope, later):
        item_type = self.inference.fresh()
        self.unify(list_of(item_type), type_, node)
        return self.listed([self.pattern(item, item_type, scope, later) for item in node.children])

    def listed(self, items):
        nil, cons = self.list_constructors
        result = Deconstruct(nil, (), ())
        for item in reversed(items):
            result = Deconstruct(cons, (), (item, result))
        return result

    def pattern_con(self, node, type_, scope, later):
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
        found = scope.value(head.value, head)
        if not isinstance(found, ConstructorName):
            raise SourceError(head.position, f"{head.value} is not a constructor")
        info = found.info
        count = len(info.data.parameters)
        mapping = {variable: self.inference.fresh() for variable in info.variables[:count]}
        for variable in info.variables[count:]:
            mapping[variable] = Rigid((self.fresh("a"),))
        self.unify(replace(info.result, mapping), type_, head)
        for left, right in info.equalities:
            self.inference.refine(replace(left, mapping), replace(right, mapping))
        names = self.solver.assume_context(info.context, mapping)
        return info, names, [replace(item, mapping) for item in info.parameters]

    def deconstruct(self, node, head, arguments, type_, scope, later):
        if head.kind not in ("con", "operator"):
            raise SourceError(node.position, "a pattern needs a constructor")
        info, names, types = self.opened(head, type_, scope)
        if len(arguments) != info.arity:
            raise SourceError(node.position, f"the constructor {head.value} has {info.arity} arguments")
        return Deconstruct(info, names, tuple(
            self.pattern(item, item_type, scope, later) for item, item_type in zip(arguments, types)))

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

    def projections(self, pattern, subject, node):
        """Bindings for the variables of a pattern that is matched when one is needed."""
        names = bound_names(pattern)
        if any(isinstance(item, Deconstruct) and item.dictionaries for item in _inner(pattern)):
            raise SourceError(node.position, "a lazy pattern cannot bind existential types")
        inner = {name: self.fresh(name.rsplit(".", 1)[0]) for name in names}
        failure = Failure(f"{node.position}: Non-exhaustive patterns")
        matched = rename(pattern, inner)
        take = lambda body: Choice(Match((subject,), (((matched,), body),)), failure)
        if len(names) == 1:
            return [(names[0], take(Variable(inner[names[0]])))]
        whole, constructor = self.fresh("parts"), self.tuple_constructor(max(len(names), 2))
        fields = [Variable(inner[name]) for name in names]
        if not names:
            return [(whole, take(Number(0)))]
        result = [(whole, take(Build(constructor, tuple(fields))))]
        for index, name in enumerate(names):
            field = self.fresh(name.rsplit(".", 1)[0])
            pattern = Deconstruct(constructor, (), tuple(
                Binder(field) if index == other else Wildcard() for other in range(len(names))))
            result.append((name, Match((Variable(whole),), (((pattern,), Variable(field)),))))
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

