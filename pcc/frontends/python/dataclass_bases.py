"""Dataclasses with a base or options that only the running program knows.

The compiler writes the methods of a dataclass from the fields of its own body
and from those of its bases, which it finds by their class statements. A base
can be any value::

    Base = make_base()                  def plan(base):
    @dataclass                              @dataclass
    class Order(Base):                      class Plan(base):
        size: int                               steps: int

Such a dataclass gets its methods when the class statement runs, from the
dataclasses module as in CPython: its decorator becomes a value of the same
function (``(dataclass,)[0]``). So does one whose ``__bases__`` the program
assigns (assigned_bases.py), one over a class that is an attribute of a
class, and one whose decorator has an option that is not the word ``True`` or
``False``: ``@dataclass(frozen=True, **OPTIONS)``, ``@dataclass(slots=MODERN)``.

A base has a class statement when each binding of its name is a class statement
or an import of such a name from a module of the program. The bases of modules
that are not in the program (``enum.Enum``) stay with the compiler.
"""
from __future__ import annotations

import re

from pcc.frontends.python.assigned_bases import BASES
from pcc.frontends.python.py_parse import (
    _Attr,
    _Bool,
    _Call,
    _ClassDef,
    _For,
    _FuncDef,
    _Import,
    _ImportFrom,
    _Name,
    _None,
    _Num,
    _Starred,
    _Subscript,
    _Try,
    _Tuple,
    _With,
)
from pcc.frontends.python.star_import_names import _absolute_module, _blocks

_CLASS, _VALUE, _MODULE, _MEMBER = "class", "value", "module", "member"


class ClassStatements:
    """Which names have a class statement. ``read_module(name)`` gives the
    parsed source and whether it is a package, or None for a module that the
    program does not have."""

    def __init__(self, read_module):
        self.read_module = read_module
        self.scopes = {}

    def module_scope(self, name):
        if name not in self.scopes:
            read = self.read_module(name)
            self.scopes[name] = None if read is None else _Scope(read[0].body, name, read[1])
        return self.scopes[name]

    def has_member(self, module_name, name, seen) -> bool:
        """Whether ``name`` of a module is a class with a statement, or of a
        module that the program lacks."""
        if (module_name, name) in seen:
            return True
        seen.add((module_name, name))
        scope = self.module_scope(module_name)
        if scope is None:
            return True
        if name in scope.names:
            return self.is_class(scope.names[name], seen)
        for source in scope.stars:
            origin = self.module_scope(source)
            if origin is not None and (name in origin.names or origin.stars):
                return self.has_member(source, name, seen)
        return True

    def is_class(self, bindings, seen) -> bool:
        if len(bindings) > 1 and any(kind == _CLASS for kind, _what in bindings):
            return False  # which statement ran depends on the program
        for kind, what in bindings:
            if kind == _VALUE or kind == _MODULE:
                return False
            if kind == _MEMBER and not self.has_member(what[0], what[1], seen):
                return False
        return True

    def module_of(self, expression, scopes):
        """The dotted name of the module that an expression names, or ""."""
        if isinstance(expression, _Attr):
            owner = self.module_of(expression.obj, scopes)
            return owner + "." + expression.name if owner else ""
        if not isinstance(expression, _Name):
            return ""
        bindings = _look_up(expression.ident, scopes)
        if not bindings or len(bindings) > 1:
            return ""
        kind, what = bindings[0]
        if kind == _MODULE:
            return what
        if kind == _MEMBER:
            name = what[0] + "." + what[1]
            package = self.module_scope(what[0])
            if (package is None or what[1] not in package.names) and self.module_scope(name) is not None:
                return name
        return ""

    def names_class(self, expression, scopes) -> bool:
        if isinstance(expression, _Subscript):
            expression = expression.obj  # Generic[T]
        if isinstance(expression, _Name):
            bindings = _look_up(expression.ident, scopes)
            return not bindings or self.is_class(bindings, set())
        if isinstance(expression, _Attr):
            module_name = self.module_of(expression.obj, scopes)
            return (bool(module_name) and not self._is_inside_a_module(module_name)
                    and self.has_member(module_name, expression.name, set()))
        return False

    def _is_inside_a_module(self, path) -> bool:
        """Whether a dotted path that names no module of the program starts
        with one: then its owner is a class or another value."""
        if self.module_scope(path) is not None:
            return False
        owner = path.rpartition(".")[0]
        while owner:
            if self.module_scope(owner) is not None:
                return True
            owner = owner.rpartition(".")[0]
        return False


class _Scope:
    """The bindings of a module, a function or a class body by name."""

    def __init__(self, body, module_name, is_package, of_class=False, parameters=()):
        self.names, self.stars, self.of_class = {}, [], of_class
        self.place = module_name, is_package
        for name in parameters:
            self.bind(name, _VALUE)
        self.read(body)

    def bind(self, name, kind, what=None):
        self.names.setdefault(name, []).append((kind, what))

    def bind_values(self, statement):
        from pcc.frontends.python.py_lift import scope_bindings

        found: dict = {}
        scope_bindings([statement], found, [])
        for name in found:
            self.bind(name, _VALUE)

    def read(self, body):
        for statement in body or ():
            if isinstance(statement, _ClassDef):
                self.bind(str(statement.name), _CLASS)
            elif isinstance(statement, _Import):
                for imported, alias in statement.names:
                    self.bind(alias or imported.split(".")[0], _MODULE,
                              imported if alias else imported.split(".")[0])
            elif isinstance(statement, _ImportFrom):
                source = _absolute_module(statement, *self.place)
                for imported, alias in statement.names:
                    if imported == "*":
                        self.stars.append(source)
                    else:
                        self.bind(alias or imported, _MEMBER, (source, imported))
            else:
                blocks = _blocks(statement)
                if not blocks:
                    self.bind_values(statement)
                    continue
                if isinstance(statement, _For):
                    self.bind_target(statement.target)
                elif isinstance(statement, _With):
                    for _context, target in statement.items:
                        self.bind_target(target)
                elif isinstance(statement, _Try):
                    for handler in statement.handlers:
                        self.bind_target(handler[1])
                for block in blocks:
                    self.read(block)

    def bind_target(self, target):
        if isinstance(target, str):
            self.bind(target, _VALUE)
        elif isinstance(target, _Name):
            self.bind(str(target.ident), _VALUE)
        else:
            for item in getattr(target, "elems", None) or ():
                self.bind_target(item)


def _look_up(name, scopes):
    """What the name means in the innermost of ``scopes``. The names of a
    class body are not seen in the functions and classes inside it."""
    for index in range(len(scopes) - 1, -1, -1):
        scope = scopes[index]
        if scope.of_class and index != len(scopes) - 1:
            continue
        if name in scope.names:
            return scope.names[name]
    return ()


def _applied_dataclass(decorator, scopes):
    """The function of a decorator that is ``dataclasses.dataclass``."""
    function = decorator.func if isinstance(decorator, _Call) else decorator
    if isinstance(function, _Name):
        bindings = _look_up(function.ident, scopes)
        if not bindings and function.ident == "dataclass" or (_MEMBER, ("dataclasses", "dataclass")) in bindings:
            return function
    elif isinstance(function, _Attr) and function.name == "dataclass" and isinstance(function.obj, _Name):
        if (_MODULE, "dataclasses") in _look_up(function.obj.ident, scopes):
            return function
    return None


def _has_open_option(decorator) -> bool:
    """Whether only the running program knows an option of the decorator."""
    if not isinstance(decorator, _Call):
        return False
    for argument in decorator.args:
        if isinstance(argument, _Starred):
            return True
        if isinstance(argument, tuple) and not isinstance(argument[2], (_Bool, _None)):
            return True
    return False


def completed_at_run_time(decorators) -> bool:
    """Whether ``complete_at_run_time`` changed one of these decorators."""
    for decorator in decorators or ():
        function = decorator.func if isinstance(decorator, _Call) else decorator
        if (isinstance(function, _Subscript) and isinstance(function.obj, _Tuple) and len(function.obj.elems) == 1
                and isinstance(function.obj.elems[0], (_Name, _Attr)) and isinstance(function.idx, _Num)):
            return True
    return False


def _open_dataclasses(body, scopes, classes, assigned, top, found) -> None:
    """Add to ``found`` the dataclasses that the running program completes."""
    for statement in body or ():
        if isinstance(statement, _ClassDef):
            decorators = [index for index, decorator in enumerate(statement.decorators or ())
                          if _applied_dataclass(decorator, scopes) is not None]
            if any(_has_open_option(statement.decorators[index]) for index in decorators):
                found.append((statement, decorators))
            elif statement.bases and decorators:
                # The parser keeps a keyword (metaclass=...) as a tuple.
                bases = [base for base in statement.bases if not isinstance(base, tuple)]
                moved = BASES in assigned or top and statement.name + "." + BASES in assigned
                if moved and bases and all(map(_is_path, bases)) or not all(
                        classes.names_class(base, scopes) for base in bases):
                    found.append((statement, decorators))
            inner = _Scope(statement.body, *scopes[0].place, of_class=True)
            _open_dataclasses(statement.body, [*scopes, inner], classes, assigned, False, found)
        elif isinstance(statement, _FuncDef):
            names = [name for name in map(_parameter_name, statement.params or ()) if name]
            inner = _Scope(statement.body, *scopes[0].place, parameters=names)
            _open_dataclasses(statement.body, [*scopes, inner], classes, assigned, False, found)
        else:
            for block in _blocks(statement):
                _open_dataclasses(block, scopes, classes, assigned, top, found)


def _is_path(base) -> bool:
    while isinstance(base, _Attr):
        base = base.obj
    return isinstance(base, _Name)


def _parameter_name(parameter) -> str:
    """The name of one of the parser's (kind, name, annotation, default)."""
    return parameter[1] if isinstance(parameter[1], str) else ""


def _found_in(module, module_name, is_package, classes, assigned) -> list:
    scope = _Scope(module.body, module_name, is_package)
    classes.scopes.setdefault(module_name, scope)
    found: list = []
    _open_dataclasses(module.body, [scope], classes, assigned, True, found)
    return found


def complete_at_run_time(module, module_name, is_package, classes, assigned=()) -> None:
    """Change the decorators of those dataclasses in a parsed module.
    ``assigned`` has the marks of assigned_bases for it."""
    for statement, decorators in _found_in(module, module_name, is_package, classes, assigned):
        for index in decorators:
            decorator = statement.decorators[index]
            if isinstance(decorator, _Call):
                decorator.func = _as_value(decorator.func)
            else:
                statement.decorators[index] = _as_value(decorator)


def _as_value(function):
    place = function.line, function.start_line, function.col, function.end_line, function.end_col
    return _Subscript(_Tuple([function], *place), _Num("0", function.line, True, *place[1:]), *place)


_DATACLASS = re.compile(r"\bdataclass\b")
_OPEN_OPTION = re.compile(r"\bdataclass\s*\([^)]*(?:\*|=\s*(?!(?:True|False|None)\b))")
_CLASS_OVER_BASES = re.compile(r"^[ \t]*class\s+\w+\s*(?:\[[^\n]*?\]\s*)?\(([^)]*)\)?", re.M)


def may_have_open_dataclass(source, bases_assigned) -> bool:
    """Whether a source can hold a dataclass for ``complete_at_run_time``. A
    text whose classes only have bases with a class statement in it, and whose
    decorators only have literal options, has none, which spares the program's
    own parse."""
    if _DATACLASS.search(source) is None:
        return False
    if _OPEN_OPTION.search(source) is not None:
        return True
    for match in _CLASS_OVER_BASES.finditer(source):
        for base in match[1].split(","):
            base = base.strip()
            if not base or base == "object" or re.match(r"\w+\s*=", base):
                continue
            if bases_assigned or not base.isidentifier():
                return True
            if (re.search(r"^class\s+" + base + r"\b", source, re.M) is None
                    or re.search(r"^[ \t]*" + base + r"\s*[:=]", source, re.M) is not None):
                return True
    return False


def program_completes_dataclasses(sources, read_module) -> bool:
    """Whether a program needs the dataclasses module for one of these.
    ``sources`` has the name, the text and whether it is a package of each
    module that is not of the library."""
    bases_assigned = any(re.search(r"\.__bases__\s*=(?!=)", text) for _name, text, _is_package in sources)
    classes = ClassStatements(read_module)
    for name, text, is_package in sources:
        if may_have_open_dataclass(text, bases_assigned):
            read = read_module(name)
            if read is not None and _found_in(
                    read[0], name, is_package, classes, (BASES,) if bases_assigned else ()):
                return True
    return False
