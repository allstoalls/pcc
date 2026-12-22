"""Static imports between the freestanding modules of one image.

A freestanding module has no module object and runs no initialization, so
another module can import only what exists at compile time: functions with raw
signatures and integer constants. Both have an exact form inside a single
freestanding module already. An imported function becomes an ``extern``
declaration and an imported constant becomes a constant assignment, so type
inference, lowering and the freestanding verifier see nothing new.

Functions need no ``@c_abi_export`` here. An undecorated one gets the symbol
``user_<module>_<name>``, which keeps equal names in two modules apart.
"""
from __future__ import annotations

from pcc.driver.paths import module_root_from_src, module_name_from_src, resolve_module_src
from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.freestanding_constants import _literal_expr, constant_int_value
from pcc.frontends.python.pipeline_ast_wire import _py_ast_node_replace
from pcc.frontends.python.pipeline_freestanding import source_declares_freestanding_module
from pcc.frontends.python.pipeline_modes import PyPipelineError
from pcc.frontends.python.py_lift import LiftError, finish_lifted_module, lift_module
from pcc.frontends.python.py_parse import parse as parse_source
from pcc.frontends.python.raw_pointer_types import verified_c_abi_export_symbol
from pcc.frontends.python.symbol_names import identifier_symbol, module_symbol_suffix

_COMPILER_MODULES = ("pcc", "pcc.extern", "pcc.unsafe")
_EXTERN = "__pcc_extern"
_MARKERS = ("c_int64", "c_double", "c_bool", "c_ptr", "c_void")
_DYN = pa.DynType(name="dyn")
_STR = pa.StrType(name="str")


class FreestandingModule:
    """One module of the closure, with its imports already bound."""

    def __init__(self, name: str, path: str, tree) -> None:
        self.name = name
        self.path = path
        self.tree = tree
        self.exports = {}
        # Symbols of other modules that this one calls.
        self.imported_symbols = set()


def _error(node, message: str) -> PyPipelineError:
    span = node.span
    return PyPipelineError(span.file + ":" + str(span.line) + ":" + str(span.col) + ": " + message)


def _call(span, function: str, arguments):
    return pa.Call(span, _DYN, pa.Name(span, _DYN, function), arguments)


def _marker(annotation, result: bool) -> str:
    """The C type of one annotation, or '' when it has no raw form."""
    if isinstance(annotation, pa.IntType):
        return "c_int64"
    if isinstance(annotation, pa.FloatType):
        return "c_double"
    if isinstance(annotation, pa.BoolType):
        return "c_bool"
    if isinstance(annotation, pa.NoneType):
        return "c_void" if result else ""
    if isinstance(annotation, pa.ClassType) and annotation.name == "c_ptr":
        return "c_ptr"
    return ""


def _function_symbol(tree, function) -> str:
    symbol = verified_c_abi_export_symbol(tree, function)
    return symbol or "user_" + module_symbol_suffix(tree.name) + "_" + identifier_symbol(function.name)


def _collect_exports(module: FreestandingModule) -> None:
    for stmt in module.tree.body:
        if isinstance(stmt, pa.FuncDef):
            problem = ""
            parameters = []
            for arg in stmt.args:
                marker = _marker(arg.annotation, False)
                if not marker:
                    problem = "parameter " + repr(arg.name) + " needs a raw annotation (i64, float, bool or c_ptr)"
                    break
                if arg.has_default or arg.kind not in ("pos", "pos_only"):
                    problem = "parameter " + repr(arg.name) + " must be a plain positional parameter"
                    break
                parameters.append(marker)
            result = _marker(stmt.return_ty, True)
            if not problem and not result:
                problem = "its result needs a raw annotation (i64, float, bool, c_ptr or None)"
            module.exports[stmt.name] = (
                "function", _function_symbol(module.tree, stmt), tuple(parameters), result, problem,
            )


def _resolve_constants(order, modules) -> None:
    """Export every module's integer constants.

    A constant may use constants of other modules, whose imports may form a
    cycle, so each pass adds what the previous one made known.
    """
    changed = True
    while changed:
        changed = False
        for module in order:
            known = {}
            for stmt in module.tree.body:
                if isinstance(stmt, pa.ImportFrom):
                    provider = modules.get(_absolute_module(module, stmt))
                    if provider is None:
                        continue
                    for name, alias in stmt.names:
                        export = provider.exports.get(name)
                        if export is not None and export[0] == "constant":
                            known[alias or name] = export[1]
                elif isinstance(stmt, pa.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], pa.Name):
                    name = stmt.targets[0].ident
                    value = constant_int_value(stmt.value, known)
                    if value is None:
                        continue
                    known[name] = value
                    if name not in module.exports:
                        module.exports[name] = ("constant", value)
                        changed = True


def _absolute_module(module: FreestandingModule, stmt) -> str:
    if not stmt.level:
        return stmt.module
    package = module.name.split(".")
    if stmt.level > len(package) - 1:
        raise _error(stmt, "relative import goes above the top-level package")
    parts = package[:len(package) - stmt.level]
    if stmt.module:
        parts.append(stmt.module)
    return ".".join(parts)


def _sibling_imports(module: FreestandingModule):
    for stmt in module.tree.body:
        if isinstance(stmt, pa.ImportFrom):
            name = _absolute_module(module, stmt)
            if name not in _COMPILER_MODULES and name != "__future__":
                yield stmt, name


def _load(name: str, path: str) -> FreestandingModule:
    with open(path, encoding="utf-8") as stream:
        source = stream.read()
    if not source_declares_freestanding_module(source):
        raise PyPipelineError(path + ": module must declare __pcc_freestanding__ = True")
    try:
        parsed = parse_source(source, filename=path)
    except Exception as error:
        raise LiftError(str(error)) from error
    # Constants fold into their uses when the lifted module is finished, so
    # finishing waits until every import is bound.
    module = FreestandingModule(name, path, lift_module(parsed, path, name))
    _collect_exports(module)
    return module


def _bind_import(module: FreestandingModule, stmt, provider: FreestandingModule, defined, used) -> list:
    bound = []
    for name, alias in stmt.names:
        local = alias or name
        export = provider.exports.get(name)
        if name == "*":
            raise _error(stmt, "a freestanding import names each function or constant")
        if export is None:
            raise _error(stmt, provider.name + " defines no function or integer constant " + repr(name))
        if local in defined:
            raise _error(stmt, repr(local) + " is both imported and defined in " + module.name)
        defined.add(local)
        target = pa.Name(stmt.span, _DYN, local)
        if export[0] == "constant":
            value = _literal_expr(export[1], target)
        else:
            _kind, symbol, parameters, result, problem = export
            if problem:
                raise _error(stmt, provider.name + "." + name + " cannot be imported: " + problem)
            module.imported_symbols.add(symbol)
            markers = []
            for marker in parameters:
                used.add(marker)
                markers.append(pa.Name(stmt.span, _DYN, "__pcc_" + marker))
            used.add(result)
            value = _call(stmt.span, _EXTERN, (
                pa.StrLit(stmt.span, _STR, symbol),
                pa.TupleExpr(stmt.span, _DYN, tuple(markers)),
                pa.Name(stmt.span, _DYN, "__pcc_" + result),
            ))
        bound.append(pa.Assign(stmt.span, (target,), value))
    return bound


def _bind_module(module: FreestandingModule, modules) -> None:
    defined = set()
    for stmt in module.tree.body:
        if isinstance(stmt, pa.FuncDef):
            defined.add(stmt.name)
        elif isinstance(stmt, pa.Assign):
            for target in stmt.targets:
                if isinstance(target, pa.Name):
                    defined.add(target.ident)
    replacements = {}
    used = set()
    for stmt, name in _sibling_imports(module):
        replacements[id(stmt)] = _bind_import(module, stmt, modules[name], defined, used)
    body = []
    for stmt in module.tree.body:
        if id(stmt) in replacements:
            if used:
                # The declarations below use private names, so a module need
                # not import the extern markers itself.
                names = [("extern", _EXTERN)]
                for marker in _MARKERS:
                    if marker in used:
                        names.append((marker, "__pcc_" + marker))
                body.append(pa.ImportFrom(stmt.span, "pcc.extern", tuple(names), 0))
                used = set()
            body.extend(replacements[id(stmt)])
            continue
        if isinstance(stmt, pa.FuncDef) and not verified_c_abi_export_symbol(module.tree, stmt):
            symbol = module.exports[stmt.name][1]
            export = _call(stmt.span, "c_abi_export", (pa.StrLit(stmt.span, _STR, symbol),))
            stmt = _py_ast_node_replace(stmt, {"decorators": (export,) + tuple(stmt.decorators)})
        body.append(stmt)
    module.tree = finish_lifted_module(_py_ast_node_replace(module.tree, {"body": tuple(body)}))


def load_freestanding_closure(entry_path: str) -> list:
    """Load ENTRY_PATH and every freestanding module it reaches, entry first."""
    entry_name = module_name_from_src(entry_path)
    root = module_root_from_src(entry_path, entry_name)
    entry = _load(entry_name, entry_path)
    modules = {entry_name: entry}
    order = [entry]
    index = 0
    while index < len(order):
        module = order[index]
        index += 1
        for stmt, name in _sibling_imports(module):
            if name in modules:
                continue
            path = resolve_module_src(root, name)
            if path is None:
                raise _error(stmt, "freestanding module not found: " + name)
            modules[name] = _load(name, str(path))
            order.append(modules[name])
    suffixes = {}
    for module in order:
        suffix = module_symbol_suffix(module.name)
        if suffix in suffixes:
            raise PyPipelineError(
                "modules " + suffixes[suffix] + " and " + module.name + " share one symbol prefix; rename one"
            )
        suffixes[suffix] = module.name
    _resolve_constants(order, modules)
    for module in order:
        _bind_module(module, modules)
    return order
