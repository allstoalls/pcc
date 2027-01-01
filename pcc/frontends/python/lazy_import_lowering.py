"""``lazy import m`` (PEP 810) in terms of ordinary imports.

The statement itself imports nothing. Each statement that reads one of its
names runs the import first: at module level that binds the module's name, and
in a function a local one, which finds the module that another reader already
imported. A reader outside the module gets the name from a module
``__getattr__``. An ordinary import of a module that ``__lazy_modules__`` or
``PCC_LAZY_MODULES`` names is such a statement too.

A statement is the unit here, so ``ready and json.dumps(x)`` imports ``json``
even while ``ready`` is false. A name that the module also binds in another
way is imported where its ``lazy import`` stands.
"""

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python import py_parse as pp
from pcc.frontends.python.builtin_function_values import module_bound_names
from pcc.frontends.python.pipeline_ast_wire import (
    _py_ast_field_names, _py_ast_field_value, _py_ast_node_replace,
)

# The compiler resolves the names of these modules itself, and importing one
# has no effect that a program could see.
_COMPILE_TIME = ("typing", "typing_extensions")

_PLACES = {
    "function": "functions",
    "class": "classes",
    "try": "try/except blocks",
}


def lazy_import_error(statement, place: str) -> str:
    """CPython's message for a ``lazy`` statement that cannot stand in
    ``place``: "function", "class", "try" or "module"; empty when it can."""
    kind = "import" if isinstance(statement, pp._Import) else "from ... import"
    if place != "module":
        return "lazy " + kind + " not allowed inside " + _PLACES[place]
    if isinstance(statement, pp._ImportFrom):
        if statement.module == "__future__" and not statement.level:
            return "lazy from __future__ import is not allowed"
        for name, _alias in statement.names:
            if name == "*":
                return "lazy from ... import * is not allowed"
    return ""


def _nested_blocks(statement) -> list:
    """The blocks of a parsed statement, each with the place it makes."""
    if isinstance(statement, pp._FuncDef):
        return [(statement.body, "function")]
    if isinstance(statement, pp._ClassDef):
        return [(statement.body, "class")]
    if isinstance(statement, (pp._If, pp._While, pp._For)):
        return [(statement.body, ""), (statement.else_body, "")]
    if isinstance(statement, pp._With):
        return [(statement.body, "")]
    if isinstance(statement, pp._Try):
        blocks = [(statement.body, "try"), (statement.else_body, "try"),
                  (statement.finally_body, "try")]
        for _exc_type, _name, handler_body in statement.handlers:
            blocks.append((handler_body, "try"))
        return blocks
    return []


def refused_lazy_import(body, place: str = "module"):
    """The first misplaced ``lazy`` statement of ``body`` and its message."""
    for statement in body or ():
        if isinstance(statement, (pp._Import, pp._ImportFrom)):
            if statement.is_lazy:
                message = lazy_import_error(statement, place)
                if message:
                    return statement, message
            continue
        for block, inner in _nested_blocks(statement):
            found = refused_lazy_import(block, inner or place)
            if found is not None:
                return found
    return None


def _literal_modules(value):
    """The strings of a display of string literals; None for any other value."""
    if isinstance(value, pp._Dict):
        elements = value.keys
    elif isinstance(value, (pp._List, pp._Tuple, pp._Set)):
        elements = value.elems
    else:
        return None
    names: set = set()
    for element in elements:
        if not isinstance(element, pp._Str):
            return None
        names.add("".join([part[0] for part in element.parts]))
    return names


class _LazyModules:
    """Makes the ordinary imports lazy that ``__lazy_modules__`` or the
    settings of the program name (program_annotations.program_lazy_modules)."""

    def __init__(self, package: str, program):
        self.package = package
        self.program = program
        # What ``__lazy_modules__`` holds where the next statement stands.
        self.listed: set = set()

    def _is_lazy(self, module: str) -> bool:
        if module in self.listed:
            return True
        for name in self.program:
            if module == name or module.startswith(name + "."):
                return True
        return False

    def _from_module(self, statement) -> str:
        if not statement.level:
            return statement.module
        parts = self.package.split(".")
        parts = parts[:len(parts) - statement.level + 1]
        if statement.module:
            parts.append(statement.module)
        return ".".join(parts)

    def _imports(self, statement) -> list:
        """``statement``, or an ``import a, b`` with only one lazy name in parts."""
        if statement.is_lazy:
            return [statement]
        if isinstance(statement, pp._ImportFrom):
            if self._is_lazy(self._from_module(statement)) and not lazy_import_error(statement, "module"):
                statement.is_lazy = True
            return [statement]
        parts: list = []
        for name in statement.names:
            parts.append(pp._Import(names=[name], line=statement.line, is_lazy=self._is_lazy(name[0])))
        if not any([part.is_lazy for part in parts]):
            return [statement]
        return parts

    def block(self, body, place: str = "") -> list:
        result: list = []
        for statement in body or ():
            if isinstance(statement, (pp._Import, pp._ImportFrom)):
                result.extend(self._imports(statement))
                continue
            if (isinstance(statement, (pp._Assign, pp._AugAssign)) and isinstance(statement.target, pp._Name)
                    and statement.target.ident == "__lazy_modules__"):
                names = None
                if isinstance(statement, pp._Assign) and not place:
                    names = _literal_modules(statement.value)
                if names is None:
                    raise LazyModulesError("__lazy_modules__ has to be a display of string literals"
                                           " at the top of the module", statement.line)
                self.listed = names
            elif isinstance(statement, (pp._If, pp._While, pp._For)):
                statement.body = self.block(statement.body, "block")
                statement.else_body = self.block(statement.else_body, "block")
            elif isinstance(statement, pp._With):
                statement.body = self.block(statement.body, "block")
            result.append(statement)
        return result


class LazyModulesError(Exception):
    """A ``__lazy_modules__`` that only running the module could tell."""

    def __init__(self, message: str, line: int):
        super().__init__(message)
        self.line = line


def mark_lazy_modules(body, module_name: str, is_package: bool, program) -> list:
    """The module-level ``body`` with ``is_lazy`` set where
    ``__lazy_modules__``, or ``program``, names the module."""
    package = module_name if is_package else module_name.rpartition(".")[0]
    return _LazyModules(package, program).block(body)


class LazyImports:
    """The names that a module's ``lazy`` statements bind."""

    def __init__(self):
        self.names: list = []
        # name -> [(module, level, attribute or "", alias or None), ...]
        self.sources: dict = {}
        # name -> the span of its first statement
        self.spans: dict = {}
        # The lifted statements, still in their places.
        self.placed: list = []

    def note(self, name: str, source, span) -> None:
        if name not in self.sources:
            self.names.append(name)
            self.sources[name] = []
            self.spans[name] = span
        self.sources[name].append(source)

    def place(self, statement):
        """Note the lifted ``statement`` and return it."""
        self.placed.append(statement)
        for first, alias in statement.names:
            if isinstance(statement, pa.Import):
                self.note(alias or first.split(".")[0], (first, 0, "", alias), statement.span)
            else:
                self.note(alias or first, (statement.module, statement.level, first, alias), statement.span)
        return statement

    def without(self, node, dropped):
        """``node`` with the placed statements binding no name of ``dropped``;
        None for a statement that binds nothing else."""
        if isinstance(node, tuple):
            items: list = []
            for item in node:
                kept_item = self.without(item, dropped)
                if kept_item is not None:
                    items.append(kept_item)
            if node and not items:
                items.append(pa.Pass(span=node[0].span))
            return tuple(items)
        if isinstance(node, (pa.Import, pa.ImportFrom)):
            for statement in self.placed:
                if statement is node:
                    kept: list = []
                    for first, alias in node.names:
                        name = alias or (first.split(".")[0] if isinstance(node, pa.Import) else first)
                        if name not in dropped:
                            kept.append((first, alias))
                    if not kept:
                        return None
                    return _py_ast_node_replace(node, {"names": tuple(kept)})
            return node
        if isinstance(node, (pa.If, pa.While, pa.For)):
            return _py_ast_node_replace(node, {
                "body": self.without(node.body, dropped),
                "else_body": self.without(node.else_body, dropped),
            })
        if isinstance(node, pa.With):
            return _py_ast_node_replace(node, {"body": self.without(node.body, dropped)})
        return node

    def statements(self, name: str, span) -> list:
        """Ordinary imports that bind ``name``."""
        result: list = []
        for module_name, level, attribute, alias in self.sources[name]:
            if attribute:
                result.append(pa.ImportFrom(
                    span=span, module=module_name, names=((attribute, alias),), level=level))
            else:
                result.append(pa.Import(span=span, names=((module_name, alias),)))
        return result


def _names_read(node, wanted, found: list) -> None:
    """Add the names of ``wanted`` that evaluating ``node`` may read, in order. The body
    of a function is not evaluated with its definition."""
    if isinstance(node, tuple):
        for item in node:
            _names_read(item, wanted, found)
    elif isinstance(node, pa.Name):
        if node.ident in wanted and node.ident not in found:
            found.append(node.ident)
    elif isinstance(node, pa.FuncDef):
        _names_read(node.decorators, wanted, found)
        for argument in node.args:
            _names_read(argument.default, wanted, found)
    elif isinstance(node, pa.Arg):
        _names_read(node.default, wanted, found)
    elif isinstance(node, (pa.Stmt, pa.Expr, pa.ExceptHandler)):
        for field in _py_ast_field_names(node):
            if field != "span" and field != "ty":
                _names_read(_py_ast_field_value(node, field), wanted, found)


def _header_reads(statement, wanted) -> list:
    """The names read before any block inside ``statement`` starts."""
    found: list = []
    if isinstance(statement, (pa.If, pa.While)):
        _names_read(statement.cond, wanted, found)
    elif isinstance(statement, pa.For):
        _names_read(statement.iter, wanted, found)
        _names_read(statement.target, wanted, found)
    elif isinstance(statement, pa.With):
        _names_read(statement.items, wanted, found)
    elif isinstance(statement, pa.Try):
        for handler in statement.handlers:
            _names_read(handler.exc_type, wanted, found)
    else:
        _names_read(statement, wanted, found)
    return found


class _Scope:
    """The body of a module or function that reads the lazy names."""

    def __init__(self, imports: LazyImports, wanted: set):
        self.imports = imports
        self.wanted = wanted

    def block(self, body, imported) -> tuple:
        """``body`` with an import before the first reader of each name that
        is not in ``imported``."""
        done = set(imported)
        result: list = []
        for statement in body:
            for name in _header_reads(statement, self.wanted):
                if name not in done:
                    result.extend(self.imports.statements(name, statement.span))
                    done.add(name)
            result.append(self.inside(statement, done))
        return tuple(result)

    def inside(self, statement, done):
        """``statement`` with its own blocks rewritten."""
        if isinstance(statement, (pa.If, pa.While, pa.For)):
            return _py_ast_node_replace(statement, {
                "body": self.block(statement.body, done),
                "else_body": self.block(statement.else_body, done),
            })
        if isinstance(statement, pa.With):
            return _py_ast_node_replace(statement, {"body": self.block(statement.body, done)})
        if isinstance(statement, pa.Try):
            handlers: list = []
            for handler in statement.handlers:
                handlers.append(_py_ast_node_replace(
                    handler, {"body": self.block(handler.body, done)}))
            return _py_ast_node_replace(statement, {
                "body": self.block(statement.body, done),
                "handlers": tuple(handlers),
                "else_body": self.block(statement.else_body, done),
                "finally_body": self.block(statement.finally_body, done),
            })
        return self.definitions(statement)

    def definitions(self, node):
        """``node`` with the functions it defines rewritten. The names of a
        class body are its own, so an import never goes there."""
        if isinstance(node, tuple):
            changed = False
            items: list = []
            for item in node:
                new = self.definitions(item)
                if new is not item:
                    changed = True
                items.append(new)
            return tuple(items) if changed else node
        if isinstance(node, pa.FuncDef):
            hidden = module_bound_names(node.body)
            for argument in node.args:
                hidden.add(argument.name)
            wanted: set = set()
            for name in self.wanted:
                if name not in hidden:
                    wanted.add(name)
            if not wanted:
                return node
            body = _Scope(self.imports, wanted).block(node.body, ())
            return _py_ast_node_replace(node, {"body": body})
        if isinstance(node, (pa.ClassDef, pa.If, pa.While, pa.For, pa.With)):
            changes = {"body": self.definitions(node.body)}
            if isinstance(node, (pa.If, pa.While, pa.For)):
                changes["else_body"] = self.definitions(node.else_body)
            return _py_ast_node_replace(node, changes)
        return node


def _getattr_source(imports: LazyImports, parameter: str) -> str:
    lines = ["def __getattr__(" + parameter + "):"]
    for name in imports.names:
        lines.append("    if " + parameter + " == " + repr(name) + ":")
        lines.append("        return " + name)
    lines.append("    raise AttributeError('module ' + repr(__name__) + ' has no attribute ' + repr("
                 + parameter + "))")
    return "\n".join(lines) + "\n"


def _reader(imports: LazyImports, parameter: str, lift):
    """A module ``__getattr__`` that imports each name before it returns it.
    The imports have the places of their statements, whose file tells what a
    relative one starts from."""
    function = lift(_getattr_source(imports, parameter))
    body = list(function.body)
    for index in range(len(imports.names)):
        name = imports.names[index]
        found = imports.statements(name, imports.spans[name])
        body[index] = _py_ast_node_replace(body[index], {"body": tuple(found) + tuple(body[index].body)})
    return _py_ast_node_replace(function, {"body": tuple(body)})


def lower_lazy_imports(body, imports: LazyImports, lift) -> tuple:
    """``body`` with the names of ``imports`` imported by their readers.
    ``lift`` turns the source of a function into its definition."""
    body = tuple(body)
    rebound = module_bound_names(imports.without(body, imports.names))
    wanted: set = set()
    for name in imports.names:
        if name not in rebound and imports.sources[name][0][0] not in _COMPILE_TIME:
            wanted.add(name)
    if not wanted:
        return body
    body = imports.without(body, wanted)
    kept = LazyImports()
    for name in imports.names:
        if name in wanted:
            kept.names.append(name)
            kept.sources[name] = imports.sources[name]
            kept.spans[name] = imports.spans[name]
    rewritten = _Scope(kept, wanted).block(body, ())
    result: list = []
    own = None
    for statement in rewritten:
        if isinstance(statement, pa.FuncDef) and statement.name == "__getattr__" and statement.args:
            own = statement
    reader = _reader(kept, own.args[0].name if own is not None else "name", lift)
    for statement in rewritten:
        if statement is own:
            # The module's own function answers every other name.
            result.append(_py_ast_node_replace(
                own, {"body": tuple(reader.body[:len(reader.body) - 1]) + tuple(own.body)}))
        else:
            result.append(statement)
    if own is None:
        result.append(reader)
    return tuple(result)
