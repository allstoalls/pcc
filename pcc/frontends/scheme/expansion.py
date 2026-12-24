"""Expand Scheme data and lower them to functional terms.

Expansion finds out which variables are assigned or used too early, and only
then can a term be built. So each form becomes a `Code` that builds its term
when the whole program has been expanded.
"""
from pcc.frontends.source_tree import Node, SourceError
from pcc.ir.functional import (
    Call, Capture, Field, Float, Global, If, Int, Lambda, Let, LetRec, Make, Primitive, Raise, Special, Spread,
    Text, Try, Var,
)
from pcc.ir.functional.primitives import CONDITIONS, OPERATIONS

from .numbers import Number
from .records import record_definitions
from .syntax import Alias, Rules, Scope, bare, base_name, is_symbol, plain

# Kinds of special constants and tags of objects. The library uses the same numbers.
FALSE, TRUE, EMPTY, VOID, EOF, UNBOUND = (Special(kind) for kind in range(6))
CHARACTER, SYMBOL = 6, 7
PAIR, CELL, VALUES, RECORD, BOX = range(5)


def unsupported(node, what, code):
    return SourceError(node.position, f"{what} is not supported yet", code="scheme.unsupported." + code)


class Variable:
    """A variable of the program. `assigned` and `early` decide whether it needs a cell."""

    def __init__(self, name, serial, is_global=False):
        self.name, self.is_global = name, is_global
        self.key = f"{name}/{serial}"
        self.assigned = self.early = False
        self.defined = True
        self.function = None  # (parameter count, whether the last takes a list) of a known function.
        self.inline = None

    @property
    def cell(self):
        return self.assigned or self.early

    def place(self):
        return Global(self.key) if self.is_global else Var(self.key)


class Code:
    """`build()` gives the term, and `test()` an integer term that is zero for #f."""

    def __init__(self, build, test=None, function=False, node=None):
        self.build, self.function, self.node = build, function, node
        self.has_test = test is not None
        self.test = test or (lambda: Primitive("equal", (Primitive("same_word", (build(), FALSE)), Int(0))))


def truth(test):
    """The code of a predicate."""
    return Code(lambda: If(test(), TRUE, FALSE), test)


def branch(test, yes, no):
    """`yes` and `no` are terms."""
    if test.has_test:
        return If(test.test(), yes, no)
    return If(Primitive("same_word", (test.build(), FALSE)), no, yes)


class Expander:
    def __init__(self, scope):
        self.scope = scope
        self.serial = 0
        self.symbols = {}
        self.used = set()  # Variables mentioned since the last call of `collecting`.
        self.internal = False  # Whether `%name` operations are allowed.
        self.definitions = []  # (Variable or None, Code)
        self.base = scope   # Where the names of the library are.
        self.locked = {}    # Names of the library, once a program is expanded.

    # Names ---------------------------------------------------------------

    def fresh(self, name, is_global=False):
        self.serial += 1
        return Variable(base_name(name), self.serial, is_global)

    def temporary(self, name="value"):
        return self.fresh(name).key

    def symbol(self, name):
        return Special(SYMBOL, self.symbols.setdefault(name, len(self.symbols)))

    def collecting(self, work):
        """(result, the variables that the work mentioned)."""
        outer, self.used = self.used, set()
        result = work()
        found = self.used
        self.used = outer | found
        return result, found

    def bind(self, node, scope):
        """A new variable for the identifier `node` in `scope`."""
        if not is_symbol(node):
            raise SourceError(node.position, "an identifier was expected")
        if node.value in scope.names:
            raise SourceError(node.position, f"{base_name(node.value)} is bound twice")
        scope.names[node.value] = variable = self.fresh(node.value)
        return variable

    # Expressions ---------------------------------------------------------

    def expand(self, node, scope):
        if node.kind == "symbol":
            return self.reference(node, scope)
        if node.kind == "list" and node.children:
            head = node.children[0]
            if is_symbol(head):
                binding = scope.find(head.value)
                if isinstance(binding, Rules):
                    return self.expand(binding.expand(node, scope), scope)
                if isinstance(binding, str):
                    return getattr(self, binding)(node, scope)
                if binding is None and (self.internal or isinstance(head.value, Alias)):
                    if base_name(head.value)[:1] == "%":
                        return self.operation(node, scope)
            return self.call(node, scope)
        if node.kind == "named-lambda":
            return self.function(node.children[0], node.children[1:], scope, node.value, node)
        if node.kind in ("list", "dotted"):
            raise SourceError(node.position, "invalid syntax " + ("()" if node.kind == "list" else "in a call"))
        return self.constant(node)

    def many(self, nodes, scope):
        return [self.expand(node, scope) for node in nodes]

    def arguments(self, node, low, high=None):
        """The operands of a form with between `low` and `high` of them."""
        found = node.children[1:]
        if len(found) < low or (high is not None and len(found) > high):
            raise SourceError(node.position, f"invalid syntax: {base_name(node.children[0].value)}")
        return found

    def variable(self, node, scope, assigning=False):
        binding = scope.find(node.value)
        if binding is None:
            # A global that a later form may define.
            name = base_name(node.value)
            binding = self.scope.names[name] = self.fresh(name, True)
            binding.defined, binding.early = False, True
        elif binding is self.locked.get(base_name(node.value)) and assigning:
            raise SourceError(node.position, f"attempt to assign immutable variable {base_name(node.value)}")
        if not isinstance(binding, Variable):
            raise SourceError(node.position, f"invalid use of the keyword {base_name(node.value)}")
        self.used.add(binding)
        return binding

    def reference(self, node, scope):
        variable = self.variable(node, scope)
        if not variable.defined:
            variable.early = True
        return Code(lambda: self.value_of(variable))

    def value_of(self, variable):
        if not variable.cell:
            return variable.place()
        value = Field(variable.place(), 0)
        if not variable.early:
            return value
        name = self.temporary(variable.name)
        fail = Call(self.library("unbound-variable"), (self.symbol(variable.name),))
        return Let(name, value, If(Primitive("same_word", (Var(name), UNBOUND)), fail, Var(name)))

    def library(self, name):
        return self.base.find(name).place()

    def constant(self, node):
        term = self.datum(node, node)
        if isinstance(term, (Int, Special)):
            return Code(lambda: term, lambda: Int(int(term is not FALSE)))
        # A constant is one object, however often it is evaluated.
        variable = self.fresh("constant", True)
        self.definitions.append((variable, Code(lambda: term)))
        return Code(variable.place)

    def datum(self, node, whole):
        kind = node.kind
        if kind == "number":
            return self.number(node)
        if kind == "boolean":
            return TRUE if node.value else FALSE
        if kind == "string":
            return Text(self.encoded(node.value, node))
        if kind == "char":
            return Special(CHARACTER, ord(node.value))
        if kind == "symbol":
            return self.symbol(base_name(node.value))
        if kind in ("list", "dotted"):
            *items, result = [self.datum(child, whole) for child in node.children] + (
                [EMPTY] if kind == "list" else [])
            bindings = []
            for index, item in enumerate(reversed(items), 1):
                result = Make(PAIR, (item, result))
                if index % 50 == 0:
                    # Later passes walk a chain of bindings without recursion.
                    bindings.append((self.temporary("part"), result))
                    result = Var(bindings[-1][0])
            for name, value in reversed(bindings):
                result = Let(name, value, result)
            return result
        if kind == "vector" and node.value is None:
            return self.vector([self.datum(child, whole) for child in node.children])
        if kind == "box":
            return Make(BOX, (self.datum(node.children[0], whole),))
        if kind == "constant" and node.value == "eof":
            return EOF
        raise unsupported(node, f"a constant {kind}", kind)

    @staticmethod
    def encoded(text, node):
        try:
            return text.encode("latin-1")
        except UnicodeEncodeError:
            raise unsupported(node, "a string with a character beyond U+00FF", "wide-string") from None

    def vector(self, terms):
        name = self.temporary("vector")
        result = Var(name)
        for index in range(len(terms) - 1, -1, -1):
            result = Let("_", Primitive("assign_field", (Var(name), Int(index), terms[index])), result)
        return Let(name, Primitive("new_array", (Int(len(terms)), Int(0))), result)

    def number(self, node):
        value = node.value
        if isinstance(value, Number):
            raise unsupported(node, "this kind of number", "number")
        if isinstance(value, float):
            return Float(value)
        if isinstance(value, int) and -(1 << 62) <= value < 1 << 62:
            return Int(value)
        raise unsupported(node, "an exact number that is no 63-bit integer", "number")

    def call(self, node, scope):
        function, *arguments = node.children
        if function.kind == "list" and function.children and is_symbol(function.children[0]) and (
                scope.find(function.children[0].value) == "do_lambda"):
            # ((lambda (x) ...) a) is a `let`.
            formals = function.children[1] if len(function.children) > 2 else None
            if formals is not None and formals.kind == "list" and len(formals.children) == len(arguments):
                return self.bound(formals.children, arguments, function.children[2:], scope, node)
        codes = self.many(arguments, scope)
        if is_symbol(function):
            variable = self.variable(function, scope)
            if variable.inline is not None and not variable.assigned:
                code = variable.inline(self, codes)
                if code is not None:
                    return code
        target = self.expand(function, scope)
        return Code(lambda: Call(target.build(), tuple(code.build() for code in codes)))

    def operation(self, node, scope):
        """`(%name a ...)` in the library is an operation of the functional layer."""
        name, operands = base_name(node.children[0].value)[1:], node.children[1:]
        if name == "field":
            index, value = operands
            value = self.expand(value, scope)
            return Code(lambda: Field(value.build(), index.value))
        if name == "make":
            tag, *codes = operands
            codes = self.many(codes, scope)
            return Code(lambda: Make(tag.value, tuple(code.build() for code in codes)))
        codes = self.many(operands, scope)
        if name == "has-tag":
            return truth(lambda: Primitive("has_tag", (codes[0].build(), Int(operands[1].value))))
        if name == "special":
            return Code(lambda: Special(operands[0].value))
        if name == "apply":
            return Code(lambda: Spread(codes[0].build(), codes[1].build()))
        if name == "raise":
            return Code(lambda: Raise(codes[0].build()))
        if name == "try":
            # (%try thunk handler): the handler gets the raised value.
            error = self.temporary("error")
            return Code(lambda: Try(Call(codes[0].build(), ()), error, Call(codes[1].build(), (Var(error),))))
        if name == "capture":
            # (%capture function) calls the function with the continuation.
            following = self.temporary("continuation")
            return Code(lambda: Capture(following, Call(codes[0].build(), (Var(following),))))
        name = name.replace("-", "_")
        if name not in CONDITIONS and name not in OPERATIONS:
            raise SourceError(node.position, "unknown operation %" + name)
        term = lambda: Primitive(name, tuple(code.build() for code in codes))
        return truth(term) if name in CONDITIONS else Code(term)

    # Core forms ----------------------------------------------------------

    def do_quote(self, node, scope):
        return self.constant(plain(self.arguments(node, 1, 1)[0]))

    def do_if(self, node, scope):
        test, yes, *no = self.many(self.arguments(node, 2, 3), scope)
        no = no[0] if no else Code(lambda: VOID)
        test_of = None
        if yes.has_test and no.has_test:
            test_of = lambda: branch(test, yes.test(), no.test())
        return Code(lambda: branch(test, yes.build(), no.build()), test_of)

    def do_set(self, node, scope):
        target, value = self.arguments(node, 2, 2)
        if not is_symbol(target):
            raise SourceError(target.position, "invalid syntax: set!")
        variable, value = self.variable(target, scope, True), self.expand(value, scope)
        variable.assigned = True

        def build():
            store = Primitive("assign_field", (variable.place(), Int(0), value.build()))
            if not variable.early:
                return Let("_", store, VOID)
            return Let("_", self.value_of(variable), Let("_", store, VOID))
        return Code(build)

    def do_begin(self, node, scope):
        codes = self.many(self.arguments(node, 1), scope)
        return self.sequence(codes)

    def do_and(self, node, scope):
        codes = self.many(self.arguments(node, 0), scope)
        if not codes:
            return Code(lambda: TRUE, lambda: Int(1))
        result = codes[-1]
        for code in reversed(codes[:-1]):
            result = Code(lambda code=code, rest=result: branch(code, rest.build(), FALSE),
                          (lambda code=code, rest=result: branch(code, rest.test(), Int(0)))
                          if result.has_test else None)
        return result

    def do_or(self, node, scope):
        codes = self.many(self.arguments(node, 0), scope)
        if not codes:
            return Code(lambda: FALSE, lambda: Int(0))
        result = codes[-1]
        for code in reversed(codes[:-1]):
            result = self.either(code, result)
        return result

    def either(self, first, second):
        def build():
            if first.has_test:
                return If(first.test(), TRUE, second.build())
            name = self.temporary()
            return Let(name, first.build(), If(Primitive("same_word", (Var(name), FALSE)), second.build(),
                                               Var(name)))
        return Code(build, (lambda: branch(first, Int(1), second.test())) if second.has_test else None)

    @staticmethod
    def sequence(codes):
        def build():
            result = codes[-1].build()
            for code in reversed(codes[:-1]):
                result = Let("_", code.build(), result)
            return result
        return codes[0] if len(codes) == 1 else Code(build)

    def do_lambda(self, node, scope):
        formals, *body = self.arguments(node, 2)
        return self.function(formals, body, scope, "lambda", node)

    def function(self, formals, body, scope, name, node):
        inner, rest = Scope(scope), False
        if is_symbol(formals):
            parameters, rest = [self.bind(formals, inner)], True
        elif formals.kind in ("list", "dotted"):
            parameters, rest = [self.bind(item, inner) for item in formals.children], formals.kind == "dotted"
        else:
            raise SourceError(formals.position, "invalid parameters")
        code = self.body(body, inner, node)

        def build():
            term = code.build()
            for variable in reversed(parameters):
                if variable.cell:
                    term = Let(variable.key, Make(CELL, (Var(variable.key + "'"),)), term)
            return Lambda(tuple(variable.key + ("'" if variable.cell else "") for variable in parameters), term,
                          base_name(name), rest)
        result = Code(build, function=True)
        result.arity = len(parameters), rest
        return result

    def do_case_lambda(self, node, scope):
        """A function of a list that chooses the clause by the number of arguments."""
        clauses = [(item, self.function(item.children[0], item.children[1:], scope, "case-lambda", node))
                   for item in self.arguments(node, 1)]
        given = self.temporary("arguments")

        def build():
            term = Call(self.library("wrong-count"), (Var(given),))
            count = self.temporary("count")
            for _, code in reversed(clauses):
                number, rest = code.arity
                test = Primitive("greater_equal" if rest else "equal", (Var(count), Int(number - rest)))
                term = If(test, Spread(code.build(), Var(given)), term)
            return Lambda((given,), Let(count, Call(self.library("length"), (Var(given),)), term), "case-lambda", True)
        return Code(build, function=True)

    def do_quasiquote(self, node, scope):
        return self.expand(self.quasi(self.arguments(node, 1, 1)[0], 1), scope)

    def quasi(self, node, depth):
        """The expression that makes a quasiquoted datum."""
        make = lambda *children: Node("list", node.position, None, list(children))
        core = lambda text: bare(Alias(text, self.base), node.position)
        if node.kind == "vector":
            return make(core("list->vector"), self.quasi(Node("list", node.position, None, node.children), depth))
        if node.kind not in ("list", "dotted") or not node.children:
            return make(core("quote"), node)
        head = node.children[0]
        if node.kind == "list" and len(node.children) == 2 and is_symbol(head):
            name = base_name(head.value)
            if name == "unquote":
                if depth == 1:
                    return node.children[1]
                return make(core("list"), make(core("quote"), head), self.quasi(node.children[1], depth - 1))
            if name == "quasiquote":
                return make(core("list"), make(core("quote"), head), self.quasi(node.children[1], depth + 1))
        *items, end = node.children if node.kind == "dotted" else [*node.children, None]
        if len(items) >= 2 and is_symbol(items[-2]) and base_name(items[-2].value) == "unquote" and end is None:
            # `(a . ,b) reads as `(a unquote b).
            items, end = items[:-2], make(*items[-2:])
        result = make(core("quote"), make()) if end is None else self.quasi(end, depth)
        for item in reversed(items):
            if item.kind == "list" and len(item.children) == 2 and is_symbol(item.children[0]) and (
                    base_name(item.children[0].value) == "unquote-splicing"):
                if depth == 1:
                    result = make(core("append"), item.children[1], result)
                    continue
                item = make(core("list"), make(core("quote"), item.children[0]),
                            self.quasi(item.children[1], depth - 1))
            else:
                item = self.quasi(item, depth)
            result = make(core("cons"), item, result)
        return result

    # Bindings ------------------------------------------------------------

    def bound(self, names, values, body, scope, node):
        """`let`: the values cannot see the names."""
        codes, inner = self.many(values, scope), Scope(scope)
        variables = [self.bind(name, inner) for name in names]
        code = self.body(body, inner, node)

        def build():
            term = code.build()
            for variable, value in reversed(list(zip(variables, codes))):
                value = value.build()
                term = Let(variable.key, Make(CELL, (value,)) if variable.cell else value, term)
            return term
        return Code(build)

    def pairs(self, node):
        """The names and values of binding clauses."""
        if node.kind != "list" or not all(item.kind == "list" and len(item.children) == 2 for item in node.children):
            raise SourceError(node.position, "invalid bindings")
        return [item.children[0] for item in node.children], [item.children[1] for item in node.children]

    def do_let(self, node, scope):
        first, *rest = self.arguments(node, 2)
        if not is_symbol(first):
            return self.bound(*self.pairs(first), rest, scope, node)
        if len(rest) < 2:
            raise SourceError(node.position, "invalid syntax: let")
        names, values = self.pairs(rest[0])
        codes, inner = self.many(values, scope), Scope(scope)
        loop = self.bind(first, inner)
        code = self.function(Node("list", rest[0].position, None, names), rest[1:], inner, first.value, node)
        initial = [self.temporary("initial") for _ in codes]

        def build():
            term = self.recursion([(loop, code)], Call(self.value_of(loop), tuple(Var(name) for name in initial)))
            for name, value in reversed(list(zip(initial, codes))):
                term = Let(name, value.build(), term)
            return term
        return Code(build)

    def do_let_star(self, node, scope):
        bindings, *body = self.arguments(node, 2)
        names, values = self.pairs(bindings)
        if len(names) < 2:
            return self.bound(names, values, body, scope, node)
        make = lambda *children: Node("list", node.position, None, list(children))
        inner = make(node.children[0], make(*bindings.children[1:]), *body)
        return self.bound(names[:1], values[:1], [inner], scope, node)

    def do_letrec(self, node, scope):
        bindings, *body = self.arguments(node, 2)
        inner = Scope(scope)
        names, values = self.pairs(bindings)
        return self.recursive([(self.bind(name, inner), value) for name, value in zip(names, values)], body, inner,
                              node)

    def recursive(self, bindings, body, scope, node):
        """`letrec*`: each value is evaluated in turn and can mention every name."""
        entries = []
        for variable, value in bindings:
            code, used = self.collecting(lambda value=value: self.expand(value, scope))
            entries.append((variable, code, used))
        result = self.sequence(self.many(body, scope)) if body else Code(lambda: VOID)
        places = {variable: index for index, (variable, _, _) in enumerate(entries)}
        functions = [index for index, (_, code, _) in enumerate(entries) if code.function]
        for index, (variable, code, used) in enumerate(entries):
            for other in used & set(places):
                if places[other] >= index and not entries[places[other]][1].function:
                    other.early = True  # Its value may be needed before it exists.
        # Functions move to the place of the first one, so they cannot see plain values in between.
        between = {entries[index][0] for index in range(functions[0], functions[-1])
                   if not entries[index][1].function} if functions else set()
        for index in functions:
            for other in entries[index][2] & between:
                other.early = True

        def build():
            group = [(variable, code) for variable, code, _ in entries if code.function and not variable.assigned]
            term = result.build()
            for index in range(len(entries) - 1, -1, -1):
                variable, code, _ = entries[index]
                if not code.function or variable.assigned:
                    if variable.cell:
                        term = Let("_", Primitive("assign_field", (Var(variable.key), Int(0), code.build())), term)
                    else:
                        term = Let(variable.key, code.build(), term)
                if functions and index == functions[0]:
                    term = self.recursion(group, term)
            for variable, code, _ in entries:
                if variable.cell and (variable.assigned or not code.function):
                    term = Let(variable.key, Make(CELL, (UNBOUND,)), term)
            return term
        for variable, code, _ in entries:
            if code.function and variable.assigned:
                variable.early = True
        return Code(build)

    def recursion(self, group, term):
        if not group:
            return term
        cells = [(variable, code) for variable, code in group if variable.cell]
        for variable, code in cells:
            term = Let("_", Primitive("assign_field", (Var(variable.key), Int(0), code.build())), term)
        plain_group = [(variable.key, code.build()) for variable, code in group if not variable.cell]
        if plain_group:
            term = LetRec(tuple(plain_group), term)
        for variable, _ in cells:
            term = Let(variable.key, Make(CELL, (UNBOUND,)), term)
        return term

    # Bodies and definitions ----------------------------------------------

    def body(self, nodes, scope, node):
        """Definitions first, then expressions. Macros can expand to either."""
        inner, pending = Scope(scope), list(nodes)
        definitions, expressions = [], []
        while pending:
            item = pending.pop(0)
            kind, item = self.definition_kind(item, inner)
            if kind == "do_begin":
                pending[:0] = item.children[1:]
            elif kind == "do_define":
                target, value = self.definition(item)
                variable = inner.names.get(target.value)
                if variable is not None:
                    raise SourceError(target.position, f"{base_name(target.value)} is defined twice")
                definitions.append((self.bind(target, inner), value))
            elif kind == "do_define_syntax":
                self.define_syntax(item, inner)
            elif kind == "do_define_record_type":
                pending[:0] = record_definitions(self, item)
            elif kind == "do_define_values":
                pending[:0] = self.values_definitions(item)
            else:
                expressions.append(item)
                if not definitions and not pending:
                    break
                # A definition after an expression is evaluated in its place.
                if any(self.definition_kind(later, inner)[0] in ("do_define", "do_define_values")
                       for later in pending):
                    definitions.append((self.fresh("effect"), expressions.pop()))
        if not expressions:
            raise SourceError(node.position, "a body needs an expression")
        if definitions:
            return self.recursive(definitions, expressions, inner, node)
        return self.sequence(self.many(expressions, inner))

    def definition_kind(self, node, scope):
        """(the name of the form if it is a definition or `begin`, the node after expanding macros)."""
        while node.kind == "list" and node.children and is_symbol(node.children[0]):
            binding = scope.find(node.children[0].value)
            if not isinstance(binding, Rules):
                return (binding if isinstance(binding, str) else None), node
            node = binding.expand(node, scope)
        return None, node

    def definition(self, node):
        """(identifier, value) of `define`, also in its short form for functions."""
        target, *value = self.arguments(node, 1)
        while target.kind in ("list", "dotted") and target.children:
            name, *formals = target.children
            kind = "list" if target.kind == "list" else "dotted"
            formals = formals[0] if kind == "dotted" and len(formals) == 1 else Node(kind, target.position, None,
                                                                                    formals)
            value = [Node("named-lambda", node.position, name.value, [formals, *value])]
            target = name
        if not is_symbol(target) or len(value) > 1:
            raise SourceError(node.position, "invalid syntax: define")
        return target, value[0] if value else None

    def define_syntax(self, node, scope):
        name, transformer = self.arguments(node, 2, 2)
        if not is_symbol(name):
            raise SourceError(name.position, "invalid syntax: define-syntax")
        scope.names[name.value] = self.transformer(transformer, scope)

    def transformer(self, node, scope):
        if node.kind == "list" and node.children and is_symbol(node.children[0]):
            if scope.find(node.children[0].value) == "do_syntax_rules":
                return Rules(node, scope)
        if is_symbol(node) and isinstance(scope.find(node.value), (Rules, str)):
            return scope.find(node.value)
        raise unsupported(node, "a transformer other than syntax-rules", "transformer")

    def do_let_syntax(self, node, scope):
        bindings, *body = self.arguments(node, 2)
        inner = Scope(scope)
        recursive = scope.find(node.children[0].value) == "do_letrec_syntax"
        for name, value in zip(*self.pairs(bindings)):
            inner.names[name.value] = self.transformer(value, inner if recursive else scope)
        return self.body(body, inner, node)

    do_letrec_syntax = do_let_syntax

    def misplaced(self, node, scope):
        raise SourceError(node.position, f"invalid context for {base_name(node.children[0].value)}")

    do_define = do_define_syntax = do_syntax_rules = do_define_record_type = do_define_values = misplaced

    # Records and several values ------------------------------------------

    def exactly(self, node, count):
        if len(node.children) != count:
            raise SourceError(node.position, "invalid syntax: define-record-type")
        return node.children

    def values_definitions(self, node):
        """`(define-values (a b) e)`: a list of the values, then each name."""
        formals, value = self.arguments(node, 2, 2)
        make = lambda *children: Node("list", node.position, None, list(children))
        core = lambda text: bare(Alias(text, self.base), node.position)
        whole = bare(Alias("%values", self.base), node.position)
        names = [formals] if is_symbol(formals) else formals.children
        rest = names[-1] if is_symbol(formals) or formals.kind == "dotted" else None
        names = names[:-1] if rest is not None else names
        result = [make(core("define"), whole, make(core("call-with-values"), make(core("lambda"), make(), value),
                                                   core("list")))]
        for name in names:
            result.append(make(core("define"), name, make(core("car"), whole)))
            result.append(make(core("set!"), whole, make(core("cdr"), whole)))
        if rest is not None:
            result.append(make(core("define"), rest, whole))
        return result

    # Whole programs ------------------------------------------------------

    def program(self, nodes, scope):
        """Expand top-level forms in order."""
        for node in nodes:
            for name in self.defined_names(node):
                if name not in scope.names or not isinstance(scope.names[name], Variable):
                    variable = scope.names[name] = self.fresh(name, True)
                    variable.defined = False
        for node in nodes:
            self.top_level(node, scope)

    def defined_names(self, node):
        """Names that a top-level form defines without the help of a macro."""
        if node.kind != "list" or not node.children or not is_symbol(node.children[0]):
            return []
        head, *rest = node.children
        if head.value == "begin":
            return [name for child in rest for name in self.defined_names(child)]
        if head.value != "define" or not rest:
            return []
        target = rest[0]
        while target.kind in ("list", "dotted") and target.children:
            target = target.children[0]
        return [target.value] if is_symbol(target) else []

    def top_level(self, node, scope):
        kind, node = self.definition_kind(node, scope)
        if kind == "do_begin":
            for child in node.children[1:]:
                self.top_level(child, scope)
        elif kind == "do_define_syntax":
            self.define_syntax(node, scope)
        elif kind == "do_define_record_type":
            for child in record_definitions(self, node):
                self.top_level(child, scope)
        elif kind == "do_define_values":
            for child in self.values_definitions(node):
                self.top_level(child, scope)
        elif kind == "do_define":
            target, value = self.definition(node)
            variable = scope.names.get(target.value)
            if not isinstance(variable, Variable):
                variable = scope.names[target.value] = self.fresh(target.value, True)
                variable.defined = False
            code = self.expand(value, scope) if value is not None else Code(lambda: VOID)
            if variable.defined:
                variable.assigned = True  # Defined again: an assignment.
            elif code.function:
                variable.early = False if not variable.assigned else variable.early
                variable.function = code
            variable.defined = True
            self.definitions.append((variable, code))
        else:
            self.definitions.append((None, self.expand(node, scope)))
