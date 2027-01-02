"""Plan factorizations of a verified polynomial under a fixed search budget.

The controller may rank factors. Only the host builds IR, checks a whole
replacement and decides whether to publish it. No task identifier or test
result is available at a decision point.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from pcc.ir.eqsat.certificate import admitted, certificate, check
from pcc.ir.eqsat.cost import arithmetic_cost, cost
from pcc.ir.eqsat.optimize import optimize
from pcc.ir.structured.interpreter import execute
from pcc.ir.structured.model import Builder, Function, WIDTHS
from scripts.pcc_optimization_opportunities import require


FEATURES = ("uses", "degree", "repeated", "partners", "overlap", "linear", "negative", "pairs")
FIXED = "uses"
SECOND = "degree"
PARTITIONS = 12
MAX_POLICY_OPS = 8


@lru_cache(maxsize=8192)
def work(fn, target):
    """Use the emitted loop for workloads and IR cost for decision code."""
    if (target == "arm64-apple-darwin"
            and [op.dtype for op in fn.operations if op.opcode == "arg"] == ["i64"] * 4):
        from .native import loop_work
        return loop_work(fn)
    return cost(fn, target)


@dataclass(frozen=True)
class Snapshot:
    """A rollback point, shared by all competing policies."""
    original: Function
    incumbent: Function
    proof: object
    target: str

    @classmethod
    def capture(cls, fn, target):
        require(admitted(fn), "outside the arithmetic certificate domain")
        witness = certificate(fn)
        stock = optimize(fn, target).function
        require(check(fn, stock, witness), "invalid incumbent certificate")
        return cls(fn, stock, witness, target)

    @lru_cache(maxsize=4096)
    def verify_choice(self, candidate):
        if not admitted(candidate):
            return self.incumbent, "outside budget"
        require(check(self.original, candidate, self.proof), "invalid whole-expression certificate")
        if (cost(candidate, self.target) >= cost(self.incumbent, self.target)
                or sum(map(arithmetic_cost, candidate.operations)) >=
                sum(map(arithmetic_cost, self.incumbent.operations))):
            return self.incumbent, "keep"
        if work(candidate, self.target) >= work(self.incumbent, self.target):
            return self.incumbent, "keep"
        return candidate, "replace"


def compile_score(tree):
    """Interpret policy data as bounded arithmetic, never as Python source."""
    builder = Builder()
    params = {name: builder.argument("i64") for name in FEATURES}
    remaining = MAX_POLICY_OPS

    def lower(expr):
        nonlocal remaining
        if isinstance(expr, str):
            require(expr in params, "unknown decision feature")
            return params[expr]
        remaining -= 1
        require(remaining >= 0 and isinstance(expr, list) and len(expr) == 3
                and expr[0] in ("add", "sub", "mul"), "invalid or oversized decision program")
        return builder.binary(expr[0], lower(expr[1]), lower(expr[2]))

    fn = builder.finish(lower(tree))
    require(admitted(fn), "decision program outside proof budget")
    return fn


def score(fn, features):
    return _score(fn, tuple(features))


@lru_cache(maxsize=16384)
def _score(fn, features):
    bits = execute(fn, features)
    return bits - (1 << 64) if bits >= 1 << 63 else bits


def _split(terms, index):
    divisible, rest = [], []
    for coefficient, factors in terms:
        if index in factors:
            i = factors.index(index)
            divisible.append((coefficient, factors[:i] + factors[i + 1:]))
        else:
            rest.append((coefficient, factors))
    return tuple(divisible), tuple(rest)


def _features(group, rest, index):
    factors = [key for _, key in group]
    counts = {}
    for key in factors:
        for var in set(key):
            counts[var] = counts.get(var, 0) + 1
    others = {key for _, key in rest}
    return (len(group), sum(map(len, factors)), counts.get(index, 0), len(counts),
            sum(key in others for key in factors), factors.count(()),
            sum(c < 0 for c, _ in group), sum(n * (n - 1) // 2 for n in counts.values()))


def _signed(group, choice):
    """Nonnegative i extracts x[i]. Its complement extracts -x[i]."""
    return group if choice >= 0 else tuple((-c, key) for c, key in group)


def plan(state, scorer, *, force_first=None):
    """Materialize one bounded Horner decomposition from this snapshot.

    The optional forced choice is a training-only counterfactual. With
    a remainder, either sign is legal as R + xG equals R - x(-G).
    """
    dtype = state.proof.dtype
    modulus = 1 << WIDTHS[dtype]
    terms = tuple((c if c < modulus // 2 else c - modulus, key)
                  for c, key in state.proof.terms)
    b = Builder()
    args = [b.argument(dtype) for _ in range(state.proof.arity)]
    common = {}
    trace = []

    def constant(value):
        key = ("literal", value)
        if key not in common:
            common[key] = b.literal(dtype, value)
        return common[key]

    def binary(op, left, right):
        if op in ("mul", "add") and left > right:
            left, right = right, left
        key = (op, left, right)
        if key not in common:
            common[key] = b.binary(op, left, right)
        return common[key]

    def join(parts):
        # Keep the sign outside a product until the first positive term.
        parts.sort(key=lambda part: part[0])
        if not parts:
            return constant(0)
        value = None
        for negative, ref in parts:
            if value is None and not negative:
                value = ref
            else:
                value = binary("sub" if negative else "add",
                               constant(0) if value is None else value, ref)
        return value

    def emit(poly):
        choices = []
        if len(trace) < PARTITIONS:
            for index in sorted({v for _, key in poly for v in key}):
                group, rest = _split(poly, index)
                if len(group) >= 2:
                    for action in ((index, ~index) if rest else (index,)):
                        features = _features(_signed(group, action), rest, index)
                        choices.append((action, features, score(scorer, features)))
        if choices:
            chosen = max(choices, key=lambda item: item[2])[0]
            if not trace and force_first is not None:
                require(any(v == force_first for v, _, _ in choices), "invalid counterfactual")
                chosen = force_first
            trace.append(dict(choice=chosen, options=choices))
            var = chosen if chosen >= 0 else ~chosen
            group, rest = _split(poly, var)
            value = binary("mul", args[var], emit(_signed(group, chosen)))
            if not rest:
                return value
            if chosen < 0:
                return binary("sub", emit(rest), value)
            return binary("add", value, emit(rest))
        parts = []
        for coefficient, key in poly:
            values = [args[v] for v in key]
            if abs(coefficient) != 1 or not key:
                # The most negative signed value is its own additive inverse.
                magnitude = abs(coefficient)
                values.append(constant(-magnitude if magnitude == modulus // 2 else magnitude))
            value = values[0]
            for v in values[1:]:
                value = binary("mul", value, v)
            parts.append((coefficient < 0, value))
        return join(parts)

    proposal = b.finish(emit(terms))
    final, verdict = state.verify_choice(proposal)
    return final, dict(trace=trace, verdict=verdict, cost=work(final, state.target))


@lru_cache(maxsize=512)
def _reference(state):
    return plan(state, compile_score(FIXED))


def choose(state, scorer, *, force_first=None):
    """Both policies get two passes, with use count as the common first pass.

    The second pass always restarts at the same snapshot. Objective and
    tie breaking use only the generated code, never runtime observations.
    """
    first, baseline = _reference(state)
    second, current = plan(state, scorer, force_first=force_first)
    keep = current["cost"] >= baseline["cost"]
    saved = first if keep else second
    return saved, dict(cost=min(current["cost"], baseline["cost"]),
                       verdict=baseline["verdict"] if keep else current["verdict"],
                       selected=0 if keep else 1, first_cost=baseline["cost"],
                       second_cost=current["cost"], first_trace=baseline["trace"],
                       trace=current["trace"])


def improve_scorer(tree, parent, target):
    """Use the previous generation on the next decision program itself."""
    raw = compile_score(tree)
    state = Snapshot.capture(raw, target)
    reduced, info = plan(state, parent)
    require(check(raw, reduced, state.proof), "decision program changed meaning")
    return reduced, dict(raw=cost(raw, target), stock=cost(state.incumbent, target),
                         final=info["cost"], trace=info["trace"])
