"""Dynamic type helper lowering for L1CodeGen."""

from __future__ import annotations

from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import Call


class DynamicTypeLoweringMixin:
    def _emit_owned_dynamic_type_constructor(
        self, expr: Call, operands, runtime_name: str = "py_class_new_from_objects",
    ) -> ir.Value:
        """Keep type operands alive across later evaluation and runtime entry.

        ``type(name, bases, namespace)`` calls py_class_new_from_objects;
        ``type.__new__(metatype, name, bases, namespace)`` passes the
        metatype first to py_type_new_from_objects, which records it.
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
        try:
            for operand in operands:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                owner = self._emit_slot_call_operand(operand, "type.argument")
                arguments.append(owner)
                roots.append(owner)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            self._slot_call_runtime_call(
                runtime_name, tuple(arguments), result_slot=output,
                span=expr.span,
            )
            self._release_slot_call_roots(tuple(arguments))
            if sink is None:
                return self._take_slot_call_root(output)
            return self.builder.load(output, name=self._fresh("type.result.current"))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _maybe_emit_dynamic_type_constructor(self, expr: Call) -> Optional[ir.Value]:
        if expr.kwargs or len(expr.args) != 3:
            return None
        # Use the evaluated dictionary itself, including aliases, mutations
        # and real dict subclasses. A remembered literal AST is not its owner.
        return self._emit_owned_dynamic_type_constructor(expr, expr.args)
