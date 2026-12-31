"""CPython result-space analysis helpers for Layer-1 calls."""

from __future__ import annotations

from pcc.frontends.python.py_ast import Attr, BinOp, Call, Expr, Name, Subscript
from pcc.frontends.python.codegen.cpy_import_state import live_import_name_slot
from pcc.frontends.python.codegen.namespace_class_lowering import active_namespace_root
from pcc.frontends.python.codegen.local_bound_lowering import (
    module_locals_are_globals,
    snapshot_local_bindings,
)

# hasattr gives a machine bool, setattr and delattr the native None, whatever
# their operands are.
_CPY_BUILTIN_FALLBACK = frozenset(
    {
        "getattr",
        "vars",
        "locals",
        "eval",
        "exec",
        "compile",
        "open",
        "input",
    }
)


class CpyReturnAnalysisMixin:
    def _expr_looks_cpython(self, expr: Expr) -> bool:
        """Best-effort predicate for expressions that already produce a
        CPython PyObject* at runtime."""
        if isinstance(expr, Name):
            # A live managed import is loaded from the executing native
            # module dictionary. A different import of the same package root
            # can leave historical CPython alias metadata behind, but that
            # metadata does not describe this binding or its call results.
            # Match name/call lowering; a distinct lexical local still uses
            # its own representation through live_import_name_slot's check.
            if live_import_name_slot(self, expr.ident) is not None:
                return False
            if expr.ident in self.env and self._cpy_env_flags.get(expr.ident, False):
                # A lexical local holds its own value; a module alias of the
                # same name does not describe it.
                return True
            if expr.ident in self._native_module_aliases:
                return False
            if getattr(self, "_cpy_module_flags", {}).get(expr.ident, False):
                return True
            if self._cpy_env_flags.get(expr.ident, False):
                return True
            return False
        if isinstance(expr, Attr):
            if self._native_module_expr_export_info(expr.obj, expr.name) is not None:
                return False
            return self._expr_looks_cpython(expr.obj)
        if isinstance(expr, BinOp):
            # A binary op with a CPython operand produces a CPython object
            # (py_cpy_binop dispatches over libpython PyNumber_*), so the
            # result is itself cpy. Lets ``(a + b).sum()`` route the chained
            # method through libpython. Inert in no-libpython (no cpy modules
            # => operands never look cpy => returns False).
            return self._expr_looks_cpython(expr.lhs) or self._expr_looks_cpython(
                expr.rhs
            )
        if isinstance(expr, Subscript):
            return self._expr_looks_cpython(expr.obj)
        if isinstance(expr, Call):
            if isinstance(expr.func, Name):
                if expr.func.ident in ("locals", "vars") and not expr.args and not expr.kwargs:
                    if not expr.builtin_callee and self._iterator_builtin_is_shadowed(expr.func.ident):
                        return self._expr_looks_cpython(expr.func)
                    return (active_namespace_root(self) is None and not module_locals_are_globals(self)
                            and snapshot_local_bindings(self) is None)
                if (expr.func.ident == "dir" and expr.args
                        and not self._iterator_builtin_is_shadowed("dir")):
                    # Native reflection owns the list and each yielded name.
                    # Only an explicitly foreign operand keeps the CPython ABI.
                    return self._expr_looks_cpython(expr.args[0])
                if (expr.func.ident == "vars" and len(expr.args) == 1 and not expr.kwargs
                        and not self._iterator_builtin_is_shadowed("vars")):
                    # call_expression_lowering lowers vars(obj) to py_obj_vars,
                    # a native dict (obj.__dict__ for an instance).
                    return self._expr_looks_cpython(expr.args[0])
                if self._native_open_name_call(expr):
                    # native_files lowers it to a native file object.
                    return False
                if expr.func.ident == "getattr" and expr.args:
                    return self._expr_looks_cpython(expr.args[0])
                if expr.func.ident == "type" and len(expr.args) == 1:
                    # ``type(cpy)`` resolves to the real CPython type object
                    # (lowered as ``py_cpy_getattr(x, "__class__")``), so its
                    # attribute loads — ``type(a).__name__`` etc. — must route
                    # through libpython as well. Inert in no-libpython, where
                    # the argument never looks cpy.
                    return self._expr_looks_cpython(expr.args[0])
                if expr.func.ident in _CPY_BUILTIN_FALLBACK:
                    # A call that the builtin's Python wrapper takes gives a
                    # native object.
                    return self._builtin_function_wrapper(expr.func.ident) is None
                return self._expr_looks_cpython(expr.func)
            if isinstance(expr.func, Attr):
                if (
                    self._native_module_expr_export_info(
                        expr.func.obj,
                        expr.func.name,
                    )
                    is not None
                ):
                    return False
                if (isinstance(expr.func.obj, Name)
                        and self._native_builtin_module_for_name(expr.func.obj.ident) == "builtins"
                        and self._builtin_function_wrapper(expr.func.name) is not None):
                    return False
                return self._expr_looks_cpython(expr.func.obj)
            return False
        return False
