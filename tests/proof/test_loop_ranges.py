"""The compiler's question whether a loop stays in i64, against its proof."""
import operator
from pathlib import Path
import random

import pytest

from pcc.frontends.python import py_parse
from pcc.frontends.python.codegen import typed_int_bounded_proof as ranges
from pcc.frontends.python.py_lift import lift_module
from pcc.proof import extract_loop_ranges as extract
from pcc.proof import integer_order
from pcc.proof import loop_ranges as proof
from pcc.proof.session import CheckError, Session
from pcc.proof.source_shape import Unsupported
from tests.proof.support import confirm_natively

PROOF = Path(proof.__file__)

#: The theorem as it is to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.integer_order import machine
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Int, Nat
from pcc.proof.loop_ranges import Code, Fits, Kept, Listed, ListsFit, Value, accepted, result, same, same_in_i64

I64: Nat = 9223372036854775808


def the_same(says: Fn[Nat, Int, Int, Bool], turns: Nat, code: Code, ranges: Fn[Nat, Kept], lists: Fn[Nat, Listed], store: Fn[Nat, Value],
             fits: Fits(I64, ranges, store), fit: ListsFit(I64, lists, store), yes: Eq[accepted(I64, code, ranges, lists), True]) -> Eq[
        result(lambda x: machine(I64, x), says, turns, code, store), result(lambda x: x, says, turns, code, store)]:
    return same_in_i64(says, turns, code, ranges, lists, store, fits, fit, yes)
'''


@pytest.fixture(scope="module")
def session():
    checked = Session()
    checked.check_file(str(PROOF))
    return checked


def test_the_compiler_asks_as_the_proof_says():
    extract.validate()


def test_the_theorem_checks_and_says_what_it_should(session):
    session._check_source("<claim>", "claim", CLAIM)
    confirm_natively(str(PROOF))


def changed(path, old, new):
    text = Path(path).read_text("utf-8")
    assert text.count(old) == 1, (old, text.count(old))
    return text.replace(old, new)


@pytest.mark.parametrize("old,new", [
    # An expression: a bound of the wrong side, a divisor that is not one number, a number that is no i64.
    ("return checked(half, a + -d, b + -c)", "return checked(half, a + -c, b + -d)"),
    ("c == d and nonneg(0) < c, checked(half, nonneg(0), c + -nonneg(1))", "nonneg(0) < c, checked(half, nonneg(0), c + -nonneg(1))"),
    ("            return checked(half, n, n)\n", "            return From(n, n)\n"),
    # A name that holds a list gets a number, and the loop still takes the list for what it was.
    ("return not is_list(lists(name)) and (\n                named(interval(half, e, ranges, unknown)) and accepted(half, then, note(name, interval(half, e, ranges, unknown), ranges), lists))",
     "return named(interval(half, e, ranges, unknown)) and accepted(half, then, note(name, interval(half, e, ranges, unknown), ranges), lists)"),
    # The total is read by a term, is the counter or the item, or stands twice in its own sum.
    ("return note(total, Unknown(), note(name, k, ranges))", "return note(name, k, ranges)"),
    ("return not (total == name) and (totals(g) == 1 and (", "return totals(g) == 1 and (totals(g) == 1 and ("),
    ("return not (total == name) and (totals(g) == 1 and (", "return not (total == name) and (not (total == name) and ("),
    # The counter moves first, or the bound is the total or the counter.
    ("return checked(half, start + 1, most(start + 1, top))", "return From(start, most(start, top + -nonneg(1)))"),
    ("return not (bound == total) and (not (bound == counter) and counts_safely(", "return not (bound == counter) and (not (bound == counter) and counts_safely("),
    ("return not (bound == total) and (not (bound == counter) and counts_safely(", "return not (bound == total) and (not (bound == total) and counts_safely("),
    ("start == last and grows_safely", "start == start and grows_safely"),
])
def test_a_weaker_question_has_no_proof(session, old, new):
    with pytest.raises(CheckError):
        session._check_source("<changed>", "changed", changed(PROOF, old, new))


@pytest.mark.parametrize("old,new", [
    ("    if lo > hi or lo < _I64_MIN or hi > _I64_MAX:\n", "    if lo > hi or hi > _I64_MAX:\n"),
    ("_I64_MAX = (1 << 63) - 1", "_I64_MAX = 1 << 63"),
    ("            return _checked_interval(a - d, b - c)\n", "            return _checked_interval(a - c, b - d)\n"),
    ("    initial = env.pop(name, None)\n", "    initial = env.get(name)\n"),
    ("            if stmt.targets[0].ident in sequences:\n                return None\n", ""),
    ("        if counter_updated_first:\n", "        if False:\n"),
    ("        if loop.target.ident == returned.ident:\n            return None\n", ""),
    ("            if proven is None:\n                valid = False\n                break\n", "            if proven is None:\n                break\n"),
])
def test_any_other_question_is_refused(tmp_path, old, new):
    other = tmp_path / "changed.py"
    other.write_text(changed(extract.RANGES, old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract.validate(other)


# -- functions made by chance -----------------------------------------------------------------

COMPARE = {"<": operator.lt, "<=": operator.le, "==": operator.eq, "!=": operator.ne, ">": operator.gt, ">=": operator.ge}
OPERATORS = {"+": proof.Sum, "-": proof.Less, "*": proof.Product, "%": proof.Rest, "//": proof.Quotient}
WIDE = 1 << 63


def says(how):
    return lambda x: lambda y: COMPARE[list(COMPARE)[how]](x, y)


class Made:
    """A function with a loop, in Python and as the proof has it."""

    def __init__(self, chance):
        self.chance = chance
        self.helpers = []
        self.numbers = {1: self.start(), 2: self.start(), 3: self.near(), 4: self.near()}
        self.lists = {5: [self.near() for _ in range(chance.randrange(4))], 6: [self.near() for _ in range(chance.randrange(1, 4))]}
        self.names = [1, 2, 3, 4] * 4 + [5, 6]
        self.before = []
        for _ in range(chance.choice([0, 1, 1, 2, 3])):
            name = chance.choice([2, 2, 3, 4, 7, 5] if chance.random() < 0.3 else [2, 3, 4, 7])
            self.before.append((name, self.expression(2)))
            self.names.append(name)
        total = chance.choice([2] * 12 + [1, 3, 5])
        if chance.random() < 0.6:
            counter, bound, first = 1, chance.choice([3] * 12 + [1, 2, 7]), chance.random() < 0.5
            self.names += [counter] * 6
            tree = self.grown(total)
            self.loop = proof.While(counter, bound, total, tree[1], first)
            lines = [f"        v{total} = {tree[0]}", f"        v{counter} = v{counter} + 1"]
            self.text = [f"    while v{counter} < v{bound}:"] + (lines[::-1] if first else lines)
        else:
            source, item = chance.choice([5, 6, 6, 3]), chance.choice([8] * 12 + [total, 4, 6])
            self.names += [item] * 6
            tree = self.grown(total)
            self.loop = proof.For(source, item, total, tree[1])
            self.text = [f"    for v{item} in v{source}:", f"        v{total} = {tree[0]}"]
        self.total = total

    def start(self):
        return self.chance.choice([0, 0, 1, 5, -3, WIDE - 4, -WIDE + 2])

    def near(self):
        return self.chance.choice([0, 1, 2, 3, 7, 12, -2, 1 << 61, 1 << 62, WIDE - 1, -WIDE])

    def expression(self, depth, names=None):
        """The text of an expression, and the expression of the proof."""
        chance = self.chance
        names = self.names if names is None else names
        if depth == 0 or chance.random() < 0.25:
            if chance.random() < 0.5:
                number = abs(self.near())
                return str(number), proof.Number(number)
            name = chance.choice(names)
            return f"v{name}", proof.Read(name)
        kind = chance.random()
        if kind < 0.12 and len(self.helpers) < 3:
            parameters = chance.sample([11, 12, 13], chance.choice([1, 2]))
            body = self.expression(depth - 1, parameters)
            name = f"helper{len(self.helpers)}"
            self.helpers.append(f"def {name}({', '.join(f'v{one}: int' for one in parameters)}) -> int:\n    return {body[0]}\n")
            arguments = [self.expression(depth - 1, names) for _ in parameters]
            call = proof.Body(body[1])
            for parameter, argument in reversed(list(zip(parameters, arguments))):
                call = proof.Given(parameter, argument[1], call)
            return f"{name}({', '.join(text for text, _ in arguments)})", call
        left, right = self.expression(depth - 1, names), self.expression(depth - 1, names)
        if kind < 0.22:
            how = chance.randrange(len(COMPARE))
            return f"({left[0]} {list(COMPARE)[how]} {right[0]})", proof.Compared(how, left[1], right[1])
        sign = chance.choice(["+", "-", "*", "%", "%", "//", "//"])
        if sign in ("%", "//") and chance.random() < 0.8:
            number = chance.choice([1, 2, 7, 1000])
            right = str(number), proof.Number(number)
        return f"({left[0]} {sign} {right[0]})", OPERATORS[sign](left[1], right[1])

    def grown(self, total):
        """The total and some terms, added in any order."""
        chance = self.chance
        parts = [(f"v{total}", proof.Total())] * chance.choice([1] * 15 + [0, 2])
        for _ in range(chance.choice([1, 1, 2, 3])):
            text, e = self.expression(chance.randrange(3))
            parts.append((text, self.as_grown(e, total)))
        chance.shuffle(parts)
        while len(parts) > 1:
            at = chance.randrange(len(parts) - 1)
            (one, left), (other, right) = parts[at:at + 2]
            parts[at:at + 2] = [(f"({one} + {other})", proof.Plus(left, right))]
        return parts[0]

    def as_grown(self, e, total):
        """The compiler flattens the sum of a term into the sum of the turn."""
        if isinstance(e, proof.Sum):
            return proof.Plus(self.as_grown(e.left, total), self.as_grown(e.right, total))
        return proof.Total() if e == proof.Read(total) else proof.Term(e)

    def source(self):
        kinds = {1: "int", 2: "int", 3: "int", 4: "int", 5: "list[int]", 6: "list[int]"}
        return "\n".join(self.helpers + [f"def made({', '.join(f'v{name}: {kind}' for name, kind in kinds.items())}) -> int:"]
                         + [f"    v{name} = {text}" for name, (text, _) in self.before] + self.text + [f"    return v{self.total}"]) + "\n"

    def code(self):
        code = self.loop
        for name, (_, e) in reversed(self.before):
            code = proof.Assign(name, e, code)
        return code

    def compiler(self):
        """Whether the compiler takes the function for the values of its parameters."""
        module = lift_module(py_parse.parse(self.source(), filename="made.py"), "made.py", "made")
        functions = ranges._function_map(module)
        known = [((self.numbers[name], self.numbers[name]), -1) for name in (1, 2, 3, 4)]
        known += [((min(items), max(items)) if items else (0, 0), len(items)) for items in self.lists.values()]
        return ranges._prove_loop_root(functions["made"], known, functions) is not None

    def proof(self):
        numbers, lists = self.numbers, self.lists
        return proof.accepted(
            proof.HALF, self.code(), lambda name: proof.From(numbers[name], numbers[name]) if name in numbers else proof.Unknown(),
            lambda name: proof.Items(*((min(lists[name]), max(lists[name])) if lists[name] else (0, 0)), len(lists[name])) if name in lists else proof.NoList())

    def store(self, name):
        return proof.Whole(self.numbers[name]) if name in self.numbers else proof.Many(self.lists.get(name, []))


def turns(made):
    """More turns than the loop takes, or nothing for a loop that takes too many to run."""
    after = {}
    exec(made.source(), after)
    counted = isinstance(made.loop, proof.While)
    if counted:
        # The bound is a parameter here, or was assigned before the loop.
        before = {f"v{name}": value for name, value in {**made.numbers, **made.lists}.items()}
        for name, (text, _) in made.before:
            before[f"v{name}"] = eval(text, after, before)
        many = before[f"v{made.loop.bound}"] - before[f"v{made.loop.counter}"]
        if many > 20:
            return None
    return 30, after["made"](*made.numbers.values(), *[list(items) for items in made.lists.values()])


def test_the_question_is_the_one_of_the_proof_and_accepted_loops_run_the_same(monkeypatch):
    # The proof divides by taking away one divisor at a time.
    monkeypatch.setattr(integer_order, "div", lambda n, m: n // m if m else 0)
    monkeypatch.setattr(integer_order, "mod", lambda n, m: n % m if m else n)
    monkeypatch.setattr(integer_order, "monus", lambda n, m: max(n - m, 0))
    chance = random.Random(20270103)
    accepted = refused = ran = 0
    for _ in range(6000):
        made = Made(chance)
        answer = made.proof()
        # The compiler also refuses a loop of more than ten million turns and a sum without a term.
        if answer and not made.compiler():
            assert not proof.terms(made.loop.grown) or turns(made) is None, made.source()
            continue
        assert answer == made.compiler(), made.source()
        if not answer:
            refused += 1
            continue
        accepted += 1
        run = turns(made)
        if run is None:
            continue
        ran += 1
        fuel, python = run
        exact = proof.result(lambda x: x, says, fuel, made.code(), made.store)
        assert exact == proof.Returned(python), made.source()
        assert proof.result(lambda x: proof.machine(proof.HALF, x), says, fuel, made.code(), made.store) == exact
    assert accepted > 600 and refused > 2000 and ran > 600, (accepted, refused, ran)
