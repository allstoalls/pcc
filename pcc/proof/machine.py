"""Evaluation, forcing, readback and conversion.

A :class:`Machine` interprets values relative to three things:

``signature``  global data types, constructors and functions
``defs``       context variables refined by pattern matching (level -> value)
``metas``      metavariable solutions, during elaboration only

Values are never updated in place.  A neutral value whose head later becomes
defined is resolved on demand by :meth:`Machine.force`, so the same value can
be read under different refinements in different branches of a case tree.
"""

from __future__ import annotations

from pcc.proof import rules_record_scan
from pcc.proof.terms import (
    App,
    Closure,
    Const,
    Field,
    HField,
    HFun,
    HMeta,
    HVar,
    Lam,
    Leaf,
    Meta,
    NatLit,
    Pi,
    Sort,
    Split,
    VCon,
    VData,
    VLam,
    VNat,
    VNeutral,
    VPi,
    VSort,
    Var,
    With,
    apps,
    level_at_most,
    var,
)


class MachineError(Exception):
    """The machine was asked to do something no well-typed term needs."""


def _truth(flag):
    return VCon("true" if flag else "false", ())


# What each accelerated function computes on two literals.  The kernel enables
# an entry only for a function whose case tree is the one it states for that
# operation, so the result is the one the case tree would reach.
NATIVE = {
    "add": lambda a, b: VNat(a + b),
    "mul": lambda a, b: VNat(a * b),
    "monus": lambda a, b: VNat(a - b if a > b else 0),
    "lt": lambda a, b: _truth(a < b),
    "le": lambda a, b: _truth(a <= b),
    "nat_eq": lambda a, b: _truth(a == b),
}


# ``n + k`` and ``n * k`` with an unknown ``n`` stay as they are beyond this
# literal ``k``.  Leaving a call alone can only make two terms fail to compare
# equal; it never makes different terms equal.
UNFOLD_LIMIT = 64


class Machine:
    __slots__ = ("sig", "defs", "metas", "resolved", "compared")

    def __init__(self, signature, defs=None, metas=None):
        self.sig = signature
        self.defs = defs if defs is not None else {}
        self.metas = metas
        # What this machine already worked out, by the identity of the values,
        # which are kept so that no other value can get the same identity.
        # Nothing it depends on changes: definitions belong to one context.
        self.resolved = {}
        self.compared = {}

    # -- evaluation ----------------------------------------------------------

    def evaluate(self, term, env):
        if isinstance(term, Var):
            return env[len(env) - 1 - term.index]
        if isinstance(term, App):
            if isinstance(term.fn, Field):
                return self.field(term.fn, self.evaluate(term.arg, env))
            return self.apply(self.evaluate(term.fn, env), self.evaluate(term.arg, env))
        if isinstance(term, Const):
            return self.constant(term.name, term.levels)
        if isinstance(term, Lam):
            return VLam(term.name, self.evaluate(term.domain, env), Closure(env, term.body))
        if isinstance(term, Pi):
            return VPi(term.name, self.evaluate(term.domain, env), Closure(env, term.codomain))
        if isinstance(term, Sort):
            return VSort(term.level)
        if isinstance(term, Meta):
            return VNeutral(HMeta(term.ident), ())
        if isinstance(term, NatLit):
            return VNat(term.value)
        raise MachineError(f"cannot evaluate {term!r}")

    def constant(self, name, levels=()):
        kind = self.sig.kind(name)
        if kind == "data":
            return VData(name, (), levels)
        if kind == "constructor":
            return VCon(name, (), levels)
        if kind == "function":
            value = VNeutral(HFun(name, levels), ())
            if self.sig.functions[name].arity == 0:
                return self.force(value)
            return value
        raise MachineError(f"unknown constant {name!r}")

    def field(self, field, subject):
        """One field of a record value."""
        subject = self.force(subject)
        if isinstance(subject, VCon):
            return subject.args[self.sig.constructors[subject.name].nparams + field.index]
        return VNeutral(HField(field, subject), ())

    def fields(self, constructor, subject):
        """All fields of a value whose type is the record that ``constructor`` builds."""
        info = self.sig.constructors[constructor]
        return tuple(
            self.field(Field(constructor, index, name), subject)
            for index, name in enumerate(info.fields)
        )

    def record_of(self, value):
        """The constructor's name if ``value`` is a fully built record."""
        if isinstance(value, VCon):
            info = self.sig.constructors[value.name]
            if rules_record_scan.ready(self.sig.datas[info.data].record, info.nparams, info.nargs, len(value.args)):
                return value.name
        return None

    def apply_closure(self, closure, value):
        return self.evaluate(closure.body, closure.env + (value,))

    def apply(self, fn, arg):
        if isinstance(fn, VLam):
            return self.apply_closure(fn.closure, arg)
        if isinstance(fn, VNeutral):
            value = VNeutral(fn.head, fn.spine + (arg,))
            if isinstance(fn.head, HFun) and not self.sig.is_silent(fn.head.name):
                return self.force(value)
            return value
        if isinstance(fn, VData):
            if len(fn.args) >= self.sig.datas[fn.name].arity:
                raise MachineError(f"data type {fn.name} applied to too many arguments")
            return VData(fn.name, fn.args + (arg,), fn.levels)
        if isinstance(fn, VCon):
            if len(fn.args) >= self.sig.constructors[fn.name].arity:
                raise MachineError(f"constructor {fn.name} applied to too many arguments")
            return VCon(fn.name, fn.args + (arg,), fn.levels)
        raise MachineError("application of a value that is not a function")

    def apply_spine(self, value, spine):
        for arg in spine:
            value = self.apply(value, arg)
        return value

    # -- forcing -------------------------------------------------------------

    def force(self, value, opening=False):
        """Resolve the head of a value as far as current knowledge allows.

        A literal comes back as its outermost constructor, ``zero`` or ``suc``
        of the literal one smaller.  A function that waits only for a record's
        constructor stays as it is unless ``opening`` is set; see :meth:`open`.
        """
        if isinstance(value, VNat):
            return self.expose(value)
        if self.metas is not None or not isinstance(value, VNeutral):
            return self._resolve(value, opening)
        # A stuck value is asked for again by every value around it.
        key = (id(value), opening)
        found = self.resolved.get(key)
        if found is None:
            found = self.resolved[key] = (value, self._resolve(value, opening))
        return found[1]

    def _resolve(self, value, opening):
        while isinstance(value, VNeutral):
            head = value.head
            if isinstance(head, HVar):
                definition = self.defs.get(head.level)
                if definition is None:
                    return value
                value = self.apply_spine(definition, value.spine)
            elif isinstance(head, HMeta):
                solution = None if self.metas is None else self.metas.solution(head.ident)
                if solution is None:
                    return value
                value = self.apply_spine(solution, value.spine)
            elif isinstance(head, HField):
                subject = self.force(head.subject, opening)
                if not isinstance(subject, VCon):
                    if subject is head.subject:
                        return value
                    return VNeutral(HField(head.field, subject), value.spine)
                value = self.apply_spine(self.field(head.field, subject), value.spine)
            else:
                unfolded = self.unfold(head.name, head.levels, value.spine, opening)
                if unfolded is None:
                    return value
                value = unfolded
        if isinstance(value, VNat):
            return self.expose(value)
        return value

    def open(self, value):
        """Like :meth:`force`, reading the fields of records on the way.

        Every record is built from its fields, so a function that splits on
        one can always go on.  Doing it at once would write out the function's
        body at each use, proofs included; it is done when a comparison or a
        type needs it.
        """
        return self.force(value, True)

    def force_type(self, value):
        """The head of a type, opened when that is needed to see it."""
        value = self.force(value)
        return self.open(value) if isinstance(value, VNeutral) else value

    @staticmethod
    def expose(value):
        if value.value == 0:
            return VCon("zero", ())
        return VCon("suc", (VNat(value.value - 1),))

    def literal(self, value):
        """The natural number ``value`` denotes, or ``None`` if it is not closed."""
        count = 0
        while True:
            if isinstance(value, VNat):
                return count + value.value
            value = self.force(value)
            if not isinstance(value, VCon):
                return None
            if value.name == "zero" and not value.args:
                return count
            if value.name != "suc" or len(value.args) != 1:
                return None
            count += 1
            value = value.args[0]

    def _numeral_value(self, value):
        """``literal`` for a forced constructor of ``Nat``, else ``None``."""
        if isinstance(value, VCon) and value.name in ("zero", "suc"):
            return self.literal(value)
        return None

    def unfold(self, name, levels, spine, opening=False):
        """Run a function's case tree.  ``None`` when it is stuck."""
        info = self.sig.functions[name]
        tree = info.tree
        if tree is not None and levels:
            tree = info.at(levels).tree
        if tree is None or len(spine) < info.arity:
            return None
        operation = self.sig.accelerated.get(name)
        if operation is not None:
            left = self.literal(spine[0])
            if left is not None:
                right = self.literal(spine[1])
                if right is not None:
                    return self.apply_spine(NATIVE[operation](left, right), spine[2:])
            elif operation in ("add", "mul"):
                # These recurse on the second argument, one unit at a time.
                if isinstance(spine[1], (VNat, VCon)):
                    right = self.literal(spine[1])
                    if right is not None and right > UNFOLD_LIMIT:
                        return None
        env = spine[: info.arity]
        while True:
            if isinstance(tree, Leaf):
                result = self.evaluate(tree.body, env)
                return self.apply_spine(result, spine[info.arity :])
            if isinstance(tree, Split):
                scrutinee = self.force(env[tree.level], opening)
                if opening and isinstance(scrutinee, VNeutral) and self._splits_record(tree):
                    ((name, tree),) = tree.branches
                    env = env + self.fields(name, scrutinee)
                    continue
                if not isinstance(scrutinee, VCon):
                    return None
                constructor = self.sig.constructors[scrutinee.name]
                if len(scrutinee.args) != constructor.arity:
                    return None
                subtree = tree.branch(scrutinee.name)
                if subtree is None:
                    return None
                env = env + scrutinee.args[constructor.nparams :]
                tree = subtree
            elif isinstance(tree, With):
                copies = tuple(env[level] for level, _ in tree.rebinds)
                env = env + (self.evaluate(tree.scrutinee, env),) + copies
                tree = tree.body
            else:
                raise MachineError(f"malformed case tree in {name}")

    def _splits_record(self, tree):
        """Whether ``tree`` only names the fields of a record.

        Then it can go on without knowing how the record was built.
        """
        if len(tree.branches) != 1:
            return False
        return self.sig.datas[self.sig.constructors[tree.branches[0][0]].data].record

    # -- readback ------------------------------------------------------------

    def read(self, value):
        """``value`` computed as far as its outside goes, unless it is a proof.

        Which proof of an equation it is makes no difference to anything, so a
        call that gives one is written down as it stands. Its computation can
        be long: it is the whole argument behind the equation.
        """
        return value if self.proves(value) else self.force(value)

    def proves(self, value):
        """Whether ``value`` is a call that proves an equation."""
        return (
            isinstance(value, VNeutral) and isinstance(value.head, HFun) and self.sig.is_silent(value.head.name)
        )

    def quote(self, value, depth):
        """The normal form of a value, as a term at ``depth``.

        Calls that prove equations are left as they are; see :meth:`read`.
        """
        if isinstance(value, VNat):
            return NatLit(value.value)
        value = self.read(value)
        number = self._numeral_value(value)
        if number is not None:
            return NatLit(number)
        if isinstance(value, VNeutral):
            head = value.head
            if isinstance(head, HVar):
                term = Var(depth - 1 - head.level)
            elif isinstance(head, HMeta):
                term = Meta(head.ident)
            elif isinstance(head, HField):
                term = App(head.field, self.quote(head.subject, depth))
            else:
                term = Const(head.name, head.levels)
            return apps(term, [self.quote(arg, depth) for arg in value.spine])
        if isinstance(value, VCon):
            return apps(Const(value.name, value.levels), [self.quote(arg, depth) for arg in value.args])
        if isinstance(value, VData):
            return apps(Const(value.name, value.levels), [self.quote(arg, depth) for arg in value.args])
        if isinstance(value, VSort):
            return Sort(value.level)
        if isinstance(value, VPi):
            body = self.apply_closure(value.closure, var(depth))
            return Pi(value.name, self.quote(value.domain, depth), self.quote(body, depth + 1))
        if isinstance(value, VLam):
            body = self.apply_closure(value.closure, var(depth))
            return Lam(value.name, self.quote(value.domain, depth), self.quote(body, depth + 1))
        raise MachineError(f"cannot read back {value!r}")

    def quote_renamed(self, value, depth, renaming):
        """Like :meth:`quote`, sending each level in ``renaming`` to its image."""
        if isinstance(value, VNat):
            return NatLit(value.value)
        value = self.read(value)
        number = self._numeral_value(value)
        if number is not None:
            return NatLit(number)
        if isinstance(value, VNeutral):
            head = value.head
            if isinstance(head, HVar):
                term = Var(depth - 1 - renaming.get(head.level, head.level))
            elif isinstance(head, HMeta):
                term = Meta(head.ident)
            elif isinstance(head, HField):
                term = App(head.field, self.quote_renamed(head.subject, depth, renaming))
            else:
                term = Const(head.name, head.levels)
            return apps(term, [self.quote_renamed(arg, depth, renaming) for arg in value.spine])
        if isinstance(value, (VCon, VData)):
            return apps(
                Const(value.name, value.levels),
                [self.quote_renamed(arg, depth, renaming) for arg in value.args],
            )
        if isinstance(value, VSort):
            return Sort(value.level)
        if isinstance(value, VPi):
            body = self.apply_closure(value.closure, var(depth))
            return Pi(
                value.name,
                self.quote_renamed(value.domain, depth, renaming),
                self.quote_renamed(body, depth + 1, renaming),
            )
        if isinstance(value, VLam):
            body = self.apply_closure(value.closure, var(depth))
            return Lam(
                value.name,
                self.quote_renamed(value.domain, depth, renaming),
                self.quote_renamed(body, depth + 1, renaming),
            )
        raise MachineError(f"cannot read back {value!r}")

    # -- conversion ----------------------------------------------------------

    def conv(self, left, right, depth):
        """Definitional equality of two values.

        Values of different types may be given, as when a term is looked for
        inside another; the answer is then of no use unless it is no.
        """
        if left is right:
            return True
        if self.metas is not None:
            return self._conv(left, right, depth)
        # A comparison that fails is tried again with both sides opened, and
        # so are those inside it.
        key = (id(left), id(right), depth)
        found = self.compared.get(key)
        if found is None:
            found = self.compared[key] = (left, right, self._conv(left, right, depth))
        return found[2]

    def _conv(self, left, right, depth):
        if (
            self.proves(left) and self.proves(right) and left.head == right.head
            and len(left.spine) == len(right.spine)
            and all(self.conv(one, other, depth) for one, other in zip(left.spine, right.spine))
        ):
            return True
        left = self.force(left)
        right = self.force(right)
        if self._conv_forced(left, right, depth):
            return True
        try:
            opened, other = self.open(left), self.open(right)
            if opened is left and other is right:
                return False
            return self._conv_forced(opened, other, depth)
        except MachineError:
            # Only values of different types come here: a stuck call that was
            # applied to a fresh variable turned out to be no function.
            return False

    def within(self, actual, expected, depth):
        """Whether every member of ``actual`` may be used as one of ``expected``.

        A universe holds the members of the smaller ones, and a function type
        follows its result type. Everything else must be equal.
        """
        if self.conv(actual, expected, depth):
            return True
        actual, expected = self.force_type(actual), self.force_type(expected)
        if isinstance(actual, VSort) and isinstance(expected, VSort):
            return level_at_most(actual.level, expected.level)
        if not (isinstance(actual, VPi) and isinstance(expected, VPi)):
            return False
        if not self.conv(actual.domain, expected.domain, depth):
            return False
        argument = var(depth)
        return self.within(
            self.apply_closure(actual.closure, argument),
            self.apply_closure(expected.closure, argument),
            depth + 1,
        )

    def _conv_forced(self, left, right, depth):
        number = self._numeral_value(left)
        if number is not None:
            other = self._numeral_value(right)
            if other is not None:
                return number == other
        if isinstance(left, VLam) or isinstance(right, VLam):
            if not (self._applicable(left) and self._applicable(right)):
                return False
            fresh = var(depth)
            return self.conv(self.apply(left, fresh), self.apply(right, fresh), depth + 1)
        if isinstance(left, VSort):
            return isinstance(right, VSort) and left.level == right.level
        if isinstance(left, VPi):
            if not isinstance(right, VPi):
                return False
            if not self.conv(left.domain, right.domain, depth):
                return False
            fresh = var(depth)
            return self.conv(
                self.apply_closure(left.closure, fresh),
                self.apply_closure(right.closure, fresh),
                depth + 1,
            )
        if isinstance(left, VData):
            return (
                isinstance(right, VData)
                and left.name == right.name
                and left.levels == right.levels
                and self._conv_all(left.args, right.args, depth)
            )
        if isinstance(left, VNeutral) and isinstance(right, VCon):
            left, right = right, left
        if isinstance(left, VCon):
            if isinstance(right, VNeutral):
                # A record is what its fields say.
                name = self.record_of(left)
                if name is None:
                    return False
                info = self.sig.constructors[name]
                projections = self.fields(name, right)
                if len(projections) != info.nargs:
                    return False
                return rules_record_scan.scan(
                    info.nparams, info.nargs, lambda i: lambda j: self.conv(left.args[i], projections[j], depth)
                )
            return (
                isinstance(right, VCon)
                and left.name == right.name
                and left.levels == right.levels
                and self._conv_all(left.args, right.args, depth)
            )
        if isinstance(left, VNeutral):
            return (
                isinstance(right, VNeutral)
                and self._same_head(left.head, right.head, depth)
                and self._conv_all(left.spine, right.spine, depth)
            )
        return False

    def _same_head(self, left, right, depth):
        if isinstance(left, HField) and isinstance(right, HField):
            return left.field == right.field and self.conv(left.subject, right.subject, depth)
        return left == right

    def _conv_all(self, lefts, rights, depth):
        if len(lefts) != len(rights):
            return False
        for index in range(len(lefts)):
            if not self.conv(lefts[index], rights[index], depth):
                return False
        return True

    def _applicable(self, value):
        """Whether applying ``value`` to one more argument is meaningful."""
        if isinstance(value, (VLam, VNeutral)):
            return True
        if isinstance(value, VData):
            return len(value.args) < self.sig.datas[value.name].arity
        if isinstance(value, VCon):
            return len(value.args) < self.sig.constructors[value.name].arity
        return False
