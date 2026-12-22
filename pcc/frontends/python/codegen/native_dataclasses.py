"""Native ``dataclasses`` helper lowering."""
from __future__ import annotations

from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import (
    Attr,
    Call,
    Name,
)


_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = _I8.as_pointer()



class NativeDataclassesLoweringMixin:
    def _emit_native_dataclasses_replace_call(self,
        expr: Call,
    ) -> Optional[ir.Value]:
        kwdict_unpack = self._split_starstar_kwargs_unpack(expr.args)
        if kwdict_unpack is None:
            positional = expr.args
            kwdict_expr = None
        else:
            positional, kwdict_expr = kwdict_unpack
        if len(positional) != 1:
            return None
        kind = None
        if isinstance(expr.func, Name):
            kind = self._native_builtin_value_for_name(expr.func.ident)
            if (
                kind is None
                and expr.func.ident in ("replace", "_replace")
                and expr.func.ident not in self.env
                and expr.func.ident not in getattr(self, "_module_globals", {})
                and not (expr.func.ident in self.functions
                         and expr.func.ident not in self._cross_module_func_defs)
            ):
                # Keep the legacy imported helper route, but a function
                # defined in this module owns its name and must be called.
                kind = "dataclasses.replace"
        elif isinstance(expr.func, Attr):
            kind = self._native_builtin_value_kind_for_expr(expr.func)
        if kind != "dataclasses.replace":
            return None
        if kwdict_expr is not None and expr.kwargs:
            return None
        operand_exprs = [positional[0]]
        if kwdict_expr is not None:
            operand_exprs.append(kwdict_expr)
        for _name, value_expr in expr.kwargs:
            operand_exprs.append(value_expr)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        sink = self._slot_call_result_sink(expr)
        output = sink
        roots = []
        if output is None:
            output = self._new_slot_call_root("dataclasses.replace.result")
            roots.append(output)
        operands = []
        try:
            for operand_expr in operand_exprs:
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
                operand = self._emit_slot_call_operand(operand_expr, "dataclasses.replace.argument")
                operands.append(operand)
                roots.append(operand)
            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            if kwdict_expr is not None:
                self._slot_call_runtime_call(
                    "py_dataclass_replace_from_dict", tuple(operands), result_slot=output, span=expr.span,
                )
            else:
                names_ptr, vals_ptr = self._dataclass_replace_vectors(expr.kwargs, operands[1:])
                self._slot_call_runtime_call(
                    "py_dataclass_replace", (operands[0],), result_slot=output,
                    suffix_args=(ir.Constant(_I64, len(expr.kwargs)), names_ptr, vals_ptr),
                    span=expr.span,
                )
            self._release_slot_call_roots(tuple(operands))
            if sink is None:
                return self._take_slot_call_root(output, source_expr=expr)
            return self.builder.load(output, name=self._fresh("dataclasses.replace.current"))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _dataclass_replace_vectors(self, kwargs, value_roots):
        """The C arrays of the changed fields' names and rooted values."""
        count = len(kwargs)
        if count == 0:
            return ir.Constant(_CSTR, None), ir.Constant(_CSTR, None)
        names = self._alloca_in_entry(ir.ArrayType(_CSTR, count), name=self._fresh("replace.kwn"))
        values = self._alloca_in_entry(ir.ArrayType(_CSTR, count), name=self._fresh("replace.kwv"))
        for index in range(count):
            field_name = kwargs[index][0]
            root = value_roots[index]
            value = root
            if not self._value_is_never_gc_object(root):
                value = self.builder.load(root, name=self._fresh("replace.value"))
            name_gv = self._cstr_global(field_name, f".replace.kwname.{index}.{field_name}")
            for array, item in ((names, self._ptr_to_cstr(name_gv)), (values, value)):
                slot = self.builder.gep(
                    array, [ir.Constant(_I32, 0), ir.Constant(_I32, index)],
                    inbounds=True, name=self._fresh("replace.slot"),
                )
                self.builder.store(item, slot)
        return (
            self.builder.bitcast(names, _CSTR, name=self._fresh("replace.kwn.p")),
            self.builder.bitcast(values, _CSTR, name=self._fresh("replace.kwv.p")),
        )


__all__ = ["NativeDataclassesLoweringMixin"]
