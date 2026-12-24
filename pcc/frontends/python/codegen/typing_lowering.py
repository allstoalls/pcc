"""Typing and protocol helper lowering for L1CodeGen."""

from __future__ import annotations

from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import Expr

_I1 = ir.IntType(1)


class TypingProtocolMixin:
    def _emit_typing_runtime_value(self, qualified, expr):
        """typing.Generic, typing.Protocol or typing.TypeVar as a value: the
        owned _typing module's object (py_typing_attr), a new reference.
        typing is resolved at compile time and its provider never runs."""
        return self._emit_owned_namespace_runtime_value(
            "py_typing_attr", (self._attr_name_ptr(qualified[len("typing."):]),), expr,
        )

    def _maybe_emit_protocol_isinstance(
        self,
        obj_expr: Expr,
        cls_ident: str,
    ) -> Optional[ir.Value]:
        cls_info = self.class_lowering.classes.get(cls_ident)
        if cls_info is None:
            return None
        required = tuple(getattr(cls_info, "protocol_members", ()))
        if not required:
            return None
        obj_hint = self._class_hint_for_expr(obj_expr)
        if obj_hint is None:
            return None
        obj_info = self.class_lowering.classes.get(obj_hint)
        if obj_info is None:
            return None
        available = set(obj_info.field_names)
        available.update(obj_info.class_attrs.keys())
        ok = all(name in available for name in required)
        return ir.Constant(_I1, 1 if ok else 0)
