"""Lowering of the routines of the runtime, which are TypeScript with other operators.

In a routine a number is a machine integer of 63 bits, a comparison gives 0 or
1, and a condition is such a number. `x === y` compares words, `x[i]` is a
field of an object or an element of an array of the layer and `x.length` its
size. `$name(...)` is an operation of the layer. Any other name that is not
declared is a constant of the object layout or another routine. A routine has
no `this`, and is called with exactly its parameters.
"""
from pcc.ir.functional import (
    Call, Field, Float, Global, Int, Lambda, Let, Make, Primitive, Raise, Special, Stop, Switch, Text, Try, Var,
)
from pcc.ir.functional.memory import c_function
from pcc.ir.functional.primitives import CONDITIONS, OPERATIONS

from . import blocks, tree
from .blocks import NOTHING, Block, Value, is_atom, negated, primitive, text_of
from .frame_lowering import FrameLowering
from .names import unsupported
from .statement_lowering import Frame

OPERATORS = {
    "+": "add", "-": "subtract", "*": "multiply", "/": "quotient", "%": "remainder", "&": "bit_and", "|": "bit_or",
    "^": "bit_xor", "<<": "shift_left", ">>": "shift_right", ">>>": "shift_right_logical", "<": "less",
    "<=": "less_equal", ">": "greater", ">=": "greater_equal", "===": "same_word",
}
LAYOUT = {name: Int(getattr(blocks, name)) for name in (
    "CELL", "OBJECT", "ARRAY", "FUNCTION", "CLASS", "PROPERTY", "MAP", "ITERATOR", "PACKED", "KEY", "SYMBOL",
    "PRIVATE", "SAFE", "SUSPENDED", "FINISHED", "THROWN", "RETURNED", "TUPLE", "PROMISE",
    "NAMED", "PROXY", "BIGINT")}
LAYOUT.update({name: getattr(blocks, name) for name in ("UNREADY", "OBJECT_PROTOTYPE", "MISSING", "HOLE", "NAME", "OTHERS",
                                                         "BUILD", "TEST", "DATA")})
LAYOUT.update(UNLIMITED=Int(1 << 40), TEXT=Int(-2), FLOAT=Int(-3), NAN=Float(float("nan")), INFINITY=Float(float("inf")),
              MINUS_INFINITY=Float(float("-inf")), MINUS_ZERO=Float(-0.0))


class RuntimeLowering(FrameLowering):

    def __init__(self, program):
        self.program = program
        self.serial = 0
        self.block, self.names, self.this, self.home = Block(), {}, NOTHING, None
        self.frame, self.landings, self.around, self.ends_function = Frame(), {}, frozenset(), False
        self.celled, self.library = frozenset(), True

    def routine(self, function):
        """The Lambda of a routine, without the parameter `this`."""
        found = self.code(function)
        return Lambda(found.parameters[1:], found.body, function.name)

    # Values and conditions are plain integers.

    def plain(self, value):
        return value

    def truth(self, value):
        return value.term

    def atom(self, value):
        return value if is_atom(value.term) else self.let(value.term, value.kind)

    def lower_constant(self, node):
        if isinstance(node.value, float):
            if node.value != int(node.value):
                return Value(Float(node.value))
            return Value(Int(int(node.value)))
        return super().lower_constant(node)

    def lower_globalname(self, node):
        if node.name in LAYOUT:
            return Value(LAYOUT[node.name])
        self.program.need(node.name)
        return Value(Global(node.name))

    def lower_unary(self, node):
        if node.operator == "!":
            return Value(negated(self.test(node.operand)))
        operand = self.expression(node.operand).term
        if node.operator == "-":
            return Value(Int(-operand.value) if isinstance(operand, Int) else primitive("subtract", Int(0), operand))
        if node.operator == "~":
            return Value(primitive("bit_xor", operand, Int(-1)))
        raise unsupported(node.position, "runtime", node.operator)

    def lower_logical(self, node):
        return Value(self.test(node))

    def operate(self, operator, left, right):
        if operator == "!==":
            return Value(negated(primitive("same_word", left.term, right.term)))
        return self.pure(primitive(OPERATORS[operator], left.term, right.term))

    def pure(self, term):
        """An operation on integers can wait until it is used, one on a mutable object cannot."""
        return Value(term) if all(self.is_pure(item) for item in term.arguments) else self.let(term)

    def is_pure(self, term):
        return is_atom(term) or isinstance(term, Primitive) and term.name in OPERATORS.values()

    def lower_binary(self, node):
        left = self.expression(node.left)
        if not self.is_pure(left.term):
            left = self.atom(left)
        return self.operate(node.operator, left, self.expression(node.right))

    def lower_conditional(self, node):
        return self.select(self.test(node.test), lambda: self.expression(node.yes), lambda: self.expression(node.no))

    def lower_update(self, node):
        old = self.expression(node.target)
        value = self.atom(self.operate(node.operator[0], old, Value(Int(1))))
        self.write_place(node.target, self.place(node.target), value)
        return old

    def kind_of(self, function):
        return len(function.parameters)

    def effect(self, node):
        if isinstance(node, tree.Update):
            self.lower_update(node)
            return
        super().effect(node)

    # Objects and arrays of the layer.

    def place(self, target):
        if isinstance(target, tree.Property):
            return self.atom(self.expression(target.object)).term, self.atom(self.expression(target.key)).term
        return None

    def read_place(self, target, place):
        return self.read(target) if place is None else self.let(self.element(*place))

    def element(self, holder, index):
        return Field(holder, index.value) if isinstance(index, Int) else primitive("field_at", holder, index)

    def write_place(self, target, place, value, source=None):
        if place is None:
            self.write(target, value)
        else:
            self.do(primitive("assign_field", *place, value.term))

    def lower_property(self, node):
        holder = self.atom(self.expression(node.object)).term
        if node.key == "length":
            return self.let(primitive("length", holder))
        if isinstance(node.key, str):
            return self.let(Field(holder, int(node.key)))
        return self.let(self.element(holder, self.expression(node.key).term))

    def lower_arrayliteral(self, node):
        return Value(self.raw_array(self.atoms(node.items)))

    # Calls.

    def lower_call(self, node):
        callee = node.callee
        # The name of the routine itself is a declared one, every other routine is not.
        name = callee.name if isinstance(callee, tree.GlobalName) else callee.binding.name
        if not name.startswith("$"):
            return self.let(self.runtime(name, *self.atoms(node.arguments)))
        name = name[1:]
        special = getattr(self, "special_" + name, None)
        if special is not None:
            return special(node.arguments)
        arguments = [self.expression(item) for item in node.arguments]
        terms = tuple(value.term if self.is_pure(value.term) else self.atom(value).term for value in arguments)
        if name in CONDITIONS:
            return Value(primitive(name, *terms)) if name == "is_integer" else self.let(primitive(name, *terms))
        if name not in OPERATIONS:
            raise unsupported(node.position, "runtime", name)
        return self.let(primitive(name, *terms))

    def special_is(self, arguments):
        """`$is(value, TAG)`: an object with this tag."""
        value, tag = self.atoms(arguments)
        return Value(Switch(value, ((("tag", tag.value), Int(1)),), Int(0)))

    def special_tag_of(self, arguments):
        """The tag of an object of the program, or 0 for a constant."""
        value, = self.atoms(arguments)
        tags = (blocks.OBJECT, blocks.ARRAY, blocks.FUNCTION, blocks.CLASS, blocks.MAP, blocks.ITERATOR,
                blocks.PROMISE, blocks.PROPERTY, -2, -3)
        if self.program.proxies():
            tags += blocks.PROXY,
        return self.let(Switch(value, tuple((("tag", tag), Int(tag)) for tag in tags), Int(0)))

    def special_make(self, arguments):
        tag, *fields = self.atoms(arguments)
        return self.let(Make(tag.value, tuple(fields)))

    def special_call(self, arguments):
        """Call the code of a function with exactly these arguments."""
        code, *rest = self.atoms(arguments)
        return self.let(Call(code, tuple(rest)))

    def special_code(self, arguments):
        """The code of an arrow function with exactly its parameters, as a value."""
        found = self.code(arguments[0])
        return self.let(Lambda(found.parameters[1:], found.body, "inner"))

    def special_key(self, arguments):
        return Value(self.key(arguments[0].value))

    def special_ascii(self, arguments):
        """A text of bytes."""
        return Value(Text(arguments[0].value.encode("ascii")))

    def special_stop(self, arguments):
        self.block.last = Stop(arguments[0].value.encode("ascii"), 1)
        return NOTHING

    def special_catches(self, arguments):
        """Whether the program can handle errors. If not, one ends it at once."""
        return Value(Int(1 if self.program.catches else 0))

    def special_proxies(self, arguments):
        """Whether the program can make a Proxy."""
        return Value(Int(1 if self.program.proxies() else 0))

    def special_bigints(self, arguments):
        """Whether the program can have a bigint."""
        return Value(Int(1 if self.program.bigints else 0))

    def special_mentions(self, arguments):
        """Whether the program has this symbol of the language, so that its objects can have such a property."""
        return Value(Int(1 if int(arguments[0].value) in self.program.symbols else 0))

    def special_info(self, arguments):
        """`$info(name, length)` of a function that a routine makes."""
        name, length = arguments
        return Value(Int(self.program.info(name.value, int(length.value))))

    def special_closes(self, arguments):
        """Whether a source of values can have a method `return` that a loop must call."""
        return Value(Int(1 if self.program.closes else 0))

    def special_defines(self, arguments):
        """Whether the program gives any object a property with this name."""
        return Value(Int(1 if arguments[0].value in self.program.defined else 0))

    def special_c(self, arguments):
        """`$c(name, parameters, result, ...)`: call a function of the C library."""
        name, parameters, result = (item.value for item in arguments[:3])
        if any(system in self.program.target for system in ("windows", "wasm")):
            raise unsupported(arguments[0].position, "system", f"'{name}' of the C library on this system")
        kinds = tuple(parameters.split(",")) if parameters else ()
        return self.let(primitive(c_function(name, kinds, result or None), *self.atoms(arguments[3:])))

    def special_step(self, arguments):
        """`$step(generator, code, sent)`: run the code of a generator, which an error ends."""
        generator, code, sent = self.atoms(arguments)
        error, value = self.fresh("error"), self.fresh("value")
        ended = Let("_", primitive("assign_field", generator, Int(2), Int(1)), Raise(Var(error)))
        return self.let(Try(Call(code, (sent,)), error, ended, value, Var(value)))

    def special_error(self, arguments):
        """A class of errors of the standard library."""
        return Value(Global(self.program.library_class(arguments[0].value)))

    def special_library(self, arguments):
        """The function object of a function of the standard library."""
        return Value(Global(self.program.library_function(arguments[0].value)))

    def special_prototype(self, arguments):
        """The object with the members of a kind of values, for example `Array.prototype`."""
        return Value(Global(self.program.library_prototype(arguments[0].value)))

    def special_raise(self, arguments):
        self.block.last = Raise(self.expression(arguments[0]).term)
        return NOTHING

    def special_float(self, arguments):
        node = arguments[0]
        return Value(Float(-node.operand.value if isinstance(node, tree.Unary) else node.value))

    def special_text(self, arguments):
        return Value(text_of(arguments[0].value))

    def special_symbol(self, arguments):
        return Value(Special(blocks.SYMBOL, int(arguments[0].value)))
