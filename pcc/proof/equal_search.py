"""Finding proofs of equations from equations, outside the trusted kernel.

:class:`EqualProof` serves ``follows(...)``.  It keeps classes of terms that
the facts make equal, closes them under functions, computes a call again when
the class of an argument has a constructor in it, and applies general lemmas
where their left side occurs.  Every step remembers its reason, so an answer is
written as a use of the prelude's ``sym``, ``trans`` and ``cong``.  A mistake
here loses a proof; the kernel checks the result like any other term.
"""

from __future__ import annotations

from pcc.proof.terms import (
    App, Const, Lam, NatLit, Pi, Var, VData, VPi, apps, free_levels, unapply, var,
)

PRELUDE = "pcc.proof.prelude."
EQ = PRELUDE + "Eq"
#: How many terms, and how many rounds of lemmas, one search may use.
TERM_LIMIT = 1500
ROUND_LIMIT = 8


class NoProof(Exception):
    """The facts do not give the equation; the message says why."""


def lifted(term, cutoff=0):
    """``term`` with its free variables renumbered for one more binder."""
    if isinstance(term, Var):
        return Var(term.index + 1) if term.index >= cutoff else term
    if isinstance(term, App):
        return App(lifted(term.fn, cutoff), lifted(term.arg, cutoff))
    if isinstance(term, Lam):
        return Lam(term.name, lifted(term.domain, cutoff), lifted(term.body, cutoff + 1))
    if isinstance(term, Pi):
        return Pi(term.name, lifted(term.domain, cutoff), lifted(term.codomain, cutoff + 1))
    return term


class Lemma:
    """A fact that holds for all values of its first ``count`` variables."""

    def __init__(self, term, count, domains, left, right, carrier, levels):
        self.term = term
        self.count = count
        self.domains = domains  # terms, the i-th under i variables
        self.left = left
        self.right = right
        self.carrier = carrier
        self.levels = levels
        self.done = set()


class EqualProof:
    def __init__(self, kernel, ctx):
        self.kernel = kernel
        self.ctx = ctx
        self.machine = kernel.machine(ctx)
        self.depth = ctx.size
        self.env = ctx.env()
        self.terms = []
        self.index = {}  # term -> its number
        self.parts = []  # (head, arguments, which arguments may be replaced)
        self.root = []
        self.members = {}
        self.link = []  # number -> (number, reason) toward the root of its tree
        self.lemmas = []
        self.computed = set()

    # -- terms ---------------------------------------------------------------

    def value(self, term):
        return self.machine.evaluate(term, self.env)

    def normal(self, value):
        return self.machine.quote(value, self.depth)

    def add(self, term):
        """The number of ``term``, which is in normal form."""
        known = self.index.get(term)
        if known is not None:
            return known
        if len(self.terms) >= TERM_LIMIT:
            raise NoProof(f"more than {TERM_LIMIT} terms came up")
        number = len(self.terms)
        self.index[term] = number
        self.terms.append(term)
        self.root.append(number)
        self.members[number] = [number]
        self.link.append(None)
        self.parts.append(None)
        head, args = unapply(term)
        if args and isinstance(head, (Const, Var)):
            free = self.replaceable(head, args)
            self.parts[number] = (head, tuple(args), free)
            for arg, yes in zip(args, free):
                if yes:
                    self.add(arg)
        self.recognize(number)
        return number

    def recognize(self, number):
        """Join a function with a differently written one that the kernel equates.

        Normal forms keep ``suc`` and ``lambda x: suc(x)`` apart.
        """
        term = self.terms[number]
        for other in range(number):
            if not (isinstance(term, Lam) or isinstance(self.terms[other], Lam)):
                continue
            if self.root[number] == self.root[other]:
                continue
            left, right = self.value(term), self.value(self.terms[other])
            kinds = [self.kernel.type_of_value(self.ctx, value) for value in (left, right)]
            if self.machine.conv(*kinds, self.depth) and self.machine.conv(left, right, self.depth):
                self.merge(number, other, ("same",))

    def replaceable(self, head, args):
        """For each argument, whether the type of the call allows another value."""
        machine = self.machine
        kind = self.kernel.type_of_value(self.ctx, self.value(head))
        free = []
        for arg in args:
            kind = machine.force_type(kind)
            if not isinstance(kind, VPi):
                return (False,) * len(args)
            rest = machine.quote(machine.apply_closure(kind.closure, var(self.depth)), self.depth + 1)
            free.append(self.depth not in free_levels(rest, self.depth + 1))
            kind = machine.apply_closure(kind.closure, self.value(arg))
        return tuple(free)

    # -- classes -------------------------------------------------------------

    def merge(self, left, right, reason):
        """Join two classes because ``left`` equals ``right``."""
        if self.root[left] == self.root[right]:
            return False
        if len(self.members[self.root[left]]) > len(self.members[self.root[right]]):
            left, right, reason = right, left, ("sym", reason)
        # Turn the tree of ``left`` around so that ``left`` is its root.
        previous, step = None, None
        node = left
        while node is not None:
            following = self.link[node]
            self.link[node] = None if previous is None else (previous, ("sym", step))
            previous = node
            node, step = following if following is not None else (None, None)
        self.link[left] = (right, reason)
        old, new = self.root[left], self.root[right]
        for member in self.members.pop(old):
            self.root[member] = new
            self.members[new].append(member)
        return True

    def key(self, term, free):
        return self.root[self.index[term]] if free else term

    def close(self):
        """Join calls with equal arguments, and compute with known constructors."""
        changed = True
        while changed:
            changed = False
            seen = {}
            for number in range(len(self.terms)):
                parts = self.parts[number]
                if parts is None:
                    continue
                head, args, free = parts
                key = (head, tuple(self.key(arg, yes) for arg, yes in zip(args, free)))
                other = seen.setdefault(key, number)
                if other != number:
                    changed |= self.merge(number, other, ("args", number, self.parts[other][1]))
            for number in range(len(self.terms)):
                changed |= self.compute(number)

    def built(self, number):
        """A term with a constructor at its head in the class of ``number``."""
        for member in self.members[self.root[number]]:
            head, _ = unapply(self.terms[member])
            if isinstance(head, NatLit) or (
                isinstance(head, Const) and head.name in self.kernel.sig.constructors
            ):
                return self.terms[member]
        return None

    def compute(self, number):
        parts = self.parts[number]
        if parts is None:
            return False
        head, args, free = parts
        if not isinstance(head, Const):
            return False
        if head.name != "suc" and head.name not in self.kernel.sig.functions:
            return False
        chosen = tuple(
            (self.built(self.index[arg]) or arg) if yes else arg for arg, yes in zip(args, free)
        )
        if chosen == args or (number, chosen) in self.computed:
            return False
        self.computed.add((number, chosen))
        result = self.normal(self.value(apps(head, chosen)))
        return self.merge(number, self.add(result), ("args", number, chosen))

    # -- facts ---------------------------------------------------------------

    def add_fact(self, term, type_value):
        """Take ``term`` as a fact; false if it is not about an equation."""
        machine = self.machine
        kind = machine.force_type(type_value)
        domains = []
        while isinstance(kind, VPi):
            size = self.depth + len(domains)
            domains.append(machine.quote(kind.domain, size))
            kind = machine.force_type(machine.apply_closure(kind.closure, var(size)))
        if not (isinstance(kind, VData) and kind.name == EQ):
            return False
        size = self.depth + len(domains)
        carrier, left, right = (machine.quote(arg, size) for arg in kind.args)
        if domains:
            self.lemmas.append(
                Lemma(term, len(domains), domains, left, right, carrier, kind.levels)
            )
        else:
            self.merge(self.add(left), self.add(right), ("fact", term))
        return True

    # -- lemmas --------------------------------------------------------------

    def matches(self, pattern, target, count, found):
        """Ways to choose the lemma's variables so that ``pattern`` is ``target``.

        ``target`` is a term; when it is a known one, any equal term will do.
        """
        if isinstance(pattern, Var) and pattern.index < count:
            known = found.get(pattern.index)
            if known is None:
                yield {**found, pattern.index: target}
            elif known == target or self.same(known, target):
                yield found
            return
        head, args = unapply(pattern)
        if not args or not isinstance(head, (Const, Var)):
            if not any(level >= self.depth for level in free_levels(pattern, self.depth + count)):
                plain = self.lowered(pattern, count)
                if plain == target or self.same(plain, target):
                    yield found
            return
        if isinstance(head, Var):
            if head.index < count:
                return  # the lemma's variable is a function: no guessing
            head = Var(head.index - count)
        number = self.index.get(target)
        candidates = (
            [target] if number is None
            else [self.terms[member] for member in self.members[self.root[number]]]
        )
        for candidate in list(candidates):
            other, given = unapply(candidate)
            if isinstance(candidate, NatLit) and candidate.value > 0 and head == Const("suc"):
                other, given = head, [NatLit(candidate.value - 1)]
            if other == head and len(given) == len(args):
                yield from self.match_all(args, given, count, found)

    def match_all(self, patterns, targets, count, found):
        if not patterns:
            yield found
            return
        for first in self.matches(patterns[0], targets[0], count, found):
            yield from self.match_all(patterns[1:], targets[1:], count, first)

    def lowered(self, term, count):
        """``term`` without the ``count`` innermost variables, which it does not use."""
        return self.machine.quote(
            self.machine.evaluate(term, self.env + tuple(var(self.depth + i) for i in range(count))),
            self.depth,
        )

    def same(self, left, right):
        one, other = self.index.get(left), self.index.get(right)
        return one is not None and other is not None and self.root[one] == self.root[other]

    def apply_lemmas(self):
        """Use every lemma where its left side occurs now; false if nothing is new."""
        found = []
        for lemma in self.lemmas:
            pattern = lemma.left if unapply(lemma.left)[1] else lemma.right
            if not unapply(pattern)[1]:
                continue
            # One member stands for its class: any of them matches the same way.
            for members in self.members.values():
                for choice in self.matches(pattern, self.terms[members[0]], lemma.count, {}):
                    found.append((lemma, choice))
        changed = False
        for lemma, choice in found:
            changed |= self.use(lemma, choice)
        return changed

    def use(self, lemma, found):
        """Add the lemma at the values ``found``, proving equations it asks for."""
        chosen = []
        for position in range(lemma.count):
            term = found.get(lemma.count - 1 - position)
            if term is None:
                env = self.env + tuple(self.value(item) for item in chosen)
                term = self.premise(self.machine.evaluate(lemma.domains[position], env))
                if term is None:
                    return False
            chosen.append(term)
        # Equal arguments give equal statements, so one of each class will do.
        key = tuple(
            self.root[self.index[term]] if term in self.index else term for term in chosen
        )
        if key in lemma.done:
            return False
        lemma.done.add(key)
        values = tuple(self.value(item) for item in chosen)
        for position, value in enumerate(values):
            wanted = self.machine.evaluate(lemma.domains[position], self.env + values[:position])
            actual = self.kernel.type_of_value(self.ctx, value)
            if not self.machine.conv(actual, wanted, self.depth):
                return False
        env = self.env + values
        left, right = (
            self.add(self.normal(self.machine.evaluate(side, env))) for side in (lemma.left, lemma.right)
        )
        return self.merge(left, right, ("fact", apps(lemma.term, chosen)))

    def premise(self, wanted):
        """A proof of an equation that a lemma requires, if it is known by now."""
        wanted = self.machine.force_type(wanted)
        if not (isinstance(wanted, VData) and wanted.name == EQ):
            return None
        left, right = (self.add(self.normal(arg)) for arg in wanted.args[1:])
        self.close()
        if self.root[left] != self.root[right]:
            return None
        return self.explain(left, right)

    # -- the proof -----------------------------------------------------------

    def prove(self, goal):
        goal = self.machine.force_type(goal)
        if not (isinstance(goal, VData) and goal.name == EQ):
            raise NoProof("the goal is not an equation")
        left, right = (self.add(self.normal(arg)) for arg in goal.args[1:])
        self.close()
        for _ in range(ROUND_LIMIT):
            if self.root[left] == self.root[right]:
                return self.explain(left, right)
            if not self.apply_lemmas():
                break
            self.close()
        if self.root[left] == self.root[right]:
            return self.explain(left, right)
        raise NoProof("the facts do not make the two sides equal")

    def carrier(self, term):
        """The type of ``term`` and that type's universe level."""
        kind = self.kernel.type_of_value(self.ctx, self.value(term))
        return self.normal(kind), self.kernel.sort_of_value(self.ctx, kind)

    def explain(self, left, right):
        """A proof that two terms of one class are equal."""
        path = []
        node = left
        above = {}
        while node is not None:
            above[node] = len(path)
            following = self.link[node]
            if following is None:
                break
            path.append((node, following[0], following[1]))
            node = following[0]
        back = []
        node = right
        while node not in above:
            following = self.link[node]
            back.append((following[0], node, ("sym", following[1])))
            node = following[0]
        steps = path[: above[node]] + back[::-1]
        kind, level = self.carrier(self.terms[left])
        if not steps:
            return apps(Const(PRELUDE + "Refl", (level,)), [kind, self.terms[left]])
        proof = None
        for start, end, reason in reversed(steps):
            step = self.reason(self.terms[start], self.terms[end], kind, level, reason)
            if proof is None:
                proof = step
            else:
                proof = apps(
                    Const(PRELUDE + "trans", (level,)),
                    [kind, self.terms[start], self.terms[end], self.terms[right], step, proof],
                )
        return proof

    def reason(self, start, end, kind, level, reason):
        flips = 0
        while reason[0] == "sym":
            flips += 1
            reason = reason[1]
        if flips % 2:
            inner = self.reason(end, start, kind, level, reason)
            return apps(Const(PRELUDE + "sym", (level,)), [kind, end, start, inner])
        if reason[0] == "fact":
            return reason[1]
        if reason[0] == "same":
            return apps(Const(PRELUDE + "Refl", (level,)), [kind, start])
        _, number, wanted = reason
        head, args, _ = self.parts[number]
        args = list(args)
        proof = None
        for position, new in enumerate(wanted):
            old = args[position]
            if old == new:
                continue
            domain, domain_level = self.carrier(old)
            body = apps(
                lifted(head),
                [Var(0) if i == position else lifted(arg) for i, arg in enumerate(args)],
            )
            step = apps(
                Const(PRELUDE + "cong", (domain_level, level)),
                [domain, kind, old, new, Lam("x", domain, body),
                 self.explain(self.index[old], self.index[new])],
            )
            before = apps(head, args)
            args[position] = new
            after = apps(head, args)
            if proof is None:
                proof = step
            else:
                proof = apps(Const(PRELUDE + "trans", (level,)), [kind, start, before, after, proof, step])
        return proof
