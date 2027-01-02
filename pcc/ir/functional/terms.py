"""Terms of the functional middle layer.

Every value is one 64-bit word: a 63-bit integer, a special constant such as
Scheme's `#f` or a Prolog atom, or an owned reference to an object.
Arguments and fields are evaluated from left to right; a language with another
order binds them with `Let` first. Names are strings and may be reused in
inner scopes.
"""
from dataclasses import dataclass, replace


class Term:
    __slots__ = ()


@dataclass(frozen=True, eq=False)
class Var(Term):
    name: str


@dataclass(frozen=True, eq=False)
class Int(Term):
    value: int  # Wrapped to 63 bits.


@dataclass(frozen=True, eq=False)
class Special(Term):
    kind: int  # 0 to 63, chosen by the language.
    payload: int = 0


@dataclass(frozen=True, eq=False)
class Text(Term):
    """Shared by every evaluation, so only a text from an operation may be written."""
    data: bytes


@dataclass(frozen=True, eq=False)
class Float(Term):
    value: float


@dataclass(frozen=True, eq=False)
class Lambda(Term):
    parameters: tuple
    body: Term
    name: str = "function"  # Only for symbols.
    rest: bool = False  # The last parameter takes a list of all further arguments.


@dataclass(frozen=True, eq=False)
class Let(Term):
    name: str
    value: Term
    body: Term


@dataclass(frozen=True, eq=False)
class LetRec(Term):
    """Mutually recursive functions and delayed values."""
    bindings: tuple  # of (name, Lambda or Delay)
    body: Term


@dataclass(frozen=True, eq=False)
class Call(Term):
    function: Term
    arguments: tuple
    count: int = 0  # Set by lifting when the last argument holds several.


@dataclass(frozen=True, eq=False)
class Spread(Term):
    """Call a function with the elements of a list, see `Program.pair`."""
    function: Term
    list: Term


@dataclass(frozen=True, eq=False)
class Capture(Term):
    """Evaluate `body` with `name` bound to a function that continues here.

    The function takes one value and never returns. It can be called again
    after the term has a result, and any number of times.
    """
    name: str
    body: Term


@dataclass(frozen=True, eq=False)
class Steps(Term):
    """Evaluate `body` up to its next `Suspend` or its end.

    The result is an object with the tag `suspended` and the fields value and
    function, or one with the tag `finished` and the value of the body. The
    function takes what the `Suspend` evaluates to, goes on from there, and its
    result is the next such object. It is called once at most.
    """
    body: Term
    suspended: int
    finished: int


@dataclass(frozen=True, eq=False)
class Suspend(Term):
    """Leave the nearest `Steps` around with a value, until its function is called.

    It can stand in the body itself or in a local function that the body only
    calls, such as one of its loops.
    """
    value: Term


@dataclass(frozen=True, eq=False)
class Make(Term):
    """A new object with a tag of the language, at least zero."""
    tag: int
    fields: tuple


@dataclass(frozen=True, eq=False)
class Field(Term):
    value: Term
    index: int


@dataclass(frozen=True, eq=False)
class If(Term):
    """The test is an integer; zero selects `no`."""
    test: Term
    yes: Term
    no: Term


@dataclass(frozen=True, eq=False)
class Switch(Term):
    """Choose by the subject, which stays available to the cases.

    A key is ("int", n), ("special", kind, payload) or ("tag", tag). A missing
    default claims that the keys cover every value.
    """
    subject: Term
    cases: tuple  # of (key, term)
    default: Term | None = None


@dataclass(frozen=True, eq=False)
class Join(Term):
    """`handler` runs with the arguments of any `Jump` reached in tail position of `body`."""
    name: str
    parameters: tuple
    handler: Term
    body: Term


@dataclass(frozen=True, eq=False)
class Jump(Term):
    name: str
    arguments: tuple = ()


@dataclass(frozen=True, eq=False)
class Primitive(Term):
    name: str
    arguments: tuple


@dataclass(frozen=True, eq=False)
class Delay(Term):
    """A suspended computation. `Force` runs it at most once."""
    body: Term


@dataclass(frozen=True, eq=False)
class Force(Term):
    value: Term


@dataclass(frozen=True, eq=False)
class Stop(Term):
    """Write a message to standard error and end the process."""
    message: bytes
    status: int = 2


@dataclass(frozen=True, eq=False)
class Raise(Term):
    """Leave every function up to the nearest `Try`, which receives the value."""
    value: Term


@dataclass(frozen=True, eq=False)
class Try(Term):
    """Evaluate `body`. A raised value runs `handler` as `error`.

    `success`, when given, runs with the result as `value`, outside the
    protection. Handler and success are in tail position, the body is not.
    """
    body: Term
    error: str
    handler: Term
    value: str = "value"
    success: Term | None = None


@dataclass(frozen=True, eq=False)
class Global(Term):
    """A top-level value or function of the program."""
    name: str


@dataclass(frozen=True, eq=False)
class Direct(Term):
    """Made by lifting: a call of a known function with all its parameters."""
    symbol: str
    arguments: tuple


@dataclass(frozen=True, eq=False)
class Closure(Term):
    """Made by lifting: a function value, or with `delayed` a suspension."""
    symbol: str
    captures: tuple  # of names
    delayed: bool = False


class Hole(Term):
    """A place that inference fills before the program is lowered.

    The best operation can depend on a type that is known only later, such as
    the comparison of two values that turn out to be integers.
    """
    __slots__ = ("term",)

    def __init__(self, term=None):
        self.term = term


@dataclass(frozen=True)
class Program:
    """Top-level definitions, evaluated in order.

    `definitions` holds (name, term). A Lambda becomes a known function that
    every definition can call. Any other term is evaluated in its place; a name
    of None drops the result.

    With `curried`, a call with fewer arguments than parameters gives a function
    of the rest, and one with more applies the result. Otherwise a wrong count
    stops the program with `arity_message`.

    `uncaught` names the definition that gets a value which nothing caught. It
    reports the value; the program then ends with `failure_status`.

    `pair` and `empty` describe the lists that hold a variable number of
    arguments. A language without them needs neither. Such functions and
    `Spread` exist only without `curried`.
    """
    definitions: tuple
    curried: bool = False
    pair: int = 0  # The tag of a list's pairs, whose fields are an element and the rest.
    empty: Term = Int(0)  # The empty list, a constant.
    arity_message: bytes = b"wrong number of arguments\n"
    call_message: bytes = b"the called value is not a function\n"
    loop_message: bytes = b"a value depends on itself\n"
    failure_status: int = 2
    uncaught: str | None = None


_FIXED = {
    Field: ("value",), If: ("test", "yes", "no"), Force: ("value",), Delay: ("body",),
    Call: ("function", "arguments"), Make: ("fields",), Jump: ("arguments",), Primitive: ("arguments",),
    Direct: ("arguments",), Raise: ("value",), Spread: ("function", "list"), Steps: ("body",), Suspend: ("value",),
}


def subterms(term):
    """The operands of a term that binds nothing, in evaluation order."""
    result = []
    for name in _FIXED.get(type(term), ()):
        value = getattr(term, name)
        if isinstance(value, tuple):
            result.extend(value)
        else:
            result.append(value)
    if isinstance(term, Switch):
        result.append(term.subject)
        result.extend(body for _, body in term.cases)
        if term.default is not None:
            result.append(term.default)
    return result


def parts(term):
    """Every direct subterm, also of a term that binds names."""
    if isinstance(term, Hole):
        return [term.term]
    if isinstance(term, Let):
        return [term.value, term.body]
    if isinstance(term, LetRec):
        return [value for _, value in term.bindings] + [term.body]
    if isinstance(term, (Lambda, Capture)):
        return [term.body]
    if isinstance(term, Join):
        return [term.handler, term.body]
    if isinstance(term, Try):
        return [term.body, term.handler] + ([] if term.success is None else [term.success])
    return subterms(term)


def rebuild(term, change):
    """The term with `change` applied to every direct subterm."""
    if isinstance(term, Hole):
        return change(term.term)
    if isinstance(term, Let):
        return Let(term.name, change(term.value), change(term.body))
    if isinstance(term, LetRec):
        return LetRec(tuple((name, change(value)) for name, value in term.bindings), change(term.body))
    if isinstance(term, Lambda):
        return Lambda(term.parameters, change(term.body), term.name, term.rest)
    if isinstance(term, Capture):
        return Capture(term.name, change(term.body))
    if isinstance(term, Join):
        return Join(term.name, term.parameters, change(term.handler), change(term.body))
    if isinstance(term, Try):
        return Try(change(term.body), term.error, change(term.handler), term.value,
                   None if term.success is None else change(term.success))
    if isinstance(term, Switch):
        return Switch(change(term.subject), tuple((key, change(body)) for key, body in term.cases),
                      None if term.default is None else change(term.default))
    fields = {}
    for name in _FIXED.get(type(term), ()):
        value = getattr(term, name)
        fields[name] = tuple(change(item) for item in value) if isinstance(value, tuple) else change(value)
    return replace(term, **fields) if fields else term


def inert(term):
    """Whether evaluating the term has no effect but its value."""
    return isinstance(term, (Lambda, Text, Float, Int, Special, Delay)) or (
        isinstance(term, Make) and all(inert(item) for item in term.fields))


def reachable(program):
    """The definitions that can matter. A function or constant that nothing mentions is left out."""
    unforced = {name: term for name, term in program.definitions if name is not None and inert(term)}
    pending = [term for name, term in program.definitions if name not in unforced]
    if program.uncaught is not None:
        pending.append(Global(program.uncaught))
    used = set()
    while pending:
        term = pending.pop()
        if isinstance(term, Global) and term.name in unforced and term.name not in used:
            used.add(term.name)
            pending.append(unforced[term.name])
        pending.extend(parts(term))
    return tuple(item for item in program.definitions if item[0] not in unforced or item[0] in used)


class FreeNames:
    """Free variables of terms, computed once per term object.

    A jump contributes the marker of its join point, `("join", name)`.
    """

    def __init__(self):
        self.known = {}
        self.kept = []  # The keys are identities, so the terms must stay alive.

    def of(self, term):
        found = self.known.get(id(term))
        if found is None:
            # A long chain of bindings is walked without recursion.
            chain = []
            while type(term) in (Let, LetRec) and id(term) not in self.known:
                chain.append(term)
                term = term.body
            found = self.known.get(id(term))
            if found is None:
                found = self._remember(term, self._compute(term))
            for item in reversed(chain):
                if isinstance(item, Let):
                    found = self._remember(item, self.of(item.value) | (found - {item.name}))
                else:
                    names = frozenset(name for name, _ in item.bindings)
                    for _, value in item.bindings:
                        found = found | self.of(value)
                    found = self._remember(item, found - names)
        return found

    def _remember(self, term, names):
        self.known[id(term)] = names
        self.kept.append(term)
        return names

    def _compute(self, term):
        if isinstance(term, Var):
            return frozenset((term.name,))
        if isinstance(term, Hole):
            return self.of(term.term)
        if isinstance(term, Closure):
            return frozenset(term.captures)
        if isinstance(term, Lambda):
            return self.of(term.body) - frozenset(term.parameters)
        if isinstance(term, Capture):
            return self.of(term.body) - {term.name}
        if isinstance(term, Join):
            handler = self.of(term.handler) - frozenset(term.parameters)
            return handler | (self.of(term.body) - {("join", term.name)})
        if isinstance(term, Try):
            names = self.of(term.body) | (self.of(term.handler) - {term.error})
            return names if term.success is None else names | (self.of(term.success) - {term.value})
        names = frozenset()
        for item in subterms(term):
            names = names | self.of(item)
        return names | {("join", term.name)} if isinstance(term, Jump) else names
