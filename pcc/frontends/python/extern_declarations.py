"""Parse the same compile-time C declarations for export discovery and lowering."""

from __future__ import annotations

from pcc.frontends.python.py_ast import Assign, BoolLit, Call, Name, StrLit, TupleExpr


def register_extern_assignment(stmt: Assign, bindings: dict, declarations: dict) -> bool:
    """Record marker aliases or C signatures that require no runtime storage."""
    if not bindings:
        return False
    value = stmt.value
    # Marker aliases such as LLVMContextRef = c_ptr retain the original ABI.
    if (
        isinstance(value, Name)
        and value.ident in bindings
        and len(stmt.targets) == 1
        and isinstance(stmt.targets[0], Name)
    ):
        bindings[stmt.targets[0].ident] = bindings[value.ident]
        return True
    if not isinstance(value, Call) or not isinstance(value.func, Name):
        return False
    if bindings.get(value.func.ident) != "extern":
        return False
    if not value.args:
        return False
    symbol_expr = value.args[0]
    if not isinstance(symbol_expr, StrLit):
        return False
    symbol = symbol_expr.value
    # Parse argtypes tuple and restype from kwargs or positional.
    argtype_exprs: tuple = ()
    restype_name: str = "c_void"
    variadic = False
    for k, kv in value.kwargs:
        if k == "argtypes" and isinstance(kv, TupleExpr):
            argtype_exprs = kv.elems
        elif k == "restype" and isinstance(kv, Name):
            restype_name = kv.ident
        elif k == "variadic" and isinstance(kv, BoolLit):
            variadic = kv.value
    if not argtype_exprs and len(value.args) >= 2:
        a = value.args[1]
        if isinstance(a, TupleExpr):
            argtype_exprs = a.elems
    if restype_name == "c_void" and len(value.args) >= 3:
        rt = value.args[2]
        if isinstance(rt, Name):
            restype_name = rt.ident
    argtype_names: list[str] = []
    for ae in argtype_exprs:
        if not isinstance(ae, Name):
            return False
        argtype_names.append(bindings.get(ae.ident, ae.ident))
    for target in stmt.targets:
        if not isinstance(target, Name):
            continue
        declarations[target.ident] = (
            symbol,
            argtype_names,
            bindings.get(restype_name, restype_name),
            variadic,
        )
    return True
