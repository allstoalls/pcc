"""Values of a running program in the terms of the functional layer, and blocks of terms.

A number is an integer word if it is integral, at most 2**53 - 1 in size and
not -0. Every other number is a Float, so two equal numbers have one form. A
string is a Text of its UTF-16 code units, the high byte first. The other
constants are Specials. The tags and the fields of objects are those that
`runtime_objects` names in its header.
"""
from dataclasses import dataclass

from pcc.ir.functional import Float, If, Int, Join, Let, LetRec, Primitive, Special, Stop, Switch, Text, Var

SAFE = (1 << 53) - 1
UNDEFINED, NULL, FALSE, TRUE = Special(0), Special(1), Special(2, 0), Special(2, 1)
# Never a value that a program can hold: a variable before its initialization, the end of a chain of
# prototypes at Object.prototype, a result that is missing, an element that an array does not have.
UNREADY, OBJECT_PROTOTYPE, MISSING, HOLE = (Special(3, index) for index in range(4))
KEY, SYMBOL, PRIVATE = 4, 5, 6  # Kinds of the constants that stand for names of properties.
NAME = Special(PRIVATE, 0)  # In a prototype, the name of its class.
DATA = Special(PRIVATE, (1 << 40) + 3)  # In a typed array, an ArrayBuffer or a DataView, its bytes.
# In an object of the standard library: the names that exist in JavaScript but not here, what `new` does, and what
# `instanceof` asks.
OTHERS, BUILD, TEST = (Special(PRIVATE, (1 << 40) + index) for index in range(3))

CELL, OBJECT, ARRAY, FUNCTION, CLASS, PROPERTY, MAP, ITERATOR = range(1, 9)
SUSPENDED, FINISHED, PROMISE = 10, 11, 12  # The first two are one step of a generator or an async function.
PROXY = 14  # See `runtime_proxies.py`.
BIGINT = 15  # See `runtime_bigints.py`.
NAMED = 13  # A symbol that the program makes: its description. Those of the language are constants.
TUPLE, RETURNED, THROWN, LEFT = 20, 21, 22, 23  # What a loop or `try` gives back; LEFT and up name jumps out of it.

PACKED = -1  # The kind of a function that takes its arguments in one array.
REGISTERS = 3  # The most arguments that a call passes one by one, on every target.
LOOP_REGISTERS = 4


@dataclass(frozen=True)
class Value:
    """A term that can be read once, or any number of times if it is an atom.

    A `condition` is the integer 0 or 1 and becomes a boolean where the program can see it. The other
    kinds are what the value is known to be: boolean, integer, number or string.
    """
    term: object
    kind: object = None


NOTHING = Value(UNDEFINED, "undefined")


def primitive(name, *arguments):
    return Primitive(name, arguments)


def text_of(value):
    """A string of the program."""
    return Text(value.encode("utf-16-be", "surrogatepass"))


def number_of(value):
    """The canonical form of a number."""
    if value == value and abs(value) <= SAFE and value == int(value) and (value or str(value)[0] != "-"):
        return Value(Int(int(value)), "integer")
    return Value(Float(float(value)), "number")


def negated(test):
    if isinstance(test, Int):
        return Int(1 - test.value)
    if isinstance(test, If) and isinstance(test.yes, Int) and isinstance(test.no, Int):
        return If(test.test, test.no, test.yes)
    return If(test, Int(0), Int(1))


def is_atom(term):
    return isinstance(term, (Var, Int, Special))


class Block:
    """Terms in the order of their evaluation. `last` is set when nothing can follow."""

    def __init__(self):
        self.steps = []
        self.last = None
        self.leaves = False  # Some path returns or jumps, so the block must stand last in its function.

    def let(self, name, term):
        self.steps.append(("let", name, term))

    def close(self, last=None):
        """One term for the whole block, with `last` at its end if the end is reached."""
        term = self.last if self.last is not None else last
        for step in reversed(self.steps):
            kind = step[0]
            if kind == "let":
                name, value = step[1], step[2]
                term = value if isinstance(term, Var) and term.name == name else Let(name, value, term)
            elif kind == "rec":
                term = LetRec(step[1], term)
            elif kind == "join":
                term = Join(step[1], step[2], term, step[3])
            elif kind == "clause":
                term = Join(step[1], step[2], step[3], term)
            elif kind == "if":
                term = If(step[1], step[2], term)
            elif kind == "unless":
                term = If(step[1], term, step[2])
            else:
                term = Switch(step[1], ((step[2], step[3]),), term)
        return term

    def end(self, term):
        self.last = term
        if not isinstance(term, Stop):
            self.leaves = True


@dataclass
class Branch:
    """What one branch of a condition made: its block, its value and its variables."""
    block: Block
    value: object
    names: dict
