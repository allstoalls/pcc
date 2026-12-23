"""Native ``textwrap`` module lowering helpers."""

from __future__ import annotations

from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import (
    Expr,
    IntType,
    StrLit,
)

_I64 = ir.IntType(64)
_CSTR = ir.IntType(8).as_pointer()


class NativeTextModulesLoweringMixin:
    def _textwrap_literal_split_lines(self, text: str):
        lines = []
        start = 0
        i = 0
        n = len(text)
        while i < n:
            if text[i] == "\n":
                lines.append(text[start : i + 1])
                start = i + 1
            i += 1
        if start < n:
            lines.append(text[start:n])
        return lines

    def _textwrap_literal_line_body_and_end(self, line: str):
        n = len(line)
        if n >= 2 and line[n - 2 : n] == "\r\n":
            return line[: n - 2], "\r\n"
        if n >= 1 and (line[n - 1] == "\n" or line[n - 1] == "\r"):
            return line[: n - 1], line[n - 1 : n]
        return line, ""

    def _textwrap_literal_is_blank(self, text: str) -> bool:
        for ch in text:
            if ch != " " and ch != "\t":
                return False
        return True

    def _textwrap_literal_indent(self, text: str) -> str:
        i = 0
        n = len(text)
        while i < n and (text[i] == " " or text[i] == "\t"):
            i += 1
        return text[:i]

    def _textwrap_literal_common_prefix(self, a: str, b: str) -> str:
        n = len(a)
        if len(b) < n:
            n = len(b)
        i = 0
        while i < n and a[i] == b[i]:
            i += 1
        return a[:i]

    def _textwrap_dedent_literal_value(self, text: str) -> str:
        parts = []
        margin = None
        for line in self._textwrap_literal_split_lines(text):
            body, end = self._textwrap_literal_line_body_and_end(line)
            if self._textwrap_literal_is_blank(body):
                body = ""
            else:
                indent = self._textwrap_literal_indent(body)
                if margin is None:
                    margin = indent
                else:
                    margin = self._textwrap_literal_common_prefix(margin, indent)
            parts.append((body, end))
        if not margin:
            unchanged = []
            for item in parts:
                unchanged.append(item[0] + item[1])
            return "".join(unchanged)
        width = len(margin)
        out = []
        for item in parts:
            body = item[0]
            end = item[1]
            if body[:width] == margin:
                body = body[width:]
            out.append(body + end)
        return "".join(out)

    def _emit_native_textwrap_dedent_call(
        self,
        args: tuple[Expr, ...],
        kwargs: tuple[tuple[str, Expr], ...],
        expr: Expr,
    ) -> Optional[ir.Value]:
        if kwargs or len(args) != 1 or self._has_unpacked_operands(args, kwargs):
            return None
        arg = args[0]
        if isinstance(arg, StrLit):
            return self._emit_str_literal(self._textwrap_dedent_literal_value(arg.value))
        return self._emit_owned_operand_runtime_call(
            expr, "py_textwrap_dedent", 1, operand_exprs=(arg,),
        )


__all__ = ["NativeTextModulesLoweringMixin"]
