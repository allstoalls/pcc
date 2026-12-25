"""The facts of a definition that its code object shows, as static data.

The frame records of a function and every function, generator and coroutine
object made from one definition point at that definition's constant. Its words
are py_code_object's ``CODE_*``; the runtime fills the last ones.
"""

from __future__ import annotations

from pcc.ir.compat import ir

from pcc.frontends.python.async_generators import ASYNC_GENERATOR_BODY
from pcc.frontends.python.codegen.debug_info_lowering import debug_source_path
from pcc.frontends.python.codegen.hoist_boxing import (
    CELL_READ, COMPREHENSION_CELL_PREFIX, function_cells, function_local_bindings, local_method_capture_key,
    names_read_in_lambdas,
)
from pcc.frontends.python.assignment_expressions import written_name
from pcc.frontends.python.private_names import source_name
from pcc.frontends.python.py_ast import Assign, Call, ExprStmt, ImportFrom, Name, StrLit
from pcc.frontends.python.symbol_names import identifier_symbol

_I64 = ir.IntType(64)
_CSTR = ir.IntType(8).as_pointer()
_PREFIX = ".pcc.code."
# Words of the runtime: the code object and what FunctionType(code, ...) needs
# of a function.
_RUNTIME_WORDS = 4

_CO_OPTIMIZED = 0x1
_CO_NEWLOCALS = 0x2
_CO_NESTED = 0x10
_CO_FUTURE_ANNOTATIONS = 0x1000000
_CO_HAS_DOCSTRING = 0x4000000
_CO_METHOD = 0x8000000
_KIND_FLAGS = {"*args": 0x4, "**kwargs": 0x8}
_LOCALS = "<locals>"


def function_captures(host, fd, class_name: str = "") -> tuple:
    """``(name, held in a cell)`` of each variable that ``fd``, a method of the
    local class ``class_name`` if that is given, captures, in the order of its
    captures tuple."""
    key = ("", fd.name, 0, 0)
    names = host._hoisted_capture_params.get(fd.name, ())
    if class_name:
        key = local_method_capture_key(class_name, fd)
        entry = host._hoisted_method_capture_params.get(key)
        names = entry[0] if entry is not None else ()
    cells = host._hoisted_capture_cells.get(key, ())
    out = []
    for name in names:
        out.append((name, name in cells))
    return tuple(out)


def lambda_captures(body, names) -> tuple:
    """function_captures of a lambda: its body reads a cell as one."""
    cells: dict = {}
    pending = [body]
    while pending:
        node = pending.pop()
        if isinstance(node, (tuple, list)):
            pending.extend(node)
            continue
        fields = getattr(node, "__dataclass_fields__", None)
        if fields is None:
            continue
        if (isinstance(node, Call) and isinstance(node.func, Name) and node.func.ident == CELL_READ
                and isinstance(node.args[0], Name) and isinstance(node.args[1], StrLit)):
            cells[node.args[0].ident] = node.args[1].value
        for field in fields:
            if field not in ("span", "ty"):
                pending.append(getattr(node, field))
    out = []
    for name in names:
        out.append((cells.get(name, name), name in cells))
    return tuple(out)


def main_module_runs_by_name(host) -> bool:
    """Whether the module is the program's and code of the program can run it
    under another ``__name__``, as ``runpy.run_path`` does."""
    return not host._skip_program_main and "runpy" in getattr(host, "_sibling_module_inits", ())


def public_module_name(host, line: int = 0) -> str:
    """The ``__name__`` of the module where ``line`` runs: what a definition
    there has as ``__module__``. A module may give itself another name first
    (``__name__ = "datetime"`` in _pydatetime.py)."""
    name = "__main__"
    if host._skip_program_main and host.ast_module.name:
        name = host.ast_module.name
    for statement in host.ast_module.body:
        if (isinstance(statement, Assign) and len(statement.targets) == 1
                and isinstance(statement.targets[0], Name) and statement.targets[0].ident == "__name__"
                and isinstance(statement.value, StrLit)
                and statement.span is not None and int(statement.span.line) < line):
            name = statement.value.value
    return name


def _future_annotations(module) -> bool:
    for statement in module.body:
        if isinstance(statement, ImportFrom):
            if statement.module != "__future__":
                return False
            for name, _alias in statement.names:
                if name == "annotations":
                    return True
        elif not isinstance(statement, ExprStmt):
            return False
    return False


def runs_a_generator(fd) -> bool:
    """Whether the descriptor of ``fd`` has a flag of a generator, a coroutine
    or an async generator, whose body shows the descriptor of its function."""
    from pcc.frontends.python.codegen.generator_lowering import function_kind_flags

    return ASYNC_GENERATOR_BODY in fd.name or function_kind_flags(fd) != 0


def _function_flags(host, fd, qualname: str) -> int:
    from pcc.frontends.python.codegen.generator_lowering import function_kind_flags

    kind = function_kind_flags(fd)
    flags = _CO_OPTIMIZED | _CO_NEWLOCALS
    if kind == 0x600000:
        flags |= 0x200
    elif kind == 0x200000:
        flags |= 0x80
    elif kind == 0x400000:
        flags |= 0x20
    if _LOCALS in qualname:
        flags |= _CO_NESTED
    if "." in qualname and not qualname.rsplit(".", 1)[0].endswith(_LOCALS):
        flags |= _CO_METHOD
    if _has_docstring(fd):
        flags |= _CO_HAS_DOCSTRING
    if _future_annotations(host.ast_module):
        flags |= _CO_FUTURE_ANNOTATIONS
    return flags


def _has_docstring(fd) -> bool:
    return bool(fd.body) and isinstance(fd.body[0], ExprStmt) and isinstance(fd.body[0].expr, StrLit)


def _static_doc(host, fd):
    doc = host._static_literal_object_constant(fd.body[0].expr) if _has_docstring(fd) else None
    return doc if doc is not None else ir.Constant(_CSTR, None)


def _first_line(fd) -> int:
    line = int(fd.span.line) if fd.span is not None else 0
    for decorator in fd.decorators:
        span = getattr(decorator, "span", None)
        if span is not None and int(span.line) < line:
            line = int(span.line)
    return line


def _variable_names(host, fd, parameters, hidden) -> str:
    """The words of co_varnames, and those of co_cellvars after a newline.
    A comprehension's variables are not among them."""
    cells = function_cells(host, fd) + names_read_in_lambdas(fd)
    names = list(parameters)
    in_cells = []
    for name in function_local_bindings(fd):
        shown = written_name(name)
        if name in hidden or shown.startswith("__pcc_") or not shown.isidentifier():
            continue
        if name in cells:
            in_cells.append(shown)
        elif shown not in names:
            names.append(shown)
    if in_cells:
        return " ".join(names) + "\n" + " ".join(in_cells)
    return " ".join(names)


def code_descriptor(host, fd, qualname: str = "", captured=()) -> ir.GlobalVariable:
    """The constant of the definition ``fd``, or of the module's body for None."""
    line = col = 0
    if fd is not None and fd.span is not None:
        line = int(fd.span.line)
        col = int(fd.span.col)
    symbol = _PREFIX + "module"
    if fd is not None:
        spelled = qualname.replace("<", "").replace(">", "")
        symbol = _PREFIX + str(line) + "." + str(col) + "." + identifier_symbol(spelled)
    # The body of an async generator runs as a function of its own that shows
    # the generator function's code.
    is_body = fd is not None and ASYNC_GENERATOR_BODY in fd.name
    existing = host.module.globals.get(symbol)
    if isinstance(existing, ir.GlobalVariable) and (is_body or symbol not in host._async_body_descriptors):
        return existing

    def text(value: str, use: str):
        return ir.Constant(_CSTR, host._pooled_cstr_global(value, ".pcc.code." + use))

    def word(value: int):
        return ir.Constant(_I64, value).inttoptr(_CSTR)

    module_name = host.ast_module.name or "__main__"
    # Functions record the module's __name__ as __module__.
    public_name = public_module_name(host, line)
    null = ir.Constant(_CSTR, None)
    if fd is None:
        words = [
            text(module_name, "module"), text("<module>", "name"), text("<module>", "qualname"),
            text(debug_source_path(host.ast_module) or "<unknown>", "file"), word(1), word(1),
            text(public_name, "module"), word(0), word(0), null, null, null,
        ]
    else:
        hidden = [name for name, _cell in captured]
        positional: list = []
        keyword: list = []
        rest: list = []
        only_positional = 0
        flags = _function_flags(host, fd, qualname)
        for argument in fd.args:
            if argument.name == "" or argument.name in hidden:
                continue
            flags |= _KIND_FLAGS.get(argument.kind, 0)
            if argument.kind in _KIND_FLAGS:
                rest.append(argument.name)
            elif argument.kind == "kw_only":
                keyword.append(argument.name)
            else:
                # CPython names the iterator that a generator expression gets.
                positional.append(".0" if argument.name.startswith("__pcc_genexpr") else argument.name)
                if argument.kind == "pos_only":
                    only_positional += 1
        counts = len(positional) | (only_positional << 16) | (len(keyword) << 32)
        filename = fd.span.file if fd.span is not None else ""
        words = [
            text(module_name, "module"), text(qualname.rsplit(".", 1)[-1], "name"), text(qualname, "qualname"),
            text(filename or "<unknown>", "file"), word(_first_line(fd)), word(0),
            text(public_name, "module"), word(flags), word(counts),
            text(_variable_names(host, fd, positional + keyword + rest, hidden), "varnames"),
            null if is_body else _captured_words(host, symbol, captured, word, text),
            _static_doc(host, fd),
        ]
    index = 0
    while index < _RUNTIME_WORDS:
        words.append(null)
        index += 1
    struct_type = ir.ArrayType(_CSTR, len(words))
    if isinstance(existing, ir.GlobalVariable):
        descriptor = existing
        host._async_body_descriptors.pop(symbol)
    else:
        descriptor = ir.GlobalVariable(host.module, struct_type, name=symbol)
        descriptor.linkage = "internal"
        if is_body:
            host._async_body_descriptors[symbol] = True
    descriptor.initializer = ir.Constant(struct_type, words)
    return descriptor


def _captured_words(host, symbol: str, captured, word, text):
    """``{count + number of captures << 32, (name, index in the captures
    tuple * 2 + in a cell)...}`` in the order of co_freevars, which sorts the
    names; or NULL."""
    entries = []
    index = 0
    for name, cell in captured:
        if not name.startswith(COMPREHENSION_CELL_PREFIX) and name.isidentifier():
            entries.append((name, index * 2 + (1 if cell else 0)))
        index += 1
    if not entries:
        return ir.Constant(_CSTR, None)
    entries.sort()
    words = [word(len(entries) | (len(captured) << 32))]
    for name, place in entries:
        words.append(text(name, "name"))
        words.append(word(place))
    struct_type = ir.ArrayType(_CSTR, len(words))
    table = ir.GlobalVariable(host.module, struct_type, name=symbol + ".captured")
    table.linkage = "internal"
    table.global_constant = True
    table.initializer = ir.Constant(struct_type, words)
    return table.bitcast(_CSTR)


def code_descriptor_pointer(host, fd, qualname: str, captured=()):
    return code_descriptor(host, fd, qualname, captured).bitcast(_CSTR)
