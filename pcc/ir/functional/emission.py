"""Emit lifted functions as PCC IR and place every clone and drop.

One rule decides the ownership. When a term starts, the function owns exactly
the variables that the term needs and those that are needed after it (`keep`).
A use that is not the last one clones; the last use moves. A branch first
drops what only the other branch needs. So nothing is left to drop at a tail
call, and the callee owns its arguments.

A function that raises stores the value and returns the word zero, which is
no value. Each call that can raise is followed by a test for it, which drops
what the function owns there and returns zero again. So raising needs no
unwinder, works on every target and costs nothing in a program without it.
"""
from pcc.ir.compat import ir
from pcc.ir.managed import I64, word
from pcc.ir.objects import FIRST

from . import memory, wide  # noqa: F401  Their operations join those of `primitives`.
from .continuations import with_continuations
from .lifting import Lifting
from .primitives import CONDITIONS, OPERATIONS
from .runtime import FunctionalRuntime, integer_word, special_word
from .suspension import with_steps
from .terms import (
    Call, Closure, Direct, Field, Float, Force, FreeNames, Global, If, Int, Join, Jump, Let, LetRec, Make,
    Primitive, Raise, Special, Spread, Stop, Switch, Text, Try, Var, parts,
)

NOTHING = frozenset()
RAISED = word(0)


def register_arguments(triple):
    """How many scalar arguments a tail call can pass on this target."""
    if triple.startswith(("arm64", "aarch64")):
        return 8
    return 4 if "windows" in triple else 6


def raising(functions, values):
    """(symbols of the functions that can raise, whether an unknown function can)."""
    contents = {}
    for symbol, body in [(item.symbol, item.body) for item in functions] + [(None, term) for _, term in values]:
        kinds, pending = contents.setdefault(symbol, set()), [body]
        while pending:
            term = pending.pop()
            if isinstance(term, Try):
                # Only the handler and what follows can raise again.
                pending.extend(parts(term)[1:])
                continue
            if isinstance(term, (Raise, Call, Force, Spread)):
                kinds.add(type(term))
            elif isinstance(term, Direct):
                kinds.add(term.symbol)
            pending.extend(parts(term))
    if not any(Raise in kinds for kinds in contents.values()):
        return frozenset(), False
    found, grown = {symbol for symbol, kinds in contents.items() if kinds & {Raise, Call, Force, Spread}}, True
    while grown:
        more = {symbol for symbol, kinds in contents.items() if symbol not in found and kinds & found}
        found |= more
        grown = bool(more)
    return frozenset(found), True


def compile_program(program, triple, *, name="program", prefix="__pcc_ml_", entry="run"):
    """A text module with `void entry(i32)`, which runs the definitions in order."""
    program = with_continuations(with_steps(program))
    module = ir.Module(name=name)
    module.triple = triple
    registers = register_arguments(triple)
    lifting = Lifting(program, registers)
    functions, values = lifting.run()
    symbols, unknown = raising(functions, values)
    runtime = FunctionalRuntime(module, prefix, program, registers, unknown)
    emitter = Emitter(runtime, prefix, symbols)
    if unknown and program.uncaught is not None:
        emitter.uncaught = lifting.globals[program.uncaught].symbol
    for function in functions:
        emitter.declare(function)
    steps = [emitter.define_value(name, term) for name, term in values]
    for function in functions:
        emitter.define(function)
    start = ir.Function(module, ir.FunctionType(ir.VoidType(), [ir.IntType(32)]), entry)
    builder = ir.IRBuilder(start.append_basic_block("entry"))
    runtime.open_pools(builder)
    for step in steps:
        builder.call(step, [])
    for storage in reversed(list(emitter.globals.values())):
        value = builder.load(storage)
        builder.store(word(1), storage)
        runtime.release(builder, value)
    runtime.close_pools(builder)
    builder.ret_void()
    return module


class Diverged(Exception):
    """The value under evaluation never exists, so the rest of the path is not emitted."""


class Merge:
    """Where the results of the branches of a term that is not last come together."""

    def __init__(self, block):
        self.block, self.incoming = block, []


class Emitter:
    def __init__(self, runtime, prefix, raising=frozenset()):
        self.runtime, self.module, self.prefix = runtime, runtime.module, prefix
        self.raising = raising  # Symbols of functions.
        self.uncaught = None  # The symbol of the function that reports a raised value.
        self.held = []  # Owned words that no variable names.
        self.start = False  # Whether this function evaluates a definition.
        self.free = FreeNames()
        self.symbols = {}
        self.arities = {}
        self.globals = {}
        self.function = self.builder = None
        self.values = {}      # variable -> word
        self.integers = set()  # variables known to hold an integer or a special constant
        self.joins = {}

    # Functions -----------------------------------------------------------

    def declare(self, function):
        count = len(function.parameters) + function.closure
        # The serial number at its end keeps a symbol unique without the other characters.
        symbol = "".join(item if item.isascii() and (item.isalnum() or item == ".") else "_"
                         for item in function.symbol)
        code = ir.Function(self.module, ir.FunctionType(I64, [I64] * count), self.prefix + "f_" + symbol)
        code.linkage = "internal"
        self.symbols[function.symbol] = code
        self.arities[function.symbol] = function.arity

    def begin(self, code):
        self.function = code
        self.builder = ir.IRBuilder(code.append_basic_block("entry"))
        self.values, self.integers, self.joins, self.held = {}, set(), {}, []

    def define(self, function):
        self.begin(self.symbols[function.symbol])
        arguments = list(self.function.args)
        needed = self.needs(function.body)
        if function.closure:
            closure = arguments.pop(0)
            for index, name in enumerate(function.captures):
                self.values[name] = self.runtime.read(self.builder, closure, FIRST + index)
            # The code of a delayed value takes the captured ones; whoever forced it keeps the object.
            if not function.captures:
                if not function.delayed:
                    self.runtime.release(self.builder, closure)
            elif not function.delayed:
                count = len(function.captures)
                self.runtime.take(self.builder, closure, (1 << count) - 1, True, count)
            self.release_names(frozenset(function.captures) - needed)
        for name, value in zip(function.parameters, arguments):
            self.values[name] = value
            if name not in needed:
                self.runtime.release(self.builder, value)
        self.emit(function.body, NOTHING, None)

    def define_value(self, name, term):
        """A function that evaluates one definition, called once at the start."""
        code = ir.Function(self.module, ir.FunctionType(ir.VoidType(), []),
                           self.prefix + "start_" + str(len(self.globals)) + "_" + str(len(self.module.globals)))
        code.linkage = "internal"
        self.begin(code)
        self.start = True
        try:
            value = self.evaluate(term, NOTHING)
        except Diverged:
            return code
        finally:
            self.start = False
        if name is None:
            self.release(term, value)
        else:
            self.builder.store(value, self.storage(name))
        self.builder.ret_void()
        return code

    def storage(self, name):
        if name not in self.globals:
            self.globals[name] = self.runtime.constant(self.prefix + "global_" + str(len(self.globals)), I64,
                                                       word(1), writable=True)
        return self.globals[name]

    # Ownership -----------------------------------------------------------

    def needs(self, term):
        """The variables that a term uses, also through its jumps."""
        names = self.free.of(term)
        if any(isinstance(name, tuple) for name in names):
            result = set()
            for name in names:
                result |= self.joins[name[1]].needs if isinstance(name, tuple) else {name}
            return frozenset(result)
        return names

    def is_constant(self, term):
        """Whether the value of a term is known to need no drop."""
        while isinstance(term, (Let, LetRec)):
            term = term.body
        if isinstance(term, Var):
            return term.name in self.integers
        if isinstance(term, Primitive):
            return term.name in CONDITIONS or OPERATIONS[term.name][1] == "i"
        return isinstance(term, (Int, Special))

    def release(self, term, value):
        if not self.is_constant(term):
            self.runtime.release(self.builder, value)

    def release_names(self, names):
        for name in sorted(names):
            if name not in self.integers:
                self.runtime.release(self.builder, self.values[name])

    def use(self, name, keep):
        value = self.values[name]
        return self.runtime.copy(self.builder, value) if name in keep and name not in self.integers else value

    def operands(self, terms, keep):
        """Owned values of operands, from left to right."""
        later = [NOTHING] * len(terms)
        for index in range(len(terms) - 2, -1, -1):
            later[index] = later[index + 1] | self.needs(terms[index + 1])
        held, values = len(self.held), []
        for index, term in enumerate(terms):
            values.append(self.evaluate(term, keep | later[index]))
            if not self.is_constant(term):
                self.held.append(values[-1])
        del self.held[held:]
        return values

    def mixed_operands(self, terms, kinds, keep):
        """Values of operands, and what to drop after the operation has read them."""
        later = [NOTHING] * len(terms)
        for index in range(len(terms) - 2, -1, -1):
            later[index] = later[index + 1] | self.needs(terms[index + 1])
        values, after, borrowed, held = [], [], set(), len(self.held)
        for index, (term, kind) in enumerate(zip(terms, kinds)):
            if kind != "v" and isinstance(term, Var):
                values.append(self.values[term.name])
                if kind == "b" and term.name not in self.integers:
                    borrowed.add(term.name)
                continue
            value = self.evaluate(term, keep | later[index] | borrowed)
            values.append(value)
            if kind != "i" and not self.is_constant(term):
                self.held.append(value)
                if kind == "b":
                    after.append(value)
        del self.held[held:]
        # An operation with an `i` is wrong for an object, so these variables hold integers from here on.
        self.integers.update(term.name for term, kind in zip(terms, kinds) if kind == "i" and isinstance(term, Var))
        after.extend(self.values[name] for name in sorted(borrowed) if name not in keep)
        return values, after

    # Raising -------------------------------------------------------------

    def checked(self, result, keep, raises=True):
        """The result of a call that is not last, in a block that a raised value does not reach."""
        if not raises:
            return result
        raised, returned = self.block("raised"), self.block("returned")
        self.builder.cbranch(self.builder.icmp_unsigned("==", result, RAISED), raised, returned)
        self.builder.position_at_end(raised)
        self.leave(keep)
        self.builder.position_at_end(returned)
        return result

    def leave(self, keep):
        """Return to the caller with a raised value; drop everything that this function owns."""
        self.release_names(keep)
        for value in self.held:
            self.runtime.release(self.builder, value)
        if not self.start:
            self.builder.ret(RAISED)
            return
        if self.uncaught is not None:
            self.builder.call(self.symbols[self.uncaught], [self.runtime.take_raised(self.builder)])
        self.runtime.leave(self.builder, self.runtime.program.failure_status)

    def protected(self, term, keep, merge):
        """A `Try`, whose body is a call by now."""
        handler = self.needs(term.handler) - {term.error}
        success = NOTHING if term.success is None else self.needs(term.success) - {term.value}
        values = self.operands(term.body.arguments, keep | handler | success)
        result = self.builder.call(self.symbols[term.body.symbol], values)
        known = set(self.integers)
        if term.body.symbol in self.raising:
            raised, returned = self.block("caught"), self.block("returned")
            self.builder.cbranch(self.builder.icmp_unsigned("==", result, RAISED), raised, returned)
            self.builder.position_at_end(raised)
            self.release_names(success - handler - keep)
            self.values[term.error] = self.runtime.take_raised(self.builder)
            if term.error not in self.needs(term.handler):
                self.runtime.release(self.builder, self.values[term.error])
            self.emit(term.handler, keep, merge)
            self.builder.position_at_end(returned)
            self.integers = set(known)
        self.release_names(handler - success - keep)
        if term.success is not None:
            self.values[term.value] = result
            if term.value not in self.needs(term.success):
                self.runtime.release(self.builder, result)
            self.emit(term.success, keep, merge)
        elif merge is not None:
            merge.incoming.append((result, self.builder.block))
            self.builder.branch(merge.block)
        else:
            self.builder.ret(result)
        self.integers = known

    # Terms ---------------------------------------------------------------

    def block(self, name):
        return self.function.append_basic_block(name)

    def evaluate(self, term, keep):
        """The value of a term that is not last."""
        if isinstance(term, (Let, LetRec, If, Switch, Join, Jump, Stop, Raise, Try)):
            merge = Merge(self.block("result"))
            self.emit(term, keep, merge)
            self.builder.position_at_end(merge.block)
            if not merge.incoming:
                self.builder.unreachable()  # Every branch stops the program or raises.
                raise Diverged
            first = merge.incoming[0][0]
            if len(merge.incoming) == 1 or isinstance(first, ir.Constant) and all(
                    isinstance(value, ir.Constant) and value.value == first.value for value, _ in merge.incoming):
                return first
            result = self.builder.phi(I64)
            for value, block in merge.incoming:
                result.add_incoming(value, block)
            return result
        return self.simple(term, keep)

    def emit(self, term, keep, merge):
        """Evaluate a term and return its value, or pass it to `merge`."""
        held = len(self.held)
        try:
            self.path(term, keep, merge)
        except Diverged:
            del self.held[held:]

    def path(self, term, keep, merge):
        while isinstance(term, (Let, LetRec)):
            rest = self.take_apart(term, keep)
            if rest is not None:
                term = rest
                continue
            if isinstance(term, Let):
                self.bind(term, keep)
            else:
                self.bind_delayed(term, keep)
            term = term.body
        if isinstance(term, If):
            self.branch(term, keep, merge)
        elif isinstance(term, Switch):
            self.switch(term, keep, merge)
        elif isinstance(term, Join):
            self.join(term, keep, merge)
        elif isinstance(term, Jump):
            target = self.joins[term.name]
            values = self.operands(term.arguments, keep | target.needs)
            target.incoming.append((values, self.builder.block))
            self.builder.branch(target.block)
        elif isinstance(term, Stop):
            self.runtime.stop(self.builder, term.message, term.status)
        elif isinstance(term, Raise):
            self.runtime.store_raised(self.builder, self.evaluate(term.value, keep))
            self.leave(keep)
        elif isinstance(term, Try):
            self.protected(term, keep, merge)
        elif merge is not None:
            merge.incoming.append((self.simple(term, keep), self.builder.block))
            self.builder.branch(merge.block)
        else:
            self.last(term)

    def last(self, term):
        """A term in tail position. A call reuses this frame."""
        if isinstance(term, Direct):
            values = self.operands(term.arguments, NOTHING)
            self.builder.ret_tail_call(self.symbols[term.symbol], values)
        elif isinstance(term, Call):
            values = self.operands((term.function, *term.arguments), NOTHING)
            self.builder.ret_tail_call(self.runtime.apply(len(term.arguments), term.count), values)
        elif isinstance(term, Spread):
            values = self.operands((term.function, term.list), NOTHING)
            self.builder.ret_tail_call(self.runtime.spread(), values)
        elif isinstance(term, Force):
            value = self.evaluate(term.value, NOTHING)
            self.builder.ret_tail_call(self.runtime.force_function(), [value])
        else:
            self.builder.ret(self.simple(term, NOTHING))

    def bind(self, term, keep):
        needed = self.needs(term.body)
        value = self.evaluate(term.value, keep | (needed - {term.name}))
        if self.is_constant(term.value):
            self.integers.add(term.name)
        if term.name in needed:
            self.values[term.name] = value
        else:
            self.release(term.value, value)

    def take_apart(self, term, keep):
        """Bind the fields of an object that nothing needs after them. Gives the term that follows."""
        subject, found, rest = None, {}, term
        while isinstance(rest, Let) and isinstance(rest.value, Field) and isinstance(rest.value.value, Var):
            name, index = rest.value.value.name, rest.value.index
            if subject not in (None, name) or index in found:
                break
            subject, found[index], rest = name, rest.name, rest.body
        if subject is None or subject in keep or subject in self.integers:
            return None
        needed = self.needs(rest)
        if subject in needed:
            return None
        value, mask = self.values[subject], 0
        for index, name in found.items():
            if name in needed:
                self.values[name] = self.runtime.read(self.builder, value, FIRST + index)
                mask |= 1 << index
        if mask:
            self.runtime.take(self.builder, value, mask)
        else:
            self.runtime.release(self.builder, value)
        return rest

    def bind_delayed(self, term, keep):
        """Allocate the suspensions of a group, then give each its captured values."""
        runtime, builder = self.runtime, self.builder
        names = [name for name, _ in term.bindings]
        for name, closure in term.bindings:
            fields = [word(1)] * len(closure.captures)
            self.values[name] = runtime.delayed(builder, self.symbols[closure.symbol], fields)
        after = keep | self.needs(term.body)
        for position, (name, closure) in enumerate(term.bindings):
            later = NOTHING.union(*(item.captures for _, item in term.bindings[position + 1:]), names)
            for index, captured in enumerate(closure.captures):
                rest = frozenset(closure.captures[index + 1:])
                value = self.use(captured, after | later | rest)
                runtime.assign(builder, self.values[name], word(index), value)
        self.release_names(frozenset(names) - after)

    def branch(self, term, keep, merge):
        yes, no = self.needs(term.yes), self.needs(term.no)
        condition = self.condition(term.test, keep | yes | no)
        blocks = self.block("yes"), self.block("no")
        self.builder.cbranch(condition, *blocks)
        known = set(self.integers)
        for block, body, needed, other in ((blocks[0], term.yes, yes, no), (blocks[1], term.no, no, yes)):
            self.builder.position_at_end(block)
            self.integers = set(known)
            self.release_names(other - needed - keep)
            self.emit(body, keep, merge)
        self.integers = known

    def condition(self, test, keep):
        if isinstance(test, Primitive) and test.name in CONDITIONS:
            kinds, _, emit = CONDITIONS[test.name]
            values, after = self.mixed_operands(test.arguments, kinds, keep)
            result = emit(self.runtime, self.builder, *values)
            for value in after:
                self.runtime.release(self.builder, value)
            return result
        return self.builder.icmp_unsigned("!=", self.evaluate(test, keep), word(1))

    def switch(self, term, keep, merge):
        bodies = [body for _, body in term.cases] + ([] if term.default is None else [term.default])
        needs = [self.needs(body) for body in bodies]
        every = NOTHING.union(*needs)
        subject = term.subject
        named = isinstance(subject, Var)
        value = self.values[subject.name] if named else self.evaluate(subject, keep | every)
        # The subject is read by the choice. A case that does not use it drops it.
        dropped = named and subject.name not in keep and subject.name not in self.integers
        spare = None if named or self.is_constant(subject) else value
        blocks = [self.block("case") for _ in bodies]
        self.choose(value, [key for key, _ in term.cases], blocks,
                    blocks[-1] if term.default is not None else None)
        known = set(self.integers)
        for index, (block, body, needed) in enumerate(zip(blocks, bodies, needs)):
            self.builder.position_at_end(block)
            self.integers = set(known)
            if named and index < len(term.cases) and term.cases[index][0][0] != "tag":
                self.integers.add(subject.name)
            unused = every - needed - keep
            if dropped and subject.name not in needed:
                unused = unused | {subject.name}
            self.release_names(unused)
            if spare is not None:
                self.runtime.release(self.builder, spare)
            self.emit(body, keep, merge)
        self.integers = known

    def choose(self, value, keys, blocks, default):
        builder = self.builder
        constants = [(key, block) for key, block in zip(keys, blocks) if key[0] != "tag"]
        tags = [(key, block) for key, block in zip(keys, blocks) if key[0] == "tag"]
        if default is None:
            # The keys cover every value, so the last one of each sort needs no test.
            other = {id(group): group[-1][1] for group in (constants, tags) if group}
        else:
            other = {}
        if constants and (tags or default is not None):
            objects, plain = self.block("object"), self.block("constant")
            builder.cbranch(self.runtime.is_reference(builder, value), objects, plain)
            builder.position_at_end(plain)
            self.select(value, [(word(self.key_word(key)), block) for key, block in constants],
                        default or other[id(constants)])
            builder.position_at_end(objects)
            if not tags:
                builder.branch(default)
                return
        elif constants:
            self.select(value, [(word(self.key_word(key)), block) for key, block in constants], other[id(constants)])
            return
        elif default is not None:
            if not tags:
                builder.branch(default)
                return
            objects = self.block("object")
            builder.cbranch(self.runtime.is_reference(builder, value), objects, default)
            builder.position_at_end(objects)
        self.select(None if len(tags) == 1 and default is None else self.runtime.tag_of(builder, value),
                    [(word(key[1]), block) for key, block in tags], default or other[id(tags)])

    @staticmethod
    def key_word(key):
        return integer_word(key[1]) if key[0] == "int" else special_word(key[1], key[2])

    def select(self, value, cases, default):
        cases = [(key, block) for key, block in cases if block is not default]
        if not cases:
            self.builder.branch(default)
        elif len(cases) == 1:
            self.builder.cbranch(self.builder.icmp_unsigned("==", value, cases[0][0]), cases[0][1], default)
        else:
            choice = self.builder.switch(value, default)
            for key, block in cases:
                choice.add_case(key, block)

    def join(self, term, keep, merge):
        needs = self.needs(term.handler) - frozenset(term.parameters)
        if ("join", term.name) not in self.free.of(term.body):
            self.release_names(needs - self.needs(term.body) - keep)
            self.emit(term.body, keep, merge)
            return
        target = self.joins[term.name] = JoinPoint(self.block("join"), needs)
        known = set(self.integers)
        self.emit(term.body, keep, merge)
        self.integers = known
        self.builder.position_at_end(target.block)
        if not target.incoming:
            self.builder.unreachable()
            return
        needed = self.needs(term.handler)
        parameters = [self.builder.phi(I64) for _ in term.parameters]
        for values, block in target.incoming:
            for phi, value in zip(parameters, values):
                phi.add_incoming(value, block)
        for name, phi in zip(term.parameters, parameters):
            self.values[name] = phi
            if name not in needed:
                self.runtime.release(self.builder, phi)
        self.emit(term.handler, keep, merge)

    def simple(self, term, keep):
        runtime, builder = self.runtime, self.builder
        if isinstance(term, Var):
            return self.use(term.name, keep)
        if isinstance(term, Int):
            return word(integer_word(term.value))
        if isinstance(term, Special):
            return word(special_word(term.kind, term.payload))
        if isinstance(term, Text):
            return runtime.text(builder, term.data)
        if isinstance(term, Float):
            return runtime.float_constant(builder, term.value)
        if isinstance(term, Global):
            return runtime.copy(builder, builder.load(self.storage(term.name)))
        if isinstance(term, Make):
            return runtime.make(builder, term.tag, self.operands(term.fields, keep))
        if isinstance(term, Closure):
            captures, code = self.operands([Var(name) for name in term.captures], keep), self.symbols[term.symbol]
            if term.delayed:
                return runtime.delayed(builder, code, captures)
            return runtime.closure(builder, code, self.arities[term.symbol], captures)
        if isinstance(term, Direct):
            values = self.operands(term.arguments, keep)
            return self.checked(builder.call(self.symbols[term.symbol], values), keep, term.symbol in self.raising)
        if isinstance(term, Call):
            values = self.operands((term.function, *term.arguments), keep)
            result = builder.call(runtime.apply(len(term.arguments), term.count), values)
            return self.checked(result, keep, runtime.raises)
        if isinstance(term, Spread):
            values = self.operands((term.function, term.list), keep)
            return self.checked(builder.call(runtime.spread(), values), keep, runtime.raises)
        if isinstance(term, Force):
            return self.checked(runtime.force(builder, self.evaluate(term.value, keep)), keep, runtime.raises)
        if isinstance(term, Field):
            values, after = self.mixed_operands((term.value,), "b", keep)
            if after:
                result = runtime.read(builder, values[0], FIRST + term.index)
                runtime.take(builder, values[0], 1 << term.index)
                return result
            result = runtime.field(builder, values[0], term.index)
        elif isinstance(term, Primitive) and term.name in CONDITIONS:
            bit = self.condition(term, keep)
            return self.runtime.integer(self.builder, self.builder.zext(bit, I64))
        elif isinstance(term, Primitive):
            kinds, _, emit = OPERATIONS[term.name]
            values, after = self.mixed_operands(term.arguments, kinds, keep)
            result = emit(runtime, builder, *values)
        else:
            raise TypeError(f"no value for {type(term).__name__}")
        for value in after:
            runtime.release(builder, value)
        return result


class JoinPoint:
    def __init__(self, block, needs):
        self.block, self.needs, self.incoming = block, needs, []
