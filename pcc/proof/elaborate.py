"""Elaboration: from the Python surface to core declarations.

The elaborator is not trusted.  It infers implicit arguments by unification,
compiles ``match`` statements to case trees, resolves operators to prelude
functions and generalizes goals over matched expressions.  Whatever it builds
is handed to the kernel, which checks it again with none of this machinery.

Agreement with Python's own reading of the same source is enforced here:

* a call to a declared function or constructor passes exactly its parameters;
* a function value is always unary: lambdas take one parameter, a call on a
  local function passes one argument, and only a one-parameter function or
  constructor can be passed as a value.  The logic curries, and with this
  discipline so does the program;
* ``n - k`` is accepted only where ``n`` is known to be at least ``k``, so that
  Python's subtraction and truncated subtraction agree;
* every ``match`` is exhaustive, so no path falls through to ``None``.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass

from pcc.proof.kernel import CLASH, STUCK, UNUSED, Context, KernelError, uses_last
from pcc.proof import equal_search
from pcc.proof.lift import Lift, lowered, placed, raised
from pcc.proof.loop_body import LISTS, LOOPS, LoopBodies, SDone, SNext, SRemember, SStay, SUnpack, closes, path_count
from pcc.proof.linear_search import INTEGER, LINEAR, RING, LinearProof, NoProof
from pcc.proof.machine import Machine, MachineError
from pcc.proof.pretty import show
from pcc.proof.surface import (
    PAs,
    PBool,
    PCon,
    PNum,
    PVar,
    PWild,
    SAlias,
    SAttr,
    SBin,
    SBool,
    SCall,
    SCase,
    SCon,
    SConst,
    SData,
    SFun,
    SHole,
    SIf,
    SBreak,
    SContinue,
    SFor,
    SIfStmt,
    SImport,
    SIndex,
    SLambda,
    SLet,
    SMatch,
    SWhile,
    SName,
    SInvert,
    SComprehension,
    SKeyword,
    SList,
    SPart,
    SPass,
    SRange,
    SSlice,
    SStar,
    SText,
    STuple,
    SMinus,
    SNot,
    SNum,
    SRefute,
    SReturn,
)
from pcc.proof.terms import (
    App,
    Const,
    HField,
    HFun,
    Field,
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
    VNeutral,
    VPi,
    VSort,
    Var,
    With,
    apps,
    contains_meta,
    free_levels,
    level_add,
    level_at_most,
    level_max,
    level_parameter,
    level_parts,
    make_level,
    map_levels,
    mentions_const,
    own_levels,
    unapply,
    var,
)

#: Code after an ``if`` is read once per branch, up to this many paths.
JOIN_ABOVE = 32
#: Paths read in one declaration.
PATH_LIMIT = 500

#: Prelude functions that give operators their meaning.
OPERATOR_FUNCTIONS = {
    "add": "+",
    "mul": "*",
    "lt": "<",
    "le": "<=",
    "nat_eq": "==",
    "band": "and",
    "bor": "or",
    "bnot": "not",
}


def level_unknowns(level):
    """The positions of unknown levels in ``level``."""
    return () if isinstance(level, int) else tuple(p for p, _ in level.parts if p < 0)


def abstract_terms(term, given):
    """``term`` under one more variable for each of ``given``, put where that one occurs."""
    count = len(given)

    def go(node, inner):
        for position, wanted in enumerate(given):
            if node == shifted(wanted, inner, 0):
                return Var(inner + count - 1 - position)
        if isinstance(node, Var):
            return node if node.index < inner else Var(node.index + count)
        if isinstance(node, App):
            return App(go(node.fn, inner), go(node.arg, inner))
        if isinstance(node, Lam):
            return Lam(node.name, go(node.domain, inner), go(node.body, inner + 1))
        if isinstance(node, Pi):
            return Pi(node.name, go(node.domain, inner), go(node.codomain, inner + 1))
        return node

    return go(term, 0)


def unknowns_of(term):
    """The unknown arguments that ``term`` mentions."""
    found = set()
    stack = [term]
    while stack:
        node = stack.pop()
        if isinstance(node, Meta):
            found.add(node.ident)
        elif isinstance(node, App):
            stack.append(node.fn)
            stack.append(node.arg)
        elif isinstance(node, (Lam, Pi)):
            stack.append(node.domain)
            stack.append(node.body if isinstance(node, Lam) else node.codomain)
    return found


def shifted(term, amount, inner):
    """``term`` moved under ``amount`` more binders."""
    if isinstance(term, Var):
        return term if term.index < inner else Var(term.index + amount)
    if isinstance(term, App):
        return App(shifted(term.fn, amount, inner), shifted(term.arg, amount, inner))
    if isinstance(term, Lam):
        return Lam(
            term.name, shifted(term.domain, amount, inner), shifted(term.body, amount, inner + 1)
        )
    if isinstance(term, Pi):
        return Pi(
            term.name, shifted(term.domain, amount, inner), shifted(term.codomain, amount, inner + 1)
        )
    return term


#: What the operators mean once one operand is an integer.
INTEGER_FUNCTIONS = {
    "+": "int_add",
    "-": "int_sub",
    "*": "int_mul",
    "<": "int_lt",
    ">": "int_lt",
    "<=": "int_le",
    ">=": "int_le",
    "==": "int_eq",
    "!=": "int_eq",
}


class ElabError(Exception):
    def __init__(self, message, line=0, goals=()):
        super().__init__(message)
        self.message = message
        self.line = line
        self.goals = goals  # of :class:`Goal`, for ``...`` in a declaration


@dataclass(frozen=True)
class Goal:
    """What belongs in place of one ``...``."""

    line: int
    type: str
    names: tuple  # of (name, its type, its value or None)
    fits: tuple  # expressions of the wanted type
    forced: str  # the only term that the rest of the expression allows, or None

    def describe(self):
        lines = [f"line {self.line}: {self.type}"]
        for name, kind, value in self.names:
            lines.append(f"  {name}: {kind}" + (f" = {value}" if value is not None else ""))
        if self.forced is not None:
            lines.append(f"  it has to be {self.forced}")
        elif self.fits:
            lines.append(f"  {', '.join(self.fits)} would do")
        return lines


@dataclass(frozen=True)
class Global:
    """What a module-level name means to the elaborator."""

    kind: str  # data, constructor, function, alias, sort or special
    name: str = ""  # kernel name
    implicit: tuple = ()  # data: which telescope entries are implicit
    positions: tuple = ()  # constructor: kernel position of each type parameter
    leading: int = 0  # constructor and function: implicit kernel arguments
    explicit: int = 0  # explicit parameters or fields
    callable: bool = True  # function: declared with def, not as a constant
    level: int = 0  # sort
    special: str = ""
    names: tuple = ()  # function and constructor: the names of the explicit ones
    defaults: tuple = ()  # function: a value or ``None`` for each of them


BUILTIN_SCOPE = {
    "Type": Global("sort", level=0),
    "Type1": Global("sort", level=1),
    "Level": Global("special", special="Level"),
    "Nat": Global("data", "Nat"),
    "Bool": Global("data", "Bool"),
    "suc": Global("constructor", "suc", explicit=1),
    "Int": Global("data", "Int"),
    "nonneg": Global("constructor", "nonneg", explicit=1),
    "negsuc": Global("constructor", "negsuc", explicit=1),
    "codes": Global("function", "codes", explicit=1, names=("s",)),
    "text": Global("constructor", "text", explicit=1, names=("codes",)),
    "Data": Global("special", special="Data"),
    "Pi": Global("special", special="Pi"),
    "Fn": Global("special", special="Fn"),
    "Implicit": Global("special", special="Implicit"),
    "impossible": Global("special", special="impossible"),
    "rewrite": Global("special", special="rewrite"),
    "linear": Global("special", special="linear"),
    "follows": Global("special", special="follows"),
    "decreases": Global("special", special="decreases"),
    "given": Global("special", special="given"),
}

DIVISION = "pcc.proof.division"

#: The modules that ``pcc.proof.ring`` itself needs.
RING_BASE = tuple(f"pcc.proof.{name}" for name in ("prelude", "arithmetic", "linear", "lists", "ring"))

#: What becomes of a condition inside a function: a function of its own, an
#: argument of ``decided``, or a case distinction that nothing outside sees.
PARTS, DECIDED, PLAIN = "parts", "decided", "plain"


STRINGS = "pcc.proof.strings"

#: Expressions that stand for calls of functions in ``LISTS`` and ``STRINGS``.
FORMS = (SList, SComprehension, SSlice, SPass, STuple, SText)

#: Python's own types, which every module knows under Python's names.
PYTHON_NAMES = {"list": "%list", "len": "%length", "str": "%str", "sum": "%total", "tuple": "%tuple2"}
TUPLES = range(2, 7)
LIST_SCOPE = {
    **{f"tuple{count}": Global("data", f"tuple{count}", implicit=(False,) * count) for count in TUPLES},
    **{
        f"pack{count}": Global(
            "constructor", f"pack{count}", positions=tuple(range(count)), leading=count, explicit=count
        )
        for count in TUPLES
    },
    "str": Global("data", "str"),
    "list": Global("data", "list", implicit=(False,)),
    "nil": Global("constructor", "nil", positions=(0,), leading=1),
    "cons": Global("constructor", "cons", positions=(0,), leading=1, explicit=2),
}

#: Names that no source writes, and the modules that declare them.
HIDDEN = {
    "%Inl": "pcc.proof.prelude",
    "%Inr": "pcc.proof.prelude",
    "%Refl": "pcc.proof.prelude",
    "%monus": "pcc.proof.prelude",
    "%absurd": "pcc.proof.prelude",
    "%shorter": LOOPS,
    "%div": DIVISION,
    "%mod": DIVISION,
    "%true_is_not_false": "pcc.proof.linear",
    "%append": LISTS,
    "%joined": STRINGS,
    "%letter": STRINGS,
    "%letters": STRINGS,
    "%numbered": LISTS,
    "%part": STRINGS,
    "%same": LISTS,
    "%same_text": STRINGS,
    "%size": STRINGS,
    "%zipped": LISTS,
    "%between": LISTS,
    "%dropped": LISTS,
    "%item": LISTS,
    "%kept": LISTS,
    "%length": LISTS,
    "%mapped": LISTS,
    "%taken": LISTS,
    "%total": LISTS,
}


class MetaStore:
    """The unknowns of one expression: implicit arguments and universe levels.

    An unknown level ``i`` is written in a level as the parameter ``-1 - i``.
    """

    def __init__(self):
        self.solutions = []
        self.ignored = set()  # arguments that no type depends on
        self.terms = {}
        """The written form of the solutions that came from an argument."""
        self.scopes = []
        self.kinds = {}  # the type of each unknown argument
        self.lines = []
        self.levels = []  # solution of each unknown level
        self.level_equations = []  # (left, right) not decided yet
        self.level_bounds = []  # (left, right) with left <= right, not decided yet
        self.typings = []  # (context, value, type) that must agree on levels
        self.bound_from = None  # the first variable bound inside the expression

    def fresh_level(self):
        self.levels.append(None)
        return level_parameter(-len(self.levels))

    def level(self, level):
        """``level`` with every solved unknown replaced."""
        if isinstance(level, int):
            return level
        result = level.constant
        for position, offset in level.parts:
            part = level_parameter(position)
            if position < 0 and self.levels[-1 - position] is not None:
                part = self.level(self.levels[-1 - position])
            result = level_max(result, level_add(part, offset))
        return result

    def unify_levels(self, left, right):
        left, right = self.level(left), self.level(right)
        if left == right:
            return True
        for one, other in ((left, right), (right, left)):
            if self._solve_level(one, other):
                return True
        if not (level_unknowns(left) or level_unknowns(right)):
            return False
        self.level_equations.append((left, right))
        return True

    def bound_levels(self, left, right):
        """Require ``left <= right``; false if that is impossible."""
        left, right = self.level(left), self.level(right)
        if left == right or left == 0 and not level_unknowns(right):
            return True
        if not (level_unknowns(left) or level_unknowns(right)):
            return level_at_most(left, right)
        self.level_bounds.append((left, right))
        return True

    def raise_levels(self, busy=()):
        """Give unknown levels whose lower bounds are all known the least level.

        ``busy`` unknowns may still get more bounds.  Returns whether any level
        was found.
        """
        known, blocked = {}, set(busy)
        for equation in self.level_equations:
            for side in equation:
                blocked.update(level_unknowns(self.level(side)))
        for left, right in self.level_bounds:
            left, right = self.level(left), self.level(right)
            unknowns = level_unknowns(right)
            if len(unknowns) != 1 or len(right.parts) != 1 or level_unknowns(left):
                blocked.update(unknowns)
                continue
            (position,) = unknowns
            known[position] = level_max(
                known.get(position, 0), self._missing(left, right, position)
            )
        found = {position: level for position, level in known.items() if position not in blocked}
        for position, level in found.items():
            self.levels[-1 - position] = level
        return bool(found)

    @staticmethod
    def _missing(left, right, position):
        """The least level of the unknown ``position`` for which it alone gives ``left <= right``."""
        if level_at_most(left, right):
            return 0
        offset = dict(right.parts)[position]
        constant, parts = level_parts(left)
        return make_level(
            max(constant - offset, 0), [(name, max(added - offset, 0)) for name, added in parts]
        )

    def _settle_bounds(self):
        """Give the unknowns of the bounds their least levels, starting from 0."""
        while self.raise_levels():
            pass
        unknown = {
            position
            for bound in self.level_bounds
            for side in bound
            for position in level_unknowns(self.level(side))
        }
        for position in unknown:
            self.levels[-1 - position] = 0
        # A bound can raise each unknown once per other unknown; more is a circle.
        for _ in range(len(unknown) + 1):
            failed = None
            for written_left, written_right in self.level_bounds:
                left, right = self.level(written_left), self.level(written_right)
                if level_at_most(left, right):
                    continue
                failed = left, right
                movable = sorted(unknown & set(level_unknowns(written_right)))
                if not movable:
                    return failed
                position = movable[0]
                self.levels[-1 - position] = level_max(
                    self.levels[-1 - position], self._missing(left, written_right, position)
                )
            if failed is None:
                self.level_bounds = []
                return None
        return failed

    def _solve_level(self, one, other):
        """Solve ``one = other`` when only one choice of unknowns can do it."""
        unknowns = level_unknowns(one)
        if other == 0 and unknowns and one.constant == 0 and len(unknowns) == len(one.parts):
            if any(offset for _, offset in one.parts):
                return False
            for position in unknowns:
                self.levels[-1 - position] = 0
            return True
        if len(unknowns) != 1 or len(one.parts) != 1 or one.constant != 0:
            return False
        position, offset = one.parts[0]
        constant, parts = level_parts(other)
        if position in level_unknowns(other) or any(added < offset for _, added in parts):
            return False
        if constant < offset and (constant or not parts):
            return False
        lowered = make_level(
            constant - offset if constant else 0, [(name, added - offset) for name, added in parts]
        )
        self.levels[-1 - position] = lowered
        return True

    def settle_levels(self):
        """Decide every level; returns ``(left, right, relation)`` that fails, or ``None``.

        What no bound or equation determines is 0, unless an unknown is all that can
        reach the other side of an undecided equation.
        """
        while self.level_equations:
            equations, self.level_equations = self.level_equations, []
            for left, right in equations:
                if not self.unify_levels(left, right):
                    return self.level(left), self.level(right), "to be the same universe as"
            if len(self.level_equations) == len(equations):
                left, right = (self.level(side) for side in self.level_equations[0])
                if level_unknowns(right):
                    left, right = right, left
                position = min(level_unknowns(left))
                offset = dict(left.parts)[position]
                constant, parts = level_parts(right)
                self.levels[-1 - position] = (
                    0
                    if level_unknowns(right)
                    else make_level(
                        max(constant - offset, 0),
                        [(name, max(added - offset, 0)) for name, added in parts],
                    )
                )
        failed = self._settle_bounds()
        if failed is not None:
            return *failed, "to be no larger than"
        self.levels = [0 if level is None else level for level in self.levels]
        return None

    def fresh(self, scope_size, line):
        self.solutions.append(None)
        self.scopes.append(scope_size)
        self.lines.append(line)
        return len(self.solutions) - 1

    def solution(self, ident):
        return self.solutions[ident]


class Local:
    """A context together with the Python names that are in scope.

    ``erased`` holds the names of type parameters: Python never passes them,
    so only types may mention them.  ``captured`` holds the names that a
    lambda built earlier in the body refers to: Python looks them up when the
    lambda runs, so they must not be bound again.
    """

    __slots__ = ("ctx", "scope", "erased", "captured", "declared")

    def __init__(self, ctx=None, scope=None, erased=frozenset(), captured=frozenset(), declared=None):
        self.ctx = ctx if ctx is not None else Context()
        self.scope = scope if scope is not None else {}
        self.erased = erased
        self.captured = captured
        self.declared = declared if declared is not None else {}

    @property
    def env(self):
        return self.ctx.env()

    @property
    def depth(self):
        return self.ctx.size

    def push(self, name, type_value, visible=True):
        level = self.ctx.size
        scope = self.scope
        erased = self.erased
        if visible:
            scope = dict(scope)
            scope[name] = (var(level), type_value)
            erased = erased - {name}
        return Local(self.ctx.extend(name, type_value), scope, erased, self.captured, self.declared)

    def with_ctx(self, ctx):
        return Local(ctx, self.scope, self.erased, self.captured, self.declared)

    def with_scope(self, ctx, scope):
        return Local(ctx, scope, self.erased, self.captured, self.declared)

    def erase(self, names):
        return Local(self.ctx, self.scope, self.erased.union(names), self.captured, self.declared)

    def declare(self, declared):
        """``local`` where names are annotated as in ``declared``, name to type."""
        return Local(self.ctx, self.scope, self.erased, self.captured, {**self.declared, **declared})

    def capture(self, expression):
        """Record the names that lambdas in ``expression`` refer to."""
        names = _lambda_names(expression)
        if not names:
            return self
        return Local(self.ctx, self.scope, self.erased, self.captured.union(names), self.declared)

    def bind(self, bindings):
        if not bindings:
            return self
        scope = dict(self.scope)
        for name, value in bindings.items():
            scope[name] = (value, None)
        declared = {name: kind for name, kind in self.declared.items() if name not in bindings}
        return Local(self.ctx, scope, self.erased.difference(bindings), self.captured, declared)


def mentions_loop(term, local):
    """Whether ``term`` reads a value that a loop changes."""
    loops = [f"{LOOPS}.{name}" for name in ("repeat", "runs", "until")] + [f"{LISTS}.each"]
    return any(
        local.ctx.names[level] in ("%flow", "%state", "_loop") for level in free_levels(term, local.depth)
    ) or any(mentions_const(term, name) for name in loops)


def _brief(term, local, otherwise):
    """``term`` for a message, or ``otherwise`` if it is long."""
    text = show(term, local.ctx.names)
    return text if len(text) <= 60 else otherwise


def _asks(e):
    """Whether something in ``e`` has to be shown from what is known around it."""
    return any(
        isinstance(node, SIndex)
        or (isinstance(node, SBin) and node.op in ("-", "//", "%"))
        or (isinstance(node, SCall) and isinstance(node.fn, SName) and node.fn.name in ("linear", "given", "follows"))
        for node in _nodes(e)
    )


def _nodes(tree):
    """Every surface node in ``tree``."""
    stack = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, (tuple, list)):
            stack.extend(node)
        elif is_dataclass(node):
            yield node
            stack.extend(getattr(node, item.name) for item in fields(node))


def _lambda_names(expression):
    names = set()
    for node in _nodes(expression):
        if isinstance(node, SLambda):
            used = {inner.name for inner in _nodes(node.body) if isinstance(inner, SName)}
            names |= used.difference(node.params)
    return names


@dataclass(frozen=True)
class Missing:
    """Why a field has no projection."""

    reason: str


@dataclass
class _Fate:
    """What became of one written case over all branches of its match."""

    reached: bool = False
    impossible: str = ""


@dataclass
class _Row:
    patterns: list
    body: tuple
    bindings: dict
    line: int
    fate: _Fate


class Elaborator(LoopBodies):
    Error = ElabError

    def __init__(self, session, module, path):
        self.session = session
        self.kernel = session.kernel
        self.sig = session.kernel.sig
        self.module = module
        self.path = path
        self.scope = {}
        self.metas = MetaStore()
        self.pending = []
        self.guessing = False
        self.abstracting = False
        self.type_depth = 0
        self.level_names = {}  # the current declaration's level parameters
        self.assigned = frozenset()  # names the current body binds anywhere
        self.checked = []
        self.open_holes = []  # (term, local, goal, line) in the current expression
        self.goals = []  # of the current declaration
        self.lifting = PLAIN  # what case distinctions become
        self.lifted = []  # (name, tree) of parts that use the function itself
        self.simplified = False  # whether some case distinction was lifted
        self.current = None  # kernel name of the function being read
        self.fates = {}  # of the cases in the current declaration, by identity
        self.frame = None  # the loop whose body is being read
        self.made = {}  # (type, arity, tree) of a helper function to its name
        self.paths = 0  # ends of paths read in the current declaration

    # -- helpers -------------------------------------------------------------

    def fail(self, line, message):
        raise ElabError(message, line)

    def machine(self, local):
        return Machine(self.sig, local.ctx.defs, self.metas)

    def show_value(self, local, value, fold=True):
        term = map_levels(self.machine(local).quote(value, local.depth), self.metas.level)
        if fold:
            term = self._with_names(local, term)
        return show(term, local.ctx.names, tuple(self.level_names))

    def _with_names(self, local, term):
        """``term`` where the value of a name in a loop is written as the name."""
        machine = self.kernel.machine(local.ctx)
        named = {}
        for name, (value, _) in local.scope.items():
            if name.startswith("%") and not name.startswith("%was "):
                continue
            written = machine.quote(value, local.depth)
            head, arguments = unapply(written)
            if arguments and not isinstance(head, Var) and mentions_loop(written, local):
                if name.startswith("%"):
                    named.setdefault(written, Const(f"old {name[5:]}"))
                else:
                    named[written] = Const(name)

        def go(node, by):
            if by == 0 and node in named:
                return named[node]
            if by:
                for written, short in named.items():
                    if node == raised(written, by):
                        return short
            if isinstance(node, App):
                return App(go(node.fn, by), go(node.arg, by))
            if isinstance(node, Lam):
                return Lam(node.name, go(node.domain, by), go(node.body, by + 1))
            if isinstance(node, Pi):
                return Pi(node.name, go(node.domain, by), go(node.codomain, by + 1))
            return node

        return go(term, 0) if named else term

    def const_type(self, name, levels=()):
        return Machine(self.sig).evaluate(self.sig.type_of(name, levels), ())

    def constant_at(self, name, line, levels=None):
        """A global at the supplied levels or fresh unknowns, and its type.

        In its own declaration a name keeps the levels of that declaration.
        """
        info = self.sig.info(name)
        if not info.complete:
            own = own_levels(info.nlevels)
            if levels is not None and levels != own:
                self.fail(line, f"{self._short(name)} must refer to itself at its own levels")
            levels = own
        elif levels is None:
            levels = tuple(self.metas.fresh_level() for _ in range(info.nlevels))
        return Const(name, levels), self.const_type(name, levels)

    def family_arguments(self, local, entry, args, arity):
        """Split a complete level prefix from the ordinary bracket arguments.

        Count arguments before interpreting them. A numeral in an existing
        application can be an index, including in a partially applied family.
        """
        count = self.sig.info(entry.name).nlevels
        if count and len(args) == count + arity:
            return tuple(self.level_expression(local, arg) for arg in args[:count]), args[count:]
        return None, args

    def conditional(self, local, type_value, line, arguments):
        """``ite`` at the universe of ``type_value``."""
        level = self.metas.fresh_level()
        self.metas.typings.append((local, type_value, VSort(level)))
        return apps(Const("ite", (level,)), arguments)

    def level_parameters(self, parameters):
        """Read the level parameters among ``parameters``; returns the others."""
        self.level_names = {}
        others = []
        for parameter in parameters:
            kind = parameter.type
            entry = self.scope.get(kind.name) if isinstance(kind, SName) else None
            if entry is not None and entry.special == "Level":
                if others:
                    self.fail(parameter.line, f"level parameter {parameter.name} must come first")
                self.level_names[parameter.name] = len(self.level_names)
            else:
                others.append(parameter)
        return tuple(others)

    def level_expression(self, local, e):
        """A universe level: a number, a level parameter, ``u + 1`` or ``max(u, v)``."""
        if isinstance(e, SNum):
            return e.value
        if isinstance(e, SName) and e.name in self.level_names and e.name not in local.scope:
            return level_parameter(self.level_names[e.name])
        if isinstance(e, SBin) and e.op == "+" and isinstance(e.right, SNum):
            return level_add(self.level_expression(local, e.left), e.right.value)
        if isinstance(e, SCall) and isinstance(e.fn, SName):
            if e.fn.name == "suc" and len(e.args) == 1:
                return level_add(self.level_expression(local, e.args[0]), 1)
            if e.fn.name == "max" and len(e.args) == 2:
                left, right = (self.level_expression(local, argument) for argument in e.args)
                return level_max(left, right)
        self.fail(
            e.line,
            "a universe level is a number, a parameter declared [u: Level], u + 1 or max(u, v)",
        )

    def qualified(self, name):
        return f"{self.module}.{name}"

    def lookup(self, node):
        if node.name.startswith("%"):
            return self.hidden(node.name)
        if node.name in self.assigned:
            self.fail(
                node.line,
                f"{node.name} is bound elsewhere in this function, so Python "
                f"does not see the module's {node.name} here; rename one of them",
            )
        entry = self.scope.get(node.name)
        if entry is None and node.name in PYTHON_NAMES:
            return self.hidden(PYTHON_NAMES[node.name])
        if entry is None:
            if node.name in self.level_names:
                self.fail(node.line, f"{node.name} is a universe level; it is used as Type[{node.name}]")
            self.fail(node.line, f"{node.name} is not defined")
        return entry

    def hidden(self, name):
        """The meaning of a name that no source can write."""
        if name in HIDDEN:
            module = HIDDEN[name]
            scope = self.scope if module == self.module else self.session.modules[module]
            return scope[name[1:]]
        if name[1:] in LIST_SCOPE:
            return LIST_SCOPE[name[1:]]
        return BUILTIN_SCOPE[name[1:]]

    def reserve(self, name, line):
        if name in self.scope:
            self.fail(line, f"{name} is already defined in this module")

    def define(self, name, entry, line):
        self.reserve(name, line)
        self.scope[name] = entry

    # -- module --------------------------------------------------------------

    def run(self, module):
        declarations = module.declarations
        position = 0
        if self.module not in RING_BASE and any(
            isinstance(node, SBin) and node.op == "*" for node in _nodes(declarations)
        ):
            self.session.load(RING.rstrip("."), self.path)
        if any(isinstance(node, SBin) and node.op in ("//", "%") for node in _nodes(declarations)):
            self.session.load(DIVISION, self.path)
        if self.module not in (LISTS, STRINGS) and any(map(self._about_lists, _nodes(declarations))):
            self.session.load(STRINGS, self.path)
            self.session.load(LINEAR.rstrip("."), self.path)
        if any(isinstance(node, SRefute) for node in _nodes(declarations)):
            self.session.load(LINEAR.rstrip("."), self.path)
        while position < len(declarations):
            declaration = declarations[position]
            position += 1
            if isinstance(declaration, SImport):
                self.import_names(declaration)
            elif isinstance(declaration, SData):
                families, position = self._families(declarations, position - 1)
                self.guarded(declaration.line, self.data, families)
            elif isinstance(declaration, SCon):
                self.fail(
                    declaration.line,
                    f"constructor {declaration.name} must directly follow its family",
                )
            elif isinstance(declaration, SFun):
                group = self._group(declarations, position - 1)
                position += len(group) - 1
                self.guarded(declaration.line, self.functions, group)
            elif isinstance(declaration, SConst):
                self.guarded(declaration.line, self.constant, declaration)
            elif isinstance(declaration, SAlias):
                self.guarded(declaration.line, self.alias, declaration)
            else:
                self.fail(getattr(declaration, "line", 0), "unknown declaration")

    def _families(self, declarations, start):
        """The families to declare together from ``start`` on, and what follows.

        Families may use each other when their classes come first and all their
        constructors follow.  A family whose own constructors follow it at
        once, or that no later constructor builds, is declared alone.
        """
        stop = start
        while stop < len(declarations) and isinstance(declarations[stop], SData):
            stop += 1
        heads = {declaration.name: (declaration, []) for declaration in declarations[start:stop]}
        end = stop
        while end < len(declarations) and isinstance(declarations[end], SCon):
            family = self._family_of(declarations[end])
            if family not in heads:
                break
            heads[family][1].append(declarations[end])
            end += 1
        run = list(heads.values())
        built = [index for index, (_, constructors) in enumerate(run) if constructors]
        if stop - start != len(run) or not built or built[0] == len(run) - 1:
            # Without a constructor of an earlier class only the last has any.
            return ([run[0]], end) if len(run) == 1 else ([(declarations[start], [])], start + 1)
        if built[0] > 0:
            return [run[0]], start + 1
        return run, end

    def guarded(self, line, action, *args):
        try:
            action(*args)
        except ElabError as error:
            self.kernel.abort()
            if not error.line:
                error.line = line
            raise
        except (KernelError, MachineError) as error:
            self.kernel.abort()
            raise ElabError(str(error), line)
        except RecursionError:
            self.kernel.abort()
            raise ElabError("the checker ran out of stack on this declaration", line)

    @staticmethod
    def _group(declarations, start):
        """The functions from ``start`` on that must be declared together.

        They are the functions that ``start`` calls and that call it back,
        and any function written between them.
        """
        stop = start
        while stop < len(declarations) and isinstance(declarations[stop], SFun):
            stop += 1
        run = declarations[start:stop]
        names = {declaration.name for declaration in run}
        calls = {
            declaration.name: names.intersection(
                node.name for node in _nodes(declaration.body) if isinstance(node, SName)
            )
            for declaration in run
        }

        def reached(name):
            found = set()
            waiting = [name]
            while waiting:
                for callee in calls[waiting.pop()]:
                    if callee not in found:
                        found.add(callee)
                        waiting.append(callee)
            return found

        first = run[0].name
        forward = reached(first)
        last = 0
        for index, declaration in enumerate(run):
            if declaration.name in forward and first in reached(declaration.name):
                last = index
        return run[: last + 1]

    @staticmethod
    def _about_lists(node):
        if isinstance(node, SName):
            return node.name in PYTHON_NAMES
        return isinstance(node, FORMS) or (
            isinstance(node, SFor) and node.source is not None
        )

    def list_form(self, local, e):
        """A list expression as calls of the functions in ``pcc.proof.lists``."""
        line = e.line

        def call(name, *arguments):
            return SCall(SName(name, line), arguments, line)

        if isinstance(e, STuple):
            if len(e.items) not in TUPLES:
                self.fail(line, f"a checked tuple has {TUPLES[0]} to {TUPLES[-1]} items")
            return call(f"%pack{len(e.items)}", *e.items)
        if isinstance(e, SText):
            return call("%text", SList(tuple(SNum(ord(letter), line) for letter in e.value), line))
        if isinstance(e, SPass):
            if e.name in local.scope or e.name in self.assigned or e.name in self.scope:
                self.fail(line, f"{e.name} has another meaning here")
            return call("%numbered" if e.name == "enumerate" else "%zipped", *e.args)
        if isinstance(e, SList):
            result = None
            for item in reversed(e.items):
                if isinstance(item, SStar) and result is None:
                    result = self.copied(local, item.value)
                elif isinstance(item, SStar):
                    result = call("%append", item.value, result)
                elif result is None:
                    result = call("%cons", item, call("%nil"))
                else:
                    result = call("%cons", item, result)
            return result or call("%nil")
        if isinstance(e, SSlice):
            if e.start is None and e.stop is None:
                return self.copied(local, e.base)
            term, type_value = self.infer(local, e.base)
            result = SDone(term, type_value, line)
            if self._is(local, type_value, "str"):
                start, stop = e.start or SNum(0, line), e.stop or call("%size", result)
                return call("%part", result, start, stop)
            if e.start is not None:
                result = call("%dropped", result, e.start)
            if e.stop is not None:
                count = e.stop if e.start is None else call("%monus", e.stop, e.start)
                result = call("%taken", result, count)
            return result
        source = e.source
        if isinstance(source, SRange):
            if "range" in local.scope or "range" in self.assigned or "range" in self.scope:
                self.fail(line, "range has another meaning here")
            start, count = SNum(0, line), source.stop
            if source.start is not None:
                start, count = source.start, call("%monus", source.stop, source.start)
            source = call("%between", start, count)
        if e.test is not None:
            source = call("%kept", source, SLambda((e.target,), e.test, line))
        if isinstance(e.item, SName) and e.item.name == e.target:
            return source
        return call("%mapped", source, SLambda((e.target,), e.item, line))

    def copied(self, local, e):
        """A copy of a list, which is the same value."""
        term, type_value = self.infer(local, e)
        known = self.machine(local).force(type_value)
        if isinstance(known, VNeutral) and isinstance(known.head, HMeta):
            level = self.metas.fresh_level()
            ident = self.fresh_meta(local, e.line)
            element = VNeutral(HMeta(ident), ())
            self.metas.kinds[ident] = VSort(level)
            self.metas.typings.append((local, element, VSort(level)))
            type_value = VData("list", (element,), (level,))
            self.constrain(local, known, type_value, e.line)
        elif not self._is_list(local, type_value):
            self.fail(e.line, f"this has type {self.show_value(local, type_value)} but a list is needed")
        return SDone(term, type_value, e.line)

    def _is(self, local, type_value, name):
        type_value = self.machine(local).force(type_value)
        return isinstance(type_value, VData) and type_value.name == name

    def _is_list(self, local, type_value):
        return self._is(local, type_value, "list")

    def part(self, local, e):
        """One item of a tuple."""
        term, type_value = self.infer(local, e.base)
        type_value = self.machine(local).force_type(type_value)
        if not (isinstance(type_value, VData) and type_value.name == f"tuple{e.count}"):
            self.fail(e.line, f"this needs a tuple of {e.count} items but has type "
                              f"{self.show_value(local, type_value)}")
        return App(Field(f"pack{e.count}", e.index, f"item{e.index}"), term), type_value.args[e.index]

    @staticmethod
    def _family_of(constructor):
        base = constructor.base
        if isinstance(base, SIndex):
            base = base.base
        return base.name if isinstance(base, SName) else None

    def import_names(self, declaration):
        exported = self.session.load(declaration.module, self.path, declaration.line)
        for name, local_name in declaration.names:
            if name not in exported:
                self.fail(declaration.line, f"{declaration.module} does not define {name}")
            self.define(local_name, exported[name], declaration.line)
            if exported[name].name == "text" and not self.session.is_trusted_name(self.module):
                self.fail(declaration.line, "text builds a string from any numbers; only the library uses it")
            if exported[name].special == "linear":
                # Its theorems must be declared before any proof uses them.
                self.session.load(LINEAR.rstrip("."), self.path, declaration.line)
            if exported[name].name == "Int" and self.module != INTEGER.rstrip("."):
                # The operators on integers are declared there.
                self.session.load(INTEGER.rstrip("."), self.path, declaration.line)

    # -- metavariables -------------------------------------------------------

    def begin_expression(self):
        self.metas = MetaStore()
        self.pending = []
        self.open_holes = []

    def fresh_meta(self, local, line):
        return self.metas.fresh(local.depth, line)

    def unify(self, machine, left, right, depth, solve=True):
        left = machine.force(left)
        right = machine.force(right)
        if self._unify_forced(machine, left, right, depth, solve):
            return True
        try:
            opened, other = machine.open(left), machine.open(right)
            if opened is left and other is right:
                return False
            return self._unify_forced(machine, opened, other, depth, solve)
        except MachineError:
            # Before the unknowns are found the two may have different types.
            return False

    def _unify_forced(self, machine, left, right, depth, solve):
        if left is right:
            return True
        if isinstance(left, VCon) and isinstance(right, VCon):
            number = machine.literal(left)
            if number is not None:
                other = machine.literal(right)
                if other is not None:
                    return number == other
        if solve:
            left_meta = self._flexible(left)
            right_meta = self._flexible(right)
            if left_meta is not None and left_meta == right_meta:
                return True
            if left_meta is not None:
                return self._assign(machine, left_meta, right, depth)
            if right_meta is not None:
                return self._assign(machine, right_meta, left, depth)
            for one, other in ((left, right), (right, left)):
                if self._applied(one) and self._assign_applied(machine, one, other, depth):
                    return True
        if isinstance(left, VLam) or isinstance(right, VLam):
            if not (machine._applicable(left) and machine._applicable(right)):
                return False
            fresh = var(depth)
            return self.unify(
                machine, machine.apply(left, fresh), machine.apply(right, fresh), depth + 1, solve
            )
        if isinstance(left, VSort):
            return isinstance(right, VSort) and self._unify_levels(
                (left.level,), (right.level,), solve
            )
        if isinstance(left, VPi):
            if not isinstance(right, VPi):
                return False
            if not self.unify(machine, left.domain, right.domain, depth, solve):
                return False
            fresh = var(depth)
            return self.unify(
                machine,
                machine.apply_closure(left.closure, fresh),
                machine.apply_closure(right.closure, fresh),
                depth + 1,
                solve,
            )
        if isinstance(left, VData):
            if not (isinstance(right, VData) and left.name == right.name):
                return False
            if not self._unify_levels(left.levels, right.levels, solve):
                return False
            return self._unify_all(machine, left.args, right.args, depth, solve)
        if isinstance(left, VNeutral) and isinstance(right, VCon):
            left, right = right, left
        if isinstance(left, VCon):
            name = machine.record_of(left)
            if name is not None and isinstance(right, VNeutral):
                nparams = self.sig.constructors[name].nparams
                return self._unify_all(
                    machine, left.args[nparams:], machine.fields(name, right), depth, solve
                )
            if not (isinstance(right, VCon) and left.name == right.name):
                return False
            if not self._unify_levels(left.levels, right.levels, solve):
                return False
            return self._unify_all(machine, left.args, right.args, depth, solve)
        if isinstance(left, VNeutral):
            if not isinstance(right, VNeutral):
                return False
            if isinstance(left.head, HField) and isinstance(right.head, HField):
                if left.head.field != right.head.field or not self.unify(
                    machine, left.head.subject, right.head.subject, depth, solve and self.guessing
                ):
                    return False
            elif not self._same_head(left.head, right.head, solve and self.guessing):
                return False
            if isinstance(left.head, HVar):
                return self._unify_all(machine, left.spine, right.spine, depth, solve)
            # A stuck call may become equal later without its arguments being
            # equal, so comparing them must not commit to a solution. Only
            # ``guess`` does, when nothing else is left to try.
            return self._unify_all(machine, left.spine, right.spine, depth, solve and self.guessing)
        return False

    def _unify_all(self, machine, lefts, rights, depth, solve):
        if len(lefts) != len(rights):
            return False
        for index in range(len(lefts)):
            if not self.unify(machine, lefts[index], rights[index], depth, solve):
                return False
        return True

    def _unify_levels(self, lefts, rights, solve):
        if solve:
            return all(map(self.metas.unify_levels, lefts, rights))
        return all(
            self.metas.level(left) == self.metas.level(right) for left, right in zip(lefts, rights)
        )

    def _same_head(self, left, right, solve=False):
        if isinstance(left, HFun) and isinstance(right, HFun):
            return left.name == right.name and self._unify_levels(left.levels, right.levels, solve)
        return left == right

    @staticmethod
    def _flexible(value):
        if isinstance(value, VNeutral) and isinstance(value.head, HMeta) and not value.spine:
            return value.head.ident
        return None

    @staticmethod
    def _applied(value):
        return isinstance(value, VNeutral) and isinstance(value.head, HMeta) and bool(value.spine)

    def _assign_applied(self, machine, call, value, depth):
        """Solve ``unknown(x, y) = value`` by the function that gives ``value``.

        If the arguments are different variables that the unknown cannot
        mention otherwise, there is no other solution. As a last guess they may
        be any terms; the function then replaces each place where one occurs.
        """
        ident, count = call.head.ident, len(call.spine)
        scope = self.metas.scopes[ident]
        given = [machine.quote(argument, depth) for argument in call.spine]
        if not self.abstracting and not (
            all(isinstance(term, Var) and depth - 1 - term.index >= scope for term in given)
            and len(set(given)) == count
        ):
            return False
        kind = self.metas.kinds.get(ident)
        domains = []
        for position in range(count):
            kind = None if kind is None else machine.force_type(kind)
            if not isinstance(kind, VPi):
                return False
            domains.append((kind.name, machine.quote(kind.domain, depth + position)))
            kind = machine.apply_closure(kind.closure, var(depth + position))
        term = machine.quote(value, depth)
        if any(self.metas.scopes[inner] > scope for inner in unknowns_of(term)):
            # What it stands for may mention variables that the function would lose.
            return False
        term = abstract_terms(term, given)
        for name, domain in reversed(domains):
            term = Lam(name, domain, term)
        return self._assign(
            machine, ident, machine.evaluate(term, tuple(map(var, range(depth)))), depth
        )

    def _assign(self, machine, ident, value, depth):
        term = machine.quote(value, depth)
        inner = unknowns_of(term)
        if ident in inner:
            return False
        scope = self.metas.scopes[ident]
        for level in free_levels(term, depth):
            if level >= scope:
                return False
        for other in inner:
            # The unknowns inside can mention no more than this one, except those
            # that stand under a binder of the value and may mention it.
            if self.metas.scopes[other] <= depth:
                self.metas.scopes[other] = min(self.metas.scopes[other], scope)
        self.metas.solutions[ident] = value
        return True

    def has_metas(self, machine, value, depth):
        return self.has_unknowns(machine.quote(value, depth))

    def has_unknowns(self, term):
        """Whether ``term`` still has an implicit argument or level to find."""
        unknown = []
        map_levels(term, lambda level: unknown.extend(level_unknowns(self.metas.level(level))) or level)
        return bool(unknown) or contains_meta(term)

    def fits(self, machine, actual, expected, depth, solve=True):
        """Make every member of ``actual`` one of ``expected``, if that can be.

        A universe holds the members of the smaller ones, and a function type
        follows its result type. Everything else must be equal.
        """
        while True:
            actual, expected = machine.force_type(actual), machine.force_type(expected)
            if isinstance(actual, VSort) and isinstance(expected, VSort):
                if solve:
                    return self.metas.bound_levels(actual.level, expected.level)
                return level_at_most(
                    self.metas.level(actual.level), self.metas.level(expected.level)
                )
            if not (isinstance(actual, VPi) and isinstance(expected, VPi)):
                return self.unify(machine, actual, expected, depth, solve)
            if not self.unify(machine, actual.domain, expected.domain, depth, solve):
                return False
            argument = var(depth)
            actual = machine.apply_closure(actual.closure, argument)
            expected = machine.apply_closure(expected.closure, argument)
            depth += 1

    def constrain(self, local, actual, expected, line, what="this expression"):
        machine = self.machine(local)
        if self.fits(machine, actual, expected, local.depth):
            return
        if not self._rigid_clash(machine, actual, expected) and (
            self.has_metas(machine, actual, local.depth)
            or self.has_metas(machine, expected, local.depth)
        ):
            self.pending.append((local, actual, expected, line, what))
            return
        self.mismatch(local, actual, expected, line, what)

    def _rigid_clash(self, machine, left, right):
        """Whether two types differ at their heads, whatever metas stand for."""
        left = machine.force(left)
        right = machine.force(right)
        rigid = (VData, VPi, VSort)
        if not (isinstance(left, rigid) and isinstance(right, rigid)):
            return False
        if type(left) is not type(right):
            return True
        if isinstance(left, VData):
            return left.name != right.name
        if isinstance(left, VSort):
            left, right = self.metas.level(left.level), self.metas.level(right.level)
            return not (level_unknowns(left) or level_unknowns(right) or level_at_most(left, right))
        return False

    def mismatch(self, local, actual, expected, line, what):
        self.fail(
            line,
            f"{what} has type {self.show_value(local, actual)} "
            f"but {self.show_value(local, expected)} is required",
        )

    def settled_context(self, local):
        """The context with every unknown in it replaced by what was found.

        The kernel reads the types of variables and knows no unknowns.  The
        answer is ``None`` while the type of one still has some.
        """
        first = self.metas.bound_from
        if first is None or first >= local.depth:
            return local.ctx
        machine = self.machine(local)
        types = list(local.ctx.types)
        for level in range(first, local.depth):
            term = map_levels(machine.quote(types[level], level), self.metas.level)
            if self.has_unknowns(term):
                return None
            types[level] = machine.evaluate(term, tuple(map(var, range(level))))
        return Context(local.ctx.names, tuple(types), local.ctx.defs)

    def solve_levels(self, line):
        """Find every unknown level of the current expression."""
        waiting = self.metas.typings
        progress = True
        while waiting and progress:
            progress = False
            remaining = []
            for item in waiting:
                local, value, type_value = item
                if self._flexible(value) in self.metas.ignored:
                    continue
                machine = self.machine(local)
                term = self.metas.terms.get(self._flexible(value)) or machine.quote(value, local.depth)
                term = map_levels(term, self.metas.level)
                if self.has_unknowns(term):
                    # Unknown levels inside it are found from their own typings.
                    remaining.append(item)
                    continue
                kind = machine.force_type(type_value)
                if self.has_metas(machine, kind, local.depth):
                    # What the value is decides the universe it lives in.
                    ctx = self.settled_context(local)
                    if ctx is None:
                        remaining.append(item)
                        continue
                    found = self.kernel.infer(ctx, term)
                    if not self.fits(machine, found, kind, local.depth):
                        self.mismatch(local, found, kind, line, "this argument")
                progress = True
            waiting = remaining
            if waiting and not progress:
                progress = self.least_levels(waiting)
        self.metas.typings = waiting
        failed = self.metas.settle_levels()
        if failed is not None:
            left, right = (show(Sort(level), (), tuple(self.level_names)) for level in failed[:2])
            self.fail(line, f"this needs {left} {failed[2]} {right}")

    def least_levels(self, waiting):
        """Fix levels that nothing but lower bounds restrict.

        They decide the types that contain them.  The levels of the types of
        ``waiting`` typings may still get more bounds, so they are left open.
        """
        busy = set()
        for local, _, type_value in waiting:
            kind = self.machine(local).force_type(type_value)
            if isinstance(kind, VSort):
                busy.update(level_unknowns(self.metas.level(kind.level)))
        return self.metas.raise_levels(busy)

    def finish_expression(self, line):
        progress = True
        while self.pending and progress:
            progress = False
            remaining = []
            for item in self.pending:
                local, actual, expected, item_line, what = item
                machine = self.machine(local)
                if self.fits(machine, actual, expected, local.depth):
                    progress = True
                elif not (
                    self.has_metas(machine, actual, local.depth)
                    or self.has_metas(machine, expected, local.depth)
                ):
                    self.mismatch(local, actual, expected, item_line, what)
                else:
                    remaining.append(item)
            self.pending = remaining
            if not progress:
                progress = self.guess() or bool(self.pending) and self.least_levels(self.metas.typings)
        if self.open_holes:
            # What is missing may decide the rest.
            self.solve_levels(line)
            self.collect_goals()
            return
        if self.pending:
            local, actual, expected, item_line, what = self.pending[0]
            self.fail(
                item_line,
                f"cannot decide whether {self.show_value(local, actual)} is "
                f"{self.show_value(local, expected)}; an implicit argument is not determined",
            )
        self.solve_levels(line)

    def collect_goals(self):
        """Describe the places of the current expression that are still to be written."""
        for term, local, goal, line in self.open_holes:
            machine = self.machine(local)
            names = []
            fits = []
            for name, (value, kind) in local.scope.items():
                if name.startswith("%"):
                    continue
                if kind is None:
                    # A case distinction may have given the name a new type.
                    kind = self.kernel.type_of_value(local.ctx, value)
                shown = self.show_value(local, value, False)
                names.append((name, self.show_value(local, kind), None if shown == name else shown))
                if name not in local.erased and self.fits(machine, kind, goal, local.depth, False):
                    fits.append(name)
            found = self.metas.solution(term.ident)
            forced = None if found is None else self.show_value(local, found)
            self.goals.append(Goal(line, self.show_value(local, goal), tuple(names), tuple(fits), forced))

    def require_no_goals(self):
        """Fail with everything that the current declaration still lacks."""
        if not self.goals:
            return
        goals = tuple(sorted(self.goals, key=lambda goal: goal.line))
        self.goals = []
        places = "1 place is" if len(goals) == 1 else f"{len(goals)} places are"
        lines = [f"{places} still to be written"]
        for goal in goals:
            lines.extend(goal.describe())
        raise ElabError("\n  ".join(lines), goals[0].line, goals)

    def guess(self):
        """Settle one waiting equation by a choice that need not be the only one.

        Equal calls are taken to have equal arguments, and if that leads
        nowhere, an unknown function to depend on every place where its
        argument occurs. The equation stays on the list, and the kernel checks
        the finished term, so a wrong guess is an error and never a wrong proof.
        """
        waiting = sorted(self.pending, key=self._vagueness)
        return any(
            self._try_guess(item, abstracting) for abstracting in (False, True) for item in waiting
        )

    def _try_guess(self, item, abstracting):
        local, actual, expected, _, _ = item
        metas = self.metas
        before = (
            list(metas.solutions),
            list(metas.levels),
            list(metas.level_equations),
            list(metas.level_bounds),
            list(metas.scopes),
        )
        self.guessing, self.abstracting = True, abstracting
        try:
            found = self.fits(self.machine(local), actual, expected, local.depth)
        finally:
            self.guessing = self.abstracting = False
        if found and (metas.solutions, metas.levels) != before[:2]:
            return True
        metas.solutions[:], metas.levels[:] = before[:2]
        metas.level_equations[:], metas.level_bounds[:], metas.scopes[:] = before[2:]
        return False

    def _vagueness(self, item):
        """How many sides of a waiting equation have unknowns; fewer say more."""
        local, actual, expected, _, _ = item
        machine = self.machine(local)
        return sum(self.has_metas(machine, side, local.depth) for side in (actual, expected))

    def zonk(self, local, term, depth=None):
        if depth is None:
            depth = local.depth
        machine = self.machine(local)
        if isinstance(term, Meta):
            solution = self.metas.solution(term.ident)
            if solution is None:
                self.fail(
                    self.metas.lines[term.ident],
                    "cannot infer an implicit argument here; make it explicit",
                )
            result = map_levels(machine.quote(solution, depth), self.metas.level)
            if contains_meta(result):
                self.fail(
                    self.metas.lines[term.ident],
                    "cannot infer an implicit argument here; make it explicit",
                )
            return result
        if isinstance(term, App):
            return App(self.zonk(local, term.fn, depth), self.zonk(local, term.arg, depth))
        if isinstance(term, (Const, Sort)):
            return map_levels(term, self.metas.level)
        if isinstance(term, Lam):
            return Lam(
                term.name,
                self.zonk(local, term.domain, depth),
                self.zonk(local, term.body, depth + 1),
            )
        if isinstance(term, Pi):
            return Pi(
                term.name,
                self.zonk(local, term.domain, depth),
                self.zonk(local, term.codomain, depth + 1),
            )
        return term

    def bind(self, local, name, type_value):
        """``local`` with a variable that the current expression binds."""
        first = self.metas.bound_from
        self.metas.bound_from = local.depth if first is None else min(first, local.depth)
        return local.push(name, type_value)

    def resolved(self, local, term, first):
        """``term`` with the solutions of the unknowns from ``first`` on.

        A solution names variables by their place in the context, so under a
        binder it is right only at the depth where it was found. Before the
        binder is closed the solutions therefore have to be written out.
        """
        if len(self.metas.solutions) == first:
            return term
        machine = self.machine(local)

        def go(node, depth):
            if isinstance(node, Meta):
                solution = self.metas.solution(node.ident) if node.ident >= first else None
                return node if solution is None else machine.quote(solution, depth)
            if isinstance(node, App):
                return App(go(node.fn, depth), go(node.arg, depth))
            if isinstance(node, Lam):
                return Lam(node.name, go(node.domain, depth), go(node.body, depth + 1))
            if isinstance(node, Pi):
                return Pi(node.name, go(node.domain, depth), go(node.codomain, depth + 1))
            return node

        return go(term, local.depth)

    # -- whole expressions ---------------------------------------------------

    def leaf(self, local, expression, goal):
        """Elaborate ``expression`` against ``goal`` into a closed-up term.

        The answer is ``None`` when a part of it is still to be written.
        """
        self.begin_expression()
        term = self.check(local, expression, goal)
        self.finish_expression(expression.line)
        if self.open_holes:
            return None
        return self.zonk(local, term)

    def standalone(self, local, expression):
        """Elaborate ``expression`` and return its term and settled type."""
        self.begin_expression()
        term, type_value = self.infer(local, expression)
        self.finish_expression(expression.line)
        if self.open_holes:
            self.require_no_goals()  # what follows depends on this value
        term = self.zonk(local, term)
        return term, self.settle(local, type_value, expression.line)

    def type_leaf(self, local, expression):
        """Elaborate a type; returns its term and universe level."""
        self.begin_expression()
        term, level = self.type_expression(local, expression)
        self.finish_expression(expression.line)
        self.require_no_goals()
        return self.zonk(local, term), self.metas.level(level)

    def settle(self, local, value, line):
        """A value with every metavariable replaced by its solution."""
        term = self.machine(local).quote(value, local.depth)
        if contains_meta(term):
            self.fail(line, "cannot infer the type of this expression; annotate it")
        self.solve_levels(line)
        term = map_levels(term, self.metas.level)
        return self.kernel.machine(local.ctx).evaluate(term, local.env)

    # -- expressions ---------------------------------------------------------

    def infer(self, local, e):
        while isinstance(e, FORMS):
            e = self.list_form(local, e)
        if isinstance(e, SName):
            return self.name(local, e)
        if isinstance(e, SNum):
            return self.numeral(e), VData("Nat", ())
        if isinstance(e, SDone):
            return e.term, e.type_value
        if isinstance(e, SBool):
            return Const("true" if e.value else "false"), VData("Bool", ())
        if isinstance(e, (SCall, SIndex)):
            return self.application(local, e, None)
        if isinstance(e, SBin):
            return self.binary(local, e)
        if isinstance(e, SNot):
            operand = self.check(local, e.operand, VData("Bool", ()))
            return App(Const(self.operator("not", e.line)), operand), VData("Bool", ())
        if isinstance(e, SMinus):
            return self.minus(local, e)
        if isinstance(e, SInvert):
            return self.invert(local, e)
        if isinstance(e, SIf):
            test = self.check(local, e.test, VData("Bool", ()))
            then = self.told(local, test, "true", e.then, None)
            if then is not None:
                type_value = then[1]
                return self.told_apart(local, e, test, then[0], None, type_value), type_value
            then, type_value = self.infer(local, e.then)
            if _asks(e.orelse):
                return self.told_apart(local, e, test, None, then, type_value), type_value
            orelse = self.check(local, e.orelse, type_value)
            carrier = self.machine(local).quote(type_value, local.depth)
            return self.conditional(local, type_value, e.line, [carrier, test, then, orelse]), type_value
        if isinstance(e, SAttr):
            return self.projection(local, e)
        if isinstance(e, SPart):
            return self.part(local, e)
        if isinstance(e, SLambda):
            self.fail(e.line, "the type of a lambda is not known here; pass it where a function is expected")
        if isinstance(e, SHole):
            self.fail(e.line, "what belongs here is not known; write ... where a type is given")
        self.fail(getattr(e, "line", 0), "this expression is outside the checked fragment")

    def check(self, local, e, expected):
        while isinstance(e, FORMS):
            e = self.list_form(local, e)
        machine = self.machine(local)
        if isinstance(e, SHole):
            term = Meta(self.fresh_meta(local, e.line))
            self.open_holes.append((term, local, expected, e.line))
            return term
        if isinstance(e, SLambda):
            if len(e.params) != 1:
                self.fail(e.line, "a checked lambda takes exactly one parameter; nest lambdas")
            function_type = machine.force_type(expected)
            if self._flexible(function_type) is not None:
                function_type = self.some_function_type(local, e.line)
                self.unify(machine, expected, function_type, local.depth)
            if not isinstance(function_type, VPi):
                self.fail(
                    e.line,
                    f"a lambda is given where {self.show_value(local, expected)} is required",
                )
            level = local.depth
            first = len(self.metas.solutions)
            domain, parameter = machine.quote(function_type.domain, level), function_type.domain
            if first:
                # The kernel reads the context too, and it knows no unknowns.
                domain = map_levels(domain, self.metas.level)
                parameter = machine.evaluate(domain, local.env)
            inner = self.bind(local, e.params[0], parameter)
            body = self.check(
                inner, e.body, machine.apply_closure(function_type.closure, var(level))
            )
            body = self.resolved(inner, body, first)
            return Lam(e.params[0], domain, body)
        if isinstance(e, SIf):
            test = self.check(local, e.test, VData("Bool", ()))
            if _asks(e.then) or _asks(e.orelse):
                return self.told_apart(local, e, test, None, None, expected)
            then = self.check(local, e.then, expected)
            orelse = self.check(local, e.orelse, expected)
            carrier = machine.quote(expected, local.depth)
            return self.conditional(local, expected, e.line, [carrier, test, then, orelse])
        if self._is_special(local, e, "rewrite"):
            return self.rewrite(local, e, expected)
        if self._is_special(local, e, "linear"):
            return self.linear(local, e, expected)
        if self._is_special(local, e, "follows"):
            return self.follows(local, e, expected)
        if self._is_special(local, e, "given"):
            return self.given(local, e, expected)
        if isinstance(e, (SCall, SIndex)):
            term, type_value = self.application(local, e, expected)
            self.constrain(local, type_value, expected, e.line)
            return term
        term, type_value = self.infer(local, e)
        if isinstance(e, SNum) and self._is_integer(local, expected):
            return App(Const("nonneg"), term)
        self.constrain(local, type_value, expected, e.line)
        return term

    def solved(self, local, term):
        """``term`` with everything that is known of its unknowns by now."""
        return map_levels(self.resolved(local, term, 0), self.metas.level)

    def told(self, local, test, name, e, expected):
        """``e`` where the condition ``test`` is known to be ``name``.

        Returns the term, which has one more variable for the fact, and its
        type, or ``None`` when ``e`` does not ask for facts.
        """
        if self.module == self.session.prelude_module or not _asks(e):
            return None
        test = self.solved(local, test)
        if contains_meta(test):
            return None
        prelude = self.session.prelude_module
        fact = apps(Const(f"{prelude}.Eq", (0,)), [Const("Bool"), test, Const(name)])
        same = self.machine(local).evaluate(fact, local.env)
        first = len(self.metas.solutions)
        inner = local.push("_case", same, visible=False)
        scope = dict(inner.scope)
        scope[f"%case{local.depth}"] = (var(local.depth), same)
        inner = inner.with_scope(inner.ctx, scope)
        if expected is None:
            term, type_value = self.infer(inner, e)
            carrier = self.resolved(inner, self.machine(inner).quote(type_value, inner.depth), first)
            if uses_last(carrier):
                self.fail(e.line, "the type of this depends on the condition; annotate the value")
            type_value = self.machine(local).evaluate(raised(carrier, -1), local.env)
        else:
            term, type_value = self.check(inner, e, expected), expected
        return self.resolved(inner, term, first), type_value

    def told_apart(self, local, e, test, then, plain, type_value):
        """A conditional expression whose cases may use the condition.

        ``then`` is the first case over the fact and ``plain`` the first case
        without it, if either was read already.
        """
        cases = []
        for name, case, read in (("true", e.then, then), ("false", e.orelse, None)):
            if read is None and not (name == "true" and plain is not None):
                found = self.told(local, test, name, case, type_value)
                read = found[0] if found else raised(self.check(local, case, type_value), 1)
            cases.append(raised(plain, 1) if read is None else read)
        carrier = self.machine(local).quote(type_value, local.depth)
        if not any(uses_last(case) for case in cases):
            return self.conditional(local, type_value, e.line, [carrier, test, *(raised(case, -1) for case in cases)])
        return self.by_cases(local, type_value, carrier, test, cases)

    def by_cases(self, local, type_value, carrier, test, cases):
        prelude = self.session.prelude_module
        level = self.metas.fresh_level()
        self.metas.typings.append((local, type_value, VSort(level)))
        branches = [
            Lam("_case", apps(Const(f"{prelude}.Eq", (0,)), [Const("Bool"), test, Const(name)]), case)
            for name, case in zip(("true", "false"), cases)
        ]
        return apps(Const(f"{prelude}.decided", (level,)), [carrier, test, *branches])

    def some_function_type(self, local, line):
        """A function type of which nothing is known yet, for a lambda."""
        parts = []
        for _ in range(2):
            ident = self.fresh_meta(local, line)
            self.metas.kinds[ident] = VSort(self.metas.fresh_level())
            self.metas.typings.append((local, VNeutral(HMeta(ident), ()), self.metas.kinds[ident]))
            parts.append(Meta(ident))
        return self.machine(local).evaluate(Pi("x", *parts), local.env)

    def in_type(self, action, *args):
        """Run ``action`` on source that only the checker reads."""
        self.type_depth += 1
        try:
            return action(*args)
        finally:
            self.type_depth -= 1

    def require_present(self, local, name, line):
        """Reject a type parameter used where Python needs its value.

        Python calls ``f(e)`` without the type parameters of ``f``, so inside
        ``f`` such a name is a ``TypeVar``, not the value the logic gives it.
        A parameter that stands for a type or a family has no value to lose.
        """
        if self.type_depth or name not in local.erased:
            return
        value, type_value = local.scope[name]
        if type_value is None:
            type_value = self.kernel.type_of_value(local.ctx, value)
        machine = self.machine(local)
        type_value = machine.force_type(type_value)
        depth = local.depth
        while isinstance(type_value, VPi):
            type_value = machine.force(machine.apply_closure(type_value.closure, var(depth)))
            depth += 1
        if not isinstance(type_value, VSort):
            self.fail(
                line,
                f"{name} is a type parameter and has no value when Python runs; "
                f"make it an ordinary parameter",
            )

    def type_expression(self, local, e):
        term, type_value = self.in_type(self.infer, local, e)
        sort = self.machine(local).force(type_value)
        if not isinstance(sort, VSort):
            self.fail(e.line, f"a type is required but this has type {self.show_value(local, sort)}")
        return term, sort.level

    def numeral(self, e):
        return NatLit(e.value)

    def name(self, local, e):
        entry = local.scope.get(e.name)
        if entry is not None:
            self.require_present(local, e.name, e.line)
            value, type_value = entry
            if type_value is None:
                type_value = self.kernel.type_of_value(local.ctx, value)
            return self.machine(local).quote(value, local.depth), type_value
        entry = self.lookup(e)
        if entry.kind == "sort":
            return Sort(entry.level), VSort(entry.level + 1)
        if entry.special == "Level":
            self.fail(e.line, "Level only declares a level parameter: [u: Level]")
        if entry.kind in ("data", "alias"):
            if any(entry.implicit):
                self.fail(e.line, f"{e.name} has implicit parameters; apply it with [...]")
            return self.constant_at(entry.name, e.line)
        if entry.kind == "constructor":
            if entry.explicit != 1:
                hint = f"write {e.name}()" if entry.explicit == 0 else "wrap it in a lambda"
                self.fail(e.line, f"constructor {e.name} is not a value by itself; {hint}")
            return self.apply_slots(
                local, *self.constant_at(entry.name, e.line),
                [("meta", None)] * entry.leading, None, e.line,
            )
        if entry.kind == "function":
            if entry.callable and entry.explicit != 1:
                hint = f"write {e.name}()" if entry.explicit == 0 else "wrap it in a lambda"
                self.fail(e.line, f"function {e.name} is not a value by itself; {hint}")
            return self.apply_slots(
                local, *self.constant_at(entry.name, e.line),
                [("meta", None)] * entry.leading, None, e.line,
            )
        self.fail(e.line, f"{e.name} cannot be used as a value")

    def projection(self, local, e):
        """``value.field``: a call of the function ``project`` declared."""
        term, type_value = self.infer(local, e.base)
        machine = self.machine(local)
        type_value = machine.force_type(type_value)
        if not isinstance(type_value, VData):
            self.fail(
                e.line,
                f"{self.show_value(local, type_value)} has no field {e.name}; "
                f"only a declared family has fields",
            )
        family = type_value.name
        entry = self.session.projections.get((family, e.name))
        if entry is None:
            entry = Missing(f"{self._short(family)} has no field {e.name}")
        if isinstance(entry, Missing):
            self.fail(e.line, entry.reason)
        result = self.const_type(entry, type_value.levels)
        for argument in type_value.args + (machine.evaluate(term, local.env),):
            result = machine.apply_closure(machine.force(result).closure, argument)
        arguments = [machine.quote(argument, local.depth) for argument in type_value.args]
        return apps(Const(entry, type_value.levels), arguments + [term]), result

    # -- application ---------------------------------------------------------

    def application(self, local, e, expected):
        if isinstance(e, SCall):
            head, args, style = e.fn, e.args, "call"
        else:
            head, args, style = e.base, e.args, "index"
        given = None
        if (
            style == "call"
            and isinstance(head, SIndex)
            and isinstance(head.base, SName)
            and head.base.name not in local.scope
        ):
            entry = self.scope.get(head.base.name)
            if entry is not None and entry.kind == "constructor":
                given = head.args
                head = head.base
        if not (isinstance(head, SName) and head.name not in local.scope):
            if style != "call":
                term, type_value = self.infer(local, head)
                base = SDone(term, type_value, e.line)
                if self._is_list(local, type_value) or self._is(local, type_value, "str"):
                    return self.item(local, base, e)
                kind = self.machine(local).force(type_value)
                if isinstance(kind, VData) and kind.name.startswith("tuple"):
                    if len(args) != 1 or not isinstance(args[0], SNum) or args[0].value >= len(kind.args):
                        self.fail(e.line, f"a tuple of {len(kind.args)} items is read at a number below that")
                    return self.part(local, SPart(base, args[0].value, len(kind.args), e.line))
            if style != "call":
                self.fail(e.line, "only a declared type or constructor takes [...]")
            if len(args) != 1:
                self.fail(e.line, "a function value is called with exactly one argument")
            term, type_value = self.infer(local, head)
            return self.apply_explicit(local, term, type_value, args[0], e.line)
        entry = self.lookup(head)
        name = head.name
        if entry.name == "tuple2" and name == "tuple":
            if len(args) not in TUPLES or style != "index":
                self.fail(e.line, f"a tuple type is written tuple[A, B], with {TUPLES[0]} to {TUPLES[-1]} items")
            entry = LIST_SCOPE[f"tuple{len(args)}"]
        if entry.name == f"{LISTS}.length" and name == "len" and len(args) == 1:
            base = SDone(*self.infer(local, args[0]), e.line)
            if self._is(local, base.type_value, "str"):
                entry = self.hidden("%size")
            e = SCall(head, (base,), e.line)
            args = e.args
        if style == "call" and entry.kind in ("constructor", "function"):
            args = self.arguments(entry, e)
        if entry.kind == "special":
            return self.special(local, entry, e, args, style)
        if entry.kind == "sort":
            if name != "Type" or style != "index" or len(args) != 1:
                self.fail(e.line, f"{name} takes no arguments; a universe is written Type[u]")
            level = self.level_expression(local, args[0])
            return Sort(level), VSort(level_add(level, 1))
        levels = None
        if entry.kind in ("data", "alias"):
            if style != "index":
                self.fail(e.line, f"{name} is a type; apply it as {name}[...]")
            flags = entry.implicit
            explicit = len(flags) - sum(1 for flag in flags if flag)
            levels, args = self.family_arguments(local, entry, args, explicit)
            # A family with only its first arguments is a function of the others.
            if len(args) > explicit or (len(args) < explicit and entry.kind == "alias"):
                self.fail(
                    e.line, f"{name} takes {explicit} arguments but {len(args)} are given"
                )
            slots = []
            remaining = list(args)
            for flag in flags:
                if not (flag or remaining):
                    break
                slots.append(("meta", None) if flag else ("type", remaining.pop(0)))
        elif entry.kind == "constructor":
            if style != "call":
                self.fail(e.line, f"{name}[...] must be called: {name}[...](...)")
            if len(args) != entry.explicit:
                self.fail(e.line, f"{name} takes {entry.explicit} arguments but {len(args)} are given")
            slots = [("meta", None)] * entry.leading
            if given is not None:
                levels, given = self.family_arguments(local, entry, given, len(entry.positions))
                if len(given) != len(entry.positions):
                    self.fail(e.line, f"{name} has {len(entry.positions)} type parameters")
                for index, argument in enumerate(given):
                    slots[entry.positions[index]] = ("type", argument)
            slots = slots + [("arg", argument) for argument in args]
        elif entry.kind == "function":
            if style != "call":
                self.fail(e.line, f"{name} is a function; call it as {name}(...)")
            if not entry.callable:
                self.fail(e.line, f"{name} is a constant, not a function")
            if len(args) != entry.explicit:
                self.fail(e.line, f"{name} takes {entry.explicit} arguments but {len(args)} are given")
            slots = [("meta", None)] * entry.leading + [("arg", argument) for argument in args]
        else:
            self.fail(e.line, f"{name} cannot be applied")
        return self.apply_slots(
            local, *self.constant_at(entry.name, e.line, levels), slots, expected, e.line
        )

    def item(self, local, base, e):
        """``xs[i]``, where ``i`` has to be shown to be below ``len(xs)``."""
        line = e.line
        if len(e.args) != 1:
            self.fail(line, "a list takes one index")
        natural = VData("Nat", ())
        index = SDone(self.check(local, e.args[0], natural), natural, line)
        text = self._is(local, base.type_value, "str")
        size, _ = self.infer(local, SCall(SName("%size" if text else "%length", line), (base,), line))
        inside = apps(Const(self.operator("<", line)), [index.term, size])
        proof, goal = self.shown(local, inside, line)
        if proof is None:
            self.fail(
                line,
                f"this index must be shown to be below the length; "
                f"test it with if or assert first",
            )
        return self.application(
            local, SCall(SName("%letter" if text else "%item", line), (base, index, SDone(proof, goal, line)), line), None
        )

    def shown(self, local, truth, line):
        """A proof that ``truth``, a term, is true by what is known here, or ``None``."""
        goal = self.machine(local).evaluate(
            apps(Const(f"{self.session.prelude_module}.Eq", (0,)), [Const("Bool"), truth, Const("true")]),
            local.env,
        )
        call = SCall(SName("%linear", line), self.equations(local, line), line)
        try:
            return self.linear(local, call, goal), goal
        except ElabError:
            return None, goal

    def arguments(self, entry, call):
        """The arguments of ``call`` in the order of the parameters."""
        args = call.args
        if len(args) == entry.explicit and not isinstance(args[-1] if args else None, SKeyword):
            return args
        name = call.fn.name if isinstance(call.fn, SName) else "this"
        places = [None] * entry.explicit
        for position, argument in enumerate(args):
            if isinstance(argument, SKeyword):
                if argument.name not in entry.names:
                    self.fail(call.line, f"{name} has no parameter {argument.name}")
                position = entry.names.index(argument.name)
                if places[position] is not None:
                    self.fail(call.line, f"{name} gets {argument.name} twice")
                argument = argument.value
            if position < entry.explicit:
                places[position] = argument
        if len(args) <= entry.explicit:
            for position, default in enumerate(entry.defaults):
                if places[position] is None:
                    places[position] = default
            if None not in places:
                return tuple(places)
            if entry.names and any(isinstance(argument, SKeyword) for argument in args):
                self.fail(call.line, f"{name} needs {entry.names[places.index(None)]}")
        return args

    def apply_explicit(self, local, term, type_value, argument, line):
        machine = self.machine(local)
        function_type = machine.force_type(type_value)
        if not isinstance(function_type, VPi):
            self.fail(line, f"this is called but has type {self.show_value(local, function_type)}")
        argument_term = self.check(local, argument, function_type.domain)
        result = machine.apply_closure(
            function_type.closure, machine.evaluate(argument_term, local.env)
        )
        return App(term, argument_term), result

    def apply_slots(self, local, term, type_value, slots, expected, line):
        """Apply a global to its slots.

        A slot is implicit (``meta``), a value Python computes (``arg``) or
        an argument written inside ``[...]``, which Python erases (``type``).
        """
        machine = self.machine(local)
        idents = []
        preview = type_value
        for _ in slots:
            preview = machine.force(preview)
            if not isinstance(preview, VPi):
                self.fail(line, "too many arguments")
            ident = self.fresh_meta(local, line)
            idents.append(ident)
            self.metas.kinds[ident] = preview.domain
            self.metas.typings.append((local, VNeutral(HMeta(ident), ()), preview.domain))
            preview = machine.apply_closure(preview.closure, VNeutral(HMeta(ident), ()))
        if expected is not None and slots:
            # Read implicit arguments off the expected type before the explicit
            # arguments are elaborated.  A failure here is reported below, by
            # the caller, against the real result type.
            self.fits(machine, preview, expected, local.depth)
        for index, (kind, argument) in enumerate(slots):
            type_value = machine.force_type(type_value)
            ident = idents[index]
            if kind == "meta":
                argument_term = Meta(ident)
                argument_value = VNeutral(HMeta(ident), ())
            else:
                if kind == "type":
                    argument_term = self.in_type(self.check, local, argument, type_value.domain)
                else:
                    argument_term = self.check(local, argument, type_value.domain)
                if (
                    isinstance(argument_term, App)
                    and self.metas.solutions[ident] is None
                    and not uses_last(type_value.closure.body)
                ):
                    # No type depends on this argument, so nothing needs its value,
                    # and ``check`` has settled the levels in it.
                    self.metas.ignored.add(ident)
                    term = App(term, argument_term)
                    type_value = machine.apply_closure(type_value.closure, UNUSED)
                    continue
                argument_value = machine.evaluate(argument_term, local.env)
                # The expected type may already have tied this slot to another
                # metavariable, which the argument then determines.  A clash
                # is reported by the caller against the result type.
                if self.metas.solutions[ident] is None and not contains_meta(argument_term):
                    # The normal form of a proof can be far larger than the proof,
                    # so nothing here or in ``solve_levels`` asks for it.
                    self.metas.solutions[ident] = argument_value
                    self.metas.terms[ident] = argument_term
                else:
                    self.unify(machine, VNeutral(HMeta(ident), ()), argument_value, local.depth)
            term = App(term, argument_term)
            type_value = machine.apply_closure(type_value.closure, argument_value)
        return term, type_value

    def special(self, local, entry, e, args, style):
        machine = self.machine(local)
        if entry.special == "Fn":
            if style != "index" or len(args) < 2:
                self.fail(e.line, "a function type is written Fn[A, B]")
            domains = []
            level = 0
            current = local
            for argument in args[:-1]:
                domain, domain_level = self.type_expression(current, argument)
                domains.append(domain)
                level = level_max(level, domain_level)
                current = current.push(
                    "_", self.machine(current).evaluate(domain, current.env), visible=False
                )
            result, result_level = self.type_expression(current, args[-1])
            for domain in reversed(domains):
                result = Pi("_", domain, result)
            return result, VSort(level_max(level, result_level))
        if entry.special == "Pi":
            if (
                style != "index"
                or len(args) != 2
                or not isinstance(args[1], SLambda)
                or len(args[1].params) != 1
            ):
                self.fail(e.line, "a dependent function type is written Pi[A, lambda x: B]")
            domain, domain_level = self.type_expression(local, args[0])
            parameter = args[1].params[0]
            inner = self.bind(local, parameter, machine.evaluate(domain, local.env))
            first = len(self.metas.solutions)
            codomain, codomain_level = self.type_expression(inner, args[1].body)
            codomain = self.resolved(inner, codomain, first)
            return Pi(parameter, domain, codomain), VSort(level_max(domain_level, codomain_level))
        if entry.special == "impossible":
            self.fail(e.line, "impossible(...) is written as a whole statement: return impossible(x)")
        if entry.special in ("rewrite", "linear", "follows", "given"):
            self.fail(
                e.line,
                f"the type {entry.special}(...) must have is not known here; return it directly",
            )
        self.fail(e.line, f"{entry.special} cannot be used in an expression")

    def rewrite(self, local, e, expected):
        """``rewrite(e, v)`` for ``e: Eq[x, y]`` proves a goal about ``x``.

        ``v`` proves the goal with every occurrence of ``x`` replaced by
        ``y``.  The result is an ordinary use of the prelude's ``subst``, so
        the kernel has no rule for rewriting and rechecks the motive.
        """
        if len(e.args) != 2:
            self.fail(e.line, "rewrite takes an equation and a value: rewrite(e, v)")
        equation, value = e.args
        prelude = self.session.prelude_module
        equation_term, equation_type = self.infer(local, equation)
        equation_type = self.machine(local).force(self.settle(local, equation_type, e.line))
        if not (isinstance(equation_type, VData) and equation_type.name == f"{prelude}.Eq"):
            self.fail(
                e.line,
                f"rewrite needs an equation but this has type "
                f"{self.show_value(local, equation_type)}",
            )
        carrier, left, right = equation_type.args
        goal = self.settle(local, expected, e.line)
        level = local.depth
        body, changed = self.abstract(local, goal, left, level, {}, level + 1)
        if not changed:
            self.fail(
                e.line,
                f"rewrite finds no {self.show_value(local, left)} in "
                f"{self.show_value(local, goal)}",
            )
        machine = self.machine(local)
        value_term = self.check(local, value, machine.evaluate(body, local.env + (right,)))
        universes = equation_type.levels + (self.kernel.sort_of_value(local.ctx, goal),)
        carrier, left, right = (machine.quote(item, level) for item in (carrier, left, right))
        backwards = apps(Const(f"{prelude}.sym", equation_type.levels), [carrier, left, right, equation_term])
        motive = Lam("_", carrier, body)
        return apps(
            Const(f"{prelude}.subst", universes), [carrier, right, left, motive, backwards, value_term]
        )

    def follows(self, local, e, expected):
        """``follows(e1, e2, lemma)`` proves an equation from others.

        A fact is an equation or a function that proves one, by its name.
        """
        goal = self.settle(local, expected, e.line)
        proof = equal_search.EqualProof(self.kernel, local.ctx)
        facts = []
        for argument in e.args:
            term = self.lemma(local, argument)
            if term is None:
                term, type_value = self.infer(local, argument)
                type_value = self.settle(local, type_value, e.line)
                term = self.zonk(local, term)
            else:
                type_value = self.const_type(term.name, term.levels)
            facts.append((term, type_value))
        try:
            for term, type_value in facts:
                if not proof.add_fact(term, type_value):
                    self.fail(e.line, f"{self.show_value(local, type_value)} is not an equation")
            for term, type_value in self.case_facts(local):
                proof.add_fact(term, type_value)
            return self.keeping(local, proof.prove(goal), facts)
        except equal_search.NoProof as reason:
            self.fail(
                e.line, f"these equations do not prove {self.show_value(local, goal)}: {reason}"
            )

    def lemma(self, local, e):
        """The function that ``e`` names, for use at any arguments, or ``None``."""
        if not isinstance(e, SName) or e.name in local.scope or e.name in self.assigned:
            return None
        entry = self.lookup(e)
        if entry.kind != "function":
            return None
        info = self.sig.info(entry.name)
        return Const(entry.name, (0,) * info.nlevels if info.complete else own_levels(info.nlevels))

    def linear(self, local, e, expected):
        """``linear(h1, h2)`` proves a goal that follows by linear arithmetic.

        The result is an ordinary use of the theorems in ``pcc.proof.linear``.
        """
        machine = self.kernel.machine(local.ctx)
        facts = []
        for argument in e.args:
            term, type_value = self.infer(local, argument)
            type_value = self.settle(local, type_value, e.line)
            facts.append((self.zonk(local, term), type_value))
        goal = self.settle(local, expected, e.line)
        cases = self.case_facts(local)
        attempts = [(facts, False), (facts + cases, False)] if cases else [(facts, False)]
        while attempts:
            known, multiply = attempts.pop(0)
            proof = LinearProof(
                machine, local.depth, lambda value: self.show_value(local, value), multiply
            )
            for index, (term, type_value) in enumerate(known):
                if not proof.add_fact(term, type_value) and index < len(facts):
                    proof.ignored.append(self.show_value(local, type_value))
            try:
                return self.keeping(local, proof.prove(goal), facts)
            except NoProof as failed:
                reason = failed
            if proof.settle_differences():
                try:
                    return self.keeping(local, proof.prove(goal), facts)
                except NoProof as failed:
                    reason = failed
            if proof.products and not multiply and RING + "worth" in self.sig.functions:
                attempts.append((known, True))
        self.fail(
            e.line, f"linear arithmetic does not prove {self.show_value(local, goal)}: {reason}"
        )

    def keeping(self, local, proof, facts):
        """``proof``, where facts that it did not use still count as computed.

        Python computes every argument of ``linear`` and ``follows``, so a
        recursive call among them has to end even if nothing needs it.
        """
        current = self.kernel.declaring
        for term, type_value in facts:
            if any(mentions_const(term, name) for name in current):
                domain = self.kernel.machine(local.ctx).quote(type_value, local.depth)
                proof = App(Lam("_", domain, raised(proof, 1)), term)
        return proof

    def given(self, local, e, expected):
        """``given()``: what an ``if`` around it or a ``while`` above it says."""
        if e.args:
            self.fail(e.line, "given() takes nothing")
        goal = self.settle(local, expected, e.line)
        facts = self.case_facts(local)
        machine = self.kernel.machine(local.ctx)
        for term, type_value in reversed(facts):
            if machine.conv(type_value, goal, local.depth):
                return term
        known = ", ".join(self.show_value(local, type_value) for _, type_value in facts)
        self.fail(
            e.line, f"no condition says {self.show_value(local, goal)}; known here: {known or 'none'}"
        )

    def case_facts(self, local):
        """What the conditions around the current place say, as terms and types."""
        machine = self.kernel.machine(local.ctx)
        return [
            (machine.quote(value, local.depth), self.kernel.type_of_value(local.ctx, value))
            for name, (value, _) in local.scope.items()
            if name.startswith("%case")
        ]

    # -- operators -----------------------------------------------------------

    def operator(self, symbol, line):
        name = self.session.operators.get(symbol)
        if name is None:
            self.fail(line, f"the operator '{symbol}' is not available before the prelude defines it")
        return name

    def _is_integer(self, local, type_value):
        type_value = self.machine(local).force(type_value)
        return isinstance(type_value, VData) and type_value.name == "Int"

    def _integers(self, local, e):
        """Both operands of ``e`` as integers, or ``None`` when neither is one.

        A natural number next to an integer is read as that integer: Python
        has one type for both.
        """
        if (INTEGER + "int_eq") not in self.sig.functions or e.op in ("and", "or"):
            return None
        operands = []
        found = False
        for operand in (e.left, e.right):
            if isinstance(operand, SNum):
                operands.append((self.numeral(operand), VData("Nat", ()), operand))
                continue
            if isinstance(operand, SCall) and isinstance(operand.fn, SName):
                entry = self.scope.get(operand.fn.name)
                if operand.fn.name not in local.scope and entry and entry.kind == "special":
                    return None
            term, type_value = self.infer(local, operand)
            found = found or self._is_integer(local, type_value)
            operands.append((term, type_value, operand))
        if not found:
            return operands, False
        terms = []
        for term, type_value, operand in operands:
            if self._is_integer(local, type_value):
                terms.append(term)
            else:
                self.constrain(local, type_value, VData("Nat", ()), operand.line)
                terms.append(App(Const("nonneg"), term))
        return terms, True

    def minus(self, local, e):
        """``-e``, always an integer."""
        integer = VData("Int", ())
        if isinstance(e.operand, SNum):
            value = e.operand.value
            if value == 0:
                return App(Const("nonneg"), NatLit(0)), integer
            return App(Const("negsuc"), NatLit(value - 1)), integer
        if (INTEGER + "int_neg") not in self.sig.functions:
            self.fail(e.line, "-n is an integer; import Int from pcc.proof.runtime to use it")
        term, type_value = self.infer(local, e.operand)
        if not self._is_integer(local, type_value):
            self.constrain(local, type_value, VData("Nat", ()), e.line)
            term = App(Const("nonneg"), term)
        return App(Const(INTEGER + "int_neg"), term), integer

    def invert(self, local, e):
        """``~i``, the natural number ``-i - 1``, where ``i`` is known to be negative."""
        machine = self.machine(local)
        value = machine.force(machine.evaluate(self.check(local, e.operand, VData("Int", ())), local.env))
        if not (isinstance(value, VCon) and value.name == "negsuc"):
            self.fail(
                e.line, "~i is checked only where i is known to be negative; match on it first"
            )
        return machine.quote(value.args[0], local.depth), VData("Nat", ())

    def binary(self, local, e):
        nat = VData("Nat", ())
        boolean = VData("Bool", ())
        op = e.op
        if op in ("+", "+=") and not isinstance(e.left, (SNum, SHole)):
            left, left_type = self.infer(local, e.left)
            left = SDone(left, left_type, e.line)
            if self._is(local, left_type, "str"):
                return self.application(local, SCall(SName("%joined", e.line), (left, e.right), e.line), None)
            if self._is_list(local, left_type):
                if op == "+=":
                    self.fail(e.line, "xs += ys changes a list that others may share; write xs = xs + ys")
                return self.application(local, SCall(SName("%append", e.line), (left, e.right), e.line), None)
            e = SBin("+", left, e.right, e.line)
        if op == "+=":
            op = "+"
            e = SBin("+", e.left, e.right, e.line)
        if op in ("==", "!=") and not isinstance(e.left, (SNum, SHole)):
            left, left_type = self.infer(local, e.left)
            left = SDone(left, left_type, e.line)
            for kind, name in (("str", "%same_text"), ("list", "%same")):
                if self._is(local, left_type, kind):
                    call = SCall(SName(name, e.line), (left, e.right), e.line)
                    term, _ = self.application(local, call, None)
                    return (App(Const(self.operator("not", e.line)), term) if op == "!=" else term), boolean
            e = SBin(op, left, e.right, e.line)
        read = self._integers(local, e)
        if read is not None and read[1]:
            if op not in INTEGER_FUNCTIONS:
                self.fail(e.line, f"{op} is checked only on natural numbers")
            left, right = read[0]
            if op in (">", ">="):
                left, right = right, left
            term = apps(Const(INTEGER + INTEGER_FUNCTIONS[op]), [left, right])
            if op == "!=":
                term = App(Const(self.operator("not", e.line)), term)
            return term, VData("Int", ()) if op in ("+", "-", "*") else boolean
        if read is not None:
            # Both operands are elaborated; do not repeat that at every level.
            (left, left_type, _), (right, right_type, _) = read[0]
            e = SBin(op, SDone(left, left_type, e.left.line), e.right if op == "-" else
                     SDone(right, right_type, e.right.line), e.line)
        if op in ("//", "%"):
            left = self.check(local, e.left, nat)
            right = self.check(local, e.right, nat)
            self.require_nonzero(local, right, e)
            entry = self.hidden("%div" if op == "//" else "%mod")
            return apps(Const(entry.name), [left, right]), nat
        if op in ("+", "*"):
            left = self.check(local, e.left, nat)
            right = self.check(local, e.right, nat)
            return apps(Const(self.operator(op, e.line)), [left, right]), nat
        if op == "-":
            machine = self.machine(local)
            left = self.check(local, e.left, nat)
            if not isinstance(e.right, SNum):
                return self.difference(local, left, self.check(local, e.right, nat), e), nat
            value = machine.evaluate(left, local.env)
            number = machine.literal(value)
            if number is not None and number >= e.right.value:
                return NatLit(number - e.right.value), nat
            for _ in range(e.right.value):
                value = machine.force(value)
                if not (isinstance(value, VCon) and value.name == "suc" and len(value.args) == 1):
                    return self.difference(local, left, NatLit(e.right.value), e), nat
                value = value.args[0]
            return machine.quote(value, local.depth), nat
        if op in ("<", "<=", ">", ">="):
            left = self.check(local, e.left, nat)
            right = self.check(local, e.right, nat)
            if op in (">", ">="):
                left, right = right, left
            symbol = "<" if op in ("<", ">") else "<="
            return apps(Const(self.operator(symbol, e.line)), [left, right]), boolean
        if op in ("==", "!="):
            left = self.check(local, e.left, nat)
            right = self.check(local, e.right, nat)
            term = apps(Const(self.operator("==", e.line)), [left, right])
            if op == "!=":
                term = App(Const(self.operator("not", e.line)), term)
            return term, boolean
        if op in ("and", "or"):
            left = self.check(local, e.left, boolean)
            # Python reads the right side only when the left one leaves it open.
            right = self.told(local, left, "true" if op == "and" else "false", e.right, boolean)
            if right is not None:
                term, _ = right
                if uses_last(term):
                    cases = [term, Const("false")] if op == "and" else [Const("true"), term]
                    term = self.by_cases(local, boolean, Const("Bool"), left, cases)
                else:
                    term = raised(term, -1)
                return apps(Const(self.operator(op, e.line)), [left, term]), boolean
            right = self.check(local, e.right, boolean)
            return apps(Const(self.operator(op, e.line)), [left, right]), boolean
        self.fail(e.line, f"operator {op} is outside the checked fragment")

    def difference(self, local, left, right, e):
        """``left - right``, which is a natural number only if ``left`` is not smaller."""
        left, right = self.solved(local, left), self.solved(local, right)
        if not (contains_meta(left) or contains_meta(right)):
            enough = apps(Const(self.operator("<=", e.line)), [right, left])
            if self.shown(local, enough, e.line)[0] is not None:
                return apps(Const(f"{self.session.prelude_module}.monus"), [left, right])
        shown = _brief(left, local, "the left side"), _brief(right, local, "the right side")
        self.fail(
            e.line,
            f"{shown[0]} - {shown[1]} is checked only where {shown[0]} is known to be at least "
            f"{shown[1]}; test it first or use monus",
        )

    def require_nonzero(self, local, divisor, e):
        """Python raises for a zero divisor, so there must not be one."""
        divisor = self.solved(local, divisor)
        machine = self.machine(local)
        value = machine.force(machine.evaluate(divisor, local.env))
        if isinstance(value, VCon) and value.name == "suc":
            return
        if not (isinstance(value, VCon) or contains_meta(divisor)):
            positive = apps(Const(self.operator("<", e.line)), [NatLit(0), divisor])
            if self.shown(local, positive, e.line)[0] is not None:
                return
        self.fail(
            e.line,
            f"{_brief(divisor, local, 'the divisor')} must be shown not to be 0; test it with if or assert first",
        )

    def equations(self, local, line):
        """The names around the current place that prove equations of numbers or truth values."""
        machine = self.kernel.machine(local.ctx)
        found = []
        for name, (value, type_value) in local.scope.items():
            if name.startswith("%") or name in local.erased:
                continue
            if type_value is None:
                type_value = self.kernel.type_of_value(local.ctx, value)
            type_value = machine.force(type_value)
            if isinstance(type_value, VData) and type_value.name == f"{self.session.prelude_module}.Eq":
                carrier = machine.force(type_value.args[0])
                if isinstance(carrier, VData) and carrier.name in ("Nat", "Bool"):
                    found.append(SName(name, line))
        return tuple(found)

    def refute(self, local, goal, node):
        """The end of a path that nothing may reach: its facts must clash."""
        line = node.line
        facts = self.equations(local, line)
        linear = SCall(SName("%linear", line), facts, line)
        try:
            return self.leaf(local, SCall(SName("%absurd", line), (linear,), line), goal)
        except ElabError as error:
            first = error
        follows = SCall(SName("%true_is_not_false", line), (SCall(SName("%follows", line), facts, line),), line)
        try:
            return self.leaf(local, SCall(SName("%absurd", line), (follows,), line), goal)
        except ElabError:
            shown = "to hold" if node.what == "assertion" else "never to be reached"
            first.message = f"this {node.what} is not shown {shown}: {first.message}"
            raise first from None

    # -- statements and case trees -------------------------------------------

    def body(self, local, statements, goal, line):
        if not statements:
            self.fail(line, "this path does not return a value")
        first = statements[0]
        rest = statements[1:]
        if isinstance(first, SUnpack):
            return self.body(self.unpack(local, first), rest, goal, line)
        if isinstance(first, SRemember):
            term, type_value = self.standalone(local, first.value)
            scope = dict(local.scope)
            machine = self.kernel.machine(local.ctx)
            scope[first.name] = (machine.evaluate(term, local.env), type_value)
            motive = machine.quote(goal, local.depth + 1)
            inner = local.with_scope(local.ctx, scope).push("_let", type_value, visible=False)
            return With(term, motive, self.body(inner, rest, goal, line), ())
        if isinstance(first, (SFor, SWhile)):
            return self.loop(local, first, rest, goal)
        if isinstance(first, (SReturn, SNext, SStay, SBreak, SContinue)):
            if rest:
                self.fail(rest[0].line, "this statement can never run")
            self.paths += 1
            if self.paths > PATH_LIMIT:
                self.fail(first.line, f"this function has more than {PATH_LIMIT} paths; "
                                      f"move a part of it into a function of its own")
            if isinstance(first, SReturn) and self._is_special(local, first.value, "impossible"):
                return self.impossible(local, first.value)
            if self.frame is not None or not isinstance(first, SReturn):
                return self.round_end(local, first, goal)
            return Leaf(self.leaf(local, first.value, goal))
        if isinstance(first, SRefute):
            return Leaf(self.refute(local, goal, first))
        if isinstance(first, SLet):
            return self.let(local, first, rest, goal)
        if isinstance(first, SMatch):
            if rest and closes((first,)):
                self.fail(rest[0].line, "this statement can never run")
            return self.joined_if_long(local, first, rest, goal) or self.match(local, first, goal, rest)
        if isinstance(first, SIfStmt):
            if rest and closes((first,)):
                self.fail(rest[0].line, "this statement can never run")
            if not first.orelse and not rest:
                self.fail(first.line, "the false branch of this if does not return a value")
            joined = self.joined_if_long(local, first, rest, goal)
            if joined is not None:
                return joined
            as_match = SMatch(
                (first.test,),
                (
                    SCase((PBool(True, first.line),), first.then, first.line),
                    SCase((PBool(False, first.line),), first.orelse, first.line),
                ),
                first.line,
            )
            return self.match(local, as_match, goal, rest)
        self.fail(getattr(first, "line", line), "this statement is outside the checked fragment")

    def joined_if_long(self, local, first, rest, goal):
        """One reading of ``rest`` for all cases of ``first``, if there are many paths."""
        if not rest or path_count((first,))[0] < 2 or sum(path_count((first, *rest))) <= JOIN_ABOVE:
            return None
        return self.joined(local, first, rest, goal)

    def let(self, local, node, rest, goal):
        """``name = value``: the name stands for the value from here on.

        The value also becomes the scrutinee of a ``With`` that abstracts
        nothing.  The kernel thereby checks its type and its recursive calls
        even when the name is never used, because Python computes it anyway.
        """
        if not rest:
            self.fail(node.line, "this path does not return a value")
        if node.name in local.erased:
            self.fail(node.line, f"{node.name} is a type parameter and cannot be assigned")
        self._require_unbound(local, node.name, node.line)
        declared = node.type
        if declared is None and node.name in local.scope:
            # An annotated name keeps its annotation, read with the values of now.
            declared = local.declared.get(node.name)
        if declared is not None:
            local = local.declare({node.name: declared})
        if declared is None:
            if isinstance(node.value, SLambda):
                self.fail(node.line, f"a local function needs its type: {node.name}: Fn[A, B] = ...")
            term, type_value = self.standalone(local, node.value)
        else:
            type_term, _ = self.type_leaf(local, declared)
            type_value = self.kernel.machine(local.ctx).evaluate(type_term, local.env)
            term = self.leaf(local, node.value, type_value)
            if term is None:
                # Go on for the goals further down, knowing only its type.
                inner = local.capture(node.value).push(node.name, type_value)
                return self.body(inner, rest, goal, node.line)
        machine = self.kernel.machine(local.ctx)
        value = machine.evaluate(term, local.env)
        motive = machine.quote(goal, local.depth + 1)
        inner = local.capture(node.value).push("_let", type_value, visible=False)
        scope = dict(inner.scope)
        if self._is_proof(local, type_value):
            # Which proof it is never matters, and its value can be very large.
            value = var(local.depth)
        scope[node.name] = (value, type_value)
        tree = self.body(inner.with_scope(inner.ctx, scope), rest, goal, node.line)
        if self.lifting == DECIDED and isinstance(tree, Leaf) and tree.body is not None:
            return Leaf(App(Lam("_let", machine.quote(type_value, local.depth), tree.body), term))
        return With(term, motive, tree, ())

    def _is_proof(self, local, type_value):
        """Whether the members of a type are proofs of equations."""
        machine = self.kernel.machine(local.ctx)
        depth = local.depth
        type_value = machine.force_type(type_value)
        while isinstance(type_value, VPi):
            type_value = machine.force_type(machine.apply_closure(type_value.closure, var(depth)))
            depth += 1
        prelude = self.session.prelude_module
        return isinstance(type_value, VData) and type_value.name in (f"{prelude}.Eq", f"{prelude}.Empty")

    def _require_unbound(self, local, name, line):
        if name in local.captured:
            self.fail(
                line,
                f"a lambda above refers to {name}, and Python would show it the new "
                f"value; choose another name",
            )

    def _is_special(self, local, expression, special):
        if not (isinstance(expression, SCall) and isinstance(expression.fn, SName)):
            return False
        if expression.fn.name in local.scope or expression.fn.name in self.assigned:
            return False
        name = expression.fn.name
        if name in ("%linear", "%follows"):
            return special == name[1:]
        entry = self.scope.get(name)
        return entry is not None and entry.kind == "special" and entry.special == special

    def impossible(self, local, expression):
        line = expression.line
        if len(expression.args) != 1 or not isinstance(expression.args[0], SName):
            self.fail(line, "impossible(x) takes one variable")
        witness = expression.args[0]
        entry = local.scope.get(witness.name)
        if entry is None:
            self.fail(line, f"{witness.name} is not a local variable")
        level = self._context_variable(local, entry[0])
        if level is None:
            self.fail(line, f"{witness.name} is already determined; it cannot be impossible")
        possible = self._possible_constructors(local, level)
        if possible is None:
            self.fail(line, f"{witness.name} does not have a data type")
        if possible:
            self.fail(line, f"{witness.name} is not impossible: it can be {possible[0]}")
        return Split(level, ())

    def _context_variable(self, local, value):
        value = self.kernel.machine(local.ctx).force(value)
        if (
            isinstance(value, VNeutral)
            and isinstance(value.head, HVar)
            and not value.spine
            and value.head.level < local.depth
        ):
            return value.head.level
        return None

    def _possible_constructors(self, local, level):
        """Constructors variable ``level`` may be; ``None`` if it has no data type."""
        machine = self.kernel.machine(local.ctx)
        type_value = machine.force_type(local.ctx.types[level])
        if not isinstance(type_value, VData):
            return None
        data = self.sig.datas[type_value.name]
        if len(type_value.args) != data.arity:
            return None
        possible = []
        for cname in data.constructors:
            status, _, _ = self.kernel.split_branch(local.ctx, level, cname)
            if status != CLASH:
                possible.append(self._short(cname))
        return possible

    @staticmethod
    def _short(name):
        return name.rsplit(".", 1)[-1]

    def match(self, local, node, goal, rest=()):
        """The cases of ``node``; ``rest`` follows each one that does not return."""
        columns = []
        wrappers = []
        for subject in node.subjects:
            value = None
            if isinstance(subject, SName) and subject.name in local.scope:
                candidate = local.scope[subject.name][0]
                forced = self.kernel.machine(local.ctx).force(candidate)
                if self._context_variable(local, forced) is not None or self._saturated(forced):
                    self.require_present(local, subject.name, subject.line)
                    value = candidate
            if value is None:
                local, goal, columns, added, value = self.generalize(local, subject, goal, columns)
                wrappers.extend(added)
            columns.append(value)
        local = local.capture(node.subjects)
        rows = [
            _Row([self.pattern(pattern) for pattern in case.patterns],
                case.body if closes(case.body) else case.body + tuple(rest), {}, case.line, self.fate(case))
            for case in node.cases
        ]
        tree = self.compile(local, columns, rows, goal, node.line)
        if wrappers:
            call = self.lift(local, tree, goal, wrappers)
            if call is not None:
                return call
        for term, motive, rebinds, _ in reversed(wrappers):
            tree = With(term, motive, tree, rebinds)
        return tree

    def fate(self, case):
        """What became of ``case`` in every copy of the code around it."""
        return self.fates.setdefault(id(case), (case, _Fate()))[1]

    def require_possible(self):
        """Reject a case that is impossible wherever its code was used."""
        for case, fate in self.fates.values():
            if fate.impossible and not fate.reached:
                self.fail(case.line, f"case {fate.impossible} is impossible here; remove it")

    def lift(self, local, tree, goal, wrappers):
        """Declare the cases of computed values as a function and call it."""
        if self.lifting == PLAIN or self.goals:
            return None
        if self.lifting == DECIDED:
            return self.decided(local, tree, goal, wrappers)
        outer_size = wrappers[0][3]
        passed, shown = {}, []
        for term, _, rebinds, level in wrappers:
            # What a known condition called must stay in this function.
            if local.ctx.names[level] == "_let" or any(original < outer_size for original, _ in rebinds):
                return None
            passed[level] = lowered(term, level, outer_size)
            for position, (original, _) in enumerate(rebinds):
                passed[level + 1 + position] = passed[original]
            if local.ctx.names[level] in ("_with", "_loop"):
                shown.append(level)
        machine = self.kernel.machine(local.ctx)
        lift = Lift(self.kernel, local.ctx, outer_size, shown, passed)
        made = lift.function(tree, machine.quote(goal, local.depth))
        if made is None:
            return None
        type_term, arity, body, order = made
        arguments = lift.arguments(order)
        if arguments is None:
            return None
        self.simplified = True
        return Leaf(apps(self.helper(type_term, arity, body)[0], arguments))

    def decided(self, local, tree, goal, wrappers):
        """The two cases of a condition as arguments of ``decided``.

        A recursive call in a case stays in this function, where its arguments
        can be compared with the parameters; in a function of its own the parts
        of a parameter would have lost their connection.
        """
        if len(wrappers) != 2 or not isinstance(tree, Split) or len(tree.branches) != 2:
            return None
        (refl, _, _, outer), (condition, _, rebinds, level) = wrappers
        cases = dict(tree.branches)
        if (
            local.ctx.names[outer] != "_case"
            or tree.level != level
            or len(rebinds) != 1
            or not all(isinstance(case, Leaf) and case.body is not None for case in cases.values())
        ):
            return None
        condition = lowered(condition, level, outer)
        carrier = self.kernel.machine(local.ctx).quote(goal, local.depth)
        if any(place >= outer for place in free_levels(carrier, local.depth)):
            return None
        equation = Const(f"{self.session.prelude_module}.Eq", (0,))
        branches = []
        for name in ("true", "false"):
            fact = apps(equation, [Const("Bool"), condition, Const(name)])
            known = {outer: raised(refl, 1), level: Const(name), level + 1: Var(0)}
            body = placed(cases[name].body, local.depth, outer + 1, known)
            branches.append(Lam("_case", fact, body))
        self.simplified = True
        carrier = placed(carrier, local.depth, outer, {})
        universe = self.kernel.sort_of_value(local.ctx, goal)
        head = Const(f"{self.session.prelude_module}.decided", (universe,))
        return Leaf(apps(head, [carrier, condition, *branches]))

    def helper(self, type_term, arity, tree):
        """Declare a part of the current function; returns it and whether it computes."""
        key = (type_term, arity, tree)
        if key not in self.made:
            name = f"{self.current}.part{len(self.made) + 1}"
            complete = self.kernel.add_helper(name, type_term, arity, tree)
            if not complete:
                self.kernel.announce_more(name, type_term, arity)
                self.lifted.append((name, tree))
            self.made[key] = Const(name, own_levels(len(self.level_names))), complete
        return self.made[key]

    def generalize(self, local, subject, goal, columns):
        """Abstract the goal and the context over the expression ``subject``.

        A new variable stands for the expression.  Every undetermined context
        variable whose type mentions the expression, or mentions a variable
        already copied, gets a copy with the generalized type; names in scope
        then refer to the copies.

        For a condition the context also gets the fact that it has the value
        of the new variable, under a hidden name that ``linear`` looks at.
        Returns the new context, goal and columns, and what a ``With`` needs
        for each variable: the term, the motive, the copies and the level, and
        the value to distinguish the cases of. A value that is already known to
        be some constructor stands for itself, so only its case is read.
        """
        term, type_value = self.standalone(local, subject)
        machine = self.kernel.machine(local.ctx)
        target = machine.evaluate(term, local.env)
        wrappers = []
        known = machine.force(target)
        if self._saturated(known):
            level = local.depth
            wrappers.append((term, machine.quote(goal, level + 1), (), level))
            return local.push("_let", type_value, visible=False), goal, columns, wrappers, known
        fact = None
        boolean = VData("Bool", ())
        if (
            self.module != self.session.prelude_module
            and machine.force_type(type_value) == boolean
            and isinstance(machine.force(target), VNeutral)
        ):
            fact = local.depth
            prelude = self.session.prelude_module
            same = VData(f"{prelude}.Eq", (boolean, target, target), (0,))
            refl = apps(Const(f"{prelude}.Refl", (0,)), [Const("Bool"), term])
            # A part of this function that knows the condition was given the
            # fact, and the copy of the fact has to take its place there.
            motive, _ = self.abstract(local, goal, machine.evaluate(refl, local.env), fact, {}, fact + 1)
            wrappers.append((refl, motive, (), fact))
            local = local.push("_case", same, visible=False)
            goal = self.kernel.machine(local.ctx).evaluate(motive, local.env)
            scope = dict(local.scope)
            scope[f"%case{fact}"] = (var(fact), same)
            local = local.with_scope(local.ctx, scope)
            term = raised(term, 1)
            machine = self.kernel.machine(local.ctx)
        with_level = local.depth
        inner = local.ctx.extend("_with", type_value)
        renaming = {}
        rebinds = []
        for level in range(local.depth):
            if self._context_variable(local, var(level)) is None:
                continue
            if level == fact:
                sides = [Const("Bool"), machine.quote(target, inner.size), Var(inner.size - 1 - with_level)]
                type_term, changed = apps(Const(f"{prelude}.Eq", (0,)), sides), True
            else:
                type_term, changed = self.abstract(
                    local, local.ctx.types[level], target, with_level, renaming, inner.size
                )
            if not changed:
                continue
            rebinds.append((level, type_term))
            renaming[level] = inner.size
            copy_type = self.kernel.machine(inner).evaluate(type_term, inner.env())
            inner = inner.extend(local.ctx.names[level], copy_type)
        motive, _ = self.abstract(local, goal, target, with_level, renaming, inner.size)
        new_goal = self.kernel.machine(inner).evaluate(motive, inner.env())
        scope = {
            name: (self.kernel.rename(inner, value, renaming), None)
            for name, (value, _) in local.scope.items()
        }
        new_columns = [self.kernel.rename(inner, column, renaming) for column in columns]
        wrappers.append((term, motive, tuple(rebinds), with_level))
        return local.with_scope(inner, scope), new_goal, new_columns, wrappers, var(with_level)

    def _saturated(self, value):
        return isinstance(value, VCon) and len(value.args) == self.sig.constructors[value.name].arity

    def abstract(self, local, value, target, with_level, renaming, depth):
        """``value`` as a term at ``depth`` over the generalized context.

        Parts convertible to ``target`` become the variable at ``with_level``
        and each level in ``renaming`` becomes its copy.  Returns the term and
        whether anything was replaced.
        """
        machine = self.kernel.machine(local.ctx)
        changed = [False]
        # A call that computes something else than a proof is no part of one.
        computes = isinstance(target, VNeutral) and isinstance(target.head, HFun) and not machine.proves(target)

        def go(value, depth):
            value = machine.read(value)
            if not (computes and machine.proves(value)) and machine.conv(value, target, depth):
                changed[0] = True
                return Var(depth - 1 - with_level)
            number = machine.literal(value) if isinstance(value, VCon) else None
            if number is not None:
                return NatLit(number)
            if isinstance(value, VNeutral):
                head = value.head
                if isinstance(head, HVar):
                    image = renaming.get(head.level)
                    if image is None:
                        image = head.level
                    else:
                        changed[0] = True
                    term = Var(depth - 1 - image)
                elif isinstance(head, HField):
                    term = App(head.field, go(head.subject, depth))
                else:
                    term = Const(head.name, head.levels)
                return apps(term, [go(arg, depth) for arg in value.spine])
            if isinstance(value, (VCon, VData)):
                return apps(
                    Const(value.name, value.levels), [go(arg, depth) for arg in value.args]
                )
            if isinstance(value, VSort):
                return Sort(value.level)
            if isinstance(value, VPi):
                inner = machine.apply_closure(value.closure, var(depth))
                return Pi(value.name, go(value.domain, depth), go(inner, depth + 1))
            if isinstance(value, VLam):
                inner = machine.apply_closure(value.closure, var(depth))
                return Lam(value.name, go(value.domain, depth), go(inner, depth + 1))
            raise ElabError("cannot abstract over this goal")

        return go(value, depth), changed[0]

    def pattern(self, pattern):
        """Resolve a surface pattern to ``wild``, ``var``, ``con`` or ``as``."""
        if isinstance(pattern, PWild):
            return ("wild",)
        if isinstance(pattern, PVar):
            return ("var", pattern.name)
        if isinstance(pattern, PAs):
            return ("as", self.pattern(pattern.pattern), pattern.name)
        if isinstance(pattern, PBool):
            return ("con", "true" if pattern.value else "false", [], pattern.line)
        if isinstance(pattern, PNum):
            if pattern.value > 64:
                self.fail(pattern.line, "numeral patterns above 64 are not supported")
            resolved = ("con", "zero", [], pattern.line)
            for _ in range(pattern.value):
                resolved = ("con", "suc", [resolved], pattern.line)
            return resolved
        if isinstance(pattern, PCon):
            if pattern.name.startswith("%"):
                entry = self.hidden(pattern.name)
            else:
                entry = None if pattern.name in self.assigned else self.scope.get(pattern.name)
            if entry is None:
                self.fail(pattern.line, f"{pattern.name} is not defined")
            if entry.kind != "constructor" or entry.name == "suc":
                hint = "match naturals with case 0 and case _" if entry.name == "suc" else ""
                self.fail(pattern.line, f"{pattern.name} is not a constructor class. {hint}".strip())
            if len(pattern.patterns) != entry.explicit:
                self.fail(
                    pattern.line,
                    f"{pattern.name} has {entry.explicit} fields but the pattern gives "
                    f"{len(pattern.patterns)}",
                )
            if entry.name == "negsuc" and not isinstance(pattern.patterns[0], PWild):
                # Python would bind the negative number itself, not ``n``.
                self.fail(pattern.line, "write case negsuc(_) and use ~i for -i - 1")
            return ("con", entry.name, [self.pattern(sub) for sub in pattern.patterns], pattern.line)
        self.fail(getattr(pattern, "line", 0), "this pattern is outside the checked fragment")

    @staticmethod
    def _strip(pattern, column, bindings):
        """Peel ``as`` bindings off a pattern, recording them."""
        while pattern[0] == "as":
            bindings = dict(bindings)
            bindings[pattern[2]] = column
            pattern = pattern[1]
        return pattern, bindings

    def _refutable(self, pattern):
        while pattern[0] == "as":
            pattern = pattern[1]
        return pattern[0] == "con"

    def compile(self, local, columns, rows, goal, line):
        if not rows:
            return self.absurd(local, line, None)
        row = rows[0]
        pick = None
        for index, pattern in enumerate(row.patterns):
            if self._refutable(pattern):
                pick = index
                break
        if pick is None:
            bindings = dict(row.bindings)
            for index, pattern in enumerate(row.patterns):
                pattern, bindings = self._strip(pattern, columns[index], bindings)
                if pattern[0] == "var":
                    bindings[pattern[1]] = columns[index]
            for name in bindings:
                self._require_unbound(local, name, row.line)
            row.fate.reached = True
            return self.body(local.bind(bindings), row.body, goal, row.line)
        column = columns[pick]
        machine = self.kernel.machine(local.ctx)
        value = machine.force(column)
        if self._saturated(value):
            fields = self.session.fields[value.name]
            data = self.sig.constructors[value.name].data
            self._check_column(rows, pick, self.sig.datas[data], line)
            specialized = self._specialize(rows, pick, value.name, fields, column)
            if not specialized:
                return self.absurd(local, line, value.name)
            field_values = list(value.args[len(value.args) - fields :])
            return self.compile(
                local,
                columns[:pick] + field_values + columns[pick + 1 :],
                specialized,
                goal,
                line,
            )
        level = self._context_variable(local, value)
        if level is None:
            self.fail(line, f"cannot match on {self.show_value(local, value)}: it is not a variable")
        type_value = machine.force_type(local.ctx.types[level])
        if not isinstance(type_value, VData):
            self.fail(
                line,
                f"cannot match on {local.ctx.names[level]}: its type "
                f"{self.show_value(local, type_value)} is not an inductive family",
            )
        data = self.sig.datas[type_value.name]
        self._check_column(rows, pick, data, line)
        branches = []
        for cname in data.constructors:
            status, refined, new_levels = self.kernel.split_branch(local.ctx, level, cname)
            if status == CLASH:
                # Another branch may still reach the case, so the end of the declaration decides.
                for candidate in rows:
                    pattern, _ = self._strip(candidate.patterns[pick], column, candidate.bindings)
                    if pattern[0] == "con" and pattern[1] == cname:
                        candidate.fate.impossible = self._short(cname)
                continue
            if status == STUCK:
                self.fail(
                    line,
                    f"cannot decide whether {local.ctx.names[level]} can be "
                    f"{self._short(cname)}: its indices do not unify by constructors alone; "
                    f"an equation between equal things is dropped only at first-order data",
                )
            fields = self.session.fields[cname]
            field_values = [var(new) for new in new_levels[len(new_levels) - fields :]]
            specialized = self._specialize(rows, pick, cname, fields, column)
            inner = local.with_ctx(refined)
            if specialized:
                subtree = self.compile(
                    inner,
                    columns[:pick] + field_values + columns[pick + 1 :],
                    specialized,
                    goal,
                    line,
                )
            else:
                subtree = self.absurd(inner, line, cname)
            branches.append((cname, subtree))
        return Split(level, tuple(branches))

    def _check_column(self, rows, pick, data, line):
        for row in rows:
            pattern = row.patterns[pick]
            while pattern[0] == "as":
                pattern = pattern[1]
            if data.name.startswith("tuple") and pattern[0] == "con" and pattern[1] in ("nil", "cons"):
                pattern = self._tuple_pattern(pattern, data.nparams, line)
                row.patterns[pick] = self._inside(row.patterns[pick], pattern)
            if pattern[0] == "con" and pattern[1] not in data.constructors:
                self.fail(
                    pattern[3] or line,
                    f"{self._short(pattern[1])} is not a constructor of {self._short(data.name)}",
                )

    @staticmethod
    def _inside(pattern, core):
        """``pattern`` with ``core`` below its ``as`` bindings."""
        names = []
        while pattern[0] == "as":
            names.append(pattern[2])
            pattern = pattern[1]
        for name in reversed(names):
            core = ("as", core, name)
        return core

    def _tuple_pattern(self, pattern, count, line):
        """Python writes ``(a, b)`` and ``[a, b]`` alike in a pattern."""
        items, line = [], pattern[3] or line
        while pattern[0] == "con" and pattern[1] == "cons":
            items.append(pattern[2][0])
            pattern = pattern[2][1]
        if pattern[0] != "con" or len(items) != count:
            self.fail(line, f"this pattern is not one for a tuple of {count} items")
        return ("con", f"pack{count}", items, line)

    def _specialize(self, rows, pick, cname, fields, column):
        result = []
        for row in rows:
            pattern, bindings = self._strip(row.patterns[pick], column, row.bindings)
            if pattern[0] == "con":
                if pattern[1] != cname:
                    continue
                subpatterns = list(pattern[2])
            else:
                if pattern[0] == "var":
                    bindings = dict(bindings)
                    bindings[pattern[1]] = column
                subpatterns = [("wild",)] * fields
            result.append(
                _Row(
                    row.patterns[:pick] + subpatterns + row.patterns[pick + 1 :],
                    row.body,
                    bindings,
                    row.line,
                    row.fate,
                )
            )
        return result

    def absurd(self, local, line, missing):
        """A missing case is fine when some variable's type has become empty."""
        for level in range(local.depth - 1, -1, -1):
            if level in local.ctx.defs:
                continue
            if self._context_variable(local, var(level)) is None:
                continue
            try:
                possible = self._possible_constructors(local, level)
            except KernelError:
                continue
            if possible is not None and not possible:
                return Split(level, ())
        if missing is None:
            self.fail(line, "this match does not cover every case")
        self.fail(line, f"this match does not cover the case {self._short(missing)}")

    # -- declarations --------------------------------------------------------

    def telescope(self, local, parameters):
        """Elaborate ``parameters`` in order; returns the extended local and binders."""
        binders = []
        for parameter in parameters:
            term, _ = self.type_leaf(local, parameter.type)
            value = self.kernel.machine(local.ctx).evaluate(term, local.env)
            local = local.push(parameter.name, value).declare({parameter.name: parameter.type})
            binders.append((parameter.name, term))
        return local, binders

    @staticmethod
    def _pis(binders, result):
        for name, domain in reversed(binders):
            result = Pi(name, domain, result)
        return result

    def functions(self, group):
        """Declare functions that may call each other.

        Case distinctions on computed values become functions of their own
        where the kernel accepts that.
        """
        names = [declaration.name for declaration in group]
        checked, assigned = len(self.checked), self.assigned
        first = None
        for lifting in (PARTS, DECIDED, PLAIN):
            try:
                self.declare_functions(group, lifting)
                return
            except (ElabError, KernelError, MachineError) as error:
                if lifting != PLAIN and self.simplified:
                    first = first or error
                elif first is not None and self._loops_in(group):
                    # The plain form of a loop body hides what a proof about it needs.
                    self.kernel.abort()
                    raise first
                else:
                    raise
            self.kernel.abort()
            self.goals = []
            self.assigned = assigned
            del self.checked[checked:]
            for name in names:
                self.scope.pop(name, None)

    @staticmethod
    def _loops_in(group):
        bodies = [declaration.body for declaration in group]
        return any(isinstance(node, (SFor, SWhile)) for node in _nodes(bodies))

    def _proves(self, result):
        """Whether a result type says something instead of holding data."""
        while isinstance(result, Pi):
            result = result.codomain
        head, _ = unapply(result)
        prelude = self.session.prelude_module
        return isinstance(head, Const) and head.name in (f"{prelude}.Eq", f"{prelude}.Empty")

    def _levels_fixed(self, declaration, statement):
        """Refuse a level parameter that ``statement`` does not mention.

        A level that nothing fixes is taken to be 0.  A declaration could then
        name a level, be read as a statement about every universe, and be one
        about the lowest only.
        """
        used = []
        map_levels(statement, lambda level: used.extend([position for position, _ in level_parts(level)[1]]) or level)
        for name, position in self.level_names.items():
            if position not in used:
                self.fail(
                    declaration.line,
                    f"the level {name} is declared, but nothing in the statement of {declaration.name} "
                    f"is at it; a level that no parameter or result fixes is taken to be 0",
                )

    def declare_functions(self, group, lifting):
        self.lifted, self.made, self.fates = [], {}, {}
        self.simplified, self.frame, self.paths = False, None, 0
        if self._loops_in(group):
            self.session.load(LOOPS, self.path, group[0].line)
        headers = []
        level_names = []
        for declaration in group:
            self.reserve(declaration.name, declaration.line)
            tparams = self.level_parameters(declaration.tparams)
            level_names.append(self.level_names)
            if len(self.level_names) != len(level_names[0]):
                self.fail(
                    declaration.line,
                    f"{group[0].name} and {declaration.name} are declared together and need "
                    f"the same number of level parameters",
                )
            local, implicit_binders = self.telescope(Local(), tparams)
            local, binders = self.telescope(
                local.erase(parameter.name for parameter in tparams),
                declaration.params,
            )
            for parameter in declaration.params:
                if parameter.default is not None:
                    self.leaf(local, parameter.default, local.scope[parameter.name][1])
            binders = implicit_binders + binders
            result, _ = self.type_leaf(local, declaration.returns)
            self._levels_fixed(declaration, self._pis(binders, result))
            headers.append((local, binders, result))
        names = [self.qualified(declaration.name) for declaration in group]
        self.kernel.begin_functions(
            [
                (name, self._pis(binders, result), len(binders))
                for name, (_, binders, result) in zip(names, headers)
            ],
            len(level_names[0]),
        )
        entries = []
        try:
            for name, declaration in zip(names, group):
                entry = Global(
                    "function",
                    name,
                    leading=len(declaration.tparams) - len(level_names[0]),
                    explicit=len(declaration.params),
                    callable=True,
                    names=tuple(parameter.name for parameter in declaration.params),
                    defaults=tuple(parameter.default for parameter in declaration.params),
                )
                self.define(declaration.name, entry, declaration.line)
                entries.append((declaration.name, entry))
            bodies = []
            for name, declaration, (local, _, result), self.level_names in zip(
                names, group, headers, level_names
            ):
                self.assigned = frozenset(self._bound_names(declaration.body)).difference(
                    local.scope
                )
                goal = self.kernel.machine(local.ctx).evaluate(result, local.env)
                self.lifting = PLAIN if self._proves(result) else lifting
                self.current = name
                bodies.append((name, self.body(local, declaration.body, goal, declaration.line)))
            self.require_possible()
            self.require_no_goals()
            self.kernel.finish_functions(bodies + self.lifted)
        except Exception:
            for name, _ in entries:
                del self.scope[name]
            raise
        finally:
            self.assigned = frozenset()
            self.lifting = PLAIN
        for name, entry in entries:
            self.declared(name, entry)

    @staticmethod
    def _bound_names(body):
        """Names that patterns and assignments in ``body`` bind."""
        names = [node.name for node in _nodes(body) if isinstance(node, (PVar, PAs, SLet))]
        return names + [node.target for node in _nodes(body) if isinstance(node, SFor)]

    @staticmethod
    def _mentions(expression, names):
        return any(isinstance(node, SName) and node.name in names for node in _nodes(expression))

    def constant(self, declaration):
        self.reserve(declaration.name, declaration.line)
        self.level_names = {}
        local = Local()
        type_term, _ = self.type_leaf(local, declaration.type)
        goal = self.kernel.machine(local.ctx).evaluate(type_term, ())
        body = self.leaf(local, declaration.value, goal)
        self.require_no_goals()
        name = self.qualified(declaration.name)
        self.kernel.add_function(name, type_term, 0, Leaf(body))
        entry = Global("function", name, callable=False)
        self.define(declaration.name, entry, declaration.line)
        self.declared(declaration.name, entry)

    def alias(self, declaration):
        self.reserve(declaration.name, declaration.line)
        local, binders = self.telescope(Local(), self.level_parameters(declaration.tparams))
        self.begin_expression()
        body, level = self.type_expression(local, declaration.value)
        self.finish_expression(declaration.line)
        body = self.zonk(local, body)
        name = self.qualified(declaration.name)
        statement = self._pis(binders, Sort(self.metas.level(level)))
        self._levels_fixed(declaration, statement)
        self.kernel.add_function(name, statement, len(binders), Leaf(body), len(self.level_names))
        entry = Global("alias", name, implicit=(False,) * len(binders))
        self.define(declaration.name, entry, declaration.line)
        self.declared(declaration.name, entry)

    def declared(self, name, entry):
        self.checked.append(name)
        if self.module == self.session.prelude_module and name in OPERATOR_FUNCTIONS:
            self.session.operators[OPERATOR_FUNCTIONS[name]] = entry.name

    def data(self, families):
        """Declare families, each with its constructors, that may use each other."""
        headers = []
        for declaration, constructors in families:
            for each in (declaration, *constructors):
                self.reserve(each.name, each.line)
            tparams = self.level_parameters(declaration.tparams)
            nlevels = len(self.level_names)
            local, binders = self.telescope(Local(), tparams)
            name = self.qualified(declaration.name)
            flags = tuple(parameter.implicit for parameter in tparams)
            headers.append((Global("data", name, implicit=flags), local, binders, nlevels))
        nlevels = headers[0][3]
        for (declaration, _), header in zip(families, headers):
            if header[3] != nlevels:
                self.fail(
                    declaration.line,
                    f"{families[0][0].name} and {declaration.name} are declared together and need "
                    f"the same number of level parameters",
                )
        levels = [0] * len(families)
        while True:
            types = [self._pis(header[2], Sort(level)) for header, level in zip(headers, levels)]
            needed, nparams, built = self._constructors(families, headers, types, nlevels)
            if all(level_at_most(need, level) for need, level in zip(needed, levels)):
                break
            levels = [level_max(level, need) for level, need in zip(levels, needed)]
        self.kernel.add_families(
            [
                (header[0].name, type_term, [(entry.name, ctype) for _, ctype, entry in constructors])
                for header, type_term, constructors in zip(headers, types, built)
            ],
            nparams,
            nlevels,
        )
        for (declaration, _), (provisional, *_) in zip(families, headers):
            self.define(declaration.name, provisional, declaration.line)
            self.declared(declaration.name, provisional)
        for constructors in built:
            for constructor, _, entry in constructors:
                self.define(constructor.name, entry, constructor.line)
                self.session.fields[entry.name] = entry.explicit
                self.declared(constructor.name, entry)
        for (provisional, *_), constructors in zip(headers, built):
            self.project(provisional.name, [(constructor, entry) for constructor, _, entry in constructors])

    def _constructors(self, families, headers, types, nlevels):
        """Elaborate constructors while the families are visible without them.

        Also returns the universe each family needs: the largest among those
        of its indices and constructor arguments.  The real declaration comes
        later and replaces the provisional one.
        """
        names = [header[0].name for header in headers]
        self.kernel.open_data(list(zip(names, types)), nlevels)
        shown = []
        needed = []
        built = []
        try:
            for (declaration, _), (provisional, *_) in zip(families, headers):
                self.define(declaration.name, provisional, declaration.line)
                shown.append(declaration.name)
            drafts = [
                [
                    self._constructor_draft(name, len(header[0].implicit), constructor, nlevels)
                    for constructor in constructors
                ]
                for name, header, (_, constructors) in zip(names, headers, families)
            ]
            nparams = self._parameter_count(names, headers, drafts)
            for name, header, (_, constructors), own in zip(names, headers, families, drafts):
                ctx = header[1].ctx
                need = 0
                for kind in ctx.types[nparams:]:
                    need = level_max(need, self.kernel.sort_of_value(ctx, kind))
                entries = []
                for constructor, draft in zip(constructors, own):
                    need = level_max(need, self._argument_level(nparams, draft))
                    ctype, positions = self._constructor_type(name, nparams, constructor, draft, nlevels)
                    entry = Global(
                        "constructor",
                        self.qualified(constructor.name),
                        positions=positions,
                        leading=len(constructor.tparams) - nlevels,
                        explicit=len(constructor.fields),
                        names=tuple(parameter.name for parameter in constructor.fields),
                    )
                    entries.append((constructor, ctype, entry))
                needed.append(need)
                built.append(entries)
        finally:
            for name in shown:
                del self.scope[name]
            self.kernel.abort()
        return needed, nparams, built

    def _argument_level(self, nparams, draft):
        """The largest universe among a constructor's non-parameter arguments."""
        local, _, _, result_args = draft
        machine = self.kernel.machine(local.ctx)
        parameters = {machine.force(value).head.level for value in result_args[:nparams]}
        needed = 0
        for level, kind in enumerate(local.ctx.types):
            if level not in parameters:
                needed = level_max(needed, self.kernel.sort_of_value(local.ctx, kind))
        return needed

    def project(self, family, entries):
        """Declare a projection for each field of a one-constructor family.

        Each is an ordinary function with a one-branch case tree, so the
        kernel checks it like any other.  A field whose type mentions a type
        parameter that the family's own arguments do not give has none.
        """
        projections = self.session.projections
        if len(entries) != 1:
            for constructor, _ in entries:
                for parameter in constructor.fields:
                    projections[family, parameter.name] = Missing(
                        f"{self._short(family)} has several constructors; "
                        f"match on it to reach {parameter.name}"
                    )
            return
        constructor, entry = entries[0]
        data = self.sig.datas[family]
        con = self.sig.constructors[entry.name]
        machine = Machine(self.sig)
        levels = own_levels(data.nlevels)
        subject = data.arity
        # The constructor's arguments over fresh variables, to see which
        # implicit ones its result indices name.
        telescope = machine.evaluate(con.type, ())
        for level in range(con.arity):
            telescope = machine.apply_closure(machine.force(telescope).closure, var(level))
        named = {}
        for position, index in enumerate(machine.force(telescope).args):
            index = machine.force(index)
            if isinstance(index, VNeutral) and isinstance(index.head, HVar) and not index.spine:
                named.setdefault(index.head.level, var(position))
        binders = []
        family_type = machine.evaluate(data.type, ())
        for level in range(data.arity):
            family_type = machine.force(family_type)
            binders.append((family_type.name, machine.quote(family_type.domain, level)))
            family_type = machine.apply_closure(family_type.closure, var(level))
        arguments = [var(level) for level in range(data.arity)]
        binders.append(
            ("value", machine.quote(VData(family, tuple(arguments), levels), data.arity))
        )
        telescope = machine.evaluate(con.type, ())
        first_field = con.arity - len(constructor.fields)
        unknown = {}
        for position in range(con.arity):
            telescope = machine.force(telescope)
            if position < first_field:
                value = named.get(position)
                if value is None:
                    value = var(subject + 1 + len(unknown))
                    unknown[subject + 1 + len(unknown)] = telescope.name
            else:
                field = constructor.fields[position - first_field].name
                depth = subject + 1 + len(unknown)
                used = free_levels(machine.quote(telescope.domain, depth), depth)
                lost = sorted(used.intersection(unknown))
                if lost:
                    projections[family, field] = Missing(
                        f"{field} has no projection: its type mentions {unknown[lost[0]]}, "
                        f"which {self._short(family)}[...] does not give; match instead"
                    )
                    value = var(depth)
                    unknown[depth] = field
                else:
                    name = f"{family}.{field}"
                    size = subject + 1 + con.nargs
                    level = subject + 1 + position - con.nparams
                    self.kernel.add_function(
                        name,
                        self._pis(binders, machine.quote(telescope.domain, subject + 1)),
                        subject + 1,
                        Split(subject, ((entry.name, Leaf(Var(size - 1 - level))),)),
                        data.nlevels,
                    )
                    projections[family, field] = name
                    value = machine.apply_spine(
                        machine.constant(name, levels), tuple(arguments) + (var(subject),)
                    )
            telescope = machine.apply_closure(telescope.closure, value)

    def _constructor_draft(self, family, arity, constructor, nlevels):
        """Elaborate a constructor in the order its source gives."""
        try:
            tparams = self.level_parameters(constructor.tparams)
            if len(self.level_names) != nlevels:
                self.fail(
                    constructor.line,
                    f"{constructor.name} must declare the {nlevels} level parameters of its "
                    f"family, in the same order",
                )
            local, implicit_binders = self.telescope(Local(), tparams)
            local, field_binders = self.telescope(local, constructor.fields)
            term, _ = self.standalone(local, constructor.base)
            result = self.kernel.machine(local.ctx).force(
                self.kernel.machine(local.ctx).evaluate(term, local.env)
            )
        except ElabError as error:
            if not error.line:
                error.line = constructor.line
            raise
        if not (isinstance(result, VData) and result.name == family and len(result.args) == arity):
            self.fail(constructor.line, f"{constructor.name} must derive from its family applied to all its parameters")
        return local, implicit_binders, field_binders, result.args

    def _parameter_count(self, names, headers, drafts):
        """How many leading positions of the families are uniform parameters.

        A position is a parameter when it has one type in all families, every
        constructor returns its family at a distinct type parameter of its own
        there, and every occurrence of a family in that constructor's argument
        types uses the same one.
        """
        contexts = [header[1].ctx for header in headers]
        machine = self.kernel.machine(contexts[0])
        count = 0
        while all(count < ctx.size for ctx in contexts) and all(
            machine.conv(ctx.types[count], contexts[0].types[count], count) for ctx in contexts
        ):
            count += 1
        for local, implicit_binders, field_binders, result_args in (
            draft for own in drafts for draft in own
        ):
            machine = self.kernel.machine(local.ctx)
            levels = []
            for position in range(count):
                value = machine.force(result_args[position])
                if not (
                    isinstance(value, VNeutral)
                    and isinstance(value.head, HVar)
                    and not value.spine
                    and value.head.level < len(implicit_binders)
                    and value.head.level not in levels
                ):
                    break
                levels.append(value.head.level)
            count = len(levels)
            binders = implicit_binders + field_binders
            for depth, (_, binder_type) in enumerate(binders):
                normal = machine.quote(machine.evaluate(binder_type, local.env[:depth]), depth)
                for name in names:
                    for args, here in self._occurrences(normal, depth, name):
                        for position in range(count):
                            expected = Var(here - 1 - levels[position])
                            if position >= len(args) or args[position] != expected:
                                count = position
                                break
        return count

    @staticmethod
    def _occurrences(term, depth, family):
        """Applications of ``family`` inside ``term``, with their depths."""
        found = []
        stack = [(term, depth)]
        while stack:
            node, here = stack.pop()
            head = node
            args = []
            while isinstance(head, App):
                args.append(head.arg)
                head = head.fn
            args.reverse()
            if isinstance(head, Const) and head.name == family:
                found.append((args, here))
            elif isinstance(head, Lam):
                stack.append((head.domain, here))
                stack.append((head.body, here + 1))
            elif isinstance(head, Pi):
                stack.append((head.domain, here))
                stack.append((head.codomain, here + 1))
            for arg in args:
                stack.append((arg, here))
        return found

    def _constructor_type(self, family, nparams, constructor, draft, nlevels):
        """Reorder a constructor's binders: parameters, other implicits, fields."""
        local, implicit_binders, field_binders, result_args = draft
        machine = self.kernel.machine(local.ctx)
        nimplicit = len(implicit_binders)
        parameter_levels = [machine.force(result_args[position]).head.level for position in range(nparams)]
        others = [level for level in range(nimplicit) if level not in parameter_levels]
        order = parameter_levels + others
        position_of = {level: position for position, level in enumerate(order)}
        total = nimplicit + len(field_binders)
        renaming = tuple(
            var(position_of[level]) if level < nimplicit else var(level) for level in range(total)
        )
        source_binders = implicit_binders + field_binders

        def rename(term, source_depth, target_depth):
            value = Machine(self.sig).evaluate(term, renaming[:source_depth])
            renamed = Machine(self.sig).quote(value, total)
            for level in free_levels(renamed, total):
                if level >= target_depth:
                    self.fail(
                        constructor.line,
                        f"{constructor.name}: a type parameter that is a family parameter "
                        f"depends on one that is not; reorder them",
                    )
            return Machine(self.sig).quote(value, target_depth)

        binders = []
        for position in range(total):
            source = order[position] if position < nimplicit else position
            binder_name, binder_type = source_binders[source]
            binders.append((binder_name, rename(binder_type, source, position)))
        arguments = []
        for position in range(len(result_args)):
            value = Machine(self.sig).evaluate(
                self.kernel.machine(local.ctx).quote(result_args[position], total), renaming
            )
            arguments.append(Machine(self.sig).quote(value, total))
        result = apps(Const(family, own_levels(nlevels)), arguments)
        return self._pis(binders, result), tuple(position_of[level] for level in range(nimplicit))
