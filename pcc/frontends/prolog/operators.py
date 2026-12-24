"""Operators: the table that the reader consults, and the terms that change it."""
from dataclasses import dataclass

from pcc.frontends.source_tree import SourceError

PREFIX_TYPES = ("fx", "fy")
INFIX_TYPES = ("xfx", "xfy", "yfx")
POSTFIX_TYPES = ("xf", "yf")
MAX_PRIORITY = 1200


@dataclass(frozen=True)
class Operator:
    priority: int
    type: str
    name: str

    def fixity(self):
        if self.type in PREFIX_TYPES:
            return "prefix"
        return "infix" if self.type in INFIX_TYPES else "postfix"

    def left_limit(self):
        """The highest priority of the term before an infix or postfix operator."""
        return self.priority if self.type in ("yfx", "yf") else self.priority - 1

    def right_limit(self):
        """The highest priority of the term after an infix or prefix operator."""
        return self.priority if self.type in ("xfy", "fy") else self.priority - 1


# The table that Scryer Prolog gives every file before its first clause. The bar
# is no operator until a declaration or an import makes it one.
INITIAL_OPERATORS = (
    (1200, "xfx", ":- -->"),
    (1200, "fx", ":- ?-"),
    (1100, "xfy", ";"),
    (1050, "xfy", "->"),
    (1000, "xfy", ","),
    (900, "fy", "\\+"),
    (700, "xfx", "= \\= == \\== @< @=< @> @>= =.. is =:= =\\= < =< > >="),
    (700, "fx", "non_counted_backtracking"),
    (600, "xfy", ":"),
    (500, "yfx", "+ - /\\ \\/"),
    (400, "yfx", "* / // div rdiv mod rem << >>"),
    (200, "xfx", "**"),
    (200, "xfy", "^"),
    (200, "fy", "+ - \\"),
)


class OperatorTable:
    """At most one prefix operator and one infix or postfix operator for each name."""

    def __init__(self):
        self.prefix, self.infix, self.postfix = {}, {}, {}
        for priority, kind, names in INITIAL_OPERATORS:
            for name in names.split():
                self.add(Operator(priority, kind, name))

    def of_fixity(self, fixity):
        return {"prefix": self.prefix, "infix": self.infix, "postfix": self.postfix}[fixity]

    def add(self, operator):
        """Declare the operator; the priority 0 removes the one with its name and fixity."""
        if operator.priority == 0:
            self.remove(operator)
        else:
            self.of_fixity(operator.fixity())[operator.name] = operator

    def remove(self, operator):
        self.of_fixity(operator.fixity()).pop(operator.name, None)

    def has(self, name):
        return name in self.prefix or name in self.infix or name in self.postfix


def declared_operators(term):
    """The operators of the term op(Priority, Type, Names); a wrong argument raises SourceError."""
    priority, kind, names = term.children
    if priority.kind != "integer":
        raise SourceError(priority.position, "the priority of an operator must be an integer")
    if not 0 <= priority.value <= MAX_PRIORITY:
        raise SourceError(priority.position, f"the priority {priority.value} is not between 0 and {MAX_PRIORITY}")
    if kind.kind != "atom" or kind.value not in PREFIX_TYPES + INFIX_TYPES + POSTFIX_TYPES:
        raise SourceError(kind.position, "the type of an operator must be xfx, xfy, yfx, fx, fy, xf or yf")
    if names.kind == "list" and names.value is None:
        items = names.children
    elif names.kind == "string":  # A list of characters, each of them a name.
        return [checked(Operator(priority.value, kind.value, char), names.position) for char in names.value]
    else:
        items = [names]
    for item in items:
        if item.kind != "atom":
            raise SourceError(item.position, "the name of an operator must be an atom")
    return [checked(Operator(priority.value, kind.value, item.value), item.position) for item in items]


def checked(operator, position):
    if operator.name in (",", "[]", "{}"):
        raise SourceError(position, f"'{operator.name}' cannot be declared as an operator")
    if operator.name == "|" and (operator.type not in INFIX_TYPES or 0 < operator.priority <= 1000):
        raise SourceError(position, "'|' can only be an infix operator with a priority above 1000")
    return operator


def exported_operators(exports):
    """The op/3 entries of an export or import list."""
    if exports.kind == "atom" and exports.value == "[]":
        return []
    if exports.kind != "list" or exports.value is not None:
        raise SourceError(exports.position, "a list of exports is expected here")
    found = []
    for entry in exports.children:
        if entry.kind == "compound" and entry.value == "op" and len(entry.children) == 3:
            found.extend(declared_operators(entry))
    return found
