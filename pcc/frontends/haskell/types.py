"""Types, classes and instances, and the reading of written types.

A type is a variable, a constant or an application of one type to one other,
so `m a` unifies with `Maybe Int`. The name of a constant is unique in the
program: its module and its name.
"""
from collections import defaultdict
from dataclasses import dataclass, field

from ..inference import Constructed, Variable, prune, replace, variables_of
from ..source_tree import Node, SourceError

APPLICATION = ""


def unsupported(node, what, code):
    return SourceError(getattr(node, "position", node), f"{what} is not supported yet",
                       code="haskell.unsupported." + code)


def constant(name):
    return Constructed(name)


def applied(head, *arguments):
    for argument in arguments:
        head = Constructed(APPLICATION, (head, argument))
    return head


ARROW, LIST, UNIT = constant("->"), constant("[]"), constant("()")
CHAR, INT, INTEGER, DOUBLE, FLOAT, BOOL = (
    constant("Prelude." + name) for name in ("Char", "Int", "Integer", "Double", "Float", "Bool"))


def function(parameter, result):
    return applied(ARROW, parameter, result)


def functions(parameters, result):
    for parameter in reversed(parameters):
        result = function(parameter, result)
    return result


def list_of(item):
    return applied(LIST, item)


def tuple_of(items):
    return applied(constant("(" + "," * (len(items) - 1) + ")"), *items)


def unboxed_of(items):
    """Several results at once. Those of the type `State#` have no place in the value."""
    return applied(constant("(#" + "," * (len(items) - 1) + "#)"), *items)


STRING = list_of(CHAR)
STATE = "Prelude.State#"  # The state of the world: a token that orders effects.


def spine(type_):
    """(head, arguments) of an application."""
    arguments = []
    type_ = prune(type_)
    while isinstance(type_, Constructed) and type_.name == APPLICATION:
        arguments.append(type_.arguments[1])
        type_ = prune(type_.arguments[0])
    return type_, arguments[::-1]


def is_state(type_):
    return getattr(spine(type_)[0], "name", None) == STATE


def quantified(variables, context, type_):
    """`forall variables. context => type` as a type, whose bound variables are numbered constants.

    The number of nested ones tells inner variables from outer ones, so equal types have equal forms.
    """
    parts, height = [type_, *(item for _, types in context for item in types)], 1
    pending = list(parts)
    while pending:
        item = prune(pending.pop())
        if isinstance(item, Constructed):
            if item.name[0:1] == ("forall",) and len(item.name) > 1:
                height = max(height, item.name[1] + 1)
            pending.extend(item.arguments)
    mapping = {item: Constructed(("bound", height, index)) for index, item in enumerate(variables)}
    name = ("forall", height, len(mapping), tuple((klass, len(types)) for klass, types in context))
    return Constructed(name, tuple(replace(item, mapping) for item in parts))


def is_bound(type_):
    """Whether the type mentions a variable of a quantifier around it."""
    type_ = prune(type_)
    return isinstance(type_, Constructed) and (type_.name[0:1] == ("bound",) or any(map(is_bound, type_.arguments)))


def is_quantified(type_):
    type_ = prune(type_)
    return isinstance(type_, Constructed) and type(type_.name) is tuple and type_.name[0] == "forall" \
        and len(type_.name) > 1


def instantiated(type_, fresh):
    """(context, type) of a quantified type with `fresh()` for each variable."""
    type_ = prune(type_)
    _, height, count, classes = type_.name
    given = {("bound", height, index): fresh() for index in range(count)}

    def visit(item):
        item = prune(item)
        if isinstance(item, Variable):
            return item
        if item.name in given:
            return given[item.name]
        return Constructed(item.name, tuple(map(visit, item.arguments))) if item.arguments else item
    body, *parts = map(visit, type_.arguments)
    context = []
    for klass, size in classes:
        context.append((klass, tuple(parts[:size])))
        del parts[:size]
    return tuple(context), body


def same(left, right):
    """Whether two types are equal as they stand."""
    left, right = prune(left), prune(right)
    if left is right:
        return True
    return isinstance(left, Constructed) and isinstance(right, Constructed) and left.name == right.name \
        and len(left.arguments) == len(right.arguments) and all(map(same, left.arguments, right.arguments))


def match(pattern, type_, found):
    """Bind the variables of `pattern` so that it equals the type.

    None: the answer depends on a variable of the type that is still open.
    """
    pattern, type_ = prune(pattern), prune(type_)
    if isinstance(pattern, Variable):
        if pattern not in found:
            found[pattern] = type_
            return True
        if same(found[pattern], type_):
            return True
        return None if open_variables(found[pattern]) or open_variables(type_) else False
    if isinstance(type_, Variable):
        return None
    if pattern.name != type_.name or len(pattern.arguments) != len(type_.arguments):
        return False
    result = True
    for left, right in zip(pattern.arguments, type_.arguments):
        answer = match(left, right, found)
        if answer is False:
            return False
        if answer is None:
            result = None
    return result


def open_variables(type_):
    return variables_of(type_)


@dataclass(eq=False)
class Polymorphic:
    """`forall variables. context => type`"""
    variables: tuple
    context: tuple  # of (Class, types)
    type: object


@dataclass(eq=False)
class ConstructorInfo:
    name: str
    data: object
    index: int  # Among the constructors of the type.
    key: tuple  # ("int", n) without fields, else ("tag", n).
    variables: tuple  # Those of the type, then existential ones.
    context: tuple
    parameters: tuple  # Types of the fields.
    result: object
    strict: tuple
    fields: tuple = ()  # Names, if written as a record.
    equalities: tuple = ()  # Pairs of types that a value of this constructor proves equal.
    newtype: bool = False
    short: str = ""  # Without the module.
    fixity: tuple | None = None

    @property
    def arity(self):
        return len(self.parameters)


@dataclass(eq=False)
class DataType:
    name: str
    parameters: tuple = ()  # Variables.
    constructors: list = field(default_factory=list)


@dataclass(eq=False)
class Synonym:
    name: str
    parameters: tuple
    type: object


@dataclass(eq=False)
class Class:
    name: str
    parameters: tuple  # Variables.
    supers: tuple = ()  # of (Class, types)
    methods: dict = field(default_factory=dict)  # name: (index, Polymorphic)
    defaults: dict = field(default_factory=dict)  # name: the function that takes the dictionary.
    dependencies: tuple = ()  # of (indexes that determine, indexes determined)
    instances: list = field(default_factory=list)
    order: list = field(default_factory=list)  # Method names.
    signatures: dict = field(default_factory=dict)  # name: the type of its default method, when that has its own.
    names: tuple = ()  # The parameters as they are written.
    families: dict = field(default_factory=dict)  # An associated type family: its default equation or None.
    family: tuple | None = None  # For a type family: its parameters as they are written.
    closed: bool = False  # A family whose equations are tried in order.

    def super_index(self, index):
        return len(self.order) + index


@dataclass(eq=False)
class Implication:
    """`forall m. Monad m => Monad (t m)`, in the place of a class.

    Its types are those of the outer variables, here `t`. Its dictionary is a
    function from the dictionaries of the context to the one of the class.
    """
    parameters: tuple
    variables: tuple
    context: tuple
    klass: Class
    types: tuple
    supers: tuple = ()
    dependencies: tuple = ()
    family: tuple | None = None
    closed: bool = False

    @property
    def name(self):
        return self.klass.name


@dataclass(eq=False)
class Instance:
    klass: Class
    variables: tuple
    context: tuple
    types: tuple
    name: str
    methods: dict = field(default_factory=dict)  # Method index: name of the function.
    reuse: tuple | None = None  # The types whose methods these are, for a newtype.
    equalities: tuple = ()  # Pairs of types that must be equal where the instance is used.
    position: object = "an instance"

    def context_index(self, index):
        return len(self.klass.order) + len(self.klass.supers) + index


def default_type(klass, name):
    """The type of a default method, as a function of the dictionary."""
    scheme = klass.signatures.get(name) or klass.methods[name][1]
    return Polymorphic((*klass.parameters, *scheme.variables), ((klass, klass.parameters), *scheme.context), scheme.type)


def text_of(type_, names=None, level=0):
    """A type as a message shows it."""
    names = {} if names is None else names
    head, arguments = spine(type_)
    if isinstance(head, Variable):
        text = names.setdefault(head, "t" + str(len(names)))
    elif isinstance(head.name, tuple):
        text = head.name[0].split(".")[0]
    else:
        text = head.name.rsplit(".", 1)[-1] if head.name[-1] != "." else head.name
        if text == "->" and len(arguments) == 2:
            text = text_of(arguments[0], names, 1) + " -> " + text_of(arguments[1], names)
            return "(" + text + ")" if level else text
        if text == "[]" and len(arguments) == 1:
            return "[" + text_of(arguments[0], names) + "]"
        if text[:2] == "(," and len(arguments) == len(text) - 1:
            return "(" + ", ".join(text_of(item, names) for item in arguments) + ")"
        if text[:3] == "(#," and len(arguments) == len(text) - 3:
            return "(# " + ", ".join(text_of(item, names) for item in arguments) + " #)"
    if not arguments:
        return text
    text = " ".join([text, *(text_of(item, names, 2) for item in arguments)])
    return "(" + text + ")" if level > 1 else text


class TypeReader:
    """Written types to types. `variables` maps the type variables in scope.

    A `defaultdict` gives unknown types to the names and the holes of a partial signature.
    """

    def __init__(self, inference):
        self.inference = inference
        self.families = {}  # The type families, by the names of their constants.
        self.equal = None  # The class of `a ~ b`.

    def settled(self, type_, fresh, context, node):
        """The type with a variable for each use of a type family. `context` gets what is known about it."""
        if not self.families:
            return type_

        def visit(item):
            head, arguments = spine(item)
            if isinstance(head, Variable):
                return applied(head, *map(visit, arguments)) if arguments else item
            found = self.families.get(head.name)
            if found is None:
                if head.arguments:
                    head = Constructed(head.name, tuple(map(visit, head.arguments)))
                return applied(head, *map(visit, arguments)) if arguments else head
            count = len(found.family)
            arguments = list(map(visit, arguments))
            if len(arguments) < count:
                raise SourceError(node.position, f"the type family {text_of(head)} needs {count} arguments")
            if any(is_bound(argument) for argument in arguments):
                raise unsupported(node, "a type family of a variable of an inner forall", "quantified-family")
            for klass, types in context:
                if klass is found and all(map(same, types, arguments[:count])):
                    return applied(types[-1], *arguments[count:])
            result = fresh()
            context.append((found, (*arguments[:count], result)))
            return applied(result, *arguments[count:])
        return visit(type_)

    def settled_context(self, constraints, fresh, context, node):
        """Constraints without uses of type families. What is known about these goes to `context`."""
        return tuple((klass, tuple(self.settled(item, fresh, context, node) for item in types))
                     for klass, types in constraints)

    def read(self, node, scope, variables):
        kind = node.kind
        read = lambda item: self.read(item, scope, variables)
        if kind == "var" or kind == "operator" and node.value in variables:
            if node.value not in variables and not isinstance(variables, defaultdict):
                raise SourceError(node.position, f"the type variable {node.value} is not in scope")
            return variables[node.value]
        if kind == "con":
            return UNIT if node.value == "(##)" else self.synonym(node, (), scope)
        if kind == "apply" or kind == "type-operation":
            if kind == "apply":
                head, arguments = node.children[0], [read(item) for item in node.children[1:]]
            else:
                left, head, right = node.children
                arguments = [read(left), read(right)]
            while head.kind in ("paren", "apply"):
                if head.kind == "apply":
                    arguments = [read(item) for item in head.children[1:]] + arguments
                head = head.children[0]
            if head.kind in ("con", "operator") and head.value not in variables:
                return self.synonym(head, arguments, scope)
            return applied(read(head), *arguments)
        if kind == "function":
            if len(node.children) != 2:
                raise unsupported(node, "a linear function type", "linear-types")
            return self.arrow(*map(read, node.children))
        if kind == "list-type":
            return list_of(read(node.children[0])) if node.children else LIST
        if kind == "tuple" or kind == "unboxed-tuple" and len(node.children) > 1:
            return (tuple_of if kind == "tuple" else unboxed_of)([read(item) for item in node.children])
        if kind in ("paren", "strict", "lazy", "unpack", "no-unpack", "kinded", "unboxed-tuple"):
            return read(node.children[0])
        if kind == "star":
            return UNIT
        if kind == "promoted":
            return self.promoted(node.children[0], scope, variables)
        if kind in ("integer", "string"):
            return constant(f"{node.value!r}")
        if kind in ("forall", "qualified"):
            polymorphic, _ = self.signature(node, scope, variables)
            return quantified(polymorphic.variables, polymorphic.context, polymorphic.type) \
                if polymorphic.variables or polymorphic.context else polymorphic.type
        if kind == "wildcard" and isinstance(variables, defaultdict):
            return variables.default_factory()
        raise unsupported(node, "this form of type", "type-" + kind)

    def arrow(self, parameter, result):
        """A function type. A quantifier of the result moves to the front of the whole type."""
        if not is_quantified(result):
            return function(parameter, result)
        variables = []

        def fresh():
            variables.append(self.inference.fresh())
            return variables[-1]
        context, body = instantiated(result, fresh)
        return quantified(variables, context, function(parameter, body))

    def synonym(self, node, arguments, scope):
        found = scope.find("types", node.value)
        if found is None and scope.find("values", node.value):
            return applied(constant("'" + scope.value(node.value, node).name), *arguments)
        found = scope.type(node.value, node)
        if not isinstance(found, Synonym):
            if isinstance(found, Class) and found.family is None:
                raise SourceError(node.position, f"the class {node.value} is used as a type")
            return applied(constant(found.name), *arguments)
        if len(arguments) < len(found.parameters):
            raise SourceError(node.position, f"the type synonym {node.value} needs {len(found.parameters)} arguments")
        count = len(found.parameters)
        return applied(replace(found.type, dict(zip(found.parameters, arguments))), *arguments[count:])

    def promoted(self, node, scope, variables):
        """A constructor or a list as a type."""
        if node.kind in ("con", "operator"):
            return constant("'" + scope.value(node.value, node).name)
        if node.kind in ("list", "list-type"):
            result = constant("'[]")
            for item in reversed(node.children):
                result = applied(constant("':"), self.read(item, scope, variables), result)
            return result
        raise unsupported(node, "this form of promoted type", "type-promoted")

    @staticmethod
    def names(node, bound=()):
        """The type variables that a written type mentions, without those of an inner forall."""
        found, pending = {}, [(node, frozenset(bound))]
        while pending:
            item, hidden = pending.pop()
            if (item.kind == "var" or item.kind == "operator" and item.value[0].islower()) and item.value not in hidden:
                found.setdefault(item.value)
            if item.kind == "forall":
                hidden = hidden | {name.value for name in item.children[0].children}
                pending.append((item.children[1], hidden))
                continue
            pending.extend((child, hidden) for child in reversed(item.children))
        return tuple(found)

    def constraints(self, node, scope, variables, equalities=None):
        """The context `(C a, D b)` as pairs of a class and its types. `a ~ b` goes to `equalities`."""
        result = []
        for item in node.children:
            while item.kind == "paren":
                item = item.children[0]
            if item.kind == "tuple" or item.kind == "context":
                result.extend(self.constraints(item, scope, variables, equalities))
                continue
            if item.kind == "con" and item.value == "()":
                continue
            if item.kind == "type-operation" and item.children[1].value == "~":
                pair = self.read(item.children[0], scope, variables), self.read(item.children[2], scope, variables)
                if equalities is None:
                    result.append((self.equal, pair))
                else:
                    equalities.append(pair)
                continue
            if item.kind in ("forall", "qualified"):
                result.append(self.implication(item, scope, variables))
                continue
            head, arguments = (item.children[0], item.children[1:]) if item.kind == "apply" else (item, ())
            if "implicit" in head.kind:
                raise unsupported(item, "an implicit parameter", "implicit-parameter")
            klass = scope.type(head.value, head) if head.kind == "con" else None
            if isinstance(klass, Synonym):
                raise unsupported(item, "a constraint synonym", "constraint-kinds")
            if not isinstance(klass, Class):
                raise SourceError(item.position, "a class was expected")
            if len(arguments) != len(klass.parameters):
                raise SourceError(item.position, f"the class {head.value} takes {len(klass.parameters)} types")
            result.append((klass, tuple(self.read(argument, scope, variables) for argument in arguments)))
        return tuple(result)

    def implication(self, node, scope, variables):
        names, contexts, body = self.opened(node)
        inside = {**variables, **{name: Variable(1) for name in names or ()}}
        context = tuple(item for part in contexts for item in self.constraints(part, scope, inside))
        (klass, types), = self.constraints(Node("context", body.position, None, [body]), scope, inside)
        bound = tuple(inside[name] for name in names or ())
        written = [type_ for pair in ((klass, types), *context) for type_ in pair[1]]
        outer = dict.fromkeys(item for type_ in written for item in variables_of(type_))
        outer = tuple(item for item in outer if item not in bound)
        return Implication(outer, bound, context, klass, types), outer

    @staticmethod
    def opened(node):
        """(names of an outer forall or None, contexts, the rest)."""
        names, contexts = None, []
        while True:
            if node.kind == "paren" and node.children[0].kind in ("forall", "qualified", "paren"):
                node = node.children[0]
            elif node.kind == "forall" and names is None:
                names = [binder.value for binder in node.children[0].children]
                node = node.children[1]
            elif node.kind == "qualified":
                contexts.append(node.children[0])
                node = node.children[1]
            else:
                return names, contexts, node

    def signature(self, node, scope, outer=None):
        """(Polymorphic, {name: variable} of an explicit forall). `outer` holds scoped variables."""
        outer = dict(outer or {})
        explicit, contexts, body = self.opened(node)
        names = self.names(node, outer) if explicit is None else explicit
        if explicit is not None and contexts:  # In `C a => forall b. …`, nothing binds a.
            while node.kind == "paren":
                node = node.children[0]
            if node.kind == "qualified":
                names = list(dict.fromkeys([*self.names(node, outer), *explicit]))
        self.inference.enter()
        own = {name: self.inference.fresh() for name in names}
        self.inference.leave()
        variables = {**outer, **own}
        context = tuple(item for part in contexts for item in self.constraints(part, scope, variables))
        type_, quantifiers, known = self.read(body, scope, variables), list(own.values()), []

        def fresh():
            self.inference.enter()
            quantifiers.append(self.inference.fresh())
            self.inference.leave()
            return quantifiers[-1]
        while is_quantified(type_):
            further, type_ = instantiated(type_, fresh)
            context += further
        type_ = self.settled(type_, fresh, known, node)
        context = self.settled_context(context, fresh, known, node)
        context = (*known, *context)
        return Polymorphic(tuple(quantifiers), context, type_), own if explicit is not None else {}
