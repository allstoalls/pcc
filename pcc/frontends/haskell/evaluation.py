"""Type inference for expressions and groups of bindings.

`expression(node, type, scope)` checks an expression against a type, which may
be a fresh variable, and returns its core form. A constraint becomes a
dictionary: a parameter of the function whose type is generalized, or a value
that the solver finds.
"""
from collections import defaultdict

from ..inference import Mismatch, Rigid, Variable as Open, prune, replace, variables_of
from ..source_tree import Node, SourceError
from .core import (
    Abstraction, Apply, Bang, Binder, Bindings, Build, Bytes, Choice, Deconstruct, Failure, Fall, Group, Match, Method, Missing, Named, Number,
    Occurrence, Sequence, String, Test, Variable, Wildcard,
    components,
)
from .names import ConstructorName, FieldName, PatternName, Value
from .pattern_synonyms import BUILDER, BUILT, MATCHER
from .patterns import Patterns
from .solving import Implied
from .types import (
    BOOL, CHAR, DOUBLE, FLOAT, INT, STRING, Polymorphic, constant, default_type, function, functions, instantiated,
    is_quantified, is_state, list_of, spine, text_of, tuple_of, unboxed_of, unsupported,
)

IGNORED = frozenset([
    "fixity", "inline", "specialize", "specialize-instance", "rules", "annotation", "deprecated", "warning", "warned",
    "minimal", "complete", "default", "role-annotation", "kind-signature", "cost-centre-declaration", "opaque",
    "splice-ignored",
])


def variable(node, name):
    return Node("var", node.position, name)


def built(node, name):
    return Node("var", node.position, BUILT + name)


def call(node, *parts):
    return Node("apply", node.position, None, list(parts))


class Expressions(Patterns):
    """The part of the elaborator that checks expressions."""

    boolean = BOOL

    def unify(self, actual, expected, node):
        try:
            self.inference.unify(actual, expected)
        except Mismatch as error:
            names = {}
            if error.infinite:
                raise SourceError(node.position, "the type " + text_of(actual, names) + " would contain itself") from None
            raise SourceError(node.position, f"the type is {text_of(actual, names)}, but {text_of(expected, names)}"
                                             " is needed here") from None

    def expression(self, node, type_, scope):
        method = getattr(self, "do_" + node.kind.replace("-", "_"), None)
        if method is None:
            raise unsupported(node, f"an expression of the form {node.kind}", "expression-" + node.kind)
        if is_quantified(type_):
            return self.polymorphic(lambda type_: method(node, type_, scope), type_)
        return method(node, type_, scope)

    def do_default_method(self, node, type_, scope):
        """The default method of a class whose type is not that of the method."""
        klass, name = node.value
        return self.reference(Value(klass.defaults[name], default_type(klass, name)), type_, node)

    def polymorphic(self, check, type_):
        """An argument whose type is quantified: a function of its dictionaries."""
        solver, outer, mark = self.solver, self.solver.wanted, len(self.solver.givens)
        solver.wanted, revealed = [], len(self.inference.refined)
        self.inference.enter()
        context, type_ = instantiated(type_, lambda: self.skolem(None, {}))
        names = solver.assume_context(context, {})
        core = check(type_)
        self.inference.leave()
        self.settle(outer)
        del solver.givens[mark:]
        self.inference.restore(revealed)
        return Abstraction(names, core) if names else core

    def instance_of(self, type_, core, node):
        """(core, type) of a value whose type may be quantified, at a fresh instance."""
        while is_quantified(type_):
            context, type_ = instantiated(type_, self.inference.fresh)
            evidence = tuple(self.solver.need(klass, types, node.position) for klass, types in context)
            core = apply(core, evidence)
        return core, type_

    # Names ---------------------------------------------------------------

    def built(self, name):
        return self.basis[name]

    def lookup(self, name, node, scope):
        if name.startswith(BUILT) and name != BUILT:
            short = name[len(BUILT):]
            return self.basis[short] if short in self.basis else self.all_of("Data.Data", node)[short]
        if name == "(##)":
            name = "()"
        return scope.value(name, node)

    def reference(self, value, type_, node, explicit=()):
        """A use of a variable at an instance of its type."""
        if isinstance(value, ConstructorName):
            return self.constructor(value.info, type_, node, explicit)
        if isinstance(value, PatternName):
            if value.builder is None:
                raise SourceError(node.position, f"{value.short} can only be used in patterns")
            return self.reference(value.builder, type_, node, explicit)
        core = Variable(value.name) if value.local else Named(value.name)
        if value.scheme is None:
            self.unify(value.type, type_, node)
            return Occurrence(core, value.group)
        scheme = value.scheme
        if not scheme.variables and not scheme.context:
            core, found = self.instance_of(scheme.type, core, node)
            self.unify(found, type_, node)
            return core
        mapping = {item: self.inference.fresh() for item in scheme.variables}
        for item, chosen in zip(scheme.variables, explicit):
            if chosen is not None:
                mapping[item] = chosen
        self.unify(replace(scheme.type, mapping), type_, node)
        evidence = [self.solver.need(klass, tuple(replace(item, mapping) for item in types), node.position)
                    for klass, types in scheme.context]
        if value.klass is not None:
            return Apply(Method(evidence[0], value.klass, value.index), tuple(evidence))
        if evidence and value.group is not None:
            value.group.uses.append(tuple(evidence))
        return Apply(core, tuple(evidence)) if evidence else core

    def constructor(self, info, type_, node, explicit=()):
        mapping = {item: self.inference.fresh() for item in info.variables}
        for item, chosen in zip(info.variables, explicit):
            if chosen is not None:
                mapping[item] = chosen
        self.unify(functions([replace(item, mapping) for item in info.parameters], replace(info.result, mapping)),
                   type_, node)
        for left, right in info.equalities:
            self.unify(replace(left, mapping), replace(right, mapping), node)
        evidence = tuple(self.solver.need(klass, tuple(replace(item, mapping) for item in types), node.position)
                         for klass, types in info.context)
        if not info.arity:
            return Build(info, evidence)
        return Apply(Named(info.name), evidence) if evidence else Named(info.name)

    def do_var(self, node, type_, scope):
        return self.reference(self.lookup(node.value, node, scope), type_, node)

    do_operator = do_var

    def do_con(self, node, type_, scope):
        if node.value == "[]" and "OverloadedLists" in self.extensions:
            return self.do_list(Node("list", node.position), type_, scope)
        return self.do_var(node, type_, scope)

    def do_wildcard(self, node, type_, scope):
        raise SourceError(node.position, "a wildcard is no expression")

    # Literals and data ---------------------------------------------------

    def do_integer(self, node, type_, scope):
        return self.number(node, type_)

    do_fraction = do_integer

    def do_negation(self, node, type_, scope):
        inner = node.children[0]
        if inner.kind in ("integer", "fraction"):
            return self.number(inner, type_, -1)
        return self.do_apply(call(node, built(node, "negate"), inner), type_, scope)

    def do_char(self, node, type_, scope):
        self.unify(CHAR, type_, node)
        return Number(ord(node.value))

    def do_string(self, node, type_, scope):
        if "OverloadedStrings" in self.extensions:
            convert = self.reference(self.built("fromString"), functions([STRING], type_), node)
            return Apply(convert, (String(node.value),))
        self.unify(STRING, type_, node)
        return String(node.value)

    def do_quotation(self, node, type_, scope):
        return Missing("Template Haskell is not supported yet", node.position, "template-haskell")

    def do_quoted_expression(self, node, type_, scope):
        """The splices in a quotation have the type of the whole, which can be all that says what their variables are."""
        pending = list(node.children)
        while pending:
            item = pending.pop()
            if item.kind == "splice" and item.children[0].kind == "var" and scope.find("values", item.children[0].value):
                self.expression(item.children[0], type_, scope)
            elif item.kind != "splice":
                pending.extend(item.children)
        return self.do_quotation(node, type_, scope)

    do_typed_quotation = do_quoted_type = do_quoted_pattern = do_quoted_declarations = do_quotation

    def do_primitive(self, node, type_, scope):
        kind, value = node.value
        if kind == "Addr#":
            self.load("GHC.Prim", node)
            self.unify(constant("GHC.Prim.Addr#"), type_, node)
            return Bytes(value.encode("latin-1"))
        if kind == "Char#":
            return self.do_char(Node("char", node.position, value), type_, scope)
        if kind == "Word#":
            self.load("Data.Word", node)
        boxed = {"Int#": INT, "Word#": constant("Data.Word.Word"), "Double#": DOUBLE, "Float#": FLOAT}.get(kind)
        if boxed is None:
            raise unsupported(node, f"a literal of the type {kind}", "primitive-literal")
        self.unify(boxed, type_, node)
        return self.number(Node("integer" if isinstance(value, int) else "fraction", node.position, value), type_)

    def do_unboxed_tuple(self, node, type_, scope):
        return self.do_paren(node, type_, scope) if len(node.children) == 1 else self.do_tuple(node, type_, scope, True)

    def do_list(self, node, type_, scope):
        item_type = self.inference.fresh()
        if "OverloadedLists" in self.extensions:
            convert = self.reference(self.from_module("GHC.IsList", "fromListN", node), functions(
                [INT, list_of(item_type)], type_), node)
            type_, count = list_of(item_type), Number(len(node.children))
            return Apply(convert, (count, self.plain_list(node, item_type, scope)))
        self.unify(list_of(item_type), type_, node)
        return self.plain_list(node, item_type, scope)

    def plain_list(self, node, item_type, scope):
        nil, cons = self.list_constructors
        items = [self.expression(item, item_type, scope) for item in node.children]
        result = Build(nil, ())
        for item in reversed(items):
            result = Build(cons, (item, result))
        return result

    def do_tuple(self, node, type_, scope, unboxed=False):
        types = [self.inference.fresh() for _ in node.children]
        missing = [index for index, item in enumerate(node.children) if item.kind == "missing"]
        whole = (unboxed_of if unboxed else tuple_of)(types)
        self.unify(functions([types[index] for index in missing], whole), type_, node)
        names = {index: self.fresh("part") for index in missing}
        fields = tuple(Variable(names[index]) if index in names else self.expression(item, types[index], scope)
                       for index, item in enumerate(node.children))
        result = Build(self.unboxed_constructor(len(types)), fields, tuple(types)) if unboxed else \
            Build(self.tuple_constructor(len(types)), fields)
        return Abstraction(tuple(names.values()), result) if names else result

    def do_paren(self, node, type_, scope):
        return self.expression(node.children[0], type_, scope)

    do_cost_centre = do_paren

    # Functions -----------------------------------------------------------

    def do_apply(self, node, type_, scope):
        head, *arguments = node.children
        while head.kind == "paren":
            head = head.children[0]
        if head.kind == "apply":
            return self.do_apply(Node("apply", node.position, None, head.children + arguments), type_, scope)
        explicit = []
        while arguments and arguments[0].kind == "type-argument":
            written = arguments.pop(0).children[0]
            explicit.append(None if written.kind == "wildcard" else self.written_type(written, scope))
        if explicit and head.kind not in ("var", "con"):
            raise unsupported(node, "a type argument here", "type-argument")
        head_type = self.inference.fresh()
        if explicit:
            core = self.reference(self.lookup(head.value, head, scope), head_type, head, explicit)
        else:
            core = self.expression(head, head_type, scope)
        types, result = [], head_type
        for argument in arguments:
            parts = spine(result)
            if getattr(parts[0], "name", None) == "->" and len(parts[1]) == 2:
                parameter, result = parts[1]
            else:
                parameter, rest = self.inference.fresh(), self.inference.fresh()
                self.unify(result, function(parameter, rest), argument)
                result = rest
            types.append(parameter)
        self.unify(result, type_, node)
        values, effects = [], []
        for item, item_type in zip(arguments, types):
            value = self.expression(item, item_type, scope)
            if is_state(item_type):
                value = self.passed_state(value, effects)
            elif isinstance(prune(item_type), Open) and not isinstance(value, (Variable, Named, Number, Abstraction)):
                self.unclear.append((item_type, item))
            values.append(value)
        result = apply(core, tuple(values))
        for name, value in reversed(effects):
            result = Match((value,), (((Bang(Binder(name)),), result),))
        return result

    def passed_state(self, value, effects):
        """A state as an argument. What makes it happens before the call, so it joins `effects`."""
        if isinstance(value, Variable) and value.name.startswith("world."):
            return value
        name = self.fresh("world")
        effects.append((name, value))
        return Variable(name)

    def do_operation(self, node, type_, scope):
        left, operator, right = node.children
        if operator.value == "$" and self.lookup("$", operator, scope) is self.basis["$"]:
            return self.do_apply(call(node, left, right), type_, scope)
        return self.do_apply(call(node, operator, left, right), type_, scope)

    def do_left_section(self, node, type_, scope):
        operand, operator = node.children
        return self.do_apply(call(node, operator, operand), type_, scope)

    def do_right_section(self, node, type_, scope):
        operator, operand = node.children
        left, right, result = (self.inference.fresh() for _ in range(3))
        core = self.expression(operator, functions([left, right], result), scope)
        self.unify(function(left, result), type_, node)
        value, name = self.expression(operand, right, scope), self.fresh("left")
        if isinstance(value, (Variable, Named, Number)):
            return Abstraction((name,), apply(core, (Variable(name), value)))
        kept = self.fresh("right")
        return Bindings(((kept, value),), Abstraction((name,), apply(core, (Variable(name), Variable(kept)))))

    def do_lambda(self, node, type_, scope):
        patterns, body = node.children
        return self.clauses([(patterns.children, body)], len(patterns.children), type_, scope, node)

    def do_lambda_case(self, node, type_, scope):
        return self.clauses([(item.children[0].children, item.children[1]) for item in node.children[0].children],
                            1, type_, scope, node)

    def do_lambda_cases(self, node, type_, scope):
        rows = [(item.children[0].children, item.children[1]) for item in node.children[0].children]
        return self.clauses(rows, len(rows[0][0]), type_, scope, node)

    def clauses(self, rows, count, type_, scope, node):
        """A function of `count` arguments made of (patterns, right side) rows."""
        types, result = [], type_
        for _ in range(count):
            parts = spine(result)
            if getattr(parts[0], "name", None) == "->" and len(parts[1]) == 2:
                parameter, result = parts[1]
            else:
                parameter, rest = self.inference.fresh(), self.inference.fresh()
                self.unify(function(parameter, rest), result, node)
                result = rest
            types.append(parameter)
        checked = tuple(self.clause(patterns, types, body, result, scope, node) for patterns, body in rows)
        if len(checked) == 1 and all(isinstance(item, Binder) and isinstance(item.pattern, Wildcard)
                                     for item in checked[0][0]):
            names = tuple(item.name for item in checked[0][0])
            body = checked[0][1]
        else:
            names = tuple(self.fresh("argument") for _ in range(count))
            body = Match(tuple(Variable(name) for name in names), checked)
        body = Choice(body, Failure(f"{node.position}: Non-exhaustive patterns"))
        return Abstraction(names, body) if names else body

    def clause(self, patterns, types, body, result, scope, node):
        """One row: its patterns and its body, which may fall through."""
        if len(patterns) != len(types):
            raise SourceError(node.position, "the clauses have different numbers of arguments")
        def check():
            inner, later = scope.child(), []
            checked = tuple(self.pattern(item, type_, inner, later) for item, type_ in zip(patterns, types))
            return checked, self.after(later, self.right_side(body, result, inner))
        return self.branch(check)

    def branch(self, check):
        """What patterns reveal, dictionaries and equal types, counts only for what `check` checks."""
        solver, wanted = self.solver, self.solver.wanted
        givens, refined = len(solver.givens), len(self.inference.refined)
        solver.wanted = []
        result = check()
        if len(solver.givens) > givens or len(self.inference.refined) > refined:
            solver.wanted = solver.reduce(solver.wanted)
            del solver.givens[givens:]
            self.inference.restore(refined)
        solver.wanted = wanted + solver.wanted
        return result

    # Choices -------------------------------------------------------------

    def right_side(self, node, type_, scope):
        """The body of a clause: an expression, or guarded ones, with `where` bindings."""
        if node.kind != "right-side":
            return self.expression(node, type_, scope)
        children = node.children
        if children[-1].kind == "where":
            return self.bindings(children[-1].children, scope,
                                 lambda inner: self.guarded(children[:-1], type_, inner))
        return self.guarded(children, type_, scope)

    def guarded(self, nodes, type_, scope):
        if nodes[0].kind != "guarded":
            return self.expression(nodes[0], type_, scope)
        result = None
        for node in reversed(nodes):
            guards, body = node.children
            core = self.guards(guards.children, body, type_, scope)
            result = core if result is None else Choice(core, result)
        return result

    def guards(self, nodes, body, type_, scope):
        if not nodes:
            return self.expression(body, type_, scope)
        node, *rest = nodes
        if node.kind == "expression":
            condition = self.expression(node.children[0], BOOL, scope)
            return Test(condition, self.guards(rest, body, type_, scope), Fall())
        if node.kind == "let-statement":
            return self.bindings(node.children, scope, lambda inner: self.guards(rest, body, type_, inner))
        if node.kind == "bind":
            pattern, value = node.children
            subject_type = self.inference.fresh()
            subject = self.expression(value, subject_type, scope)

            def check():
                inner, later = scope.child(), []
                checked = self.pattern(pattern, subject_type, inner, later)
                return (checked,), self.after(later, self.guards(rest, body, type_, inner))
            return Match((subject,), (self.branch(check),))
        raise unsupported(node, "this form of guard", "guard-" + node.kind)

    def do_if(self, node, type_, scope):
        condition, yes, no = node.children
        test = self.expression(condition, BOOL, scope)
        return Test(test, self.expression(yes, type_, scope), self.expression(no, type_, scope))

    def do_multi_if(self, node, type_, scope):
        return Choice(self.guarded(node.children, type_, scope),
                      Failure(f"{node.position}: Non-exhaustive guards in multi-way if"))

    def do_case(self, node, type_, scope):
        subject, alternatives = node.children
        subject_type = self.inference.fresh()
        core = self.expression(subject, subject_type, scope)
        rows = tuple(self.clause(item.children[0].children, [subject_type], item.children[1], type_, scope, item)
                     for item in alternatives.children)
        if is_state(subject_type):
            rows = tuple(((Bang(pattern),), body) for (pattern,), body in rows)
        return Choice(Match((core,), rows), Failure(f"{node.position}: Non-exhaustive patterns in case"))

    def do_let(self, node, type_, scope):
        bindings, body = node.children
        return self.bindings(bindings.children, scope, lambda inner: self.expression(body, type_, inner))

    def do_typed(self, node, type_, scope):
        inner, written = node.children
        name = " typed"
        return self.bindings([
            Node("signature", node.position, None, [variable(node, name), written]),
            Node("function", node.position, name, [Node("clause", node.position, None, [
                Node("patterns", node.position), Node("right-side", node.position, None, [inner])])]),
        ], scope, lambda scope: self.expression(variable(node, name), type_, scope))

    # Notation that stands for calls of the library ------------------------

    def do_do(self, node, type_, scope):
        return self.expression(self.statements(node, node.children, scope), type_, scope)

    def statements(self, node, items, scope):
        last = items[-1]
        if last.kind != "expression":
            raise SourceError(last.position, "the last statement of a do block must be an expression")
        result = last.children[0]
        for item in reversed(items[:-1]):
            if item.kind == "expression":
                result = call(item, built(item, ">>"), item.children[0], result)
            elif item.kind == "let-statement":
                result = Node("let", item.position, None, [Node("bindings", item.position, None, item.children), result])
            elif item.kind == "bind":
                pattern, value = item.children
                if self.certain(pattern, scope):
                    rest = Node("lambda", item.position, None, [Node("patterns", item.position, None, [pattern]), result])
                else:
                    message = f"Pattern match failure in `do' block at {item.position}"
                    failed = call(item, built(item, "fail"), Node("string", item.position, message))
                    rows = [(pattern, result), (Node("wildcard", item.position), failed)]
                    rest = Node("lambda-case", item.position, None, [Node("alternatives", item.position, None, [
                        Node("alternative", item.position, None, [
                            Node("patterns", item.position, None, [left]),
                            Node("right-side", item.position, None, [right])]) for left, right in rows])])
                result = call(item, built(item, ">>="), value, rest)
            else:
                raise unsupported(item, f"the statement form {item.kind}", "statement-" + item.kind)
        return result

    def certain(self, node, scope):
        """Whether a pattern matches every value."""
        if node.kind in ("var", "wildcard", "lazy"):
            return True
        if node.kind in ("paren", "bang", "as", "typed", "tuple"):
            return all(self.certain(item, scope) for item in (node.children[:1] if node.kind == "typed" else node.children))
        head, arguments = (node.children[0], node.children[1:]) if node.kind == "apply" else (node, ())
        found = scope.value(head.value, head) if head.kind == "con" else None
        return isinstance(found, ConstructorName) and len(found.info.data.constructors) == 1 \
            and all(self.certain(item, scope) for item in arguments)

    def do_comprehension(self, node, type_, scope):
        body, *branches = node.children
        if len(branches) != 1 or branches[0].kind != "qualifiers":
            raise unsupported(node, "a parallel list comprehension", "parallel-comprehension")
        item_type = self.inference.fresh()
        self.unify(list_of(item_type), type_, node)
        return self.qualified(body, branches[0].children, Build(self.list_constructors[0], ()), item_type, scope)

    def qualified(self, body, items, rest, type_, scope):
        """`[body | items] ++ rest` without building lists in between."""
        nil, cons = self.list_constructors
        if not items:
            return Build(cons, (self.expression(body, type_, scope), rest))
        item, *further = items
        if item.kind == "expression":
            condition = self.expression(item.children[0], BOOL, scope)
            return Test(condition, self.qualified(body, further, rest, type_, scope), rest)
        if item.kind == "let-statement":
            return self.bindings(item.children, scope, lambda inner: self.qualified(body, further, rest, type_, inner))
        if item.kind != "bind":
            raise unsupported(item, "this form of qualifier", "qualifier-" + item.kind)
        pattern, source = item.children
        source_type = self.inference.fresh()
        values = self.expression(source, list_of(source_type), scope)
        next_, tail, argument = map(self.fresh, ("next", "tail", "items"))
        again = Apply(Variable(next_), (Variable(tail),))

        def check():
            inner, later = scope.child(), []
            checked = self.pattern(pattern, source_type, inner, later)
            return checked, self.after(later, self.qualified(body, further, again, type_, inner))
        checked, core = self.branch(check)
        cell = lambda head: Deconstruct(cons, (), (head, Binder(tail)))
        rows = [((Deconstruct(nil, (), ()),), rest), ((cell(checked),), core)]
        if not self.certain(pattern, scope):
            rows.append(((cell(Wildcard()),), again))
        function = Abstraction((argument,), Match((Variable(argument),), tuple(rows)))
        return Bindings(((next_, function),), Apply(Variable(next_), (values,)))

    def do_range(self, node, type_, scope):
        name = {"from": "enumFrom", "from-then": "enumFromThen", "from-to": "enumFromTo",
                "from-then-to": "enumFromThenTo"}[node.value]
        return self.do_apply(call(node, built(node, name), *node.children), type_, scope)

    # Records -------------------------------------------------------------

    def given_fields(self, nodes, info, scope):
        """(name, expression) of every field that a construction or update sets."""
        for item in nodes:
            if item.kind == "all-fields":
                for name in info.fields:
                    if all(other.value != name for other in nodes) and (found := scope.find("values", name)) is not None \
                            and not any(isinstance(entry, FieldName) for entry in (
                                found if isinstance(found, list) else [found])):
                        yield name, variable(item, name)
                continue
            short = item.value.rsplit(".", 1)[-1]
            yield short, variable(item, short) if item.kind == "field-pun" else item.children[0]

    def do_record(self, node, type_, scope):
        head, *fields = node.children
        found = scope.value(head.value, head)
        if not isinstance(found, ConstructorName):
            raise SourceError(head.position, f"{head.value} is not a constructor")
        info = found.info
        types = [self.inference.fresh() for _ in info.parameters]
        core = self.constructor(info, functions(types, type_), head)
        values = [Failure(f"{node.position}: Missing field in record construction"
                          + (" " + info.fields[index] if info.fields else "")) for index in range(info.arity)]
        for name, item in self.given_fields(fields, info, scope):
            if name not in info.fields:
                raise SourceError(node.position, f"{head.value} has no field {name}")
            index = info.fields.index(name)
            values[index] = self.expression(item, types[index], scope)
        return apply(core, tuple(values)) if values else core

    def do_record_update(self, node, type_, scope):
        subject, *fields = node.children
        first = scope.field(fields[0].value, fields[0])
        chosen = [short for item in fields for short in [item.value.rsplit(".", 1)[-1]]]
        infos = [info for info in first.constructors if all(name in info.fields for name in chosen)]
        if not infos:
            raise SourceError(node.position, "no constructor has all these fields")
        old_type, given = self.inference.fresh(), {}
        value_types = {name: self.inference.fresh() for name in chosen}
        core = self.expression(subject, old_type, scope)
        for item, name in zip(fields, chosen):
            expression = variable(item, name) if item.kind == "field-pun" else item.children[0]
            given[name] = self.fresh(name), self.expression(expression, value_types[name], scope)
        rows = []
        for info in infos:
            if info.context or info.equalities or len(info.variables) > len(info.data.parameters):
                raise unsupported(node, "an update of a value with existential types", "existential-update")
            # A type parameter that only updated fields mention can change.
            kept = {item for name, type__ in zip(info.fields, info.parameters) if name not in chosen
                    for item in variables_of(type__)}
            old = {item: self.inference.fresh() for item in info.variables}
            new = {item: old[item] if item in kept else self.inference.fresh() for item in info.variables}
            self.unify(replace(info.result, old), old_type, node)
            self.unify(replace(info.result, new), type_, node)
            names = [self.fresh(name) for name in info.fields]
            for name, item in zip(info.fields, info.parameters):
                if name in chosen:
                    self.unify(value_types[name], replace(item, new), node)
            patterns = tuple(Wildcard() if name in chosen else Binder(unique) for name, unique in zip(info.fields, names))
            values = tuple(Variable(given[name][0] if name in chosen else unique)
                           for name, unique in zip(info.fields, names))
            rows.append(((Deconstruct(info, (), patterns),), Build(info, values)))
        body = Choice(Match((core,), tuple(rows)), Failure(f"{node.position}: No match in record update"))
        return Bindings(tuple(given.values()), body)

    # Groups of bindings ---------------------------------------------------

    def bindings(self, nodes, scope, body):
        """Local definitions around what `body(scope)` gives."""
        inner = scope.child()
        values, strict = self.definitions(nodes, inner, True)
        if "Strict" in self.extensions:
            strict += [entry.name for entry in (inner.values[node.value] for node in nodes if node.kind == "function"
                       and not node.children[0].children[0].children) if not entry.scheme.context]
        result = body(inner)
        for name in reversed(strict):
            result = Sequence(Variable(name), result)
        return Bindings(tuple(values), result)

    def definitions(self, nodes, scope, local, unique=None):
        """Check a list of declarations whose names enter `scope`. Returns ([(name, core)], strict names)."""
        unique = unique or self.fresh
        signatures, plain, result, strict = {}, [], [], []
        for node in nodes:
            if node.kind == "signature":
                *names, written = node.children
                for name in names:
                    signatures[name.value] = written
            elif node.kind in ("function", "pattern-binding"):
                plain.append(node)
            elif node.kind not in IGNORED:
                raise unsupported(node, f"the declaration form {node.kind}", node.kind)
        owners, signed, scoped = {}, {}, {}
        for node in plain:
            for name, place in binders(node, scope):
                if name in owners:
                    raise SourceError(place.position, f"{name} is defined twice")
                owners[name] = node
                if name in signatures and not is_partial(signatures[name]):
                    scheme, own = self.types.signature(signatures[name], scope, scope.variables)
                    scope.values[name] = signed[name] = Value(unique(name), scheme, local=local, group=Group())
                    scoped[name] = own
        for name, written in signatures.items():
            if name not in owners:
                raise SourceError(written.position, f"the signature of {name} lacks a definition")
        # A pattern binding with signatures is checked like one without them.
        open_nodes = [node for node in plain if node.kind != "function" or node.value not in signed]
        for group in dependent(open_nodes, owners, signed):
            result.extend(self.group(group, scope, local, unique, signed, strict, signatures))
        for node in plain:
            if node.kind == "function" and node.value in signed:
                value = signed[node.value]
                result.append((value.name, self.signed(node, value.scheme, scoped[node.value], scope, value.group)))
        return result, strict

    def signed(self, node, scheme, own, scope, group=None):
        """Check a function against its written type."""
        solver, outer = self.solver, self.solver.wanted
        solver.wanted, mark, revealed = [], len(solver.givens), len(self.inference.refined)
        self.inference.enter()
        mapping = {item: self.skolem(item, own) for item in scheme.variables}
        names = solver.assume_context(scheme.context, mapping)
        if group is not None:
            group.parameters = names
        inner = scope.child()
        inner.variables = {**scope.variables, **{name: mapping[item] for name, item in own.items()}}
        core = self.function(node, replace(scheme.type, mapping), inner)
        self.inference.leave()
        self.settle(outer)
        del solver.givens[mark:]
        self.inference.restore(revealed)
        return Abstraction(names, core) if names else core

    def written_type(self, written, scope):
        """A type inside of an expression or a pattern."""
        known = []
        type_ = self.types.settled(self.types.read(written, scope, scope.variables), self.inference.fresh, known, written)
        for klass, types in known:
            self.solver.need(klass, types, written.position)
        return type_

    def skolem(self, item, own):
        name = next((name for name, other in own.items() if other is item), "a")
        return Rigid((self.fresh(name),))

    def settle(self, outer):
        """Finish the constraints of a checked definition. Those about outer types stay wanted."""
        rest = self.solver.reduce(self.solver.wanted)
        deferred = [item for item in rest if any(
            found.level <= self.inference.level for type_ in item.types for found in variables_of(type_))]
        self.solver.default([item for item in rest if item not in deferred])
        self.solver.wanted = outer + deferred

    def function(self, node, type_, scope):
        rows = [(clause.children[0].children, clause.children[1]) for clause in node.children]
        count = len(rows[0][0])
        if count == 0:
            if len(rows) > 1:
                raise SourceError(node.position, f"{node.value} is defined twice")
            core = self.right_side(rows[0][1], type_, scope)
            return Choice(core, Failure(f"{node.position}: Non-exhaustive guards in {node.value}"))
        return self.clauses(rows, count, type_, scope, node)

    def group(self, nodes, scope, local, unique, signed, strict, partial):
        """Infer the types of mutually recursive definitions together. `partial` has signatures with holes."""
        solver, outer, group = self.solver, self.solver.wanted, Group()
        solver.wanted = []
        self.inference.enter()
        values, result, restricted = [], [], False
        for node in nodes:
            for name, _ in binders(node, scope):
                if name not in signed:
                    type_ = self.inference.fresh()
                    if name in partial:
                        variables = defaultdict(self.inference.fresh, scope.variables)
                        self.unify(self.types.read(partial[name], scope, variables), type_, node)
                    value = scope.values[name] = Value(unique(name), None, type_, group, local)
                    values.append(value)
            restricted = restricted or node.kind != "function" or not node.children[0].children[0].children
        for node in nodes:
            if node.kind == "function":
                value = scope.values[node.value]
                result.append((value.name, self.function(node, value.type, scope)))
            else:
                result.extend(self.pattern_definition(node, scope, strict))
        self.inference.leave()
        rest = solver.reduce(solver.wanted)
        level = self.inference.level
        inner = lambda item: [found for type_ in item.types for found in variables_of(type_) if found.level > level]
        solver.wanted = outer
        if restricted:
            # The monomorphism restriction: constrained types stay open for the uses.
            for item in rest:
                for type_ in item.types:
                    self.inference.hold(type_)
            solver.wanted = outer + rest
            rest = []
        else:
            solver.wanted = outer + [item for item in rest if not inner(item)]
            rest = [item for item in rest if inner(item)]
        visible = {found for value in values for found in variables_of(value.type) if found.level > level}
        unclear = [item for item in rest if not any(found in visible for found in inner(item))]
        if unclear:
            solver.default(unclear)
            rest = solver.reduce([item for item in rest if item.solution is None])
        parameters = self.abstract(rest)
        group.parameters = tuple(name for _, name in parameters)
        context = tuple((item.klass, item.types) for item, _ in parameters)
        for value in values:
            chosen = dict.fromkeys(found for found in variables_of(value.type) if found.level > level)
            for _, types in context:
                for type_ in types:
                    chosen.update(dict.fromkeys(found for found in variables_of(type_) if found.level > level))
            value.scheme = Polymorphic(tuple(chosen), context, value.type)
        if group.parameters:
            result = [(name, Abstraction(group.parameters, core)) for name, core in result]
        return result

    def abstract(self, wanted):
        """One dictionary parameter for each different constraint; superclasses come from the others."""
        parameters = []
        by_need = sorted(wanted, key=lambda item: -depth(item.klass))
        for item in by_need:
            if item.solution is not None or self.solver.by_given(item):
                continue
            name = self.fresh("dictionary")
            parameters.append((item, name))
            self.solver.assume(item.klass, item.types, Variable(name))
            item.solution = Variable(name)
        for item, _ in parameters:
            self.forget(item)
        return parameters

    def forget(self, item):
        """Remove what `assume` added for the item."""
        solver = self.solver
        root = item.solution

        def from_root(core):
            core = core.function if isinstance(core, Implied) else core
            while hasattr(core, "dictionary"):
                core = core.dictionary
            return core is root or isinstance(core, Variable) and core.name == root.name
        solver.givens = [given for given in solver.givens if not from_root(given[2])]

    def pattern_definition(self, node, scope, strict):
        """`(a, b) = e`: the variables already have entries in the scope."""
        pattern, body = node.children
        bang = pattern.kind == "bang"
        type_, inner, later = self.inference.fresh(), scope.child(), []
        checked = self.pattern(pattern.children[0] if bang else pattern, type_, inner, later)
        value = Choice(self.right_side(body, type_, scope), Failure(f"{node.position}: Non-exhaustive guards"))
        visible = []
        for name, entry in inner.values.items():
            outside = scope.values[name]
            visible.append((outside.name, entry.name))
            self.unify(entry.scheme.type, outside.type if outside.scheme is None else outside.scheme.type, node)
        if not later and isinstance(checked, Binder) and isinstance(checked.pattern, Wildcard):
            whole, parts = visible[0][0], []
        else:
            whole = self.fresh("whole")
            parts = self.projections(checked, later, Variable(whole), visible, node)
        if bang:
            strict.append(parts[0][0] if parts else whole)
        return [(whole, value), *parts]


def apply(core, arguments):
    """A call; calls of calls become one."""
    if not arguments:
        return core
    if isinstance(core, Apply):
        return Apply(core.function, core.arguments + tuple(arguments))
    return Apply(core, tuple(arguments))


def depth(klass):
    return 1 + max((depth(parent) for parent, _ in klass.supers), default=0)


def binders(node, scope=None):
    """(name, node) for every variable that a binding defines."""
    if node.kind == "function":
        return [(node.value, node)]
    return [(item.value, item) for item in pattern_variables(node.children[0], scope)]


def pattern_variables(node, scope=None):
    """The variables of a pattern. The fields that `..` stands for need the scope."""
    if node.kind == "var":
        return [node]
    found = [node] if node.kind == "as" else []
    if node.kind == "typed":
        return pattern_variables(node.children[0], scope)
    if node.kind == "view" or node.kind == "view-pattern":
        return pattern_variables(node.children[1], scope)
    if node.kind == "field-pun":
        return [Node("var", node.position, node.value)]
    if node.kind == "record" and scope is not None:
        written = {item.value.rsplit(".", 1)[-1] for item in node.children[1:] if item.value}
        for item in node.children:
            if item.kind == "all-fields":
                found.extend(Node("var", item.position, name) for name in scope.value(
                    node.children[0].value, node.children[0]).info.fields if name not in written)
    for item in node.children:
        found.extend(pattern_variables(item, scope))
    return found


def mentioned(node):
    """The names that a declaration uses. A few hidden ones may be among them, which only joins groups."""
    found, pending = set(), [(node, frozenset())]
    while pending:
        item, hidden = pending.pop()
        if item.kind in ("var", "operator", "field-pun", "con") and item.value not in hidden:
            found.add(item.value)
            if item.kind in ("con", "operator"):
                found.update((MATCHER + item.value, BUILDER + item.value))
        if item.kind in ("clause", "alternative", "lambda"):
            own = [name.value for pattern in item.children[0].children for name in pattern_variables(pattern)]
            side = item.children[-1]
            if side.kind == "right-side" and side.children[-1].kind == "where":
                own += [name for part in side.children[-1].children if part.kind in ("function", "pattern-binding")
                        for name, _ in binders(part)]
            hidden = hidden | frozenset(own)
        elif item.kind == "let":
            hidden = hidden | frozenset(name for part in item.children[0].children
                                        if part.kind in ("function", "pattern-binding") for name, _ in binders(part))
        elif item.kind == "signature":
            continue
        pending.extend((child, hidden) for child in item.children)
    return found


def is_partial(written):
    """Whether a signature has holes, as in `f :: Int -> _`."""
    return written.kind == "wildcard" or any(map(is_partial, written.children))


def dependent(nodes, owners, signed):
    """The nodes in groups that use each other, every group after those it uses."""
    place = {id(node): index for index, node in enumerate(nodes)}
    edges = []
    for node in nodes:
        uses = [owners[name] for name in sorted(mentioned(node)) if name in owners and name not in signed]
        edges.append([place[id(use)] for use in uses if id(use) in place])
    return [[nodes[index] for index in group] for group, _ in components(edges)]
