"""The trusted kernel.

The kernel accepts three kinds of declaration and nothing else:

* an inductive family with its constructors, or a group of families whose
  constructors use each other,
* a function given by a case tree, or a group of them that call each other,
* (through the function form with arity zero) a constant.

There is no way to add an axiom.  Every declaration is checked from scratch:

* terms are typed by plain inference; conversion is the machine's;
* a data type must be strictly positive and live in a sort at least as large as
  those of its constructor arguments and indices, so ``Sort 0`` holds no data
  that contains types; it may occur inside a parameter of
  another family only where that family uses the parameter strictly positively
  and no later parameter or index has a type that mentions it;
* a family with one constructor that has fields, no indices and no
  occurrence of itself is a record: a value equals the constructor applied to
  the value's fields, and a case tree that splits on it needs no constructor;
* a case tree must split only on undetermined variables of data type, give
  exactly the branches whose indices can match (coverage), and end in leaves
  of the goal type; a branch is left out only when a program proved right
  agrees that it can never be reached (``unify.py``);
* recursive calls must terminate by the size-change principle: along every
  endless sequence of calls some argument would have to shrink forever.  The
  decision is made by a program that this kernel has checked, together with a
  proof that no endless sequence passes it (``terminate.py``).

A natural number literal stands for its ``suc`` chain and is typed only while
``Nat`` has exactly the constructors ``zero`` and ``suc``.  A function may be
run on machine integers when both arguments are literals, but only after
:meth:`Kernel.accelerate` has found its case tree equal, term for term, to
the definition this module states for that operation.

Pattern matching refines context variables by first-order unification of
indices.  A solved variable keeps its place in the context and gains a
definition; :class:`Machine` reads values modulo those definitions.  The rules
are deletion, solution, injectivity, conflict and cycle, restricted so that
none of them needs uniqueness of identity proofs at an arbitrary type:

* deletion drops an equation ``t = t`` only at a type :meth:`Kernel.is_set`
  recognizes, where that uniqueness is provable;
* injectivity of an indexed constructor needs the same of its index types;
* a solution may not make a variable depend on itself through types;
* a parameter counts for termination only if its declared type is a data type
  or a function into one, not if matching reveals that later.

A declaration may take universe levels as parameters.  It is checked once, with
the parameters unknown, and each use names a level for every one of them.  All
rules above compare levels for every choice of the parameters.  Inside its own
declaration a family or function stands for itself at its own levels only.

Univalence is therefore neither provable nor refutable by matching.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from pcc.proof import rules_record_eligible, rules_record_prefix, terminate, unify
from pcc.proof.machine import Machine
from pcc.proof.prelude import Cons, Just, Nil
from pcc.proof.pretty import show
from pcc.proof.terms import (
    App,
    Closure,
    Const,
    Field,
    HField,
    HVar,
    Lam,
    Leaf,
    Level,
    Meta,
    NatLit,
    Pi,
    Sort,
    Split,
    VCon,
    VData,
    VNeutral,
    VPi,
    VSort,
    Var,
    With,
    contains_meta,
    free_levels,
    level_add,
    level_at_most,
    level_instance,
    level_max,
    make_level,
    map_levels,
    map_tree_levels,
    mentions_const,
    own_levels,
    tree_terms,
    unapply,
    var,
    VNat,
)


OK = "ok"
CLASH = "clash"
STUCK = "stuck"

#: Distinct call paths a termination check may visit before it gives up.
SIZE_CHANGE_LIMIT = 5000
#: Larger numerals inside an index count as computed values.
NUMERAL_LIMIT = 200
UNIFY_STEPS = 10_000


class KernelError(Exception):
    """A declaration was rejected."""


# -- signature ---------------------------------------------------------------

class Instances:
    """A declaration's copies at given levels, made on first use."""

    def at(self, levels):
        """This declaration with ``levels`` for its level parameters."""
        if not levels:
            return self
        copies = self.__dict__.setdefault("copies", {})
        copy = copies.get(levels)
        if copy is None:
            copy = self._copy(lambda level: level_instance(level, levels))
            if self.complete:
                copies[levels] = copy
        return copy


@dataclass
class DataInfo(Instances):
    name: str
    type: object
    nparams: int
    nindices: int
    constructors: tuple = ()
    record: bool = False  # one constructor with fields, no indices and no recursion
    positive: tuple = ()  # for each parameter, whether all its uses are strictly positive
    nlevels: int = 0
    complete: bool = False

    def _copy(self, change):
        return replace(self, type=map_levels(self.type, change))

    @property
    def arity(self):
        return self.nparams + self.nindices


@dataclass
class ConInfo(Instances):
    name: str
    data: str
    type: object
    nparams: int
    nargs: int
    nlevels: int = 0
    fields: tuple = ()  # the names of its arguments after the parameters
    complete = True  # it is recorded only once it is checked

    def _copy(self, change):
        return replace(self, type=map_levels(self.type, change))

    @property
    def arity(self):
        return self.nparams + self.nargs


@dataclass
class FunInfo(Instances):
    name: str
    type: object
    arity: int
    tree: object  # None while the function is being checked
    nlevels: int = 0
    silent: object = None  # see ``Signature.is_silent``; ``None`` until it is asked for

    @property
    def complete(self):
        return self.tree is not None

    def _copy(self, change):
        return replace(
            self, type=map_levels(self.type, change), tree=map_tree_levels(self.tree, change)
        )


class Signature:
    def __init__(self):
        self.datas = {}
        self.constructors = {}
        self.functions = {}
        self.accelerated = {}  # function name -> operation in machine.NATIVE

    def kind(self, name):
        if name in self.datas:
            return "data"
        if name in self.constructors:
            return "constructor"
        if name in self.functions:
            return "function"
        return None

    def info(self, name):
        for declared in (self.datas, self.constructors, self.functions):
            if name in declared:
                return declared[name]
        raise KernelError(f"unknown constant {name}")

    def is_silent(self, name):
        """Whether the results of a function tell nothing but that they exist.

        So it is when its result type has at most one constructor and that has
        no arguments beside the parameters, like an equation. The machine then
        waits with the call until something asks for the result.
        """
        info = self.functions[name]
        if info.silent is None:
            result = info.type
            for _ in range(info.arity):
                result = result.codomain if isinstance(result, Pi) else None
            head, _ = unapply(result)
            data = self.datas.get(head.name) if isinstance(head, Const) else None
            info.silent = (
                data is not None
                and data.complete
                and len(data.constructors) <= 1
                and all(self.constructors[name].nargs == 0 for name in data.constructors)
            )
        return info.silent

    def type_of(self, name, levels=()):
        """The type of ``name`` at ``levels``, one for each level parameter."""
        info = self.info(name)
        if len(levels) != info.nlevels:
            raise KernelError(f"{name} takes {info.nlevels} levels but {len(levels)} are given")
        if not info.complete:
            # Its own type is written with its own parameters.
            if levels != own_levels(info.nlevels):
                raise KernelError(f"{name} must keep its own levels in its declaration")
            return info.type
        return info.at(levels).type


# -- reference arithmetic ----------------------------------------------------

REFERENCE_RESULTS = {
    "add": "Nat",
    "mul": "Nat",
    "monus": "Nat",
    "lt": "Bool",
    "le": "Bool",
    "nat_eq": "Bool",
}


def reference_definition(operation, name, adder=None):
    """The type and case tree that ``machine.NATIVE[operation]`` stands for.

    Each tree recurses on unary naturals, so reading it is the argument that
    the native operation agrees with it: ``add`` and ``mul`` recurse on their
    second argument, ``monus`` is subtraction stopping at zero, and the three
    comparisons peel one ``suc`` from both sides.  ``n`` is level 0 and ``m``
    level 1; each split appends the predecessor it binds.
    """
    nat = Const("Nat")
    result = Const(REFERENCE_RESULTS[operation])
    type_term = Pi("n", nat, Pi("m", nat, result))

    def call(target, left, right):
        return App(App(Const(target), left), right)

    def suc(term):
        return App(Const("suc"), term)

    true, false = Const("true"), Const("false")
    if operation == "add":
        tree = Split(1, (("zero", Leaf(Var(1))), ("suc", Leaf(suc(call(name, Var(2), Var(0)))))))
    elif operation == "mul":
        tree = Split(
            1,
            (
                ("zero", Leaf(NatLit(0))),
                ("suc", Leaf(call(adder, call(name, Var(2), Var(0)), Var(2)))),
            ),
        )
    elif operation == "monus":
        tree = Split(
            1,
            (
                ("zero", Leaf(Var(1))),
                (
                    "suc",
                    Split(0, (("zero", Leaf(NatLit(0))), ("suc", Leaf(call(name, Var(0), Var(1)))))),
                ),
            ),
        )
    elif operation == "lt":
        tree = Split(
            1,
            (
                ("zero", Leaf(false)),
                ("suc", Split(0, (("zero", Leaf(true)), ("suc", Leaf(call(name, Var(0), Var(1))))))),
            ),
        )
    elif operation == "le":
        tree = Split(
            0,
            (
                ("zero", Leaf(true)),
                ("suc", Split(1, (("zero", Leaf(false)), ("suc", Leaf(call(name, Var(1), Var(0))))))),
            ),
        )
    else:  # nat_eq
        tree = Split(
            0,
            (
                ("zero", Split(1, (("zero", Leaf(true)), ("suc", Leaf(false))))),
                (
                    "suc",
                    Split(1, (("zero", Leaf(false)), ("suc", Leaf(call(name, Var(1), Var(0)))))),
                ),
            ),
        )
    return type_term, tree


# -- arguments that a type ignores -------------------------------------------

#: Stands for an argument that nothing looks at.
UNUSED = VSort(0)


def uses_last(term):
    """Whether ``term`` mentions the variable that was bound last."""
    stack = [(term, 0)]
    while stack:
        node, index = stack.pop()
        if isinstance(node, Var):
            if node.index == index:
                return True
        elif isinstance(node, App):
            stack.append((node.fn, index))
            stack.append((node.arg, index))
        elif isinstance(node, Lam):
            stack.append((node.domain, index))
            stack.append((node.body, index + 1))
        elif isinstance(node, Pi):
            stack.append((node.domain, index))
            stack.append((node.codomain, index + 1))
    return False


# -- reading declarations ----------------------------------------------------

def _exact(value, kind, what):
    if type(value) is not kind:
        raise KernelError(f"malformed {what}: {value!r}")
    return value


def _listed(items):
    """``items`` as a list of the checked fragment."""
    result = Nil()
    for item in reversed(items):
        result = Cons(item, result)
    return result


def _shrinking_positions(calls):
    """For each function, the parameters that can shrink on the way round.

    A parameter is worth following only if calls can lead from it back to it
    and make it smaller on the way.  The answer maps a function to
    ``{position: number of its circle}``.
    """
    following = {}
    for caller, callee, rows in calls:
        for i, row in enumerate(rows):
            for j, relation in enumerate(row):
                if relation:
                    after = following.setdefault((caller, i), {})
                    after[(callee, j)] = max(relation, after.get((callee, j), 0))
    circles = {}
    order, lowest, stack, waiting = {}, {}, [], []
    for start in following:
        if start in order:
            continue
        waiting.append((start, iter(following[start])))
        order[start] = lowest[start] = len(order)
        stack.append(start)
        while waiting:
            node, targets = waiting[-1]
            target = next(targets, None)
            if target is not None:
                if target not in order:
                    order[target] = lowest[target] = len(order)
                    stack.append(target)
                    waiting.append((target, iter(following.get(target, ()))))
                elif target not in circles:
                    lowest[node] = min(lowest[node], order[target])
                continue
            waiting.pop()
            if waiting:
                parent = waiting[-1][0]
                lowest[parent] = min(lowest[parent], lowest[node])
            if lowest[node] == order[node]:
                while True:
                    member = stack.pop()
                    circles[member] = order[node]
                    if member == node:
                        break
    shrinking = {
        circles[node]
        for node, after in following.items()
        for target, relation in after.items()
        if relation == 2 and circles[node] == circles[target]
    }
    useful = {}
    for name, position in sorted(circles):
        if circles[name, position] in shrinking:
            useful.setdefault(name, {})[position] = circles[name, position]
    return useful


def read_level(level, nlevels):
    """A copy of ``level`` in its only spelling, with ``nlevels`` parameters."""
    if type(level) is not Level:
        return _exact(level, int, "universe level")
    if type(level.parts) is not tuple:
        raise KernelError(f"malformed universe level: {level!r}")
    parts = []
    for part in level.parts:
        if type(part) is not tuple or len(part) != 2:
            raise KernelError(f"malformed universe level: {level!r}")
        position, offset = (_exact(item, int, "universe level") for item in part)
        if not 0 <= position < nlevels or offset < 0:
            raise KernelError(f"malformed universe level: {level!r}")
        parts.append((position, offset))
    constant = _exact(level.constant, int, "universe level")
    if constant < 0:
        raise KernelError("negative universe level")
    return make_level(constant, parts)


def read_term(term, nlevels=0):
    """A copy of ``term`` made only of this module's own node classes.

    A caller's object may change after it was checked, answer differently the
    second time, or hold a level such as infinity.  The kernel therefore
    checks and keeps its own copy.
    """
    kind = type(term)
    if kind is Var:
        return Var(_exact(term.index, int, "variable"))
    if kind is Const:
        levels = _exact(term.levels, tuple, "level arguments")
        levels = tuple(read_level(level, nlevels) for level in levels)
        if any(isinstance(level, int) and level < 0 for level in levels):
            raise KernelError("negative universe level")
        return Const(_exact(term.name, str, "name"), levels)
    if kind is App:
        return App(read_term(term.fn, nlevels), read_term(term.arg, nlevels))
    if kind is Lam:
        return Lam(
            _exact(term.name, str, "name"),
            read_term(term.domain, nlevels),
            read_term(term.body, nlevels),
        )
    if kind is Pi:
        return Pi(
            _exact(term.name, str, "name"),
            read_term(term.domain, nlevels),
            read_term(term.codomain, nlevels),
        )
    if kind is Sort:
        return Sort(read_level(term.level, nlevels))
    if kind is Field:
        return Field(
            _exact(term.constructor, str, "name"),
            _exact(term.index, int, "field"),
            _exact(term.name, str, "name"),
        )
    if kind is NatLit:
        return NatLit(_exact(term.value, int, "natural literal"))
    if kind is Meta:
        return term  # reported with its context by the declaration
    raise KernelError(f"not a core term: {term!r}")


def read_tree(tree, nlevels=0):
    """A copy of a case tree, for the reason :func:`read_term` gives."""
    kind = type(tree)
    if kind is Leaf:
        return Leaf(read_term(tree.body, nlevels))
    if kind is Split:
        branches = tuple(
            (_exact(name, str, "name"), read_tree(subtree, nlevels)) for name, subtree in tree.branches
        )
        return Split(_exact(tree.level, int, "variable"), branches)
    if kind is With:
        rebinds = tuple(
            (_exact(level, int, "variable"), read_term(term, nlevels)) for level, term in tree.rebinds
        )
        return With(
            read_term(tree.scrutinee, nlevels),
            read_term(tree.motive, nlevels),
            read_tree(tree.body, nlevels),
            rebinds,
        )
    raise KernelError(f"not a case tree: {tree!r}")


# -- contexts ----------------------------------------------------------------

class Context:
    """Typed variables by level, with the definitions matching has given them."""

    __slots__ = ("names", "types", "defs", "_env")

    def __init__(self, names=(), types=(), defs=None):
        self.names = names
        self.types = types
        self.defs = defs if defs is not None else {}
        self._env = None

    @property
    def size(self):
        return len(self.types)

    def env(self):
        if self._env is None:
            self._env = tuple(var(level) for level in range(len(self.types)))
        return self._env

    def extend(self, name, type_value):
        return Context(self.names + (name,), self.types + (type_value,), self.defs)

    def define(self, level, value):
        defs = dict(self.defs)
        defs[level] = value
        return Context(self.names, self.types, defs)


# -- the kernel --------------------------------------------------------------

class Kernel:
    def __init__(self):
        self.sig = Signature()
        self._pending = None  # (kind, names) of the declaration being built
        self._helpers = []  # functions declared for it that are complete
        #: The names of each accepted declaration, in order, for a certificate.
        self.accepted = []

    @property
    def idle(self):
        return self._pending is None

    @property
    def declaring(self):
        """The names that are being declared."""
        return self._pending[1] if self._pending else ()

    def _require_idle(self):
        if self._pending is not None:
            raise KernelError(f"{self._pending[1][0]} is still being declared")

    def abort(self):
        """Drop the declaration that is being built, if any."""
        if self._pending is None:
            return
        kind, names = self._pending
        for name in names:
            if kind == "function":
                del self.sig.functions[name]
            else:
                del self.sig.datas[name]
        for name in self._helpers:
            del self.sig.functions[name]
        self._helpers = []
        self._pending = None

    def machine(self, ctx):
        return Machine(self.sig, ctx.defs)

    def show_value(self, ctx, value):
        return show(self.machine(ctx).quote(value, ctx.size), ctx.names)

    # -- typing --------------------------------------------------------------

    def infer(self, ctx, term):
        machine = self.machine(ctx)
        if isinstance(term, Var):
            if not 0 <= term.index < ctx.size:
                raise KernelError("variable out of scope")
            return ctx.types[ctx.size - 1 - term.index]
        if isinstance(term, Sort):
            if isinstance(term.level, int) and term.level < 0:
                raise KernelError("negative universe level")
            return VSort(level_add(term.level, 1))
        if isinstance(term, Const):
            return machine.evaluate(self.sig.type_of(term.name, term.levels), ())
        if isinstance(term, NatLit):
            if not isinstance(term.value, int) or isinstance(term.value, bool) or term.value < 0:
                raise KernelError(f"malformed natural literal {term.value!r}")
            self._require_naturals()
            return VData("Nat", ())
        if isinstance(term, App) and isinstance(term.fn, Field):
            return self._field_type(ctx, term.fn, term.arg)
        if isinstance(term, App):
            fn_type = machine.force_type(self.infer(ctx, term.fn))
            if not isinstance(fn_type, VPi):
                raise KernelError(
                    f"{show(term.fn, ctx.names)} is applied but has type "
                    f"{self.show_value(ctx, fn_type)}"
                )
            self.check(ctx, term.arg, fn_type.domain)
            if isinstance(term.arg, App) and not uses_last(fn_type.closure.body):
                # Only the type matters here, and running an argument that no
                # type depends on, a proof most of the time, can take very long.
                return machine.apply_closure(fn_type.closure, UNUSED)
            return machine.apply_closure(fn_type.closure, machine.evaluate(term.arg, ctx.env()))
        if isinstance(term, Lam):
            self.sort_of(ctx, term.domain)
            domain = machine.evaluate(term.domain, ctx.env())
            inner = ctx.extend(term.name, domain)
            body_type = self.infer(inner, term.body)
            codomain = self.machine(inner).quote(body_type, inner.size)
            return VPi(term.name, domain, Closure(ctx.env(), codomain))
        if isinstance(term, Pi):
            domain_level = self.sort_of(ctx, term.domain)
            domain = machine.evaluate(term.domain, ctx.env())
            codomain_level = self.sort_of(ctx.extend(term.name, domain), term.codomain)
            return VSort(level_max(domain_level, codomain_level))
        raise KernelError(f"not a core term: {term!r}")

    def _field_type(self, ctx, field, subject):
        """The type of one field of ``subject``, over the fields before it."""
        machine = self.machine(ctx)
        con = self.sig.constructors.get(field.constructor)
        if con is None or not self.sig.datas[con.data].record or not 0 <= field.index < con.nargs:
            raise KernelError(f"{field.constructor} has no field {field.index} of a record")
        kind = machine.force_type(self.infer(ctx, subject))
        if not (isinstance(kind, VData) and kind.name == con.data):
            raise KernelError(
                f"{show(subject, ctx.names)} is read as a {con.data} but has type "
                f"{self.show_value(ctx, kind)}"
            )
        value = machine.evaluate(subject, ctx.env())
        telescope = machine.evaluate(con.at(kind.levels).type, ())

        def earlier(index):
            return machine.field(Field(field.constructor, index, con.fields[index]), value)

        return rules_record_prefix.projection(
            lambda rest: lambda arg: machine.apply_closure(machine.force(rest).closure, arg),
            lambda rest: machine.force(rest).domain,
            telescope, con.nparams, kind.args.__getitem__, field.index, earlier,
        )

    def _require_naturals(self):
        """Literals denote ``suc`` chains only for exactly this ``Nat``."""
        nat = self.sig.datas.get("Nat")
        zero = self.sig.constructors.get("zero")
        suc = self.sig.constructors.get("suc")
        if not (
            nat is not None
            and nat.type == Sort(0)
            and nat.nparams == 0
            and nat.nindices == 0
            and nat.constructors == ("zero", "suc")
            and zero is not None
            and zero.type == Const("Nat")
            and suc is not None
            and isinstance(suc.type, Pi)
            and suc.type.domain == Const("Nat")
            and suc.type.codomain == Const("Nat")
        ):
            raise KernelError("natural literals need Nat with constructors zero and suc")

    def check(self, ctx, term, expected):
        actual = self.infer(ctx, term)
        if not self.machine(ctx).within(actual, expected, ctx.size):
            raise KernelError(
                f"{show(term, ctx.names)} has type {self.show_value(ctx, actual)} "
                f"but {self.show_value(ctx, expected)} is required"
            )

    def sort_of(self, ctx, term):
        """The universe level of a type."""
        sort = self.machine(ctx).force_type(self.infer(ctx, term))
        if not isinstance(sort, VSort):
            raise KernelError(f"{show(term, ctx.names)} is not a type")
        return sort.level

    def sort_of_value(self, ctx, value):
        return self.sort_of(ctx, self.machine(ctx).quote(value, ctx.size))

    def type_of_value(self, ctx, value):
        """The type of a value known to be well typed in ``ctx``."""
        return self.infer(ctx, self.machine(ctx).quote(value, ctx.size))

    # -- declarations: common ------------------------------------------------

    def _fresh_name(self, name):
        if self.sig.kind(name) is not None:
            raise KernelError(f"{name} is already declared")

    def _closed_type(self, name, term):
        if contains_meta(term):
            raise KernelError(f"{name}: unsolved metavariable in a declaration")
        if free_levels(term, 0) or self._escapes(term, 0):
            raise KernelError(f"{name}: declaration is not closed")
        self.sort_of(Context(), term)

    @staticmethod
    def _escapes(term, depth):
        """Whether ``term`` at ``depth`` has an index pointing outside it."""
        stack = [(term, depth)]
        while stack:
            node, here = stack.pop()
            if isinstance(node, Var):
                if node.index < 0 or node.index >= here:
                    return True
            elif isinstance(node, App):
                stack.append((node.fn, here))
                stack.append((node.arg, here))
            elif isinstance(node, Lam):
                stack.append((node.domain, here))
                stack.append((node.body, here + 1))
            elif isinstance(node, Pi):
                stack.append((node.domain, here))
                stack.append((node.codomain, here + 1))
        return False

    # -- declarations: data --------------------------------------------------

    def add_data(self, name, nparams, type_term, constructors, nlevels=0):
        """Declare one inductive family; see :meth:`add_families`."""
        self.add_families([(name, type_term, constructors)], nparams, nlevels)

    def add_families(self, families, nparams, nlevels=0):
        """Declare inductive families whose constructors may use all of them.

        Each is ``(name, type, constructors)`` with a type ``Pi params. Pi
        indices. Sort n``.  Each constructor is ``(name, type)`` with type
        ``Pi params. Pi args. D params indices``.  The group shares the
        parameters, which each occurrence of a member repeats, and ``nlevels``
        level parameters.  No type of a member may mention a member.
        """
        self._require_idle()
        _exact(nparams, int, "parameter count")
        _exact(nlevels, int, "level count")
        families = tuple(
            (
                name,
                read_term(type_term, nlevels),
                tuple((cname, read_term(ctype, nlevels)) for cname, ctype in constructors),
            )
            for name, type_term, constructors in families
        )
        names = [name for name, _, _ in families]
        if not names or nparams < 0:
            raise KernelError("a group needs a family and no negative parameter count")
        seen = set()
        for name, _, constructors in families:
            for each in (name, *(cname for cname, _ in constructors)):
                if each in seen:
                    raise KernelError(f"{name}: duplicate name {each}")
                self._fresh_name(each)
                seen.add(each)
        infos = []
        contexts = []
        for name, type_term, _ in families:
            info, ctx = self._family_header(name, nparams, type_term, nlevels)
            infos.append(info)
            contexts.append(ctx)
        machine = self.machine(Context())
        for info, ctx in zip(infos, contexts):
            for position in range(nparams):
                if not machine.conv(ctx.types[position], contexts[0].types[position], position):
                    raise KernelError(
                        f"{info.name}: parameter {position} differs from that of {names[0]}"
                    )
        group = tuple(names)
        added = []
        try:
            for info in infos:
                self.sig.datas[info.name] = info
            for info, (_, _, constructors) in zip(infos, families):
                for cname, ctype in constructors:
                    con = self._check_constructor(info, group, cname, ctype)
                    self.sig.constructors[cname] = con
                    added.append(cname)
                info.constructors = tuple(cname for cname, _ in constructors)
            # An occurrence of a member uses a parameter the way the whole
            # group does, so a parameter is positive in all of them or in none.
            positive = tuple(
                not any(
                    self._mentions(ctx, kind, position)
                    for ctx in contexts
                    for kind in ctx.types[position + 1 :]
                )
                and all(
                    self._parameter_is_positive(info, group, cname, position)
                    for info in infos
                    for cname in info.constructors
                )
                for position in range(nparams)
            )
            for info in infos:
                info.positive = positive
                info.record = self._is_record(info, len(infos))
                info.complete = True
        except BaseException:
            # Also on an interrupt: a family without its constructors would
            # look empty.
            for cname in added:
                self.sig.constructors.pop(cname, None)
            for name in names:
                self.sig.datas.pop(name, None)
            raise
        self.accepted.append(group)

    def _is_record(self, data, group_size):
        """Whether a value of ``data`` is determined by its fields.

        A family that contains itself is not one: a function that recurses
        through its fields would unfold for ever on a variable.  Neither is one
        without fields, whose values would all be equal without any of them
        showing it.
        """
        if not rules_record_eligible.header(group_size, data.nindices, len(data.constructors)):
            return False
        con = self.sig.constructors[data.constructors[0]]
        machine = self.machine(Context())
        ctx = Context()
        telescope = machine.force(machine.evaluate(con.type, ()))
        occurrences = []
        while isinstance(telescope, VPi):
            occurrences.append(self._mentions(ctx, telescope.domain, data.name))
            ctx = ctx.extend(telescope.name, telescope.domain)
            telescope = machine.force(machine.apply_closure(telescope.closure, var(ctx.size - 1)))
        # The result names the family by construction. Only domains count.
        if len(occurrences) != con.arity:
            raise KernelError(f"{con.name}: inconsistent constructor telescope")
        return rules_record_eligible.eligible(
            group_size, data.nindices, len(data.constructors), data.nparams, con.nargs, occurrences.__getitem__
        )

    def _family_header(self, name, nparams, type_term, nlevels, provisional=False):
        """Check a family's type; returns its record and its binders' context.

        The universe of a ``provisional`` family may still be too small.
        """
        self._closed_type(name, type_term)
        machine = self.machine(Context())
        ctx = Context()
        telescope = machine.force(machine.evaluate(type_term, ()))
        level = self._family_level(name, type_term)
        count = 0
        while isinstance(telescope, VPi):
            if not provisional and count >= nparams and not level_at_most(
                self.sort_of_value(ctx, telescope.domain), level
            ):
                raise KernelError(f"{name}: index {telescope.name} has a large type")
            ctx = ctx.extend(telescope.name, telescope.domain)
            telescope = machine.force(machine.apply_closure(telescope.closure, var(count)))
            count += 1
        if count < nparams:
            raise KernelError(f"{name}: fewer binders than declared parameters")
        return DataInfo(name, type_term, nparams, count - nparams, nlevels=nlevels), ctx

    def _family_level(self, name, type_term):
        """The ``n`` in a family's type ``Pi ... . Sort n``."""
        machine = self.machine(Context())
        telescope = machine.force(machine.evaluate(type_term, ()))
        count = 0
        while isinstance(telescope, VPi):
            telescope = machine.force(machine.apply_closure(telescope.closure, var(count)))
            count += 1
        if not isinstance(telescope, VSort):
            raise KernelError(f"{name}: a data type must end in a universe")
        return telescope.level

    def _parameter_is_positive(self, data, group, cname, position):
        """Whether a constructor uses parameter ``position`` strictly positively."""
        machine = self.machine(Context())
        ctx = Context()
        telescope = machine.force(machine.evaluate(self.sig.constructors[cname].type, ()))
        while isinstance(telescope, VPi):
            if ctx.size >= data.nparams and not self._strictly_positive(
                ctx, telescope.domain, position, data, group
            ):
                return False
            ctx = ctx.extend(telescope.name, telescope.domain)
            telescope = machine.force(machine.apply_closure(telescope.closure, var(ctx.size - 1)))
        return not any(
            self._mentions(ctx, index, position) for index in telescope.args[data.nparams :]
        )

    def _check_constructor(self, data, group, cname, ctype):
        self._closed_type(cname, ctype)
        machine = self.machine(Context())
        ctx = Context()
        mine = machine.force(machine.evaluate(ctype, ()))
        theirs = machine.force(machine.evaluate(data.type, ()))
        for position in range(data.nparams):
            if not isinstance(mine, VPi):
                raise KernelError(f"{cname}: missing data parameter {position}")
            if not machine.conv(mine.domain, theirs.domain, ctx.size):
                raise KernelError(f"{cname}: parameter {position} differs from the data type's")
            ctx = ctx.extend(mine.name, mine.domain)
            mine = machine.force(machine.apply_closure(mine.closure, var(position)))
            theirs = machine.force(machine.apply_closure(theirs.closure, var(position)))
        family_level = self._family_level(data.name, data.type)
        nargs = 0
        while isinstance(mine, VPi):
            if not level_at_most(self.sort_of_value(ctx, mine.domain), family_level):
                raise KernelError(f"{cname}: argument {mine.name} has a large type")
            self._check_positive(ctx, data, group, cname, mine.domain)
            ctx = ctx.extend(mine.name, mine.domain)
            mine = machine.force(machine.apply_closure(mine.closure, var(ctx.size - 1)))
            nargs += 1
        if not (
            isinstance(mine, VData)
            and mine.name == data.name
            and len(mine.args) == data.arity
        ):
            raise KernelError(f"{cname}: a constructor must build a value of {data.name}")
        for position in range(data.nparams):
            if not machine.conv(mine.args[position], var(position), ctx.size):
                raise KernelError(f"{cname}: result does not use the data parameters")
        for index in mine.args[data.nparams :]:
            for member in group:
                if mentions_const(machine.quote(index, ctx.size), member):
                    raise KernelError(f"{cname}: {member} occurs in its own index")
        return ConInfo(
            cname, data.name, ctype, data.nparams, nargs, data.nlevels, ctx.names[data.nparams :]
        )

    def _check_positive(self, ctx, data, group, cname, argument_type):
        """Strict positivity of the ``group`` in one constructor argument type."""
        machine = self.machine(ctx)
        current = machine.force(argument_type)
        while isinstance(current, VPi):
            for member in group:
                if self._mentions(ctx, current.domain, member):
                    raise KernelError(f"{cname}: {member} occurs negatively")
            ctx = ctx.extend(current.name, current.domain)
            current = machine.force(machine.apply_closure(current.closure, var(ctx.size - 1)))
        if isinstance(current, VData) and current.name in group:
            if len(current.args) != self.sig.datas[current.name].arity:
                raise KernelError(f"{cname}: {current.name} is not fully applied")
            for position in range(data.nparams):
                if not machine.conv(current.args[position], var(position), ctx.size):
                    raise KernelError(f"{cname}: recursive occurrence changes a parameter")
            for index in current.args[data.nparams :]:
                for member in group:
                    if self._mentions(ctx, index, member):
                        raise KernelError(f"{cname}: {member} occurs in its own index")
            return
        for member in group:
            if not self._strictly_positive(ctx, current, member, data, group):
                raise KernelError(f"{cname}: {member} does not occur strictly positively")

    def _mentions(self, ctx, value, target):
        """Whether ``target``, a data type's name or a level, occurs in ``value``."""
        term = self.machine(ctx).quote(value, ctx.size)
        if isinstance(target, str):
            return mentions_const(term, target)
        return target in free_levels(term, ctx.size)

    def _strictly_positive(self, ctx, value, target, data, group):
        """Whether ``target`` occurs only strictly positively in the type ``value``.

        ``target`` is the name of a family of the ``group`` being declared or
        the level of a parameter of ``data``, one of them.  A member keeps the
        group's parameters, so an occurrence of it uses every parameter the
        way the whole declaration does, which is what is being established.
        """
        if not self._mentions(ctx, value, target):
            return True
        machine = self.machine(ctx)
        value = machine.force(value)
        if isinstance(value, VPi):
            if self._mentions(ctx, value.domain, target):
                return False
            inner = ctx.extend(value.name, value.domain)
            codomain = machine.apply_closure(value.closure, var(ctx.size))
            return self._strictly_positive(inner, codomain, target, data, group)
        if isinstance(value, VNeutral):
            return (
                isinstance(value.head, HVar)
                and value.head.level == target
                and not any(self._mentions(ctx, arg, target) for arg in value.spine)
            )
        if not isinstance(value, VData):
            return False
        family = self.sig.datas[value.name]
        if len(value.args) != family.arity:
            return False
        if any(self._mentions(ctx, index, target) for index in value.args[family.nparams :]):
            return False
        if value.name in group:
            return all(
                machine.conv(value.args[position], var(position), ctx.size)
                for position in range(data.nparams)
            )
        telescope = machine.force(machine.evaluate(family.at(value.levels).type, ()))
        for position in range(family.nparams):
            argument = value.args[position]
            if self._mentions(ctx, argument, target) and not (
                family.positive[position]
                and self._positive_argument(ctx, argument, telescope.domain, target, data, group)
            ):
                return False
            telescope = machine.force(machine.apply_closure(telescope.closure, argument))
        return True

    def _positive_argument(self, ctx, argument, kind, target, data, group):
        """Strict positivity of a type, or of a function that returns types."""
        machine = self.machine(ctx)
        kind = machine.force(kind)
        while isinstance(kind, VPi):
            if self._mentions(ctx, kind.domain, target):
                return False
            fresh = var(ctx.size)
            ctx = ctx.extend(kind.name, kind.domain)
            argument = machine.apply(machine.force(argument), fresh)
            kind = machine.force(machine.apply_closure(kind.closure, fresh))
        return isinstance(kind, VSort) and self._strictly_positive(
            ctx, argument, target, data, group
        )

    # -- declarations: functions ---------------------------------------------

    def add_function(self, name, type_term, arity, tree, nlevels=0):
        """Declare a function by a case tree over its first ``arity`` arguments."""
        self.begin_function(name, type_term, arity, nlevels)
        self.finish_function(name, tree)

    def begin_function(self, name, type_term, arity, nlevels=0):
        """Announce one function; see :meth:`begin_functions`."""
        self.begin_functions([(name, type_term, arity)], nlevels)

    def finish_function(self, name, tree):
        self.finish_functions([(name, tree)])

    def begin_functions(self, headers, nlevels=0):
        """Announce functions so that their bodies can refer to all of them.

        Each header is ``(name, type, arity)``; the whole group shares
        ``nlevels`` level parameters.  No type may mention a
        function of the group.  Until :meth:`finish_functions` accepts every
        body none of them computes, and nothing else can be declared.
        """
        self._require_idle()
        _exact(nlevels, int, "level count")
        headers = tuple(
            (name, read_term(type_term, nlevels), _exact(arity, int, "arity"))
            for name, type_term, arity in headers
        )
        names = tuple(name for name, _, _ in headers)
        if not names or len(set(names)) != len(names):
            raise KernelError("a group needs distinct functions")
        for name, type_term, arity in headers:
            self._fresh_name(name)
            self._closed_type(name, type_term)
            if arity < 0:
                raise KernelError(f"{name}: negative arity")
        for name, type_term, arity in headers:
            self.sig.functions[name] = FunInfo(name, type_term, arity, None, nlevels)
        self._pending = ("function", names)

    def announce_more(self, name, type_term, arity):
        """Add one function to the group that is being declared."""
        if self._pending is None or self._pending[0] != "function":
            raise KernelError(f"{name}: no functions are being declared")
        names = self._pending[1]
        nlevels = self.sig.functions[names[0]].nlevels
        type_term = read_term(type_term, nlevels)
        _exact(arity, int, "arity")
        self._fresh_name(name)
        if any(mentions_const(type_term, other) for other in names):
            raise KernelError(f"{name}: a type mentions a function that is still being declared")
        self._closed_type(name, type_term)
        if arity < 0:
            raise KernelError(f"{name}: negative arity")
        self.sig.functions[name] = FunInfo(name, type_term, arity, None, nlevels)
        self._pending = ("function", names + (name,))

    def add_helper(self, name, type_term, arity, tree):
        """Declare a function while others are being declared, or answer false.

        That is possible only if it does not use them. It computes at once,
        and :meth:`abort` drops it with the others.
        """
        if self._pending is None or self._pending[0] != "function":
            raise KernelError(f"{name}: no functions are being declared")
        names = self._pending[1]
        nlevels = self.sig.functions[names[0]].nlevels
        type_term = read_term(type_term, nlevels)
        tree = read_tree(tree, nlevels)
        _exact(arity, int, "arity")
        self._fresh_name(name)
        terms = [type_term, *tree_terms(tree)]
        if any(mentions_const(term, other) for term in terms for other in names):
            return False
        self._closed_type(name, type_term)
        if arity < 0:
            raise KernelError(f"{name}: negative arity")
        # The name is not declared yet, so the body cannot refer to itself.
        info = FunInfo(name, type_term, arity, None, nlevels)
        self._check_body(info, tree)
        info.tree = tree
        self.sig.functions[name] = info
        self._helpers.append(name)
        return True

    def finish_functions(self, bodies):
        """Check a case tree for each announced function, in the same order."""
        bodies = tuple(bodies)
        names = tuple(name for name, _ in bodies)
        if self._pending != ("function", names):
            raise KernelError(f"{', '.join(names)} was not announced")
        try:
            bodies = tuple(
                (name, read_tree(tree, self.sig.functions[name].nlevels)) for name, tree in bodies
            )
            calls = []
            for name, tree in bodies:
                sites = self._check_body(self.sig.functions[name], tree)
                for ctx, term, params in sites:
                    self._collect_calls(name, names, ctx, term, ctx.env(), ctx.size, params, calls)
            self._check_termination(calls)
        except BaseException:
            self.abort()
            raise
        for name, tree in bodies:
            self.sig.functions[name].tree = tree
        self.accepted.extend((name,) for name in self._helpers)
        self._helpers = []
        self._pending = None
        self.accepted.append(names)

    def _check_body(self, info, tree):
        """Check one body; returns the places where it may contain calls."""
        name = info.name
        for term in tree_terms(tree):
            if contains_meta(term):
                raise KernelError(f"{name}: unsolved metavariable in the body")
        machine = self.machine(Context())
        ctx = Context()
        goal = machine.force(machine.evaluate(info.type, ()))
        for _ in range(info.arity):
            if not isinstance(goal, VPi):
                raise KernelError(f"{name}: more arguments than its type has")
            ctx = ctx.extend(goal.name, goal.domain)
            goal = machine.force(machine.apply_closure(goal.closure, var(ctx.size - 1)))
        sites = []
        self._check_tree(name, ctx, tree, goal, sites, ctx.env())
        return sites

    # -- accelerated arithmetic ----------------------------------------------

    def accelerate(self, operation, name, adder=None):
        """Run ``name`` on machine integers when both arguments are literals.

        Allowed only when ``name`` is declared with exactly the type and case
        tree :func:`reference_definition` gives for ``operation``; ``mul``
        also needs the accelerated ``add`` it calls, named by ``adder``.
        Returns whether the function was accelerated.
        """
        self._require_idle()
        self._require_naturals()
        if operation not in REFERENCE_RESULTS:
            raise KernelError(f"no native definition for {operation}")
        info = self.sig.functions.get(name)
        if info is None or info.tree is None:
            return False
        if operation == "mul" and self.sig.accelerated.get(adder) != "add":
            return False
        expected_type, expected_tree = reference_definition(operation, name, adder)
        if info.arity != 2 or info.type != expected_type or info.tree != expected_tree:
            return False
        self.sig.accelerated[name] = operation
        return True

    def open_data(self, headers, nlevels=0):
        """Make families' names and types visible while constructors are read.

        ``headers`` holds ``(name, type)`` for each.  The families have no
        constructors yet and nothing else can be declared.  Call :meth:`abort`
        and then :meth:`add_families` with the real declaration.
        """
        self._require_idle()
        headers = tuple((name, read_term(type_term, nlevels)) for name, type_term in headers)
        infos = []
        for name, type_term in headers:
            self._fresh_name(name)
            infos.append(self._family_header(name, 0, type_term, nlevels, True)[0])
        for info in infos:
            self.sig.datas[info.name] = info
        self._pending = ("data", tuple(info.name for info in infos))

    def _check_tree(self, name, ctx, tree, goal, sites, params):
        """Check a case tree against ``goal``.

        ``params`` gives the function's parameters as values over the current
        context.  Termination compares recursive calls against them.
        """
        if isinstance(tree, Leaf):
            if self._escapes(tree.body, ctx.size):
                raise KernelError(f"{name}: body refers outside its context")
            actual = self.infer(ctx, tree.body)
            if not self.machine(ctx).within(actual, goal, ctx.size):
                raise KernelError(
                    f"{name}: {show(tree.body, ctx.names)} has type "
                    f"{self.show_value(ctx, actual)} but {self.show_value(ctx, goal)} "
                    f"is required"
                )
            sites.append((ctx, tree.body, params))
            return
        if isinstance(tree, Split):
            if not 0 <= tree.level < ctx.size:
                raise KernelError(f"{name}: split on an unknown variable")
            scrutinee_type = self.machine(ctx).force_type(ctx.types[tree.level])
            if not isinstance(scrutinee_type, VData):
                raise KernelError(
                    f"{name}: cannot split on {ctx.names[tree.level]} of type "
                    f"{self.show_value(ctx, scrutinee_type)}"
                )
            data = self.sig.datas[scrutinee_type.name]
            given = [cname for cname, _ in tree.branches]
            if len(set(given)) != len(given):
                raise KernelError(f"{name}: duplicate branch")
            for cname in given:
                if cname not in data.constructors:
                    raise KernelError(f"{name}: {cname} is not a constructor of {data.name}")
            for cname in data.constructors:
                status, refined, _ = self.split_branch(ctx, tree.level, cname)
                subtree = tree.branch(cname)
                if status == STUCK:
                    raise KernelError(
                        f"{name}: cannot decide whether {ctx.names[tree.level]} "
                        f"can be {cname}"
                    )
                if status == CLASH:
                    if subtree is not None:
                        raise KernelError(f"{name}: case {cname} is impossible here")
                    continue
                if subtree is None:
                    raise KernelError(
                        f"{name}: missing case {cname} for {ctx.names[tree.level]}"
                    )
                self._check_tree(name, refined, subtree, goal, sites, params)
            return
        if isinstance(tree, With):
            if self._escapes(tree.scrutinee, ctx.size):
                raise KernelError(f"{name}: scrutinee refers outside its context")
            scrutinee_type = self.infer(ctx, tree.scrutinee)
            sites.append((ctx, tree.scrutinee, params))
            machine = self.machine(ctx)
            scrutinee = machine.evaluate(tree.scrutinee, ctx.env())
            inner = ctx.extend("_with", scrutinee_type)
            # ``instance`` reads a term over the new variables back in the old
            # context: the scrutinee for ``w`` and each original for its copy.
            instance = ctx.env() + (scrutinee,)
            renaming = {}
            for level, type_term in tree.rebinds:
                if not 0 <= level < ctx.size or level in renaming:
                    raise KernelError(f"{name}: malformed generalization")
                if self._flexible(ctx, machine.force(var(level))) is None:
                    raise KernelError(
                        f"{name}: {ctx.names[level]} is determined and cannot be generalized"
                    )
                if self._escapes(type_term, inner.size):
                    raise KernelError(f"{name}: generalized type refers outside its context")
                self.sort_of(inner, type_term)
                sites.append((inner, type_term, params))
                if not machine.conv(
                    machine.evaluate(type_term, instance), ctx.types[level], ctx.size
                ):
                    raise KernelError(
                        f"{name}: the generalized type of {ctx.names[level]} "
                        f"is not its type"
                    )
                renaming[level] = inner.size
                inner = inner.extend(
                    ctx.names[level], self.machine(inner).evaluate(type_term, inner.env())
                )
                instance = instance + (var(level),)
            if self._escapes(tree.motive, inner.size):
                raise KernelError(f"{name}: motive refers outside its context")
            self.sort_of(inner, tree.motive)
            sites.append((inner, tree.motive, params))
            given = machine.evaluate(tree.motive, instance)
            if not machine.conv(given, goal, ctx.size):
                raise KernelError(
                    f"{name}: abstracted goal {self.show_value(ctx, given)} "
                    f"is not the goal {self.show_value(ctx, goal)}"
                )
            new_goal = self.machine(inner).evaluate(tree.motive, inner.env())
            new_params = tuple(self.rename(inner, value, renaming) for value in params)
            self._check_tree(name, inner, tree.body, new_goal, sites, new_params)
            return
        raise KernelError(f"{name}: malformed case tree")

    def rename(self, ctx, value, renaming):
        """``value`` with each level in ``renaming`` replaced by its image.

        Used when a copy stands for its original from here on: the copy holds
        the same thing at run time, so the renamed value denotes the same.
        """
        if not renaming:
            return value
        machine = self.machine(ctx)
        return machine.evaluate(machine.quote_renamed(value, ctx.size, renaming), ctx.env())

    # -- splitting and index unification -------------------------------------

    def split_branch(self, ctx, level, cname):
        """Refine ``ctx`` for the case that variable ``level`` is a ``cname``.

        Appends the constructor's arguments as new variables and unifies its
        result indices with the indices of the variable's type.  Returns
        ``(status, refined context, new levels)``; the refined context is
        meaningful only when the status is ``OK``.
        """
        machine = self.machine(ctx)
        scrutinee = machine.force(var(level))
        if not (
            isinstance(scrutinee, VNeutral)
            and isinstance(scrutinee.head, HVar)
            and scrutinee.head.level == level
            and not scrutinee.spine
        ):
            raise KernelError(f"{ctx.names[level]} is already determined; cannot split on it")
        scrutinee_type = machine.force_type(ctx.types[level])
        if not isinstance(scrutinee_type, VData):
            raise KernelError(f"{ctx.names[level]} does not have a data type")
        data = self.sig.datas[scrutinee_type.name]
        if len(scrutinee_type.args) != data.arity:
            raise KernelError(f"{data.name} is not fully applied")
        con = self.sig.constructors.get(cname)
        if con is None or con.data != data.name:
            raise KernelError(f"{cname} is not a constructor of {data.name}")
        # A function that waits for the fields of a record may yet say which
        # constructor an index is.
        given = tuple(
            opened if isinstance(opened := machine.open(argument), VCon) else argument
            for argument in scrutinee_type.args
        )
        params, indices = given[: data.nparams], given[data.nparams :]
        telescope = machine.evaluate(con.at(scrutinee_type.levels).type, ())
        for param in params:
            telescope = machine.apply_closure(machine.force(telescope).closure, param)
        current = ctx
        new_levels = []
        for _ in range(con.nargs):
            telescope = machine.force(telescope)
            level_here = current.size
            current = current.extend(telescope.name, telescope.domain)
            new_levels.append(level_here)
            telescope = machine.apply_closure(telescope.closure, var(level_here))
        result = machine.force(telescope)
        index_types = self._index_types(self.machine(current), data.at(scrutinee_type.levels), params, indices)
        before = current
        status, current = self._unify_all(
            current, result.args[data.nparams :], indices, index_types
        )
        if status == CLASH and not self._never_equal(before, result.args[data.nparams :], indices):
            status = STUCK
        if status == OK:
            built = VCon(cname, params + tuple(var(new) for new in new_levels), scrutinee_type.levels)
            current = current.define(level, built)
        return status, current, new_levels

    def _never_equal(self, ctx, lefts, rights):
        """Whether the proved program agrees that the equations have no solution.

        :func:`unify.unify` answers ``Clash`` only together with a proof that
        nothing solves the equations.  This writes the values as its patterns:
        an open variable is a hole, a constructor keeps its arguments without
        the parameters, and whatever else a value is, it is computed from the
        variables it mentions.
        """
        machine = self.machine(ctx)
        names, computed = {}, {}

        def pattern(value):
            value = machine.force(value)
            level = self._flexible(ctx, value)
            if level is not None:
                return unify.Hole(level)
            number = machine.literal(value) if isinstance(value, VCon) else None
            if number is not None and number <= NUMERAL_LIMIT:
                found = unify.Made(names.setdefault("zero", len(names)), unify.NoParts())
                for _ in range(number):
                    found = unify.Made(names.setdefault("suc", len(names)), unify.Part(found, unify.NoParts()))
                return found
            if number is None and self._saturated(value):
                nparams = self.sig.constructors[value.name].nparams
                return unify.Made(
                    names.setdefault(value.name, len(names)), parts([pattern(arg) for arg in value.args[nparams:]])
                )
            term = machine.quote(value, ctx.size)
            mentioned = sorted(free_levels(term, ctx.size))
            return unify.Other(computed.setdefault(term, len(computed)), parts([unify.Hole(x) for x in mentioned]))

        def parts(patterns):
            found = unify.NoParts()
            for item in reversed(patterns):
                found = unify.Part(item, found)
            return found

        equations = unify.NoEquations()
        for left, right in reversed(list(zip(lefts, rights))):
            one, other = machine.literal(left), machine.literal(right)
            if one is not None and other is not None:
                # Equal numbers of ``suc`` are taken off both sides.
                least = min(one, other)
                left, right = VNat(min(one - least, 1)), VNat(min(other - least, 1))
            equations = unify.Equation(pattern(left), pattern(right), equations)
        return isinstance(unify.unify(UNIFY_STEPS, equations), unify.Clash)

    @staticmethod
    def _index_types(machine, data, params, indices):
        """The types of a family's indices, at the given parameters."""
        telescope = machine.evaluate(data.type, ())
        for param in params:
            telescope = machine.apply_closure(machine.force(telescope).closure, param)
        types = []
        for index in indices:
            telescope = machine.force(telescope)
            types.append(telescope.domain)
            telescope = machine.apply_closure(telescope.closure, index)
        return types

    def _argument_types(self, machine, value):
        """The types of a saturated constructor's arguments after its parameters."""
        con = self.sig.constructors[value.name].at(value.levels)
        telescope = machine.evaluate(con.type, ())
        types = []
        for position, argument in enumerate(value.args):
            telescope = machine.force(telescope)
            if position >= con.nparams:
                types.append(telescope.domain)
            telescope = machine.apply_closure(telescope.closure, argument)
        return types

    def is_set(self, ctx, type_value, assumed=()):
        """Whether equality proofs at ``type_value`` are certainly unique.

        True only for first-order data: a family all of whose constructor
        arguments and indices have such types again.  Its values are finite
        trees with decidable equality, so uniqueness is a theorem there.  A
        variable type, a function type and a universe are never accepted.
        ``assumed`` holds the families being examined, for recursive ones.
        """
        machine = self.machine(ctx)
        type_value = machine.force(type_value)
        if not isinstance(type_value, VData):
            return False
        data = self.sig.datas[type_value.name]
        if len(type_value.args) != data.arity:
            return False
        data = data.at(type_value.levels)
        params = type_value.args[: data.nparams]
        for name, levels, known in assumed:
            if (name, levels) == (data.name, type_value.levels) and all(
                machine.conv(mine, theirs, ctx.size) for mine, theirs in zip(params, known)
            ):
                return True
        assumed = assumed + ((data.name, type_value.levels, params),)
        if not self._indices_are_sets(ctx, data, params, assumed):
            return False
        for cname in data.constructors:
            con = self.sig.constructors[cname].at(type_value.levels)
            inner = ctx
            telescope = machine.evaluate(con.type, ())
            for param in params:
                telescope = machine.apply_closure(machine.force(telescope).closure, param)
            for _ in range(con.nargs):
                telescope = machine.force(telescope)
                if not self.is_set(inner, telescope.domain, assumed):
                    return False
                inner = inner.extend(telescope.name, telescope.domain)
                telescope = machine.apply_closure(telescope.closure, var(inner.size - 1))
        return True

    def _indices_are_sets(self, ctx, data, params, assumed=()):
        machine = self.machine(ctx)
        telescope = machine.evaluate(data.type, ())
        for param in params:
            telescope = machine.apply_closure(machine.force(telescope).closure, param)
        for _ in range(data.nindices):
            telescope = machine.force(telescope)
            if not self.is_set(ctx, telescope.domain, assumed):
                return False
            ctx = ctx.extend(telescope.name, telescope.domain)
            telescope = machine.apply_closure(telescope.closure, var(ctx.size - 1))
        return True

    def _unify_all(self, ctx, lefts, rights, types):
        """Unify two argument lists; ``types`` are the types of ``lefts``.

        Solving an equation makes the types of the later ones agree, so the
        first equation that is stuck stops the whole list.
        """
        for left, right, type_value in zip(lefts, rights, types):
            status, ctx = self.unify(ctx, left, right, type_value)
            if status != OK:
                return status, ctx
        return OK, ctx

    def unify(self, ctx, left, right, type_value):
        """First-order unification of two values of type ``type_value``."""
        machine = self.machine(ctx)
        left = machine.force(left)
        right = machine.force(right)
        same = machine.conv(left, right, ctx.size)
        if same and self.is_set(ctx, type_value):
            return OK, ctx
        mine = self._flexible(ctx, left)
        theirs = self._flexible(ctx, right)
        if mine is not None or theirs is not None:
            if mine == theirs:
                return STUCK, ctx
            status = STUCK
            if mine is not None:
                status, solved = self._solve(ctx, mine, right)
            if status == STUCK and theirs is not None:
                status, solved = self._solve(ctx, theirs, left)
            return (status, ctx) if status != OK else (OK, solved)
        if machine.literal(left) is not None and machine.literal(right) is not None:
            return (OK if same else CLASH), ctx
        if self._saturated(left) and self._saturated(right):
            if left.name != right.name:
                return CLASH, ctx
            con = self.sig.constructors[left.name]
            data = self.sig.datas[con.data]
            params = left.args[: con.nparams]
            if left.levels != right.levels or not all(
                machine.conv(one, other, ctx.size) for one, other in zip(params, right.args)
            ):
                return STUCK, ctx
            if not self._indices_are_sets(ctx, data.at(left.levels), params):
                return STUCK, ctx
            return self._unify_all(
                ctx,
                left.args[con.nparams :],
                right.args[con.nparams :],
                self._argument_types(machine, left),
            )
        return STUCK, ctx

    def _saturated(self, value):
        return isinstance(value, VCon) and len(value.args) == self.sig.constructors[value.name].arity

    @staticmethod
    def _flexible(ctx, value):
        if (
            isinstance(value, VNeutral)
            and isinstance(value.head, HVar)
            and not value.spine
            and value.head.level < ctx.size
            and value.head.level not in ctx.defs
        ):
            return value.head.level
        return None

    def _solve(self, ctx, level, value):
        occurrence = self._occurs(ctx, level, value, True)
        if occurrence == "rigid":
            return CLASH, ctx
        if occurrence == "flexible":
            return STUCK, ctx
        machine = self.machine(ctx)
        if not machine.within(self.type_of_value(ctx, value), ctx.types[level], ctx.size):
            raise KernelError(f"ill-typed solution for {ctx.names[level]}")
        if self._depends(ctx, value, level):
            return STUCK, ctx
        return OK, ctx.define(level, value)

    def _depends(self, ctx, value, level):
        """Whether the type of a variable in ``value`` depends on ``level``.

        ``x = g(y)`` with ``y : P(x)`` is such a case.  Defining ``x`` by it
        would leave a context that cannot be written down in any order.
        """
        machine = self.machine(ctx)
        seen = set()
        waiting = list(free_levels(machine.quote(value, ctx.size), ctx.size))
        while waiting:
            current = waiting.pop()
            if current == level:
                return True
            if current not in seen:
                seen.add(current)
                waiting.extend(
                    free_levels(machine.quote(ctx.types[current], ctx.size), ctx.size)
                )
        return False

    def _occurs(self, ctx, level, value, rigid):
        """How ``level`` occurs in ``value``: ``no``, ``rigid`` or ``flexible``.

        An occurrence is rigid when only constructor applications sit above
        it; an equation ``x = c (... x ...)`` then has no solution.
        """
        machine = self.machine(ctx)
        value = machine.force(value)
        if (
            isinstance(value, VNeutral)
            and isinstance(value.head, HVar)
            and value.head.level == level
            and not value.spine
        ):
            return "rigid" if rigid else "flexible"
        if machine.literal(value) is not None:
            return "no"
        if self._saturated(value):
            nparams = self.sig.constructors[value.name].nparams
            found = "no"
            for position in range(len(value.args)):
                inner = self._occurs(ctx, level, value.args[position], rigid and position >= nparams)
                if inner == "flexible":
                    return "flexible"
                if inner == "rigid":
                    found = "rigid"
            return found
        if level in free_levels(machine.quote(value, ctx.size), ctx.size):
            return "flexible"
        return "no"

    # -- termination ---------------------------------------------------------

    def _check_termination(self, calls):
        """The size-change principle over a group's calls.

        A call is ``(caller, callee, rows)`` where ``rows[i][j]`` relates the
        caller's parameter ``i`` to argument ``j``: ``2`` when the argument is
        a strict part of the parameter, ``1`` when it is equal, else ``0``.
        Only parameters that some run could shrink again and again are looked
        at; to know nothing about the others claims less.  This method lists
        the paths that the calls make.  Whether they rule out
        an endless run is decided by :func:`terminate.terminates`, which
        :func:`terminate.no_endless_run` proves right.
        """
        if not calls:
            return
        numbers = {}
        steps = []
        useful = _shrinking_positions(calls)
        width = max((len(places) for places in useful.values()), default=0)
        for caller, callee, rows in calls:
            for name in (caller, callee):
                numbers.setdefault(name, len(numbers))
            step = terminate.Call(numbers[caller], numbers[callee], _listed([
                _listed([
                    rows[i][j] if useful[caller][i] == useful[callee][j] else 0 for j in useful.get(callee, ())
                ])
                for i in useful.get(caller, ())
            ]))
            if step not in steps:
                steps.append(step)
        # A dict keeps the order, so the function a rejection names is fixed.
        paths = dict.fromkeys(steps)
        waiting = list(steps)
        while waiting:
            path = waiting.pop()
            for step in steps:
                if path.callee != step.caller:
                    continue
                longer = terminate.both_ways(path, step)
                if longer not in paths:
                    if len(paths) >= SIZE_CHANGE_LIMIT:
                        raise KernelError(
                            f"{calls[0][0]}: the recursion has too many call paths to check"
                        )
                    paths[longer] = None
                    waiting.append(longer)
        answer = terminate.terminates(width, _listed(steps), _listed(list(paths)))
        if isinstance(answer, Just):
            return
        names = list(numbers)
        caller = next(
            (names[p.caller] for p in paths if not isinstance(terminate.rests(width, p), Just)),
            calls[0][0],
        )
        raise KernelError(f"{caller}: recursion is not structurally decreasing in its arguments")

    def _collect_calls(self, caller, group, ctx, term, env, depth, params, calls):
        head, args = unapply(term)
        if isinstance(head, Const) and head.name in group:
            arity = self.sig.functions[head.name].arity
            if arity == 0:
                raise KernelError(f"{caller}: a constant cannot refer to itself")
            if len(args) < arity:
                raise KernelError(
                    f"{head.name}: must be applied to all {arity} arguments in its own definition"
                )
            machine = self.machine(ctx)
            values = [machine.evaluate(arg, env) for arg in args[:arity]]
            from_data = self._data_parameters(caller)
            to_data = self._data_parameters(head.name)
            rows = tuple(
                tuple(
                    self._relation(machine, value, param, depth) if source and target else 0
                    for value, target in zip(values, to_data)
                )
                for param, source in zip(params, from_data)
            )
            calls.append((caller, head.name, rows))
        elif isinstance(head, (Lam, Pi)):
            body = head.body if isinstance(head, Lam) else head.codomain
            self._collect_calls(caller, group, ctx, head.domain, env, depth, params, calls)
            self._collect_calls(
                caller, group, ctx, body, env + (var(depth),), depth + 1, params, calls
            )
        for arg in args:
            self._collect_calls(caller, group, ctx, arg, env, depth, params, calls)

    def _data_parameters(self, name):
        """For each parameter, whether its declared type is made of data.

        That is a data type or a function into one.  A parameter ``x : X``
        with ``X`` a variable is not, even where matching has made ``X`` a
        data type: with univalence, transport along such an equation can
        return a value that is no smaller.
        """
        info = self.sig.functions[name]
        machine = self.machine(Context())
        telescope = machine.evaluate(info.type, ())
        answer = []
        for level in range(info.arity):
            telescope = machine.force(telescope)
            target = machine.force(telescope.domain)
            depth = level + 1
            while isinstance(target, VPi):
                target = machine.force(machine.apply_closure(target.closure, var(depth)))
                depth += 1
            answer.append(isinstance(target, VData))
            telescope = machine.apply_closure(telescope.closure, var(level))
        return answer

    def _relation(self, machine, candidate, parameter, depth):
        if self._smaller(machine, candidate, parameter, depth):
            return 2
        return 1 if machine.conv(candidate, parameter, depth) else 0

    def _smaller(self, machine, candidate, pattern, depth):
        """Whether ``candidate`` is a strict structural part of ``pattern``."""
        pattern = machine.force(pattern)
        subject = self._record_read(machine, candidate)
        if subject is not None and self._relation(machine, subject, pattern, depth):
            return True
        if not self._saturated(pattern):
            return False
        bound = machine.literal(pattern)
        if bound is not None:
            # A closed chain's strict parts are exactly the smaller numbers.
            number = machine.literal(candidate)
            return number is not None and number < bound
        nparams = self.sig.constructors[pattern.name].nparams
        for position in range(nparams, len(pattern.args)):
            part = pattern.args[position]
            if machine.conv(candidate, part, depth):
                return True
            if self._applied(machine, candidate, part):
                return True
            if self._smaller(machine, candidate, part, depth):
                return True
        return False

    @staticmethod
    def _record_read(machine, candidate):
        """The record of which ``candidate`` is a field, if it is one."""
        candidate = machine.open(candidate)
        if isinstance(candidate, VNeutral) and isinstance(candidate.head, HField):
            return None if candidate.spine else candidate.head.subject
        return None

    @staticmethod
    def _applied(machine, candidate, part):
        """Whether ``candidate`` applies the function-valued variable ``part``."""
        part = machine.force(part)
        candidate = machine.force(candidate)
        return (
            isinstance(part, VNeutral)
            and isinstance(part.head, HVar)
            and not part.spine
            and isinstance(candidate, VNeutral)
            and candidate.head == part.head
            and len(candidate.spine) > 0
        )
