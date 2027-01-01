"""Route shared-core requests through an untrusted kernel machine.

The checked reports are consumed by the same request trees as the
standalone inspector. A disagreement is a separate error and cannot
turn into a negative declaration judgment. The machine is used only
for reading and comparing terms, never to admit declarations here.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof import rules_live_request as request
from pcc.proof import rules_machine_certificate as certificate
from pcc.proof import rules_machine_quote as wire
from pcc.proof import terms as core
from pcc.proof.kernel import Context
from pcc.proof.prelude import Yes
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_fits import small_same
from pcc.proof.rules_locations import Local, Named, address
from pcc.proof.rules_normal import ground
from pcc.proof.rules_raw_query import IllTyped, query
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_schedule import answer, request_height
from pcc.proof.rules_spine import matches, split
from pcc.proof.rules_terms import Rec, Var


class Disagreement(ValueError):
    """An unsupported machine observation or a refuted claim."""


_RESERVED = frozenset(("Nat", "zero", "suc", "rec"))


def _natural(n):
    if type(n) is not int or n < 0:
        raise Disagreement("expected a natural number")
    return n


def image(t, depth, slots):
    """Read a machine quotation before checking it. Never alias a free local with a name."""
    match t:
        case core.Var(i):
            if _natural(i) >= depth:
                raise Disagreement("out-of-scope machine variable")
            return wire.Reference(Local(depth - i - 1))
        case core.Sort(i):
            return wire.Universe(_natural(i))
        case core.Const("Nat", ()):
            return wire.Numbers()
        case core.Const("zero", ()):
            return wire.Literal(0)
        case core.Const(name, ()) if name in slots:
            return wire.Reference(Named(slots[name]))
        case core.NatLit(n):
            return wire.Literal(_natural(n))
        case core.Lam(_, a, b):
            return wire.Abstraction(image(a, depth, slots), image(b, depth + 1, slots))
        case core.Pi(_, a, b):
            return wire.Function(image(a, depth, slots), image(b, depth + 1, slots))
        case core.App(core.Const("suc", ()), x):
            return wire.Successor(image(x, depth, slots))
        case core.App(f, x):
            head, args = core.unapply(t)
            if head == core.Const("rec") and len(args) == 4:
                return wire.Recursion(*(image(a, depth, slots) for a in args))
            return wire.Application(image(f, depth, slots), image(x, depth, slots))
    raise Disagreement("machine quotation outside the shared core")


def syntax(q, depth, names):
    """Map a checked input image into the kernel signature."""
    match q:
        case wire.Reference(Local(i)):
            return core.Var(depth - 1 - i)
        case wire.Reference(Named(i)):
            if i >= len(names):
                raise Disagreement("unbound signature slot")
            return core.Const(names[i])
        case wire.Universe(i):
            return core.Sort(i)
        case wire.Numbers():
            return core.Const("Nat")
        case wire.Literal(n):
            return core.NatLit(n)
        case wire.Successor(x):
            return core.App(core.Const("suc"), syntax(x, depth, names))
        case wire.Function(a, b):
            return core.Pi("x", syntax(a, depth, names), syntax(b, depth + 1, names))
        case wire.Abstraction(a, b):
            return core.Lam("x", syntax(a, depth, names), syntax(b, depth + 1, names))
        case wire.Application(f, x):
            return core.App(syntax(f, depth, names), syntax(x, depth, names))
        case wire.Recursion(p, z, s, n):
            return core.apps(core.Const("rec"), [syntax(x, depth, names) for x in (p, z, s, n)])
    raise Disagreement("unknown input image")


def _require(decision, operation):
    if not isinstance(decision, Yes):
        raise Disagreement(f"rejected machine {operation}")
    return decision.proof


@dataclass(frozen=True)
class Observation:
    source: object
    value: object
    image: wire.Image
    report: object


class Boundary:
    """One valid de Bruijn context with an optional suffix of family names."""

    def __init__(self, kernel, ctx, names=()):
        self.kernel = kernel
        self.ctx = ctx
        self.names = tuple(names)
        self.slots = {name: i for i, name in enumerate(self.names)}
        if len(self.slots) != len(self.names) or _RESERVED.intersection(self.slots):
            raise Disagreement("expected distinct family names apart from the numeric primitives")
        if any(name not in kernel.sig.datas for name in self.names):
            raise Disagreement("unknown family name")
        self.depth = width(ctx) - len(self.names)
        if self.depth < 0:
            raise Disagreement("more names than context entries")
        domains = []
        for _ in range(self.depth):
            domains.append(ctx.head)
            ctx = ctx.tail
        scope = Context()
        for t in reversed(domains):
            domain = syntax(wire.encode(scope.size, t), scope.size, self.names)
            scope = scope.extend("x", kernel.machine(scope).evaluate(domain, scope.env()))
        self.scope = scope
        self.machine = kernel.machine(scope)

    def _observe(self, t, verify):
        depth, m = self.depth, self.machine
        raw = syntax(wire.encode(depth, t), depth, self.names)
        value = m.force(m.evaluate(raw, self.scope.env()))
        q = image(m.quote(value, depth), depth, self.slots)
        proof = _require(verify(q), "quotation")
        for i in range(depth + len(self.names)):
            key = address(depth, i)
            target = key.level if isinstance(key, Local) else self.names[key.slot]
            bit = self.kernel._mentions(self.scope, value, target)
            _require(certificate.check_hit(self.ctx, t, depth, q, proof, i, bit), "occurrence")
        self._spine(value, q, proof)
        return Observation(t, value, q, proof)

    def _spine(self, value, q, proof):
        """Check live head, arity and every argument-to-local conversion used for uniformity."""
        depth = self.depth
        spine = split(wire.decode(depth, q), proof.normal)
        if isinstance(spine.root, Var):
            key = address(depth, spine.root.index)
            if isinstance(key, Local):
                if not isinstance(value, core.VNeutral) or value.head != core.HVar(key.level):
                    raise Disagreement("wrong neutral head")
                args = value.spine
            else:
                if not isinstance(value, core.VData) or value.name != self.names[key.slot] or value.levels:
                    raise Disagreement("wrong family head")
                args = value.args
        elif isinstance(spine.root, Rec):
            if not isinstance(value, core.VNeutral) or value.head != core.HFun("rec") or len(value.spine) < 4:
                raise Disagreement("wrong stuck recursor")
            args = value.spine[4:]
        else:
            return
        if len(args) != width(spine.args):
            raise Disagreement("wrong spine length")
        for i, argument in enumerate(args):
            for level in range(depth):
                bit = self.machine.conv(argument, core.var(level), depth)
                expected = matches(spine.args, spine.normals, i, depth - 1 - level)
                _require(certificate.same_bool(bit, expected), "parameter conversion")

    def evaluate(self, valid, t):
        """Check a single well-typed term, including named signature entries."""
        from pcc.proof.inspection import tower_at

        tower = tower_at([ground()], bound(valid, t))
        r = query(self.ctx, valid, t, None, tower)
        if isinstance(r, IllTyped):
            raise ValueError("ill-typed source")
        return self._observe(t, lambda q: request.check_raw(self.ctx, valid, t, r, self.depth, q))

    def compare(self, valid, t, u):
        """Check the live conversion, including eta, on two shared-core terms."""
        x, y = self.evaluate(valid, t), self.evaluate(valid, u)
        bit = self.machine.conv(x.value, y.value, self.depth)
        _require(certificate.check_conversion(
            self.ctx, t, u, self.depth, x.image, y.image, x.report, y.report, bit
        ), "conversion")
        return bit


def raw_step(kernel, p, tower):
    """An ill-typed source is refuted before ever entering the machine."""
    ctx, v, t = p.ctx, p.valid, p.term
    r = query(ctx, v, t, None, tower)
    if isinstance(r, IllTyped):
        return p.more(r)
    m = Boundary(kernel, ctx)
    x = m._observe(t, lambda q: request.check_raw(ctx, v, t, r, m.depth, q))
    return request.step_raw(ctx, t, p.more, r, m.depth, x.image, x.report)


def typed_step(kernel, p, tower):
    ctx, v, t, a, dt = p.ctx, p.valid, p.term, p.type_, p.typed
    n = request_height(ctx, t, a, v, dt)
    h = answer(n, None, tower, ctx, t, a, v, dt, small_same(n))
    m = Boundary(kernel, ctx)
    x = m._observe(t, lambda q: request.check_typed(ctx, v, t, a, dt, h, m.depth, q))
    return request.step(ctx, t, p.more, m.depth, x.image, x.report)
