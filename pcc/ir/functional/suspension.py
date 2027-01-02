"""Functions that stop in the middle and go on later, such as generators.

The body of a `Steps` is put into continuation-passing style, and nothing else
of the program is. What follows a `Suspend` becomes a closure, which the object
of the suspension holds. A local function that can suspend, such as a loop,
gets what follows its call as its first argument. All other code of the body
keeps its direct form.

A `Try` whose body can suspend protects each part of the body on its own: the
parts are `Steps` inside of it, and `protected` passes their suspensions on.
"""
from dataclasses import replace

from .continuations import Conversion, Following
from .terms import (
    Call, Capture, Delay, Field, Global, Int, Lambda, Let, LetRec, Make, Steps, Suspend, Switch, Try, Var, parts, rebuild,
)


def with_steps(program):
    around = terms_with_steps(program)
    return Suspension(program, around).run() if around else program


def terms_with_steps(program):
    """The ids of the terms that hold a `Steps`."""
    pending, walked = [term for _, term in program.definitions], []
    while pending:
        term = pending.pop()
        walked.append(term)
        pending.extend(parts(term))
    found = set()
    for term in reversed(walked):
        if isinstance(term, Steps) or any(id(part) in found for part in parts(term)):
            found.add(id(term))
    return found


class Suspension(Conversion):
    """Here `arity` holds the local functions that can suspend. Every other function is direct."""

    def __init__(self, program, around):
        super().__init__(program)
        self.around = around
        self.drivers = {}  # (suspended, finished) -> the name of the function that runs a `Try`
        self.tags = None   # of the Steps at hand

    def run(self):
        definitions = [(name, self.replaced(term)) for name, term in self.program.definitions]
        drivers = [(name, self.driver(name, *tags)) for tags, name in self.drivers.items()]
        return replace(self.program, definitions=(*definitions, *drivers))

    def replaced(self, term):
        """The term with each `Steps` in it converted, the inner ones first."""
        if id(term) not in self.around:
            return term
        if not isinstance(term, Steps):
            return rebuild(term, self.replaced)
        body = self.replaced(term.body)
        saved, self.tags = self.tags, (term.suspended, term.finished)
        found = self.steps(body)
        self.tags = saved
        return found

    def steps(self, body):
        finished = self.tags[1]
        return self.convert(body, Following(build=lambda value: Make(finished, (value,))))

    # Which terms can suspend ---------------------------------------------

    def find_direct(self, term):
        if isinstance(term, Suspend):
            return False
        if isinstance(term, (Capture, Delay)):
            if all(self.is_direct(item) for item in parts(term)):
                return True
            raise ValueError(f"{type(term).__name__} around a suspension")
        if isinstance(term, Lambda):
            return True  # Only the function value. `decide` looks into the body.
        if any(isinstance(name, tuple) for name in self.free.of(term)):
            return False  # A jump to a join point that may become a function.
        if isinstance(term, Call):
            return self.calls_directly(term) and all(self.is_direct(item) for item in parts(term))
        if isinstance(term, Let) and isinstance(term.value, Lambda):
            self.decide([(term.name, term.value)], term.body)
        elif isinstance(term, LetRec):
            self.decide(term.bindings, term.body)
            return self.is_direct(term.body)
        return all(self.inside(item) for item in parts(term))

    def inside(self, term):
        """Whether a part is direct. Jumps to a join point of the same direct term are."""
        if isinstance(term, Lambda) or not any(isinstance(name, tuple) for name in self.free.of(term)):
            return self.is_direct(term)
        if isinstance(term, Suspend) or isinstance(term, Call) and not self.calls_directly(term):
            return False
        if isinstance(term, Let) and isinstance(term.value, Lambda):
            self.decide([(term.name, term.value)], term.body)
        elif isinstance(term, LetRec):
            self.decide(term.bindings, term.body)
            return self.inside(term.body)
        return all(self.inside(item) for item in parts(term))

    def calls_directly(self, term):
        return not (isinstance(term.function, Var) and term.function.name in self.arity)

    def decide(self, bindings, body):
        """Note which of these functions can suspend: by themselves, or by calling one that can."""
        names = {name for name, _ in bindings}
        if names & self.arity.keys() or not all(isinstance(value, Lambda) for _, value in bindings):
            return
        while True:
            count = len(self.kept)
            found = {name for name, value in bindings if name not in self.arity and not self.is_direct(value.body)}
            if not found:
                break
            # What was found before, when these functions still looked direct, is forgotten.
            for term in self.kept[count:]:
                self.known.pop(id(term), None)
            del self.kept[count:]
            for name in found:
                self.arity[name] = None
        suspending = names & self.arity.keys()
        if suspending and not all(self.only_called(suspending, item)
                                  for item in [body, *(value.body for _, value in bindings)]):
            raise ValueError("a function that can suspend is used as a value")

    # Conversion ----------------------------------------------------------

    def rewrite(self, term):
        return term

    def local(self, name, value):
        return self.function(value) if name in self.arity else value

    def convert(self, term, following):
        if isinstance(term, Suspend):
            suspended = self.tags[0]
            return self.sequence((term.value,), lambda values: self.named(
                following, lambda following: Make(suspended, (values[0], Var(following.name)))))
        if isinstance(term, Try) and not self.is_direct(term):
            return self.named(following, lambda following: self.protect(term, following))
        return super().convert(term, following)

    def protect(self, term, following):
        handler = self.convert(term.handler, following)
        success = following.of(Var(term.value)) if term.success is None else self.convert(term.success, following)
        if self.is_direct(term.body):
            return Try(term.body, term.error, handler, term.value, success)
        name = self.drivers.setdefault(self.tags, f"protected'{len(self.drivers)}")
        start = Lambda((self.fresh("start"),), self.steps(term.body), "part")
        return Call(Global(name), (start, Int(0), Lambda((term.error,), handler, "handler"),
                                   Lambda((term.value,), success, "success")))

    def driver(self, name, suspended, finished):
        """Run one part of a protected body. The next part is protected again."""
        run, sent, handler, success, error, step, later = (
            Var(item) for item in ("run", "sent", "handler", "success", "error", "step", "later"))
        again = Lambda((later.name,), Call(Global(name), (Field(step, 1), later, handler, success)), "part")
        return Lambda((run.name, sent.name, handler.name, success.name), Try(
            Call(run, (sent,)), error.name, Call(handler, (error,)), step.name, Switch(step, (
                (("tag", suspended), Make(suspended, (Field(step, 0), again))),
                (("tag", finished), Call(success, (Field(step, 0),)))))), "protected")
