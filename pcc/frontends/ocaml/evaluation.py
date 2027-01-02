"""Expressions: inference and lowering to functional terms in one pass.

OCaml's compilers evaluate operands from right to left, and programs show
that in their output, so `ordered` binds them in that order.
"""
from pcc.frontends.inference import Constructed, Mismatch, Scheme, Variable, prune, replace
from pcc.frontends.source_tree import SourceError
from pcc.ir.functional import (
    Call, Delay, Field, Float, Global, Hole, If, Int, Lambda, Let, LetRec, Make, Primitive, Raise, Text, Try, Var,
)
from pcc.ir.functional.matching import Any, Clause, Construct, Matching

from .formats import format_term
from .matches import Names, Patterns
from .types import (
    BOOL, CHAR, FLOAT, INT, STRING, UNIT, Operation, Scope, TypeDeclaration, Value, arrow, list_of, lookup, module_at, path_of,
    tuple_of, type_name, unsupported,
)

# Operations without an effect, whose operands may be evaluated in any order.
PURE = frozenset("""add subtract multiply bit_and bit_or bit_xor shift_left shift_right shift_right_logical equal
                    not_equal less less_equal greater greater_equal""".split())


def movable(term):
    """Whether evaluating the term earlier or later makes no difference."""
    if isinstance(term, (Make, Primitive)):
        fields = term.fields if isinstance(term, Make) else term.arguments
        return (isinstance(term, Make) or term.name in PURE) and all(movable(item) for item in fields)
    return isinstance(term, (Var, Int, Text, Float, Global, Lambda, Delay))


def wrap(bindings, term):
    """The first binding is evaluated first."""
    for name, value in reversed(bindings):
        term = Let(name, value, term)
    return term


def polymorphic(type_):
    return Scheme((), type_)


class Expressions(Patterns):
    # Helpers -------------------------------------------------------------

    def fresh(self, name):
        self.serial += 1
        return name + "/" + str(self.serial)

    def unify(self, node, actual, expected):
        try:
            self.inference.unify(actual, expected)
        except Mismatch as error:
            reason = " (a type cannot contain itself)" if error.infinite else ""
            raise SourceError(node.position, f"this has type {type_name(actual)} but an expression was expected "
                              f"of type {type_name(expected)}{reason}") from None

    def ordered(self, terms):
        """(bindings, terms) that evaluate the terms from right to left."""
        terms, bindings = list(terms), []
        moving = [index for index, term in enumerate(terms) if not movable(term)]
        for index in reversed(moving[1:]):
            name = self.fresh("operand")
            bindings.append((name, terms[index]))
            terms[index] = Var(name)
        return bindings, terms

    def named(self, terms, build):
        """`build` may use each operand several times."""
        terms, bindings = list(terms), []
        for index in range(len(terms) - 1, -1, -1):
            if not isinstance(terms[index], (Var, Int)):
                name = self.fresh("operand")
                bindings.append((name, terms[index]))
                terms[index] = Var(name)
        return wrap(bindings, build(*terms))

    def comparison(self, name, arguments, type_):
        """The operation is chosen when the program's types are known."""
        def build(left, right):
            hole = Hole()
            self.holes.append((hole, name, left, right, type_))
            return hole
        return self.named(arguments, build)

    def fill(self):
        """Choose the comparisons, at the end of the program."""
        for hole, name, left, right, type_ in self.holes:
            hole.term = self.compared(name, left, right, prune(type_))
        self.holes = []

    def compared(self, name, a, b, type_):
        primitive = lambda name, *arguments: Primitive(name, arguments)
        call = lambda name, *arguments: Call(Global(name), arguments)
        known = None if isinstance(type_, Variable) else type_.name
        if known in self.types.constant:
            if name == "compare":
                return primitive("subtract", primitive("greater", a, b), primitive("less", a, b))
            return primitive(name, a, b)
        if known == "float" and name != "compare":
            if name in ("equal", "not_equal"):
                same = primitive("float_equal", a, b)
                return same if name == "equal" else primitive("equal", same, Int(0))
            low, high = (a, b) if name.startswith("less") else (b, a)
            return primitive("float_less_equal" if name.endswith("equal") else "float_less", low, high)
        text = known in ("string", "bytes")
        if name in ("equal", "not_equal"):
            same = call("string_equal" if text else "structural_equal", a, b)
            return same if name == "equal" else primitive("equal", same, Int(0))
        if text or name == "compare":
            order = primitive("text_order", a, b) if text else call("structural_compare", a, b)
            return order if name == "compare" else primitive(name, order, Int(0))
        low, high = (a, b) if name.startswith("less") else (b, a)
        return call("structural_less_equal" if name.endswith("equal") else "structural_less", low, high)

    def opened(self, scope, module):
        """The scope inside `open`. Its names hide the outer ones."""
        inner = Scope(scope)
        inner.add(module)
        return inner

    def expression(self, node, scope, expected):
        method = getattr(self, "do_" + node.kind, None)
        if method is None:
            raise unsupported(node, f"the expression {node.kind.replace('_', ' ')}", node.kind.replace("_", "-"))
        return method(node, scope, expected)

    def infer(self, node, scope):
        type_ = self.inference.fresh()
        return self.expression(node, scope, type_), type_

    # Constants and names -------------------------------------------------

    def do_int(self, node, scope, expected):
        text = node.value.replace("_", "")
        if text[-1] in "lLn" and not text.lower().lstrip("-").startswith("0x") or text[-1] in "Ln":
            raise unsupported(node, "a boxed integer", "boxed-integer")
        digits = text.lstrip("-")
        based = digits[:2].lower() in ("0x", "0o", "0b")
        value = int(digits[2:] if digits[:2].lower() == "0u" else digits, 0 if based else 10)
        if value >= 1 << (63 if based else 62) and not (value == 1 << 62 and text[0] == "-"):
            raise SourceError(node.position, "the integer literal exceeds the range of type int")
        self.unify(node, INT, expected)
        value = -value if text[0] == "-" else value
        return Int((value + (1 << 62)) % (1 << 63) - (1 << 62))

    def do_float(self, node, scope, expected):
        self.unify(node, FLOAT, expected)
        text = node.value.replace("_", "")
        return Float(float.fromhex(text) if "x" in text.lower() else float(text))

    def do_char(self, node, scope, expected):
        self.unify(node, CHAR, expected)
        return Int(node.value)

    def do_string(self, node, scope, expected):
        type_ = prune(expected)
        if isinstance(type_, Constructed) and type_.name == "format":
            arguments, term = format_term(node, type_.arguments[1], self.fresh)
            self.unify(node, arguments, type_.arguments[0])
            return term
        self.unify(node, STRING, expected)
        return Text(node.value)

    def value_of(self, node, scope):
        name, path = path_of(node)
        return lookup(scope, "values", name, path, node, "value")

    def do_var(self, node, scope, expected):
        value = self.value_of(node, scope)
        type_ = self.inference.instantiate(value.scheme)
        self.unify(node, type_, expected)
        if isinstance(value.term, Operation):
            return self.operation(value.term, (), type_, node)
        return value.term

    def operation(self, operation, arguments, type_, node):
        """Apply a primitive to all its arguments, or make a function of the missing ones."""
        types = []
        for _ in range(operation.arity):
            type_ = prune(type_)
            if not isinstance(type_, Constructed) or not type_.name.endswith("->"):
                raise SourceError(node.position, f"{node.value} does not take {operation.arity} arguments")
            types.append(type_.arguments[0])
            type_ = type_.arguments[1]
        missing = operation.arity - len(arguments)
        if missing > 0:
            names = tuple(self.fresh("argument") for _ in range(missing))
            bindings, arguments = self.ordered(arguments)
            held = [(self.fresh("held"), item) for item in arguments if not isinstance(item, (Var, Int))]
            rest = iter(held)
            arguments = [item if isinstance(item, (Var, Int)) else Var(next(rest)[0]) for item in arguments]
            body = operation.build(self, [*arguments, *(Var(name) for name in names)], types, node)
            return wrap([*bindings, *held], Lambda(names, body, "primitive"))
        bindings, taken = self.ordered(arguments) if operation.ordered else ([], arguments)
        result = operation.build(self, taken[:operation.arity], types, node)
        if missing < 0:
            result = Call(result, tuple(taken[operation.arity:]))
        return wrap(bindings, result)

    # Constructors and records --------------------------------------------

    def constructor_of(self, node, scope, expected):
        """The newest constructor of the name, or the one of the expected type."""
        name, path = path_of(node)
        if path is not None:
            found = list(reversed(lookup(scope, "constructors", name, path, node, "constructor")))
        else:
            found = scope.candidates("constructors", name)
        if not found:
            raise SourceError(node.position, f"unbound constructor {name}")
        type_ = prune(expected)
        if isinstance(type_, Constructed):
            for item in found:
                if item.result.name == type_.name:
                    return item
        return found[0]

    def constructor_types(self, constructor):
        if not constructor.parameters:
            return constructor.arguments, constructor.result
        fresh = {item: self.inference.fresh() for item in constructor.parameters}
        return tuple(replace(item, fresh) for item in constructor.arguments), replace(constructor.result, fresh)

    @staticmethod
    def split(node, kind, count):
        """The arguments of a constructor: `C (a, b)` has two if C is declared with two."""
        return tuple(node.children) if count > 1 and node.kind == kind and node.value is None else (node,)

    @staticmethod
    def check_arity(node, constructor, count, written):
        expected = len(constructor.arguments)
        if count != expected or (written and not expected):
            raise SourceError(node.position, f"the constructor {constructor.name} expects {expected} argument(s), "
                              f"but is applied here to {count} argument(s)")

    def do_constructor(self, node, scope, expected):
        return self.constructed(node, None, scope, expected)

    def do_construct(self, node, scope, expected):
        return self.constructed(node.children[0], node.children[1], scope, expected)

    def constructed(self, node, argument, scope, expected):
        constructor = self.constructor_of(node, scope, expected)
        arguments, result = self.constructor_types(constructor)
        self.unify(node, result, expected)
        nodes = () if argument is None else self.split(argument, "tuple", len(arguments))
        self.check_arity(node, constructor, len(nodes), argument is not None)
        terms = [self.expression(item, scope, type_) for item, type_ in zip(nodes, arguments)]
        if constructor.identity is not None:
            return self.make(0, [constructor.identity, *terms])
        if constructor.key[0] == "int":
            return Int(constructor.key[1])
        return self.make(constructor.key[1], terms)

    def make(self, tag, terms):
        bindings, terms = self.ordered(terms)
        return wrap(bindings, Make(tag, tuple(terms)))

    def do_tuple(self, node, scope, expected):
        types = [self.inference.fresh() for _ in node.children]
        self.unify(node, tuple_of(types), expected)
        return self.make(0, [self.expression(item, scope, type_) for item, type_ in zip(node.children, types)])

    def do_cons(self, node, scope, expected):
        self.unify(node, list_of(self.inference.fresh()), expected)
        # A long chain is read without recursion.
        heads = []
        while node.kind == "cons":
            heads.append(self.expression(node.children[0], scope, prune(expected).arguments[0]))
            node = node.children[1]
        return self.chain(heads, self.expression(node, scope, expected))

    def do_list(self, node, scope, expected):
        item = self.inference.fresh()
        self.unify(node, list_of(item), expected)
        return self.chain([self.expression(child, scope, item) for child in node.children], Int(0))

    def chain(self, heads, end):
        bindings, terms = self.ordered([*heads, end])
        result = terms.pop()
        while terms:
            result = Make(0, (terms.pop(), result))
        return wrap(bindings, result)

    def do_array(self, node, scope, expected):
        item, name = self.inference.fresh(), self.fresh("array")
        self.unify(node, Constructed("array", (item,)), expected)
        bindings, terms = self.ordered([self.expression(child, scope, item) for child in node.children])
        result = Var(name)
        for index in range(len(terms) - 1, -1, -1):
            result = Let("_", Primitive("assign_field", (Var(name), Int(index), terms[index])), result)
        return wrap(bindings, Let(name, Primitive("new_array", (Int(len(terms)), Int(0))), result))

    def record_labels(self, node, paths, scope, expected):
        """The labels of one record type, chosen by the expected type or by all the names."""
        names = [path.value for path in paths]
        module = next((child for path in paths for child in path.children), None)
        if module is not None:
            scope = module_at(scope, module)
        found = scope.candidates("labels", names[0])
        type_ = prune(expected)
        if isinstance(type_, Constructed):
            found = [item for item in found if item.record.name == type_.name] or found
        chosen = next((item for item in found if set(names) <= set(item.names)), None)
        if chosen is None:
            raise SourceError(node.position, f"unbound record field {names[-1] if found else names[0]}")
        same = lambda name: next(item for item in scope.candidates("labels", name)
                                 if item.record.name == chosen.record.name)
        if len(set(names)) != len(names):
            raise SourceError(node.position, "a record field is defined several times")
        return [same(name) for name in names]

    def record_type(self, label, node, expected):
        """(the record's type, a function from a label to its field's type)."""
        fresh = {item: self.inference.fresh() for item in label.parameters}
        type_ = replace(label.record, fresh)
        self.unify(node, type_, expected)
        return type_, lambda item: replace(item.type, dict(zip(item.parameters, fresh.values())))

    def do_record(self, node, scope, expected):
        base = node.children[0] if node.children and node.children[0].kind == "record_base" else None
        fields = node.children[1:] if base is not None else node.children
        labels = self.record_labels(node, [item.children[0] for item in fields], scope, expected)
        names = labels[0].names
        _, types = self.record_type(labels[0], node, expected)
        # `{r with x = 1}` may change the parameters of the type, which few programs use.
        given = {label.index: self.expression(item.children[1], scope, types(label))
                 for label, item in zip(labels, fields)}
        if base is None:
            missing = [name for index, name in enumerate(names) if index not in given]
            if missing:
                raise SourceError(node.position, "some record fields are undefined: " + " ".join(missing))
            return self.make(0, [given[index] for index in range(len(names))])
        name = self.fresh("record")
        whole = self.expression(base.children[0], scope, expected)
        return Let(name, whole, self.make(0, [given.get(index, Field(Var(name), index))
                                              for index in range(len(names))]))

    def label_of(self, node, path, scope):
        record, type_ = self.infer(node, scope)
        label, = self.record_labels(path, [path], scope, type_)
        _, types = self.record_type(label, node, type_)
        return record, label, types(label)

    def do_field(self, node, scope, expected):
        record, label, type_ = self.label_of(node.children[0], node.children[1], scope)
        self.unify(node, type_, expected)
        return Field(record, label.index)

    def do_set_field(self, node, scope, expected):
        record, label, type_ = self.label_of(node.children[0], node.children[1], scope)
        if not label.mutable:
            raise SourceError(node.position, f"the record field {label.name} is not mutable")
        self.unify(node, UNIT, expected)
        bindings, (record, value) = self.ordered([record, self.expression(node.children[2], scope, type_)])
        return wrap(bindings, Primitive("assign_field", (record, Int(label.index), value)))

    def do_index(self, node, scope, expected):
        return self.indexed(node, "get", scope, expected)

    def do_set_index(self, node, scope, expected):
        return self.indexed(node, "set", scope, expected)

    def indexed(self, node, action, scope, expected):
        module = {"(": "Array", "[": "String" if action == "get" else "Bytes"}.get(node.value)
        if module is None:
            raise unsupported(node, "this index operator", "index-operator")
        value = scope.find("modules", module).values[action]
        return self.applied(node, value.term, self.inference.instantiate(value.scheme),
                            [(None, child) for child in node.children], scope, expected)

    # Control -------------------------------------------------------------

    def do_sequence(self, node, scope, expected):
        terms = [self.infer(child, scope)[0] for child in node.children[:-1]]
        result = self.expression(node.children[-1], scope, expected)
        for term in reversed(terms):
            result = Let("_", term, result)
        return result

    def do_if(self, node, scope, expected):
        test = self.expression(node.children[0], scope, BOOL)
        if len(node.children) == 2:
            self.unify(node, UNIT, expected)
            return If(test, self.expression(node.children[1], scope, UNIT), Int(0))
        return If(test, *(self.expression(child, scope, expected) for child in node.children[1:]))

    def do_while(self, node, scope, expected):
        self.unify(node, UNIT, expected)
        loop, body = self.fresh("while"), self.infer(node.children[1], scope)[0]
        again = Lambda((), If(self.expression(node.children[0], scope, BOOL),
                              Let("_", body, Call(Var(loop), ())), Int(0)), "while")
        return LetRec(((loop, again),), Call(Var(loop), ()))

    def do_for(self, node, scope, expected):
        self.unify(node, UNIT, expected)
        variable, low, high, body = node.children
        index, first, last, loop = (self.fresh(name) for name in ("index", "first", "last", "for"))
        inner = Scope(scope)
        if variable.kind == "pat_var":
            inner.values[variable.value] = Value(polymorphic(INT), Var(index))
        low, high = self.expression(low, scope, INT), self.expression(high, scope, INT)
        up = node.value == "to"
        # The last index is tested after the body, so the count never overflows.
        step = If(Primitive("equal", (Var(index), Var(last))), Int(0),
                  Call(Var(loop), (Primitive("add", (Var(index), Int(1 if up else -1))),)))
        function = Lambda((index,), Let("_", self.infer(body, inner)[0], step), "for")
        start = If(Primitive("less_equal" if up else "greater_equal", (Var(first), Var(last))),
                   Call(Var(loop), (Var(first),)), Int(0))
        return wrap([(first, low), (last, high)], LetRec(((loop, function),), start))

    def place(self, node):
        """File, line and column as OCaml reports them in an exception."""
        position = node.position
        return Text(position.filename.encode()), Int(position.line), Int(position.column - 1)

    def do_assert(self, node, scope, expected):
        test, fail = node.children[0], Raise(Make(0, (Global("exception Assert_failure"), *self.place(node))))
        if test.kind == "constructor" and test.value == "false":
            return fail
        self.unify(node, UNIT, expected)
        return If(self.expression(test, scope, BOOL), Int(0), fail)

    def do_lazy(self, node, scope, expected):
        item = self.inference.fresh()
        self.unify(node, Constructed("lazy_t", (item,)), expected)
        return Delay(self.expression(node.children[0], scope, item))

    def do_constraint(self, node, scope, expected):
        self.unify(node, self.types.read(node.children[1], scope, self.variables), expected)
        return self.expression(node.children[0], scope, expected)

    def do_local_open(self, node, scope, expected):
        return self.expression(node.children[1], self.opened(scope, module_at(scope, node.children[0])), expected)

    def do_local_declaration(self, node, scope, expected):
        item, body = node.children
        if item.kind == "open":
            if item.children[0].kind != "module_name":
                raise unsupported(item, "this open", "open")
            return self.expression(body, self.opened(scope, module_at(scope, item.children[0])), expected)
        if item.kind != "exception":
            raise unsupported(item, f"a local {item.kind}", "local-" + item.kind)
        inner = Scope(scope)
        name = self.fresh("exception")
        self.declare_exception(item, inner, Var(name))
        return Let(name, Text(self.qualified(item.children[0].value)), self.expression(body, inner, expected))

    # Functions -----------------------------------------------------------

    def do_function(self, node, scope, expected):
        parameter, result = self.inference.fresh(), self.inference.fresh()
        self.unify(node, arrow(parameter, result), expected)
        name = self.fresh("argument")
        return Lambda((name,), self.cases(node, node.children, [Var(name)], parameter, scope, result), "function")

    def do_fun(self, node, scope, expected):
        names, inner, matched = [], Scope(scope), []
        parameters, body, annotation = node.children[:-1], node.children[-1], None
        if parameters[-1].kind == "annotation":
            annotation = parameters.pop()
        for item in parameters:
            if item.kind == "param_type":
                # `(type a)` names a type that inference finds, as `'a` does.
                inner.types[item.value] = TypeDeclaration(item.value, (), self.inference.fresh())
                continue
            if item.kind == "param_optional":
                raise unsupported(item, "an optional argument", "optional-argument")
            type_, result = self.inference.fresh(), self.inference.fresh()
            self.unify(node, arrow(type_, result, item.value if item.kind == "param_labelled" else None), expected)
            pattern, expected = item.children[0], result
            bound = Names()
            pattern = self.pattern(pattern, inner, type_, bound)
            if len(bound.found) == 1 and getattr(pattern, "pattern", None).__class__ is Any:
                names.append(pattern.name)
            else:
                names.append(self.fresh("argument"))
                if not isinstance(pattern, Any):
                    matched.append((names[-1], pattern, item))
            inner = self.with_names(inner, bound)
        if annotation is not None:
            self.unify(annotation, self.types.read(annotation.children[0], scope, self.variables), expected)
        if body.kind == "cases":
            parameter, result = self.inference.fresh(), self.inference.fresh()
            self.unify(body, arrow(parameter, result), expected)
            names.append(self.fresh("argument"))
            term = self.cases(body, body.children, [Var(names[-1])], parameter, inner, result)
        else:
            term = self.expression(body, inner, expected)
        for name, pattern, item in reversed(matched):
            term = Matching(self.fresh).compile((name,), (Clause((pattern,), term),), self.match_failure(item))
        return Lambda(tuple(names), term, "fun")

    def with_names(self, scope, bound, schemes=None):
        inner = Scope(scope)
        for name, (variable, type_) in bound.found.items():
            inner.values[name] = Value(schemes[name] if schemes else polymorphic(type_), Var(variable))
        return inner

    def match_failure(self, node):
        return Raise(Make(0, (Global("exception Match_failure"), *self.place(node))))

    def do_match(self, node, scope, expected):
        subject, *cases = node.children
        raised = [case for case in cases if case.children[0].kind == "pat_exception"]
        cases = [case for case in cases if case.children[0].kind != "pat_exception"]
        if subject.kind == "tuple" and not raised:
            # A tuple that is only taken apart is never built.
            types = [self.inference.fresh() for _ in subject.children]
            terms = [self.expression(item, scope, type_) for item, type_ in zip(subject.children, types)]
            names = [self.fresh("subject") for _ in terms]
            body = self.cases(node, cases, [Var(name) for name in names], tuple_of(types), scope, expected)
            return wrap(list(zip(names, terms))[::-1], body)
        term, type_ = self.infer(subject, scope)
        name = self.fresh("subject")
        body = self.cases(node, cases, [Var(name)], type_, scope, expected)
        if not raised:
            return Let(name, term, body)
        return self.handled(term, raised, scope, expected, name, body)

    def do_try(self, node, scope, expected):
        return self.handled(self.expression(node.children[0], scope, expected), node.children[1:], scope, expected)

    def handled(self, term, cases, scope, expected, name="value", success=None):
        """An exception that no case matches goes on to the next handler."""
        error = self.fresh("exception")
        handler = self.cases(None, cases, [Var(error)], self.exception_type, scope, expected, Raise(Var(error)))
        return Try(term, error, handler, name, success)

    def cases(self, node, cases, subjects, type_, scope, expected, failure=None):
        """Match one value, or the parts of a tuple when there are several subjects."""
        clauses, whole = [], None
        for case in cases:
            pattern, *guard, body = case.children
            if pattern.kind == "pat_exception":
                pattern = pattern.children[0]
            bound = Names()
            pattern = self.pattern(pattern, scope, type_, bound)
            inner = self.with_names(scope, bound)
            guard = self.expression(guard[0].children[0], inner, BOOL) if guard else None
            if body.kind == "unreachable":
                raise unsupported(body, "a refutation case", "gadt")
            clauses.append((pattern, self.expression(body, inner, expected), guard))
        names = [subject.name for subject in subjects]
        if len(subjects) != 1:
            parts = [self.columns(pattern, len(subjects)) for pattern, _, _ in clauses]
            if None in parts:
                whole, names = names, [self.fresh("tuple")]
            else:
                clauses = [(columns, *rest) for columns, (_, *rest) in zip(parts, clauses)]
        if len(names) == 1:
            clauses = [((pattern,), *rest) for pattern, *rest in clauses]
        term = Matching(self.fresh).compile(names, [Clause(*clause) for clause in clauses],
                                            failure or self.match_failure(node))
        return term if whole is None else Let(names[0], Make(0, tuple(Var(name) for name in whole)), term)

    @staticmethod
    def columns(pattern, count):
        """The patterns of the parts of a tuple, or None when the whole tuple is needed."""
        if isinstance(pattern, Any):
            return (pattern,) * count
        return pattern.fields if isinstance(pattern, Construct) else None

    # Application ---------------------------------------------------------

    def do_apply(self, node, scope, expected):
        function, *arguments = node.children
        labelled = []
        for item in arguments:
            if item.kind == "optional":
                raise unsupported(item, "an optional argument", "optional-argument")
            labelled.append((item.value, item.children[0]) if item.kind == "labelled" else (None, item))
        if function.kind == "var":
            value = self.value_of(function, scope)
            return self.applied(function, value.term, self.inference.instantiate(value.scheme), labelled, scope,
                                expected)
        term, type_ = self.infer(function, scope)
        return self.applied(function, term, type_, labelled, scope, expected)

    def applied(self, node, term, type_, arguments, scope, expected):
        whole, arguments, chosen = type_, list(arguments), []
        while arguments:
            type_ = prune(type_)
            if isinstance(type_, Variable):
                label, result = arguments[0][0], self.inference.fresh()
                self.unify(node, type_, arrow(self.inference.fresh(), result, label))
                type_ = prune(type_)
            elif not type_.name.endswith("->"):
                raise SourceError(node.position, f"this function has type {type_name(whole)}. "
                                  "It is applied to too many arguments")
            label = type_.name[1:-2] or None
            position = next((index for index, item in enumerate(arguments) if item[0] == label), None)
            if position is None:
                if label is None or any(item[0] is not None for item in arguments):
                    raise unsupported(node, "an application that omits an earlier argument", "label")
                position = 0  # Labels may be left out of a full application.
            chosen.append((arguments.pop(position)[1], type_.arguments[0]))
            type_ = type_.arguments[1]
        # The result type first: it can tell which record or constructor an argument means.
        if not isinstance(prune(type_), Variable):
            self.unify(node, type_, expected)
        terms = [self.expression(item, scope, parameter) for item, parameter in chosen]
        self.unify(node, type_, expected)
        if isinstance(term, Operation):
            return self.operation(term, terms, whole, node)
        bindings, (term, *terms) = self.ordered([term, *terms])
        return wrap(bindings, Call(term, tuple(terms)))

    def do_let_operator(self, node, scope, expected):
        """`let* p = a and* q = b in c` is `(let*) ((and*) a b) (fun (p, q) -> c)`."""
        *operators, body = node.children
        first, *rest = operators
        pattern, value = first.children
        for item in rest:
            value = type(node)("apply", item.position, None, [type(node)("var", item.position, item.value), value,
                                                              item.children[1]])
            pattern = type(node)("pat_tuple", item.position, None, [pattern, item.children[0]])
        function = type(node)("fun", node.position, None, [type(node)("param", node.position, None, [pattern]), body])
        call = type(node)("apply", node.position, None, [type(node)("var", first.position, first.value), value,
                                                         function])
        return self.do_apply(call, scope, expected)

    # Bindings ------------------------------------------------------------

    def do_let(self, node, scope, expected):
        *bindings, body = node.children
        if node.value == "rec":
            group, inner = self.recursive(bindings, scope, lambda name: Var(self.fresh(name)))
            term = self.expression(body, inner, expected)
            made = [(variable, item) for variable, item in group if isinstance(item, Make)]
            for step in reversed(self.tie(made)):
                term = Let("_", step, term)
            term = LetRec(tuple((variable.name, item) for variable, item in group if not isinstance(item, Make)),
                          term)
            for variable, item in made:
                term = Let(variable.name, self.untied(item), term)
            return term
        inner, steps = Scope(scope), []
        for binding in bindings:
            term, pattern, bound, schemes = self.binding(binding, scope)
            for name, (variable, _) in bound.found.items():
                inner.values[name] = Value(schemes[name], Var(variable))
            steps.append((term, pattern, binding))
        result = self.expression(body, inner, expected)
        for term, pattern, binding in reversed(steps):
            result = self.destructure(term, pattern, result, binding)
        return result

    def destructure(self, term, pattern, body, node):
        if getattr(pattern, "pattern", None).__class__ is Any:
            return Let(pattern.name, term, body)
        name = self.fresh("value")
        return Let(name, term, Matching(self.fresh).compile((name,), (Clause((pattern,), body),),
                                                            self.match_failure(node.children[0])))

    def binding(self, node, scope):
        """(term, pattern, names, schemes) of a binding that is not recursive."""
        pattern, *annotation, value = node.children
        self.inference.enter()
        type_, bound = self.inference.fresh(), Names()
        rigid = self.annotate(annotation, scope, type_)
        compiled = self.pattern(pattern, scope, type_, bound)
        term = self.expression(value, scope, type_)
        self.inference.leave()
        schemes = {}
        for name, (_, item) in bound.found.items():
            if self.nonexpansive(value, scope):
                schemes[name] = self.inference.generalize(item)
            else:
                self.inference.hold(item)
                schemes[name] = polymorphic(item)
        self.check_rigid(rigid, node)
        return term, compiled, bound, schemes

    def annotate(self, annotation, scope, type_):
        """Unify with an annotation; give the variables of an explicitly polymorphic one."""
        if not annotation:
            return ()
        written, variables = annotation[0].children[0], self.variables
        rigid = ()
        if written.kind == "type_poly":
            rigid = tuple((item.value, self.inference.fresh()) for item in written.children[:-1])
            written, variables = written.children[-1], {**self.variables, **dict(rigid)}
        self.unify(annotation[0], self.types.read(written, scope, variables), type_)
        return rigid

    def check_rigid(self, rigid, node):
        found = [prune(item) for _, item in rigid]
        if any(not isinstance(item, Variable) or item.level <= self.inference.level for item in found) or (
                len(set(found)) != len(found)):
            raise SourceError(node.position, "this definition is less general than its type")

    def recursive(self, bindings, scope, target):
        """([(target, function or delayed value)], scope) of `let rec`."""
        inner, entries = Scope(scope), []
        self.inference.enter()
        for binding in bindings:
            pattern, *annotation, value = binding.children
            if pattern.kind == "pat_constraint":
                annotation = [type(pattern)("annotation", pattern.position, None, [pattern.children[1]])]
                pattern = pattern.children[0]
            if pattern.kind != "pat_var":
                raise SourceError(pattern.position, "only variables are allowed as left-hand side of `let rec`")
            type_ = self.inference.fresh()
            rigid = self.annotate(annotation, scope, type_)
            variable = target(pattern.value)
            scheme = Scheme(tuple(item for _, item in rigid), type_)
            inner.values[pattern.value] = Value(scheme, variable)
            entries.append((pattern.value, variable, type_, value, rigid, binding))
        group = []
        for name, variable, type_, value, _, _ in entries:
            term = self.expression(value, inner, type_)
            if not isinstance(term, (Lambda, Delay, Make)):
                raise unsupported(value, "this recursive value", "recursive-value")
            group.append((variable, Lambda(term.parameters, term.body, name) if isinstance(term, Lambda) else term))
        self.inference.leave()
        for name, variable, type_, _, rigid, binding in entries:
            self.check_rigid(rigid, binding)
            inner.values[name] = Value(self.inference.generalize(type_), variable)
        return group, inner

    @staticmethod
    def untied(term):
        """A recursive data value starts without its fields."""
        return Make(term.tag, (Int(0),) * len(term.fields))

    @staticmethod
    def tie(group):
        """The steps that fill the fields once every value of the group exists."""
        return [Primitive("assign_field", (variable, Int(index), field))
                for variable, term in group for index, field in enumerate(term.fields)]

    def nonexpansive(self, node, scope):
        """Whether evaluation cannot create a mutable value, so its type may be generalized."""
        if node.kind in ("fun", "function", "var", "constructor", "int", "char", "string", "float", "lazy"):
            return True
        if node.kind in ("tuple", "list", "cons", "construct", "constraint"):
            return all(self.nonexpansive(child, scope) for child in node.children
                       if not child.kind.startswith("type_"))
        if node.kind == "array":
            return not node.children
        if node.kind == "record":
            return all(child.kind == "record_field" and self.nonexpansive(child.children[1], scope)
                       and not any(item.mutable for item in scope.candidates("labels", child.children[0].value)[:1])
                       for child in node.children)
        if node.kind in ("let", "sequence", "local_open"):
            parts = [child.children[-1] if child.kind == "binding" else child for child in node.children]
            return all(self.nonexpansive(child, scope) for child in parts if child.kind != "path")
        return False
