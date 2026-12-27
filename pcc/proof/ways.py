"""The ways through functions of the runtime, each as the list of what happens on it.

A short way that the runtime takes in a common case has to do what the long way
does there. :class:`Ways` goes through both and writes them as checked functions
from the answers of their questions to ``Both(result, [event, ...])``, so that a
theorem can say that the two are equal.

This translator is trusted, with the tables that its caller gives it. They name
by their text the questions that a function asks, the statements that are events,
those that are none, and the functions that it goes into. A question may have a
known answer, which is then a condition of the theorem and belongs in its text,
and each question has the same answer wherever a way asks it.
Any other statement or question is refused.
"""
from __future__ import annotations

import ast
import copy
import operator
import os

COMPARED = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}
CONSTANTS = {"True": True, "False": False}
RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")


class Unsupported(Exception):
    pass


def functions_of(root, *names):
    """The functions of these files of the runtime, by their names."""
    found = {}
    for name in names:
        with open(os.path.join(root, name), encoding="utf-8") as handle:
            for item in ast.parse(handle.read(), name).body:
                if isinstance(item, ast.FunctionDef):
                    if item.name in found:
                        raise Unsupported(f"two functions {item.name}")
                    found[item.name] = item
    return found


def statements(function):
    body = function.body
    return body[1:] if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) else body


class Given(ast.NodeTransformer):
    """Puts expressions for names."""

    def __init__(self, names):
        self.names = names

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load) and node.id in self.names:
            return copy.deepcopy(self.names[node.id])
        return node


def without(function, text):
    """The function without this statement of its body, for a proof about the ways that come after it."""
    wanted, function = ast.unparse(ast.parse(text)), copy.deepcopy(function)
    left = [node for node in function.body if ast.unparse(node) != wanted]
    if len(left) != len(function.body) - 1:
        raise Unsupported(f"{function.name}: {text}")
    function.body = left
    return function


def ended_with(function, last):
    """The function, whose last statement gives its own arguments to ``last``, with the body of that in its place."""
    names = [argument.arg for argument in function.args.args]
    if ast.unparse(function.body[-1]) != f"{last.name}({', '.join(names)})" or names != [argument.arg for argument in last.args.args]:
        raise Unsupported(f"{function.name}: does not end with {last.name}")
    function = copy.deepcopy(function)
    function.body = function.body[:-1] + copy.deepcopy(statements(last))
    return function


def put(nodes, names):
    return [Given(names).visit(copy.deepcopy(node)) for node in nodes] if names else nodes


class Part:
    """The events of a part, as a checked list."""

    def __init__(self, text):
        self.text = text


def joined(first, rest):
    if not rest or rest == "[]":
        return first
    return rest if first == "[]" else f"append({first}, {rest})"


def assigned(node):
    """The name that a statement assigns to."""
    if isinstance(node, ast.Assign) and len(node.targets) != 1:
        raise Unsupported(f"multiple assignment targets: {ast.unparse(node)}")
    target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0] if isinstance(node, ast.Assign) else None
    return target.id if isinstance(target, ast.Name) else None


def comes_back(body):
    """Whether the statements go on to what follows them."""
    return not any(isinstance(node, (ast.Return, ast.Break)) for statement in body for node in ast.walk(statement))


class State:
    """What has happened on the way so far, and what it has asked."""

    def __init__(self, events=(), told=(), values=(), rounds=0):
        self.events, self.told, self.values, self.rounds = tuple(events), tuple(told), tuple(values), rounds

    def did(self, event):
        return State((*self.events, event), self.told, self.values, self.rounds) if event else self

    def round(self):
        """One more round of a loop. A way whose answers do not end it is refused."""
        if self.rounds == 4:
            raise Unsupported("a loop that goes on")
        return State(self.events, self.told, self.values, self.rounds + 1)

    def put(self, name, value):
        """A name that is followed has a new value."""
        return State(self.events, self.told, (*((key, old) for key, old in self.values if key != name), (name, value)), self.rounds)

    def where(self, values):
        return State(self.events, self.told, values, self.rounds)

    def written(self):
        """The events as a checked list."""
        text, plain = "", []
        for event in reversed(self.events):
            if isinstance(event, Part):
                text = joined(event.text, joined(f"[{', '.join(reversed(plain))}]", text))
                plain = []
            else:
                plain.append(event)
        return joined(f"[{', '.join(reversed(plain))}]", text)

    def knows(self, question, answer):
        return State(self.events, (*self.told, (question, answer)), self.values, self.rounds)


def written(title, about, text, questions):
    """A checked function that returns the expression, from its questions in this order and a tag."""
    whole = ast.parse(text, mode="eval").body
    names = {node.id for node in ast.walk(whole) if isinstance(node, ast.Name)}
    lines = laid(whole, 4)
    if ast.dump(ast.parse(lines, mode="eval").body) != ast.dump(whole):
        raise Unsupported(title)
    takes = ", ".join([f"{name}: Bool" for name in questions if name in names] + (["tag: Tag"] if "tag" in names else []))
    return f'\n\ndef {title}({takes}) -> And[Bool, list[Event]]:\n    """{about}"""\n    return {lines}\n'


def laid(node, depth, width=140):
    """An expression over several lines, an answer to each."""
    text = ast.unparse(node)
    if len(text) + depth <= width or not isinstance(node, ast.IfExp):
        return text
    pad, body = " " * (depth + 4), laid(node.body, depth + 4)
    if isinstance(node.body, ast.IfExp) and not body.startswith("(\n"):
        body = f"({body})"
    return f"(\n{pad}{body} if {ast.unparse(node.test)}\n{pad}else {laid(node.orelse, depth + 4)}\n{pad[4:]})"


def events(named):
    """The type of the events, with what each one stands for."""
    return "\n\nclass Event(Data):\n    pass\n" + "".join(
        f'\n\n@dataclass(frozen=True)\nclass {name}(Event):\n    """{about}"""\n' for name, about in named
    )


def loop(function):
    """The body of the one loop of a function."""
    (found,) = (node for node in ast.walk(function) if isinstance(node, ast.While))
    return found.body


class Ways:
    """``asks`` has the question, or True or False, for an expression that is compared
    with 0 or for a whole comparison, ``(not question)`` for its opposite; a question
    that does something when its answer is yes comes with that event. ``happens`` has the event for a statement, and
    ``stops`` one for a statement with all that follows it in its function, where an
    ``if`` is named by its first line; ``(answer, event)`` returns that constant there.
    A key ``function: text`` is for that function only. A name in ``follows`` stands
    for what was last assigned to it, in the texts too. Substituting a value can
    duplicate or discard its evaluation. Only names, literals and the caller's
    explicit, stable reads in ``substitutions`` may be substituted. A loop is written
    round by round."""

    def __init__(self, functions, asks, happens, quiet=(), into=(), stops=None, follows=(), substitutions=()):
        self.functions, self.asks, self.happens, self.quiet, self.into = functions, asks, happens, set(quiet), set(into)
        self.stops, self.follows = stops or {}, set(follows)
        self.substitutions = set(substitutions)
        self.used = set()

    # -- questions -------------------------------------------------------------

    def known(self, table, here, text):
        for key in (f"{here}: {text}", text):
            if key in table:
                self.used.add(key)
                return table[key]
        return None

    def truth(self, node, here, events, yes, no):
        """``yes(events)`` or ``no(events)``, as the condition says."""
        if isinstance(node, ast.BoolOp) and self.known(self.asks, here, ast.unparse(node)) is None:
            first, rest = node.values[0], node.values[1:]
            if rest:
                more = ast.BoolOp(node.op, rest) if len(rest) > 1 else rest[0]
                if isinstance(node.op, ast.And):
                    return self.truth(first, here, events, lambda e: self.truth(more, here, e, yes, no), no)
                return self.truth(first, here, events, yes, lambda e: self.truth(more, here, e, yes, no))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return self.truth(node.operand, here, events, no, yes)
        if isinstance(node, ast.Constant):
            return yes(events) if node.value else no(events)
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.left, ast.Constant) and isinstance(node.comparators[0], ast.Constant):
            return yes(events) if COMPARED[type(node.ops[0])](node.left.value, node.comparators[0].value) else no(events)
        answer = self.known(self.asks, here, ast.unparse(node))
        if answer is None and isinstance(node, ast.Compare) and len(node.ops) == 1 and ast.unparse(node.comparators[0]) == "0":
            if isinstance(node.ops[0], ast.NotEq):
                return self.truth(node.left, here, events, yes, no)
            if isinstance(node.ops[0], ast.Eq):
                return self.truth(node.left, here, events, no, yes)
        if answer is None and self.enters(node):
            return self.enter(node, events, lambda value, e: self.truth(value, here, e, yes, no))
        if answer is None:
            raise Unsupported(f"{here}: {ast.unparse(node)}")
        answer, event = answer if isinstance(answer, tuple) else (answer, None)
        if isinstance(answer, str) and answer.startswith("(not ") and answer.endswith(")"):
            return self.ask(CONSTANTS.get(answer[5:-1], answer[5:-1]), events, lambda e: no(e.did(event)), yes)
        return self.ask(answer, events, lambda e: yes(e.did(event)), no)

    def ask(self, question, events, yes, no):
        """A question has one answer on a way: it asks for facts that do not change on it."""
        answer = question if isinstance(question, bool) else dict(events.told).get(question)
        if answer is not None:
            return yes(events) if answer else no(events)
        first, second = yes(events.knows(question, True)), no(events.knows(question, False))
        return first if first == second else f"({first} if {question} else {second})"

    # -- statements --------------------------------------------------------------

    def part(self, write, events):
        """What happens in a part of a way that comes back to it whatever it asks: one list, that is not repeated for each answer."""
        def finish(value, state):
            self.require_value(value, "discarded result")
            return state.written()

        text = write(State((), events.told, events.values, events.rounds), finish)
        return events if text == "[]" else events.did(Part(text))

    def sets(self, node):
        """Whether what follows depends on an assignment in this statement."""
        return any(assigned(part) in self.follows or assigned(part) and self.enters(part.value) for part in ast.walk(node))

    def enters(self, node):
        return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in self.into

    def require_value(self, node, here):
        if isinstance(node, (ast.Constant, ast.Name)):
            return
        if node is None or ast.unparse(node) not in self.substitutions:
            raise Unsupported(f"{here}: unmodelled substitution {ast.unparse(node) if node else None}")

    def enter(self, call, events, then):
        function = self.functions[call.func.id]
        params = function.args
        if (call.keywords or params.kwonlyargs or params.vararg or params.kwarg
                or params.defaults or params.posonlyargs or len(call.args) != len(params.args)):
            raise Unsupported(f"{function.name}: expected plain positional arguments")
        for argument in call.args:
            self.require_value(argument, function.name)
        names = [argument.arg for argument in params.args]
        body = put(statements(function), dict(zip(names, call.args, strict=True)))
        # Its names are its own: what they stand for ends with it.
        return self.block(body, function.name, events.where(()), lambda value, e: then(value, e.where(events.values)))

    def block(self, body, here, events, give):
        """The statements, and ``give(value, events)`` where the function returns."""
        if not body:
            return give(ast.Constant(None), events)
        # What is in the statement may change a name again, so it goes on from body[0].
        head, rest = put(body[:1], dict(events.values))[0], body[1:]
        text = ast.unparse(head)
        event = self.known(self.stops, here, f"if {ast.unparse(head.test)}:" if isinstance(head, ast.If) else text)
        if event is not None:
            answer, event = event if isinstance(event, tuple) else (None, event)
            return give(ast.Constant(answer), events.did(event))
        if isinstance(head, ast.Return):
            value = head.value or ast.Constant(None)
            if isinstance(value, ast.IfExp):
                return self.truth(
                    value.test, here, events, lambda e: self.block([ast.Return(value.body)], here, e, give),
                    lambda e: self.block([ast.Return(value.orelse)], here, e, give),
                )
            return self.enter(value, events, give) if self.enters(value) else give(value, events)
        if isinstance(head, ast.Break):
            return give(ast.Constant("break"), events)
        event = self.known(self.happens, here, text)
        if event is not None:
            return self.block(rest, here, events.did(event), give)
        if text in self.quiet or f"{here}: {text}" in self.quiet:
            self.used.add(text if text in self.quiet else f"{here}: {text}")
            return self.block(rest, here, events, give)
        followed = assigned(head)
        if followed in self.follows and not self.enters(head.value):
            self.require_value(head.value, here)
            return self.block(rest, here, events.put(followed, head.value), give)
        if isinstance(head, ast.If) and comes_back(head.body) and comes_back(head.orelse) and not self.sets(head):
            return self.block(rest, here, self.part(lambda start, end: self.truth(
                head.test, here, start, lambda e: self.block(body[0].body, here, e, end), lambda e: self.block(body[0].orelse, here, e, end)
            ), events), give)
        if isinstance(head, ast.If):
            return self.truth(
                head.test, here, events, lambda e: self.block(body[0].body + rest, here, e, give), lambda e: self.block(body[0].orelse + rest, here, e, give)
            )
        if isinstance(head, ast.While) and not head.orelse and not any(isinstance(node, (ast.Break, ast.Continue)) for node in ast.walk(head)):
            # One round after another: the names that are followed end it.
            return self.truth(
                head.test, here, events, lambda e: self.block(body[0].body + body, here, e.round(), give), lambda e: self.block(rest, here, e, give)
            )
        if isinstance(head, ast.Expr) and self.enters(head.value):
            return self.block(rest, here, self.part(lambda start, end: self.enter(head.value, start, end), events), give)
        if followed and self.enters(head.value):
            return self.enter(head.value, events, lambda value, e: self.block(put(rest, {followed: value}), here, e, give))
        raise Unsupported(f"{here}: {text}")

    def write(self, name, results, body=None):
        """The checked expression of a function; ``results`` has what each returned text stands for.
        With the body of a loop in it, that of one round, where ``None`` goes on and ``'break'`` leaves."""
        def give(value, events):
            text = ast.unparse(value)
            if text not in results:
                raise Unsupported(f"{name}: return {text}")
            return f"Both({results[text]}, {events.written()})"

        return self.block(body or statements(self.functions[name]), name, State(), give)

    def nothing_left(self):
        """Refuse a table that says something of a statement that no way meets: it would not guard anything."""
        left = (set(self.asks) | set(self.happens) | set(self.stops) | self.quiet) - self.used
        if left:
            raise Unsupported(f"unused: {sorted(left)}")
