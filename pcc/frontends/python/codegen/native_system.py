"""Native system/process module lowering helpers for layer-1 codegen."""

from __future__ import annotations

from typing import Optional

from pcc.ir.compat import ir
from pcc.driver.python_target import PYTHON_TARGET_MAJOR, PYTHON_TARGET_MINOR, PYTHON_TARGET_MICRO, PYTHON_TARGET_VERSION_INFO

from pcc.frontends.python.py_ast import Attr, BoolLit, Call, DynType, Expr, IntType, Name, Raise, StrLit, StrType
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.errors import L1CodegenError

_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = _I8.as_pointer()


def sys_encoding_query(name: str, platform: str) -> Optional[str]:
    """What ``sys.<name>()`` returns, for the queries with one fixed answer:
    compiled programs use UTF-8 mode, as CPython 3.15 does."""
    if name == "getdefaultencoding" or name == "getfilesystemencoding":
        return "utf-8"
    if name == "getfilesystemencodeerrors":
        return "surrogatepass" if platform == "win32" else "surrogateescape"
    return None


class NativeSystemLoweringMixin:
    def _emit_sys_version_info_tuple(self) -> ir.Value:
        values = PYTHON_TARGET_VERSION_INFO + ("final", 0)
        version_info = self.builder.call(
            self.runtime["py_tuple_new"],
            [ir.Constant(_I64, len(values))],
            name=self._fresh("sys.version_info.tuple"),
        )
        for idx, value in enumerate(values):
            self.builder.call(
                self.runtime["py_tuple_set_item"],
                [
                    version_info,
                    ir.Constant(_I64, idx),
                    self._emit_str_literal(value) if isinstance(value, str) else self.builder.call(
                        self.runtime["py_int_from_i64"],
                        [ir.Constant(_I64, value)],
                        name=self._fresh("sys.version_info.part"),
                    ),
                ],
                name=self._fresh("sys.version_info.set"),
            )
        return version_info

    def _emit_sys_version_info_attr(self, name: str) -> Optional[ir.Value]:
        values = {
            "major": PYTHON_TARGET_MAJOR,
            "minor": PYTHON_TARGET_MINOR,
            "micro": PYTHON_TARGET_MICRO,
        }
        value = values.get(name)
        if value is None:
            return None
        boxed = self.builder.call(
            self.runtime["py_int_from_i64"],
            [ir.Constant(_I64, value)],
            name=self._fresh(f"sys.version_info.{name}"),
        )
        self._note_owned_object_value(boxed)
        return boxed

    def _emit_native_shlex_call(self, expr: Call) -> Optional[ir.Value]:
        attr = expr.func
        assert isinstance(attr, Attr)
        if (
            not isinstance(attr.obj, Name)
            or self._native_builtin_module_for_name(attr.obj.ident) != "shlex"
            or attr.name != "split"
            or len(expr.args) != 1
        ):
            return None
        if expr.kwargs:
            if len(expr.kwargs) != 1:
                return None
            kw_name, kw_value = expr.kwargs[0]
            if kw_name != "posix":
                return None
            if not isinstance(kw_value, BoolLit) or not kw_value.value:
                return None
        # The runtime returns a NEW list, including the empty case. The
        # unary producer owns its argument and publishes that result before
        # either the caller's next operand or operand cleanup can park.
        return self._emit_owned_unary_runtime_call(expr, "py_shlex_split")

    def _emit_native_sysconfig_call(self, expr: Call) -> Optional[ir.Value]:
        attr = expr.func
        assert isinstance(attr, Attr)
        if (
            not isinstance(attr.obj, Name)
            or self._native_builtin_module_for_name(attr.obj.ident) != "sysconfig"
            or attr.name != "get_config_var"
            or len(expr.args) != 1
            or expr.kwargs
        ):
            return None
        return self.builder.call(
            self.runtime["py_sysconfig_get_config_var"],
            [self._emit_as_object(expr.args[0])],
            name=self._fresh("sysconfig.get_config_var"),
        )

    def _native_builtin_stream_kind_for_expr(
        self,
        expr: Expr,
    ) -> Optional[str]:
        if (
            isinstance(expr, Attr)
            and expr.name in ("stdin", "stdout", "stderr")
            and isinstance(expr.obj, Name)
            and self._native_builtin_module_for_name(expr.obj.ident) == "sys"
        ):
            return expr.name
        return None

    def _emit_native_sys_stream_call(self, expr: Call) -> Optional[ir.Value]:
        attr = expr.func
        assert isinstance(attr, Attr)
        if expr.kwargs:
            return None
        stream_kind = self._native_builtin_stream_kind_for_expr(attr.obj)
        if stream_kind is None:
            return None
        if stream_kind == "stdin":
            if attr.name == "readline" and not expr.args:
                # The NEW line is published into its owner before any
                # failure branch, as every slot-call producer must.
                return self._emit_owned_operand_runtime_call(expr, "py_sys_stdin_readline", 0)
            return None
        if attr.name == "flush" and not expr.args:
            return self._emit_owned_operand_runtime_call(expr, "py_sys_" + stream_kind + "_flush", 0)
        if len(expr.args) != 1 or attr.name != "write":
            return None
        helper = (
            "py_sys_stdout_write" if stream_kind == "stdout" else "py_sys_stderr_write"
        )
        # write() returns a NEW character count, as TextIOWrapper.write does.
        return self._emit_owned_operand_runtime_call(expr, helper, 1)

    def _try_emit_native_file_stream_print(self, call: Call) -> bool:
        """Lower ``print(*args, file=sys.stderr|sys.stdout, ...)`` natively.

        The runtime helpers write to the object the stream's name has now.
        ``flush=True`` flushes it afterwards; a dynamic flush expression still
        falls back because evaluating its truthiness can have observable
        behavior.

        Restrictions: ``sep`` / ``end`` must be string literals when
        present (otherwise we'd need a runtime helper to read their bytes).
        Other kwargs trigger fallback.
        """
        if self._has_starred_unpack(call.args):
            # ``print(*items, file=sys.stderr)``: the per-arg loop below would
            # evaluate the splat marker itself; the tuple path expands it.
            return False
        file_expr = None
        sep_expr = None
        end_expr = None
        for k, v in call.kwargs:
            if k == "file":
                file_expr = v
            elif k == "sep":
                sep_expr = v
            elif k == "end":
                end_expr = v
            elif k == "flush" and isinstance(v, BoolLit):
                continue
            else:
                return False
        if file_expr is None:
            return False
        stream_kind = self._native_builtin_stream_kind_for_expr(file_expr)
        if stream_kind not in ("stdout", "stderr"):
            return False
        helper = self.runtime[
            "py_sys_stdout_write" if stream_kind == "stdout" else "py_sys_stderr_write"
        ]
        sep_str = " "
        end_str = "\n"
        if sep_expr is not None:
            if not isinstance(sep_expr, StrLit):
                return False
            sep_str = sep_expr.value
        if end_expr is not None:
            if not isinstance(end_expr, StrLit):
                return False
            end_str = end_expr.value
        def write(text):
            # A failed write raises OSError where the print call is, as the
            # stream's write() would; its character count is not kept.
            self.builder.call(helper, [text])
            self._emit_post_call_err_check(call.span)

        # Empty print(file=...) just writes the end string.
        if not call.args:
            write(self._emit_str_literal(end_str))
            self._emit_print_flush(call, stream_kind)
            return True
        sep_val = None
        for i, arg in enumerate(call.args):
            if i > 0:
                if sep_val is None:
                    sep_val = self._emit_str_literal(sep_str)
                write(sep_val)
            arg_obj = self._emit_as_object(arg)
            if isinstance(arg.ty, StrType):
                arg_str = arg_obj
            else:
                arg_str = self.builder.call(
                    self.runtime["py_obj_str"],
                    [arg_obj],
                    name=self._fresh("print.str"),
                )
                self._emit_post_call_err_check(call.span)
            write(arg_str)
        write(self._emit_str_literal(end_str))
        self._emit_print_flush(call, stream_kind)
        return True

    def _emit_print_flush(self, call: Call, stream_kind: str) -> None:
        """The flush of ``print(..., flush=True)``. It does nothing while the
        print's own exception is pending."""
        for name, value in call.kwargs:
            if name == "flush" and isinstance(value, BoolLit) and value.value:
                result = self.builder.call(
                    self.runtime["py_sys_" + stream_kind + "_flush"], [],
                    name=self._fresh("print.flush"),
                )
                self._gc_release(result)

    def _emit_native_sys_getframe_call(self, expr: Call) -> Optional[ir.Value]:
        """``sys._getframe([depth])``: a NEW frame from the thread's active
        frame records (py_sys_getframe). The depth converts like any index;
        CPython's parameter is positional-only."""
        if expr.kwargs or len(expr.args) > 1 or self._has_unpacked_operands(expr.args, expr.kwargs):
            return None
        span = getattr(expr, "span", None)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        outputs = ()
        if output is None:
            output = self._new_slot_call_root("sys.getframe.result")
            outputs = (output,)
        try:
            self._try_err_block = self._slot_call_cleanup_block(outputs, target)
            self._cpy_operand_cleanup_block = self._try_err_block
            depth = ir.Constant(_I64, 0)
            if expr.args:
                root = self._emit_slot_call_operand(expr.args[0], "sys.getframe.depth")
                self._try_err_block = self._slot_call_cleanup_block(outputs + (root,), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                depth = self.builder.call(
                    self.runtime["py_index_i64_checked_slots"],
                    [self._as_gc_ptr(root)], name=self._fresh("sys.getframe.index"),
                )
                self._emit_post_call_err_check(span)
                self._release_slot_call_roots((root,))
                self._try_err_block = self._slot_call_cleanup_block(outputs, target)
                self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call(
                "py_sys_getframe", (), result_slot=output, suffix_args=(depth,), span=span,
            )
            if sink is None:
                return self._take_slot_call_root(output)
            return self.builder.load(output, name=self._fresh("sys.getframe.current"))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_native_sys_exception_call(self, expr: Call, kind: str) -> ir.Value:
        """``sys.exception()`` / ``sys.exc_info()``: the exception being
        handled, from the thread's dynamic handler chain (None, or a tuple
        of three None, outside a handler). The NEW result is published into
        the call's output slot; exc_info's tuple can fail to allocate."""
        span = getattr(expr, "span", None)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        outputs = ()
        if output is None:
            output = self._new_slot_call_root(kind + ".result")
            outputs = (output,)
        runtime_name = "py_exc_handled_current"
        if kind == "sys.exc_info":
            runtime_name = "py_sys_exc_info"
        try:
            self._try_err_block = self._slot_call_cleanup_block(outputs, target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call(
                runtime_name, (), result_slot=output, span=span,
            )
            if sink is None:
                return self._take_slot_call_root(output)
            return self.builder.load(output, name=self._fresh(kind + ".current"))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_native_sys_audit_call(self, expr: Call) -> Optional[ir.Value]:
        """``sys.audit(...)`` or ``sys.addaudithook(...)``: a call of the
        function of that name in the owned ``_pcc_audit`` module, which
        keeps the hooks. The import scan adds that module to the closure of
        a program whose source makes such a call, and the closure check
        refuses code that imports it from outside the closure."""
        func = expr.func
        if not (isinstance(func, Attr) and func.name in ("audit", "addaudithook")
                and isinstance(func.obj, Name)
                and self._native_builtin_module_for_name(func.obj.ident) == "sys"):
            return None
        span = getattr(expr, "span", None)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        provider = self._new_slot_call_root("sys.audit.provider")
        try:
            self._try_err_block = self._slot_call_cleanup_block((provider,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            # The global the closure scanners read for a compiled-module value.
            mod_ptr = self._ptr_to_cstr(
                self._cstr_global("_pcc_audit", ".pcc.compiled.mod._pcc_audit")
            )
            self._slot_call_runtime_call(
                "py_compiled_module_import_by_name", (), result_slot=provider,
                suffix_args=(mod_ptr,), span=span,
            )
            module = self.builder.load(provider, name=self._fresh("sys.audit.module"))
            result = self._emit_generic_dyn_method_call_on_value(module, func.name, expr)
            self._release_slot_call_roots((provider,))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        return result

    def _emit_native_sys_exit_call(self, expr: Call) -> Optional[ir.Value]:
        audit = self._emit_native_sys_audit_call(expr)
        if audit is not None:
            return audit
        if expr.kwargs or len(expr.args) > 1:
            return None
        kind = None
        if isinstance(expr.func, Name):
            kind = self._native_builtin_value_for_name(expr.func.ident)
        elif isinstance(expr.func, Attr):
            kind = self._native_builtin_value_kind_for_expr(expr.func)
            if (
                expr.func.name == "getrecursionlimit"
                and isinstance(expr.func.obj, Name)
                and self._native_builtin_module_for_name(expr.func.obj.ident) == "sys"
            ):
                kind = "sys.getrecursionlimit"
        if kind == "sys._getframe":
            return self._emit_native_sys_getframe_call(expr)
        if kind is not None and kind.startswith("sys.") and not expr.args:
            encoding = sys_encoding_query(kind[4:], self._target_sys_platform_text())
            if encoding is not None:
                return self._emit_expr(StrLit(span=expr.span, ty=StrType(name="str"), value=encoding))
        if kind in ("sys.exception", "sys.exc_info") and not expr.args and not expr.kwargs:
            return self._emit_native_sys_exception_call(expr, kind)
        if kind == "sys.getrecursionlimit" and not expr.args:
            limit = self.builder.call(
                self.runtime["py_sys_getrecursionlimit"], [],
                name=self._fresh("sys.getrecursionlimit"),
            )
            boxed = self.builder.call(
                self.runtime["py_int_from_i64"], [limit],
                name=self._fresh("sys.getrecursionlimit.box"),
            )
            # Boxing makes a NEW owner, which a slot-call operand adopts.
            self._note_owned_object_value(boxed)
            return boxed
        if kind == "sys.setrecursionlimit" and len(expr.args) == 1:
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            root = self._emit_slot_call_operand(expr.args[0], "sys.recursion.limit")
            try:
                self._try_err_block = self._slot_call_cleanup_block((root,), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                limit = self.builder.call(
                    self.runtime["py_index_i64_checked_slots"],
                    [self._as_gc_ptr(root)], name=self._fresh("sys.recursion.index"),
                )
                self._emit_post_call_err_check(expr.span)
                self.builder.call(self.runtime["py_sys_setrecursionlimit"], [limit])
                self._emit_post_call_err_check(expr.span)
                self._release_slot_call_roots((root,))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
            return self._emit_none_literal()
        if kind != "sys.exit":
            return None
        # ``sys.exit(code)`` raises ``SystemExit(code)`` as in CPython, so
        # ``finally`` blocks run and ``except SystemExit`` can catch it; an
        # uncaught one exits with its code (``py_exc_handle_uncaught``).
        # Exiting the process directly also mangled non-int codes.
        span = getattr(expr, "span", None)
        dyn = DynType(name="dyn")
        self._emit_raise(
            Raise(
                span=span,
                exc=Call(
                    span=span,
                    ty=dyn,
                    func=Name(span=span, ty=dyn, ident="SystemExit"),
                    args=tuple(expr.args),
                    kwargs=(),
                ),
                cause=None,
            )
        )
        after = self.current_function.append_basic_block(
            name=self._fresh("sys.exit.after")
        )
        self.builder.position_at_end(after)
        return self._emit_none_literal()


__all__ = ["NativeSystemLoweringMixin"]
