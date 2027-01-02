"""Omitted defaults that no call can evaluate again, in a word of the image.

Python evaluates a default once, where its ``def`` statement runs, and binds
that one object at each call that omits it. None, a bool, a small int and a
string literal are one object wherever they are made, so a direct call makes
them again (``str_default_cells`` for the strings of other modules). For
``def f(x, limit=LIMIT, rest=())`` the ``def`` statement also keeps the object
in a cell of the module, and a direct call in any module of the program reads
it there. Without a cell such a call needs the function object, which binds
the arguments by its signature.

The factory of a dataclass field has a cell too, and a direct call asks it for
the value.

A cell owns its object and nothing takes it away: where a module runs again,
a call under way can still hold what the first run put there. So a call may
take the object for an argument without a lookup or a lock. A module has one
cell for each such default of a function whose statement runs once: one that
stands directly in the module, or directly in such a class. A function whose
name the module also binds or deletes elsewhere has no cells, as its defaults
can go with it. Where another module takes a function away, the objects stay
until the program ends.
"""
from __future__ import annotations

from pcc.ir.compat import ir
from pcc.frontends.python.py_ast import Call, DynType, Name, StrLit, StrType
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.symbol_names import identifier_symbol, module_symbol_suffix

DEFAULT_CELL_SENTINEL = "__pcc_default_cell__"
FACTORY_CELL_SENTINEL = "__pcc_default_factory_cell__"
_PTR = ir.IntType(8).as_pointer()


def _kind(node) -> str:
    return type(node).__name__


def _settled(statements, kind: str, module_scope: bool) -> dict:
    """The definitions that stand directly in a scope and whose name nothing
    else of the scope binds or deletes."""
    from pcc.frontends.python.pipeline_exports import scope_binding_counts

    counts = scope_binding_counts(statements, module_scope=module_scope)
    return {statement.name: statement for statement in statements
            if _kind(statement) == kind and counts[statement.name] == 1}


def _stored_attributes(body) -> set:
    """The attributes that a statement of a module assigns or deletes, also
    in its functions and classes."""
    names = set()
    pending = [body]
    while pending:
        for statement in pending.pop():
            kind = _kind(statement)
            if kind in ("Assign", "Delete"):
                targets = list(statement.targets)
                while targets:
                    target = targets.pop()
                    if _kind(target) == "Attr":
                        names.add(target.name)
                    elif _kind(target) in ("TupleExpr", "ListExpr"):
                        targets.extend(target.elems)
                continue
            for field in ("body", "else_body", "finally_body", "handlers"):
                nested = getattr(statement, field, None)
                if nested:
                    pending.append(nested)
    return names


def _bound_in_class(body) -> set:
    """The names that the statements of a class body assign or define."""
    names = set()
    for statement in body:
        kind = _kind(statement)
        if kind in ("FuncDef", "ClassDef"):
            names.add(statement.name)
        elif kind == "Assign":
            for target in statement.targets:
                if _kind(target) == "Name":
                    names.add(target.ident)
    return names


def functions_with_cells(body) -> dict:
    """``(class name or "", function name)`` of each function of a module whose
    ``def`` statement runs once in a run of the module, with the names that
    its defaults may not be: those of its class can stand for a literal."""
    found: dict = {("", name): frozenset() for name in _settled(body, "FuncDef", True)}
    stored = _stored_attributes(body)
    for name, statement in _settled(body, "ClassDef", True).items():
        # @dataclass makes an __init__ that gives each field the value that
        # the class statement bound to its name.
        found[(name, "__init__")] = frozenset()
        bound = frozenset(_bound_in_class(statement.body))
        for method in _settled(statement.body, "FuncDef", False):
            if method not in stored:
                found[(name, method)] = bound
    return found


def _is_made_once(default) -> bool:
    """Whether a call that omits the argument cannot make this default again."""
    kind = _kind(default)
    if default is None or kind in ("NoneLit", "BoolLit", "IntLit", "StrLit"):
        return False
    if kind == "UnaryOp":
        return _kind(default.operand) not in ("IntLit", "BoolLit")
    return default_cell_of(default) is None


def is_factory(default) -> bool:
    """Whether a default is what the factory of a dataclass field makes."""
    return (_kind(default) == "Call" and _kind(default.func) == "Name"
            and default.func.ident == "__pcc_dataclass_factory_default__"
            and default.span.file == "<pcc-dataclass-factory>")


def default_cell_symbol(functions, owning_module, class_name, function_name, parameter, default):
    """The cell of a parameter's default, or None. ``functions`` is what
    functions_with_cells says of the module, so that the module that defines
    a cell and those that read it agree."""
    bound = functions.get((class_name, function_name))
    if (bound is None or not owning_module or not _is_made_once(default)
            or _kind(default) == "Name" and default.ident in bound):
        return None
    parts = [module_symbol_suffix(str(owning_module))]
    for name in (class_name, function_name, parameter):
        parts.append(identifier_symbol(name))
    return "pcc_default_" + ".".join(parts)


def default_cell_expr(symbol: str, span, factory: bool = False):
    """The object of a cell, or what the factory in it makes, as an
    expression of a call."""
    dynamic = DynType(name="dyn")
    sentinel = FACTORY_CELL_SENTINEL if factory else DEFAULT_CELL_SENTINEL
    return Call(
        span=span, ty=dynamic, func=Name(span, dynamic, sentinel),
        args=(StrLit(span, StrType(name="str"), symbol),), kwargs=(),
    )


def default_cell_of(expr):
    """The symbol of the cell that ``expr`` reads, or None."""
    if (_kind(expr) != "Call" or len(expr.args) != 1 or _kind(expr.func) != "Name"
            or expr.func.ident not in (DEFAULT_CELL_SENTINEL, FACTORY_CELL_SENTINEL)):
        return None
    return expr.args[0].value


def reads_factory_cell(expr) -> bool:
    return default_cell_of(expr) is not None and expr.func.ident == FACTORY_CELL_SENTINEL


def has_machine_form(annotation) -> bool:
    """Whether a parameter takes something else than an object or a float."""
    kind = _kind(annotation)
    return (kind in ("RawPointerType", "ValueArrayType", "ValueClassType")
            or kind == "IntType" and annotation.name != "int"
            or kind == "ClassType" and annotation.valueclass)


def declare_default_cells(host, class_name: str, fd) -> None:
    """Give the defaults of a function of this module their cells."""
    if host._freestanding_module or host._runtime_port_module:
        return
    for argument in fd.args:
        if argument.kind in ("*args", "**kwargs") or not argument.has_default:
            continue
        symbol = default_cell_symbol(
            host._functions_with_cells, host.ast_module.name, class_name, fd.name, argument.name, argument.default)
        if symbol is None:
            continue
        for known, default in host._default_cells.values():
            if known == symbol and default is not argument.default:
                raise AssertionError("two defaults have the cell " + symbol)
        # The expression stays alive with its entry, and its id with it.
        host._default_cells[id(argument.default)] = (symbol, argument.default)


def omitted_default(host, formal):
    """What a direct call passes for ``formal`` where it gives no argument: its
    default, or the read of the cell that has it."""
    default = formal.default
    entry = host._default_cells.get(id(default))
    if entry is None or has_machine_form(formal.annotation) or host._is_valueclass_payload_type(formal.annotation):
        return default
    return default_cell_expr(entry[0], default.span, is_factory(default))


def _cell(host, symbol: str):
    cell = host.module.globals.get(symbol)
    if cell is None:
        cell = ir.GlobalVariable(host.module, _PTR, name=symbol)
        cell.linkage = "external"
    return cell


def emit_default_cell_load(host, expr):
    """A new reference to the object of a cell, or to what its factory makes."""
    symbol = default_cell_of(expr)
    host._read_default_cells.add(symbol)
    value = host.builder.load(_cell(host, symbol), name=host._fresh("default.cell"))
    if reads_factory_cell(expr):
        value = host.builder.call(
            host.runtime["py_func_factory_product"], [value], name=host._fresh("default.cell.made"))
        host._emit_post_call_err_check(expr.span)
    else:
        value = host._gc_retain(value, name=host._fresh("default.cell.retain"))
    host._note_owned_object_value(value)
    return value


def emit_default_cell_store(host, default, value) -> None:
    """Keep the object that a ``def`` statement just made for ``default``."""
    entry = host._default_cells.get(id(default))
    if entry is None:
        return
    host._filled_default_cells.add(entry[0])
    retained = host._gc_retain(host._as_gc_ptr(value), name=host._fresh("default.cell.keep"))
    host.builder.store(retained, _cell(host, entry[0]))


def define_default_cells(host) -> None:
    """Define the module's cells. One that nothing filled yet has None: no
    name leads to its function then."""
    own = set()
    for symbol, _default in host._default_cells.values():
        own.add(symbol)
    for symbol in host._read_default_cells:
        if symbol in own and symbol not in host._filled_default_cells and host._module_body_ends:
            raise AssertionError("no def statement fills the default cell " + symbol)
    for symbol in own:
        cell = _cell(host, symbol)
        cell.linkage = ""
        cell.initializer = declare_runtime_global(host.module, "py_none_storage").bitcast(_PTR)
