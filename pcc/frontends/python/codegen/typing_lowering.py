"""Typing and protocol helper lowering for L1CodeGen."""

from __future__ import annotations


class TypingProtocolMixin:
    def _emit_typing_runtime_value(self, qualified, expr):
        """typing.Generic, typing.Protocol or typing.TypeVar as a value: the
        owned _typing module's object (py_typing_attr), a new reference.
        typing is resolved at compile time and its provider never runs."""
        return self._emit_owned_namespace_runtime_value(
            "py_typing_attr", (self._attr_name_ptr(qualified[len("typing."):]),), expr,
        )
