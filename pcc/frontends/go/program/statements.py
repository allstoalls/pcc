"""The bodies of functions: from the statements of the parser to statements whose expressions have types.

A statement is a tuple. Its first part says what it does; `codegen` has a method for each.
"""
from __future__ import annotations

from . import objects
from . import syntax as s
from . import types as t
from .checker import E, Checker, addressable
from .objects import Local, Scope
from .tokens import Unsupported


class Target:
    """A statement that `break` or `continue` can name."""
    __slots__ = ("label", "loop", "function", "broken", "continued", "places")

    def __init__(self, label, loop, function):
        self.label, self.loop, self.function = label, loop, function
        self.broken = self.continued = False
        self.places = None


class Label:
    __slots__ = ("name", "function", "place", "used")

    def __init__(self, name, function):
        self.name, self.function, self.place, self.used = name, function, None, False


class Function:
    """A function, or a literal in one. `body` is a list of statements."""

    def __init__(self, checker, type, node, pos, receiver=None):
        """`receiver` is (name, type) of a method."""
        self.outer = checker.function
        self.root = self if self.outer is None else self.outer.root
        self.type, self.pos = type, pos
        self.checker = checker.copy()
        self.checker.function, self.checker.scope = self, Scope(checker.scope)
        self.captures, self.uses = {}, {}
        self.locals, self.targets, self.labels = [], [], {}
        self.defers = self.recovers = False
        self.literals, self.name, self.index = [], None, 0
        self.range_body = None  # The statement whose body this function is, for a loop over a function.
        if self.outer is not None:
            outer = self.outer
            while outer.range_body is not None and outer.outer is not None:
                outer = outer.outer
            outer.literals.append(self)
            self.index = len(outer.literals)
        self.parameters, self.results = [], []
        if receiver is not None:
            self.parameters.append(self.declare(receiver[0], receiver[1], pos))
        types = list(type.parameters)
        for (name, _, at), one in zip(node.parameters, types):
            self.parameters.append(self.declare(name or "_", one, at))
        for (name, _, at), one in zip(node.results, type.results):
            self.results.append(self.declare(name or "_", one, at))
        self.named_results = bool(node.results) and node.results[0][0] is not None
        self.body = None

    @property
    def frame(self):
        """The function that a `return` leaves, and whose end runs the deferred calls."""
        found = self
        while found.range_body is not None:
            found = found.outer
        return found

    def declare(self, name, type, pos, scope=None):
        found = Local(name, type, self, pos)
        self.locals.append(found)
        if name != "_":
            (scope or self.checker.scope).names[name] = found
        return found

    def read(self, block):
        self._labels(block.statements)
        self.body = Statements(self).block(block.statements, own=False)

    def _labels(self, nodes):
        for node in nodes:
            while isinstance(node, s.Labeled):
                if node.label in self.labels:
                    self.checker.error("label %s already defined" % node.label, node)
                self.labels[node.label] = Label(node.label, self)
                node = node.statement
            for name in ("statements", "body"):
                inner = getattr(node, name, None)
                if inner.__class__ is list:
                    self._labels(inner)
                elif isinstance(inner, s.Block):
                    self._labels(inner.statements)
            if isinstance(node, s.If):
                self._labels(node.then.statements)
                if node.otherwise is not None:
                    self._labels([node.otherwise])
            for clause in getattr(node, "clauses", None) or ():
                self._labels(clause.body)


class Statements:
    def __init__(self, function):
        self.function, self.checker = function, function.checker

    def block(self, nodes, own=True):
        checker = self.checker
        before = checker.scope
        if own:
            checker.scope = Scope(before)
        found = []
        for node in nodes:
            self.statement(node, found)
        checker.scope = before
        return found

    def statement(self, node, out, label=None):
        _STATEMENTS[node.__class__](self, node, out, label) if node.__class__ in _WITH_LABEL else (
            _STATEMENTS[node.__class__](self, node, out))

    # Simple statements

    def empty(self, node, out):
        pass

    def block_statement(self, node, out):
        out.append(("block", self.block(node.statements)))

    def expression(self, node, out):
        found = self.checker.expression(node.x)
        if found.op not in ("call", "receive", "builtin"):
            if not (found.op == "const" and isinstance(node.x, s.Call)):
                self.checker.error("expression is not used", node)
        out.append(("do", found))

    def send(self, node, out):
        checker = self.checker
        channel = checker.value(checker.expression(node.channel))
        under = channel.type.underlying
        if not isinstance(under, t.Chan) or under.direction == "receive":
            checker.error("invalid operation: cannot send to " + t.describe(channel.type), node)
        out.append(("send", channel, checker.assign(checker.expression(node.value), under.element)))

    def target(self, node):
        """Where an assignment goes, or None for the blank identifier."""
        inner = node
        while isinstance(inner, s.Paren):
            inner = inner.x
        if isinstance(inner, s.Ident) and inner.name == "_":
            return None
        found = self.checker.expression(inner)
        if found.op == "map index":
            return found
        if not addressable(found):
            self.checker.error("cannot assign to this expression (neither addressable nor a map index expression)", node)
        self.written(found)
        return found

    @staticmethod
    def written(x):
        while x.op in ("field", "index") and not isinstance(x.x.type.underlying, (t.SliceType, t.Pointer)):
            x = x.x
        if x.op == "local":
            x.x.writes += 1

    def assignment(self, node, out):
        checker, operator = self.checker, node.operator
        if operator == ":=":
            return self.definition(node, out)
        if operator != "=":
            return self.operation(node, node.left[0], operator[:-1], checker.expression(node.right[0]), out)
        given = checker.values(node.right, len(node.left))
        targets = [self.target(one) for one in node.left]
        if isinstance(given, E):
            out.append(("assign parts", targets, given, self.parts(given, targets, node)))
            return None
        if len(given) != len(targets):
            checker.error("assignment mismatch: %d variables but %d values" % (len(targets), len(given)), node)
        values = [checker.value(one) if target is None else checker.assign(one, target.type, node)
                  for one, target in zip(given, targets)]
        out.append(("assign", targets, values))
        return None

    def parts(self, given, targets, node):
        """The parts of a value for each target, as the target takes them."""
        elements = given.type.elements
        if len(elements) != len(targets):
            self.checker.error("assignment mismatch: %d variables but %d values" % (len(targets), len(elements)), node)
        found = []
        for index, (one, target) in enumerate(zip(elements, targets)):
            part = E("part", one, node.pos, index)
            found.append(None if target is None else self.checker.assign(part, target.type, node))
        return found

    def operation(self, node, left, operator, right, out):
        target = self.target(left)
        if target is None:
            self.checker.error("cannot use _ as value", node)
        # The value of the target is known by then; the operation reads it where the address is.
        found = self.checker.combine(operator, E("old", target.type, node.pos), right, node)
        out.append(("operate", target, self.checker.assign(found, target.type, node)))

    def increment(self, node, out):
        one = E("const", t.UNTYPED_INT, node.pos, 1)
        self.operation(node, node.x, node.operator[0], one, out)

    def definition(self, node, out):
        checker, function = self.checker, self.function
        names = node.left
        for name in names:
            if not isinstance(name, s.Ident):
                checker.error("non-name on left side of :=", name)
        given = checker.values(node.right, len(names))
        types = given.type.elements if isinstance(given, E) else [one.type for one in given]
        if len(types) != len(names):
            checker.error("assignment mismatch: %d variables but %d values" % (len(names), len(types)), node)
        if not isinstance(given, E):
            given = [checker.value(one) if one.type is None or one.type.untyped and not self._old(name) else one
                     for name, one in zip(names, given)]
            types = [one.type for one in given]
        targets, fresh = [], []
        for name, type in zip(names, types):
            if name.name == "_":
                targets.append(None)
                continue
            old = self._old(name)
            if old is not None:
                target = E("local", old.type, name.pos, old)
                checker.capture(old)
                old.writes += 1
                targets.append(target)
                continue
            variable = Local(name.name, t.default(type), function, name.pos)
            function.locals.append(variable)
            fresh.append((name.name, variable))
            targets.append(variable)
        if not fresh:
            checker.error("no new variables on left side of :=", node)
        if isinstance(given, E):
            plain = [None if one is None else one if isinstance(one, E) else E("local", one.type, node.pos, one)
                     for one in targets]
            out.append(("assign parts", targets, given, self.parts(given, plain, node)))
        elif len(given) == 1:
            out.append(("define", targets[0], given[0]))
        else:
            values = [one if target is None or isinstance(target, Local) else checker.assign(one, target.type, node)
                      for target, one in zip(targets, given)]
            values = [checker.value(one) if one.type.untyped else one for one in values]
            out.append(("assign", targets, values))
        for name, variable in fresh:
            checker.scope.names[name] = variable

    def _old(self, name):
        found = self.checker.scope.names.get(name.name)
        if found is None and self.checker.scope is self.function.checker.scope and self.function.outer is None:
            return None
        return found if isinstance(found, Local) else None

    def go(self, node, out):
        out.append(("go", self.started(node)))

    def defer(self, node, out):
        function = self.function
        function.frame.defers = True
        if function.frame is not function:
            inner = function
            while inner is not function.frame:
                inner.captures[function.frame] = True
                inner = inner.outer
        out.append(("defer", self.started(node)))

    def started(self, node):
        found = self.checker.expression(node.call)
        if found.op not in ("call", "builtin", "receive"):
            self.checker.error("expression in go or defer must be function call", node)
        return found

    def give(self, node, out):
        """`return`"""
        checker, frame = self.checker, self.function.frame
        types = [one.type for one in frame.results]
        if not node.results:
            if types and not frame.named_results:
                checker.error("not enough return values", node)
            if types:
                for one in frame.results:
                    checker.capture(one)
            out.append(("return", None))
            return
        given = checker.values(node.results, len(types))
        if self.function is not frame:
            for one in frame.results:
                checker.capture(one)
                one.writes += 1
        if isinstance(given, E):
            targets = [E("local", one.type, node.pos, one) for one in frame.results]
            out.append(("return parts", given, self.parts(given, targets, node)))
            return
        if len(given) != len(types):
            checker.error("%s return values: have %d, want %d" % (
                "too many" if len(given) > len(types) else "not enough", len(given), len(types)), node)
        out.append(("return", [checker.assign(one, type, node) for one, type in zip(given, types)]))

    # Jumps

    def branch(self, node, out):
        word, checker = node.word, self.checker
        if word == "fallthrough":
            out.append(("fallthrough",))
            return
        if word == "goto":
            label = self.function.labels.get(node.label)
            if label is None:
                outer = self.function
                while outer.range_body is not None and label is None:
                    outer = outer.outer
                    label = outer.labels.get(node.label)
                if label is not None:
                    raise Unsupported("goto out of a loop over a function", checker.file, node.pos)
                checker.error("label %s not defined" % node.label, node)
            label.used = True
            out.append(("goto", label))
            return
        function = self.function
        while True:
            for target in reversed(function.targets):
                if (node.label is None or target.label == node.label) and (word == "break" or target.loop):
                    if word == "break":
                        target.broken = True
                    else:
                        target.continued = True
                    out.append((word, target))
                    return
            if function.range_body is None:
                checker.error("%s is not in a loop%s" % (word, "" if word == "continue" else ", switch, or select"),
                              node)
            function = function.outer

    def labeled(self, node, out):
        label = self.function.labels[node.label]
        out.append(("label", label))
        inner = node.statement
        if inner.__class__ in _WITH_LABEL:
            self.statement(inner, out, node.label)
        else:
            self.statement(inner, out)

    # Control

    def condition(self, node):
        found = self.checker.expression(node)
        if found.type is None or not t.is_boolean(found.type):
            self.checker.error("non-boolean condition", node)
        return self.checker.value(found)

    def if_statement(self, node, out):
        checker = self.checker
        before = checker.scope
        checker.scope = Scope(before)
        inner = []
        if node.init is not None:
            self.statement(node.init, inner)
        condition = self.condition(node.condition)
        then = self.block(node.then.statements)
        otherwise = []
        if node.otherwise is not None:
            self.statement(node.otherwise, otherwise)
        checker.scope = before
        inner.append(("if", condition, then, otherwise))
        out.append(("block", inner))

    def enter(self, label, loop):
        target = Target(label, loop, self.function)
        self.function.targets.append(target)
        return target

    def for_statement(self, node, out, label):
        checker = self.checker
        before = checker.scope
        checker.scope = Scope(before)
        inner = []
        if node.init is not None:
            self.statement(node.init, inner)
        variables = [one for one in checker.scope.names.values() if isinstance(one, Local)]
        condition = None if node.condition is None else self.condition(node.condition)
        target = self.enter(label, True)
        body = self.block(node.body.statements)
        self.function.targets.pop()
        post = []
        if node.post is not None:
            self.statement(node.post, post)
        checker.scope = before
        fresh = variables if self.checker.package.version >= (1, 22) else []
        inner.append(("for", condition, post, body, target, fresh))
        out.append(("block", inner))

    def range_statement(self, node, out, label):
        checker = self.checker
        x = checker.expression(node.x)
        if x.type is not None and x.type.untyped and x.op == "const" and not isinstance(x.x, bytes):
            first = None
            if node.key is not None and not node.define and not _blank(node.key):
                first = checker.expression(node.key).type
            x = checker.assign(x, first or t.DEFAULTS[t.UNTYPED_INT])
        x = checker.value(x)
        under = x.type.underlying
        if isinstance(under, t.Function):
            return self.range_function(node, x, under, out, label)
        if isinstance(under, t.Pointer) and isinstance(under.element.underlying, t.Array):
            kind, types = "array", (t.INT, under.element.underlying.element)
        elif isinstance(under, t.Array):
            kind, types = "array", (t.INT, under.element)
        elif isinstance(under, t.SliceType):
            kind, types = "slice", (t.INT, under.element)
        elif under is t.STRING:
            kind, types = "string", (t.INT, t.INT32)
        elif isinstance(under, t.Map):
            kind, types = "map", (under.key, under.element)
        elif isinstance(under, t.Chan):
            kind, types = "chan", (under.element,)
        elif t.is_integer(x.type):
            kind, types = "int", (x.type,)
        else:
            checker.error("cannot range over value of type " + t.describe(x.type), node)
        before = checker.scope
        checker.scope = Scope(before)
        targets, per_iteration = [], checker.package.version >= (1, 22)
        for one, type in zip((node.key, node.value), types):
            if one is None or _blank(one):
                targets.append(None)
            elif node.define:
                targets.append(self.function.declare(one.name, type, one.pos))
                targets[-1].loop = not per_iteration
            else:
                target = self.target(one)
                targets.append((target, checker.assign(E("part", type, one.pos, 0), target.type, node)))
        if len(types) == 1 and node.value is not None:
            checker.error("range over %s permits only one iteration variable" % t.describe(x.type), node)
        target = self.enter(label, True)
        body = self.block(node.body.statements)
        self.function.targets.pop()
        checker.scope = before
        targets += [None] * (2 - len(targets))
        for one in targets:
            if isinstance(one, Local) and not per_iteration:
                one.writes += 1
        out.append(("range", kind, x, targets, types, body, target))

    def range_function(self, node, x, under, out, label):
        """A loop over a function: its body becomes the function that the iterator calls."""
        checker, outer = self.checker, self.function
        if len(under.parameters) != 1 or under.results:
            checker.error("cannot range over value of type " + t.describe(x.type), node)
        given = under.parameters[0].underlying
        names = [one for one in (node.key, node.value) if one is not None]
        if not isinstance(given, t.Function) or len(names) > len(given.parameters):
            checker.error("range over %s permits fewer iteration variables" % t.describe(x.type), node)
        written = s.FuncType(node.pos, tuple(("_", None, node.pos) for _ in given.parameters), ((None, None, node.pos),))
        body = Function(checker, given, written, node.pos)
        target = Target(label, True, outer)
        body.range_body = target
        body.targets.append(target)
        inner = Statements(body)
        statements = []
        for index, one in enumerate(names):
            if _blank(one):
                continue
            value = E("local", given.parameters[index], one.pos, body.parameters[index])
            if node.define:
                body.checker.scope.names[one.name] = body.parameters[index]
                body.parameters[index].name = one.name
            else:
                place = inner.target(one)
                statements.append(("assign", [place], [body.checker.assign(value, place.type, node)]))
        body._labels(node.body.statements)
        statements += inner.block(node.body.statements)
        body.body = statements
        outer.root.uses.update(body.uses) if body.root is body else None
        out.append(("range function", x, E("literal", given, node.pos, body), target))

    def switch_statement(self, node, out, label):
        checker = self.checker
        before = checker.scope
        checker.scope = Scope(before)
        inner, tag = [], None
        if node.init is not None:
            self.statement(node.init, inner)
        if node.tag is not None:
            found = checker.value(checker.expression(node.tag))
            tag = Local("switch", found.type, self.function, node.pos)
            self.function.locals.append(tag)
            inner.append(("define", tag, found))
        target = self.enter(label, False)
        clauses = []
        for clause in node.clauses:
            tests = None
            if clause.items is not None:
                tests = []
                for item in clause.items:
                    if tag is None:
                        tests.append(self.condition(item))
                    else:
                        value = E("local", tag.type, item.pos, tag)
                        tests.append(checker.value(checker.combine("==", value, checker.expression(item), item)))
            clauses.append((tests, self.block(clause.body)))
        self.function.targets.pop()
        checker.scope = before
        inner.append(("switch", tag, clauses, target))
        out.append(("block", inner))

    def type_switch(self, node, out, label):
        checker = self.checker
        before = checker.scope
        checker.scope = Scope(before)
        inner = []
        if node.init is not None:
            self.statement(node.init, inner)
        x = checker.value(checker.expression(node.x))
        if not isinstance(x.type.underlying, t.Interface):
            checker.error("value of type %s is not an interface" % t.describe(x.type), node)
        target = self.enter(label, False)
        clauses = []
        for clause in node.clauses:
            types = None
            if clause.items is not None:
                types = []
                for item in clause.items:
                    if isinstance(item, s.Ident) and item.name == "nil" and checker.find("nil", item) is objects_nil():
                        types.append(None)
                        continue
                    type = checker.type(item)
                    checker.possible(x, type, item)
                    types.append(type)
            scope = checker.scope
            checker.scope = Scope(scope)
            variable = None
            if node.name is not None and node.name.name != "_":
                type = types[0] if types is not None and len(types) == 1 and types[0] is not None else x.type
                variable = self.function.declare(node.name.name, type, node.name.pos)
            clauses.append((types, variable, self.block(clause.body)))
            checker.scope = scope
        self.function.targets.pop()
        checker.scope = before
        inner.append(("type switch", x, clauses, target))
        out.append(("block", inner))

    def select_statement(self, node, out, label):
        checker = self.checker
        target = self.enter(label, False)
        clauses = []
        for clause in node.clauses:
            before = checker.scope
            checker.scope = Scope(before)
            step, first = clause.communication, []
            if step is None:
                case = ("default",)
            elif isinstance(step, s.Send):
                found = []
                self.send(step, found)
                case = found[0]
            else:
                x, names, define = step, (), False
                if isinstance(step, s.ExprStmt):
                    x = step.x
                elif isinstance(step, s.Assign) and len(step.right) == 1 and step.operator in ("=", ":="):
                    x, names, define = step.right[0], step.left, step.operator == ":="
                while isinstance(x, s.Paren):
                    x = x.x
                if not isinstance(x, s.Unary) or x.operator != "<-":
                    checker.error("select case must be receive, send or assign recv", clause)
                found = checker.expression(x)
                types = (found.type, t.BOOL if define else t.UNTYPED_BOOL)
                targets = []
                for one, type in zip(names, types):
                    if _blank(one):
                        targets.append(None)
                    elif define:
                        targets.append(self.function.declare(one.name, type, one.pos))
                    else:
                        place = self.target(one)
                        part = E("part", type, one.pos, len(targets))
                        targets.append((place, checker.assign(part, place.type, clause)))
                case = ("receive", found.x, found.type, targets + [None] * (2 - len(targets)))
            body = first + self.block(clause.body)
            clauses.append((case, body))
            checker.scope = before
        self.function.targets.pop()
        out.append(("select", clauses, target))

    # Declarations

    def declarations(self, node, out):
        for one in node.declarations:
            if isinstance(one, s.VarDecl):
                self.variables(one, out)
            elif isinstance(one, s.ConstDecl):
                self.constants(one)
            else:
                self.local_type(one)

    def constants(self, node):
        found = []
        for index, name in enumerate(node.names):
            checker = self.checker.copy()
            found.append((name.name, objects.Constant(name.name, self.checker.package, self.checker.file, node, index,
                                                      checker)))
        for name, one in found:
            one.resolve()
        for name, one in found:
            if name != "_":
                self.checker.scope.names[name] = one

    def local_type(self, node):
        checker, function = self.checker, self.function
        root = function.root
        identity = "%s.%s·%d" % (root.name, node.name, node.pos)
        found = objects.local_type(checker.package, node.name, identity, checker.file, node)
        if node.name != "_":
            checker.scope.names[node.name] = found
        found._checker = checker.copy()
        if not node.parameters:
            type = found.type()
            if not node.alias:
                type.underlying

    def variables(self, node, out):
        checker, function = self.checker, self.function
        type = None if node.type is None else checker.type(node.type)
        if not node.values:
            for name in node.names:
                out.append(("define", function.declare(name.name, type, name.pos), None))
            return
        given = checker.values(node.values, len(node.names))
        if isinstance(given, E):
            elements = given.type.elements
            if len(elements) != len(node.names):
                checker.error("assignment mismatch: %d variables but %d values" % (len(node.names), len(elements)), node)
            variables = [Local(name.name, type or t.default(one), function, name.pos)
                         for name, one in zip(node.names, elements)]
            places = [E("local", one.type, node.pos, one) for one in variables]
            out.append(("assign parts", variables, given, self.parts(given, places, node)))
        else:
            if len(given) != len(node.names):
                checker.error("assignment mismatch: %d variables but %d values" % (len(node.names), len(given)), node)
            values = [checker.value(one) if type is None else checker.assign(one, type, node) for one in given]
            variables = [Local(name.name, one.type, function, name.pos) for name, one in zip(node.names, values)]
            if len(values) == 1:
                out.append(("define", variables[0], values[0]))
            else:
                out.append(("assign", list(variables), values))
        for one in variables:
            function.locals.append(one)
            if one.name != "_":
                checker.scope.names[one.name] = one


def objects_nil():
    from .universe import SCOPE
    return SCOPE["nil"]


def _blank(node):
    return isinstance(node, s.Ident) and node.name == "_"


_STATEMENTS = {
    s.Empty: Statements.empty, s.Block: Statements.block_statement, s.ExprStmt: Statements.expression,
    s.Send: Statements.send, s.Assign: Statements.assignment, s.IncDec: Statements.increment, s.Go: Statements.go,
    s.Defer: Statements.defer, s.Return: Statements.give, s.Branch: Statements.branch, s.Labeled: Statements.labeled,
    s.If: Statements.if_statement, s.For: Statements.for_statement, s.Range: Statements.range_statement,
    s.Switch: Statements.switch_statement, s.TypeSwitch: Statements.type_switch, s.Select: Statements.select_statement,
    s.DeclStmt: Statements.declarations,
}
_WITH_LABEL = frozenset((s.For, s.Range, s.Switch, s.TypeSwitch, s.Select))


def function_body(instance):
    """The checked body of a function or a method, or None for one that is written elsewhere."""
    from .parser import parse_body

    function = instance.function
    node = function.node
    if node.body is None:
        return None
    checker = instance.checker()
    receiver = None if function.base is None else (node.receiver[0] or "_", instance.receiver)
    found = Function(checker, instance.type, node.type, node.pos, receiver)
    found.name = instance.symbol()
    found.read(parse_body(function.file, node.body))
    return found


def initializer(package, file, node, variables):
    """The function that gives package variables the values of their declaration."""
    found = Function(Checker(package, file), t.function((), ()), s.FuncType(node.pos, (), ()), node.pos)
    found.name = package.symbol + ".init.%d_%d" % (file.index, node.pos)
    checker = found.checker
    out = []
    if len(node.values) == 1 and len(variables) > 1:
        given = checker.values(node.values, len(variables))
        places = [None if one.name == "_" else E("global", one.type, node.pos, one) for one in variables]
        out.append(("assign parts", places, given, Statements(found).parts(given, places, node)))
        found.body = out
        return [found]
    functions = []
    for index, one in enumerate(variables):
        found = Function(Checker(package, file), t.function((), ()), s.FuncType(node.pos, (), ()), node.pos)
        found.name = package.symbol + ".init.%d_%d" % (file.index, node.names[index].pos)
        checker = found.checker
        value = checker.expression(node.values[index])
        value = checker.assign(value, one.type, node)
        place = None if one.name == "_" else E("global", one.type, node.pos, one)
        found.body = [("assign", [place], [value])]
        functions.append(found)
    return functions
