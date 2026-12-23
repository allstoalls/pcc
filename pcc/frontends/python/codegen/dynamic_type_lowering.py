"""Dynamic type helper lowering for L1CodeGen."""

from __future__ import annotations

from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import Call


class DynamicTypeLoweringMixin:
    def _emit_type_new_call(self, expr: Call) -> ir.Value:
        """``type.__new__(*args, **keywords)``."""
        operands, keywords = self._slot_call_split_operands(expr)
        if len(operands) == 4 and not self._has_starred_unpack(operands):
            return self._emit_owned_dynamic_type_constructor(
                expr, operands, keywords, "py_type_new_from_objects")
        return self._emit_owned_dynamic_type_constructor(
            expr, operands, keywords, "py_type_new_from_call", packed=True)

    def _emit_owned_dynamic_type_constructor(
        self, expr: Call, operands, keywords, runtime_name: str = "py_class_new_from_objects",
        packed: bool = False,
    ) -> ir.Value:
        """Keep type operands alive across later evaluation and runtime entry.

        ``type(name, bases, namespace)`` calls py_class_new_from_objects;
        ``type.__new__(metatype, name, bases, namespace)`` passes the
        metatype first to py_type_new_from_objects, which records it. The
        call's keywords, for ``__init_subclass__``, follow as a dict or None.
        ``packed`` passes the operands as one tuple, for the runtime to count.
        """
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root("type.result")
            roots.append(output)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        arguments = []
        called = None
        try:
            if any(name == "**" for name, _value in keywords):
                # Its name is in the error of a keyword given twice.
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                called = self._emit_slot_call_operand(expr.func, "type.callable")
                roots.append(called)
            if packed:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                owner = self._emit_slot_call_args_tuple(operands, "type.arguments")
                arguments.append(owner)
                roots.append(owner)
                operands = ()
            for operand in operands:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                owner = self._emit_slot_call_operand(operand, "type.argument")
                arguments.append(owner)
                roots.append(owner)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            owner = self._emit_slot_call_kwargs_object(
                keywords, None, expr.span, "type.keywords", callable_root=called)
            arguments.append(owner)
            roots.append(owner)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call(
                runtime_name, tuple(arguments), result_slot=output,
                span=expr.span,
            )
            self._release_slot_call_roots(tuple(arguments) if called is None else (called, *arguments))
            if sink is None:
                return self._take_slot_call_root(output)
            return self.builder.load(output, name=self._fresh("type.result.current"))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _maybe_emit_dynamic_type_constructor(self, expr: Call) -> Optional[ir.Value]:
        operands, keywords = self._slot_call_split_operands(expr)
        if len(operands) != 3 or self._has_starred_unpack(operands):
            return None
        # Use the evaluated dictionary itself, including aliases, mutations
        # and real dict subclasses. A remembered literal AST is not its owner.
        return self._emit_owned_dynamic_type_constructor(expr, operands, keywords)
