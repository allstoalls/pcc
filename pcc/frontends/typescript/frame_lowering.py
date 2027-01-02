"""Loops and `try` as functions of the functional layer.

A loop is a function that calls itself last, with the variables that the loop
assigns as its parameters. It gives back their values, or an object that says
where control goes if a `return` or a jump leaves it early. What follows the
loop is not part of that function, so the function captures little.
"""
from pcc.ir.functional import Call, Field, Int, Jump, Lambda, LetRec, Make, Raise, Try, Var

from . import tree
from .blocks import CELL, LEFT, LOOP_REGISTERS, MISSING, RETURNED, THROWN, TUPLE, Block, Value, primitive, text_of
from .statement_lowering import Frame, Landing, StatementLowering
from .tree import Name


class FrameLowering(StatementLowering):

    # Loops.

    def run_loop(self, node):
        self.loop(node, None)

    def run_forof(self, node):
        self.loop(node, None)

    def loop(self, node, rest):
        """`rest` holds the statements after a loop that ends the function itself, or is None."""
        position = ()  # The first element to visit, for a loop over a source.
        if isinstance(node, tree.Loop):
            if node.first is not None:
                self.statement(node.first)
            self.copy_cells(node.fresh)
        else:
            source = self.atom(self.expression(node.source)).term
            if node.keys:
                source = self.let(self.runtime("iterate_keys", source)).term
            else:
                source = self.let(self.runtime("iterate", source, text_of(self.describe(node.source)))).term
            position = (Int(0),)
        fresh = [binding for binding in getattr(node, "fresh", ()) if self.storage(binding) == "cell"]
        changed = [binding for binding in self.names
                   if binding in node.assigned and self.storage(binding) == "value" or binding in fresh]
        kept = tuple(binding for binding in changed if self.is_used_after(binding, node))
        frame = Frame(self.frame, kept, rest is not None, rest or (), escapes=node.returns or node.escapes)
        if position and not node.keys and self.program.closes:
            frame.source = source
        name = self.fresh("loop")
        initial = self.current(changed)
        saved = self.block, self.names, self.frame, self.around, self.ends_function
        self.block, self.names, self.frame, self.ends_function = Block(), dict(self.names), frame, False
        self.around = frozenset(self.names)
        parameters = [self.fresh(binding.name) for binding in changed]
        self.rename(changed, parameters)
        self.landings[node] = landing = Landing(frame, tuple(changed))
        if isinstance(node, tree.Loop):
            self.loop_round(node, landing, name, changed)
        else:
            counter = self.fresh("index")
            self.source_round(node, landing, name, changed, source, counter)
            parameters = [counter, *parameters]
        body = self.block.close()
        self.block, self.names, self.frame, self.around, self.ends_function = saved
        for binding in changed:
            if binding not in kept:
                del self.names[binding]  # Its value stayed in the loop.
        code = Lambda(*self.pack(parameters, body), name="loop")
        term = LetRec(((name, code),), self.again(name, [*position, *initial]))
        if frame.source is not None:
            term = self.closing(term, source)
        if rest is not None:
            self.block.end(term)
            return
        self.after_loop(frame, term)

    def closing(self, loop, source):
        """Close the source also when an error leaves the loop. That error wins over one of the closing."""
        error, value = self.fresh("error"), self.fresh("value")
        again = Raise(Var(error))
        close = Try(self.runtime("close_iterator", source), self.fresh("other"), again, self.fresh("closed"), again)
        return Try(loop, error, close, value, Var(value))

    def is_used_after(self, binding, node):
        """Whether the value of a variable can matter after the loop, or in the next round of an outer one."""
        return binding.last_use > node.end or binding in self.around

    def copy_cells(self, bindings):
        """Each round of a `for` has its own copy of a variable that functions share."""
        for binding in bindings:
            if self.storage(binding) == "cell":
                old = Field(self.names[binding].term, 0)
                self.names[binding] = self.let(Make(CELL, (old,)), None, binding.name)

    def pack(self, parameters, body):
        """Parameters beyond the registers arrive in one object."""
        if len(parameters) <= LOOP_REGISTERS:
            return tuple(parameters), body
        packed = self.fresh("packed")
        block = Block()
        for index, name in enumerate(parameters[LOOP_REGISTERS - 1:]):
            block.let(name, Field(Var(packed), index))
        return (*parameters[:LOOP_REGISTERS - 1], packed), block.close(body)

    def again(self, name, terms):
        if len(terms) > LOOP_REGISTERS:
            terms = [*terms[:LOOP_REGISTERS - 1], Make(TUPLE, tuple(terms[LOOP_REGISTERS - 1:]))]
        return Call(Var(name), tuple(terms))

    def loop_round(self, node, landing, name, changed):
        if node.test is not None and not node.test_last:
            self.stay_if(node.test)
        self.loop_body(node, landing)
        if self.block.last is not None:
            return
        self.copy_cells(node.fresh)
        if node.update is not None:
            self.effect(node.update)
        if node.test_last:
            self.stay_if(node.test)
        self.block.end(self.again(name, self.current(changed)))

    def stay_if(self, node):
        """Leave the loop unless the test holds."""
        test = self.test(node)
        if isinstance(test, Int) and test.value:
            return
        end = self.branch(self.finish_loop)
        self.block.steps.append(("unless", test, end.block.close()))

    def loop_body(self, node, landing):
        if not node.continued:
            self.run_nested(node.body)
            return
        landing.again = self.fresh("continue")
        branch = self.path(node.body)
        jump = Jump(landing.again, tuple(self.current(landing.changed, branch.names)))
        self.enter_join(landing.again, landing.changed, branch.block.close(jump))

    def source_round(self, node, landing, name, changed, source, counter):
        end = self.branch(self.finish_loop)
        self.block.steps.append(("unless", self.runtime("has_more", source, Var(counter)), end.block.close()))
        value = self.let(self.runtime("next_item", source, Var(counter)))
        self.open_scope(node.declares)
        if node.declares or isinstance(node.target, Name) and node.target.binding.kind == "var":
            self.bind_target(node.target, value, ".for")
        else:
            self.assign_target(node.target, value)
        self.loop_body(node, landing)
        if self.block.last is None:
            following = primitive("add", Var(counter), Int(1))
            self.block.end(self.again(name, [following, *self.current(changed)]))

    def finish_loop(self):
        """The normal end of the innermost loop."""
        frame = self.frame
        if frame.direct:
            self.statements(frame.rest)
            if self.block.last is None:
                self.block.end(self.end_of_function().term)
            return
        kept = self.current(frame.kept)
        if not kept:
            self.block.end(Int(0))
        elif len(kept) == 1 and not frame.escapes:
            self.block.end(kept[0])
        else:
            self.block.end(Make(TUPLE, tuple(kept)))

    def after_loop(self, frame, term):
        """Take the values that a loop gives back, and follow the jumps that left it."""
        kept = frame.kept
        if not kept and not frame.escapes:
            self.do(term)
            return
        result = self.let(term, None, kept[0].name if len(kept) == 1 else "result").term
        self.follow_exits(frame, result)
        if len(kept) == 1 and not frame.escapes:
            self.rename(kept, [result.name])
        else:
            self.unpack(kept, result)

    def follow_exits(self, frame, result):
        """Go on with a `return` or a jump that left a loop or `try`."""
        if frame.returned:
            self.follow(result, RETURNED, self.branch(lambda: self.give_back(Value(Field(result, 0)))))
        for index, (kind, target) in enumerate(frame.exits):
            def leave():
                self.unpack(frame.kept, result)
                self.jump(kind, target)
            self.follow(result, LEFT + index, self.branch(leave))

    def follow(self, result, tag, branch):
        self.block.leaves = True
        self.block.steps.append(("case", result, ("tag", tag), branch.block.close()))

    def unpack(self, bindings, result):
        for index, binding in enumerate(bindings):
            self.names[binding] = self.let(Field(result, index), None, binding.name)

    # A `try` protects a function of its own, which gives back an object if a jump leaves it. The
    # variables that it assigns live in cells meanwhile, because the handler needs their last values.

    def run_try(self, node):
        if node.finalizer is None:
            self.run_catch(node)
            return
        error, value = self.fresh("error"), self.fresh("value")
        cells = self.open_cells(node.protected)
        frame = Frame(self.frame, (), False)
        body = self.protected(
            frame, lambda: self.run_block(node.body) if node.handler is None else self.run_catch(node))
        self.celled -= frozenset(cells)
        result = self.let(Try(body, error, Make(THROWN, (Var(error),)), value, Var(value)), None, "result").term
        self.close_cells(cells)
        self.statement(node.finalizer)
        if self.block.last is None:
            self.follow(result, THROWN, self.branch(lambda: self.throw(Field(result, 0))))
            self.follow_exits(frame, result)

    def run_catch(self, node):
        error, value = self.fresh("error"), self.fresh("value")
        cells = self.open_cells(node.in_body)
        frame = Frame(self.frame, (), False)
        body = self.protected(frame, lambda: self.run_block(node.body))
        self.celled -= frozenset(cells)
        ends, self.ends_function = self.ends_function, False
        landing = self.land(node)
        landing.after = self.fresh("after")

        def handle():
            self.close_cells(cells)
            self.open_scope(node.bindings)
            if node.parameter is not None:
                self.bind_target(node.parameter, Value(Var(error)), MISSING)
            self.run_block(node.handler)

        def succeed():
            self.close_cells(cells)
            self.follow_exits(frame, Var(value))

        failed, succeeded = self.branch(handle), self.branch(succeed)
        self.ends_function = ends
        handler, success = (branch.block.close(Jump(landing.after, tuple(self.current(landing.changed, branch.names))))
                            for branch in (failed, succeeded))
        self.block.leaves = self.block.leaves or failed.block.leaves or succeeded.block.leaves
        term = Try(body, error, handler, value, success)
        if failed.block.last is not None and succeeded.block.last is not None:
            self.block.last = term
        else:
            self.enter_join(landing.after, landing.changed, term)

    def protected(self, frame, run):
        """The statements as the body of a `try`."""
        saved = self.block, self.names, self.frame, self.ends_function
        self.block, self.names, self.frame, self.ends_function = Block(), dict(self.names), frame, False
        run()
        term = self.block.close(Int(0))
        self.block, self.names, self.frame, self.ends_function = saved
        return term

    def open_cells(self, bindings):
        """Move variables into cells. Returns their terms."""
        cells = {}
        for binding in list(self.names):
            if binding in bindings and self.storage(binding) == "value":
                cells[binding] = self.let(Make(CELL, (self.names[binding].term,)), None, binding.name)
        self.names.update(cells)
        self.celled |= frozenset(cells)
        return cells

    def close_cells(self, cells):
        for binding, cell in cells.items():
            self.names[binding] = self.let(Field(cell.term, 0), None, binding.name)
