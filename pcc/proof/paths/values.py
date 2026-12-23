"""Computation in the path theory.

A value can be moved: :func:`act` puts formulas for names of directions and
values for variables. Everything that waits for something, such as the place
of an unknown path, is asked again after a move, so the smart constructors
below are the only way to make such values.

The box operation follows the shape of the type. For a line of types with
equivalences glued in it is the operation that makes univalence compute.
"""

from __future__ import annotations

from . import formula as F
from . import terms as T
from .formula import ONE, ZERO, atom, fresh, join, meet, moved, negate, solutions, substitute


class PathError(Exception):
    pass


class Value:
    __slots__ = ()


def _value(name, fields):
    names = tuple(fields.split())

    def __init__(self, *args):
        for field, value in zip(names, args, strict=True):
            setattr(self, field, value)

    def __repr__(self):
        return f"{name}({', '.join(repr(getattr(self, field)) for field in names)})"

    return type(name, (Value,), {"__slots__": names, "__init__": __init__, "__repr__": __repr__})


def _stuck(name, fields):
    """A value that waits for something. ``seen`` counts the unknowns found when it was made."""
    names = tuple(fields.split())

    def __init__(self, *args):
        for field, value in zip(names, args, strict=True):
            setattr(self, field, value)
        self.seen = Meta.solved

    return type(name, (Value,), {"__slots__": (*names, "seen"), "__init__": __init__})


class Meta:
    """Something the source left out."""

    solved = 0  # how often what is known has changed
    trail = []  # those that were found, in order

    def __init__(self, line=0, scope=frozenset()):
        self.line = line
        self.scope = scope  # the variables and directions that it may mention
        self.value = None

    @classmethod
    def solve(cls, left, right):
        """Let ``left`` be ``right`` if it is an unknown that did not move."""
        if type(left) is not NMeta:
            return False
        known = right
        while type(known) is Lazy and known.make is None:
            known = known.value
        if type(known) is NMeta and known.meta is left.meta:
            return left.moves == known.moves
        if left.moves:
            return False
        left.meta.value = right
        cls.solved += 1
        cls.trail.append(left.meta)
        return True

    @classmethod
    def undo(cls, mark):
        """Forget what was found since the trail had the length ``mark``."""
        while len(cls.trail) > mark:
            cls.trail.pop().value = None
            cls.solved += 1


class Moves(dict):
    """What names stand for, with the values that were moved by it already.

    Values share their parts. Without ``done`` a part would be moved once for
    each way that leads to it.
    """

    __slots__ = ("done",)

    def __init__(self, sub):
        super().__init__(sub)
        self.done = {}


class Lazy(Value):
    """A value that is computed when something asks for it.

    ``call`` is the definition and the arguments it comes from, if that is so:
    two calls with equal arguments need not be computed to be equal. ``source``
    gives the term and the environment behind other values, see ``outline``.
    """

    __slots__ = ("make", "value", "call", "source")

    def __init__(self, make, call=None, source=None):
        self.make = make
        self.value = None
        self.call = call
        self.source = source


VUniverse = _value("VUniverse", "level")
VPi = _value("VPi", "domain closure")
VSigma = _value("VSigma", "domain closure")
VLam = _value("VLam", "closure")
VPair = _value("VPair", "first second")
VPath = _value("VPath", "name type start end")
VLine = _value("VLine", "name body")
VGlue = _value("VGlue", "base sides")
VGlueIntro = _value("VGlueIntro", "base sides type")
VData = _value("VData", "name shift args")
VCon = _value("VCon", "name type args dims")
VBox = _value("VBox", "type name base sides")  # a box in a type with path constructors

NVar = _value("NVar", "name type")
NApp = _stuck("NApp", "fn arg")
NPart = _stuck("NPart", "pair index")
NAt = _stuck("NAt", "path dim")
NCall = _stuck("NCall", "name shift args")
NComp = _stuck("NComp", "name type base sides")
NMove = _stuck("NMove", "name type still value")  # transport in a type with path constructors
NUnglue = _stuck("NUnglue", "value base sides")
NMeta = _value("NMeta", "meta moves")

Closure = _value("Closure", "name body env")
Opened = _value("Opened", "variable value")  # a value that depends on a variable
Carried = _value("Carried", "name type base sides")  # a box of functions, see ``comp``

SHIFT = "^"  # the entry of an environment that is added to universes

#: name -> declaration
Signature = dict


class Machine:
    """Computes with the definitions of one signature."""

    def __init__(self, signature):
        self.signature = signature

    # -- moving ------------------------------------------------------------

    def act(self, value, sub):
        """``value`` with formulas for names and values for variables."""
        kind = type(value)
        if not sub or kind is VUniverse:
            return value
        if kind is NVar and value.name in sub:
            return sub[value.name]
        if type(sub) is not Moves:
            sub = Moves(sub)
        known = sub.done.get(id(value))
        if known is None:
            known = sub.done[id(value)] = value, self._act(value, sub)
        return known[1]

    def _act(self, value, sub):
        kind = type(value)
        if kind is Lazy:
            call, source = value.call, value.source
            if call is not None:
                call = (call[0], call[1], tuple(self.act(arg, sub) for arg in call[2]))
            elif source is not None:
                def source():
                    term, env = value.source()
                    return term, self.act_env(env, sub)
            elif value.make is None:
                return self.act(value.value, sub)
            return Lazy(lambda: self.act(self.force(value), sub), call, source)
        act = self.act
        if kind is VUniverse:
            return value
        if kind is NVar:
            found = sub.get(value.name)
            return NVar(value.name, Lazy(lambda: act(value.type, sub))) if found is None else found
        if kind is VPi or kind is VSigma:
            return kind(act(value.domain, sub), self.act_closure(value.closure, sub))
        if kind is VLam:
            return VLam(self.act_closure(value.closure, sub))
        if kind is VPair:
            return VPair(act(value.first, sub), act(value.second, sub))
        if kind is VPath:
            name, line = self.act_line(value.name, value.type, sub)
            return VPath(name, line, act(value.start, sub), act(value.end, sub))
        if kind is VLine:
            return VLine(*self.act_line(value.name, value.body, sub))
        if kind is VGlue:
            return self.glue(act(value.base, sub), self.act_sides(value.sides, sub))
        if kind is VGlueIntro:
            return self.glue_intro(act(value.base, sub), self.act_sides(value.sides, sub), act(value.type, sub))
        if kind is VData:
            return VData(value.name, value.shift, tuple(act(arg, sub) for arg in value.args))
        if kind is VCon:
            return self.construct(
                value.name, act(value.type, sub), tuple(act(arg, sub) for arg in value.args),
                tuple(substitute(dim, sub) for dim in value.dims),
            )
        if kind is VBox:
            name, sides = self.act_box(value.name, value.sides, sub)
            return self.box(act(value.type, sub), name, act(value.base, sub), sides)
        if kind is NApp:
            return self.apply(act(value.fn, sub), act(value.arg, sub))
        if kind is NPart:
            return self.part(act(value.pair, sub), value.index)
        if kind is NAt:
            return self.at(act(value.path, sub), substitute(value.dim, sub))
        if kind is NCall:
            return self.call(value.name, value.shift, tuple(act(arg, sub) for arg in value.args))
        if kind is NComp:
            name, inner = self._below(value.name, sub)
            return self.comp(
                name, act(value.type, inner), act(value.base, sub), self.act_sides(value.sides, inner)
            )
        if kind is NMove:
            name, line = self.act_line(value.name, value.type, sub)
            return self.move(name, line, substitute(value.still, sub), act(value.value, sub))
        if kind is NUnglue:
            return self.unglue(act(value.value, sub), act(value.base, sub), self.act_sides(value.sides, sub))
        if kind is NMeta:
            if value.meta.value is not None:
                return act(self.force(value), sub)
            sub = {name: item for name, item in sub.items() if name in value.meta.scope}
            return NMeta(value.meta, value.moves + (sub,)) if sub else value
        raise PathError(f"cannot move {kind.__name__}")

    @staticmethod
    def _catches(name, sub):
        """Whether a binder of ``name`` would catch something that ``sub`` brings."""
        for item in sub.values():
            if not isinstance(item, frozenset):
                return True  # a value may mention any name
            if name in F.names(item):
                return True
        return False

    def _below(self, name, sub):
        """A name for the binder ``name`` that catches nothing, and ``sub`` below it."""
        if self._catches(name, sub):
            other = fresh()
            return other, Moves({**sub, name: atom(other)})
        if name in sub:
            return name, Moves({key: item for key, item in sub.items() if key != name})
        return name, sub

    def act_line(self, name, body, sub):
        name, sub = self._below(name, sub)
        return name, self.act(body, sub)

    def act_box(self, name, sides, sub):
        name, sub = self._below(name, sub)
        return name, self.act_sides(sides, sub)

    def act_sides(self, sides, sub):
        result = []
        for face, side in sides:
            for new in moved(face, sub):
                moved_side = tuple(self.act(item, sub) for item in side) if type(side) is tuple else self.act(side, sub)
                result.append((new, moved_side))
        return result

    def act_env(self, env, sub):
        return {
            key: substitute(item, sub) if isinstance(item, frozenset)
            else item if key == SHIFT else self.act(item, sub)
            for key, item in env.items()
        }

    def act_closure(self, closure, sub):
        kind = type(closure)
        if kind is Closure:
            return Closure(closure.name, closure.body, self.act_env(closure.env, sub))
        if kind is Opened:
            # The variable is new, so ``sub`` neither replaces nor brings it.
            return Opened(closure.variable, self.act(closure.value, sub))
        name, inner = self._below(closure.name, sub)
        return Carried(
            name, self.act(closure.type, inner), self.act(closure.base, sub), self.act_sides(closure.sides, inner)
        )

    # -- looking -----------------------------------------------------------

    def force(self, value):
        """``value`` with its outermost shape known, as far as it can be."""
        while True:
            kind = type(value)
            if kind is Lazy:
                if value.make is not None:
                    found = self.force(value.make())
                    value.value, value.make = found, None
                    return found
                value = value.value
            elif kind is NMeta and value.meta.value is not None:
                moves, value = value.moves, value.meta.value
                for sub in moves:
                    value = self.act(value, sub)
            elif kind in (NApp, NPart, NAt, NCall, NComp, NMove, NUnglue):
                again = self._again(value)
                if again is None:
                    return value
                value = again
            else:
                return value

    def _again(self, value):
        """A stuck value after something that it may have waited for was found."""
        if value.seen == Meta.solved:
            return None
        value.seen = Meta.solved
        kind = type(value)
        if kind is NApp:
            result = self.apply(value.fn, value.arg)
        elif kind is NPart:
            result = self.part(value.pair, value.index)
        elif kind is NAt:
            result = self.at(value.path, value.dim)
        elif kind is NCall:
            result = self.call(value.name, value.shift, value.args)
        elif kind is NComp:
            result = self.comp(value.name, value.type, value.base, value.sides)
        elif kind is NMove:
            result = self.move(value.name, value.type, value.still, value.value)
        else:
            result = self.unglue(value.value, value.base, value.sides)
        return None if type(result) is kind else result

    # -- evaluation --------------------------------------------------------

    def dim(self, dim, env):
        if dim == 0:
            return ZERO
        if dim == 1:
            return ONE
        if isinstance(dim, str):
            found = env.get(dim)
            if not isinstance(found, frozenset):
                raise PathError(f"{dim} is not a direction")
            return found
        if dim[0] == "~":
            return negate(self.dim(dim[1], env))
        operation = meet if dim[0] == "&" else join
        return operation(self.dim(dim[1], env), self.dim(dim[2], env))

    def faces(self, face, env):
        """The faces on which the equations of a written face hold."""
        result = [frozenset()]
        for dim, end in face:
            parts = solutions(self.dim(dim, env), end)
            result = [joined for one in result for part in parts if (joined := F.both(one, part)) is not None]
        return result

    def sides(self, sides, env):
        result = []
        for face, side in sides:
            for found in self.faces(face, env):
                if isinstance(side, tuple):
                    result.append((found, tuple(self.later(item, env) for item in side)))
                else:
                    result.append((found, self.later(side, env)))
        return result

    @staticmethod
    def around(term, env):
        """The part of ``env`` that ``term`` can look at."""
        used = T.used(term)
        return {name: value for name, value in env.items() if name in used or name == SHIFT}

    def later(self, term, env):
        if isinstance(term, T.Var):
            return env[term.name]
        env = self.around(term, env)
        if isinstance(term, (T.App, T.Const)):
            args, head = [], term
            while isinstance(head, T.App):
                args.append(head.arg)
                head = head.fn
            if isinstance(head, T.Const):
                definition = self.signature.get(head.name)
                if isinstance(definition, T.Definition) and len(definition.params) == len(args):
                    call = (
                        head.name, head.shift + env.get(SHIFT, 0),
                        tuple(self.later(arg, env) for arg in reversed(args)),
                    )
                    return Lazy(lambda: self.call(*call), call)
            elif isinstance(term, T.App):
                return Lazy(lambda: self.evaluate(term, env), None, lambda: (term, env))
        return Lazy(lambda: self.evaluate(term, env))

    def outline(self, value):
        """``value`` written as a call of a definition, if a few steps lead to one."""
        while type(value) is Lazy and value.call is None and value.source is not None:
            term, env = value.source()
            fn = self.evaluate(term.fn, env)
            if type(fn) is not VLam or type(fn.closure) is not Closure:
                break
            value = self.inside(fn.closure, self.later(term.arg, env))
        return value

    def evaluate(self, term, env):
        kind = type(term)
        if kind is T.Var:
            found = env.get(term.name)
            if found is None or isinstance(found, frozenset):
                raise PathError(f"{term.name} is not a variable here")
            return self.force(found)
        if kind is T.App:
            return self.apply(self.evaluate(term.fn, env), self.later(term.arg, env))
        if kind is T.Lam:
            return VLam(Closure(term.name, term.body, self.around(term.body, env)))
        if kind is T.Pi:
            return VPi(self.later(term.domain, env), Closure(term.name, term.body, self.around(term.body, env)))
        if kind is T.Sigma:
            return VSigma(
                self.later(term.domain, env), Closure(term.name, term.body, self.around(term.body, env))
            )
        if kind is T.Universe:
            return VUniverse(term.level + env.get(SHIFT, 0))
        if kind is T.Pair:
            return VPair(self.later(term.first, env), self.later(term.second, env))
        if kind is T.Part:
            return self.part(self.evaluate(term.pair, env), term.index)
        if kind is T.Path:
            name = fresh()
            return VPath(
                name, self.later(term.type, {**env, term.name: atom(name)}),
                self.later(term.start, env), self.later(term.end, env),
            )
        if kind is T.Line:
            name = fresh()
            return VLine(name, self.later(term.body, {**env, term.name: atom(name)}))
        if kind is T.At:
            return self.at(self.evaluate(term.path, env), self.dim(term.dim, env))
        if kind is T.Comp:
            name = fresh()
            inner = {**env, term.name: atom(name)}
            return self.comp(
                name, self.later(term.type, inner), self.later(term.base, env), self.sides(term.sides, inner)
            )
        if kind is T.Const:
            return self.constant(term.name, term.shift + env.get(SHIFT, 0))
        if kind is T.DataType:
            return VData(term.name, term.shift + env.get(SHIFT, 0), tuple(self.later(arg, env) for arg in term.args))
        if kind is T.Con:
            data = self.data_of(term.name)
            shift = term.shift + env.get(SHIFT, 0)
            made = VData(data.name, shift, tuple(self.later(arg, env) for arg in term.params))
            return self.construct(
                term.name, made, tuple(self.later(arg, env) for arg in term.args),
                tuple(self.dim(dim, env) for dim in term.dims),
            )
        if kind is T.Glue:
            return self.glue(self.later(term.base, env), self.sides(term.sides, env))
        if kind is T.GlueIntro:
            return self.glue_intro(
                self.later(term.base, env), self.sides(term.sides, env), self.later(term.type, env)
            )
        if kind is T.Unglue:
            return self.unglue(
                self.later(term.value, env), self.later(term.base, env), self.sides(term.sides, env)
            )
        if kind is T.Let:
            return self.evaluate(term.body, {**env, term.name: self.later(term.value, env)})
        raise PathError(f"cannot compute {kind.__name__}")

    def enter(self, closure, arg):
        kind = type(closure)
        if kind is Closure:
            return self.evaluate(closure.body, {**closure.env, closure.name: arg})
        if kind is Opened:
            return self.force(self.act(closure.value, {closure.variable: arg}))
        return self._carried(closure, arg)

    def open(self, value, arg):
        """A function at ``arg``, not computed yet."""
        if type(value) is VLam and type(value.closure) is Closure:
            return self.inside(value.closure, arg)
        return self.apply(value, arg)

    def inside(self, closure, arg):
        if type(closure) is Closure:
            return self.later(closure.body, {**closure.env, closure.name: arg})
        return self.enter(closure, arg)

    def constant(self, name, shift):
        definition = self.signature.get(name)
        if not isinstance(definition, T.Definition):
            raise PathError(f"{name} is not defined")
        return self.call(name, shift, ())

    def data_of(self, constructor):
        data = self.signature.get(("constructor", constructor))
        if data is None:
            raise PathError(f"{constructor} is no constructor")
        return self.signature[data]

    def constructor(self, name):
        return next(con for con in self.data_of(name).constructors if con.name == name)

    # -- elimination -------------------------------------------------------

    def apply(self, fn, arg):
        fn = self.force(fn)
        kind = type(fn)
        if kind is VLam:
            return self.enter(fn.closure, arg)
        if kind is NCall and len(fn.args) < len(self.signature[fn.name].params):
            return self.call(fn.name, fn.shift, fn.args + (arg,))
        return NApp(fn, arg)

    def apply_all(self, fn, args):
        for arg in args:
            fn = self.apply(fn, arg)
        return fn

    def part(self, pair, index):
        pair = self.force(pair)
        if type(pair) is VPair:
            return self.force(pair.second if index else pair.first)
        return NPart(pair, index)

    def at(self, path, dim):
        path = self.force(path)
        if type(path) is VLine:
            return self.force(self.act(path.body, {path.name: dim}))
        if dim == ZERO or dim == ONE:
            kind = self.type_of(path)
            if type(kind) is VPath:
                return self.force(kind.end if dim == ONE else kind.start)
        return NAt(path, dim)

    def type_of(self, value):
        """The type of a stuck value."""
        kind = type(value)
        if kind is NVar:
            return self.force(value.type)
        if kind is NApp:
            found = self.type_of(self.force(value.fn))
            return self.enter(found.closure, value.arg) if type(found) is VPi else found
        if kind is NPart:
            found = self.type_of(self.force(value.pair))
            if type(found) is not VSigma:
                return found
            return self.enter(found.closure, self.part(value.pair, 0)) if value.index else self.force(found.domain)
        if kind is NAt:
            found = self.type_of(self.force(value.path))
            return self.force(self.act(found.type, {found.name: value.dim})) if type(found) is VPath else found
        if kind is NCall:
            return self.result_type(value.name, value.shift, value.args)
        if kind is NComp:
            return self.force(self.act(value.type, {value.name: ONE}))
        if kind is NMove:
            return self.force(self.act(value.type, {value.name: ONE}))
        if kind is NUnglue:
            return self.force(value.base)
        return value  # an unknown: nothing is known of its type

    def result_type(self, name, shift, args):
        """The type of a definition that is applied to ``args``."""
        definition = self.signature[name]
        env = {SHIFT: shift}
        for (param, _), arg in zip(definition.params, args):
            env[param] = arg
        return self.evaluate(function_type(definition.params[len(args):], definition.result), env)

    # -- definitions -------------------------------------------------------

    def call(self, name, shift, args):
        definition = self.signature[name]
        params = definition.params
        if len(args) < len(params) or definition.tree is None:
            return NCall(name, shift, args)
        env = {SHIFT: shift}
        for (param, _), arg in zip(params, args):
            env[param] = arg
        tree = definition.tree
        while isinstance(tree, T.Split):
            found = self.force(env[tree.name])
            kind = type(found)
            if kind is VCon:
                case = next((case for case in tree.cases if case[0] == found.name), None)
                if case is None:
                    raise PathError(f"{name} has no case for {found.name}")
                _, fields, dims, tree = case
                env = {**env, **dict(zip(fields, found.args)), **dict(zip(dims, found.dims))}
            elif kind is VBox:
                position = next((k for k, (param, _) in enumerate(params) if param == tree.name), None)
                if position is None:
                    return NCall(name, shift, args)
                return self._call_on_box(name, shift, args, position, found)
            else:
                return NCall(name, shift, args)
        return self.evaluate(tree.body, env)

    def _call_on_box(self, name, shift, args, position, box):
        """A function maps a box to a box in its result type."""
        def at(value):
            return args[:position] + (value,) + args[position + 1:]

        direction = fresh()
        filled = self.fill_box(box, atom(direction))
        definition = self.signature[name]
        env = {SHIFT: shift, **{param: arg for (param, _), arg in zip(definition.params, at(filled))}}
        line = self.evaluate(definition.result, env)
        sides = [
            (face, Lazy(lambda side=side: self.call(name, shift, at(self.act(side, {box.name: atom(direction)})))))
            for face, side in box.sides
        ]
        return self.comp(direction, line, self.call(name, shift, at(box.base)), sides)

    def fill_box(self, box, dim):
        """The inside of a box, from the bottom at 0 to the lid at 1."""
        inner = fresh()
        sides = [(face, self.act(side, {box.name: meet(dim, atom(inner))})) for face, side in box.sides]
        sides += [(face, box.base) for face in solutions(dim, 0)]
        return self.box(box.type, inner, box.base, sides)

    # -- data --------------------------------------------------------------

    def construct(self, name, kind, args, dims):
        if dims:
            constructor = self.constructor(name)
            env = self._fields(constructor, kind, args)
            env.update(zip(constructor.dims, dims))
            for face, side in constructor.sides:
                if any(not found for found in self.faces(face, env)):
                    return self.evaluate(side, env)
        return VCon(name, kind, args, dims)

    def _fields(self, constructor, kind, args):
        kind = self.force(kind)
        data = self.signature[kind.name]
        env = {SHIFT: kind.shift, **{param: arg for (param, _), arg in zip(data.params, kind.args)}}
        env.update((field, arg) for (field, _), arg in zip(constructor.fields, args))
        return env

    def has_paths(self, name):
        return any(con.dims for con in self.signature[name].constructors)

    def is_plain(self, name, seen=()):
        """Whether the type has no parameters and only such types in its fields."""
        data = self.signature[name]
        return not data.params and all(
            isinstance(kind, T.DataType) and (kind.name in (name, *seen) or self.is_plain(kind.name, (name, *seen)))
            for con in data.constructors for _, kind in con.fields
        )

    def box(self, kind, name, base, sides):
        """A box in a type with path constructors; it is an element of its own."""
        for face, side in sides:
            if not face:
                return self.force(self.act(side, {name: ONE}))
        return VBox(kind, name, base, sides)

    # -- glueing -----------------------------------------------------------

    def glue(self, base, sides):
        for face, (kind, _) in sides:
            if not face:
                return self.force(kind)
        return VGlue(base, sides)

    def glue_intro(self, base, sides, kind):
        for face, side in sides:
            if not face:
                return self.force(side)
        return VGlueIntro(base, sides, kind)

    def unglue(self, value, base, sides):
        """What lies under ``value`` in ``base``."""
        for face, (_, equivalence) in sides:
            if not face:
                return self.apply(self.part(equivalence, 0), value)
        value = self.force(value)
        if type(value) is VGlueIntro:
            return self.force(value.base)
        return NUnglue(value, base, sides)

    # -- boxes -------------------------------------------------------------

    def comp(self, name, line, base, sides):
        """The lid of the box over the line ``line`` of types in the direction ``name``."""
        for face, side in sides:
            if not face:
                return self.force(self.act(side, {name: ONE}))
        shape = self.force(line)
        kind = type(shape)
        if kind is VPath:
            other = fresh()
            here = atom(other)
            inner = self.act(shape.type, {shape.name: here})
            walls = [(face, Lazy(lambda side=side: self.at(side, here))) for face, side in sides]
            walls.append((frozenset([(other, 0)]), shape.start))
            walls.append((frozenset([(other, 1)]), shape.end))
            return VLine(other, self.comp(name, inner, Lazy(lambda: self.at(base, here)), walls))
        if kind is VSigma:
            firsts = [(face, Lazy(lambda side=side: self.part(side, 0))) for face, side in sides]
            seconds = [(face, Lazy(lambda side=side: self.part(side, 1))) for face, side in sides]
            bottom = Lazy(lambda: self.part(base, 0))
            first = self.comp(name, shape.domain, bottom, firsts)
            along = Lazy(lambda: self.fill(name, shape.domain, bottom, firsts))
            second = Lazy(lambda: self.comp(
                name, self.enter(shape.closure, along), Lazy(lambda: self.part(base, 1)), seconds
            ))
            return VPair(first, second)
        if kind is VPi:
            return VLam(Carried(name, shape, base, sides))
        if kind is VUniverse:
            return self._comp_universe(name, base, sides)
        if kind is VGlue:
            return self._comp_glue(name, shape, base, sides)
        if kind is VData:
            return self._comp_data(name, shape, base, sides)
        return NComp(name, shape, base, sides)

    def fill(self, name, line, base, sides):
        """The inside of a box as a value in the direction ``name``."""
        inner = fresh()
        sub = {name: meet(atom(name), atom(inner))}
        walls = self.act_sides(sides, sub)
        walls.append((frozenset([(name, 0)]), base))
        return self.comp(inner, self.act(line, sub), base, walls)

    def _carried(self, box, arg):
        """The lid of a box of functions at ``arg``: carry ``arg`` to the box and back."""
        name, shape = box.name, self.force(box.type)
        inner = fresh()
        # From 1, where ``arg`` lives, down to the place ``name``.
        down = self.act(shape.domain, {name: join(atom(name), negate(atom(inner)))})
        along = self.comp(inner, down, arg, [(frozenset([(name, 1)]), arg)])
        bottom = Lazy(lambda: self.apply(box.base, self.act(along, {name: ZERO})))
        walls = [(face, Lazy(lambda side=side: self.apply(side, along))) for face, side in box.sides]
        return self.comp(name, self.enter(shape.closure, along), bottom, walls)

    def _comp_universe(self, name, base, sides):
        glued = []
        for face, side in sides:
            top = self.act(side, {name: ONE})
            inner = fresh()
            back = self.act(side, {name: negate(atom(inner))})
            line = self.evaluate(EQUIVALENCE, {"A": top, "B": back})
            start = self.evaluate(IDENTITY, {"A": top})
            glued.append((face, (top, Lazy(lambda i=inner, a=line, b=start: self.comp(i, a, b, [])))))
        return self.glue(base, glued)

    def _comp_glue(self, name, shape, base, sides):
        """The lid of a box in a glued type.

        First the lid in the base, then corrected so that it lies under an
        element of each side, which the equivalence gives.
        """
        act, top = self.act, {name: ONE}
        bottom_sides = self.act_sides(shape.sides, {name: ZERO})
        low = Lazy(lambda: self.unglue(base, act(shape.base, {name: ZERO}), bottom_sides))
        walls = []
        for face, side in sides:
            under = F.as_substitution(face)
            walls.append((face, Lazy(lambda side=side, under=under: self.unglue(
                act(side, under), act(shape.base, under), self.act_sides(shape.sides, under)
            ))))
        lid = self.comp(name, shape.base, low, walls)
        final = act(shape.base, top)
        settled = [(face, act(wall, top)) for face, wall in walls]

        # Sides that are there all along have their own lid.
        turn = fresh()
        always, elements = [], []
        for face, (kind, equivalence) in shape.sides:
            if any(direction == name for direction, _ in face):
                continue
            under = F.as_substitution(face)
            here = act(kind, under)
            start, around = act(base, under), self.act_sides(sides, under)
            inside = self.fill(name, here, start, around)
            forward = act(equivalence, under)
            images = [
                (other, Lazy(lambda side=side, forward=forward, other=other: self.apply(
                    self.part(act(forward, F.as_substitution(other)), 0), side
                )))
                for other, side in around
            ]
            images.append((
                frozenset([(turn, 1)]),
                Lazy(lambda forward=forward, inside=inside: self.apply(self.part(forward, 0), inside)),
            ))
            foot = Lazy(lambda forward=forward, start=start: self.apply(
                self.part(act(forward, {name: ZERO}), 0), start
            ))
            always.append((face, self.comp(name, act(shape.base, under), foot, images)))
            elements.append((face, act(inside, top)))
        lid = self.comp(turn, final, lid, always + settled)

        parts, bends = [], []
        bend = fresh()
        known = elements + [(face, act(side, top)) for face, side in sides]
        for face, (kind, equivalence) in self.act_sides(shape.sides, top):
            under = F.as_substitution(face)
            point = act(lid, under)
            still = [
                (other, VPair(element, VLine(fresh(), point)))
                for other, element in self.act_sides(known, under)
            ]
            contracted = self.apply(self.part(act(equivalence, under), 1), point)
            fiber = self._extend(self.fiber(act(kind, under), act(final, under), act(equivalence, under), point),
                                 contracted, still)
            parts.append((face, self.part(fiber, 0)))
            bends.append((face, self.at(self.part(fiber, 1), atom(bend))))
        result = self.comp(bend, final, lid, bends + settled)
        return self.glue_intro(result, parts, act(shape, top))

    def fiber(self, kind, base, equivalence, point):
        return self.evaluate(FIBER, {"A": kind, "B": base, "f": self.part(equivalence, 0), "y": point})

    def _extend(self, kind, contracted, partial):
        """An element of a contractible type that is ``partial`` where that is given."""
        turn = fresh()
        to = self.part(contracted, 1)
        return self.comp(
            turn, kind, self.part(contracted, 0),
            [(face, Lazy(lambda e=element: self.at(self.apply(to, e), atom(turn)))) for face, element in partial],
        )

    def _comp_data(self, name, shape, base, sides):
        if self.has_paths(shape.name):
            other = fresh()
            walls = []
            for face, side in sides:
                inner = fresh()
                line = self.act(shape, {name: join(atom(other), atom(inner))})
                walls.append((face, self.move(inner, line, atom(other), self.act(side, {name: atom(other)}))))
            return self.box(self.act(shape, {name: ONE}), other, self.move(name, shape, ZERO, base), walls)
        base = self.force(base)
        if not sides and self.is_plain(shape.name):
            return base
        walls = [(face, self.force(side)) for face, side in sides]
        if type(base) is not VCon or any(
            type(side) is not VCon or side.name != base.name for _, side in walls
        ):
            return NComp(name, shape, base, sides)
        constructor = self.constructor(base.name)
        env = self._fields(constructor, shape, ())
        args = []
        for index, (field, kind) in enumerate(constructor.fields):
            line = self.evaluate(kind, env)
            around = [(face, side.args[index]) for face, side in walls]
            inside = self.fill(name, line, base.args[index], around)
            env[field] = inside
            args.append(self.act(inside, {name: ONE}))
        return VCon(base.name, self.act(shape, {name: ONE}), tuple(args), ())

    def move(self, name, line, still, value):
        """``value`` carried along a line of types with path constructors.

        Where ``still`` is 1 the line is constant and nothing happens.
        """
        value = self.force(value)
        if still == ONE:
            return value
        shape = self.force(line)
        if type(shape) is not VData:
            return NMove(name, line, still, value)
        if self.is_plain(shape.name):
            return value
        end = self.act(shape, {name: ONE})
        if type(value) is VBox:
            sides = [(face, self.move(name, shape, still, side)) for face, side in value.sides]
            return self.box(end, value.name, self.move(name, shape, still, value.base), sides)
        if type(value) is not VCon:
            return NMove(name, shape, still, value)
        constructor = self.constructor(value.name)
        env = self._fields(constructor, shape, ())
        args = []
        for (field, kind), arg in zip(constructor.fields, value.args):
            inside = self._carry(name, self.evaluate(kind, env), still, arg)
            env[field] = inside
            args.append(self.act(inside, {name: ONE}))
        moved_value = self.construct(value.name, end, tuple(args), value.dims)
        if not value.dims:
            return moved_value
        # A side may move differently than the fields it is made of; bend it back.
        bend, other = fresh(), fresh()
        env.update(zip(constructor.dims, value.dims))
        walls = [(face, value) for face in solutions(still, 1)]
        for face, side in constructor.sides:
            for found in self.faces(face, env):
                under = F.as_substitution(found)
                element = self.act(self.evaluate(side, env), under)
                element = self.act(element, {name: negate(atom(bend))})
                rest = self.act(shape, {**under, name: join(negate(atom(bend)), atom(other))})
                stays = join(substitute(still, under), negate(atom(bend)))
                walls.append((found, self.move(other, rest, stays, element)))
        return self.box(end, bend, moved_value, walls)

    def _carry(self, name, line, still, value):
        """``value`` carried from 0 to the place ``name``."""
        other = fresh()
        along = self.act(line, {name: meet(atom(name), atom(other))})
        stays = join(still, negate(atom(name)))
        shape = self.force(along)
        if type(shape) is VData and self.has_paths(shape.name):
            return self.move(other, shape, stays, value)
        return self.comp(other, along, value, [(face, value) for face in solutions(stays, 1)])

    # -- comparison --------------------------------------------------------

    def equal(self, left, right, kind=None):
        """Whether two values are the same by computation.

        ``kind`` is their type where it is known. It is only needed to find the
        ends of unknown paths.
        """
        if left is right:
            return True
        if type(left) is Lazy and type(right) is Lazy:
            left, right = self.outline(left), self.outline(right)
            if left is right:
                return True
            if type(left) is Lazy and type(right) is Lazy and left.call and right.call and self._same_call(
                left.call, right.call
            ):
                return True
        written = left, right
        left, right = self.force(left), self.force(right)
        if left is right:
            return True
        one, two = type(left), type(right)
        if one is NMeta or two is NMeta:
            # An unknown gets the other side as it was written, which is shorter.
            return self.solve(left, written[1]) or self.solve(right, written[0])
        if one is NApp and self._solve_function(left, written[1]) or (
            two is NApp and self._solve_function(right, written[0])
        ):
            return True
        shape = None if kind is None else self.force(kind)
        if one is VLam or two is VLam:
            found = shape if type(shape) is VPi else self._function(left) or self._function(right)
            arg = NVar(("v", fresh()), VUniverse(0) if found is None else found.domain)
            return self.equal(
                self.open(left, arg), self.open(right, arg),
                None if found is None else Lazy(lambda: self.enter(found.closure, arg)),
            )
        if one is VPair or two is VPair:
            (first, second), (other, last) = (
                (value.first, value.second) if type(value) is VPair else (self.part(value, 0), self.part(value, 1))
                for value in (left, right)
            )
            pair = shape if type(shape) is VSigma else None
            return self.equal(first, other, pair and pair.domain) and self.equal(
                second, last, pair and self.inside(pair.closure, first)
            )
        if one is VLine or two is VLine:
            here = atom(fresh())
            line = Lazy(lambda: self.act(shape.type, {shape.name: here})) if type(shape) is VPath else None
            ends = [
                self.act(value.body, {value.name: here}) if type(value) is VLine else self.at(value, here)
                for value in (left, right)
            ]
            return self.equal(*ends, line)
        if one is VGlueIntro or two is VGlueIntro:
            kind = self.force((left if one is VGlueIntro else right).type)
            return self.equal(
                self.unglue(left, kind.base, kind.sides), self.unglue(right, kind.base, kind.sides), kind.base
            ) and all(
                self.equal(self.act(left, under), self.act(right, under), self.act(side, under))
                for face, (side, _) in kind.sides for under in [F.as_substitution(face)]
            )
        if one is not two:
            return False
        if one is VUniverse:
            return left.level == right.level
        if one is VPi or one is VSigma:
            if not self.equal(left.domain, right.domain):
                return False
            arg = NVar(("v", fresh()), left.domain)
            return self.equal(self.inside(left.closure, arg), self.inside(right.closure, arg))
        if one is VPath:
            here = atom(fresh())
            line = self.act(left.type, {left.name: here})
            return (
                self.equal(line, self.act(right.type, {right.name: here}))
                and self.equal(left.start, right.start, Lazy(lambda: self.act(left.type, {left.name: ZERO})))
                and self.equal(left.end, right.end, Lazy(lambda: self.act(left.type, {left.name: ONE})))
            )
        if one is VData:
            data = self.signature[left.name]
            return (
                left.name == right.name and (left.shift == right.shift or self.is_plain(left.name))
                and self._all_equal(data.params, {SHIFT: left.shift}, left.args, right.args)
            )
        if one is VCon:
            if left.name != right.name or left.dims != right.dims:
                return False
            constructor = self.constructor(left.name)
            return self._all_equal(
                constructor.fields, self._fields(constructor, left.type, ()), left.args, right.args
            )
        if one is NVar:
            return left.name == right.name
        if one is NApp:
            if not self.equal(left.fn, right.fn):
                return False
            found = self._function(self.force(left.fn))
            return self.equal(left.arg, right.arg, found and found.domain)
        if one is NPart:
            return left.index == right.index and self.equal(left.pair, right.pair)
        if one is NAt:
            return left.dim == right.dim and self.equal(left.path, right.path)
        if one is NCall:
            return left.name == right.name and left.shift == right.shift and self._all_equal(
                self.signature[left.name].params, {SHIFT: left.shift}, left.args, right.args
            )
        if one is NUnglue:
            return self.equal(left.value, right.value)
        if one is VGlue:
            return self.equal(left.base, right.base) and self._same_sides(left.sides, right.sides)
        here = {left.name: atom(fresh())}
        there = {right.name: here[left.name]}
        if one is NMove:
            return (
                left.still == right.still and self.equal(self.act(left.type, here), self.act(right.type, there))
                and self.equal(left.value, right.value)
            )
        lines = (left.type, right.type) if one is VBox else (self.act(left.type, here), self.act(right.type, there))
        return self.equal(*lines) and self.equal(left.base, right.base) and self._same_sides(
            [(face, self.act(side, here)) for face, side in left.sides],
            [(face, self.act(side, there)) for face, side in right.sides],
        )

    def _same_call(self, one, other):
        """Whether the same definition is applied to equal arguments."""
        (name, shift, lefts), (second, moved_by, rights) = one, other
        if name != second or shift != moved_by:
            return False
        mark = len(Meta.trail)
        if self._all_equal(self.signature[name].params, {SHIFT: shift}, lefts, rights):
            return True
        Meta.undo(mark)
        return False

    def _function(self, value):
        """The type of a function whose value is stuck or a box, if it is known."""
        if type(value) is VLam:
            closure = value.closure
            return self.act(self.force(closure.type), {closure.name: ONE}) if type(closure) is Carried else None
        if type(value) is NMeta:
            return None
        kind = self.type_of(value)
        return kind if type(kind) is VPi else None

    def _all_equal(self, params, env, lefts, rights):
        """Arguments for ``params``, whose types may mention the earlier ones."""
        if len(lefts) != len(rights):
            return False
        env = dict(env)
        for (name, kind), left, right in zip(params, lefts, rights):
            if not self.equal(left, right, Lazy(lambda kind=kind, env=dict(env): self.evaluate(kind, env))):
                return False
            env[name] = left
        return True

    def _same_sides(self, lefts, rights):
        """Each face of one system lies in one of the other, with equal sides."""
        def covered(faces, others):
            return all(any(other <= face for other, _ in others) for face, _ in faces)

        if not (covered(lefts, rights) and covered(rights, lefts)):
            return False
        for one, left in lefts:
            for two, right in rights:
                common = F.both(one, two)
                if common is None:
                    continue
                under = F.as_substitution(common)
                pairs = zip(left, right) if type(left) is tuple else [(left, right)]
                if not all(self.equal(self.act(a, under), self.act(b, under)) for a, b in pairs):
                    return False
        return True

    def _solve_function(self, value, other):
        """An unknown at different variables is the function that gives ``other`` there."""
        found = []
        while type(value) is NApp:
            arg = self.force(value.arg)
            if type(arg) is not NVar or arg.name in found:
                return False
            found.append(arg.name)
            value = self.force(value.fn)
        if type(value) is not NMeta:
            return False
        for name in found:
            other = VLam(Opened(name, other))
        return Meta.solve(value, other)

    def solve(self, left, right):
        """Unknowns belong to the reader of source text; the kernel has none."""
        return Meta.solve(left, right)

    def within(self, small, large):
        """Whether the elements of ``small`` may be used as those of ``large``."""
        small, large = self.force(small), self.force(large)
        if type(small) is VUniverse and type(large) is VUniverse:
            return small.level <= large.level
        if type(small) is type(large) and type(small) in (VPi, VSigma):
            domains = self.equal(small.domain, large.domain) if type(small) is VPi else (
                self.within(small.domain, large.domain)
            )
            arg = NVar(("v", fresh()), small.domain)
            return domains and self.within(self.enter(small.closure, arg), self.enter(large.closure, arg))
        return self.equal(small, large)


def function_type(params, result):
    for name, kind in reversed(params):
        result = T.Pi(name, kind, result)
    return result


# -- equivalences --------------------------------------------------------------------

def _path(kind, start, end):
    return T.Path("_", kind, start, end)


_A, _B, _f, _y, _x, _c, _z = (T.Var(name) for name in "ABfyxcz")

#: Where ``f: A -> B`` takes the value ``y``.
FIBER = T.Sigma("x", _A, _path(_B, _y, T.App(_f, _x)))


def contractible(kind):
    return T.Sigma("c", kind, T.Pi("z", kind, _path(kind, _c, _z)))


#: Functions from ``A`` to ``B`` that take each value at one place only.
EQUIVALENCE = T.Sigma("f", T.Pi("_", _A, _B), T.Pi("y", _B, contractible(FIBER)))

IDENTITY = T.Pair(
    T.Lam("x", _x),
    T.Lam("y", T.Pair(
        T.Pair(_y, T.Line("i", _y)),
        T.Lam("z", T.Line("i", T.Pair(
            T.At(T.Part(_z, 1), "i"), T.Line("j", T.At(T.Part(_z, 1), ("&", "i", "j")))
        ))),
    )),
)
