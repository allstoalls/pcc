"""Finding linear arithmetic proofs, outside the trusted kernel.

:class:`LinearProof` turns the facts and the goal of ``linear(...)`` into
inequalities between linear terms, looks for multipliers that make them
contradict each other, and writes a use of the theorems in
``pcc.proof.linear``.  A mistake here loses a proof; the kernel checks the
result like any other term.
"""

from __future__ import annotations

from fractions import Fraction
from math import lcm

from pcc.proof.machine import UNFOLD_LIMIT
from pcc.proof.terms import App, Const, HFun, NatLit, VCon, VData, VNeutral, apps, var

PRELUDE = "pcc.proof.prelude."
ARITHMETIC = "pcc.proof.arithmetic."
LINEAR = "pcc.proof.linear."
INTEGER = "pcc.proof.integer."

NAT = Const("Nat")
BOOL = Const("Bool")
INT = Const("Int")
TRUE = Const("true")
FALSE = Const("false")
ONE = NatLit(1)
#: Every type and statement in these proofs lives in the lowest universe.
SMALL = (0,)


#: Integer operation -> the theorem relating its ``pos`` and ``neg`` to those of
#: its arguments.
BALANCE = {
    INTEGER + "int_add": INTEGER + "add_balance",
    INTEGER + "int_neg": INTEGER + "neg_balance",
    INTEGER + "int_mul": INTEGER + "mul_balance",
    INTEGER + "opposite": INTEGER + "opposite_balance",
    INTEGER + "pick": INTEGER + "difference_balance",
}
#: Integer comparison -> the theorem that restates it on natural numbers.
COMPARE = {
    INTEGER + "int_le": INTEGER + "le_balance",
    INTEGER + "int_lt": INTEGER + "lt_balance",
}


class NoProof(Exception):
    """No linear proof was found; the message says why."""


# -- multipliers -----------------------------------------------------------------

def solve(rows, bounds, width):
    """Decide whether ``rows[i] . x <= bounds[i]`` has a solution ``x >= 0``.

    Returns ``(x, None)`` for a solution or ``(None, y)`` for multipliers
    ``y >= 0`` with ``y . rows >= 0`` and ``y . bounds < 0``.  This is phase
    one of the simplex method with Bland's rule, on exact fractions: one extra
    variable relaxes every row and is then made as small as possible.
    """
    height = len(rows)
    if all(bound >= 0 for bound in bounds):
        return [Fraction(0)] * width, None
    relax = width
    total = width + 1 + height
    table = []
    for index, row in enumerate(rows):
        line = [Fraction(value) for value in row] + [Fraction(-1)]
        line += [Fraction(int(index == other)) for other in range(height)]
        table.append(line + [Fraction(bounds[index])])
    basis = [width + 1 + index for index in range(height)]
    # Minimize ``relax``: a nonbasic column helps when its cost is negative.
    cost = [Fraction(0)] * (total + 1)
    cost[relax] = Fraction(1)

    def pivot(row, column):
        divisor = table[row][column]
        table[row] = [value / divisor for value in table[row]]
        for line in table + [cost]:
            if line is not table[row] and line[column] != 0:
                factor = line[column]
                for position in range(total + 1):
                    line[position] -= factor * table[row][position]
        basis[row] = column

    pivot(min(range(height), key=lambda index: bounds[index]), relax)
    while True:
        column = next((index for index in range(total) if cost[index] < 0), None)
        if column is None:
            break
        ratios = [
            (table[row][-1] / table[row][column], basis[row], row)
            for row in range(height)
            if table[row][column] > 0
        ]
        pivot(min(ratios)[2], column)
    if cost[-1] < 0:  # the smallest relaxation is still positive
        return None, cost[width + 1 : total]
    solution = [Fraction(0)] * width
    for row, column in enumerate(basis):
        if column < width:
            solution[column] = table[row][-1]
    return solution, None


# -- proofs ----------------------------------------------------------------------

class LinearProof:
    """One use of ``linear``: atoms, facts and the term under construction."""

    def __init__(self, machine, depth, show):
        self.machine = machine
        self.depth = depth
        self.show = show
        self.atoms = []
        self.facts = []  # (left, right, left value, right value, proof term)
        self.ignored = []
        self.integers = []  # integer values whose theorem is among the facts

    def quote(self, value):
        return self.machine.quote(value, self.depth)

    # -- reading values ------------------------------------------------------

    def linear(self, value):
        """``value`` as a linear term: ``(term, constant, {atom: coefficient})``."""
        successors = 0
        value = self.machine.force(value)
        while (
            self.machine.literal(value) is None
            and isinstance(value, VCon)
            and value.name == "suc"
        ):
            successors += 1
            value = self.machine.force(value.args[0])
        number = self.machine.literal(value)
        if number is not None:
            return self.number(number)
        result = self._linear_head(value)
        while successors:
            # The kernel compares ``n + k`` with successors only for small ``k``.
            part = min(successors, UNFOLD_LIMIT)
            result = self.plus(result, self.number(part))
            successors -= part
        return result

    def _linear_head(self, value):
        if isinstance(value, VNeutral) and isinstance(value.head, HFun) and len(value.spine) == 2:
            left, right = value.spine
            if value.head.name == PRELUDE + "add":
                return self.plus(self.linear(left), self.linear(right))
            if value.head.name == PRELUDE + "mul":
                factor = self.machine.literal(left)
                if factor is not None:
                    term, constant, parts = self.linear(right)
                    return (
                        apps(Const(LINEAR + "Times"), [NatLit(factor), term]),
                        factor * constant,
                        {atom: factor * count for atom, count in parts.items()},
                    )
        for index, atom in enumerate(self.atoms):
            if self.machine.conv(atom, value, self.depth):
                break
        else:
            index = len(self.atoms)
            self.atoms.append(value)
            self.explain(value)
        return App(Const(LINEAR + "Atom"), NatLit(index)), 0, {index: 1}

    def explain(self, value):
        """Record what is known about an atom from the way it is built."""
        if not (isinstance(value, VNeutral) and isinstance(value.head, HFun)):
            return
        name = value.head.name
        if name == PRELUDE + "mul" and self.machine.literal(value.spine[1]) is not None:
            # With the literal first the theorem's recursion has nothing to run on.
            self.use(ARITHMETIC + "mul_comm", value.spine[::-1])
        if name not in (INTEGER + "pos", INTEGER + "neg"):
            return
        integer = self.machine.force(value.spine[0])
        if not (isinstance(integer, VNeutral) and isinstance(integer.head, HFun)):
            return
        theorem = BALANCE.get(integer.head.name)
        if theorem is None or any(
            self.machine.conv(known, integer, self.depth) for known in self.integers
        ):
            return
        arguments = integer.spine
        if integer.head.name == INTEGER + "pick":
            test, more, less = integer.spine
            order = self.machine.apply_spine(
                VNeutral(HFun(PRELUDE + "le"), ()), (less, more)
            )
            if not self.machine.conv(test, order, self.depth):
                return
            arguments = (more, less)
        self.integers.append(integer)
        self.use(theorem, arguments)

    def use(self, theorem, arguments):
        self.add_fact(*self.instance(theorem, arguments))

    def instance(self, theorem, arguments):
        """``theorem`` applied to ``arguments``: its proof term and statement."""
        statement = self.machine.evaluate(self.machine.sig.functions[theorem].type, ())
        for argument in arguments:
            statement = self.machine.apply_closure(statement.closure, argument)
        return apps(Const(theorem), [self.quote(argument) for argument in arguments]), statement

    @staticmethod
    def number(value):
        return App(Const(LINEAR + "Number"), NatLit(value)), value, {}

    @staticmethod
    def plus(left, right):
        parts = dict(left[2])
        for atom, count in right[2].items():
            parts[atom] = parts.get(atom, 0) + count
        return apps(Const(LINEAR + "Plus"), [left[0], right[0]]), left[1] + right[1], parts

    # -- facts ---------------------------------------------------------------

    def add_fact(self, term, type_value):
        """Record what ``term`` says; returns whether anything was usable."""
        type_value = self.machine.force(type_value)
        if isinstance(type_value, VData) and type_value.name == PRELUDE + "And":
            left, right = type_value.args
            arguments = [self.quote(left), self.quote(right), term]
            first = self.add_fact(apps(Const(PRELUDE + "And.left", type_value.levels), arguments), left)
            second = self.add_fact(apps(Const(PRELUDE + "And.right", type_value.levels), arguments), right)
            return first or second
        if not (isinstance(type_value, VData) and type_value.name == PRELUDE + "Eq"):
            return False
        carrier, left, right = type_value.args
        carrier = self.machine.force(carrier)
        if not (isinstance(carrier, VData) and carrier.name in ("Nat", "Int", "Bool")):
            return False
        a, b = self.quote(left), self.quote(right)
        if carrier.name == "Int":
            proof, statement = self.instance(INTEGER + "int_balance", (left, right))
            return self.add_fact(App(proof, term), self.conclusion(statement))
        if carrier.name == "Nat":
            back = apps(Const(PRELUDE + "sym", SMALL), [NAT, a, b, term])
            self.add_le(left, right, apps(Const(ARITHMETIC + "le_of_eq"), [a, b, term]))
            self.add_le(right, left, apps(Const(ARITHMETIC + "le_of_eq"), [b, a, back]))
            return True
        left, right = self.machine.force(left), self.machine.force(right)
        if isinstance(left, VCon):
            term = apps(Const(PRELUDE + "sym", SMALL), [BOOL, a, b, term])
            left, right = right, left
        if not isinstance(right, VCon):
            return False
        if isinstance(left, VCon):
            if left.name != right.name:
                # The equation is ``1 <= 0`` up to computation and direction.
                if left.name == "true":
                    term = apps(Const(PRELUDE + "sym", SMALL), [BOOL, TRUE, FALSE, term])
                self.facts.append((self.number(1), self.number(0), ONE, NatLit(0), term))
            return True
        return self.add_truth(left, right.name == "true", term)

    def conclusion(self, statement):
        """What an instance says once its last hypothesis, a proof, is given."""
        return self.machine.apply_closure(statement.closure, var(self.depth))

    def restated(self, value):
        """An integer comparison on natural numbers: ``(value, equation)``."""
        proof, statement = self.instance(COMPARE[value.head.name], value.spine)
        return self.machine.force(statement).args[2], proof

    def add_truth(self, value, truth, term):
        """Record ``term : Eq[value, truth]`` for a Boolean that is stuck."""
        value = self.machine.force(value)
        if isinstance(value, VCon):
            left = Const(value.name)
            right = TRUE if truth else FALSE
            return self.add_fact(
                term, self.machine.evaluate(apps(Const(PRELUDE + "Eq", SMALL), [BOOL, left, right]), ())
            )
        if not (isinstance(value, VNeutral) and isinstance(value.head, HFun)):
            return False
        name = value.head.name
        operands = [self.quote(operand) for operand in value.spine]

        def use(lemma):
            return apps(Const(ARITHMETIC + lemma), operands + [term])

        if name in COMPARE:
            plain, equation = self.restated(value)
            before, after = self.quote(value), self.quote(plain)
            back = apps(Const(PRELUDE + "sym", SMALL), [BOOL, before, after, equation])
            outcome = TRUE if truth else FALSE
            proof = apps(Const(PRELUDE + "trans", SMALL), [BOOL, after, before, outcome, back, term])
            return self.add_truth(plain, truth, proof)
        if name == INTEGER + "int_eq" and truth:
            equation = apps(Const(PRELUDE + "Eq", SMALL), [INT] + operands)
            return self.add_fact(
                apps(Const(INTEGER + "int_eq_true"), operands + [term]),
                self.machine.evaluate(equation, self.environment()),
            )
        if name == PRELUDE + "le":
            left, right = value.spine
            if truth:
                self.add_le(left, right, term)
            else:
                self.add_le(right, left, use("le_false_lt"), strict=True)
            return True
        if name == PRELUDE + "lt":
            left, right = value.spine
            if truth:
                self.add_le(left, right, use("lt_suc_le"), strict=True)
            else:
                self.add_le(right, left, use("lt_false_le"))
            return True
        if name == PRELUDE + "nat_eq" and truth:
            equation = apps(Const(PRELUDE + "Eq", SMALL), [NAT] + operands)
            return self.add_fact(
                use("nat_eq_true"), self.machine.evaluate(equation, self.environment())
            )
        if name == PRELUDE + "band" and truth:
            first = self.add_truth(value.spine[0], True, use("band_left"))
            second = self.add_truth(value.spine[1], True, use("band_right"))
            return first or second
        if name == PRELUDE + "bnot":
            return self.add_truth(value.spine[0], not truth, use("not_true" if truth else "not_false"))
        return False

    def environment(self):
        return tuple(var(level) for level in range(self.depth))

    def add_le(self, left, right, term, strict=False):
        """Record ``left <= right``, or ``left + 1 <= right`` when strict."""
        first, second = self.linear(left), self.linear(right)
        left_term = self.quote(left)
        if strict:
            first = self.plus(first, self.number(1))
            left_term = App(Const("suc"), left_term)
        self.facts.append((first, second, left_term, self.quote(right), term))

    # -- searching -----------------------------------------------------------

    def multipliers(self, facts):
        """A natural multiplier for each fact, or ``NoProof`` with a counterexample."""
        width = len(self.atoms)
        rows = []
        bounds = []
        for left, right, *_ in facts:
            rows.append([left[2].get(atom, 0) - right[2].get(atom, 0) for atom in range(width)])
            bounds.append(right[1] - left[1])
        solution, multipliers = solve(rows, bounds, width)
        if multipliers is None:
            raise NoProof(self.counterexample(solution))
        scale = lcm(*(value.denominator for value in multipliers))
        return [int(value * scale) for value in multipliers]

    def counterexample(self, solution):
        if solution:
            # An integer is shown as one number, and only if it was not built
            # from others: those follow from the rest.
            values = {}
            for atom, value in zip(self.atoms, solution):
                sign = 1
                if isinstance(atom, VNeutral) and isinstance(atom.head, HFun):
                    if atom.head.name in (INTEGER + "pos", INTEGER + "neg"):
                        sign = 1 if atom.head.name == INTEGER + "pos" else -1
                        atom = self.machine.force(atom.spine[0])
                        if any(self.machine.conv(atom, known, self.depth) for known in self.integers):
                            continue
                name = self.show(atom)
                values[name] = values.get(name, 0) + sign * value
            shown = ", ".join(f"{name} = {value}" for name, value in values.items())
            message = f"the facts allow {shown}"
            if any(value.denominator != 1 for value in solution):
                message += " (fractions: a reason that needs whole numbers is not found)"
        else:
            message = "it is false as it stands"
        if self.ignored:
            message += "; not used: " + ", ".join(self.ignored)
        return message

    # -- writing proofs ------------------------------------------------------

    def _list(self, item_type, items):
        result = App(Const(PRELUDE + "Nil", SMALL), item_type)
        for item in reversed(items):
            result = apps(Const(PRELUDE + "Cons", SMALL), [item_type, item, result])
        return result

    def _evidence(self, times):
        """The facts, the atoms, the passing check and one proof for each fact.

        Facts that are not needed are left out, so they cost the kernel nothing.
        """
        needed = [(count, fact) for count, fact in zip(times, self.facts) if count != 0]
        env = self._list(NAT, [self.quote(atom) for atom in self.atoms])
        fact_type = Const(LINEAR + "Fact")
        items = [
            apps(Const(LINEAR + "Le"), [NatLit(count), left[0], right[0]])
            for count, (left, right, *_) in needed
        ]
        proofs = Const(PRELUDE + "Tt")
        for index in reversed(range(len(items))):
            _, (_, _, left, right, term) = needed[index]
            claim = apps(
                Const(PRELUDE + "Eq", SMALL), [BOOL, apps(Const(PRELUDE + "le"), [left, right]), TRUE]
            )
            rest = apps(Const(LINEAR + "hold"), [self._list(fact_type, items[index + 1 :]), env])
            proofs = apps(Const(PRELUDE + "Both", SMALL * 2), [claim, rest, term, proofs])
        check = apps(Const(PRELUDE + "Refl", SMALL), [BOOL, TRUE])
        return self._list(fact_type, items), env, check, proofs

    def contradiction(self):
        """A proof of ``Empty`` from the facts alone."""
        facts, env, check, proofs = self._evidence(self.multipliers(self.facts))
        return apps(Const(LINEAR + "refute"), [facts, env, check, proofs])

    def prove_le(self, left, right, strict=False):
        """A proof of ``left <= right``, or of ``left + 1 <= right`` when strict."""
        goal, bound = self.linear(left), self.linear(right)
        if strict:
            goal = self.plus(goal, self.number(1))
        denial = (self.plus(bound, self.number(1)), goal)
        times = self.multipliers([denial] + self.facts)
        facts, env, check, proofs = self._evidence(times[1:])
        return apps(
            Const(LINEAR + "prove_le"),
            [goal[0], bound[0], NatLit(times[0]), facts, env, check, proofs],
        )

    def prove(self, goal):
        """A proof of the type ``goal``."""
        goal = self.machine.force(goal)
        if isinstance(goal, VData) and goal.name == PRELUDE + "Eq":
            carrier, left, right = goal.args
            carrier = self.machine.force(carrier)
            if isinstance(carrier, VData) and carrier.name == "Nat":
                return self.prove_equal(left, right)
            if isinstance(carrier, VData) and carrier.name == "Int":
                return self.prove_integers_equal(left, right)
            if isinstance(carrier, VData) and carrier.name == "Bool":
                left, right = self.machine.force(left), self.machine.force(right)
                if isinstance(left, VCon) and not isinstance(right, VCon):
                    back = self.prove_truth(right, left.name == "true")
                    return apps(
                        Const(PRELUDE + "sym", SMALL),
                        [BOOL, self.quote(right), self.quote(left), back],
                    )
                if isinstance(right, VCon):
                    return self.prove_truth(left, right.name == "true")
        if isinstance(goal, VData) and goal.name == PRELUDE + "Empty":
            return self.contradiction()
        raise NoProof(f"{self.show(goal)} is not a statement of linear arithmetic")

    def prove_equal(self, left, right):
        return apps(
            Const(ARITHMETIC + "le_antisym"),
            [
                self.quote(left), self.quote(right),
                self.prove_le(left, right), self.prove_le(right, left),
            ],
        )

    def prove_integers_equal(self, left, right):
        proof, statement = self.instance(INTEGER + "int_ext", (left, right))
        return App(proof, self.prove(self.machine.force(statement).domain))

    def prove_truth(self, value, truth):
        """A proof of ``Eq[value, truth]``."""
        value = self.machine.force(value)
        wanted = TRUE if truth else FALSE
        if isinstance(value, VCon):
            if (value.name == "true") == truth:
                return apps(Const(PRELUDE + "Refl", SMALL), [BOOL, wanted])
            claim = apps(Const(PRELUDE + "Eq", SMALL), [BOOL, Const(value.name), wanted])
            return apps(Const(PRELUDE + "absurd", SMALL), [claim, self.contradiction()])
        if isinstance(value, VNeutral) and isinstance(value.head, HFun):
            name = value.head.name
            operands = [self.quote(operand) for operand in value.spine]

            def by(lemma, proof):
                return apps(Const(ARITHMETIC + lemma), operands + [proof])

            if name in COMPARE:
                plain, equation = self.restated(value)
                return apps(
                    Const(PRELUDE + "trans", SMALL),
                    [
                        BOOL, self.quote(value), self.quote(plain), wanted,
                        equation, self.prove_truth(plain, truth),
                    ],
                )
            if name == INTEGER + "int_eq" and truth:
                proof = self.prove_integers_equal(*value.spine)
                return apps(Const(INTEGER + "int_eq_of_eq"), operands + [proof])
            if name == PRELUDE + "le":
                left, right = value.spine
                if truth:
                    return self.prove_le(left, right)
                return by("le_false", self.prove_le(right, left, strict=True))
            if name == PRELUDE + "lt":
                left, right = value.spine
                if truth:
                    return by("lt_from_le", self.prove_le(left, right, strict=True))
                return by("lt_false", self.prove_le(right, left))
            if name == PRELUDE + "nat_eq" and truth:
                return by("nat_eq_of_eq", self.prove_equal(*value.spine))
            if name == PRELUDE + "band" and truth:
                first = self.prove_truth(value.spine[0], True)
                second = self.prove_truth(value.spine[1], True)
                return apps(Const(ARITHMETIC + "both"), operands + [first, second])
            if name == PRELUDE + "bnot":
                lemma = "not_of_false" if truth else "not_of_true"
                return by(lemma, self.prove_truth(value.spine[0], not truth))
        raise NoProof(f"{self.show(value)} is not a comparison of numbers")
