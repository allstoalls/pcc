"""Code for statements and functions.

`goto` stays a jump, `defer` keeps closures in a list of the goroutine, and a function with `defer` has a landing
(`pcc.ir.unwinding`): a panic that one of its deferred calls recovers from goes on there. The body of a loop over a
function is a function too; it says through a word in memory how the loop ended.
"""
from __future__ import annotations

from . import lookup, objects
from . import types as t
from .checker import E
from .emission import method_word
from .operations import Operations
from .ordering import acts
from .statements import Function
from .tokens import GoError
from .values import direct, mangled, scalars, shape

_FRAME = 4  # Words that `runtime.enterdefer` fills.


def function_symbol(function):
    """The name of a function for people. Literals are numbers after the name of the function around them."""
    numbers = []
    while function.outer is not None:
        numbers.append(str(function.index))
        function = function.outer
        while function.range_body is not None and function.outer is not None:
            function = function.outer
    return function.name + (".func" + ".".join(reversed(numbers)) if numbers else "")


# Functions for threads that do not run the program now: the clock, and those around a system call.
_QUIET = frozenset(("syscall.rawsyscalln", "syscall.syscalln")) | frozenset("runtime." + name for name in (
    "argument", "callc", "clock", "handover", "laneof", "lanestart", "lanewait", "lasterror", "leave", "locklanes", "mmap",
    "nanotime1", "newlane", "overtake", "protect", "sigaltstack", "sigprocmask", "takelane", "thisthread", "unlocklanes",
    "wakepoller"))


class Body(Operations):
    def __init__(self, module):
        super().__init__(module)
        self.file = None
        self.function = self.results = self.result_shape = self.out = self.frame = None
        self.targets, self.labels = {}, {}
        self.following = None
        self.polls = False

    def line(self):
        return 0 if self.file is None else self.file.line(self.pos)

    # Functions

    def write_function(self, function, name, internal=False, captured=None, offsets=()):
        """The code of a checked function. `captured` has the variables that come from around it."""
        self.function, self.pos = function, function.pos
        self.package = function.checker.package.path
        file = self.file = function.checker.file
        symbol = function_symbol(function)
        self.quiet = symbol in _QUIET
        self.module.functions_of_go.append((name, symbol, file.path, file.line(function.pos)))
        parameters = [one.type for one in function.parameters]
        wanted = self.result_shape = shape(parameters, [one.type for one in function.results])
        self.polls = self.package != "runtime" and not self.package.startswith("internal/")
        values, self.out, _ = self.receive(wanted)
        if captured is not None:
            self.take_captured(captured, offsets)
        for local, value in zip(function.parameters, values):
            if local.writes or local.addressed or self.by_reference(local):
                self.declare(local, value)
            else:
                self.places[local] = ("memory", value[0]) if scalars(local.type) is None else ("value", value)
        self.results = function.results
        if function.range_body is None:
            self.declare_results(function)
        self.block(function.body)
        if self.live:
            if function.range_body is not None:
                self.give_back(wanted, [[("i1", "true")]], self.out)
            elif function.results and not function.named_results:
                self.runtime("missingreturn")
                self.stop()
            else:
                self.leave(None)
        self.finish(name, wanted, context=captured is not None or self.wants_context, internal=internal)

    def declare_results(self, function):
        if function.defers:
            self.frame = self.own_memory(8 * _FRAME)
        for local in function.results:
            if function.defers and not self.by_reference(local) and not local.addressed:
                # A panic can end the function at any call, so the results are always in memory.
                address = self.own_memory(max(t.size(local.type), 1))
                self.emit("store ptr " + address[1] + ", ptr " + self.frame[1])
                self.places[local] = "memory", address
                self.write(address, local.type, self.nothing(local.type))
            elif function.named_results or function.defers or local.captured:
                self.declare(local, self.nothing(local.type))
        if function.defers:
            self.library("void", "llvm.pcc.unwind.site", ("i32", "1"))
            self.runtime("enterdefer", [self.frame])
            entered = self.library("ptr", "llvm.pcc.unwind.landing", ("i32", "1"))
            normal, recovered = self.label(), self.label()
            self.choose(self.give("i1", "icmp eq ptr " + entered[1] + ", null"), normal, recovered)
            self.start(recovered)
            self.finish_deferred()
            self.start(normal)

    def finish_deferred(self):
        self.runtime("deferreturn", [self.frame])
        self.give_back(self.result_shape, [self.load(self.places[one], one.type) for one in self.results], self.out)

    def by_reference(self, local):
        """Whether the variable is in memory of its own that can outlive the function."""
        return local.addressed or local.captured and (local.writes > 0 or local in local.owner.frame.results)

    def declare(self, local, value):
        """A new variable."""
        type = local.type
        if self.by_reference(local):
            cell = self.new_memory(type)
            self.places[local] = "memory", cell
            if value is not None:
                self.write(cell, type, value, True)
        elif scalars(type) is None:
            place = self.own_memory(t.size(type), max(t.layout(type)[1], 1))
            self.places[local] = "memory", place
            if value is None:
                self.clear(place, t.size(type))
            else:
                self.move(place, value[0], type)
        elif not local.writes:
            self.places[local] = "value", self.nothing(type) if value is None else value
        else:
            place = self.places[local] = "slots", self.slots(type)
            self.store(place, type, self.nothing(type) if value is None else value)

    # Closures

    def captures_of(self, function):
        """(key, type, value) for what a literal takes from around it."""
        found = []
        for key in function.captures:
            if isinstance(key, objects.Local):
                place = self.places.get(key)
                if place is None:
                    raise GoError("internal error: no place for the captured variable " + key.name, None, key.pos)
                if self.by_reference(key):
                    found.append((key, t.POINTER, [place[1]]))
                else:
                    found.append((key, key.type, self.load(place, key.type)))
            else:  # The function whose deferred calls a loop over a function adds to.
                found.append((key, t.POINTER, [self.frame if key is self.function else self.places[key][1]]))
        return found

    def literal_value(self, e, more=()):
        function = e.x
        captured = self.captures_of(function) + list(more)
        known = self.module.literals
        if not captured and function in known:
            return [self.module.function_object("@" + known[function])]
        name = mangled(function_symbol(function))
        if name in known.values():
            name = self.module.unique(name)
        known[function] = name
        made, offsets = self.closure("@" + name, [(type, value) for _, type, value in captured])
        writer = Body(self.module)
        writer.write_function(function, name, False, [(key, type) for key, type, _ in captured], offsets)
        return made

    def take_captured(self, captured, offsets):
        context = "ptr", "%context"
        for (key, type), offset in zip(captured, offsets):
            address = self.add(context, offset)
            if isinstance(key, objects.Local):
                if self.by_reference(key):
                    self.places[key] = "memory", self.read_part(address, "ptr")
                else:
                    self.places[key] = "memory", address
            else:
                self.places[key] = "memory", self.read_part(address, "ptr")
                if isinstance(key, Function):
                    self.frame = self.places[key][1]

    # Statements

    def block(self, statements):
        for statement in statements:
            if not self.live and statement[0] != "label":
                continue  # Nothing outside can jump into the blocks of a statement.
            mark = len(self.used)
            _STATEMENTS[statement[0]](self, *statement[1:])
            self.release(mark)
            if self.ready:
                lost = next(filter(acts, self.ready), None)
                if lost is not None:
                    raise GoError("internal error: the result of a call is not used: %r" % lost, None, self.pos)
                self.ready = {}  # Parts of a literal that is a constant as a whole.

    def do(self, e):
        if e.op == "call":
            self.call_expression(e)
        else:
            self.order([e])
            self.value(e)

    def send(self, channel, value):
        self.order([channel, value])
        channel = self.part(channel)
        place = self.in_memory(value.type, self.value(value))
        self.runtime("chansend1", [channel], [place])

    def define(self, local, e):
        if e is not None:
            self.order([e])
        if local is None:
            self.value(e)
            return
        if e is None:
            self.declare(local, None)
            return
        if scalars(local.type) is None:
            # What the expression reads can be an older variable in the same memory, from the last round of a loop.
            if self.by_reference(local):
                cell = self.new_memory(local.type)
                self.into(e, cell, True)
                self.places[local] = "memory", cell
            else:
                place = self.own_memory(t.size(local.type), max(t.layout(local.type)[1], 1))
                self.into(e, place, True)
                self.places[local] = "memory", place
            return
        self.declare(local, self.value(e))

    def target(self, place):
        """What has to be known of a target before the values: (kind, where)."""
        if place is None or isinstance(place, objects.Local):
            return None
        if place.op == "map index":
            return "map", (self.part(place.x), self.held(place.y.type, self.value(place.y)))
        return self.place(place)

    def put(self, place, known, value):
        if place is None:
            return
        if isinstance(place, objects.Local):
            self.declare(place, value)
        elif known[0] == "map":
            value = self.held(place.type, value)
            where = self.map_place(place.x.type, *known[1])
            self.write(where, place.type, value)
        else:
            self.store(known, place.type, value)

    def assign(self, places, values):
        if len(places) == 1:
            place, e = places[0], values[0]
            self.order([place, e] if isinstance(place, E) and place.op not in ("local", "global") else [e])
            if place is None:
                self.value(e)
                return
            known = self.target(place)
            if known[0] == "memory" and scalars(e.type) is None and e.op == "call":
                self.move(known[1], self.value(e)[0], e.type)
                return
            self.put(place, known, self.value(e))
            return
        self.order([*places, *values])
        known = [self.target(place) for place in places]
        found = [self.held(e.type, self.value(e)) for e in values]
        for place, one, value in zip(places, known, found):
            self.put(place, one, value)

    def assign_parts(self, places, given, parts):
        if given.op == "call":
            self.order(places, True)
        else:
            self.order([*places, given.x, given.y], given.op == "receive")
        found = self.values(given)
        known = [self.target(place) for place in places]
        before, self.parts = self.parts, found
        values = [None if one is None else self.value(one) for one in parts]
        self.parts = before
        for place, one, value in zip(places, known, values):
            if place is not None:
                self.put(place, one, value)

    def operate(self, place, e):
        before = self.old
        self.order([place, e])
        if place.op == "map index":
            channel, key = self.target(place)[1]
            type = place.x.type
            self.old = lambda: self.read(self.map_read(type, channel, key, False)[0][0], place.type)
            value = self.held(place.type, self.value(e))
            self.write(self.map_place(type, channel, key), place.type, value)
        else:
            where = self.place(place)
            self.old = lambda: self.load(where, place.type)
            self.store(where, place.type, self.value(e))
        self.old = before

    # go and defer

    def started(self, e):
        """A call that happens later, as a value of type `func()`. What it needs is found now."""
        captured = []

        def keep(type, value):
            local = objects.Local("x", type, None, e.pos)
            captured.append((local, self.held(type, value)))
            return E("local", type, e.pos, local)

        if e.op == "call":
            function, arguments = e.x, e.y
            if function.op == "literal" and not arguments and not function.type.results:
                return self.value(function)
            if isinstance(arguments, E):
                self.order(self.needed(function), True)
                before, self.parts = self.parts, [self.held(type, one) for type, one in zip(
                    arguments.x.type.elements, self.values(arguments.x))]
            else:
                self.order([*self.needed(function), *arguments])
            if function.op == "method":
                function = E("method", function.type, e.pos, keep(function.y.receiver, self.value(function.x)),
                             function.y)
            elif function.op == "interface method":
                value = self.value(function.x)
                self.nil_check(value[0])
                function = E(function.op, function.type, e.pos, keep(function.x.type, value), function.y)
            elif function.op != "function":
                if function.op != "literal" and not arguments and not function.type.underlying.results:
                    return self.value(function)
                function = keep(function.type, self.value(function))
            if isinstance(arguments, E):
                arguments = [keep(one.type, self.value(one)) for one in arguments.y]
                self.parts = before
            else:
                arguments = [keep(one.type, value) for one, value in zip(arguments, self.evaluated(arguments))]
            later = E("call", e.type, e.pos, function, arguments)
        elif e.op == "builtin":
            before = self.parts
            self.order(e.y)
            if e.z is not None:
                self.parts = [self.held(type, one) for type, one in zip(e.z.type.elements, self.values(e.z))]
            later = E("builtin", e.type, e.pos, e.x, [
                one if one.op in ("const", "nil") else keep(one.type, self.value(one)) for one in e.y])
            self.parts = before
        else:
            self.order([e.x])
            later = E(e.op, e.type, e.pos, keep(e.x.type, self.value(e.x)), e.y, e.z)
        name = self.module.unique("later")
        made, offsets = self.closure("@" + name, [(local.type, value) for local, value in captured])
        writer, nothing = Body(self.module), shape((), ())
        writer.take(captured, offsets)
        if e.op == "call":
            # The function can ask whether a deferred call runs it directly.
            writer.runtime("deferredframe", [writer.library("ptr", "llvm.frameaddress.p0", ("i32", "0"))])
        writer.do(later)
        if writer.live:
            writer.give_back(nothing, [], None)
        writer.finish(name, nothing, context=True, internal=True)
        return made

    def go(self, e):
        self.runtime("newproc", self.started(e))

    def defer(self, e):
        if e.op == "builtin" and e.x == "recover":
            self.runtime("deferproc", [self.frame], [("ptr", "null")])
            return
        self.runtime("deferproc", [self.frame], self.started(e))

    def returned(self, expressions):
        function = self.function
        if expressions is not None:
            self.order(expressions)
        if function.range_body is not None:
            if expressions is not None:
                frame = function.frame
                values = [self.held(one.type, self.value(one)) for one in expressions]
                for local, value in zip(frame.results, values):
                    self.store(self.places[local], local.type, value)
            self.leave_body("return", None)
            return
        if expressions is None:
            self.leave(None)
            return
        if len(expressions) == 1:
            one = expressions[0]
            if self.result_shape.memory and not function.defers and not function.named_results:
                # The caller's memory can be what the expression reads, except for memory made here.
                self.leave([self.value(one)])
                return
            self.leave([self.value(one)])
            return
        self.leave([self.held(one.type, self.value(one)) for one in expressions])

    def return_parts(self, given, parts):
        before, self.parts = self.parts, self.values(given)
        values = [self.value(one) for one in parts]
        self.parts = before
        if self.function.range_body is not None:
            for local, value in zip(self.function.frame.results, values):
                self.store(self.places[local], local.type, value)
            self.leave_body("return", None)
            return
        self.leave(values)

    def leave(self, values):
        """The end of the function. `values` is None if the results are in their variables."""
        if not self.live:
            return
        if self.function.defers:
            if values is not None:
                for local, value in zip(self.results, values):
                    self.store(self.places[local], local.type, value)
            self.finish_deferred()
            return
        if values is None:
            values = [self.load(self.places[one], one.type) for one in self.results]
        elif any(one in self.places and self.by_reference(one) for one in self.results):
            pass  # Nobody can look at the variables any more.
        self.give_back(self.result_shape, values, self.out)

    # Jumps

    def user_label(self, label):
        found = self.labels.get(label)
        if found is None:
            found = self.labels[label] = self.label()
        return found

    def at_label(self, label):
        if label.used or self.live:
            self.start(self.user_label(label), always=label.used)

    def goto(self, label):
        self.poll()
        self.jump(self.user_label(label))

    def leave_loop(self, target):
        self.leave_target("break", target)

    def next_round(self, target):
        self.leave_target("continue", target)

    def leave_target(self, word, target):
        found = self.targets.get(target)
        if found is not None:
            self.jump(found[0 if word == "break" else 1])
        elif target is self.function.range_body:
            self.give_back(self.result_shape, [[("i1", "false" if word == "break" else "true")]], self.out)
        else:
            self.leave_body(word, target)

    def leave_body(self, word, target):
        """Leave the body of a loop over a function for a place outside of the loop."""
        codes = self.function.range_body.places
        number = codes.setdefault((word, target), len(codes) + 1)
        state = self.places[self.function.range_body][1]
        self.emit("store i64 " + str(number) + ", ptr " + state[1])
        self.give_back(self.result_shape, [[("i1", "false")]], self.out)

    def fall_through(self):
        self.jump(self.following)

    def poll(self):
        """Let other goroutines run if this one has had its time."""
        if not self.polls or not self.live:
            return
        wanted = self.give("i32", "load volatile i32, ptr " + self.module.variable(
            self.program.packages["runtime"].names["preempt"])[1])
        stay, rest = self.label(), self.label()
        self.choose(self.give("i1", "icmp eq i32 " + wanted[1] + ", 0"), stay, rest)
        self.start(rest)
        self.runtime("preempted")
        self.start(stay)

    # Control

    def if_statement(self, condition, then, otherwise):
        yes, no, done = self.label(), self.label(), self.label()
        mark = len(self.used)
        self.branch(condition, yes, no if otherwise else done)
        self.release(mark)
        self.start(yes)
        self.block(then)
        if otherwise:
            self.jump(done)
            self.start(no)
            self.block(otherwise)
        self.start(done)

    def for_statement(self, condition, post, body, target, fresh):
        again, inside, following, done = self.label(), self.label(), self.label(), self.label()
        self.targets[target] = done, following
        # Each round has its own variables, and the next one starts with the values of this one.
        cells = [(local, self.room("ptr")) for local in fresh if self.by_reference(local)]
        for local, slot in cells:
            self.emit("store ptr " + self.places[local][1][1] + ", ptr " + slot[1])
        self.jump(again)
        self.start(again)
        for local, slot in cells:
            self.places[local] = "memory", self.give("ptr", "load ptr, ptr " + slot[1])
        if condition is not None:
            mark = len(self.used)
            self.branch(condition, inside, done)
            self.release(mark)
            self.start(inside)
        self.block(body)
        self.start(following)
        if self.live:
            for local, slot in cells:
                cell = self.new_memory(local.type)
                self.write(cell, local.type, self.load(self.places[local], local.type), True)
                self.emit("store ptr " + cell[1] + ", ptr " + slot[1])
                self.places[local] = "memory", cell
            self.block(post)
            self.poll()
            self.jump(again)
        self.start(done)

    def loop(self, count, per_round, body, target):
        """Rounds with a number from 0 on. `count()` is asked before each round."""
        slot = self.room("i64")[1]
        self.emit("store i64 0, ptr " + slot)
        again, inside, following, done = self.label(), self.label(), self.label(), self.label()
        self.targets[target] = done, following
        self.jump(again)
        self.start(again)
        number = self.give("i64", "load i64, ptr " + slot)
        self.choose(self.give("i1", "icmp slt i64 " + number[1] + ", " + count[1]), inside, done)
        self.start(inside)
        mark = len(self.used)
        per_round(number)
        self.release(mark)
        self.block(body)
        self.start(following)
        if self.live:
            self.emit("store i64 " + self.give("i64", "add i64 " + self.give("i64", "load i64, ptr " + slot)[1]
                                               + ", 1")[1] + ", ptr " + slot)
            self.poll()
            self.jump(again)
        self.start(done)

    def round_values(self, places, types, values):
        """Give the variables of a loop, or what stands in their place, the values of this round. What the places name is
        found before any of them changes."""
        known = [self.target(place[0]) if isinstance(place, tuple) else None for place in places]
        if known[0] is not None and places[-1] is not None:
            values = [self.held(type, value) for type, value in zip(types, values)]
        for place, type, where, value in zip(places, types, known, values):
            if isinstance(place, objects.Local):
                self.declare(place, self.held(type, value) if scalars(type) is None else value)
            elif place is not None:
                before, self.parts = self.parts, [value]
                self.put(place[0], where, self.value(place[1]))
                self.parts = before

    def range_statement(self, kind, x, places, types, body, target):
        key, second = places
        self.order([x])
        if kind == "int":
            self.range_int(x, key, types[0], body, target)
        elif kind == "array":
            pointer = isinstance(x.type.underlying, t.Pointer)
            under = (x.type.underlying.element if pointer else x.type).underlying
            if pointer:
                address = self.part(x)
            elif second is None:
                address = None
            else:
                address = self.value(x)
                if not address:
                    address = [("ptr", "null")]
                copy = self.own_memory(t.size(under))
                self.move(copy, address[0], under)
                address = copy
            self.range_elements(address, ("i64", str(under.length)), under.element, places, body, target)
        elif kind == "slice":
            address, length = self.first(x, 2)
            self.range_elements(address, length, types[1], places, body, target)
        elif kind == "string":
            self.range_string(x, places, body, target)
        elif kind == "map":
            self.range_map(x, places, types, body, target)
        else:
            self.range_channel(x, key, types[0], body, target)

    def range_elements(self, address, length, element, places, body, target):
        size = t.size(element)

        def start(number):
            value = None if places[1] is None else self.read(self.element(address, number, size), element)
            self.round_values(places, (t.INT, element), ([number], value))

        self.loop(length, start, body, target)

    def range_int(self, x, key, type, body, target):
        part = self.part(x)
        slot = self.room(part[0])[1]
        self.emit("store " + part[0] + " 0, ptr " + slot)
        again, inside, following, done = self.label(), self.label(), self.label(), self.label()
        self.targets[target] = done, following
        self.jump(again)
        self.start(again)
        number = self.give(part[0], "load " + part[0] + ", ptr " + slot)
        signed = t.group(x.type) == "int"
        self.choose(self.give("i1", "icmp " + ("s" if signed else "u") + "lt " + part[0] + " " + number[1] + ", "
                              + part[1]), inside, done)
        self.start(inside)
        self.round_values([key], [type], [[number]])
        self.block(body)
        self.start(following)
        if self.live:
            old = self.give(part[0], "load " + part[0] + ", ptr " + slot)
            self.emit("store " + part[0] + " " + self.give(part[0], "add " + part[0] + " " + old[1] + ", 1")[1]
                      + ", ptr " + slot)
            self.poll()
            self.jump(again)
        self.start(done)

    def range_string(self, x, places, body, target):
        address, length = self.value(x)
        slot, after = self.room("i64")[1], self.room("i64")[1]
        self.emit("store i64 0, ptr " + slot)
        again, inside, following, done = self.label(), self.label(), self.label(), self.label()
        self.targets[target] = done, following
        self.jump(again)
        self.start(again)
        number = self.give("i64", "load i64, ptr " + slot)
        self.choose(self.give("i1", "icmp slt i64 " + number[1] + ", " + length[1]), inside, done)
        self.start(inside)
        rune = self.room("i32")[1]
        byte = self.read_part(self.element(address, number, 1), "i8")
        small, large, ready = self.label(), self.label(), self.label()
        self.choose(self.give("i1", "icmp sge i8 " + byte[1] + ", 0"),
                    small, large)
        self.start(small)
        self.emit("store i32 " + self.give("i32", "zext i8 " + byte[1] + " to i32")[1] + ", ptr " + rune)
        self.emit("store i64 " + self.give("i64", "add i64 " + number[1] + ", 1")[1] + ", ptr " + after)
        self.jump(ready)
        self.start(large)
        found = self.runtime("decoderune", [address, length], [number])
        self.emit("store i32 " + found[0][0][1] + ", ptr " + rune)
        self.emit("store i64 " + found[1][0][1] + ", ptr " + after)
        self.jump(ready)
        self.start(ready)
        value = None if places[1] is None else [self.give("i32", "load i32, ptr " + rune)]
        self.round_values(places, (t.INT, t.INT32), ([number], value))
        self.block(body)
        self.start(following)
        if self.live:
            self.emit("store i64 " + self.give("i64", "load i64, ptr " + after)[1] + ", ptr " + slot)
            self.poll()
            self.jump(again)
        self.start(done)

    def range_map(self, x, places, types, body, target):
        iterator = self.program.packages["internal/runtime/maps"].names["Iter"].type()
        place = self.own_memory(t.size(iterator))
        self.clear(place, t.size(iterator))
        self.runtime("mapIterStart", [self.module.descriptor(x.type)], [self.part(x)], [place])
        again, inside, following, done = self.label(), self.label(), self.label(), self.label()
        self.targets[target] = done, following
        self.jump(again)
        self.start(again)
        key = self.read_part(place, "ptr")
        self.choose(self.give("i1", "icmp eq ptr " + key[1] + ", null"), done, inside)
        self.start(inside)
        mark = len(self.used)
        value = None
        if places[1] is not None:
            element = self.read_part(self.add(place, 8), "ptr")
            value = self.held(types[1], self.read(element, types[1]))
        self.round_values(places, types, (None if places[0] is None else self.read(key, types[0]), value))
        self.release(mark)
        self.block(body)
        self.start(following)
        if self.live:
            self.runtime("mapIterNext", [place])
            self.poll()
            self.jump(again)
        self.start(done)

    def range_channel(self, x, key, type, body, target):
        channel, place = self.part(x), self.own_memory(max(t.size(type), 1))
        again, inside, done = self.label(), self.label(), self.label()
        self.targets[target] = done, again
        self.jump(again)
        self.start(again)
        found = self.runtime("chanrecv2", [channel], [place])[0][0]
        self.choose(found, inside, done)
        self.start(inside)
        self.round_values([key], [type], [self.read(place, type)])
        self.block(body)
        self.jump(again)
        self.start(done)

    def range_function(self, x, literal, target):
        self.order([x])
        iterator = self.value(x)
        target.places = {}
        state = self.new_memory(t.INT)
        body = self.literal_value(literal, [(target, t.POINTER, [state])])
        code = self.read_part(iterator[0], "ptr")
        self.call(code[1], shape(x.type.underlying.parameters, ()), [body], context=iterator[0])
        if target.places:
            number = self.give("i64", "load i64, ptr " + state[1])
            for (word, goal), code in target.places.items():
                here, after = self.label(), self.label()
                self.choose(self.give("i1", "icmp eq i64 " + number[1] + ", " + str(code)), here, after)
                self.start(here)
                if word == "return":
                    if self.function.range_body is not None:
                        self.leave_body("return", None)
                    else:
                        self.leave(None)
                else:
                    self.leave_target(word, goal)
                self.start(after)

    def switch(self, tag, clauses, target):
        done = self.label()
        self.targets[target] = done, None
        labels = [self.label() for _ in clauses]
        otherwise = done
        numbers = self.cases(tag, clauses)
        for label, (tests, _) in zip(labels, clauses):
            if tests is None:
                otherwise = label
        if numbers is not None:
            part = self.load(self.places[tag], tag.type)[0]
            rows = " ".join(part[0] + " " + str(number) + ", label %" + labels[at] for number, at in numbers.items())
            if self.live:
                self.lines.append("  switch " + part[0] + " " + part[1] + ", label %" + otherwise + " [ " + rows + " ]")
                self.reached.update([otherwise] + [labels[at] for at in numbers.values()])
                self.live = False
        else:
            for label, (tests, _) in zip(labels, clauses):
                for test in tests or ():
                    more, mark = self.label(), len(self.used)
                    self.branch(test, label, more)
                    self.release(mark)
                    self.start(more)
            self.jump(otherwise)
        before = self.following
        for number, (label, (_, body)) in enumerate(zip(labels, clauses)):
            self.start(label)
            self.following = labels[number + 1] if number + 1 < len(labels) else None
            self.block(body)
            self.jump(done)
        self.following = before
        self.start(done)

    @staticmethod
    def cases(tag, clauses):
        """{number: clause} if all cases are numbers."""
        if tag is None or not t.is_integer(tag.type):
            return None
        found, count = {}, 0
        bits = tag.type.underlying.size * 8
        for at, (tests, _) in enumerate(clauses):
            for test in tests or ():
                while test.op == "same":
                    test = test.x
                if test.op != "compare" or test.y.op != "const" or test.x.op != "local":
                    return None
                number = test.y.x
                found.setdefault(number - (1 << bits) if number >> bits - 1 > 0 else number, at)
                count += 1
        return found if count > 3 else None

    def type_switch(self, x, clauses, target):
        done = self.label()
        self.targets[target] = done, None
        own = x.type
        self.order([x])
        value = self.value(x)
        word = self.dynamic_type(own, value)
        labels = [self.label() for _ in clauses]
        otherwise, tables = done, {}
        for at, (types, variable, _) in enumerate(clauses):
            if types is None:
                otherwise = labels[at]
                continue
            for type in types:
                more = self.label()
                if type is None:
                    good = self.give("i1", "icmp eq ptr " + word[1] + ", null")
                elif isinstance(type.underlying, t.Interface):
                    if not type.underlying.methods:
                        good = self.give("i1", "icmp ne ptr " + word[1] + ", null")
                    else:
                        table = self.runtime("tryinterface", [self.module.descriptor(type)], [word])[0][0]
                        good = self.give("i1", "icmp ne ptr " + table[1] + ", null")
                        if len(types) == 1:
                            tables[at] = table
                else:
                    good = self.give("i1", "icmp eq ptr " + word[1] + ", " + self.module.descriptor(type)[1])
                self.choose(good, labels[at], more)
                self.start(more)
        self.jump(otherwise)
        for at, (types, variable, body) in enumerate(clauses):
            self.start(labels[at])
            if variable is not None and self.live:
                if types is not None and len(types) == 1 and types[0] is not None:
                    type = types[0]
                    if isinstance(type.underlying, t.Interface):
                        found = [tables[at] if type.underlying.methods else word, value[1]]
                    else:
                        found = self.unboxed(type, value[1])
                else:
                    found = value
                self.declare(variable, found)
            self.block(body)
            self.jump(done)
        self.start(done)

    def select(self, clauses, target):
        done = self.label()
        self.targets[target] = done, None
        cases = [(at, case) for at, (case, _) in enumerate(clauses) if case[0] != "default"]
        default = next((at for at, (case, _) in enumerate(clauses) if case[0] == "default"), None)
        sends = [one for one in cases if one[1][0] == "send"]
        receives = [one for one in cases if one[1][0] != "send"]
        prepared = {}
        for at, case in cases:  # In the order of the source.
            self.order([case[1]])
            if case[0] == "send":
                channel = self.part(case[1])
                self.order([case[2]])
                value = self.in_memory(case[2].type, self.held(case[2].type, self.value(case[2])))
                prepared[at] = channel, value
            else:
                channel = self.part(case[1])
                prepared[at] = channel, self.scratch(max(t.size(case[1].type.underlying.element), 1))
        labels = [self.label() for _ in clauses]
        if not cases:
            if default is None:
                self.runtime("block")
                self.stop()
                self.start(done)
                return
            self.jump(labels[default])
            chosen = received = None
        else:
            count = len(cases)
            rows, order = self.own_memory(16 * count), self.own_memory(4 * count)
            for number, (at, _) in enumerate([*sends, *receives]):
                self.write_part(self.add(rows, 16 * number), prepared[at][0])
                self.write_part(self.add(rows, 16 * number + 8), prepared[at][1])
            found = self.runtime("selectgo", [rows], [order], [("ptr", "null")], [("i64", str(len(sends)))],
                                 [("i64", str(len(receives)))], [("i1", "true" if default is None else "false")])
            chosen, received = found[0][0], found[1]
            for number, (at, _) in enumerate([*sends, *receives]):
                more = self.label()
                self.choose(self.give("i1", "icmp eq i64 " + chosen[1] + ", " + str(number)), labels[at], more)
                self.start(more)
            if default is not None:
                self.jump(labels[default])
            self.stop()
        for at, (case, body) in enumerate(clauses):
            self.start(labels[at])
            if case[0] == "receive" and self.live:
                type = case[1].type.underlying.element
                self.round_values(case[3], (type, t.BOOL), (self.read(prepared[at][1], type), received))
            self.block(body)
            self.jump(done)
        self.start(done)


def write_wrapper(module, type, name, package, code):
    """The method of a type for a table of methods: its first parameter is the word of data in an interface."""
    found = lookup.signature(lookup.lookup(type, name, package))
    writer = Body(module)
    wanted = shape((method_word(type),) + found.parameters, found.results)
    values, out, _ = writer.receive(wanted)
    word = values[0][0] if scalars(method_word(type)) is not None else writer.read_part(values[0][0], "ptr")
    if not direct(type):
        writer.nil_check(word)
    receiver = writer.unboxed(type, word)
    writer.give_back(wanted, writer.call_method(type, name, package, receiver, values[1:]), out)
    writer.finish(code, wanted)


_STATEMENTS = {
    "block": Body.block, "do": Body.do, "send": Body.send, "define": Body.define, "assign": Body.assign,
    "assign parts": Body.assign_parts, "operate": Body.operate, "go": Body.go, "defer": Body.defer,
    "return": Body.returned, "return parts": Body.return_parts, "goto": Body.goto, "label": Body.at_label,
    "break": Body.leave_loop, "continue": Body.next_round, "fallthrough": Body.fall_through,
    "if": Body.if_statement, "for": Body.for_statement, "range": Body.range_statement,
    "range function": Body.range_function, "switch": Body.switch, "type switch": Body.type_switch,
    "select": Body.select,
}
