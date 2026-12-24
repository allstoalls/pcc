"""Words of a compiled Prolog program, its tables of names, and short constructors of terms.

An integer is an integer of the functional layer. An atom is a special
constant: its number in the table of atoms, or its character when it has just
one, so that a string needs no table. A compound term is an object whose tag
numbers its functor. Only a functor that first appears at run time has no
number: such a term is an array of the name and the arguments. A variable is an
object with one field. That field holds the value, or the serial number of the
variable while it has none.
"""
from pcc.ir.functional import (
    Call, Field, Global, If, Int, Lambda, Let, Make, Primitive, Special, Stop, Switch, Var,
)
from pcc.ir.functional.emission import register_arguments

# Kinds of special constants.
ATOM, CHAR, UNBOUND, SIGNAL = 1, 2, 3, 4
FAILED, THROWN = 0, 1  # Signals of builtins: no solution; an error waits in the state.

# Tags of objects that are no terms, then those of the functors.
VARIABLE, CHOICE, TRAILED, HANDLER, PACK, PENDING, STATE, CELL, DATABASE, CLAUSE = range(1, 11)
FIRST_FUNCTOR = 16

LARGEST = (1 << 62) - 1  # Integers have 63 bits.


def p(name, *arguments):
    return Primitive(name, arguments)


def let(name, value, body):
    return Let(name, value, body)


def do(*steps):
    """Evaluate the steps for their effect; the last one gives the value."""
    result = steps[-1]
    for step in reversed(steps[:-1]):
        result = Let("_", step, result)
    return result


def both(left, right):
    return If(left, right, Int(0))


def either(left, right):
    return If(left, Int(1), right)


def negate(test):
    return If(test, Int(0), Int(1))


def signal(which):
    return Special(SIGNAL, which)


def is_signal(value, which=THROWN):
    return p("same_word", value, signal(which))


def is_object(name):
    """Whether a variable of the program holds an object instead of a constant."""
    return If(p("is_integer", Var(name)), Int(0), p("equal", p("special_kind", Var(name)), Int(-1)))


def is_kind(value, kind):
    return p("equal", p("special_kind", value), Int(kind))


class Code:
    """The definitions of a program, and the numbers of its atoms and functors."""

    def __init__(self, triple):
        self.limit = register_arguments(triple) - 1  # Parameters of one function.
        self.definitions = {}
        self.atoms = {}
        self.functors = {}

    # Names -----------------------------------------------------------------

    def atom_key(self, name):
        if len(name) == 1:
            return "special", CHAR, ord(name)
        return "special", ATOM, self.atoms.setdefault(name, len(self.atoms))

    def atom(self, name):
        return Special(*self.atom_key(name)[1:])

    def functor(self, name, arity):
        """The tag of a compound term."""
        found = self.functors.get((name, arity))
        if found is None:
            self.atom_key(name)
            found = self.functors[name, arity] = FIRST_FUNCTOR + len(self.functors)
        return found

    def tag(self, name, arity):
        return "tag", self.functor(name, arity)

    def make(self, name, *arguments):
        return Make(self.functor(name, len(arguments)), arguments)

    # Functions -------------------------------------------------------------

    def define(self, name, parameters, body):
        """A top-level function. Parameters beyond the registers arrive in one object."""
        parameters = tuple(parameters)
        if len(parameters) > self.limit:
            direct, packed = parameters[:self.limit - 1], parameters[self.limit - 1:]
            for index in range(len(packed) - 1, -1, -1):
                body = Let(packed[index], Field(Var("packed"), index), body)
            parameters = (*direct, "packed")
        self.definitions[name] = Lambda(parameters, body, name)

    def call(self, name, *arguments):
        if len(arguments) > self.limit:
            split = self.limit - 1
            arguments = (*arguments[:split], Make(PACK, arguments[split:]))
        return Call(Global(name), arguments)


# The state of the machine is one object, because top-level values cannot change.
(CHOICES, TRAIL, MARK, SERIAL, HANDLERS, BALL, BUFFER, FILLED, DESCRIPTOR, LAST, NAMES, COPIED, START,
 PROBLEMS, PREDICATES, CLOCK, OPERATORS, PREFIX, DECLARED) = range(19)
STATE_SIZE = 19


def get(field):
    return Field(Global("state"), field)


def put(field, value):
    return p("assign_field", Global("state"), Int(field), value)


def stop(message, status=2):
    return Stop(message.encode("utf-8"), status)


def switch(subject, cases, default=None):
    return Switch(subject, tuple(cases), default)
