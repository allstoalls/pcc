"""Give every local function explicit parameters for what it captures.

A function bound by `Let`, `LetRec` or a definition becomes one top-level
function, so a call of a known function allocates nothing and a loop keeps its
state in registers. Only a function used as a value allocates a closure. It is
built from the captured values where it is needed, so mutually recursive
functions never refer to each other in the heap.

Arguments beyond the registers would need the caller's frame, which a tail
call has released. So the captured values, or the last arguments, travel in one
object when there are too many. A curried function that is used as a value
instead takes its parameters in several steps.
"""
from dataclasses import dataclass

from .terms import (
    Call, Closure, Delay, Direct, Field, Force, FreeNames, Global, Hole, If, Join, Jump, Lambda, Let, LetRec, Make,
    Primitive, Raise, Spread, Switch, Try, Var, reachable,
)

PACKED = 0  # The tag of an object of captured values or arguments. No language sees it.


@dataclass(frozen=True)
class Function:
    """`parameters` arrive in registers; `captures` are read from the closure."""
    symbol: str
    parameters: tuple
    captures: tuple
    body: object
    closure: bool  # The first machine parameter is the closure itself.
    arity: int = 0
    delayed: bool = False


@dataclass(frozen=True)
class Known:
    symbol: str
    parameters: int
    captures: tuple  # Unique names, passed before the parameters.
    packed: bool
    single: int  # How many parameters have a register of their own.
    rest: bool = False


class TooManyParameters(ValueError):
    """A function that takes any number of arguments has too many fixed ones."""


class Lifting:
    def __init__(self, program, registers):
        self.program = program
        self.registers = registers
        self.free = FreeNames()
        self.functions = []
        self.serial = 0
        self.globals = {}   # name -> Known, or None for a value
        self.wrappers = {}  # symbol -> symbol of the function called through a closure

    def fresh(self, name):
        self.serial += 1
        return name + "." + str(self.serial)

    def run(self):
        """(functions, ((name or None, term), ...)) with only top-level functions."""
        lambdas, definitions = [], reachable(self.program)
        for name, term in definitions:
            if isinstance(term, Lambda):
                known = self.define(name, term, ())
                lambdas.append((known, term))
                self.globals[name] = known
            elif name is not None:
                self.globals[name] = None
        for known, term in lambdas:
            self.worker(known, term, {})
        values = [(name, self.lift(term, {})) for name, term in definitions
                  if not isinstance(term, Lambda)]
        return self.functions, values

    def fit(self, term):
        """At most the parameters that a call through a closure can pass."""
        limit = self.registers - 1
        if len(term.parameters) <= limit:
            return term
        if term.rest:
            raise TooManyParameters(f"{term.name} has more than {limit - 1} parameters before the last one")
        if self.program.curried:
            inner = self.fit(Lambda(term.parameters[limit:], term.body, term.name))
            return Lambda(term.parameters[:limit], inner, term.name)
        return self.unpacking(term, limit - 1)

    def unpacking(self, term, single):
        """The function with its parameters after the first `single` ones in one object."""
        rest, body = self.fresh("arguments"), term.body
        # A later parameter of the same name wins, as it does among separate ones.
        for index, name in enumerate(term.parameters[single:]):
            body = Let(name, Field(Var(rest), index), body)
        return Lambda((*term.parameters[:single], rest), body, term.name)

    @staticmethod
    def packing(arguments, single):
        return (*arguments[:single], Make(PACKED, tuple(arguments[single:])))

    def captured(self, names, scope):
        """Unique names of the values that a function with these free names needs."""
        found = {}
        for name in sorted(name for name in names if isinstance(name, str)):
            target = scope[name]
            for unique in target.captures if isinstance(target, Known) else (target,):
                found[unique] = None
        return tuple(found)

    def bind(self, names, scope):
        unique = tuple(self.fresh(name) for name in names)
        return unique, {**scope, **dict(zip(names, unique))}

    def worker(self, known, term, scope):
        if known.single < known.parameters:
            term = self.unpacking(term, known.single)
        parameters, inner = self.bind(term.parameters, scope)
        body = self.lift(term.body, inner)
        if known.packed:
            pack = self.fresh("captured")
            for index in range(len(known.captures) - 1, -1, -1):
                body = Let(known.captures[index], Field(Var(pack), index), body)
            parameters = (pack, *parameters)
        else:
            parameters = (*known.captures, *parameters)
        self.functions.append(Function(known.symbol, parameters, (), body, False))

    def passed(self, known):
        """The arguments for the captured values of a known function."""
        captures = tuple(Var(name) for name in known.captures)
        return (Make(PACKED, captures),) if known.packed else captures

    def value_of(self, known):
        """A closure of a known function."""
        if known.parameters >= self.registers:
            names = tuple(self.fresh("argument") for _ in range(known.parameters))
            if known.rest:
                raise TooManyParameters(f"{known.symbol} has too many parameters before the last one")
            term = Lambda(names, Call(Var("known"), tuple(Var(name) for name in names)), known.symbol)
            return self.closure(term, {"known": known, **{name: name for name in known.captures}})
        symbol = self.wrappers.get(known.symbol)
        if symbol is None:
            symbol = self.wrappers[known.symbol] = known.symbol + ".value"
            parameters = tuple(self.fresh("argument") for _ in range(known.parameters))
            body = Direct(known.symbol, (*self.passed(known), *(Var(name) for name in parameters)))
            self.functions.append(Function(symbol, parameters, known.captures, body, True,
                                           -known.parameters if known.rest else known.parameters))
        return Closure(symbol, known.captures)

    def closure(self, term, scope):
        # `-n` stands for n - 1 parameters and a list of all further arguments.
        arity = -len(term.parameters) if term.rest else len(term.parameters)
        term = self.fit(term)
        if self.program.curried:
            arity = len(term.parameters)
        captures = self.captured(self.free.of(term), scope)
        parameters, inner = self.bind(term.parameters, scope)
        symbol = self.fresh(term.name)
        self.functions.append(Function(symbol, parameters, captures, self.lift(term.body, inner), True, arity))
        return Closure(symbol, captures)

    def delay(self, term, scope):
        captures = self.captured(self.free.of(term), scope)
        symbol = self.fresh("delayed")
        self.functions.append(Function(symbol, (), captures, self.lift(term.body, scope), True, delayed=True))
        return Closure(symbol, captures, True)

    def define(self, name, term, captures):
        count = len(term.parameters)
        packed = len(captures) + count > self.registers and bool(captures)
        room = self.registers - packed
        return Known(self.fresh(name), count, captures, packed, count if count <= room else room - 1, term.rest)

    def lift(self, term, scope):
        chain = []
        while True:
            if isinstance(term, Let):
                if isinstance(term.value, Lambda):
                    value = term.value
                    known = self.define(term.name, value, self.captured(self.free.of(value), scope))
                    self.worker(known, value, scope)
                    scope = {**scope, term.name: known}
                else:
                    value = self.lift(term.value, scope)
                    unique = self.fresh(term.name)
                    scope = {**scope, term.name: unique}
                    chain.append((unique, value))
                term = term.body
            elif isinstance(term, LetRec):
                scope, group = self.recursive(term, scope)
                if group:
                    chain.append(group)
                term = term.body
            else:
                break
        result = self.lift_simple(term, scope)
        for item in reversed(chain):
            result = Let(*item, result) if isinstance(item[0], str) else LetRec(item, result)
        return result

    def recursive(self, term, scope):
        delayed = [name for name, value in term.bindings if isinstance(value, Delay)]
        functions = [(name, value) for name, value in term.bindings if not isinstance(value, Delay)]
        # A delayed value is a value: the functions of its group capture it.
        unique, scope = self.bind(delayed, scope)
        if functions:
            names = frozenset(name for name, _ in functions)
            free = frozenset().union(*(self.free.of(value) for _, value in functions)) - names
            captures = self.captured(free, scope)
            known = {name: self.define(name, value, captures) for name, value in functions}
            scope = {**scope, **known}
            for name, value in functions:
                self.worker(known[name], value, scope)
        group = tuple((unique[index], self.delay(value, scope)) for index, (_, value) in enumerate(
            item for item in term.bindings if isinstance(item[1], Delay)))
        return scope, group

    def lift_simple(self, term, scope):
        if isinstance(term, Hole):
            return self.lift(term.term, scope)
        if isinstance(term, Var):
            target = scope[term.name]
            return self.value_of(target) if isinstance(target, Known) else Var(target)
        if isinstance(term, Global):
            known = self.globals[term.name]
            return term if known is None else self.value_of(known)
        if isinstance(term, Lambda):
            return self.closure(term, scope)
        if isinstance(term, Delay):
            return self.delay(term, scope)
        if isinstance(term, Call):
            return self.call(term, scope)
        if isinstance(term, Join):
            parameters, inner = self.bind(term.parameters, scope)
            name = self.fresh(term.name)
            handler = self.lift(term.handler, inner)
            return Join(name, parameters, handler, self.lift(term.body, {**scope, ("join", term.name): name}))
        lift = self.lift
        if isinstance(term, Jump):
            return Jump(scope["join", term.name], tuple(lift(item, scope) for item in term.arguments))
        if isinstance(term, Make):
            return Make(term.tag, tuple(lift(item, scope) for item in term.fields))
        if isinstance(term, Primitive):
            return Primitive(term.name, tuple(lift(item, scope) for item in term.arguments))
        if isinstance(term, Field):
            return Field(lift(term.value, scope), term.index)
        if isinstance(term, Spread):
            return Spread(lift(term.function, scope), lift(term.list, scope))
        if isinstance(term, Force):
            return Force(lift(term.value, scope))
        if isinstance(term, If):
            return If(lift(term.test, scope), lift(term.yes, scope), lift(term.no, scope))
        if isinstance(term, Switch):
            default = None if term.default is None else lift(term.default, scope)
            return Switch(lift(term.subject, scope), tuple((key, lift(body, scope)) for key, body in term.cases),
                          default)
        if isinstance(term, Raise):
            return Raise(lift(term.value, scope))
        if isinstance(term, Try):
            return self.protect(term, scope)
        return term  # A constant or Stop.

    def protect(self, term, scope):
        """The body becomes a function of its own, so a raised value leaves it by returning."""
        body = Lambda((), term.body)
        known = self.define("try", body, self.captured(self.free.of(body), scope))
        self.worker(known, body, scope)
        error, value = self.fresh(term.error), self.fresh(term.value)
        success = None if term.success is None else self.lift(term.success, {**scope, term.value: value})
        return Try(Direct(known.symbol, self.passed(known)), error,
                   self.lift(term.handler, {**scope, term.error: error}), value, success)

    def call(self, term, scope):
        target = None
        if isinstance(term.function, Var):
            target = scope[term.function.name]
        elif isinstance(term.function, Global):
            target = self.globals[term.function.name]
        arguments = tuple(self.lift(item, scope) for item in term.arguments)
        if isinstance(target, Known):
            count = target.parameters
            if target.rest and len(arguments) >= count - 1:
                arguments = (*arguments[:count - 1], self.list_of(arguments[count - 1:]))
            elif target.rest:
                return self.apply(self.value_of(target), arguments)
            if len(arguments) == count or (self.program.curried and len(arguments) > count):
                taken = arguments[:count]
                if target.single < count:
                    taken = self.packing(taken, target.single)
                direct = Direct(target.symbol, (*self.passed(target), *taken))
                return direct if len(arguments) == count else self.apply(direct, arguments[count:])
        return self.apply(self.lift(term.function, scope), arguments)

    def list_of(self, arguments):
        # The arguments are evaluated from left to right, the pairs are made from the end.
        result = self.program.empty
        for item in reversed(arguments):
            result = Make(self.program.pair, (item, result))
        return result

    def apply(self, function, arguments):
        """A call of an unknown function, with the arguments that fit in registers."""
        limit = self.registers - 1
        if len(arguments) > limit and not self.program.curried:
            return Call(function, self.packing(arguments, limit - 1), len(arguments))
        while len(arguments) > limit:
            function, arguments = Call(function, arguments[:limit]), arguments[limit:]
        return Call(function, arguments)
