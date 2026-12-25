"""Subclasses that no module exports, and what they replace in their bases.

A module's exports name the classes its body defines at the top level. A
class statement in a function, a class body or an ``if`` block, and a call
such as ``type(name, bases, namespace)``, make subclasses the export graph
does not have:

    def verifying(verify):
        class Handler(StreamRequestHandler):
            def handle(self): ...
        return Handler

``BaseRequestHandler.__init__`` calls ``self.handle()``, and must find that
method, whichever module it is in. subclass_rows reads those subclasses off a
raw module; publish_inner_subclasses joins the rows of every module with the
export graph and records on each base class the names a subclass may bind
(INNER_SUBCLASS_NAMES) and the fields it may keep elsewhere
(INNER_MOVED_FIELDS), for class_override_index.

``exec`` of a source that is known only when the program runs can subclass
any class and bind any name. So can a source file that a loader or an import
runs (pipeline_import_links.py), and an assignment to ``__bases__``.

``class Both(first, second)`` over values, and ``type(name, bases, {})``, put
two classes together that the program's text does not relate. Either can
find a method of the other first, and the second keeps its fields after
those of the first (FIELDS_MOVE).
"""
from __future__ import annotations

from pcc.frontends.python.codegen.builtin_exceptions import BUILTIN_EXC_TAG
from pcc.frontends.python.codegen.class_override_index import (
    FIELDS_MOVE, INNER_MOVED_FIELDS, INNER_SUBCLASS_NAMES, export_class_index,
    export_class_parents,
)
from pcc.frontends.python.pipeline_import_links import changes_sys_path, linked_import_modules
from pcc.frontends.python.private_names import mangle_private_name
from pcc.frontends.python.py_lex import LexError
from pcc.frontends.python.py_parse import (
    ParseError, _Assign, _AugAssign, _Attr, _Await, _BinOp, _BoolOp, _Call, _ClassDef, _Dict, _Expr, _For,
    _FuncDef, _If, _List, _Name, _Return, _Starred, _Str, _Subscript, _Ternary, _Try, _Tuple,
    _While, _With, parse,
)

ANY = "*"
# The class name of a row for a call that makes a class only if each base it
# names is one: ``Meta("Handler", (Base,), {...})``, not ``f(x, (a, b), {})``.
MAYBE = "?"
# That of a module that changes ``sys.path``: its imports run source files if
# the program has what runs them.
ON_PATH = "."

# Library modules whose ``exec`` runs a timed statement, an option file or a
# module found by the import system. A program of the last kind names what
# runs the module itself.
_NO_PROGRAM_SOURCE = frozenset({
    "_frozen_importlib", "_frozen_importlib_external", "importlib._bootstrap",
    "importlib._bootstrap_external", "optparse", "timeit",
})

# The compiler's own packages. A program it runs subclasses the library's and
# its own classes, never these.
_COMPILER_PACKAGES = (
    "pcc.analysis.", "pcc.backend.", "pcc.bootstrap.", "pcc.driver.", "pcc.frontends.",
    "pcc.gpu_runtime.", "pcc.ir.", "pcc.kernel_ir.", "pcc.package.", "pcc.support.", "pcc.tools.",
)

# Bases with no compiled method that a subclass could replace.
_BUILTIN_BASES = frozenset({
    "BaseException", "Exception", "bool", "bytearray", "bytes", "complex", "dict", "float",
    "frozenset", "int", "list", "memoryview", "object", "property", "range", "set", "slice",
    "staticmethod", "classmethod", "str", "tuple", "type",
})


def _blocks(stmt) -> tuple:
    kind = type(stmt)
    if kind is _FuncDef or kind is _ClassDef or kind is _With:
        return (stmt.body,)
    if kind is _If or kind is _While or kind is _For:
        return (stmt.body, stmt.else_body)
    if kind is _Try:
        blocks = [stmt.body, stmt.else_body, stmt.finally_body]
        for handler in stmt.handlers:
            blocks.append(handler[2])
        return tuple(blocks)
    return ()


def _literal_text(expr):
    """The text of a string literal, or of the literal a ``%`` formats."""
    while type(expr) is _BinOp:
        expr = expr.lhs
    if type(expr) is not _Str:
        return None
    text = ""
    for part, _is_raw in expr.parts:
        text = text + part
    return text


def _runs_unknown_source(call) -> bool:
    """Whether a call hands ``exec`` a source that may define a class."""
    if type(call.func) is _Name and call.func.ident == "exec":
        text = _literal_text(call.args[0]) if call.args else None
        return text is None or "class " in text or "type(" in text
    for arg in call.args:
        if type(arg) is _Name and arg.ident == "exec":
            return True
    return False


def _calls_in(expr, calls) -> None:
    """Append the calls of an expression a statement evaluates."""
    pending = [expr]
    while pending:
        node = pending.pop()
        kind = type(node)
        if kind is _Call:
            calls.append(node)
            pending.append(node.func)
            for arg in node.args:
                pending.append(arg[2] if type(arg) is tuple else arg)
        elif kind is _Attr:
            pending.append(node.obj)
        elif kind is _Tuple or kind is _List:
            pending.extend(node.elems)
        elif kind is _Dict:
            pending.extend(node.values)
        elif kind is _Starred or kind is _Await:
            pending.append(node.value)
        elif kind is _Ternary:
            pending.append(node.then_expr)
            pending.append(node.else_expr)
        elif kind is _BoolOp:
            pending.extend(node.values)


def _target_names(target, names) -> None:
    pending = [target]
    while pending:
        node = pending.pop()
        kind = type(node)
        if kind is str:
            names[node] = True
        elif kind is _Name:
            names[node.ident] = True
        elif kind is _Tuple or kind is _List:
            pending.extend(node.elems)
        elif kind is _Starred:
            pending.append(node.value)


def _body_names(cls):
    """``(names, shadows)`` of a class statement: every name its body binds
    or its methods store on their first parameter, and those among the
    former whose value may be a property or another data descriptor."""
    names = {}
    shadows = {}
    methods = []
    pending = list(cls.body)
    while pending:
        stmt = pending.pop()
        kind = type(stmt)
        if kind is _FuncDef:
            names[stmt.name] = True
            if stmt.decorators:
                shadows[stmt.name] = True
            methods.append(stmt)
        elif kind is _ClassDef:
            names[stmt.name] = True
        else:
            if kind is _Assign and stmt.has_value or kind is _AugAssign or kind is _For:
                bound = {}
                _target_names(stmt.target, bound)
                names.update(bound)
                if kind is not _Assign or type(stmt.value) in (_Call, _Name, _Attr):
                    shadows.update(bound)
            elif kind is _With:
                for item in stmt.items:
                    _target_names(item[1], names)
            for block in _blocks(stmt):
                pending.extend(block or ())
    for method in methods:
        first = method.params[0][1] if method.params else ""
        pending = list(method.body)
        while pending:
            stmt = pending.pop()
            kind = type(stmt)
            if kind is _Assign or kind is _AugAssign or kind is _For:
                targets = [stmt.target]
            elif kind is _With:
                targets = [item[1] for item in stmt.items]
            else:
                targets = []
            while targets:
                target = targets.pop()
                if type(target) is _Tuple or type(target) is _List:
                    targets.extend(target.elems)
                elif (type(target) is _Attr and type(target.obj) is _Name
                        and target.obj.ident == first):
                    names[target.name] = True
            for block in _blocks(stmt):
                pending.extend(block or ())
    return ([mangle_private_name(cls.name, name) for name in names],
            [mangle_private_name(cls.name, name) for name in shadows])


def _base_path(expr, aliases) -> str:
    """The dotted name of a base through the module's imports, its bare name
    when no import binds it, "" for a value or ANY for one that holds bases."""
    if type(expr) is _Starred:
        return ANY
    if type(expr) is _Subscript:
        expr = expr.obj
    names = []
    while type(expr) is _Attr:
        names.append(expr.name)
        expr = expr.obj
    if type(expr) is not _Name:
        return ""
    path = aliases.get(expr.ident)
    if path is None:
        return "" if names else expr.ident
    for name in reversed(names):
        path = path + "." + name
    return path


def _call_row(call, module_name, aliases, library):
    """The row of a call that makes a class, or None."""
    args = call.args
    keywords = {}
    positional = []
    for arg in args:
        if type(arg) is tuple:
            keywords[arg[1]] = arg[2]
        else:
            positional.append(arg)
    called = ""
    if type(call.func) is _Name:
        called = call.func.ident
    elif type(call.func) is _Attr:
        called = call.func.name
    namespace = None
    name = ""
    if called == "new_class" or called == "make_dataclass":
        bases = keywords.get("bases")
        if bases is None and called == "new_class" and len(positional) > 1:
            bases = positional[1]
        if bases is None:
            return None
    elif len(positional) == 3 and called == "type" and type(call.func) is _Name:
        bases = positional[1]
        namespace = positional[2]
    elif (len(positional) == 3 and type(positional[1]) is _Tuple
            and type(positional[2]) is _Dict):
        bases = positional[1]
        namespace = positional[2]
        name = MAYBE
    else:
        return None
    paths = [ANY]
    if type(bases) is _Tuple:
        paths = [_base_path(base, aliases) for base in bases.elems]
    names = [ANY]
    shadows = [ANY]
    if type(namespace) is _Dict:
        names = []
        shadows = []
        for key, value in zip(namespace.keys, namespace.values):
            text = _literal_text(key) if type(key) is _Str else None
            if text is None:
                names = [ANY]
                shadows = [ANY]
                break
            names.append(text)
            if type(value) in (_Call, _Name, _Attr):
                shadows.append(text)
    if names == [ANY] and ("" in paths or ANY in paths) and library:
        # A library's own class factory (types.new_class). Whether a program
        # hands it one of its classes shows where the program calls it.
        return None
    return (module_name, name, paths, names, shadows)


def subclass_rows(raw_mod, module_name: str, aliases: dict, library: bool, source: str) -> list:
    """The subclasses a raw module makes outside its top-level statements:
    ``(module, class name, base paths, bound names, shadowing names)``."""
    rows = []
    if not library:
        if "_pcc_eval" in linked_import_modules(source):
            rows.append((module_name, "", [""], [ANY], [ANY]))
        elif changes_sys_path(source):
            rows.append((module_name, ON_PATH, [""], [ANY], [ANY]))
    pending = []
    calls = []
    for stmt in raw_mod.body:
        if type(stmt) is _ClassDef:
            pending.extend(stmt.body)
        else:
            pending.append(stmt)
    while pending:
        stmt = pending.pop()
        kind = type(stmt)
        if kind is _ClassDef:
            bases = [base for base in stmt.bases if type(base) is not tuple]
            if bases:
                names, shadows = _body_names(stmt)
                rows.append((module_name, stmt.name, [_base_path(base, aliases) for base in bases],
                             names, shadows))
        elif kind is _Assign or kind is _Return:
            if stmt.value is not None:
                _calls_in(stmt.value, calls)
        elif kind is _Expr:
            _calls_in(stmt.expr, calls)
        for block in _blocks(stmt):
            pending.extend(block or ())
    for call in calls:
        if _runs_unknown_source(call):
            if module_name not in _NO_PROGRAM_SOURCE:
                rows.append((module_name, "", [""], [ANY], [ANY]))
        else:
            row = _call_row(call, module_name, aliases, library)
            if row is not None:
                rows.append(row)
    return rows


def needs_class_graph(src_path: str) -> bool:
    """Whether a program of one module makes a class over a base that its text
    does not name, or gives one other bases. Only a compile with a class graph guards against that one."""
    try:
        with open(src_path, "r", encoding="utf-8") as file:
            source = file.read()
        if "class " not in source:
            return False
        raw_mod = parse(source, filename=src_path)
    except (OSError, UnicodeDecodeError, LexError, ParseError):
        # The compile itself reports it.
        return False
    known = set(_BUILTIN_BASES)
    for stmt in raw_mod.body:
        if type(stmt) is _ClassDef:
            known.add(stmt.name)
    from pcc.frontends.python.pipeline_closed_world import _closed_world_raw_module_attribute_writes

    for _module, name, paths, _bound, _shadows in _closed_world_raw_module_attribute_writes(
            raw_mod, "", False, False, source)[2]:
        if name in ("", MAYBE):
            return True
        for path in paths:
            if path not in known:
                return True
    return False


class _Graph:
    """The export classes and, per class, its ancestors and bound names."""

    def __init__(self, native_exports):
        self.records, self.owners, self.aliases, self.names = export_class_index(native_exports)
        self.parents = export_class_parents(self.records, self.owners, self.aliases, self.names)
        self.lineages = {}
        self.resolved = {}

    def lineage(self, key):
        found = self.lineages.get(key)
        if found is None:
            found = {key}
            pending = list(self.parents[key])
            while pending:
                base = pending.pop()
                if base not in found:
                    found.add(base)
                    pending.extend(self.parents.get(base, ()))
            self.lineages[key] = found
        return found

    def resolved_names(self, key):
        """The method and class attribute names an instance of the class finds."""
        found = self.resolved.get(key)
        if found is None:
            found = set()
            for member in self.lineage(key):
                info = self.records[member]
                found.update(info.get("attribute_names", ()))
                for method in info.get("methods", ()):
                    found.add(method["name"])
            self.resolved[key] = found
        return found

    def name_owners(self):
        """The classes that bind each method or class attribute name."""
        owners = {}
        for key, info in self.records.items():
            for name in info.get("attribute_names", ()):
                owners.setdefault(name, []).append(key)
            for method in info.get("methods", ()):
                owners.setdefault(method["name"], []).append(key)
        return owners

    def names_beside(self, key, owners):
        """The names an instance of the class finds that a class neither above
        nor below it binds as well."""
        lineage = self.lineage(key)
        found = set()
        for name in self.resolved_names(key):
            for owner in owners[name]:
                if owner not in lineage and key not in self.lineage(owner):
                    found.add(name)
                    break
        return found

    def bases(self, module_name, path, inner, visiting):
        """The export classes a base path may name, or None for any."""
        key = self.aliases.get(module_name, {}).get(path)
        if key is not None:
            return (key,)
        if path in _BUILTIN_BASES or path in BUILTIN_EXC_TAG:
            return ()
        if "." not in path:
            rows = inner.get((module_name, path))
            if rows is None or path in visiting:
                return () if rows else None
            found = []
            for row in rows:
                for base in row[2]:
                    keys = self.bases(module_name, base, inner, visiting + (path,))
                    if keys is None:
                        return None
                    found.extend(keys)
            return tuple(found)
        module, _dot, name = path.rpartition(".")
        key = self.aliases.get(module, {}).get(name)
        if key is not None:
            return (key,)
        # A re-export, before the re-exports are merged, or a stand-in such
        # as typing.MutableMapping.
        return tuple(sorted(self.names.get(name, ()))) or None


def publish_inner_subclasses(native_exports, rows) -> None:
    """Record on every class export what the subclasses in ``rows`` may bind
    and move."""
    if not rows:
        return
    graph = _Graph(native_exports)
    inner = {}
    for row in rows:
        if row[1] not in ("", MAYBE, ON_PATH):
            inner.setdefault((row[0], row[1]), []).append(row)
    names = {}
    moved = {}
    everywhere = set()
    everywhere_moved = set()
    joined = False
    for module_name, class_name, paths, bound, shadows in rows:
        known = []
        any_base = False
        for path in paths:
            keys = graph.bases(module_name, path, inner, ()) if path else None
            if keys is None:
                any_base = True
            else:
                known.append((path is not paths[0] or any_base, keys))
        if any_base:
            if class_name == MAYBE or class_name == ON_PATH and not (
                    "_imp" in native_exports and "_pcc_eval" in native_exports):
                continue
            everywhere.update(bound)
            everywhere_moved.update(shadows)
            if ANY in paths or len(paths) > 1:
                joined = True
        family = set()
        for _later, keys in known:
            for key in keys:
                family.update(graph.lineage(key))
        first = set()
        for later, keys in known:
            for key in keys:
                lineage = graph.lineage(key)
                for member in lineage:
                    found = names.setdefault(member, set())
                    inherited = graph.resolved_names(member)
                    if any_base or ANY in bound:
                        found.update(inherited)
                    else:
                        found.update(bound)
                        for other in family - graph.lineage(member):
                            found.update(inherited & graph.resolved_names(other))
                    if later and member not in first:
                        # The class lays out an earlier base's fields first.
                        moved.setdefault(member, set()).add(ANY)
                    elif shadows:
                        moved.setdefault(member, set()).update(shadows)
                if not later:
                    first.update(lineage)
    owners = graph.name_owners() if joined else {}
    for key, info in graph.records.items():
        found = names.get(key, set())
        if (everywhere or joined) and not key.startswith(_COMPILER_PACKAGES):
            found = found | (graph.resolved_names(key) & everywhere)
            if ANY in everywhere:
                found.add(ANY)
            elif joined:
                found.update(graph.names_beside(key, owners))
                found.add(FIELDS_MOVE)
        if found:
            info[INNER_SUBCLASS_NAMES] = tuple(sorted(found))
        fields = moved.get(key, set()) | (everywhere_moved - {ANY})
        if fields:
            info[INNER_MOVED_FIELDS] = tuple(sorted(fields))
