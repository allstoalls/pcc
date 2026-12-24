"""The checked program: Haskell without names to look up, types or syntax sugar.

Every local name is unique. Evaluation is still lazy here; `lowering` decides
what is computed early. `Fall` leaves the innermost clause for the next one.
"""
from dataclasses import dataclass


class Core:
    __slots__ = ()


@dataclass(frozen=True, eq=False)
class Variable(Core):
    name: str


@dataclass(frozen=True, eq=False)
class Named(Core):
    """A top-level value of some module."""
    name: str


@dataclass(frozen=True, eq=False)
class Number(Core):
    value: int  # A machine integer or the code of a character.


@dataclass(frozen=True, eq=False)
class Literal(Core):
    """A number of the source. Its type is known when lowering begins."""
    value: object  # An int, or the triple of a fraction.
    type: object
    convert: Core  # `fromInteger` or `fromRational` at the type.


@dataclass(frozen=True, eq=False)
class String(Core):
    text: str


@dataclass(frozen=True, eq=False)
class Bytes(Core):
    """The address of constant bytes, which a zero byte follows."""
    data: bytes


@dataclass(frozen=True, eq=False)
class Apply(Core):
    function: Core
    arguments: tuple


@dataclass(frozen=True, eq=False)
class Abstraction(Core):
    parameters: tuple
    body: Core


@dataclass(frozen=True, eq=False)
class Bindings(Core):
    """One group of mutually recursive values."""
    values: tuple  # of (name, Core)
    body: Core


@dataclass(frozen=True, eq=False)
class Test(Core):
    condition: Core
    yes: Core
    no: Core


@dataclass(frozen=True, eq=False)
class Match(Core):
    """The body of the first clause whose patterns match, else what `Fall` means outside."""
    subjects: tuple
    clauses: tuple  # of (patterns, Core)


@dataclass(frozen=True, eq=False)
class Fall(Core):
    pass


@dataclass(frozen=True, eq=False)
class Choice(Core):
    """`first`, and `second` when it falls."""
    first: Core
    second: Core


@dataclass(frozen=True, eq=False)
class Failure(Core):
    """No clause matched."""
    message: str


@dataclass(frozen=True, eq=False)
class Missing(Failure):
    """Something that is not supported. It is an error only if the program can reach it."""
    position: object
    code: str


@dataclass(frozen=True, eq=False)
class Build(Core):
    """A constructor with all its arguments, dictionaries first.

    `types` are those of the parts of an unboxed tuple, until the simplifier drops the parts without a value.
    """
    constructor: object
    arguments: tuple
    types: tuple = ()


@dataclass(frozen=True, eq=False)
class Operation(Core):
    """An operation of the functional layer on evaluated arguments."""
    name: str
    arguments: tuple


@dataclass(frozen=True, eq=False)
class Sequence(Core):
    """Evaluate `first`, then the result is `second`."""
    first: Core
    second: Core


class Evidence(Core):
    """The dictionary for a constraint. The solver fills it in."""
    __slots__ = ("klass", "types", "position", "solution")

    def __init__(self, klass, types, position):
        self.klass, self.types, self.position, self.solution = klass, tuple(types), position, None


@dataclass(frozen=True, eq=False)
class Selection(Core):
    """A field of a dictionary."""
    dictionary: Core
    index: int


@dataclass(frozen=True, eq=False)
class Method(Core):
    """A method of a class; its first argument is the dictionary."""
    evidence: Core
    klass: object
    index: int


class Group:
    """Values whose types were found together. All take the same dictionaries."""
    __slots__ = ("parameters", "uses")

    def __init__(self):
        self.parameters = ()  # Names, known when the group is finished.
        self.uses = []  # The dictionaries of every use outside of the group.


@dataclass(frozen=True, eq=False)
class Occurrence(Core):
    """A use of a value inside its own group."""
    value: Core
    group: Group


# Patterns ----------------------------------------------------------------

@dataclass(frozen=True, eq=False)
class Wildcard(Core):
    pass


@dataclass(frozen=True, eq=False)
class Binder(Core):
    name: str
    pattern: Core = Wildcard()


@dataclass(frozen=True, eq=False)
class Deconstruct(Core):
    constructor: object
    dictionaries: tuple  # Names for the dictionaries that the value holds.
    fields: tuple
    types: tuple = ()  # As in `Build`.


@dataclass(frozen=True, eq=False)
class Equals(Core):
    """A literal; `equal` is `==` at its type."""
    literal: Core
    equal: Core


@dataclass(frozen=True, eq=False)
class Bang(Core):
    pattern: Core


@dataclass(frozen=True, eq=False)
class View(Core):
    """A pattern for the value of an expression, matched after the other patterns of its clause."""
    function: Core
    pattern: Core


# Operands that an operation takes as they are, without evaluating them.
SUSPENDED = {"assign_field": 2, "new_array": 1, "keep": 0}


def bound_names(pattern):
    if isinstance(pattern, Binder):
        return (pattern.name, *bound_names(pattern.pattern))
    if isinstance(pattern, Deconstruct):
        return (*pattern.dictionaries, *(name for field in pattern.fields for name in bound_names(field)))
    if isinstance(pattern, Bang):
        return bound_names(pattern.pattern)
    return ()


def components(edges):
    """([index, ...], recursive) for every strongly connected group, each after those it uses."""
    index, low, stack, active, result = {}, {}, [], set(), []
    for start in range(len(edges)):
        if start in index:
            continue
        index[start] = low[start] = len(index)
        stack.append(start)
        active.add(start)
        work = [(start, iter(edges[start]))]
        while work:
            node, rest = work[-1]
            for other in rest:
                if other not in index:
                    index[other] = low[other] = len(index)
                    stack.append(other)
                    active.add(other)
                    work.append((other, iter(edges[other])))
                    break
                if other in active:
                    low[node] = min(low[node], index[other])
            else:
                work.pop()
                if work:
                    low[work[-1][0]] = min(low[work[-1][0]], low[node])
                if low[node] == index[node]:
                    found = []
                    while not found or found[-1] != node:
                        found.append(stack.pop())
                        active.discard(found[-1])
                    result.append((sorted(found), len(found) > 1 or node in edges[node]))
    return result
