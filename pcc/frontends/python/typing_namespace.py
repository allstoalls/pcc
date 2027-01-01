"""The imports of ``typing`` in a module's own namespace.

typing_values.py gives compiled code the objects that it evaluates. The names
of the import stay unbound at run time, as nothing in the module can see that.
What looks into the module from outside can: a reader of postponed annotations
evaluates ``typing.List[int]`` in the namespace of the module that wrote it,
and a star import copies the names. So in a program with such readers
(program_annotations) a module of the application calls
pcc/stdlib/_pcc_typing_names.py after each import of typing. The call writes to
the namespace only, and the compiler keeps what it knows about the names.
"""

from __future__ import annotations

from pcc.frontends.python.codegen.module_block_definitions import map_statement_blocks
from pcc.frontends.python.pipeline_ast_wire import _py_ast_node_replace
from pcc.frontends.python.py_ast import Call, DynType, ExprStmt, Import, ImportFrom, Module, Name, StrLit, StrType

_DYN = DynType(name="dyn")
_BIND = "_pcc_bind_typing_names"


def _typing_names(statement) -> list:
    """What ``statement`` imports of typing, in the notation of _pcc_typing_names.bind."""
    names = []
    if isinstance(statement, ImportFrom) and statement.module == "typing" and not statement.level:
        for imported, alias in statement.names:
            names.append(imported if alias is None or alias == imported else alias + "=" + imported)
    elif isinstance(statement, Import):
        for binding in statement.names:
            if binding[0] == "typing":
                names.append((binding[1] or "typing") + "=")
    return names


def _bind_in_block(block):
    """``block`` with a call after each of its imports of typing."""
    result = []
    for statement in block:
        rewritten = map_statement_blocks(statement, _bind_in_block)
        result.append(rewritten)
        names = _typing_names(statement)
        if names:
            span = statement.span
            result.append(ExprStmt(span, Call(span, _DYN, Name(span, _DYN, _BIND), (
                Name(span, _DYN, "__name__"), StrLit(span, StrType(name="str"), " ".join(names))), ())))
    if len(result) == len(block) and all(new is old for new, old in zip(result, block)):
        return block
    return tuple(result)


def bind_typing_names(module: Module) -> Module:
    """``module`` with the names that it imports from typing in its namespace."""
    body = _bind_in_block(module.body)
    if body is module.body:
        return module
    at = 0
    while at < len(body) and isinstance(body[at], ImportFrom) and body[at].module == "__future__":
        at += 1
    bind = ImportFrom(body[0].span, "_pcc_typing_names", (("bind", _BIND),))
    return _py_ast_node_replace(module, {"body": body[:at] + (bind,) + body[at:]})
