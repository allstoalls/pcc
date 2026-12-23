"""The typing rules of the path theory.

A declaration is accepted if every term in it has the type its place requires,
every match covers all constructors, the sides of every cube agree where they
meet, and recursion goes down to parts of an argument.
"""

from __future__ import annotations

from . import formula as F
from . import terms as T
from .formula import ONE, ZERO, atom, fresh
from .values import (
    EQUIVALENCE, SHIFT, Machine, NVar, PathError, VCon, VData, VPath, VPi, VSigma, VUniverse,
)


class Rejected(PathError):
    pass


class Context:
    """Names with their values and types, and the directions around a place."""

    def __init__(self, env=None, types=None):
        self.env = env or {}
        self.types = types or {}

    def with_variable(self, name, kind, value=None):
        if value is None:
            value = NVar(("x", fresh()), kind)
        return Context({**self.env, name: value}, {**self.types, name: kind})

    def with_direction(self, name, direction=None):
        types = {key: kind for key, kind in self.types.items() if key != name}
        return Context({**self.env, name: atom(fresh() if direction is None else direction)}, types)

    def moved(self, machine, sub):
        """The context on a face, or after a variable was found."""
        if not sub:
            return self
        return Context(
            {
                name: F.substitute(value, sub) if isinstance(value, frozenset) else machine.act(value, sub)
                for name, value in self.env.items()
            },
            {name: machine.act(kind, sub) for name, kind in self.types.items()},
        )


class Kernel:
    def __init__(self):
        self.signature = {}
        self.machine = Machine(self.signature)
        self.order = []

    # -- types -------------------------------------------------------------

    def level_of(self, context, term):
        """The universe that the type ``term`` belongs to."""
        kind = self.machine.force(self.infer(context, term))
        if type(kind) is not VUniverse:
            raise Rejected("this is used as a type but is none")
        return kind.level

    def value(self, context, term):
        return self.machine.evaluate(term, context.env)

    def later(self, context, term):
        return self.machine.later(term, context.env)

    # -- terms -------------------------------------------------------------

    def check(self, context, term, kind):
        """Require that ``term`` has the type ``kind``."""
        shape = self.machine.force(kind)
        if isinstance(term, T.Lam):
            if type(shape) is not VPi:
                raise Rejected("a function stands where its type is no function type")
            inner = context.with_variable(term.name, shape.domain)
            self.check(inner, term.body, self.machine.enter(shape.closure, inner.env[term.name]))
            return
        if isinstance(term, T.Pair):
            if type(shape) is not VSigma:
                raise Rejected("a pair stands where its type is no type of pairs")
            self.check(context, term.first, shape.domain)
            first = self.later(context, term.first)
            self.check(context, term.second, self.machine.enter(shape.closure, first))
            return
        if isinstance(term, T.Line):
            if type(shape) is not VPath:
                raise Rejected("a path stands where its type is no type of paths")
            direction = fresh()
            inner = context.with_direction(term.name, direction)
            line = self.machine.act(shape.type, {shape.name: atom(direction)})
            self.check(inner, term.body, line)
            body = self.later(inner, term.body)
            for end, point in ((ZERO, shape.start), (ONE, shape.end)):
                sub = {direction: end}
                if not self.machine.equal(self.machine.act(body, sub), point, self.machine.act(line, sub)):
                    raise Rejected(f"the path does not {'start' if end == ZERO else 'end'} where its type says")
            return
        if isinstance(term, T.Let):
            self.level_of(context, term.type)
            declared = self.value(context, term.type)
            self.check(context, term.value, declared)
            self.check(
                context.with_variable(term.name, declared, self.later(context, term.value)), term.body, shape
            )
            return
        found = self.infer(context, term)
        if not self.machine.within(found, shape):
            raise Mismatch(found, shape)

    def infer(self, context, term):
        machine = self.machine
        if isinstance(term, T.Var):
            if term.name not in context.types:
                raise Rejected(f"{term.name} is used outside its scope")
            return context.types[term.name]
        if isinstance(term, T.Universe):
            return VUniverse(term.level + 1)
        if isinstance(term, (T.Pi, T.Sigma)):
            level = self.level_of(context, term.domain)
            inner = context.with_variable(term.name, self.later(context, term.domain))
            return VUniverse(max(level, self.level_of(inner, term.body)))
        if isinstance(term, T.App):
            kind = machine.force(self.infer(context, term.fn))
            if type(kind) is not VPi:
                raise Rejected("something that is no function is applied")
            self.check(context, term.arg, kind.domain)
            return machine.enter(kind.closure, self.later(context, term.arg))
        if isinstance(term, T.Part):
            kind = machine.force(self.infer(context, term.pair))
            if type(kind) is not VSigma or term.index not in (0, 1):
                raise Rejected("a part is taken of something that is no pair")
            if term.index == 0:
                return kind.domain
            return machine.enter(kind.closure, machine.part(self.value(context, term.pair), 0))
        if isinstance(term, T.Path):
            inner = context.with_direction(term.name)
            level = self.level_of(inner, term.type)
            for name, point, end in ((term.name, term.start, ZERO), (term.name, term.end, ONE)):
                self.check(context, point, self.value(Context({**context.env, name: end}), term.type))
            return VUniverse(level)
        if isinstance(term, T.At):
            kind = machine.force(self.infer(context, term.path))
            if type(kind) is not VPath:
                raise Rejected("something that is no path is read at a place")
            return machine.act(kind.type, {kind.name: machine.dim(term.dim, context.env)})
        if isinstance(term, T.Comp):
            return self.infer_box(context, term)
        if isinstance(term, T.Glue):
            level = self.level_of(context, term.base)
            for under, (kind, equivalence) in self.clauses(context, term.sides):
                level = max(level, self.level_of(under, kind))
                self.check(under, equivalence, machine.evaluate(EQUIVALENCE, {
                    "A": self.later(under, kind), "B": self.value(under, term.base),
                }))
            self.agree(context, term.sides)
            return VUniverse(level)
        if isinstance(term, T.GlueIntro):
            self.level_of(context, term.type)
            kind = self.value(context, term.type)
            if not isinstance(term.type, T.Glue):
                raise Rejected("an element is glued without saying what its type glues")
            self.check(context, term.base, self.value(context, term.type.base))
            wanted = machine.sides(term.type.sides, context.env)
            given = machine.sides(term.sides, context.env)
            if not self.same_faces([face for face, _ in wanted], [face for face, _ in given]):
                raise Rejected("a glued element has other sides than its type")
            for under, side in self.clauses(context, term.sides):
                for inner, (side_type, equivalence) in self.clauses(under, term.type.sides):
                    self.check(inner, side, self.value(inner, side_type))
                    image = machine.apply(machine.part(self.value(inner, equivalence), 0), self.later(inner, side))
                    if not machine.equal(image, self.value(inner, term.base), self.value(inner, term.type.base)):
                        raise Rejected("a side of a glued element does not lie over its base")
            self.agree(context, term.sides)
            return kind
        if isinstance(term, T.Unglue):
            glued = T.Glue(term.base, term.sides)
            self.level_of(context, glued)
            self.check(context, term.value, self.value(context, glued))
            return self.value(context, term.base)
        if isinstance(term, T.Let):
            declared = self.declared(context, term.type)
            self.check(context, term.value, declared)
            return self.infer(
                context.with_variable(term.name, declared, self.later(context, term.value)), term.body
            )
        if isinstance(term, T.Const):
            definition = self.signature.get(term.name)
            if not isinstance(definition, T.Definition) or term.shift < 0:
                raise Rejected(f"{term.name} is not defined")
            return machine.result_type(term.name, term.shift, ())
        if isinstance(term, T.DataType):
            data = self.signature.get(term.name)
            if not isinstance(data, T.Data) or term.shift < 0:
                raise Rejected(f"{term.name} is no data type")
            self.arguments(context, data.params, term.args, {SHIFT: term.shift}, term.name)
            return VUniverse(data.level + term.shift)
        if isinstance(term, T.Con):
            data = machine.data_of(term.name)
            constructor = machine.constructor(term.name)
            if term.shift < 0 or len(term.dims) != len(constructor.dims):
                raise Rejected(f"{term.name} has {len(constructor.dims)} directions")
            env = self.arguments(context, data.params, term.params, {SHIFT: term.shift}, term.name)
            self.arguments(context, constructor.fields, term.args, env, term.name)
            for dim in term.dims:
                machine.dim(dim, context.env)
            return VData(data.name, term.shift, tuple(self.later(context, arg) for arg in term.params))
        raise Rejected(f"the type of this {type(term).__name__} has to be written")

    def declared(self, context, term):
        self.level_of(context, term)
        return self.value(context, term)

    def arguments(self, context, params, args, env, name):
        """Check ``args`` for ``params``; returns ``env`` with their values."""
        if len(params) != len(args):
            raise Rejected(f"{name} takes {len(params)} arguments, not {len(args)}")
        env = dict(env)
        for (param, kind), arg in zip(params, args):
            self.check(context, arg, self.machine.evaluate(kind, env))
            env[param] = self.later(context, arg)
        return env

    # -- systems -----------------------------------------------------------

    def clauses(self, context, sides):
        """Each side with the context on each part of its face."""
        for face, side in sides:
            for found in self.machine.faces(face, context.env):
                yield context.moved(self.machine, F.as_substitution(found)), side

    def agree(self, context, sides):
        """Require that the sides are equal where their faces meet."""
        machine = self.machine
        found = machine.sides(sides, context.env)
        for index, (one, left) in enumerate(found):
            for two, right in found[index + 1:]:
                common = F.both(one, two)
                if common is None:
                    continue
                under = F.as_substitution(common)
                pairs = zip(left, right) if isinstance(left, tuple) else [(left, right)]
                for a, b in pairs:
                    if not machine.equal(machine.act(a, under), machine.act(b, under)):
                        raise Rejected("two sides differ where they meet")

    @staticmethod
    def same_faces(ones, others):
        return all(any(b <= a for b in others) for a in ones) and all(any(a <= b for a in ones) for b in others)

    def infer_box(self, context, term):
        machine = self.machine
        direction = fresh()
        inner = context.with_direction(term.name, direction)
        self.level_of(inner, term.type)
        line = self.value(inner, term.type)
        self.check(context, term.base, machine.act(line, {direction: ZERO}))
        base = self.later(context, term.base)
        for face, side in term.sides:
            if any(_uses(dim, term.name) for dim, _ in face):
                raise Rejected("the face of a side cannot move along the box")
            for found in machine.faces(face, context.env):
                under = F.as_substitution(found)
                there = inner.moved(machine, under)
                kind = machine.act(line, under)
                self.check(there, side, kind)
                bottom = {direction: ZERO}
                if not machine.equal(
                    machine.act(self.later(there, side), bottom), machine.act(base, under), machine.act(kind, bottom)
                ):
                    raise Rejected("a side does not stand on the bottom of its box")
        self.agree(inner, term.sides)
        return machine.act(line, {direction: ONE})

    # -- declarations ------------------------------------------------------

    def new_name(self, *names):
        for name in names:
            if name in self.signature or ("constructor", name) in self.signature:
                raise Rejected(f"{name} is declared twice")

    def telescope(self, params, context):
        levels = [0]
        for name, kind in params:
            levels.append(self.level_of(context, kind))
            context = context.with_variable(name, self.later(context, kind))
        return context, max(levels)

    def add_data(self, data):
        """Declare a type by its constructors, points and paths alike."""
        self.new_name(data.name, *(con.name for con in data.constructors))
        if len({name for name, _ in data.params}) != len(data.params) or data.level < 0:
            raise Rejected(f"{data.name}: parameters need different names")
        context, _ = self.telescope(data.params, Context())
        own = T.DataType(data.name, tuple(T.Var(name) for name, _ in data.params))
        names = [data.name]
        self.signature[data.name] = T.Data(data.name, data.params, data.level, ())
        try:
            for index, constructor in enumerate(data.constructors):
                self._check_constructor(data, own, constructor, context)
                self.signature[("constructor", constructor.name)] = data.name
                names.append(("constructor", constructor.name))
                self.signature[data.name] = T.Data(
                    data.name, data.params, data.level, data.constructors[: index + 1]
                )
        except BaseException:
            for name in names:
                del self.signature[name]
            raise
        self.order.append(data.name)

    def _check_constructor(self, data, own, constructor, context):
        name = constructor.name
        params = [param for param, _ in data.params]
        fields = [field for field, _ in constructor.fields]
        if len({*params, *fields, *constructor.dims}) != len(params) + len(fields) + len(constructor.dims):
            raise Rejected(f"{name}: parameters, fields and directions need different names")
        for field, kind in constructor.fields:
            if self.level_of(context, kind) > data.level:
                raise Rejected(f"{name}: the field {field} is larger than its type")
            self._positive(kind, own, name)
            context = context.with_variable(field, self.later(context, kind))
        for direction in constructor.dims:
            context = context.with_direction(direction)
        if constructor.sides and not constructor.dims:
            raise Rejected(f"{name}: a point has no sides")
        for face, side in constructor.sides:
            # So a side is named by directions alone, and moves with them.
            if any(dim not in constructor.dims for dim, _ in face) or not face:
                raise Rejected(f"{name}: a face is given by the directions of the constructor")
        for under, side in self.clauses(context, constructor.sides):
            self.check(under, side, self.value(under, own))
        self.agree(context, constructor.sides)

    def _positive(self, kind, own, name):
        """The type itself occurs in a field only as what functions and paths give."""
        if not T.mentions(kind, own.name):
            return
        if kind == own:
            return
        if isinstance(kind, T.Pi) and not T.mentions(kind.domain, own.name):
            self._positive(kind.body, own, name)
            return
        if isinstance(kind, T.Path) and not any(_mentions_type(end, own.name) for end in (kind.start, kind.end)):
            self._positive(kind.type, own, name)
            return
        raise Rejected(f"{name}: the type occurs in a field where it may not")

    def add_definition(self, definition):
        self.new_name(definition.name)
        params = [name for name, _ in definition.params]
        if len(set(params)) != len(params):
            raise Rejected(f"{definition.name}: parameters need different names")
        context, _ = self.telescope(definition.params, Context())
        self.level_of(context, definition.result)
        bare = T.Definition(definition.name, definition.params, definition.result, None)
        self.signature[definition.name] = bare
        try:
            Descent(definition).check()
            self.signature[definition.name] = definition if self._has_paths(definition.tree) else bare
            here = Here(definition, {name: context.env[name] for name in params}, params, ())
            self._check_tree(context, definition.tree, self.later(context, definition.result), here)
        except BaseException:
            del self.signature[definition.name]
            raise
        self.signature[definition.name] = definition
        self.order.append(definition.name)

    def _has_paths(self, tree):
        """Whether the sides of a cube need the definition itself to compute."""
        return isinstance(tree, T.Split) and any(dims or self._has_paths(sub) for _, _, dims, sub in tree.cases)

    def _check_tree(self, context, tree, goal, here):
        if isinstance(tree, T.Leaf):
            self.check(context, tree.body, goal)
            self._check_borders(context, tree, goal, here)
            return
        machine = self.machine
        name = tree.name
        if name not in context.types:
            raise Rejected(f"{here.definition.name}: {name} is not in scope")
        variable = machine.force(context.env[name])
        if type(variable) is not NVar:
            raise Rejected(f"{here.definition.name}: {name} is known already")
        kind = machine.force(context.types[name])
        if type(kind) is not VData:
            raise Rejected(f"{here.definition.name}: {name} is of no data type")
        data = self.signature[kind.name]
        if [case[0] for case in tree.cases] != [con.name for con in data.constructors]:
            raise Rejected(f"{here.definition.name}: the cases are not the constructors of {data.name}")
        if machine.has_paths(data.name):
            here.require_own(name)
        for (cname, fields, dims, sub), constructor in zip(tree.cases, data.constructors):
            if len(fields) != len(constructor.fields) or len(dims) != len(constructor.dims):
                raise Rejected(f"{here.definition.name}: the case {cname} has other fields")
            if len({*fields, *dims}) != len(fields) + len(dims) or {*fields, *dims} & set(context.env):
                raise Rejected(f"{here.definition.name}: the case {cname} needs new names")
            env = {SHIFT: kind.shift, **{param: arg for (param, _), arg in zip(data.params, kind.args)}}
            inner = context
            made = []
            for field, (own, field_kind) in zip(fields, constructor.fields):
                inner = inner.with_variable(field, machine.evaluate(field_kind, env))
                env[own] = inner.env[field]
                made.append(inner.env[field])
            directions = []
            for direction in dims:
                directions.append(fresh())
                inner = inner.with_direction(direction, directions[-1])
            element = VCon(cname, kind, tuple(made), tuple(atom(direction) for direction in directions))
            sub_context = inner.moved(machine, {variable.name: element})
            self._check_tree(
                sub_context, sub, machine.act(goal, {variable.name: element}),
                here.moved(machine, {variable.name: element}, constructor, env, directions),
            )

    def _check_borders(self, context, tree, goal, here):
        """The value on a cube has to be the value of its sides where these are known."""
        machine = self.machine
        body = self.later(context, tree.body)
        for face in here.borders:
            under = F.as_substitution(face)
            args = tuple(machine.act(here.args[name], under) for name in here.params)
            wanted = machine.call(here.definition.name, 0, args)
            if not machine.equal(machine.act(body, under), wanted, machine.act(goal, under)):
                raise Rejected(f"{here.definition.name}: the case of a path does not agree with its sides")


class Mismatch(Rejected):
    def __init__(self, found, wanted):
        super().__init__("a term does not have the type that its place requires")
        self.found = found
        self.wanted = wanted


class Here:
    """Where in a definition a tree stands: the arguments as they are known there."""

    def __init__(self, definition, args, params, borders):
        self.definition = definition
        self.args = args
        self.params = params
        self.borders = borders

    def require_own(self, name):
        """A box in the argument moves through the whole call, so this has to have a type."""
        kinds = dict(self.definition.params)
        if name not in kinds:
            raise Rejected(
                f"{self.definition.name}: a type with paths is matched only as a parameter; use a second function"
            )
        later = self.params[self.params.index(name) + 1:]
        if any(T.mentions(kinds[other], name) for other in later):
            raise Rejected(
                f"{self.definition.name}: {name} has paths and the type of a later parameter mentions it; "
                f"return a function instead"
            )

    def moved(self, machine, sub, constructor, env, directions):
        borders = list(self.borders)
        names = dict(zip(constructor.dims, directions))
        for face, _ in constructor.sides:
            borders.append(frozenset((names[dim], end) for dim, end in face))
        return Here(
            self.definition, {name: machine.act(value, sub) for name, value in self.args.items()},
            self.params, borders,
        )


class Descent:
    """Recursion has to go down: one argument is a part of the parameter at each call."""

    def __init__(self, definition):
        self.definition = definition
        self.params = [name for name, _ in definition.params]
        self.calls = []

    def check(self):
        name = self.definition.name
        self.tree(self.definition.tree, {})
        if not self.calls:
            return
        for position, (_, kind) in enumerate(self.definition.params):
            if isinstance(kind, T.DataType) and all(
                len(call) > position and call[position] == position for call in self.calls
            ):
                return
        raise Rejected(f"{name}: the recursion does not go down to a part of one argument")

    def tree(self, tree, parts):
        """``parts`` says of which parameter a name is a proper part."""
        if isinstance(tree, T.Leaf):
            self.term(tree.body, parts)
            return
        whole = self.params.index(tree.name) if tree.name in self.params else parts.get(tree.name)
        for _, fields, dims, sub in tree.cases:
            inner = {name: part for name, part in parts.items() if name not in fields and name not in dims}
            if whole is not None:
                inner.update((field, whole) for field in fields)
            self.tree(sub, inner)

    def term(self, term, parts):
        head, args = term, []
        while isinstance(head, T.App):
            args.append(head.arg)
            head = head.fn
        if isinstance(head, T.Const) and head.name == self.definition.name:
            if head.shift:
                raise Rejected(f"{head.name} calls itself in another universe")
            args.reverse()
            self.calls.append([self.part_of(arg, parts) for arg in args])
            for arg in args:
                self.term(arg, parts)
            return
        bound = self.bound(term)
        inner = {name: part for name, part in parts.items() if name not in bound} if bound else parts
        for child in T.children(term):
            self.term(child, inner)

    @staticmethod
    def bound(term):
        name = getattr(term, "name", None)
        return (name,) if isinstance(term, (T.Lam, T.Pi, T.Sigma, T.Path, T.Line, T.Comp, T.Let)) else ()

    def part_of(self, term, parts):
        """The parameter that ``term`` is a proper part of."""
        while isinstance(term, (T.App, T.At)):
            term = term.fn if isinstance(term, T.App) else term.path
        return parts.get(term.name) if isinstance(term, T.Var) else None


def _uses(dim, name):
    return dim == name if not isinstance(dim, tuple) else any(_uses(item, name) for item in dim[1:])


def _mentions_type(term, name):
    """Whether the data type ``name`` itself is written in ``term``."""
    if isinstance(term, T.DataType) and term.name == name:
        return True
    return any(_mentions_type(child, name) for child in T.children(term))


__all__ = ["Context", "Kernel", "Mismatch", "Rejected"]
