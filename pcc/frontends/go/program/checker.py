"""Types and expressions: from the nodes of the parser to trees with a type at every node.

The body of a generic function is read once for each list of type arguments, where its type parameters are names of
those types. So everything here sees concrete types, except for signatures whose arguments are still looked for.
"""
from __future__ import annotations

from . import constants as c
from . import lookup, objects
from . import syntax as s
from . import types as t
from .inference import Inference
from .tokens import GoError, exported, rune_value, string_bytes
from .universe import SCOPE


class E:
    """An expression: what it does (`op`), its type, and its parts."""
    __slots__ = ("op", "type", "pos", "x", "y", "z")

    def __init__(self, op, type, pos, x=None, y=None, z=None):
        self.op, self.type, self.pos, self.x, self.y, self.z = op, type, pos, x, y, z

    def __repr__(self):
        return "E(%s, %s, %r, %r)" % (self.op, self.type, self.x, self.y)


COMPARISONS = frozenset(("==", "!=", "<", "<=", ">", ">="))
_RANK = {t.UNTYPED_INT: 1, t.UNTYPED_RUNE: 2, t.UNTYPED_FLOAT: 3, t.UNTYPED_COMPLEX: 4}


def addressable(e):
    op = e.op
    if op in ("local", "global", "deref"):
        return True
    if op == "field":
        return addressable(e.x)
    if op == "index":
        under = e.x.type.underlying
        return isinstance(under, t.SliceType) or isinstance(under, t.Array) and addressable(e.x)
    return False


def has_calls(e):
    """Whether code of the program runs, or a goroutine can wait, while the expression is found."""
    if e is None:
        return False
    if isinstance(e, (list, tuple)):
        return any(map(has_calls, e))
    if not isinstance(e, E):
        return False
    if e.op in ("call", "receive", "builtin"):
        return True
    return has_calls(e.x) or has_calls(e.y) or has_calls(e.z)


class Checker:
    def __init__(self, package, file):
        self.package, self.file = package, file
        self.bound, self.scope, self.function = {}, None, None
        self.several = None
        self.iota = None
        self.generic = False  # Set when a type parameter was named.

    def copy(self):
        found = type(self).__new__(type(self))
        found.__dict__.update(self.__dict__)
        return found

    def bind(self, names):
        found = self.copy()
        found.bound = {**self.bound, **names}
        found.bound.pop("_", None)
        return found

    def error(self, message, pos):
        raise GoError(message, self.file, pos.pos if isinstance(pos, (s.Node, E)) else pos)

    # Names

    def find(self, name, pos):
        if self.scope is not None:
            found = self.scope.find(name)
            if found is not None:
                return found
        if name in self.bound:
            self.generic = True
            return self.bound[name]
        found = self.package.find(name, self.file) or SCOPE.get(name)
        if found is None:
            self.error("undefined: " + name, pos)
        return found

    def qualified(self, node):
        """The object that `package.Name` names, or None for another selector."""
        if not isinstance(node.x, s.Ident):
            return None
        found = None
        if self.scope is not None:
            found = self.scope.find(node.x.name)
        if found is None and node.x.name not in self.bound:
            found = self.package.find(node.x.name, self.file)
        if not isinstance(found, objects.PackageName):
            return None
        target = found.target.names.get(node.name)
        if target is None or not exported(node.name):
            self.error("undefined: " + node.x.name + "." + node.name, node)
        return target

    # Types

    def type(self, node):
        found = self.type_or_none(node)
        if found is None:
            self.error("not a type", node)
        return found

    def constraint(self, node):
        """The interface of a constraint. `[P *T]` stands for `[P interface{ *T }]`."""
        found = self.type(node)
        return found if isinstance(found.underlying, t.Interface) else t.interface((), ((False, found),), False)

    def type_or_none(self, node):
        """The type that an expression names, or None if it is a value."""
        kind = node.__class__
        if kind is s.Ident:
            found = self.find(node.name, node)
            if isinstance(found, t.Type):
                return found
            return self.declared(found, (), node) if isinstance(found, objects.TypeName) else None
        if kind is s.Selector:
            found = self.qualified(node)
            return self.declared(found, (), node) if isinstance(found, objects.TypeName) else None
        if kind is s.Star:
            inner = self.type_or_none(node.x)
            return None if inner is None else t.pointer(inner)
        if kind is s.Paren:
            return self.type_or_none(node.x)
        if kind is s.Index:
            x = node.x
            found = (self.find(x.name, x) if x.__class__ is s.Ident
                     else self.qualified(x) if x.__class__ is s.Selector else None)
            if not isinstance(found, objects.TypeName):
                return None
            return self.declared(found, tuple(self.type(a) for a in node.arguments), node)
        method = _TYPES.get(kind)
        return None if method is None else method(self, node)

    def declared(self, found, arguments, node):
        if len(found.parameters) != len(arguments):
            self.error("got %d arguments but %d type parameters for %s" % (
                len(arguments), len(found.parameters), found.name), node)
        return found.type(arguments)

    def array_type(self, node):
        element = self.type(node.element)
        if node.length is None:
            return t.slice_of(element)
        if node.length == "...":
            self.error("invalid use of [...] array (outside a composite literal)", node)
        length = self.expression(node.length)
        if length.op != "const":
            self.error("invalid array length", node.length)
        value = self.represent(length.x, t.INT, node.length)
        if value < 0:
            self.error("invalid array length", node.length)
        return t.array(value, element)

    def struct_type(self, node):
        fields = []
        for name, written, tag, pos in node.fields_:
            type = self.type(written)
            embedded = name is None
            if embedded:
                inner = written
                while not isinstance(inner, (s.Ident, s.Selector)):
                    inner = inner.x
                name = inner.name
            fields.append(t.Field(name, type, embedded, tag, self.package))
        return t.struct(fields)

    def function_type(self, node):
        parameters, variadic = [], False
        for _, written, _ in node.parameters:
            if isinstance(written, s.Ellipsis):
                variadic = True
                parameters.append(t.slice_of(self.type(written.element)))
            else:
                parameters.append(self.type(written))
        return t.function(parameters, [self.type(written) for _, written, _ in node.results], variadic)

    def interface_type(self, node):
        methods, terms, comparable = {}, None, False
        for name, type in node.methods:
            methods[name, None if exported(name) else self.package] = self.function_type(type)
        for union in node.embedded:
            if len(union) == 1 and not union[0][0]:
                type = self.type(union[0][1])
                under = type.underlying
                if isinstance(under, t.Interface):
                    for name, package, signature in under.methods:
                        if methods.setdefault((name, package), signature) is not signature:
                            self.error("duplicate method " + name, node)
                    comparable = comparable or under.comparable
                    terms = _both(terms, under.terms)
                    continue
                terms = _both(terms, ((False, type),))
                continue
            found = []
            for tilde, written in union:
                type = self.type(written)
                under = type.underlying
                if isinstance(under, t.Interface):
                    if under.terms is None:
                        found = None
                        break
                    found += under.terms
                else:
                    found.append((tilde, type))
            if found is not None:
                terms = _both(terms, tuple(dict.fromkeys(found)))
        return t.interface([(n, p, f) for (n, p), f in methods.items()], terms, comparable)

    def map_type(self, node):
        return t.map_of(self.type(node.key), self.type(node.value))

    def chan_type(self, node):
        return t.chan(node.direction, self.type(node.element))

    # Constants

    def represent(self, value, type, pos):
        try:
            return c.represent(value, type)
        except c.ConstantError as error:
            self.error(str(error), pos)

    def constant(self, value, type, pos):
        return E("const", type, pos, value)

    def constant_declaration(self, node, index):
        """(type, value) of one name of a declaration."""
        if node.values is None or index >= len(node.values):
            self.error("missing init expr for const declaration", node)
        checker = self.copy()
        checker.iota = node.iota
        found = checker.expression(node.values[index])
        if found.op != "const":
            self.error("%s is not constant" % node.names[index].name, node)
        if node.type is not None:
            found = checker.assign(found, checker.type(node.type), node)
        return found.type, found.x

    # Conversions

    def value(self, e):
        """The expression with a type that variables can have."""
        if e.type is None:
            self.error("cannot use generic function without instantiation", e)
        if e.type.untyped:
            if e.type is t.NIL:
                self.error("use of untyped nil", e)
            return self.assign(e, t.DEFAULTS[e.type], e)
        if isinstance(e.type, t.Tuple):
            self.error("%s used as value" % ("no value" if not e.type.elements else "multiple values"), e)
        return e

    def assign(self, e, type, pos=None):
        """The value as one of a type that it can be assigned to (https://go.dev/ref/spec#Assignability)."""
        own = e.type
        if own is type:
            return e
        if own is None:
            return self.infer_from_target(e, type)
        if own.untyped:
            return self.from_untyped(e, type)
        if isinstance(own, t.Tuple):
            self.value(e)
        under, target = own.underlying, type.underlying
        if isinstance(target, t.Interface):
            if type.parameter:
                self.mismatch(e, type)
            missing = lookup.missing_method(own, target)
            if missing is not None:
                self.mismatch(e, type, "missing method " + missing)
            return E("interface", type, e.pos, e)
        if (not own.named or not type.named) and not own.basic | type.basic:
            if under is target:
                return E("same", type, e.pos, e)
            if (isinstance(under, t.Chan) and isinstance(target, t.Chan) and under.direction == "both"
                    and under.element is target.element):
                return E("same", type, e.pos, e)
        self.mismatch(e, type)

    def mismatch(self, e, type, why=""):
        self.error("cannot use value of type %s as %s value%s" % (
            e.type and t.describe(e.type), t.describe(type), why and ": " + why), e)

    def from_untyped(self, e, type):
        target = type.underlying
        if e.type is t.NIL:
            if not t.has_nil(type):
                self.error("cannot use nil as %s value" % t.describe(type), e)
            return E("nil", type, e.pos)
        if isinstance(target, t.Interface):
            return self.assign(self.value(e), type)
        if e.op == "const":
            if not target.basic:
                self.mismatch(e, type)
            return E("const", type, e.pos, self.represent(e.x, type, e))
        return self.retype(e, type)

    def retype(self, e, type):
        """An untyped value that is no constant takes the type of its context."""
        if e.type is t.UNTYPED_BOOL:
            if t.group(type) != "bool":
                self.mismatch(e, type)
            return E(e.op, type, e.pos, e.x, e.y, e.z)
        if not type.underlying.basic:
            self.mismatch(e, type)
        if e.op == "shift":
            if not type.untyped and not t.is_integer(type):
                self.error("invalid operation: shifted operand must be integer", e)
            return E("shift", type, e.pos, self.assign(e.x, type), e.y, e.z)
        if e.op == "binary":
            return E("binary", type, e.pos, self.assign(e.x, type), self.assign(e.y, type), e.z)
        if e.op == "unary":
            return E("unary", type, e.pos, self.assign(e.x, type), None, e.z)
        if e.op == "builtin":
            return E("builtin", type, e.pos, e.x, [self.assign(a, type) for a in e.y], e.z)
        self.error("internal error: untyped " + e.op, e)

    def convert(self, e, type, generic, pos):
        """An explicit conversion (https://go.dev/ref/spec#Conversions)."""
        if e.type is None:
            return self.infer_from_target(e, type)
        target = type.underlying
        if e.op == "const" and target.basic and target is not t.POINTER and e.type is not t.NIL:
            group, value = target.group, e.x
            found = None
            if group == "string" and isinstance(value, int) and not isinstance(value, bool) and t.is_integer(e.type):
                valid = 0 <= value < 0x110000 and not 0xd800 <= value < 0xe000
                found = chr(value if valid else 0xfffd).encode()
            elif isinstance(value, (bytes, bool)) == (group in ("string", "bool")):
                if group in ("int", "uint") and not e.type.untyped and generic:
                    found = None  # The constant can overflow in one of the instances.
                else:
                    if group == "float" and not e.type.untyped:
                        value = c.real(value)
                    try:
                        found = c.represent(value, type)
                    except c.ConstantError as error:
                        if not generic:
                            self.error(str(error), e)
            if found is not None:
                if generic:
                    return E("variable", type, pos, E("const", type, pos, found))
                return E("const", type, pos, found)
        if e.type.untyped:
            if isinstance(target, t.SliceType) and isinstance(e.x, bytes):
                e = self.value(e)
            elif e.type is t.NIL or not target.basic or e.op != "const":
                return self.from_untyped(e, type)
            else:
                e = self.value(e)
        own = e.type
        if own is type:
            return E("same", type, pos, e)
        under = own.underlying
        if isinstance(target, t.Interface):
            return self.assign(e, type)
        if _ignoring_tags(under) is _ignoring_tags(target):
            return E("same", type, pos, e)
        if isinstance(under, t.Pointer) and isinstance(target, t.Pointer) and _ignoring_tags(
                under.element.underlying) is _ignoring_tags(target.element.underlying):
            return E("same", type, pos, e)
        if t.is_numeric(own) and t.is_numeric(type) and ((t.group(own) == "complex") == (t.group(type) == "complex")):
            return E("number", type, pos, e)
        if target is t.STRING and (t.is_integer(own) or under in (t.BYTES, t.RUNES) or _characters(under)):
            return E("text", type, pos, e)
        if under is t.STRING and _characters(target):
            return E("text", type, pos, e)
        if target is t.POINTER and (isinstance(under, t.Pointer) or under is t.UINTPTR):
            return E("same" if isinstance(under, t.Pointer) else "number", type, pos, e)
        if under is t.POINTER and (isinstance(target, t.Pointer) or target is t.UINTPTR):
            return E("same" if isinstance(target, t.Pointer) else "number", type, pos, e)
        if isinstance(under, t.SliceType):
            inner = target.element.underlying if isinstance(target, t.Pointer) else target
            if isinstance(inner, t.Array) and inner.element is under.element:
                found = E("array of", target if isinstance(target, t.Pointer) else t.pointer(target), pos, e)
                return E("same", type, pos, found) if isinstance(target, t.Pointer) else E("deref", type, pos, found)
        return self.assign(e, type)

    # Expressions

    def expression(self, node, results=1, hint=None):
        """`results` is 2 where a second value, whether there is a first one, can be taken."""
        return _EXPRESSIONS[node.__class__](self, node, results) if node.__class__ in _WITH_RESULTS else (
            _EXPRESSIONS[node.__class__](self, node))

    def values(self, nodes, count=None):
        """The values of a list of expressions. A single call can give all of them."""
        if len(nodes) == 1 and count != 1:
            found = self.expression(nodes[0], results=count or 1)
            if isinstance(found.type, t.Tuple) and len(found.type.elements) != 1:
                return found
            return [found]
        return [self.expression(node) for node in nodes]

    def identifier(self, node):
        name = node.name
        found = self.find(name, node)
        if found.__class__ is objects.Local:
            self.capture(found)
            return E("local", found.type, node.pos, found)
        return self.object(found, node)

    def capture(self, variable):
        function = self.function
        while function is not variable.owner:
            if function is None:
                raise GoError("internal error: a variable of another function: " + variable.name, self.file, 0)
            function.captures[variable] = True
            variable.captured = True
            function = function.outer

    def object(self, found, node):
        if isinstance(found, objects.Constant):
            if found.name == "iota" and found.package is None:
                if self.iota is None:
                    self.error("cannot use iota outside constant declaration", node)
                return self.constant(self.iota, t.UNTYPED_INT, node.pos)
            type, value = found.resolve()
            return E("const", type, node.pos, value)
        if isinstance(found, objects.Variable):
            if self.function is not None:
                self.function.root.uses[found] = True
            return E("global", found.type, node.pos, found)
        if isinstance(found, objects.FunctionName):
            return self.function_value(found, (), node)
        if isinstance(found, objects.Builtin):
            return E("builtin", None, node.pos, found.name)
        if isinstance(found, objects.PackageName):
            self.error("use of package " + found.name + " without selector", node)
        self.error("%s is not an expression" % (found if isinstance(found, t.Type) else found.name), node)

    def function_value(self, function, arguments, node):
        if len(arguments) < len(function.parameters):
            return E("generic", None, node.pos, function, arguments)
        return self.instance(function.instance((), arguments), node)

    def instance(self, instance, node):
        self.use(instance)
        return E("function", instance.type, node.pos, instance)

    def use(self, instance):
        if self.function is not None:
            self.function.root.uses[instance] = True

    def number(self, node):
        value, type = c.number(node.text)
        return E("const", type, node.pos, value)

    def string(self, node):
        return E("const", t.UNTYPED_STRING, node.pos, string_bytes(node.text))

    def rune(self, node):
        return E("const", t.UNTYPED_RUNE, node.pos, rune_value(node.text))

    def parenthesized(self, node, results):
        return self.expression(node.x, results)

    def literal(self, node):
        from .statements import Function
        type = self.function_type(node.type)
        function = Function(self, type, node.type, node.pos)
        function.read(node.body)
        return E("literal", type, node.pos, function)

    # Selectors

    def selector(self, node):
        found = self.qualified(node)
        if found is not None:
            return self.object(found, node)
        type = self.type_or_none(node.x) if _can_be_type(node.x) else None
        if type is not None:
            return self.method_expression(type, node)
        x = self.value(self.expression(node.x))
        return self.select(x, node.name, node)

    def select(self, x, name, node):
        found = lookup.lookup(x.type, name, self.package)
        if found is None or found is lookup.AMBIGUOUS:
            self.error("%s%s undefined (type %s has no field or method %s)" % (
                "ambiguous selector " if found is lookup.AMBIGUOUS else "", name, t.describe(x.type), name), node)
        x = self.walk(x, found.path, node.pos)
        if found.field is not None:
            return x
        if found.method is None:
            return E("interface method", found.type, node.pos, x, found.index)
        pointer = isinstance(x.type, t.Pointer)
        if found.method.pointer and not pointer:
            if not addressable(x):
                self.error("cannot call pointer method %s on %s" % (name, t.describe(x.type)), node)
            x = self.address(x, node.pos)
        elif not found.method.pointer and pointer:
            x = E("deref", x.type.element, node.pos, x)
        if found.method.parameters:
            return E("generic", None, node.pos, found.method, (), (x, found.owner.arguments))
        instance = found.method.instance(found.owner.arguments)
        self.use(instance)
        return E("method", instance.type, node.pos, x, instance)

    def walk(self, x, path, pos):
        """The field that a path of numbers leads to."""
        for index in path:
            under = x.type.underlying
            if isinstance(under, t.Pointer):
                x = E("deref", under.element, pos, x)
                under = under.element.underlying
            x = E("field", under.fields[index].type, pos, x, index)
        return x

    def address(self, x, pos):
        self.addressed(x)
        return E("address", t.pointer(x.type), pos, x)

    def addressed(self, x):
        """Somebody gets a pointer to the variable, or to a part of it."""
        while x.op in ("field", "index") and not (x.op == "index" and isinstance(x.x.type.underlying, t.SliceType)):
            x = x.x
        if x.op == "local":
            x.x.addressed = True

    def method_expression(self, type, node):
        found = lookup.lookup(type, node.name, self.package)
        if found is None or found is lookup.AMBIGUOUS or found.field is not None or not lookup.callable_on(type, found):
            self.error("%s undefined (type %s has no method %s)" % (node.name, t.describe(type), node.name), node)
        if found.method is None:
            return self._method_expression(type, found.type, (node.name, self.package, ()), node)
        if found.method.parameters:
            return E("generic", None, node.pos, found.method, (), (None, found.owner.arguments, type, self.package))
        instance = found.method.instance(found.owner.arguments)
        self.use(instance)
        return self._method_expression(type, instance.type, (node.name, self.package, ()), node)

    def _method_expression(self, type, signature, named, node):
        """`named` is the name, the package where it is written, and the type arguments of the method."""
        return E("method expression", with_receiver(type, signature), node.pos, type, named)

    # Operators

    def star(self, node):
        x = self.expression(node.x)
        if x.type is t.NIL:
            self.error("invalid operation: cannot indirect nil", node)
        under = self.value(x).type.underlying
        if not isinstance(under, t.Pointer):
            self.error("invalid operation: cannot indirect value of type " + t.describe(x.type), node)
        return E("deref", under.element, node.pos, x)

    def unary(self, node, results):
        operator = node.operator
        if operator == "&":
            return self.address_of(node)
        x = self.expression(node.x)
        if operator == "<-":
            under = self.value(x).type.underlying
            if not isinstance(under, t.Chan) or under.direction == "send":
                self.error("invalid operation: cannot receive from " + t.describe(x.type), node)
            if results == 2:
                return E("receive", t.tuple_of((under.element, t.UNTYPED_BOOL)), node.pos, x)
            return E("receive", under.element, node.pos, x)
        if x.type is None:
            self.value(x)
        if operator == "!":
            if not t.is_boolean(x.type):
                self.error("invalid operation: operator ! not defined on " + t.describe(x.type), node)
            if x.op == "const":
                return E("const", x.type, node.pos, not x.x)
            return E("not", x.type, node.pos, x)
        if not t.is_numeric(x.type) or operator == "^" and not t.is_integer(x.type) and x.op != "const":
            self.error("invalid operation: operator %s not defined on %s" % (operator, t.describe(x.type)), node)
        if x.op == "const":
            value = x.x
            if operator == "-":
                value = c.binary("-", 0, value, False)
            elif operator == "^":
                value = self.represent(value, t.UNTYPED_INT if x.type.untyped else x.type, node)
                value = value ^ ((1 << x.type.underlying.size * 8) - 1) if t.group(x.type) == "uint" else ~value
            return E("const", x.type, node.pos, self.represent(value, x.type, node))
        return x if operator == "+" else E("unary", x.type, node.pos, x, None, operator)

    def address_of(self, node):
        inner = node.x
        while isinstance(inner, s.Paren):
            inner = inner.x
        x = self.expression(inner)
        if x.op == "composite":
            return E("new", t.pointer(x.type), node.pos, x)
        if not addressable(x):
            self.error("invalid operation: cannot take address of value", node)
        return self.address(x, node.pos)

    def binary(self, node):
        operator = node.operator
        x, y = self.expression(node.x), self.expression(node.y)
        return self.combine(operator, x, y, node)

    def combine(self, operator, x, y, node):
        if operator in ("<<", ">>"):
            return self.shift(operator, x, y, node)
        x, y = self.matched(operator, x, y, node)
        type = x.type
        if operator in COMPARISONS:
            return self.comparison(operator, x, y, node)
        if operator in ("&&", "||"):
            if not t.is_boolean(type):
                self.error("invalid operation: operator %s not defined on %s" % (operator, t.describe(type)), node)
            if x.op == y.op == "const":
                return E("const", type, node.pos, c.binary(operator, x.x, y.x, False))
            return E("logic", type, node.pos, x, y, operator)
        group = t.group(type)
        allowed = {"int": "+-*/%&|^&^", "uint": "+-*/%&|^&^", "float": "+-*/", "complex": "+-*/",
                   "string": "+"}.get(group, "")
        if operator not in allowed:
            if not (x.op == y.op == "const" and type.untyped and operator in "%&|^&^" and isinstance(
                    c.plain(x.x), int) and isinstance(c.plain(y.x), int)):
                self.error("invalid operation: operator %s not defined on %s" % (operator, t.describe(type)), node)
        if operator in "/%" and y.op == "const" and not y.x and group in ("int", "uint"):
            self.error("invalid operation: division by zero", node)
        if x.op == y.op == "const":
            integers = group in ("int", "uint")
            try:
                value = c.binary(operator, x.x, y.x, integers)
            except c.ConstantError as error:
                self.error("invalid operation: " + str(error), node)
            return E("const", type, node.pos, value if group == "string" else self.represent(value, type, node))
        return E("binary", type, node.pos, x, y, operator)

    def matched(self, operator, x, y, node):
        """Both operands with one type."""
        if x.type is None or y.type is None:
            self.value(x if x.type is None else y)
        if x.type is y.type:
            return x, y
        if x.type.untyped and y.type.untyped:
            if x.type is t.NIL or y.type is t.NIL or x.type not in _RANK or y.type not in _RANK:
                self.error("invalid operation: mismatched types %s and %s" % (x.type, y.type), node)
            type = x.type if _RANK[x.type] > _RANK[y.type] else y.type
            return self._untyped(x, type), self._untyped(y, type)
        if x.type.untyped:
            return self.operand(x, y.type), y
        if y.type.untyped:
            return x, self.operand(y, x.type)
        if operator in ("==", "!="):
            if t.is_interface(x.type) and not t.is_interface(y.type) or lookup_assignable(y.type, x.type):
                return x, self.assign(y, x.type)
            return self.assign(x, y.type), y
        self.error("invalid operation: mismatched types %s and %s" % (t.describe(x.type), t.describe(y.type)), node)

    def operand(self, e, type):
        if isinstance(type.underlying, t.Interface) and e.type is not t.NIL:
            return self.assign(self.value(e), type)
        return self.assign(e, type)

    def _untyped(self, e, type):
        if e.type is type:
            return e
        if e.op == "const":
            return E("const", type, e.pos, e.x)
        return self.retype(e, type)

    def comparison(self, operator, x, y, node):
        type = x.type
        if x.op == y.op == "const" and type is not t.NIL:
            return E("const", t.UNTYPED_BOOL, node.pos, c.binary(operator, x.x, y.x, False))
        if operator in ("==", "!="):
            if not t.comparable(type) and "nil" not in (x.op, y.op):
                self.error("invalid operation: cannot compare values of type " + t.describe(type), node)
        elif t.group(type) not in ("int", "uint", "float", "string"):
            self.error("invalid operation: operator %s not defined on %s" % (operator, t.describe(type)), node)
        return E("compare", t.UNTYPED_BOOL, node.pos, x, y, operator)

    def shift(self, operator, x, y, node):
        if y.type is None or x.type is None:
            self.value(x if x.type is None else y)
        if y.op == "const":
            count = self.represent(y.x, t.UINT if y.type.untyped else y.type, node)
            if count < 0:
                self.error("invalid operation: negative shift count", node)
            y = E("const", t.UINT, y.pos, count)
        elif y.type.untyped:
            y = self.assign(y, t.UINT)
        elif not t.is_integer(y.type):
            self.error("invalid operation: shift count must be integer", node)
        if x.op == "const":
            value = c.plain(c.real(x.x)) if not isinstance(x.x, (bytes, bool)) else None
            if not isinstance(value, int) or not x.type.untyped and not t.is_integer(x.type):
                self.error("invalid operation: shifted operand must be integer", node)
            type = x.type if t.is_integer(x.type) else t.UNTYPED_INT
            if y.op == "const":
                if y.x > 100000 and operator == "<<" and value:
                    self.error("constant shift overflow", node)
                value = value << y.x if operator == "<<" else value >> min(y.x, 1 << 20)
                return E("const", type, node.pos, self.represent(value, type, node))
            x = E("const", x.type, x.pos, value)
        elif not t.is_integer(x.type):
            self.error("invalid operation: shifted operand must be integer", node)
        return E("shift", x.type, node.pos, x, y, operator)

    # Parts of values

    def index(self, node, results):
        if _can_be_type(node.x):
            x = node.x
            found = (self.find(x.name, x) if isinstance(x, s.Ident) else
                     self.qualified(x) if isinstance(x, s.Selector) else None)
            if isinstance(found, objects.FunctionName):
                return self.function_value(found, tuple(self.type(a) for a in node.arguments), node)
        x = self.expression(node.x)
        if x.op == "generic":
            arguments = x.y + tuple(self.type(a) for a in node.arguments)
            if len(arguments) < len(x.x.parameters):
                return E("generic", None, node.pos, x.x, arguments, x.z)
            return self.instantiated(x, arguments, node)
        if len(node.arguments) != 1:
            self.error("unexpected comma; expecting ]", node)
        constant = x.op == "const"
        x = self.value(x)
        under = x.type.underlying
        if isinstance(under, t.Map):
            key = self.assign(self.expression(node.arguments[0]), under.key)
            type = t.tuple_of((under.element, t.UNTYPED_BOOL)) if results == 2 else under.element
            return E("map index", type, node.pos, x, key)
        if isinstance(under, t.Pointer) and isinstance(under.element.underlying, t.Array):
            x = E("deref", under.element, node.pos, x)
            under = x.type.underlying
        index = self.index_value(node.arguments[0])
        if under is t.STRING:
            if constant and index.op == "const":
                if index.x >= len(x.x):
                    self.error("invalid argument: index %d out of bounds [0:%d]" % (index.x, len(x.x)), node)
                return E("variable", t.UINT8, node.pos, E("const", t.UINT8, node.pos, x.x[index.x]))
            return E("index", t.UINT8, node.pos, x, index)
        if not isinstance(under, (t.SliceType, t.Array)):
            self.error("invalid operation: cannot index value of type " + t.describe(x.type), node)
        if isinstance(under, t.Array) and index.op == "const" and index.x >= under.length:
            self.error("invalid argument: index %d out of bounds [0:%d]" % (index.x, under.length), node)
        return E("index", under.element, node.pos, x, index)

    def index_value(self, node):
        found = self.expression(node)
        if found.op == "const":
            value = self.represent(found.x, t.INT if found.type.untyped else found.type, node)
            if not isinstance(value, int) or value < 0:
                self.error("invalid argument: index must be a non-negative integer", node)
            return E("const", t.INT, node.pos, value)
        found = self.value(found)
        if not t.is_integer(found.type):
            self.error("invalid argument: index must be integer", node)
        return found

    def slice(self, node):
        x = self.value(self.expression(node.x))
        under = x.type.underlying
        parts = [None if one is None else self.index_value(one) for one in (node.low, node.high, node.max)]
        if isinstance(under, t.Pointer) and isinstance(under.element.underlying, t.Array):
            x = E("deref", under.element, node.pos, x)
            under = x.type.underlying
            type = t.slice_of(under.element)
        elif isinstance(under, t.Array):
            if not addressable(x):
                self.error("invalid operation: slice of unaddressable value", node)
            self.addressed(x)
            type = t.slice_of(under.element)
        elif under is t.STRING or isinstance(under, t.SliceType):
            type = x.type
        else:
            self.error("cannot slice value of type " + t.describe(x.type), node)
        return E("slice", type, node.pos, x, parts)

    def assertion(self, node, results):
        x = self.value(self.expression(node.x))
        if node.type is None:
            self.error("invalid syntax tree: use of .(type) outside type switch", node)
        type = self.type(node.type)
        if not isinstance(x.type.underlying, t.Interface):
            self.error("invalid operation: value of type %s is not an interface" % t.describe(x.type), node)
        self.possible(x, type, node)
        if results == 2:
            return E("assert", t.tuple_of((type, t.UNTYPED_BOOL)), node.pos, x, type)
        return E("assert", type, node.pos, x, type)

    def possible(self, x, type, node):
        """Whether the value in an interface can have the type."""
        if not isinstance(type.underlying, t.Interface):
            missing = lookup.missing_method(type, x.type.underlying)
            if missing is not None:
                self.error("impossible type assertion: %s does not implement %s (missing method %s)" % (
                    t.describe(type), t.describe(x.type), missing), node)

    # Composite literals

    def composite(self, node, type=None):
        if node.type is not None:
            written = node.type
            if isinstance(written, s.ArrayType) and written.length == "...":
                element = self.type(written.element)
                rows, length = self.element_rows(node, element)
                return E("composite", t.array(length, element), node.pos, rows)
            type = self.type(written)
        under = type.underlying
        if isinstance(under, t.Struct):
            return E("composite", type, node.pos, self.struct_rows(node, under, type))
        if isinstance(under, t.Map):
            rows = [(self.element(key, under.key), self.element(value, under.element)) for key, value in node.elements]
            return E("composite", type, node.pos, rows)
        if not isinstance(under, (t.Array, t.SliceType)):
            self.error("invalid composite literal type " + t.describe(type), node)
        rows, length = self.element_rows(node, under.element)
        if isinstance(under, t.Array) and length > under.length:
            self.error("index %d out of bounds" % (length - 1), node)
        return E("composite", type, node.pos, rows, length)

    def element(self, node, type):
        """An element, whose own type can be left out if it is a composite literal."""
        if node is None:
            self.error("missing key in map literal", None)
        if isinstance(node, s.Composite) and node.type is None:
            under = type.underlying
            if isinstance(under, t.Pointer) and not type.named or isinstance(under, t.Pointer):
                return E("new", type, node.pos, self.composite(node, under.element))
            return self.composite(node, type)
        return self.assign(self.expression(node), type, node)

    def element_rows(self, node, element):
        """(index, value) of each element, and how many elements there are at least."""
        rows, at, length = [], 0, 0
        for key, value in node.elements:
            if key is not None:
                index = self.index_value(key)
                if index.op != "const":
                    self.error("index must be non-negative integer constant", key)
                at = index.x
            rows.append((at, self.element(value, element)))
            at += 1
            length = max(length, at)
        return rows, length

    def struct_rows(self, node, under, type):
        fields, rows = under.fields, []
        if node.elements and node.elements[0][0] is None:
            if len(node.elements) != len(fields):
                self.error("too %s values in struct literal of type %s" % (
                    "few" if len(node.elements) < len(fields) else "many", t.describe(type)), node)
            for index, (key, value) in enumerate(node.elements):
                if key is not None:
                    self.error("mixture of field:value and value elements in struct literal", node)
                rows.append((index, self.element(value, fields[index].type)))
            return rows
        for key, value in node.elements:
            if not isinstance(key, s.Ident):
                self.error("mixture of field:value and value elements in struct literal", node)
            index = next((n for n, f in enumerate(fields) if f.name == key.name and (
                exported(f.name) or f.package is self.package)), None)
            if index is None:
                self.error("unknown field %s in struct literal of type %s" % (key.name, t.describe(type)), key)
            rows.append((index, self.element(value, fields[index].type)))
        return rows

    # Calls

    def call(self, node, results):
        written = node.function
        while isinstance(written, s.Paren):
            written = written.x
        if _can_be_type(written) or not isinstance(written, (s.Ident, s.Selector, s.FuncLit, s.Call)):
            before, self.generic = self.generic, False
            type = self.type_or_none(written)
            generic, self.generic = self.generic, before
            if type is not None:
                if len(node.arguments) != 1:
                    self.error("wrong argument count in conversion to " + t.describe(type), node)
                x = self.expression(node.arguments[0])
                if isinstance(x.type, t.Tuple):
                    self.value(x)
                return self.convert(x, type, generic, node.pos)
        function = self.expression(written)
        if function.op == "builtin" and function.type is None:
            from .builtins import call
            return call(self, function.x, node)
        if function.op == "generic":
            function, arguments = self.infer_call(function, node)
        else:
            arguments = None
        type = self.value(function).type.underlying
        if not isinstance(type, t.Function):
            self.error("invalid operation: cannot call non-function of type " + t.describe(function.type), node)
        arguments = self.arguments(type, node, arguments)
        result = type.results[0] if len(type.results) == 1 else t.tuple_of(type.results)
        return E("call", result, node.pos, function, arguments)

    def arguments(self, type, node, given=None):
        """What a call passes for each parameter: a list, or the expression that gives all of them at once."""
        if given is None:
            given = self.values(node.arguments) if node.arguments else []
        parameters, variadic = type.parameters, type.variadic
        if isinstance(given, E):  # f(g()), where g gives several values.
            parts = [E("part", one, node.pos, index) for index, one in enumerate(given.type.elements)]
            return E("parts", None, node.pos, given, self._passed(parts, parameters, variadic, False, node))
        return self._passed(given, parameters, variadic, node.spread, node)

    def _passed(self, given, parameters, variadic, spread, node):
        if spread:
            if not variadic or len(given) != len(parameters):
                self.error("have (...) in a call that does not take it", node)
            return [self.assign(one, type, node) for one, type in zip(given, parameters)]
        fixed = len(parameters) - 1 if variadic else len(parameters)
        if len(given) < fixed or len(given) > fixed and not variadic:
            self.error("%s arguments in call: have %d, want %d" % (
                "not enough" if len(given) < fixed else "too many", len(given), fixed), node)
        found = [self.assign(one, type, node) for one, type in zip(given[:fixed], parameters)]
        if variadic:
            type = parameters[-1]
            rest = [(n, self.assign(one, type.element, node)) for n, one in enumerate(given[fixed:])]
            found.append(E("composite", type, node.pos, rest, len(rest)) if rest else E("nil", type, node.pos))
        return found

    # Generic functions

    def instantiated(self, e, arguments, node):
        """The function that a generic expression names, with all its type arguments."""
        function = e.x
        for parameter, argument in zip(function.parameters, arguments):
            if argument is None:
                self.error("in call to %s, cannot infer %s" % (function.name, parameter[0]), node)
        self.satisfied(function, arguments, node, e.z[1] if e.z is not None else ())
        if e.z is not None:
            instance = function.instance(e.z[1], arguments)
            self.use(instance)
            if e.z[0] is None:
                return self._method_expression(e.z[2], instance.type, (function.name, e.z[3], arguments), node)
            return E("method", instance.type, node.pos, e.z[0], instance)
        return self.instance(function.instance((), arguments), node)

    def satisfied(self, function, arguments, node, receiver=()):
        bound = dict(zip(function.receiver_names, receiver))
        bound.update((p[0], a) for p, a in zip(function.parameters, arguments))
        checker = function.checker().bind(bound)
        for (name, constraint, _), argument in zip(function.parameters, arguments):
            if t.mentions(argument):
                continue
            wanted = checker.constraint(constraint)
            if not lookup.satisfies(argument, wanted):
                self.error("%s does not satisfy %s" % (t.describe(argument), t.describe(wanted)), node)

    def _inference(self, e):
        function = e.x
        receiver = e.z[1] if e.z is not None else ()
        parameters = function.generic_types(receiver)
        found = Inference(parameters)
        for parameter, argument in zip(parameters, e.y):
            found.bound[parameter] = argument
        signature = function.generic_signature(receiver)
        return found, with_receiver(e.z[2], signature) if e.z is not None and e.z[0] is None else signature

    def infer_call(self, e, node):
        inference, signature = self._inference(e)
        given = self.values(node.arguments) if node.arguments else []
        types = given.type.elements if isinstance(given, E) else [one.type for one in given]
        parameters = list(signature.parameters)
        if signature.variadic and not node.spread:
            last = parameters.pop().element
            parameters += [last] * (len(types) - len(parameters))
        if len(parameters) != len(types):
            self.error("wrong number of arguments in call to " + e.x.name, node)
        untyped, functions = {}, []
        for index, (parameter, type) in enumerate(zip(parameters, types)):
            if not t.mentions(parameter):
                continue
            if type is None:
                functions.append((parameter, given[index]))
            elif type.untyped:
                if parameter.parameter and type is not t.NIL:
                    before = untyped.get(parameter)
                    if before is None or _RANK.get(type, 0) > _RANK.get(before, 0):
                        untyped[parameter] = type
            elif not inference.unify(parameter, type, True):
                self.error("type %s of argument does not match %s in call to %s" % (
                    t.describe(type), t.describe(inference.known(parameter)), e.x.name), node)
        for parameter, one in functions:
            self._infer_function(inference, parameter, one)
        if not inference.constraints():
            self.error("in call to %s, type arguments do not satisfy the constraints" % e.x.name, node)
        for parameter, type in untyped.items():
            if inference.bound.get(parameter) is None:
                inference.bound[parameter] = t.DEFAULTS[type]
        inference.constraints()
        for parameter, one in functions:
            self._infer_function(inference, parameter, one)
        return self.instantiated(e, inference.arguments(), node), given

    def _infer_function(self, inference, parameter, e):
        """A generic function is the argument: what one side knows helps the other."""
        inner, signature = self._inference(e)
        both = Inference(inference.parameters + inner.parameters)
        both.bound = {**inner.bound, **inference.bound}
        if both.unify(parameter, signature, True):
            both.constraints()
            found = dict(zip(both.parameters, both.arguments()))
            for one in inference.parameters:
                if inference.bound.get(one) is None and found[one] is not None:
                    inference.bound[one] = found[one]

    def infer_from_target(self, e, type):
        """A generic function that is assigned to a variable with the type of a function."""
        if e.op != "generic":
            self.value(e)
        inference, signature = self._inference(e)
        target = type.underlying
        if not isinstance(target, t.Function) or not inference.unify(signature, target, True):
            self.error("cannot use generic function %s without instantiation" % e.x.name, e)
        inference.constraints()
        return self.assign(self.instantiated(e, inference.arguments(), e), type)


def with_receiver(type, signature):
    """The type of a method expression: the receiver is the first parameter."""
    return t.function((type,) + signature.parameters, signature.results, signature.variadic)


def lookup_assignable(own, type):
    """Whether a value of one type goes to a variable of another without a conversion of constants."""
    under, target = own.underlying, type.underlying
    if isinstance(target, t.Interface):
        return lookup.implements(own, target)
    return under is target and (not own.named or not type.named) or (
        isinstance(under, t.Chan) and isinstance(target, t.Chan) and under.direction == "both"
        and under.element is target.element)


def _characters(type):
    return isinstance(type, t.SliceType) and type.element.underlying in (t.UINT8, t.INT32)


def _ignoring_tags(type):
    if isinstance(type, t.Struct) and any(f.tag for f in type.fields):
        return t.struct([t.Field(f.name, f.type, f.embedded, b"", f.package) for f in type.fields])
    return type


def _both(a, b):
    """The types that two lists of terms admit."""
    if a is None or b is None:
        return b if a is None else a
    found = []
    for tilde, one in a:
        for other_tilde, other in b:
            if one is other:
                found.append((tilde and other_tilde, one))
            elif tilde and other.underlying is one:
                found.append((False, other))
            elif other_tilde and one.underlying is other:
                found.append((False, one))
    return tuple(dict.fromkeys(found))


def _can_be_type(node):
    while isinstance(node, (s.Paren, s.Star)):
        node = node.x
    if isinstance(node, s.Index):
        node = node.x
    if isinstance(node, s.Selector):
        return isinstance(node.x, s.Ident)
    return isinstance(node, (s.Ident, s.ArrayType, s.StructType, s.FuncType, s.InterfaceType, s.MapType, s.ChanType))


_TYPES = {
    s.ArrayType: Checker.array_type, s.StructType: Checker.struct_type, s.FuncType: Checker.function_type,
    s.InterfaceType: Checker.interface_type, s.MapType: Checker.map_type, s.ChanType: Checker.chan_type,
}
_EXPRESSIONS = {
    s.Ident: Checker.identifier, s.Number: Checker.number, s.String: Checker.string, s.Rune: Checker.rune,
    s.Paren: Checker.parenthesized, s.FuncLit: Checker.literal, s.Selector: Checker.selector, s.Star: Checker.star,
    s.Unary: Checker.unary, s.Binary: Checker.binary, s.Index: Checker.index, s.Slice: Checker.slice,
    s.Assert: Checker.assertion, s.Composite: Checker.composite, s.Call: Checker.call,
}
_WITH_RESULTS = frozenset((s.Paren, s.Unary, s.Index, s.Assert, s.Call))


def _not_a_value(checker, node):
    checker.error("a type is not an expression", node)


for _kind in _TYPES:
    _EXPRESSIONS[_kind] = _not_a_value
