"""Tuple and zip builtin lowering helpers for L1CodeGen."""

from __future__ import annotations

from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import Attr, Call, ClassType, DynType, ListExpr, ListType, TupleExpr, TupleType
from pcc.frontends.python.codegen.bootstrap_trace import bootstrap_trace_enabled
from pcc.frontends.python.codegen import marshal

_I64 = ir.IntType(64)


def _expr_kind(expr: object) -> str:
    return type(expr).__name__


def _expr_elems(expr: object):
    try:
        return expr.elems
    except AttributeError:
        return None


def _is_literal_tuple_or_list(expr: object) -> bool:
    if isinstance(expr, (ListExpr, TupleExpr)):
        return True
    kind = _expr_kind(expr)
    if kind not in ("ListExpr", "TupleExpr"):
        return False
    return _expr_elems(expr) is not None


def _dict_key_type(ty: object):
    try:
        return ty.key
    except AttributeError:
        return DynType(name="dyn")


class TupleZipLoweringMixin:
    def _maybe_emit_tuple_method(self, expr: Call) -> Optional[ir.Value]:
        """``t.count(x)`` / ``t.index(x[, start[, stop]])`` for a tuple, via the
        runtime py_tuple_count / py_tuple_index[_range] helpers (all return
        i64). index() raises ValueError when absent (or absent within the
        [start, stop) window). Other methods fall back."""
        attr = expr.func
        if not isinstance(attr, Attr):
            return None
        if expr.kwargs or self._has_unpacked_operands(expr.args, expr.kwargs):
            return None
        name = attr.name
        if name not in ("count", "index"):
            return None
        n_args = len(expr.args)
        if name == "count":
            if n_args != 1:
                return None
            recv = self._emit_as_object(attr.obj)
            item = self._emit_as_object(expr.args[0])
            return self.builder.call(
                self.runtime["py_tuple_count"],
                [recv, item],
                name=self._fresh("tuple.count"),
            )
        # name == "index": accept the 1-arg form and the 2/3-arg
        # index(x, start[, stop]) form.
        if n_args not in (1, 2, 3):
            return None
        recv = self._emit_as_object(attr.obj)
        item = self._emit_as_object(expr.args[0])
        if n_args == 1:
            res = self.builder.call(
                self.runtime["py_tuple_index"],
                [recv, item],
                name=self._fresh("tuple.index"),
            )
            self._emit_post_call_err_check(getattr(expr, "span", None))
            return res
        # 2/3-arg range form. start is required here; stop is a NULL
        # PyObject* when omitted, which the runtime treats as "to the end".
        null_obj = ir.Constant(ir.IntType(8).as_pointer(), None)
        start = self._emit_as_object(expr.args[1])
        stop = self._emit_as_object(expr.args[2]) if n_args == 3 else null_obj
        res = self.builder.call(
            self.runtime["py_tuple_index_range"],
            [recv, item, start, stop],
            name=self._fresh("tuple.index.range"),
        )
        self._emit_post_call_err_check(getattr(expr, "span", None))
        return res

    def _maybe_emit_tuple_builtin(
        self,
        expr: Call,
    ) -> Optional[ir.Value]:
        """Use the shared rooted sequence transaction, preserving identity."""
        return self._maybe_emit_list_builtin(expr, tuple_result=True)
