"""Statements and functions as terms of the functional layer."""
from dataclasses import dataclass, field

from pcc.ir.functional import (
    Call, Field, Global, If, Int, Jump, Lambda, Let, LetRec, Make, Raise, Steps, Stop, Suspend, Switch, Var,
)

from . import tree
from .blocks import (
    CELL, FINISHED, FUNCTION, LEFT, MISSING, NOTHING, OBJECT_PROTOTYPE, PACKED, RETURNED, SUSPENDED, THROWN, TUPLE,
    UNDEFINED, UNREADY, Block, Value, text_of,
)
from .call_lowering import CallLowering
from .tree import Name


@dataclass(eq=False)
class Frame:
    """One function of the layer: a function of the program, or one of its loops."""
    outer: object = None
    kept: tuple = ()  # Variables whose values a loop gives back.
    direct: bool = True  # A `return` gives the result of the function itself.
    rest: tuple = ()  # Statements that every end of a direct loop runs.
    exits: list = field(default_factory=list)  # (kind, target) of the jumps that leave a loop.
    returned: bool = False  # A `return` leaves it.
    escapes: bool = False  # The loop gives back objects that say where control goes.
    source: object = None  # What a `for...of` must close if it ends early.


@dataclass(eq=False)
class Landing:
    """Where the jumps to one statement go."""
    frame: Frame
    changed: tuple = ()
    after: object = None  # The join behind a `switch` or labeled statement.
    again: object = None  # The join before the next round of a loop.


class StatementLowering(CallLowering):

    # Blocks. `ends_function` tells that nothing follows the statements at hand in their function.

    def statements(self, nodes):
        ends = self.ends_function
        for index, node in enumerate(nodes):
            if self.block.last is not None:
                break
            rest = nodes[index + 1:]
            if ends and isinstance(node, (tree.Loop, tree.ForOf)) and self.is_last_loop(node, rest):
                self.loop(node, tuple(rest))
                break
            self.ends_function = ends and not rest and isinstance(node, (tree.Block, tree.If))
            self.statement(node)
        self.ends_function = ends

    def is_last_loop(self, node, rest):
        """Whether the loop can end the function itself, because only a simple `return` can follow it."""
        if not node.returns or node.escapes or not self.frame.direct:
            return False
        return not rest or len(rest) == 1 and isinstance(rest[0], tree.Return) and (
            rest[0].value is None or isinstance(rest[0].value, (tree.Constant, Name)))

    def statement(self, node):
        getattr(self, "run_" + type(node).__name__.lower())(node)

    def run_block(self, node):
        self.open_scope(node.bindings)
        self.statements(node.statements)

    def open_scope(self, bindings):
        """Make the cells that functions older than the values share with them."""
        for binding in bindings:
            if self.storage(binding) == "cell" and binding.early and not binding.outermost:
                self.names[binding] = self.let(Make(CELL, (UNREADY,)), None, binding.name)

    def run_functions(self, node):
        known = [(binding, function) for binding, function in node.functions if self.is_known(binding)]
        for binding, _ in known:
            self.program.codes[binding] = Var(self.fresh(binding.name))
        codes = tuple((self.program.codes[binding].name, self.code(function)) for binding, function in known)
        if codes:
            self.block.steps.append(("rec", codes))
        for binding, function in node.functions:
            if not self.is_known(binding):
                self.start(binding, self.function_value(function))
            elif binding.valued:
                self.start(binding, self.function_object(self.program.codes[binding], function))

    def run_evaluate(self, node):
        self.effect(node.expression)

    def run_declare(self, node):
        value = node.value
        if isinstance(node.target, Name):
            binding = node.target.binding
            if isinstance(value, tree.Function) and binding.code is value and self.is_known(binding):
                self.run_functions(tree.Functions(node.position, [(binding, value)]))
                return
        value = NOTHING if value is None else self.atom(self.expression(value))
        self.bind_target(node.target, value, node.value)

    def bind_target(self, target, value, source=None):
        """Declare the names of a pattern."""
        if isinstance(target, Name):
            if target.binding.kind == "var" or target.binding.outermost:
                self.store(target.binding, value)
            else:
                self.start(target.binding, value)
        else:
            self.destructure(target, value, self.bind_target, source)

    def run_classdeclaration(self, node):
        self.start(node.binding, self.class_value(node.value, node.binding))
        self.static_parts(node.value, node.binding)

    def run_enum(self, node):
        self.start(node.binding, self.enum_value(node))

    def enum_value(self, node):
        """An object with each member and, for a number, its name under the number."""
        found = self.let(self.runtime("new_object", OBJECT_PROTOTYPE)).term
        for name, value in node.members:
            constant = self.expression(tree.Constant(node.position, value if isinstance(value, str) else float(value)))
            self.do(self.runtime("define", found, self.key(name), constant.term))
            if not isinstance(value, str):
                back = self.expression(tree.Constant(node.position, name))
                self.do(self.runtime("define", found, self.key(self.text_key(float(value))), back.term))
        return Value(found)

    # Conditions.

    def run_if(self, node):
        test = self.test(node.test)
        if isinstance(test, Int):
            chosen = node.yes if test.value else node.no
            if chosen is not None:
                self.statement(chosen)
            return
        first, second = self.path(node.yes), self.path(node.no)
        self.block.leaves = self.block.leaves or first.block.leaves or second.block.leaves
        if first.block.last is not None and second.block.last is not None:
            self.block.last = If(test, first.block.close(), second.block.close())
        elif first.block.last is not None or second.block.last is not None:
            dead, live, step = (first, second, "if") if first.block.last is not None else (second, first, "unless")
            self.block.steps.append((step, test, dead.block.close()))
            self.block.steps.extend(live.block.steps)
            self.names = {binding: live.names[binding] for binding in self.names if binding in live.names}
        else:
            self.meet(test, first, second)

    def path(self, node):
        def run():
            if node is not None:
                self.statement(node)
        return self.branch(run)

    def meet(self, test, first, second):
        """Go on after two branches that both reach their end."""
        changed = self.changed(first, second)
        if len(changed) > 1 or first.block.leaves or second.block.leaves:
            name = self.fresh("join")
            ends = [branch.block.close(Jump(name, tuple(self.current(changed, branch.names))))
                    for branch in (first, second)]
            self.enter_join(name, changed, If(test, *ends))
            return
        ends = [branch.block.close(self.current(changed, branch.names)[0] if changed else Int(0))
                for branch in (first, second)]
        if changed:
            name = self.fresh(changed[0].name)
            self.block.let(name, If(test, *ends))
            self.rename(changed, [name])
        elif first.block.steps or second.block.steps:
            self.do(If(test, *ends))

    # Jumps.

    def run_return(self, node):
        value = NOTHING if node.value is None else self.plain(self.expression(node.value))
        self.give_back(value)

    def give_back(self, value):
        self.close_source()
        self.frame.returned = True
        self.block.end(value.term if self.frame.direct else Make(RETURNED, (value.term,)))

    def run_throw(self, node):
        self.throw(self.term(node.value))

    def throw(self, term):
        if self.program.catches:
            self.block.last = Raise(term)
            return
        self.do(self.runtime("uncaught", term))
        self.block.last = Stop(b"", 1)

    def run_break(self, node):
        self.jump("break", node.target)

    def run_continue(self, node):
        self.jump("continue", node.target)

    def jump(self, kind, target):
        landing = self.landings[target]
        if landing.frame is not self.frame or kind == "break" and landing.after is None:
            self.close_source()
        if landing.frame is not self.frame:
            if (kind, target) not in self.frame.exits:
                self.frame.exits.append((kind, target))
            tag = LEFT + self.frame.exits.index((kind, target))
            self.block.end(Make(tag, tuple(self.current(self.frame.kept))))
        elif kind == "break" and landing.after is None:
            self.finish_loop()
        else:
            name = landing.after if kind == "break" else landing.again
            self.block.end(Jump(name, tuple(self.current(landing.changed))))

    def close_source(self):
        if self.frame.source is not None:
            self.do(self.runtime("close_iterator", self.frame.source))

    def run_labeled(self, node):
        if not node.broken:
            self.run_nested(node.body)
            return
        landing = self.land(node)
        landing.after = self.fresh("after")
        self.ends_function = False
        self.enter_landing(landing, self.path(node.body))

    def run_nested(self, node):
        if node is not None:
            self.statement(node)

    def land(self, node):
        """Note the variables that a statement assigns, which its jumps carry."""
        changed = tuple(binding for binding in self.names
                        if binding in node.assigned and self.storage(binding) == "value")
        landing = self.landings[node] = Landing(self.frame, changed)
        return landing

    def enter_landing(self, landing, branch):
        jump = Jump(landing.after, tuple(self.current(landing.changed, branch.names)))
        self.block.leaves = self.block.leaves or branch.block.leaves
        self.enter_join(landing.after, landing.changed, branch.block.close(jump))
        landing.after = None

    def run_switch(self, node):
        subject = self.atom(self.expression(node.subject))
        landing = self.land(node)
        landing.after = self.fresh("after")
        branch = self.branch(lambda: self.switch_body(node, subject, landing))
        self.enter_landing(landing, branch)

    def switch_body(self, node, subject, landing):
        """The clauses as joins, each inside of the next one, and in the middle the choice."""
        self.open_scope(node.bindings)
        names = [self.fresh("case") for _ in node.cases]
        following = [*names[1:], landing.after]
        for index in range(len(node.cases) - 1, -1, -1):
            # A clause is entered with the values of the assigned variables at the jump.
            parameters = [self.fresh(binding.name) for binding in landing.changed]

            def run():
                self.rename(landing.changed, parameters)
                self.statements(node.cases[index][1])

            clause = self.branch(run)
            end = Jump(following[index], tuple(self.current(landing.changed, clause.names)))
            self.block.leaves = self.block.leaves or clause.block.leaves
            self.block.steps.append(("clause", names[index], tuple(parameters), clause.block.close(end)))
        other = landing.after
        for (test, _), name in zip(node.cases, names):
            if test is None:
                other = name
                continue
            found = self.operate("===", subject, self.plain(self.expression(test))).term
            jump = Jump(name, tuple(self.current(landing.changed)))
            self.block.steps.append(("if", found, jump))
        self.block.last = Jump(other, tuple(self.current(landing.changed)))

    # Functions.

    def lower_function(self, node):
        if node.own is not None:
            binding = node.own
            self.open_scope([binding])
            self.program.codes[binding] = Var(self.fresh(binding.name))
            self.block.steps.append(("rec", ((self.program.codes[binding].name, self.code(node)),)))
            value = self.atom(self.function_object(self.program.codes[binding], node))
            if binding in self.names:
                self.store(binding, value)
            return value
        return self.function_value(node)

    def function_value(self, function):
        return self.function_object(self.code(function), function)

    def function_object(self, code, function):
        kind = ("AsyncGeneratorFunction" if function.generator and function.waits
                else "GeneratorFunction" if function.generator else "AsyncFunction" if function.waits
                else "constructor" if function.constructs else "")
        info = self.program.info(function.name, function.expected, kind, function.text)
        return self.let(Make(FUNCTION, (code, Int(self.kind_of(function)), Int(info), UNDEFINED)))

    def code(self, function, before=None):
        """The Lambda of a function. Its first parameter is `this`; `before` runs ahead of the body."""
        saved = (self.block, self.names, self.frame, self.this, self.around, self.ends_function, self.landings)
        cells, self.celled = self.celled, frozenset()
        self.block, self.names, self.frame = Block(), dict(self.names), Frame()
        self.around, self.ends_function, self.landings = frozenset(), True, {}
        this = self.fresh("this")
        if not function.arrow:
            self.this = Value(Var(this))
        parameters = self.enter_parameters(function)
        for binding in function.hoisted:
            self.start(binding, NOTHING)
        if before is not None:
            before()
        if function.waits and not function.generator:
            # Also an error of a parameter settles the promise.
            steps = Lambda((self.fresh("start"),), Steps(self.body_of(function), SUSPENDED, FINISHED), "steps")
            body = self.runtime("start_async", steps)
        elif function.generator:
            if function.waits:
                self.program.library_class("AsyncGenerator")  # The routines have to know of its `Symbol.toStringTag`.
            outer, self.block = self.block, Block()
            steps = Lambda((self.fresh("start"),), Steps(self.body_of(function), SUSPENDED, FINISHED), "steps")
            self.block = outer
            self.block.last = self.runtime("new_async_generator" if function.waits else "new_generator", steps)
            body = self.block.close()
        else:
            body = self.body_of(function)
        (self.block, self.names, self.frame, self.this, self.around, self.ends_function, self.landings) = saved
        self.celled = cells
        return Lambda((this, *parameters), body, function.name or "function")

    def body_of(self, function):
        if isinstance(function.body, tree.Block):
            self.run_block(function.body)
        elif function.body is not None:
            self.block.last = self.plain(self.expression(function.body)).term
        return self.block.close(self.end_of_function().term)

    # Generators and async functions. What a `yield` evaluates to is the argument of `next`, or an object with the tag THROWN or
    # RETURNED for the methods `throw` and `return`.

    def lower_yield(self, node):
        value = NOTHING if node.value is None else self.plain(self.expression(node.value))
        if node.delegate:
            return self.delegate(value.term, self.describe(node.value), node.waits)
        sent = self.let(Suspend(self.let(Make(TUPLE, (value.term,))).term if node.waits else value.term))
        self.follow(sent.term, THROWN, self.branch(lambda: self.throw(Field(sent.term, 0))))
        self.follow(sent.term, RETURNED, self.branch(lambda: self.give_back(
            self.wait(self.let(Field(sent.term, 0)).term) if node.waits else Value(Field(sent.term, 0)))))
        return sent

    def lower_await(self, node):
        return self.wait(self.plain(self.expression(node.value)).term)

    def lower_asyncsource(self, node):
        value = self.plain(self.expression(node.value))
        return self.let(self.runtime("async_open", value.term, text_of(self.describe(node.value))))

    def wait(self, term):
        sent = self.let(Suspend(term))
        self.follow(sent.term, THROWN, self.branch(lambda: self.throw(Field(sent.term, 0))))
        return sent

    def delegate(self, source, name, waits):
        """`yield*` as a loop that passes on what the other iterator gives and what the caller sends."""
        source = self.let(self.runtime("async_delegate" if waits else "delegate", source, text_of(name))).term
        loop, sent, found = self.fresh("loop"), self.fresh("sent"), self.fresh("found")
        again = Call(Var(loop), (Suspend(Field(Var(found), 0)),))
        step = self.runtime("delegated", source, Var(sent))
        if waits:
            # The TUPLE is what marks the value of a `yield`.
            again = Call(Var(loop), (Suspend(Var(found)),))
            asked, reply = self.fresh("asked"), self.fresh("reply")
            step = Let(asked, self.runtime("async_delegated", source, Var(sent)),
                       Let(reply, Suspend(Var(asked)), self.runtime("async_reply", source, Var(reply))))
        body = Let(found, step, Switch(Var(found), ((("tag", TUPLE), again),), Var(found)))
        result = self.let(LetRec(((loop, Lambda((sent,), body, "loop")),), Call(Var(loop), (UNDEFINED,)))).term
        self.follow(result, RETURNED, self.branch(lambda: self.give_back(Value(Field(result, 0)))))
        return self.let(Field(result, 0))

    def end_of_function(self):
        return NOTHING

    def enter_parameters(self, function):
        """Bind the parameters and give the names of the machine parameters."""
        if self.kind_of(function) == PACKED:
            packed = self.fresh("arguments")
            values = [self.let(self.runtime("argument", Var(packed), Int(index)))
                      for index in range(len(function.parameters))]
            names = (packed,)
        else:
            names = tuple(self.fresh(item.target.binding.name if isinstance(item.target, Name) else "parameter")
                          for item in function.parameters)
            values = [Value(Var(name)) for name in names]
        self.open_parameters(function)
        if function.arguments is not None:
            # Defaults and closures see the original argument list, even if
            # the formal parameters receive defaults or are later assigned.
            iterator = Global(self.program.library_function("Array.prototype.values"))
            self.start(function.arguments, self.let(self.runtime("arguments_object", Var(packed), iterator)))
        for item, value in zip(function.parameters, values):
            self.bind_part(item, value, lambda target, value: self.bind_target(target, value, MISSING))
        if function.rest is not None:
            start = Int(len(function.parameters))
            self.bind_target(function.rest, self.let(self.runtime("rest_of", Var(packed), start)))
        return names

    def open_parameters(self, function):
        """A default value can hold a function that uses a later parameter."""
        pending = [item.target for item in function.parameters]
        while pending:
            target = pending.pop()
            if isinstance(target, Name):
                self.open_scope([target.binding])
            elif isinstance(target, tree.ArrayPattern):
                pending.extend(item.target for item in target.items if item is not None)
            elif isinstance(target, tree.ObjectPattern):
                pending.extend(item.target for _, item in target.items)
