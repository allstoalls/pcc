"""Reading a Python module as a checked development.

This is the only module that touches Python syntax.  It accepts a fragment of
ordinary Python and turns it into a small tree for the elaborator.  Anything
outside the fragment is rejected here, with a source position, instead of
being given a meaning it does not have in Python.

The fragment:

* ``from module import names``
* ``class D[...](Data)`` declares an inductive family; the frozen dataclasses
  that follow it and derive from ``D[...]`` are its constructors. Families
  that use each other are written one after another, before the constructors
  of all of them
* ``def f[implicit...](explicit...) -> T`` whose body is built from
  ``return``, ``match``, ``if``, ``for i in range(n)``, ``while``, ``break``,
  ``continue`` and assignments to local names
* ``value.field`` for a family with one constructor
* ``NAME: T = value`` for a constant and ``type N[...] = T`` for a type alias
* ``if __name__ == "__main__":`` blocks, which are executed but not checked
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field, fields, is_dataclass, replace


class SurfaceError(Exception):
    def __init__(self, message, path="<source>", line=0):
        super().__init__(f"{path}:{line}: {message}")
        self.message = message
        self.path = path
        self.line = line


# -- expressions -------------------------------------------------------------

@dataclass(frozen=True)
class SName:
    name: str
    line: int = 0


@dataclass(frozen=True)
class SNum:
    value: int
    line: int = 0


@dataclass(frozen=True)
class SBool:
    value: bool
    line: int = 0


@dataclass(frozen=True)
class SHole:
    """``...`` where a value belongs: a place still to be written."""

    line: int


@dataclass(frozen=True)
class SCall:
    fn: object
    args: tuple
    line: int = 0


@dataclass(frozen=True)
class SList:
    """``[a, *b]``; an item is an expression or an ``SStar``."""

    items: tuple
    line: int = 0


@dataclass(frozen=True)
class SStar:
    value: object
    line: int = 0


@dataclass(frozen=True)
class SRange:
    """``range(start, stop)`` where a list is read; ``start`` is ``None`` for 0."""

    start: object
    stop: object
    line: int = 0


@dataclass(frozen=True)
class SPass:
    """What a loop goes over: ``enumerate(...)`` or ``zip(...)``."""

    name: str
    args: tuple
    line: int = 0


@dataclass(frozen=True)
class STuple:
    items: tuple
    line: int = 0


@dataclass(frozen=True)
class SPart:
    """Item ``index`` of ``base``, which has to be a tuple of ``count``."""

    base: object
    index: int
    count: int
    line: int = 0


@dataclass(frozen=True)
class SText:
    """A string literal."""

    value: str
    line: int = 0


@dataclass(frozen=True)
class SComprehension:
    """``[item for target in source if test]``."""

    item: object
    target: str
    source: object
    test: object
    line: int = 0


@dataclass(frozen=True)
class SSlice:
    """``base[start:stop]``; a missing end is ``None``."""

    base: object
    start: object
    stop: object
    line: int = 0


@dataclass(frozen=True)
class SKeyword:
    """``name=value`` among the arguments of a call."""

    name: str
    value: object
    line: int = 0


@dataclass(frozen=True)
class SIndex:
    base: object
    args: tuple
    line: int = 0


@dataclass(frozen=True)
class SLambda:
    params: tuple
    body: object
    line: int = 0


@dataclass(frozen=True)
class SIf:
    test: object
    then: object
    orelse: object
    line: int = 0


@dataclass(frozen=True)
class SBin:
    op: str
    left: object
    right: object
    line: int = 0


@dataclass(frozen=True)
class SNot:
    operand: object
    line: int = 0


@dataclass(frozen=True)
class SMinus:
    """``-operand``"""

    operand: object
    line: int = 0


@dataclass(frozen=True)
class SInvert:
    """``~operand``"""

    operand: object
    line: int = 0


@dataclass(frozen=True)
class SAttr:
    base: object
    name: str
    line: int = 0


# -- patterns ----------------------------------------------------------------

@dataclass(frozen=True)
class PWild:
    line: int = 0


@dataclass(frozen=True)
class PVar:
    name: str
    line: int = 0


@dataclass(frozen=True)
class PCon:
    name: str
    patterns: tuple
    line: int = 0


@dataclass(frozen=True)
class PNum:
    value: int
    line: int = 0


@dataclass(frozen=True)
class PBool:
    value: bool
    line: int = 0


@dataclass(frozen=True)
class PAs:
    pattern: object
    name: str
    line: int = 0


# -- statements --------------------------------------------------------------

@dataclass(frozen=True)
class SReturn:
    value: object
    line: int = 0


@dataclass(frozen=True)
class SLet:
    name: str
    type: object  # None when the value determines it
    value: object
    line: int = 0


@dataclass(frozen=True)
class SCase:
    patterns: tuple
    body: tuple
    line: int = 0


@dataclass(frozen=True)
class SMatch:
    subjects: tuple
    cases: tuple
    line: int = 0


@dataclass(frozen=True)
class SIfStmt:
    test: object
    then: tuple
    orelse: tuple
    line: int = 0


@dataclass(frozen=True)
class SFor:
    """``for target in range(start, stop):``; ``start`` is ``None`` for 0.

    With ``source``, a list, it is ``for target in source:`` instead.
    """

    target: str
    start: object
    stop: object
    body: tuple
    line: int = 0
    source: object = None


@dataclass(frozen=True)
class SWhile:
    """``while test:`` whose body starts with the call ``measure``."""

    test: object
    measure: object
    body: tuple
    line: int = 0


@dataclass(frozen=True)
class SBreak:
    line: int = 0


@dataclass(frozen=True)
class SContinue:
    line: int = 0


@dataclass(frozen=True)
class SRefute:
    """The end of a path that nothing may reach: a failed ``assert`` or a ``raise``."""

    what: str
    line: int = 0


# -- declarations ------------------------------------------------------------

@dataclass(frozen=True)
class SParam:
    name: str
    type: object
    implicit: bool = False
    line: int = 0
    default: object = None


@dataclass(frozen=True)
class SImport:
    module: str
    names: tuple  # of (name, local name)
    line: int = 0


@dataclass(frozen=True)
class SData:
    name: str
    tparams: tuple
    line: int = 0


@dataclass(frozen=True)
class SCon:
    name: str
    tparams: tuple
    base: object
    fields: tuple
    line: int = 0


@dataclass(frozen=True)
class SFun:
    name: str
    tparams: tuple
    params: tuple
    returns: object
    body: tuple
    line: int = 0


@dataclass(frozen=True)
class SConst:
    name: str
    type: object
    value: object
    line: int = 0


@dataclass(frozen=True)
class SAlias:
    name: str
    tparams: tuple
    value: object
    line: int = 0


@dataclass
class SModule:
    name: str
    path: str
    declarations: list = field(default_factory=list)


#: Imports that only matter when the module runs.
RUNTIME_ONLY_MODULES = ("__future__", "dataclasses", "typing")

_BINARY = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.FloorDiv: "//", ast.Mod: "%"}
_COMPARE = {
    ast.Lt: "<",
    ast.LtE: "<=",
    ast.Gt: ">",
    ast.GtE: ">=",
    ast.Eq: "==",
    ast.NotEq: "!=",
}


def _put(node, parts):
    """``node`` with expressions for some of its names."""
    if isinstance(node, tuple):
        return tuple(_put(item, parts) for item in node)
    if not is_dataclass(node):
        return node
    if isinstance(node, SName):
        return parts.get(node.name, node)
    bound = node.params if isinstance(node, SLambda) else ()
    inner = {name: value for name, value in parts.items() if name not in bound}
    if isinstance(node, SComprehension):
        inside = {name: value for name, value in parts.items() if name != node.target}
        return replace(
            node, item=_put(node.item, inside), test=_put(node.test, inside), source=_put(node.source, parts)
        )
    return replace(node, **{item.name: _put(getattr(node, item.name), inner) for item in fields(node)})


def read_module(source, name, path="<source>"):
    """Parse ``source`` and return its :class:`SModule`."""
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError as error:
        raise SurfaceError(f"not valid Python: {error.msg}", path, error.lineno or 0)
    return _Reader(name, path).module(tree)


class _Reader:
    def __init__(self, name, path):
        self.name = name
        self.path = path

    def fail(self, node, message):
        raise SurfaceError(message, self.path, getattr(node, "lineno", 0))

    # -- module --------------------------------------------------------------

    def module(self, tree):
        result = SModule(self.name, self.path)
        for statement in tree.body:
            declaration = self.declaration(statement)
            if declaration is not None:
                result.declarations.append(declaration)
        return result

    def declaration(self, node):
        if self._is_docstring(node):
            return None
        if isinstance(node, ast.ImportFrom):
            if node.level != 0 or node.module is None:
                self.fail(node, "relative imports are outside the checked fragment")
            if node.module in RUNTIME_ONLY_MODULES:
                return None
            names = []
            for alias in node.names:
                if alias.name == "*":
                    self.fail(node, "import the names you use; '*' is not checked")
                names.append((alias.name, alias.asname or alias.name))
            return SImport(node.module, tuple(names), node.lineno)
        if isinstance(node, ast.ClassDef):
            return self.class_definition(node)
        if isinstance(node, ast.FunctionDef):
            return self.function(node)
        if isinstance(node, ast.AnnAssign):
            if not (isinstance(node.target, ast.Name) and node.simple and node.value is not None):
                self.fail(node, "a constant is written NAME: Type = value")
            return SConst(
                node.target.id,
                self.expression(node.annotation),
                self.expression(node.value),
                node.lineno,
            )
        if isinstance(node, ast.TypeAlias):
            return SAlias(
                node.name.id,
                self.type_parameters(node.type_params, False),
                self.expression(node.value),
                node.lineno,
            )
        if isinstance(node, ast.If) and self._is_main_guard(node.test):
            return None
        if isinstance(node, ast.Assign):
            if (
                len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == "__all__"
            ):
                return None
            self.fail(node, "a constant needs its type: NAME: Type = value")
        self.fail(node, f"{type(node).__name__} is outside the checked fragment")

    @staticmethod
    def _is_docstring(node):
        return (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        )

    @staticmethod
    def _is_main_guard(test):
        return (
            isinstance(test, ast.Compare)
            and isinstance(test.left, ast.Name)
            and test.left.id == "__name__"
            and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Eq)
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == "__main__"
        )

    # -- classes -------------------------------------------------------------

    def class_definition(self, node):
        if node.keywords:
            self.fail(node, "class keywords are outside the checked fragment")
        if len(node.bases) != 1:
            self.fail(node, "a checked class has exactly one base")
        base = node.bases[0]
        if isinstance(base, ast.Name) and base.id == "Data":
            if node.decorator_list:
                self.fail(node, "an inductive family takes no decorator")
            self._only_documentation(node, "an inductive family has no body")
            return SData(node.name, self.type_parameters(node.type_params, True), node.lineno)
        if not self._is_frozen_dataclass(node):
            self.fail(node, "a constructor must be declared @dataclass(frozen=True)")
        fields = []
        for statement in node.body:
            if self._is_docstring(statement) or isinstance(statement, ast.Pass):
                continue
            if not (
                isinstance(statement, ast.AnnAssign)
                and isinstance(statement.target, ast.Name)
                and statement.simple
                and statement.value is None
            ):
                self.fail(statement, "a constructor body lists fields as name: Type")
            fields.append(
                SParam(
                    statement.target.id,
                    self.expression(statement.annotation),
                    False,
                    statement.lineno,
                )
            )
        return SCon(
            node.name,
            self.type_parameters(node.type_params, False),
            self.expression(base),
            tuple(fields),
            node.lineno,
        )

    def _only_documentation(self, node, message):
        for statement in node.body:
            if not (self._is_docstring(statement) or isinstance(statement, ast.Pass)):
                self.fail(statement, message)

    @staticmethod
    def _is_frozen_dataclass(node):
        if len(node.decorator_list) != 1:
            return False
        decorator = node.decorator_list[0]
        if not (
            isinstance(decorator, ast.Call)
            and isinstance(decorator.func, ast.Name)
            and decorator.func.id == "dataclass"
            and not decorator.args
            and len(decorator.keywords) == 1
        ):
            return False
        keyword = decorator.keywords[0]
        return (
            keyword.arg == "frozen"
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is True
        )

    def type_parameters(self, parameters, allow_implicit):
        result = []
        for parameter in parameters:
            if not isinstance(parameter, ast.TypeVar):
                self.fail(parameter, "only plain type parameters are checked")
            if parameter.bound is None:
                self.fail(parameter, f"type parameter {parameter.name} needs a type: [x: T]")
            if getattr(parameter, "default_value", None) is not None:
                self.fail(parameter, "type parameter defaults are outside the checked fragment")
            bound = parameter.bound
            implicit = False
            if (
                isinstance(bound, ast.Subscript)
                and isinstance(bound.value, ast.Name)
                and bound.value.id == "Implicit"
            ):
                if not allow_implicit:
                    self.fail(parameter, "Implicit[...] marks parameters of a family only")
                implicit = True
                bound = bound.slice
            result.append(
                SParam(parameter.name, self.expression(bound), implicit, parameter.lineno)
            )
        return tuple(result)

    # -- functions -----------------------------------------------------------

    def function(self, node):
        if node.decorator_list:
            self.fail(node, "decorators are outside the checked fragment")
        arguments = node.args
        if (
            arguments.posonlyargs
            or arguments.kwonlyargs
            or arguments.vararg
            or arguments.kwarg
            or arguments.kw_defaults
        ):
            self.fail(node, "only plain parameters are checked, without *, / and **")
        params = []
        required = len(arguments.args) - len(arguments.defaults)
        for index, argument in enumerate(arguments.args):
            if argument.annotation is None:
                self.fail(argument, f"parameter {argument.arg} needs a type")
            default = None
            if index >= required:
                default = self.expression(arguments.defaults[index - required])
                literal = default.operand if isinstance(default, SMinus) else default
                if not isinstance(literal, (SNum, SBool)):
                    self.fail(argument, "a default value is a number, True or False")
            params.append(
                SParam(argument.arg, self.expression(argument.annotation), False, argument.lineno, default)
            )
        if node.returns is None:
            self.fail(node, f"{node.name} needs a result type")
        return SFun(
            node.name,
            self.type_parameters(node.type_params, False),
            tuple(params),
            self.expression(node.returns),
            self.block(node.body),
            node.lineno,
        )

    def block(self, statements):
        result = []
        for index, statement in enumerate(statements):
            if self._is_docstring(statement) or isinstance(statement, ast.Pass):
                continue
            if isinstance(statement, ast.Assert):
                # What follows runs only where the condition holds, and the
                # checker has to see that nothing else can happen.
                line = statement.lineno
                if not (statement.msg is None or isinstance(statement.msg, ast.Constant)):
                    self.fail(statement, "the message of an assert is a plain string")
                rest = self.block(statements[index + 1 :])
                result.append(SIfStmt(self.expression(statement.test), rest, (SRefute("assertion", line),), line))
                break
            result.extend(self.statements(statement))
        return tuple(result)

    def statements(self, node):
        """The statements that ``node`` stands for."""
        if (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Tuple)
            and all(isinstance(target, ast.Name) for target in node.targets[0].elts)
        ):
            if not isinstance(node.value, ast.Tuple):
                whole = SLet("%whole", None, self.expression(node.value), node.lineno)
                return [whole, *self.unpacked("%whole", node.targets[0])]
            if len(node.targets[0].elts) != len(node.value.elts):
                self.fail(node, "the two sides have different lengths")
            # Python computes every value before it binds the first name.
            line = node.lineno
            hidden = [f"%part{index}" for index in range(len(node.value.elts))]
            values = [SLet(name, None, self.expression(item), line) for name, item in zip(hidden, node.value.elts)]
            names = [
                SLet(target.id, None, SName(name, line), line)
                for name, target in zip(hidden, node.targets[0].elts)
            ]
            return [*values, *names]
        return [self.statement(node)]

    @staticmethod
    def unpacked(name, target):
        """The assignments that take the tuple ``name`` apart."""
        line, count = target.lineno, len(target.elts)
        return [
            SLet(item.id, None, SPart(SName(name, line), index, count, line), line)
            for index, item in enumerate(target.elts)
            if item.id != "_"
        ]

    def target(self, node):
        """The one name that a loop binds and the assignments that follow from it."""
        if isinstance(node, ast.Name):
            return node.id, []
        if isinstance(node, ast.Tuple) and all(isinstance(item, ast.Name) for item in node.elts):
            name = f"%each{node.lineno}.{node.col_offset}"
            return name, self.unpacked(name, node)
        self.fail(node, "a loop binds a name or a tuple of names")

    def statement(self, node):
        if isinstance(node, ast.Return):
            if node.value is None:
                self.fail(node, "return needs a value")
            return SReturn(self.expression(node.value), node.lineno)
        if isinstance(node, ast.AnnAssign):
            if not (isinstance(node.target, ast.Name) and node.simple and node.value is not None):
                self.fail(node, "a local name is written x: Type = value")
            return SLet(
                node.target.id,
                self.expression(node.annotation),
                self.expression(node.value),
                node.lineno,
            )
        if isinstance(node, ast.Assign):
            if len(node.targets) != 1 or not isinstance(node.targets[0], ast.Name):
                self.fail(node, "a local name is written x = value")
            return SLet(node.targets[0].id, None, self.expression(node.value), node.lineno)
        if isinstance(node, ast.AugAssign):
            operator = _BINARY.get(type(node.op))
            if not isinstance(node.target, ast.Name) or operator is None:
                self.fail(node, "only +=, -=, *=, //= and %= on a name are checked")
            name, line = node.target.id, node.lineno
            if operator == "+":
                operator = "+="  # a list would change where others see it
            value = SBin(operator, SName(name, line), self.expression(node.value), line)
            return SLet(name, None, value, line)
        if isinstance(node, ast.Raise):
            error = node.exc
            if isinstance(error, ast.Call) and all(isinstance(item, ast.Constant) for item in error.args):
                error = None if error.keywords else error.func
            if not isinstance(error, ast.Name) or node.cause is not None:
                self.fail(node, "raise is written raise Error or raise Error('message')")
            return SRefute("raise", node.lineno)
        if isinstance(node, ast.For):
            return self.counted_loop(node)
        if isinstance(node, ast.While):
            return self.open_loop(node)
        if isinstance(node, ast.Break):
            return SBreak(node.lineno)
        if isinstance(node, ast.Continue):
            return SContinue(node.lineno)
        if isinstance(node, ast.Match):
            if isinstance(node.subject, ast.Tuple):
                subjects = tuple(self.expression(item) for item in node.subject.elts)
            else:
                subjects = (self.expression(node.subject),)
            cases = tuple(self.case(case, len(subjects)) for case in node.cases)
            return SMatch(subjects, cases, node.lineno)
        if isinstance(node, ast.If):
            return SIfStmt(
                self.expression(node.test),
                self.block(node.body),
                self.block(node.orelse),
                node.lineno,
            )
        self.fail(node, f"{type(node).__name__} is outside the checked fragment")

    def counted_loop(self, node):
        call = node.iter
        if node.orelse:
            self.fail(node, "else after a loop is outside the checked fragment")
        name, first = self.target(node.target)
        body = (*first, *self.block(node.body))
        bounds = self.bounds(call)
        if bounds is None:
            return SFor(name, None, None, body, node.lineno, self.source(call))
        return SFor(name, *bounds, body, node.lineno)

    def source(self, node):
        """What a loop goes over, other than a ``range``."""
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in ("enumerate", "zip")
        ):
            if node.keywords or not 1 <= len(node.args) <= 2 or (node.func.id == "zip" and len(node.args) != 2):
                self.fail(node, "write enumerate(xs), enumerate(xs, start) or zip(xs, ys)")
            return SPass(node.func.id, tuple(self.expression(item) for item in node.args), node.lineno)
        return self.expression(node)

    def bounds(self, call):
        """The start and stop of a ``range``, or ``None`` if ``call`` is something else."""
        if not (
            isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "range"
        ):
            return None
        if (
            call.keywords
            or len(call.args) not in (1, 2)
            or any(isinstance(item, ast.Starred) for item in call.args)
        ):
            self.fail(call, "a checked range is written range(n) or range(m, n)")
        bounds = [self.expression(item) for item in call.args]
        return (bounds[0] if len(bounds) == 2 else None), bounds[-1]

    def comprehension(self, node):
        generator = node.generators[0]
        if len(node.generators) != 1 or generator.is_async:
            self.fail(node, "a checked comprehension has one for")
        name, first = self.target(generator.target)
        bounds = self.bounds(generator.iter)
        source = SRange(*bounds, node.lineno) if bounds else self.source(generator.iter)
        tests = [self.expression(test) for test in generator.ifs]
        test = tests[0] if tests else None
        for other in tests[1:]:
            test = SBin("and", test, other, node.lineno)
        item = self.expression(node.elt)
        parts = {let.name: let.value for let in first}
        if parts:
            item, test = _put(item, parts), _put(test, parts)
        return SComprehension(item, name, source, test, node.lineno)

    def open_loop(self, node):
        if node.orelse:
            self.fail(node, "else after a loop is outside the checked fragment")
        first = node.body[0]
        if not (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Call)
            and isinstance(first.value.func, ast.Name)
        ):
            self.fail(
                node,
                "a while loop starts with decreases(size), a number that shrinks in every round",
            )
        return SWhile(
            self.expression(node.test),
            self.expression(first.value),
            self.block(node.body[1:]),
            node.lineno,
        )

    def case(self, node, width):
        if node.guard is not None:
            self.fail(node.pattern, "case guards are outside the checked fragment")
        pattern = node.pattern
        line = pattern.lineno
        if width == 1:
            patterns = (self.pattern(pattern),)
        elif isinstance(pattern, ast.MatchSequence):
            if len(pattern.patterns) != width:
                self.fail(pattern, f"this case needs {width} patterns")
            patterns = tuple(self.pattern(item) for item in pattern.patterns)
        elif isinstance(pattern, ast.MatchAs) and pattern.pattern is None and pattern.name is None:
            patterns = tuple(PWild(line) for _ in range(width))
        else:
            self.fail(pattern, f"this case needs a tuple of {width} patterns")
        return SCase(patterns, self.block(node.body), line)

    def pattern(self, node):
        line = node.lineno
        if isinstance(node, ast.MatchAs):
            if node.pattern is None:
                return PWild(line) if node.name is None else PVar(node.name, line)
            return PAs(self.pattern(node.pattern), node.name, line)
        if isinstance(node, ast.MatchClass):
            if node.kwd_attrs:
                self.fail(node, "keyword patterns are outside the checked fragment")
            if not isinstance(node.cls, ast.Name):
                self.fail(node, "a constructor pattern names its class directly")
            return PCon(node.cls.id, tuple(self.pattern(item) for item in node.patterns), line)
        if isinstance(node, ast.MatchSequence):
            items = list(node.patterns)
            result = PCon("%nil", (), line)
            if items and isinstance(items[-1], ast.MatchStar):
                rest = items.pop()
                result = PWild(line) if rest.name is None else PVar(rest.name, line)
            for item in reversed(items):
                if isinstance(item, ast.MatchStar):
                    self.fail(node, "*rest is checked only at the end of a list pattern")
                result = PCon("%cons", (self.pattern(item), result), line)
            return result
        if isinstance(node, ast.MatchValue):
            value = node.value
            if (
                isinstance(value, ast.Constant)
                and isinstance(value.value, int)
                and not isinstance(value.value, bool)
                and value.value >= 0
            ):
                return PNum(value.value, line)
            self.fail(node, "only natural number literals are checked as value patterns")
        if isinstance(node, ast.MatchSingleton):
            if node.value is True or node.value is False:
                return PBool(node.value, line)
            self.fail(node, "None is outside the checked fragment")
        self.fail(node, f"{type(node).__name__} patterns are outside the checked fragment")

    # -- expressions ---------------------------------------------------------

    def expression(self, node):
        line = getattr(node, "lineno", 0)
        if isinstance(node, ast.Name):
            return SName(node.id, line)
        if isinstance(node, ast.Constant) and node.value is Ellipsis:
            return SHole(node.lineno)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return SText(node.value, line)
        if isinstance(node, ast.Constant):
            value = node.value
            if isinstance(value, bool):
                return SBool(value, line)
            if isinstance(value, int) and value >= 0:
                return SNum(value, line)
            self.fail(node, f"the literal {value!r} is outside the checked fragment")
        if isinstance(node, ast.Call):
            for argument in node.args:
                if isinstance(argument, ast.Starred):
                    self.fail(node, "starred arguments are outside the checked fragment")
            named = []
            for keyword in node.keywords:
                if keyword.arg is None:
                    self.fail(node, "starred arguments are outside the checked fragment")
                named.append(SKeyword(keyword.arg, self.expression(keyword.value), line))
            return SCall(
                self.expression(node.func),
                (*(self.expression(argument) for argument in node.args), *named),
                line,
            )
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                self.fail(node, "double underscore attributes are outside the checked fragment")
            return SAttr(self.expression(node.value), node.attr, line)
        if isinstance(node, ast.Tuple):
            if any(isinstance(item, ast.Starred) for item in node.elts):
                self.fail(node, "starred items are checked only in lists")
            return STuple(tuple(self.expression(item) for item in node.elts), line)
        if isinstance(node, ast.List):
            return SList(
                tuple(
                    SStar(self.expression(item.value), line)
                    if isinstance(item, ast.Starred)
                    else self.expression(item)
                    for item in node.elts
                ),
                line,
            )
        if isinstance(node, ast.ListComp):
            return self.comprehension(node)
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Slice):
            if node.slice.step is not None:
                self.fail(node, "a slice with a step is outside the checked fragment")
            start, stop = (
                None if end is None else self.expression(end)
                for end in (node.slice.lower, node.slice.upper)
            )
            return SSlice(self.expression(node.value), start, stop, line)
        if isinstance(node, ast.Subscript):
            if isinstance(node.slice, ast.Tuple):
                args = tuple(self.expression(item) for item in node.slice.elts)
            else:
                args = (self.expression(node.slice),)
            return SIndex(self.expression(node.value), args, line)
        if isinstance(node, ast.Lambda):
            arguments = node.args
            if (
                arguments.posonlyargs
                or arguments.kwonlyargs
                or arguments.vararg
                or arguments.kwarg
                or arguments.defaults
                or arguments.kw_defaults
            ):
                self.fail(node, "only plain lambda parameters are checked")
            return SLambda(
                tuple(argument.arg for argument in arguments.args),
                self.expression(node.body),
                line,
            )
        if isinstance(node, ast.IfExp):
            return SIf(
                self.expression(node.test),
                self.expression(node.body),
                self.expression(node.orelse),
                line,
            )
        if isinstance(node, ast.BinOp):
            operator = _BINARY.get(type(node.op))
            if operator is None:
                self.fail(node, f"operator {type(node.op).__name__} is outside the checked fragment")
            return SBin(operator, self.expression(node.left), self.expression(node.right), line)
        if isinstance(node, ast.Compare):
            if len(node.ops) != 1:
                # ``a < b < c`` computes ``b`` once, and that cannot be seen here.
                sides = [node.left, *node.comparators]
                parts = [
                    ast.copy_location(ast.Compare(left, [op], [right]), node)
                    for left, op, right in zip(sides, node.ops, sides[1:])
                ]
                return self.expression(ast.copy_location(ast.BoolOp(ast.And(), parts), node))
            operator = _COMPARE.get(type(node.ops[0]))
            if operator is None:
                self.fail(node, f"comparison {type(node.ops[0]).__name__} is outside the checked fragment")
            return SBin(
                operator,
                self.expression(node.left),
                self.expression(node.comparators[0]),
                line,
            )
        if isinstance(node, ast.BoolOp):
            operator = "and" if isinstance(node.op, ast.And) else "or"
            result = self.expression(node.values[0])
            for value in node.values[1:]:
                result = SBin(operator, result, self.expression(value), line)
            return result
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return SNot(self.expression(node.operand), line)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return SMinus(self.expression(node.operand), line)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Invert):
            return SInvert(self.expression(node.operand), line)
        self.fail(node, f"{type(node).__name__} is outside the checked fragment")
