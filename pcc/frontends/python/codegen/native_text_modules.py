"""Native ``json`` and ``textwrap`` module lowering helpers."""

from __future__ import annotations

from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import (
    Attr,
    BoolLit,
    Call,
    Expr,
    IntType,
    Name,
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
    ) -> Optional[ir.Value]:
        if kwargs or len(args) != 1:
            return None
        arg = args[0]
        if isinstance(arg, StrLit):
            return self._emit_str_literal(self._textwrap_dedent_literal_value(arg.value))
        result = self.builder.call(
            self.runtime["py_textwrap_dedent"],
            [self._emit_as_object(arg)],
            name=self._fresh("textwrap.dedent"),
        )
        self._emit_post_call_err_check(self._expr_span_or_none(arg))
        return result

    def _emit_native_json_call(self, expr: Call) -> Optional[ir.Value]:
        attr = expr.func
        assert isinstance(attr, Attr)
        if (
            not isinstance(attr.obj, Name)
            or self._native_builtin_module_for_name(attr.obj.ident) != "json"
            or len(expr.args) != 1
        ):
            return None
        if attr.name == "load":
            if expr.kwargs:
                return None
            source = expr.args[0]
            if (
                not isinstance(source, Name)
                or not getattr(self, "_native_file_env_flags", {}).get(
                    (self.current_function.name, source.ident),
                    False,
                )
            ):
                return None
            file_obj = self._emit_expr(source)
            text_obj = self.builder.call(
                self.runtime["py_file_read_all"],
                [file_obj],
                name=self._fresh("json.load.read"),
            )
            self._emit_post_call_err_check(getattr(expr, "span", None))
            result = self.builder.call(
                self.runtime["py_json_loads"],
                [text_obj],
                name=self._fresh("json.load"),
            )
            self._emit_post_call_err_check(getattr(expr, "span", None))
            # `py_file_read_all` returns a new string that nothing else owns
            # and `py_json_loads` borrows it, so this frame has to release it.
            self._gc_release(text_obj, "json.load.text")
            # Both json ABIs return a NEW reference. Record the owner at
            # emission: the shape classifier sees only a DynType Call for a
            # module-level function and answers "not owned", so no release was
            # ever emitted and every parsed document leaked whole.
            self._note_owned_object_value(result)
            return result
        # Native strings are emitted as UTF-8, so literal
        # `ensure_ascii=False` selects the existing native behavior. Literal
        # `sort_keys` can be combined with it. Other keyword forms stay on the
        # general path until the runtime can implement their exact semantics.
        sort_keys = False
        seen_sort_keys = False
        seen_ensure_ascii = False
        if len(expr.kwargs) > 0 and attr.name != "dumps":
            return None
        for key, value in expr.kwargs:
            if key == "sort_keys" and not seen_sort_keys:
                if not isinstance(value, BoolLit):
                    return None
                sort_keys = value.value
                seen_sort_keys = True
                continue
            if key == "ensure_ascii" and not seen_ensure_ascii:
                if not isinstance(value, BoolLit) or value.value:
                    return None
                seen_ensure_ascii = True
                continue
            if key != "sort_keys" and key != "ensure_ascii":
                return None
            return None
        # Every py_json_* ABI below returns a NEW reference. The shape
        # classifier sees only a DynType Call on a module-level function and
        # answers "not owned", so no release was ever emitted: `json.dumps`
        # leaked its whole result string on every call (measured at length + 41
        # bytes per call, so a 200k-request gateway run leaked ~25 MB), and
        # `json.loads` leaked the whole parsed document (907 bytes and two
        # tracked containers per call on a small object). Recording the owner
        # at emission is exact, because only this emitter knows whether its
        # keyword gates fired or the call fell through to generic dispatch.
        if attr.name == "loads":
            result = self.builder.call(
                self.runtime["py_json_loads"],
                [self._emit_as_object(expr.args[0])],
                name=self._fresh("json.loads"),
            )
            self._note_owned_object_value(result)
            return result
        if attr.name == "dumps":
            if sort_keys:
                result = self.builder.call(
                    self.runtime["py_json_dumps_ex"],
                    [self._emit_as_object(expr.args[0]), ir.Constant(_I64, 1)],
                    name=self._fresh("json.dumps"),
                )
                self._note_owned_object_value(result)
                return result
            result = self.builder.call(
                self.runtime["py_json_dumps"],
                [self._emit_as_object(expr.args[0])],
                name=self._fresh("json.dumps"),
            )
            self._note_owned_object_value(result)
            return result
        return None

__all__ = ["NativeTextModulesLoweringMixin"]
