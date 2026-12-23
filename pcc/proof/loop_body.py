"""Reading ``for`` and ``while`` as uses of the functions in :mod:`pcc.proof.loops`.

One round of a loop becomes a function of its own. It maps the values that the
loop changes to their next values. The names keep their annotations: each value
that is assigned to an annotated name is checked against the annotation, read
with the values of that moment. A name whose annotation speaks about the other
changing names, such as ``ok: Eq[2 * s, i * (i + 1)]``, is therefore an invariant.

A loop that ``break`` or ``return`` can leave works on ``Or[values, outcome]``,
and rounds after it was left change nothing.

Nothing here is trusted: the kernel checks every term and function that comes out.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from pcc.proof.lift import Lift, raised
from pcc.proof.surface import (
    PCon,
    PVar,
    PWild,
    SBin,
    SBool,
    SBreak,
    SCall,
    SCase,
    SContinue,
    SFor,
    SIfStmt,
    SLambda,
    SLet,
    SMatch,
    SName,
    SRefute,
    SNum,
    SReturn,
    SWhile,
)
from pcc.proof.terms import App, Const, Lam, Leaf, Var, VData, With, apps, level_max, var

LOOPS = "pcc.proof.loops"
LISTS = "pcc.proof.lists"
PRELUDE = "pcc.proof.prelude"


@dataclass(frozen=True)
class SNext:
    """The end of a round."""

    line: int = 0


@dataclass(frozen=True)
class SStay:
    """A round after the loop was left."""

    line: int = 0


@dataclass(frozen=True)
class SUnpack:
    """Read the changing names from the hidden name ``source``."""

    source: str
    names: tuple
    line: int = 0


@dataclass(frozen=True)
class Frame:
    """The loop whose body is being read."""

    names: tuple  # that it changes, in the order in which they were bound
    bound: frozenset  # all names that a round binds
    breaks: bool
    returns: bool
    measure: object = None  # while its size is shown to shrink: the call of decreases

    @property
    def leaves(self):
        return self.breaks or self.returns


def closes(statements):
    """Whether no path runs past the end of ``statements``."""
    if not statements:
        return False
    last = statements[-1]
    if isinstance(last, (SReturn, SRefute, SBreak, SContinue, SNext, SStay)):
        return True
    if isinstance(last, SIfStmt):
        return closes(last.then) and closes(last.orelse)
    if isinstance(last, SMatch):
        return all(closes(case.body) for case in last.cases)
    return False


def leaving(statements):
    """Which of ``break`` and ``return`` can leave the loop around ``statements``."""
    breaks = returns = False
    for statement in statements:
        if isinstance(statement, SBreak):
            breaks = True
        elif isinstance(statement, SReturn):
            returns = True
        elif isinstance(statement, SIfStmt):
            parts = [statement.then, statement.orelse]
        elif isinstance(statement, SMatch):
            parts = [case.body for case in statement.cases]
        elif isinstance(statement, (SFor, SWhile)):
            returns = returns or leaving(statement.body)[1]
        if isinstance(statement, (SIfStmt, SMatch)):
            for part in parts:
                inner = leaving(part)
                breaks, returns = breaks or inner[0], returns or inner[1]
    return breaks, returns


def path_count(statements):
    """How many paths run past the end of ``statements``, and how many end inside."""
    past, ended = 1, 0
    for statement in statements:
        if isinstance(statement, (SReturn, SRefute, SBreak, SContinue, SNext, SStay)):
            return 0, ended + past
        if isinstance(statement, SIfStmt):
            parts = [path_count(statement.then), path_count(statement.orelse)]
        elif isinstance(statement, SMatch):
            parts = [path_count(case.body) for case in statement.cases]
        else:
            continue
        ended += past * sum(part[1] for part in parts)
        past *= sum(part[0] for part in parts)
    return past, ended


class LoopBodies:
    """The part of the elaborator that reads loops."""

    # -- types and values of what a loop changes -----------------------------

    def _level(self, ctx, term):
        return self.kernel.sort_of(ctx, term)

    def state_type(self, local, names):
        """The type of the values of ``names``, as a term and its level.

        A later type may mention the earlier names.
        """
        if not names:
            return Const(f"{PRELUDE}.Unit"), 0
        name = names[0]
        syntax = local.declared.get(name)
        if syntax is not None and self._mentions(syntax, self.frame.names):
            term, _ = self.type_leaf(local, syntax)
        else:
            value, kind = local.scope[name]
            if kind is None:
                kind = self.kernel.type_of_value(local.ctx, value)
            term = self.kernel.machine(local.ctx).quote(kind, local.depth)
        level = self._level(local.ctx, term)
        if len(names) == 1:
            return term, level
        kind = self.kernel.machine(local.ctx).evaluate(term, local.env)
        declared = local.declared
        inner = local.push(name, kind).declare(declared)
        rest, rest_level = self.state_type(inner, names[1:])
        family = Const(f"{PRELUDE}.Exists", (level, rest_level))
        return apps(family, [term, Lam(name, term, rest)]), level_max(level, rest_level)

    def pack(self, local, names, state, line):
        """The current values of ``names`` as one value of type ``state``, or ``None``."""
        if not names:
            return Const(f"{PRELUDE}.Tt")
        if len(names) == 1:
            return self.leaf(local, SName(names[0], line), state)
        machine = self.kernel.machine(local.ctx)
        state = machine.force_type(state)
        first, family = state.args
        head = self.leaf(local, SName(names[0], line), first)
        if head is None:
            return None
        rest = machine.apply(family, machine.evaluate(head, local.env))
        tail = self.pack(local, names[1:], rest, line)
        if tail is None:
            return None
        written = [machine.quote(argument, local.depth) for argument in state.args]
        return apps(Const(f"{PRELUDE}.Pair", state.levels), written + [head, tail])

    def unpack(self, local, statement):
        """``local`` with the changing names read from one value."""
        machine = self.kernel.machine(local.ctx)
        value, state = local.scope[statement.source]
        if state is None:
            state = self.kernel.type_of_value(local.ctx, value)
        scope = dict(local.scope)
        names = statement.names
        for position, name in enumerate(names):
            if position == len(names) - 1:
                scope[name] = (value, state)
                break
            state = machine.force_type(state)
            first, others = machine.fields(f"{PRELUDE}.Pair", machine.force(value))
            scope[name] = (first, state.args[0])
            value, state = others, machine.apply(state.args[1], first)
        for name in names:
            scope[f"%was {name}"] = scope[name]  # only to show it
        return local.with_scope(local.ctx, scope)

    def _either(self, side, flow, value, local):
        """``Inl(value)`` or ``Inr(value)`` in the type ``flow``."""
        machine = self.kernel.machine(local.ctx)
        written = [machine.quote(argument, local.depth) for argument in flow.args]
        return apps(Const(f"{PRELUDE}.{side}", flow.levels), written + [value])

    # -- the ends of a round -------------------------------------------------

    def round_end(self, local, statement, goal):
        """The tree for a statement that ends a round of the current loop."""
        frame, line = self.frame, statement.line
        if frame is None:
            word = "break" if isinstance(statement, SBreak) else "continue"
            self.fail(line, f"{word} stands outside a loop")
        for name in sorted(frame.bound & local.captured):
            self.fail(
                line,
                f"a lambda in this loop refers to {name}, and Python would show it the value "
                f"of a later round; move the lambda into a function that takes {name}",
            )
        if frame.measure is not None:
            return Leaf(self._shrinks(local, statement, goal))
        if isinstance(statement, SStay):
            return Leaf(self.leaf(local, SName("%flow", line), goal))
        if not frame.leaves:
            return Leaf(self.pack(local, frame.names, goal, line))
        flow = self.kernel.machine(local.ctx).force_type(goal)
        if isinstance(statement, SReturn):
            stop = self.kernel.machine(local.ctx).force_type(flow.args[1])
            value = self.leaf(local, statement.value, stop.args[1] if frame.breaks else stop)
            if value is not None and frame.breaks:
                value = self._either("Inr", stop, value, local)
            return Leaf(None if value is None else self._either("Inr", flow, value, local))
        value = self.pack(local, frame.names, flow.args[0], line)
        if value is None:
            return Leaf(None)
        if isinstance(statement, SBreak):
            if frame.returns:
                stop = self.kernel.machine(local.ctx).force_type(flow.args[1])
                value = self._either("Inl", stop, value, local)
            return Leaf(self._either("Inr", flow, value, local))
        return Leaf(self._either("Inl", flow, value, local))

    def _shrinks(self, local, statement, goal):
        """The proof that the size of a ``while`` loop shrank in this round."""
        line = statement.line
        if not isinstance(statement, (SNext, SContinue)):
            return self.leaf(local, SCall(SName("%Refl", line), (), line), goal)
        measure, *facts = self.frame.measure.args
        known = tuple(
            SName(name, line)
            for name in ["%more"] + [f"%fact{index}" for index in range(len(facts))]
        )
        proof = SCall(SName("%linear", line), known, line)
        if isinstance(measure, SBin) and measure.op == "-":
            proof = SCall(
                SName("%shorter", line),
                (SName("%left", line), SName("%right", line), measure.left, measure.right, proof, proof),
                line,
            )
        try:
            return self.leaf(local, proof, goal)
        except self.Error as error:
            error.message = f"decreases(...) is not shown to shrink in every round: {error.message}"
            raise

    # -- a function for a piece of the loop ----------------------------------

    def piece(self, local, parameters, build, line):
        """A lambda over ``parameters`` whose body is a function of its own.

        ``build`` maps the inner scope to a case tree and the type of its
        results. Returns the lambda and whether it can compute already.
        """
        inner, domains = local, []
        for name, kind in parameters:
            if callable(kind):
                kind = kind(inner)
            domains.append((name, self.kernel.machine(inner.ctx).quote(kind, inner.depth)))
            inner = inner.push(name, kind)
        tree, goal = build(inner)
        self.require_no_goals()
        lift = Lift(self.kernel, inner.ctx, local.depth, range(local.depth, inner.depth))
        made = lift.function(tree, self.kernel.machine(inner.ctx).quote(goal, inner.depth))
        if made is None:
            self.fail(line, "this loop uses names whose types depend on each other in a way "
                            "that is not checked; move the loop into a function of its own")
        type_term, arity, body, order = made
        const, complete = self.helper(type_term, arity, body)
        term = apps(const, [Var(inner.depth - 1 - level) for level in order])
        for name, domain in reversed(domains):
            term = Lam(name, domain, term)
        return term, complete

    def reading(self, local, names, expression, result, frame, state):
        """``lambda values: expression``, and ``0`` or false once the loop was left.

        ``result`` is ``Nat`` or ``Bool``.
        """
        line = expression.line
        kind = VData(result, ())
        flow = "%flow"

        def build(inner):
            outer, self.frame = self.frame, None
            try:
                unpack = SUnpack("%state" if frame.leaves else flow, names, line)
                body = (unpack, SReturn(expression, line))
                if frame.leaves:
                    left = SNum(0, line) if result == "Nat" else SBool(False, line)
                    body = (self._cases(body, (SReturn(left, line),), line),)
                return self.body(inner, body, kind, line), kind
            finally:
                self.frame = outer

        return self.piece(local, [(flow, state)], build, line)[0]

    @staticmethod
    def _cases(inside, left, line):
        return SMatch(
            (SName("%flow", line),),
            (
                SCase((PCon("%Inl", (PVar("%state", line),), line),), inside, line),
                SCase((PCon("%Inr", (PWild(line),), line),), left, line),
            ),
            line,
        )

    # -- one value for several paths -----------------------------------------

    def joined(self, local, node, rest, goal):
        """Compute what ``node`` assigns as one value and read ``rest`` once.

        Reading ``rest`` after each case knows more, so this is only for code
        with many paths. The answer is ``None`` where it is not possible.
        """
        bound = set(self._bound_names((node,)))
        names = tuple(name for name in local.scope if name in bound)
        if path_count((node,))[1] or self._mentions(rest, bound.difference(names)):
            return None
        for name in names:
            self._require_unbound(local, name, node.line)
        outer, self.frame = self.frame, Frame(names, frozenset(), False, False)
        try:
            term, _ = self.state_type(local, names)
            state = self.kernel.machine(local.ctx).evaluate(term, local.env)
            body = (node, SNext(node.line))
            value, _ = self.piece(
                local, [], lambda inner: (self.body(inner, body, state, node.line), state), node.line
            )
        finally:
            self.frame = outer
        machine = self.kernel.machine(local.ctx)
        after = local.capture(node).push("_loop", state, visible=False)
        scope = dict(after.scope)
        # The variable and not the value: a long row of conditions would
        # otherwise write each value several times into the next one.
        written = machine.evaluate(value, local.env)
        scope["%flow"] = (self._outcome(local, written, local.depth), state)
        after = after.with_scope(after.ctx, scope)
        rest = (SUnpack("%flow", names, node.line),) + tuple(rest)
        motive, _ = self.abstract(local, goal, written, local.depth, {}, after.depth)
        goal = self.kernel.machine(after.ctx).evaluate(motive, after.env)
        return With(value, motive, self.body(after, rest, goal, node.line), ())

    # -- loops ---------------------------------------------------------------

    def loop(self, local, node, rest, goal):
        line = node.line
        if not rest:
            self.fail(line, "this path does not return a value")
        counted = isinstance(node, SFor)
        source = node.source if counted else None
        breaks, returns = leaving(node.body)
        bound = {name for name in self._bound_names(node.body) if not name.startswith("%")}
        if counted:
            if source is None and ("range" in local.scope or "range" in self.assigned or "range" in self.scope):
                self.fail(line, "range has another meaning here")
            if node.target != "_":
                if node.target in bound or node.target in local.scope:
                    self.fail(line, f"{node.target} has another value here; "
                                    f"choose another name for the loop")
                self._require_unbound(local, node.target, line)
                bound.add(node.target)
        elif not self._is_special(local, node.measure, "decreases"):
            self.fail(line, "a while loop starts with decreases(size), a number that shrinks "
                            "in every round")
        for name in sorted(bound & local.erased):
            self.fail(line, f"{name} is a type parameter and cannot be assigned")
        names = tuple(name for name in local.scope if name in bound)
        for name in names:
            self._require_unbound(local, name, line)
        frame = Frame(names, frozenset(bound), breaks, returns)
        natural = VData("Nat", ())
        machine = self.kernel.machine(local.ctx)
        if source is not None:
            times, listed = self.standalone(local, source)
            listed = machine.force_type(listed)
            if isinstance(listed, VData) and listed.name == "str":
                letters = SCall(SName("%letters", line), (SDone(times, listed, line),), line)
                times, listed = self.standalone(local, letters)
                listed = machine.force_type(listed)
            if not (isinstance(listed, VData) and listed.name == "list"):
                self.fail(line, f"this loop goes over {self.show_value(local, listed)}, not a list")
        elif counted:
            times = self.leaf(local, node.stop, natural)
            if node.start is not None:
                start = self.leaf(local, node.start, natural)
                self.require_no_goals()
                times = apps(Const(f"{PRELUDE}.monus"), [times, start])
                scope = dict(local.scope)
                scope["%start"] = (machine.evaluate(start, local.env), natural)
                local = local.with_scope(local.ctx, scope)
            self.require_no_goals()

        outer, self.frame = self.frame, frame
        try:
            state_term, state_level = self.state_type(local, names)
            flow_term, level = state_term, state_level
            state = machine.evaluate(state_term, local.env)
            if returns:
                # The goal of the function itself, also while a loop around it is read.
                result = goal if outer is None else local.scope["%returns"][0]
                scope = dict(local.scope)
                scope["%returns"] = (result, None)
                local = local.with_scope(local.ctx, scope)
                stop_term = machine.quote(result, local.depth)
                stop_level = self._level(local.ctx, stop_term)
                if breaks:
                    stop_term = apps(
                        Const(f"{PRELUDE}.Or", (state_level, stop_level)), [state_term, stop_term]
                    )
                    stop_level = level_max(state_level, stop_level)
            else:
                stop_term, stop_level = state_term, state_level
            if frame.leaves:
                flow_term = apps(
                    Const(f"{PRELUDE}.Or", (state_level, stop_level)), [state_term, stop_term]
                )
                level = level_max(state_level, stop_level)
            flow = machine.evaluate(flow_term, local.env)
            first = self.pack(local, names, state, line)
            self.require_no_goals()
            if frame.leaves:
                first = self._either("Inl", flow, first, local)
            rounds = listed.args[0] if source is not None else natural
            step, complete = self._round(local, node, flow, line, rounds)
            if source is not None:
                carrier = machine.quote(rounds, local.depth)
                term = apps(
                    Const(f"{LISTS}.each", (*listed.levels, level)),
                    [carrier, flow_term, step, times, first],
                )
            elif counted:
                term = apps(Const(f"{LOOPS}.repeat", (level,)), [flow_term, step, times, first])
            else:
                if not complete:
                    self.fail(line, "a while loop cannot call the function that it stands in; "
                                    "move the loop into a function of its own")
                parts = self._while_parts(local, node, flow, step, line)
                arguments = [flow_term, *parts, first]
                term = apps(Const(f"{LOOPS}.until", (level,)), arguments)
        finally:
            self.frame = outer

        # From here on the values are known by their types, that is, by the
        # invariants, and by the condition that ended a while loop.
        # A proof about this code may speak of the result or the fact itself.
        after = local.capture(node.body)
        value = machine.evaluate(term, local.env)
        wrappers, renaming = [], {}
        if not counted:
            done = apps(Const(f"{LOOPS}.until_done", (level,)), arguments)
            motive, _ = self.abstract(
                local, goal, machine.evaluate(done, local.env), local.depth, {}, local.depth + 1
            )
            wrappers.append((done, motive, (), local.depth))
            after = after.push("_case", self.kernel.infer(local.ctx, done), visible=False)
            goal = self.kernel.machine(after.ctx).evaluate(motive, after.env)
            term = raised(term, 1)
            renaming = {local.depth: local.depth + 2}
        before = after
        result_level = after.depth
        after = after.push("_loop", flow, visible=False)
        scope = dict(after.scope)
        scope["%flow"] = (self._outcome(local, value, result_level), flow)
        rebinds = ()
        if not counted:
            sides = [Const("Bool"), App(raised(arguments[1], 2), Var(0)), Const("false")]
            fact = apps(Const(f"{PRELUDE}.Eq", (0,)), sides)
            rebinds = ((local.depth, fact),)
            kind = self.kernel.machine(after.ctx).evaluate(fact, after.env)
            scope[f"%case{after.depth}"] = (var(after.depth), kind)
            after = after.push("_case", kind, visible=False)
        after = after.with_scope(after.ctx, scope)
        motive, _ = self.abstract(before, goal, value, result_level, renaming, after.depth)
        wrappers.append((term, motive, rebinds, result_level))
        goal = self.kernel.machine(after.ctx).evaluate(motive, after.env)
        rest = (SUnpack("%state" if frame.leaves else "%flow", names, line),) + tuple(rest)
        if frame.leaves:
            cases = [SCase((PCon("%Inl", (PVar("%state", line),), line),), rest, line)]
            stopped = PVar("%state", line)
            returned = PVar("%result", line)
            back = (SReturn(SName("%result", line), line),)
            if breaks and returns:
                cases.append(SCase((PCon("%Inr", (PCon("%Inl", (stopped,), line),), line),), rest, line))
                cases.append(SCase((PCon("%Inr", (PCon("%Inr", (returned,), line),), line),), back, line))
            elif breaks:
                cases.append(SCase((PCon("%Inr", (stopped,), line),), rest, line))
            else:
                cases.append(SCase((PCon("%Inr", (returned,), line),), back, line))
            rest = (SMatch((SName("%flow", line),), tuple(cases), line),)
        tree = self.body(after, rest, goal, line)
        if frame.leaves:
            # What follows waits for the outcome; as a function it shows that.
            call = self.lift(after, tree, goal, wrappers)
            if call is not None:
                return call
        for scrutinee, motive, copies, _ in reversed(wrappers):
            tree = With(scrutinee, motive, tree, copies)
        return tree

    def _outcome(self, local, value, level):
        """What the code after a loop knows: the variable that stands for it.

        If the outcome can be computed already, everything that speaks of the
        loop has it, and so must this code.
        """
        known = self.kernel.machine(local.ctx).force(value)
        return known if self._saturated(known) else var(level)

    def _round(self, local, node, flow, line, rounds):
        """One round as a function, and whether it can compute already."""
        parameters = [("%flow", flow)]
        if isinstance(node, SFor):
            parameters.insert(0, ("%index", rounds))
        return self.piece(
            local,
            parameters,
            lambda inner: (self._round_body(inner, node, flow, line), flow),
            line,
        )

    def _round_body(self, inner, node, goal, line, before=()):
        """The case tree of one round, for the step or for a proof about it."""
        frame = self.frame
        if isinstance(node, SFor) and node.target != "_":
            scope = dict(inner.scope)
            index, kind = scope["%index"]
            if node.start is not None:
                term, _ = self.standalone(
                    inner, SBin("+", SName("%start", line), SName("%index", line), line)
                )
                index = self.kernel.machine(inner.ctx).evaluate(term, inner.env)
            scope[node.target] = (index, kind)
            inner = inner.with_scope(inner.ctx, scope)
        body = tuple(node.body)
        if not closes(body):
            body += (SNext(line),)
        if isinstance(node, SWhile):
            # The step tests the condition itself, so that the body knows it.
            stopped = (SNext(line),)
            if frame.measure is not None:
                stopped = (SMatch((SName("%more", line),), (), line),)
            body = (SIfStmt(node.test, body, stopped, node.test.line),)
        source = "%state" if frame.leaves else "%flow"
        body = (SUnpack(source, frame.names, line), *before, *body)
        if frame.leaves:
            left = (SStay(line),)
            if frame.measure is not None:
                left = (SMatch((SName("%more", line),), (), line),)
            body = (self._cases(body, left, line),)
        return self.body(inner, body, goal, line)

    def _while_parts(self, local, node, flow, step, line):
        """The condition, the step, the size and the proof that it shrinks."""
        frame = self.frame
        call = node.measure
        if not call.args:
            self.fail(line, "decreases(size) needs the number that shrinks")
        measure, *facts = call.args
        size_of = measure
        if isinstance(measure, SBin) and measure.op == "-":
            size_of = SCall(SName("%monus", line), (measure.left, measure.right), line)
        if frame.leaves:
            size_of = SCall(SName("%suc", line), (size_of,), line)
        go = self.reading(local, frame.names, node.test, "Bool", frame, flow)
        size = self.reading(local, frame.names, size_of, "Nat", frame, flow)
        equation = Const(f"{PRELUDE}.Eq", (0,))

        def more(inner):
            term = apps(equation, [Const("Bool"), App(raised(go, 1), Var(0)), Const("true")])
            return self.kernel.machine(inner.ctx).evaluate(term, inner.env)

        def build(inner):
            here = Var(1)
            at_step, at_size = raised(step, 2), raised(size, 2)
            smaller = apps(
                Const(f"{PRELUDE}.lt"), [App(at_size, App(at_step, here)), App(at_size, here)]
            )
            goal = self.kernel.machine(inner.ctx).evaluate(
                apps(equation, [Const("Bool"), smaller, Const("true")]), inner.env
            )
            before = [SRemember(f"%fact{index}", fact, line) for index, fact in enumerate(facts)]
            if size_of is not measure and isinstance(measure, SBin) and measure.op == "-":
                before.append(SRemember("%left", measure.left, line))
                before.append(SRemember("%right", measure.right, line))
            return self._round_body(inner, node, goal, line, before), goal

        self.frame = replace(frame, measure=call)
        try:
            proof, _ = self.piece(local, [("%flow", flow), ("%more", more)], build, line)
        finally:
            self.frame = frame
        return go, step, size, proof


@dataclass(frozen=True)
class SDone:
    """An operand that is already elaborated."""

    term: object
    type_value: object
    line: int = 0


@dataclass(frozen=True)
class SRemember:
    """Keep the value of an expression under a hidden name."""

    name: str
    value: object
    line: int = 0
