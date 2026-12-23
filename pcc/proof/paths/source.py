"""Python syntax to terms of the path theory.

Nothing here is trusted: the kernel reads the finished terms again. This part
finds what the source leaves out, the type parameters above all, and says in
the words of the source what is wrong.
"""

from __future__ import annotations

import ast
from contextlib import contextmanager
from pathlib import Path

from . import formula as F
from . import terms as T
from .formula import ONE, ZERO, fresh
from .kernel import Context, Kernel, Mismatch, Rejected
from .values import (
    EQUIVALENCE, Lazy, Machine, Meta, NApp, NAt, NCall, NComp, NMeta, NMove, NPart, NUnglue, NVar, PathError,
    VBox, VCon, VData, VGlue, VGlueIntro, VLam, VLine, VPair, VPath, VPi, VSigma, VUniverse,
)

RUNTIME = "pcc.proof.paths.runtime"
FORMS = {
    "Data", "Fn", "Glue", "Path", "PathOver", "Pi", "Sigma", "Type", "comp", "fill", "glue", "transport", "unglue",
}
FOLDER = Path(__file__).resolve().parent


class SourceError(Exception):
    def __init__(self, path, line, message):
        super().__init__(f"{path}:{line}: {message}")
        self.path, self.line, self.message = path, line, message


class Wrong(Exception):
    """A mistake in the source at a line."""

    def __init__(self, line, message):
        super().__init__(message)
        self.line = line


class TooSmall(Exception):
    """A type parameter got a type from a larger universe."""

    def __init__(self, by):
        super().__init__(by)
        self.by = by


class Unknown(T.Term):
    """A term that is still to be found, with the names around it."""

    def __init__(self, meta, env):
        self.meta = meta
        self.env = env
        self._used = frozenset(env)


class Placed(T.Term):
    """An unknown in which the direction ``name`` is the place ``dim``."""

    def __init__(self, term, name, dim):
        self.term, self.name, self.dim = term, name, dim
        self._used = T.used(term) | T.used(T.At(T.Universe(0), dim))


class Reader(Machine):
    """The machine, for terms with unknowns in them."""

    def evaluate(self, term, env):
        if type(term) is Placed:
            return self.evaluate(term.term, {**env, term.name: self.dim(term.dim, env)})
        if type(term) is not Unknown:
            return super().evaluate(term, env)
        sub = {}
        for name, value in term.env.items():
            here = env.get(name)
            if here is value or here is None:
                continue
            if isinstance(value, frozenset):
                if here != value and len(value) == 1:
                    ((direction, _),) = next(iter(value))
                    sub[direction] = here
            else:
                value = self.force(value)
                if type(value) is NVar and not (type(here) is NVar and here.name == value.name):
                    sub[value.name] = here
        return self.force(self.act(NMeta(term.meta, ()), sub))


class Scope:
    """What the names around a place of the source stand for."""

    def __init__(self, context, names):
        self.context = context
        self.names = names  # source name -> ("var", name) or ("dim", dim)

    def variable(self, name, core, kind, value=None):
        return Scope(self.context.with_variable(core, kind, value), {**self.names, name: ("var", core)})

    def direction(self, name, core):
        return Scope(self.context.with_direction(core), {**self.names, name: ("dim", core)})

    def alias(self, name, dim):
        return Scope(self.context, {**self.names, name: ("dim", dim)})

    def moved(self, machine, sub):
        return Scope(self.context.moved(machine, sub), self.names)


class Module:
    def __init__(self, session, name, path):
        self.session = session
        self.kernel = session.kernel
        self.machine = Reader(self.kernel.signature)
        self.name = name
        self.path = path
        self.globals = {}
        self.used = set()
        self.unknowns = []
        self.in_short = True  # write calls as they are instead of what they give

    # -- declarations ------------------------------------------------------

    def run(self, tree):
        body = list(tree.body)
        while body:
            node = body.pop(0)
            try:
                if isinstance(node, ast.ImportFrom):
                    self.imports(node)
                elif isinstance(node, ast.ClassDef):
                    members = []
                    while body and isinstance(body[0], ast.ClassDef) and self.base_of(body[0]) == node.name:
                        members.append(body.pop(0))
                    self.data(node, members)
                elif isinstance(node, ast.FunctionDef):
                    self.function(node)
                elif isinstance(node, ast.AnnAssign) and node.value is not None:
                    self.constant(node)
                elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                    pass
                elif isinstance(node, ast.Assign) and self.name_of(node.targets[0]) == "__all__":
                    pass
                else:
                    raise Wrong(node.lineno, "this is no declaration of the path theory")
            except Wrong as error:
                raise SourceError(self.path, error.line, str(error)) from None
            except (PathError, TooSmall) as error:
                raise SourceError(self.path, node.lineno, self.explain(error)) from None

    def explain(self, error):
        if isinstance(error, TooSmall):
            return "a type is too large for its place"
        if isinstance(error, Mismatch):
            return f"{error}: {self.show(error.found)} is given and {self.show(error.wanted)} is required"
        return str(error)

    def imports(self, node):
        if node.module == "__future__":
            return
        if node.module == RUNTIME:
            wrong = [alias.name for alias in node.names if alias.name not in FORMS]
            if wrong:
                raise Wrong(node.lineno, f"{RUNTIME} has no {wrong[0]}")
            return
        module = self.session.load(node.module, node.lineno)
        for alias in node.names:
            if alias.name not in module.globals:
                raise Wrong(node.lineno, f"{node.module} has no {alias.name}")
            self.globals[alias.asname or alias.name] = module.globals[alias.name]

    @staticmethod
    def name_of(node):
        return node.id if isinstance(node, ast.Name) else None

    def base_of(self, node):
        if len(node.bases) != 1:
            return None
        base = node.bases[0]
        return self.name_of(base.value if isinstance(base, ast.Subscript) else base)

    def begin(self):
        self.used = set()
        self.unknowns = []
        Meta.trail.clear()

    def core(self, name):
        """A name for the kernel that this declaration has not used yet."""
        candidate, number = name, 1
        while candidate in self.used:
            number += 1
            candidate = f"{name}'{number}"
        self.used.add(candidate)
        return candidate

    def declare(self, name, line, entry):
        if name in self.globals or name in FORMS:
            raise Wrong(line, f"{name} is declared already")
        self.globals[name] = entry

    def parameters(self, scope, pairs):
        params = []
        for name, node in pairs:
            if node is None:
                raise Wrong(getattr(node, "lineno", 0), f"the parameter {name} needs a type")
            kind, _ = self.type(scope, node)
            core = self.core(name)
            params.append((core, kind))
            scope = scope.variable(name, core, self.later(scope, kind))
        return scope, params

    @staticmethod
    def type_params(node):
        return [(param.name, param.bound) for param in node.type_params]

    def data(self, node, members):
        if self.base_of(node) != "Data":
            raise Wrong(node.lineno, f"{node.name} is no type of the path theory; its constructors follow it at once")
        if any(not isinstance(item, (ast.Pass, ast.Expr)) for item in node.body):
            raise Wrong(node.lineno, "the constructors of a type are classes after it")
        self.begin()
        qualified = f"{self.name}.{node.name}"
        scope, params = self.parameters(Scope(Context(), {}), self.type_params(node))
        params = tuple((name, self.finished(kind)) for name, kind in params)
        self.declare(node.name, node.lineno, ("data", qualified, len(params)))
        constructors, level = [], 0
        signature = self.kernel.signature
        held = [qualified]
        signature[qualified] = T.Data(qualified, params, 0, ())
        try:
            for member in members:
                constructor, needs = self.constructor(node, member, params, scope)
                level = max(level, needs)
                constructors.append(constructor)
                signature[("constructor", constructor.name)] = qualified
                held.append(("constructor", constructor.name))
                signature[qualified] = T.Data(qualified, params, level, tuple(constructors))
        finally:
            for name in held:
                del signature[name]
        self.kernel.add_data(T.Data(qualified, params, level, tuple(constructors)))

    def constructor(self, parent, node, params, scope):
        if [name for name, _ in self.type_params(node)] != [name for name, _ in self.type_params(parent)]:
            raise Wrong(node.lineno, f"{node.name} takes the parameters of {parent.name}")
        base = node.bases[0]
        given = []
        if isinstance(base, ast.Subscript):
            given = base.slice.elts if isinstance(base.slice, ast.Tuple) else [base.slice]
        names = [item.id if isinstance(item, ast.Name) else None for item in given]
        if names != [name for name, _ in self.type_params(parent)]:
            raise Wrong(node.lineno, f"{node.name} is written {node.name}[...]({parent.name}[...]) with one list")
        fields, dims, sides, level = [], (), (), 0
        fields_done = False
        for item in node.body:
            if isinstance(item, ast.AnnAssign) and item.value is None and not fields_done:
                kind, size = self.type(scope, item.annotation)
                kind = self.finished(kind)
                core = self.core(item.target.id)
                fields.append((core, kind))
                level = max(level, size)
                scope = scope.variable(item.target.id, core, self.later(scope, kind))
            elif isinstance(item, ast.FunctionDef) and item.name == "sides" and not fields_done:
                fields_done = True
                names = [arg.arg for arg in item.args.args]
                for name in names:
                    core = self.core(name)
                    dims += (core,)
                    scope = scope.direction(name, core)
                if len(item.body) != 1 or not isinstance(item.body[0], ast.Return):
                    raise Wrong(item.lineno, "sides returns the known sides, as a dictionary")
                own = T.DataType(f"{self.name}.{parent.name}", tuple(T.Var(name) for name, _ in params))
                sides = tuple(
                    (face, self.finished(self.check(under, side, self.value(under, own))))
                    for face, under, side in self.system(scope, item.body[0].value)
                )
            elif not isinstance(item, (ast.Pass, ast.Expr)):
                raise Wrong(item.lineno, "a constructor has fields and then sides")
        qualified = f"{self.name}.{node.name}"
        self.declare(node.name, node.lineno, ("constructor", qualified, len(params), len(fields), len(dims)))
        return T.Constructor(qualified, tuple(fields), dims, sides), level

    def constant(self, node):
        self.begin()
        scope = Scope(Context(), {})
        kind, _ = self.type(scope, node.annotation)
        body = self.check(scope, node.value, self.value(scope, kind))
        self.define(node.target.id, node.lineno, (), 0, kind, T.Leaf(body))

    def function(self, node):
        self.begin()
        if node.args.vararg or node.args.kwarg or node.args.kwonlyargs or node.args.defaults or node.returns is None:
            raise Wrong(node.lineno, "a function takes plain parameters with types and has a result type")
        pairs = self.type_params(node) + [(arg.arg, arg.annotation) for arg in node.args.args]
        scope, params = self.parameters(Scope(Context(), {}), pairs)
        result, _ = self.type(scope, node.returns)
        params = tuple((name, self.finished(kind)) for name, kind in params)
        result = self.finished(result)
        implicit = len(node.type_params)
        qualified = f"{self.name}.{node.name}"
        self.declare(node.name, node.lineno, ("function", qualified, implicit))
        # The function may call itself; only the kernel looks at what that computes.
        self.kernel.signature[qualified] = T.Definition(qualified, params, result, None)
        try:
            tree = self.tree(scope, node.body, self.value(scope, result), (), (), node.lineno)
            tree = self.finished_tree(tree)
        except BaseException:
            del self.globals[node.name]
            raise
        finally:
            del self.kernel.signature[qualified]
        del self.globals[node.name]
        self.define(node.name, node.lineno, params, implicit, result, tree)

    def define(self, name, line, params, implicit, result, tree):
        qualified = f"{self.name}.{name}"
        definition = T.Definition(qualified, tuple(params), self.finished(result), self.finished_tree(tree))
        self.declare(name, line, ("function", qualified, implicit))
        try:
            self.kernel.add_definition(definition)
        except BaseException:
            del self.globals[name]
            raise

    # -- statements --------------------------------------------------------

    def tree(self, scope, statements, goal, lets, dims, line):
        statements = [
            item for item in statements
            if not (isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant))
        ]
        if not statements:
            raise Wrong(line, "this path does not return a value")
        node, rest = statements[0], statements[1:]
        if isinstance(node, ast.Return) and node.value is not None:
            value = node.value
            if dims:
                if not isinstance(value, ast.Lambda) or len(value.args.args) != len(dims):
                    raise Wrong(node.lineno, f"the case of a path returns a lambda over its {len(dims)} directions")
                for arg, dim in zip(value.args.args, dims):
                    scope = scope.alias(arg.arg, dim)
                value = value.body
            term = self.check(scope, value, goal)
            for name, kind, bound in reversed(lets):
                term = T.Let(name, kind, bound, term)
            return T.Leaf(term)
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0]
            if not isinstance(target, ast.Name):
                raise Wrong(node.lineno, "only names are assigned")
            if isinstance(node, ast.AnnAssign):
                kind, _ = self.type(scope, node.annotation)
                declared = self.value(scope, kind)
                term = self.check(scope, node.value, declared)
            else:
                term, declared = self.infer(scope, node.value)
                kind = self.quote(scope, declared, node.lineno)
            core = self.core(target.id)
            inner = scope.variable(target.id, core, declared, self.later(scope, term))
            return self.tree(inner, rest, goal, lets + ((core, kind, term),), dims, line)
        if isinstance(node, ast.Match) and not rest:
            return self.match(scope, node, goal, lets, dims)
        raise Wrong(node.lineno, "this statement is not read here")

    def match(self, scope, node, goal, lets, dims):
        machine = self.machine
        entry = scope.names.get(self.name_of(node.subject))
        if entry is None or entry[0] != "var":
            raise Wrong(node.lineno, "match looks at a parameter or a name from a pattern")
        core = entry[1]
        variable = machine.force(scope.context.env[core])
        kind = machine.force(scope.context.types[core])
        if type(variable) is not NVar or type(kind) is not VData:
            raise Wrong(node.lineno, f"{node.subject.id} cannot be matched here")
        if dims:
            raise Wrong(node.lineno, "the case of a path does not match again; use a second function")
        data = self.kernel.signature[kind.name]
        cases = {}
        written = node.cases
        if not data.constructors and all(
            isinstance(case.pattern, ast.MatchAs) and case.pattern.name is None for case in written
        ):
            written = []  # ``case _`` where there is nothing to match
        for case in written:
            pattern = case.pattern
            if case.guard or not isinstance(pattern, ast.MatchClass) or pattern.kwd_attrs:
                raise Wrong(pattern.lineno, "a pattern is a constructor with a name for each field")
            found = self.globals.get(self.name_of(pattern.cls))
            if found is None or found[0] != "constructor" or found[1] in cases:
                raise Wrong(pattern.lineno, "this is no new constructor")
            cases[found[1]] = case
        result = []
        for constructor in data.constructors:
            case = cases.pop(constructor.name, None)
            if case is None:
                raise Wrong(node.lineno, f"there is no case for {constructor.name.rpartition('.')[2]}")
            patterns = case.pattern.patterns
            if len(patterns) != len(constructor.fields):
                raise Wrong(case.pattern.lineno, f"{case.pattern.cls.id} has {len(constructor.fields)} fields")
            env = {"^": kind.shift, **{param: arg for (param, _), arg in zip(data.params, kind.args)}}
            inner, names, values = scope, [], []
            for pattern, (field, field_kind) in zip(patterns, constructor.fields):
                if not isinstance(pattern, ast.MatchAs) or pattern.pattern is not None:
                    raise Wrong(pattern.lineno, "match on this field in a second match")
                name = self.core(pattern.name or "_")
                inner = inner.variable(pattern.name or " ", name, machine.evaluate(field_kind, env))
                env[field] = inner.context.env[name]
                names.append(name)
                values.append(env[field])
            directions = []
            for direction in constructor.dims:
                name = self.core(direction)
                inner = inner.direction(" ", name)
                directions.append(name)
            element = VCon(
                constructor.name, kind, tuple(values), tuple(inner.context.env[name] for name in directions)
            )
            sub = {variable.name: element}
            tree = self.tree(
                inner.moved(machine, sub), case.body, machine.act(goal, sub), lets, tuple(directions),
                case.pattern.lineno,
            )
            result.append((constructor.name, tuple(names), tuple(directions), tree))
        if cases:
            raise Wrong(node.lineno, "a case is of another type")
        return T.Split(core, tuple(result))

    # -- directions and systems --------------------------------------------

    def dim(self, scope, node):
        """``node`` as a place in a direction, or ``None``."""
        if isinstance(node, ast.Constant) and type(node.value) is int and node.value in (0, 1):
            return node.value
        if isinstance(node, ast.Name):
            entry = scope.names.get(node.id)
            return entry[1] if entry and entry[0] == "dim" else None
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
            inner = self.dim(scope, node.operand)
            return None if inner is None else ("~", inner)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.BitAnd, ast.BitOr)):
            left, right = self.dim(scope, node.left), self.dim(scope, node.right)
            if left is None or right is None:
                return None
            return ("&" if isinstance(node.op, ast.BitAnd) else "|", left, right)
        return None

    def place(self, scope, node):
        found = self.dim(scope, node)
        if found is None:
            raise Wrong(node.lineno, "a path is read at 0, at 1 or at a direction")
        return found

    def face(self, scope, node):
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
            return tuple(part for value in node.values for part in self.face(scope, value))
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq):
            end = node.comparators[0]
            if isinstance(end, ast.Constant) and end.value in (0, 1):
                return ((self.place(scope, node.left), int(end.value)),)
        raise Wrong(node.lineno, "a face is written i == 0, i == 1 or as several of them with and")

    def system(self, scope, node):
        """Each side with its face and the names as they are on it."""
        if not isinstance(node, ast.Dict):
            raise Wrong(node.lineno, "sides are written {i == 0: ..., i == 1: ...}")
        for key, value in zip(node.keys, node.values):
            face = self.face(scope, key)
            for found in self.machine.faces(face, scope.context.env):
                yield self.as_written(scope, found), scope.moved(self.machine, F.as_substitution(found)), value

    def as_written(self, scope, face):
        names = self.names(scope)
        return tuple((names[direction], end) for direction, end in sorted(face, key=lambda item: names[item[0]]))

    # -- terms -------------------------------------------------------------

    def value(self, scope, term):
        return self.machine.evaluate(term, scope.context.env)

    def later(self, scope, term):
        return self.machine.later(term, scope.context.env)

    def unknown(self, scope, line):
        term = Unknown(Meta(line, frozenset(self.names(scope))), scope.context.env)
        self.unknowns.append(term)
        return term

    def type(self, scope, node):
        term, kind = self.infer(scope, node)
        kind = self.machine.force(kind)
        if type(kind) is not VUniverse:
            raise Wrong(node.lineno, "this is no type")
        return term, kind.level

    def check(self, scope, node, kind):
        machine = self.machine
        shape = machine.force(kind)
        if isinstance(node, ast.Lambda):
            names = [arg.arg for arg in node.args.args]
            return self.lambda_(scope, names, node.body, shape, node.lineno)
        if isinstance(node, ast.Tuple):
            if len(node.elts) < 2 or type(shape) is not VSigma:
                raise Wrong(node.lineno, f"a pair stands where {self.show(shape)} is required")
            first = self.check(scope, node.elts[0], shape.domain)
            rest = node.elts[1] if len(node.elts) == 2 else ast.copy_location(
                ast.Tuple(node.elts[1:], ast.Load()), node
            )
            return T.Pair(first, self.check(scope, rest, machine.enter(shape.closure, self.later(scope, first))))
        if isinstance(node, ast.Call) and self.name_of(node.func) == "glue" and "glue" not in scope.names:
            return self.glue(scope, node, shape)
        term, found = self.infer(scope, node, shape)
        self.fit(scope, found, shape, node.lineno)
        return term

    def fit(self, scope, found, wanted, line):
        machine = self.machine
        found, wanted = machine.force(found), machine.force(wanted)
        if type(found) is VUniverse and type(wanted) is VUniverse and found.level > wanted.level:
            raise TooSmall(found.level - wanted.level)
        if not machine.within(found, wanted):
            raise Wrong(line, f"this has type {self.show(found, scope)} but {self.show(wanted, scope)} is required")

    def lambda_(self, scope, names, body, shape, line):
        if not names:
            return self.check(scope, body, shape)
        machine = self.machine
        shape = machine.force(shape)
        name = names[0]
        core = self.core(name)
        if type(shape) is VPi:
            inner = scope.variable(name, core, shape.domain)
            goal = machine.enter(shape.closure, inner.context.env[core])
            return T.Lam(core, self.lambda_(inner, names[1:], body, goal, line))
        if type(shape) is VPath:
            inner = scope.direction(name, core)
            goal = machine.act(shape.type, {shape.name: inner.context.env[core]})
            term = self.lambda_(inner, names[1:], body, goal, line)
            for end, point, word in ((ZERO, shape.start, "start"), (ONE, shape.end, "end")):
                found = machine.later(term, {**scope.context.env, core: end})
                if not machine.equal(found, point, machine.act(shape.type, {shape.name: end})):
                    raise Wrong(line, f"this path has the {word} {self.show(found, scope)} "
                                      f"but {self.show(point, scope)} is required")
            return T.Line(core, term)
        raise Wrong(line, f"a lambda stands where {self.show(shape, scope)} is required")

    def infer(self, scope, node, expected=None):
        line = node.lineno
        if isinstance(node, ast.Name):
            entry = scope.names.get(node.id)
            if entry is not None:
                if entry[0] == "dim":
                    raise Wrong(line, f"{node.id} is a direction, not a value")
                return T.Var(entry[1]), scope.context.types[entry[1]]
            if node.id == "Type":
                return T.Universe(0), VUniverse(1)
            return self.application(scope, node, [], expected)
        if isinstance(node, ast.Constant) and type(node.value) is int and node.value >= 0:
            return self.numeral(node)
        if isinstance(node, ast.Subscript):
            return self.subscript(scope, node, expected)
        if isinstance(node, ast.Call):
            if node.keywords:
                raise Wrong(line, "arguments are given in order")
            name = self.name_of(node.func)
            if name in FORMS and name not in scope.names:
                return self.form(scope, name, node)
            return self.application(scope, node.func, node.args, expected)
        raise Wrong(line, "the type of this is not known here; annotate it")

    def numeral(self, node):
        zero, suc = self.globals.get("Zero"), self.globals.get("Suc")
        if zero is None or suc is None or node.value > 1000:
            raise Wrong(node.lineno, "numbers need Zero and Suc of the library, and are at most 1000")
        term = T.Con(zero[1], (), ())
        for _ in range(node.value):
            term = T.Con(suc[1], (), (term,))
        return term, VData(self.kernel.signature[("constructor", zero[1])], 0, ())

    def subscript(self, scope, node, expected):
        name = self.name_of(node.value)
        args = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        line = node.lineno
        entry = self.globals.get(name)
        constant = entry is not None and entry[0] == "function" and not self.kernel.signature[entry[1]].params
        if name in scope.names or name not in FORMS and (entry is None or constant):
            if len(args) != 1 or not isinstance(args[0], ast.Constant) or args[0].value not in (0, 1):
                raise Wrong(line, "a pair has the parts [0] and [1]")
            term, kind = self.infer(scope, node.value)
            shape = self.machine.force(kind)
            if type(shape) is not VSigma:
                raise Wrong(line, f"this has type {self.show(shape, scope)}, which has no parts")
            index = args[0].value
            if index == 0:
                return T.Part(term, 0), shape.domain
            first = self.later(scope, T.Part(term, 0))
            return T.Part(term, 1), self.machine.enter(shape.closure, first)
        if name not in FORMS:
            return self.application(scope, node.value, args, expected)
        if name == "Type":
            if len(args) != 1 or not isinstance(args[0], ast.Constant) or type(args[0].value) is not int:
                raise Wrong(line, "a universe is written Type or Type[1]")
            return T.Universe(args[0].value), VUniverse(args[0].value + 1)
        if name == "Fn":
            if len(args) < 2:
                raise Wrong(line, "Fn[A, B] has the types of the arguments and of the result")
            result, level = self.type(scope, args[-1])
            for arg in reversed(args[:-1]):
                domain, size = self.type(scope, arg)
                level = max(level, size)
                result = T.Pi(self.core("_"), domain, result)
            return result, VUniverse(level)
        if name in ("Pi", "Sigma"):
            if len(args) != 2:
                raise Wrong(line, f"{name}[A, lambda x: B] has two parts")
            domain, level = self.type(scope, args[0])
            if not isinstance(args[1], ast.Lambda):
                if name == "Pi":
                    raise Wrong(line, "Pi[A, lambda x: B] ends in a lambda; use Fn[A, B] otherwise")
                body, size = self.type(scope, args[1])
                return T.Sigma(self.core("_"), domain, body), VUniverse(max(level, size))
            former = T.Pi if name == "Pi" else T.Sigma
            names = [arg.arg for arg in args[1].args.args]
            cores, inner, first = [], scope, self.later(scope, domain)
            for each in names:
                cores.append(self.core(each))
                inner = inner.variable(each, cores[-1], first)
            body, size = self.type(inner, args[1].body)
            for core in reversed(cores):
                body = former(core, domain, body)
            return body, VUniverse(max(level, size))
        if name in ("Path", "PathOver"):
            if len(args) != 3:
                raise Wrong(line, f"{name} has a type and two ends")
            core, kind, level = self.line(scope, args[0], name == "PathOver")
            env = scope.context.env
            start = self.check(scope, args[1], self.machine.evaluate(kind, {**env, core: ZERO}))
            end = self.check(scope, args[2], self.machine.evaluate(kind, {**env, core: ONE}))
            return T.Path(core, kind, start, end), VUniverse(level)
        if name == "Glue":
            if len(args) != 2:
                raise Wrong(line, "Glue[A, {i == 0: (T, e)}] has a base and its sides")
            base, level = self.type(scope, args[0])
            sides = []
            for face, under, side in self.system(scope, args[1]):
                if not isinstance(side, ast.Tuple) or len(side.elts) != 2:
                    raise Wrong(side.lineno, "a side of Glue is a type and an equivalence")
                kind, size = self.type(under, side.elts[0])
                level = max(level, size)
                wanted = self.machine.evaluate(EQUIVALENCE, {
                    "A": self.later(under, kind), "B": self.value(under, base),
                })
                sides.append((face, (kind, self.check(under, side.elts[1], wanted))))
            return T.Glue(base, tuple(sides)), VUniverse(level)
        raise Wrong(line, f"{name} takes no arguments in [...]")

    def line(self, scope, node, moving=True):
        """A line of types: a lambda over a direction, or one type everywhere."""
        core = self.core("i")
        inner = scope.direction(" ", core)
        if moving and isinstance(node, ast.Lambda):
            if len(node.args.args) != 1:
                raise Wrong(node.lineno, "a line of types has one direction")
            inner = scope.direction(node.args.args[0].arg, core)
            node = node.body
        kind, level = self.type(inner, node)
        return core, kind, level

    def form(self, scope, name, node):
        args, line = node.args, node.lineno
        if name == "unglue" and len(args) in (1, 2):
            term, kind = self.infer(scope, args[0])
            if len(args) == 2:
                glued, _ = self.type(scope, args[1])
                kind = self.value(scope, glued)
            shape = self.machine.force(kind)
            glued = self.quote(scope, shape, line) if type(shape) is VGlue else None
            if glued is None:
                raise Wrong(line, "unglue needs an element of a glued type; its type is a second argument")
            return T.Unglue(term, glued.base, glued.sides), shape.base
        if name not in ("comp", "fill", "transport") or len(args) != {"comp": 3, "fill": 4, "transport": 2}[name]:
            raise Wrong(line, f"{name} is not used like this")
        core, kind, _ = self.line(scope, args[0])
        line_type = kind
        over = scope.direction(" ", core).context
        whole = self.machine.evaluate(kind, over.env)
        ((direction, _),) = next(iter(over.env[core]))
        base = self.check(scope, args[1], self.machine.act(whole, {direction: ZERO}))
        if name == "transport":
            return T.Comp(core, line_type, base, ()), self.machine.act(whole, {direction: ONE})
        sides, top = [], ONE
        if name == "fill":
            # The box up to the place asked for, in a new direction.
            place = self.place(scope, args[3])
            run = self.core("k")
            line_type = _at_place(line_type, core, ("&", place, run))
            top = self.machine.dim(place, scope.context.env)
        else:
            place, run = None, core
        for face, under, side in self.system(scope, args[2]):
            here = self.core("i")
            inside = under.direction(" ", here)
            if isinstance(side, ast.Lambda) and len(side.args.args) == 1:
                inside = under.direction(side.args.args[0].arg, here)
                side = side.body
            goal = self.machine.evaluate(kind, {**under.context.env, core: inside.context.env[here]})
            term = self.check(inside, side, goal)
            foot = self.machine.evaluate(term, {**under.context.env, here: ZERO})
            if not self.machine.equal(foot, self.value(under, base)):
                raise Wrong(side.lineno, "this side does not stand on the bottom of the box")
            sides.append((face, _at_place(term, here, run if place is None else ("&", place, run))))
        if place is not None:
            sides.append((((place, 0),), base))
        return T.Comp(run, line_type, base, tuple(sides)), self.machine.act(whole, {direction: top})

    def glue(self, scope, node, shape):
        if len(node.args) != 2:
            raise Wrong(node.lineno, "glue(a, {i == 0: t}) has a base and its sides")
        if type(shape) is not VGlue:
            raise Wrong(node.lineno, f"glue stands where {self.show(shape, scope)} is required")
        kind = self.quote(scope, shape, node.lineno)
        base = self.check(scope, node.args[0], shape.base)
        sides = []
        for face, under, side in self.system(scope, node.args[1]):
            here = self.machine.act(shape, {})
            sub = {}
            for direction, end in self.machine.faces(face, scope.context.env)[0]:
                sub[direction] = ONE if end else ZERO
            here = self.machine.act(shape, sub)
            sides.append((face, self.check(under, side, here)))
        return T.GlueIntro(base, tuple(sides), kind)

    # -- application -------------------------------------------------------

    def application(self, scope, head, args, expected):
        """A call; a definition is used in a larger universe when its arguments need that."""
        shift = 0
        while isinstance(head, ast.Call) and self.name_of(head.func) not in FORMS and not head.keywords:
            args = head.args + args  # f(a)(b) is f(a, b)
            head = head.func
        entry = None
        if isinstance(head, ast.Name) and head.id not in scope.names:
            entry = self.globals.get(head.id)
            if entry is None:
                raise Wrong(head.lineno, f"{head.id} is not defined")
        while True:
            found = len(self.unknowns)
            try:
                return self.apply_at(scope, head, entry, shift, args, expected)
            except TooSmall as error:
                if entry is None or shift + error.by > 5:
                    raise
                shift += error.by
                del self.unknowns[found:]

    def apply_at(self, scope, head, entry, shift, args, expected):
        machine = self.machine
        if entry is None:
            term, kind = self.infer(scope, head)
            return self.arguments(scope, term, kind, args, head.lineno)
        line = head.lineno
        if entry[0] == "constructor":
            return self.construct(scope, entry, shift, args, expected, line)
        if entry[0] == "data":
            _, name, count = entry
            if len(args) != count:
                raise Wrong(line, f"{head.id} takes {count} arguments")
            data = self.kernel.signature[name]
            env, terms = {"^": shift}, []
            for (param, kind), arg in zip(data.params, args):
                terms.append(self.check(scope, arg, machine.evaluate(kind, env)))
                env[param] = self.later(scope, terms[-1])
            return T.DataType(name, tuple(terms), shift), VUniverse(data.level + shift)
        _, name, implicit = entry
        term, kind = T.Const(name, shift), machine.result_type(name, shift, ())
        left_out = []
        for _ in range(implicit):
            shape = machine.force(kind)
            unknown = self.unknown(scope, line)
            left_out.append((unknown, shape.domain))
            term = T.App(term, unknown)
            kind = machine.enter(shape.closure, self.value(scope, unknown))
        if implicit and expected is not None:
            self.guess(scope, kind, len(args), expected)
        term, kind = self.arguments(scope, term, kind, args, line)
        self.sizes(scope, left_out)
        return term, kind

    def sizes(self, scope, left_out):
        """Require that what was found for a type parameter is no larger than its place."""
        for unknown, kind in left_out:
            shape = self.machine.force(kind)
            if type(shape) is VUniverse and unknown.meta.value is not None:
                level = self.level(scope, unknown.meta.value)
                if level is not None and level > shape.level:
                    raise TooSmall(level - shape.level)

    def level(self, scope, value):
        """The universe of a type that is a value, if it can be told."""
        value = self.machine.force(value)
        kind = type(value)
        if kind is VUniverse:
            return value.level + 1
        if kind is VData:
            return self.kernel.signature[value.name].level + value.shift
        if kind in (VPi, VSigma):
            arg = NVar(("v", fresh()), value.domain)
            parts = self.level(scope, value.domain), self.level(scope, self.machine.enter(value.closure, arg))
        elif kind is VPath:
            return self.level(scope, value.type)
        elif kind is VGlue:
            parts = [self.level(scope, value.base), *(self.level(scope, side[0]) for _, side in value.sides)]
        elif kind in (NVar, NApp, NPart, NAt, NCall, NComp, NUnglue):
            found = self.machine.type_of(value)
            return found.level if type(found) is VUniverse else None
        else:
            return None
        return None if None in parts else max(parts)

    def guess(self, scope, kind, count, expected):
        """Read type parameters off the type that is expected of a call."""
        machine = self.machine
        dummies = []
        kind = machine.force(kind)
        for _ in range(count):
            if type(kind) is VPi:
                dummies.append(NVar(("v", fresh()), kind.domain))
                kind = machine.enter(kind.closure, dummies[-1])
            elif type(kind) is VPath:
                return
            else:
                return
        with self.trial() as trial:
            trial.keep = machine.within(kind, expected)
            if trial.keep and dummies:
                names = self.names(scope)
                for meta in trial.found():
                    try:
                        self.write(meta.value, names)
                    except Wrong:
                        trial.keep = False

    @contextmanager
    def trial(self):
        """What is found inside is forgotten unless ``keep`` is set."""
        class Trial:
            keep = False
            mark = len(Meta.trail)

            def found(self):
                return Meta.trail[self.mark:]

        trial = Trial()
        yield trial
        if not trial.keep:
            Meta.undo(trial.mark)

    def arguments(self, scope, term, kind, args, line):
        machine = self.machine
        for arg in args:
            shape = machine.force(kind)
            if type(shape) is VPi:
                given = self.check(scope, arg, shape.domain)
                term = T.App(term, given)
                kind = machine.enter(shape.closure, self.later(scope, given))
            elif type(shape) is VPath:
                dim = self.place(scope, arg)
                term = T.At(term, dim)
                kind = machine.act(shape.type, {shape.name: machine.dim(dim, scope.context.env)})
            else:
                raise Wrong(line, f"this has type {self.show(shape, scope)} and takes no argument")
        return term, kind

    def construct(self, scope, entry, shift, args, expected, line):
        machine = self.machine
        _, name, count, fields, dims = entry
        owner = self.kernel.signature[("constructor", name)]
        data = self.kernel.signature[owner]
        constructor = next(con for con in data.constructors if con.name == name)
        short = name.rpartition(".")[2]
        if len(args) != fields + dims:
            raise Wrong(line, f"{short} takes {fields} fields" + (f" and {dims} directions" if dims else ""))
        env, params, left_out = {"^": shift}, [], []
        for param, kind in data.params:
            shape = machine.evaluate(kind, env)
            params.append(self.unknown(scope, line))
            left_out.append((params[-1], shape))
            env[param] = self.value(scope, params[-1])
        made = VData(owner, shift, tuple(env[param] for param, _ in data.params))
        if expected is not None and type(expected) is VData:
            with self.trial() as trial:
                trial.keep = machine.within(made, expected)
        terms = []
        for (field, kind), arg in zip(constructor.fields, args):
            terms.append(self.check(scope, arg, machine.evaluate(kind, env)))
            env[field] = self.later(scope, terms[-1])
        places = tuple(self.place(scope, arg) for arg in args[fields:])
        self.sizes(scope, left_out)
        return T.Con(name, tuple(params), tuple(terms), places, shift), made

    # -- writing values ----------------------------------------------------

    def names(self, scope):
        names = {}
        for name, value in scope.context.env.items():
            if isinstance(value, frozenset):
                if len(value) == 1 and len(next(iter(value))) == 1:
                    ((direction, sign),) = next(iter(value))
                    if sign:
                        names[direction] = name
            else:
                value = self.machine.force(value)
                if type(value) is NVar:
                    names.setdefault(value.name, name)
        return names

    def quote(self, scope, value, line):
        try:
            return self.write(value, self.names(scope))
        except Wrong as error:
            raise Wrong(line, str(error)) from None

    def write(self, value, names):
        """The term of a value over the named variables and directions."""
        machine = self.machine
        write = self.write

        def place(formula):
            result = None
            for alternative in sorted(formula, key=repr):
                part = None
                for direction, sign in sorted(alternative, key=repr):
                    if direction not in names:
                        raise Wrong(0, "this mentions a direction that is not known here")
                    one = names[direction] if sign else ("~", names[direction])
                    part = one if part is None else ("&", part, one)
                part = 1 if part is None else part
                result = part if result is None else ("|", result, part)
            return 0 if result is None else result

        def bind(name, body):
            core = self.core("d")
            return core, write(body, {**names, name: core})

        def bound(closure, domain):
            variable = NVar(("v", fresh()), domain)
            core = self.core("v")
            return core, write(machine.inside(closure, variable), {**names, variable.name: core})

        def system(sides, inner):
            result = []
            for face, side in sides:
                written = tuple((place(F.atom(direction)), end) for direction, end in sorted(face, key=repr))
                result.append((written, tuple(write(item, inner) for item in side) if type(side) is tuple
                               else write(side, inner)))
            return tuple(result)

        while type(value) is NMeta and value.meta.value is not None:
            sub, moves = value.meta.value, value.moves
            for move in moves:
                sub = machine.act(sub, move)
            value = sub
        if self.in_short:
            value = machine.outline(value)
        if self.in_short and type(value) is Lazy and value.call:
            name, shift, args = value.call
            term = T.Const(name, shift)
            for arg in args:
                term = T.App(term, write(arg, names))
            return term
        value = machine.force(value)
        kind = type(value)
        if kind is NMeta:
            raise Wrong(value.meta.line, "a part of this could not be found; annotate it")
        if kind is NVar:
            if value.name not in names:
                raise Wrong(0, "this mentions a name that is not known here")
            return T.Var(names[value.name])
        if kind is VUniverse:
            return T.Universe(value.level)
        if kind in (VPi, VSigma):
            core, body = bound(value.closure, value.domain)
            return (T.Pi if kind is VPi else T.Sigma)(core, write(value.domain, names), body)
        if kind is VLam:
            found = machine._function(value)
            core, body = bound(value.closure, VUniverse(0) if found is None else found.domain)
            return T.Lam(core, body)
        if kind is VPair:
            return T.Pair(write(value.first, names), write(value.second, names))
        if kind is VPath:
            core, body = bind(value.name, value.type)
            return T.Path(core, body, write(value.start, names), write(value.end, names))
        if kind is VLine:
            return T.Line(*bind(value.name, value.body))
        if kind is NApp:
            return T.App(write(value.fn, names), write(value.arg, names))
        if kind is NPart:
            return T.Part(write(value.pair, names), value.index)
        if kind is NAt:
            return T.At(write(value.path, names), place(value.dim))
        if kind is NCall:
            term = T.Const(value.name, value.shift)
            for arg in value.args:
                term = T.App(term, write(arg, names))
            return term
        if kind is VData:
            return T.DataType(value.name, tuple(write(arg, names) for arg in value.args), value.shift)
        if kind is VCon:
            owner = machine.force(value.type)
            return T.Con(
                value.name, tuple(write(arg, names) for arg in owner.args),
                tuple(write(arg, names) for arg in value.args), tuple(place(dim) for dim in value.dims), owner.shift,
            )
        if kind in (NComp, VBox):
            core = self.core("d")
            inner = {**names, value.name: core}
            line = write(value.type, inner if kind is NComp else names)
            return T.Comp(core, line, write(value.base, names), system(value.sides, inner))
        if kind is NMove:
            core = self.core("d")
            line = write(value.type, {**names, value.name: core})
            base = write(value.value, names)
            sides = tuple(
                (tuple((place(F.atom(direction)), end) for direction, end in face), base)
                for face in F.solutions(value.still, 1)
            )
            return T.Comp(core, line, base, sides)
        if kind is VGlue:
            return T.Glue(write(value.base, names), system(value.sides, names))
        if kind is VGlueIntro:
            return T.GlueIntro(write(value.base, names), system(value.sides, names), write(value.type, names))
        if kind is NUnglue:
            return T.Unglue(write(value.value, names), write(value.base, names), system(value.sides, names))
        raise Wrong(0, f"cannot write {kind.__name__}")

    def finished(self, term):
        """``term`` with what was found in place of the unknowns."""
        if type(term) is Unknown:
            if term.meta.value is None:
                raise Wrong(term.meta.line, "a type parameter of this could not be found; annotate a value")
            scope = Scope(Context(term.env, {}), {})
            return self.finished(self.quote(scope, NMeta(term.meta, ()), term.meta.line))

        if type(term) is Placed:
            return _at_place(self.finished(term.term), term.name, term.dim)

        def go(value):
            if isinstance(value, T.Term):
                return self.finished(value)
            return tuple(go(item) for item in value) if isinstance(value, tuple) else value

        fields = {name: go(value) for name, value in vars(term).items() if name != "_used"}
        return type(term)(**fields)

    def finished_tree(self, tree):
        if isinstance(tree, T.Leaf):
            return T.Leaf(self.finished(tree.body))
        return T.Split(tree.name, tuple((*case[:3], self.finished_tree(case[3])) for case in tree.cases))

    def show(self, value, scope=None):
        names = {}

        class Names(dict):
            def __missing__(self, key):
                return "?"

            def __contains__(self, key):
                return True

        if scope is not None:
            names = self.names(scope)
        shown = Names(names)
        used = set(self.used)

        def write_all():
            term = self.write_open(value, shown)
            return show_term(term)

        try:
            text = write_all()
        finally:
            self.used = used
        return text if len(text) <= 400 else text[:400] + "..."

    def write_open(self, value, names):
        outer = self.write

        def write(value, inner):
            if type(self.machine.force(value)) is NMeta:
                return T.Var("?")
            if not isinstance(inner, type(names)):
                merged = type(names)(inner)
                inner = merged
            return outer(value, inner)

        self.write = write
        try:
            return write(value, names)
        finally:
            del self.write


def _at_place(term, name, dim):
    """``term`` where the direction ``name`` is the place ``dim``."""
    def place(value):
        if value == name:
            return dim
        return (value[0], *(place(item) for item in value[1:])) if isinstance(value, tuple) else value

    def go(value):
        if type(value) in (Unknown, Placed):
            return Placed(value, name, dim)
        if isinstance(value, (T.At, T.Con)):
            fields = {key: go(item) for key, item in vars(value).items() if key not in ("dim", "dims", "_used")}
            if isinstance(value, T.At):
                return T.At(fields["path"], place(value.dim))
            return T.Con(**fields, dims=tuple(place(item) for item in value.dims))
        if isinstance(value, T.Term):
            fields = {
                key: tuple((tuple((place(d), end) for d, end in face), go(side)) for face, side in item)
                if key == "sides" else go(item)
                for key, item in vars(value).items() if key != "_used"
            }
            return type(value)(**fields)
        return tuple(go(item) for item in value) if isinstance(value, tuple) else value

    return go(term)


# -- showing --------------------------------------------------------------------------

def show_dim(dim, outer=0):
    if not isinstance(dim, tuple):
        return str(dim)
    if dim[0] == "~":
        return f"~{show_dim(dim[1], 3)}"
    level = 2 if dim[0] == "&" else 1
    text = f" {dim[0]} ".join(show_dim(item, level) for item in dim[1:])
    return f"({text})" if outer > level else text


def show_term(term):
    """``term`` as source text."""
    show = show_term

    def call(name, args):
        return f"{name}({', '.join(args)})" if args else name

    def system(sides, inside=""):
        parts = []
        for face, side in sides:
            key = " and ".join(f"{show_dim(dim)} == {end}" for dim, end in face) or "True"
            parts.append(f"{key}: {inside}" + (
                f"({', '.join(map(show, side))})" if isinstance(side, tuple) else show(side)
            ))
        return "{" + ", ".join(parts) + "}"

    def short(name):
        return name.rpartition(".")[2]

    if isinstance(term, T.Var):
        return term.name
    if isinstance(term, T.Universe):
        return "Type" if term.level == 0 else f"Type[{term.level}]"
    if isinstance(term, (T.Pi, T.Sigma)):
        former = "Pi" if isinstance(term, T.Pi) else "Sigma"
        if not T.mentions(term.body, term.name):
            return f"{'Fn' if former == 'Pi' else 'Sigma'}[{show(term.domain)}, {show(term.body)}]"
        return f"{former}[{show(term.domain)}, lambda {term.name}: {show(term.body)}]"
    if isinstance(term, (T.Lam, T.Line)):
        return f"lambda {term.name}: {show(term.body)}"
    if isinstance(term, (T.App, T.At)):
        args = []
        while isinstance(term, (T.App, T.At)):
            args.append(show(term.arg) if isinstance(term, T.App) else show_dim(term.dim))
            term = term.fn if isinstance(term, T.App) else term.path
        head = show(term)
        return call(f"({head})" if isinstance(term, (T.Lam, T.Line)) else head, args[::-1])
    if isinstance(term, T.Pair):
        return f"({show(term.first)}, {show(term.second)})"
    if isinstance(term, T.Part):
        return f"{show(term.pair)}[{term.index}]"
    if isinstance(term, T.Path):
        if term.name in _directions(term.type):
            return f"PathOver[lambda {term.name}: {show(term.type)}, {show(term.start)}, {show(term.end)}]"
        return f"Path[{show(term.type)}, {show(term.start)}, {show(term.end)}]"
    if isinstance(term, T.Const):
        return short(term.name)
    if isinstance(term, T.DataType):
        args = ", ".join(map(show, term.args))
        return f"{short(term.name)}[{args}]" if args else short(term.name)
    if isinstance(term, T.Con):
        number, inner = 0, term
        while short(inner.name) == "Suc" and isinstance(inner.args[0], T.Con):
            number, inner = number + 1, inner.args[0]
        if short(inner.name) == "Zero":
            return str(number)
        return call(short(term.name) + ("" if term.args or term.dims else "()"),
                    [*map(show, term.args), *map(show_dim, term.dims)])
    if isinstance(term, T.Comp):
        if not term.sides:
            return f"transport(lambda {term.name}: {show(term.type)}, {show(term.base)})"
        return (f"comp(lambda {term.name}: {show(term.type)}, {show(term.base)}, "
                f"{system(term.sides, f'lambda {term.name}: ')})")
    if isinstance(term, T.Glue):
        return f"Glue[{show(term.base)}, {system(term.sides)}]"
    if isinstance(term, T.GlueIntro):
        return f"glue({show(term.base)}, {system(term.sides)})"
    if isinstance(term, T.Unglue):
        return f"unglue({show(term.value)})"
    if isinstance(term, T.Let):
        return f"({term.name} := {show(term.value)}; {show(term.body)})"
    return "?"


def _directions(term):
    """The names of directions used in ``term``."""
    found, stack = set(), [term]

    def add(dim):
        if isinstance(dim, str):
            found.add(dim)
        elif isinstance(dim, tuple):
            for item in dim[1:]:
                add(item)

    while stack:
        node = stack.pop()
        if isinstance(node, T.At):
            add(node.dim)
        for dim in getattr(node, "dims", ()):
            add(dim)
        for face, _ in getattr(node, "sides", ()):
            for dim, _ in face:
                add(dim)
        stack.extend(T.children(node))
    return found


# -- files ----------------------------------------------------------------------------

class Session:
    """Checks files and the files they import, each once."""

    def __init__(self):
        self.kernel = Kernel()
        self.modules = {}

    def load(self, name, line=0):
        """The library module ``name``."""
        if name in self.modules:
            if self.modules[name] is None:
                raise Wrong(line, f"{name} imports itself")
            return self.modules[name]
        prefix = "pcc.proof.paths."
        path = FOLDER / f"{name.removeprefix(prefix)}.py"
        if not name.startswith(prefix) or not path.is_file() or path.stem in _INTERNAL:
            raise Wrong(line, f"{name} is no module of the path theory")
        return self.check(path, name)

    def check_file(self, path):
        path = Path(path)
        return self.check(path, path.stem)

    def check(self, path, name):
        self.modules[name] = None
        module = Module(self, name, path)
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), str(path))
            module.run(tree)
        except BaseException:
            del self.modules[name]
            raise
        self.modules[name] = module
        return module

    def normal_form(self, module, name):
        """The value of a definition without parameters, as text."""
        reader = self.modules[module]
        entry = reader.globals[name]
        if entry[0] != "function" or self.kernel.signature[entry[1]].params:
            raise KeyError(name)
        reader.in_short = False
        try:
            return reader.show(reader.machine.constant(entry[1], 0))
        finally:
            reader.in_short = True


_INTERNAL = {"__init__", "__main__", "formula", "kernel", "runtime", "source", "terms", "values"}

__all__ = ["Rejected", "Session", "SourceError"]
