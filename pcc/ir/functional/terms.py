"""Terms of the functional middle layer.

Every value is one 64-bit word: a 63-bit integer, a special constant such as
Scheme's `#f` or a Prolog atom, or an owned handle of a managed object.
Arguments and fields are evaluated from left to right; a language with another
order binds them with `Let` first. Names are strings and may be reused in
inner scopes.
"""
from dataclasses import dataclass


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
    data: bytes


@dataclass(frozen=True, eq=False)
class Float(Term):
    value: float


@dataclass(frozen=True, eq=False)
class Lambda(Term):
    parameters: tuple
    body: Term
    name: str = "function"  # Only for symbols.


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


@dataclass(frozen=True)
class Program:
    """Top-level definitions, evaluated in order.

    `definitions` holds (name, term). A Lambda becomes a known function that
    every definition can call. Any other term is evaluated in its place; a name
    of None drops the result.

    With `curried`, a call with fewer arguments than parameters gives a function
    of the rest, and one with more applies the result. Otherwise a wrong count
    stops the program with `arity_message`.
    """
    definitions: tuple
    curried: bool = False
    arity_message: bytes = b"wrong number of arguments\n"
    call_message: bytes = b"the called value is not a function\n"
    loop_message: bytes = b"a value depends on itself\n"
    failure_status: int = 2


_FIXED = {
    Field: ("value",), If: ("test", "yes", "no"), Force: ("value",), Delay: ("body",),
    Call: ("function", "arguments"), Make: ("fields",), Jump: ("arguments",), Primitive: ("arguments",),
    Direct: ("arguments",),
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
        if isinstance(term, Closure):
            return frozenset(term.captures)
        if isinstance(term, Lambda):
            return self.of(term.body) - frozenset(term.parameters)
        if isinstance(term, Join):
            handler = self.of(term.handler) - frozenset(term.parameters)
            return handler | (self.of(term.body) - {("join", term.name)})
        names = frozenset()
        for item in subterms(term):
            names = names | self.of(item)
        return names | {("join", term.name)} if isinstance(term, Jump) else names
