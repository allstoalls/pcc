"""Delete-statement lowering for L1CodeGen."""
from __future__ import annotations

from pcc.ir.compat import ir
from pcc.frontends.python.symbol_names import identifier_symbol

from pcc.frontends.python.py_ast import (
    Attr, ByteArrayType, ClassType, Delete, DictType, DynType, FuncDef, IntType,
    ListType, Name, NoneLit, NoneType, Slice, Subscript,
)
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.attr_load_lowering import SYS_ASSIGNABLE_STREAMS
from pcc.frontends.python.codegen.cpy_import_state import (
    live_import_global_slot,
    live_import_expr_binding,
    retire_live_import_staging,
)
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.codegen.local_bound_lowering import check_local_bound, local_bound_flag, mark_local_bound


_I1 = ir.IntType(1)
_I8 = ir.IntType(8)
_I64 = ir.IntType(64)
_CSTR = _I8.as_pointer()


def _retire_module_function_caches(host, name: str) -> None:
    """A deleted public definition must not survive in its compiler cache."""
    module = host.ast_module.name or "mod"
    prefix = "__pcc_native_func_value_cache_" + host._module_symbol_suffix(module) + "_"
    safe_name = identifier_symbol(name.replace(".", "_").replace("-", "_"))
    for statement in host.ast_module.body:
        if not isinstance(statement, FuncDef) or statement.name != name:
            continue
        function = host._funcdef_functions.get(id(statement))
        if function is None:
            continue
        cache_name = prefix + safe_name
        if name in host._duplicate_module_function_names:
            cache_name += "." + function.name
        cache = host.module.globals.get(cache_name)
        if cache is None:
            # Function bodies precede module-top emission. Declare the same
            # cache the later definition constructor will use.
            cache = ir.GlobalVariable(host.module, _CSTR, name=cache_name)
            cache.linkage = "internal"
            cache.initializer = ir.Constant(_CSTR, None)
        root = host._new_slot_call_root("del.function.cache")
        previous = host._current_try_err_block()
        target = previous if previous is not None else host._ensure_fn_err_exit()
        saved_cpy = host._cpy_operand_cleanup_block
        host._try_err_block = host._slot_call_cleanup_block((root,), target)
        host._cpy_operand_cleanup_block = host._try_err_block
        try:
            # Transfer the cache's one owner before dropping its address pin.
            # The registered temporary, not an unrooted raw pointer, survives
            # any collection/finalizer during the subsequent release.
            value = host.builder.load(cache, name=host._fresh("del.function.cached"))
            host.builder.store(value, root)
            host.builder.store(ir.Constant(_CSTR, None), cache)
            host._slot_call_note_published(root)
            host._release_slot_call_roots((root,))
        finally:
            host._try_err_block = previous
            host._cpy_operand_cleanup_block = saved_cpy


class DeleteLoweringMixin:
    def _unbind_module_global(self, name: str) -> None:
        """Unbind a module-level name deleted by ``del``.

        Mirrors the module teardown protocol in
        ``module_lifecycle_lowering`` rather than clearing the slot by hand:
        a CPython-compatible global is released with ``py_cpy_decref``, and a
        pcc global is unpinned and then cleared through ``pcc_gc_store_root``,
        which drops the old reference itself.  Storing null directly would
        leave ``PY_FLAG_GC_PINNED`` and its telemetry behind and would bypass
        the GC3/GC4 slot write barrier.

        Deleting a name that is not currently bound raises ``NameError``, as
        Python requires, instead of silently succeeding.
        """
        # Only a name that actually denotes the module global here may be
        # unbound.  A function-local ``del x`` that merely shares a name with a
        # module global must not touch it -- this is the same scope test the
        # assignment paths use.
        if not (
            self.current_func_def is None
            or name in getattr(self, "_current_global_names", set())
        ):
            return
        entry = getattr(self, "_module_globals", {}).get(name)
        if entry is None:
            return
        gv, _declared_ty = entry
        flag = getattr(self, "_module_global_init_flags", {}).get(name)
        if live_import_global_slot(self, name) is not None:
            # Dictionary mutation can create or remove this binding without
            # touching the source-write initialized flag. Lookup owns the
            # current value and raises NameError for an absent dictionary key.
            root = self._emit_slot_call_operand(
                Name(span=None, ty=DynType(name="dyn"), ident=name),
                "del.global.binding",
            )
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            self._try_err_block = self._slot_call_cleanup_block((root,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            try:
                _retire_module_function_caches(self, name)
                status = self.builder.call(
                    self.runtime["py_module_attr_del"],
                    [self._pooled_cstr_ptr(self.ast_module.name or "__main__", ".pcc.module.del.name"),
                     self._attr_name_ptr(name)],
                    name=self._fresh("del.global." + name),
                )
                self._slot_call_check_status(status, "module binding delete")
                retire_live_import_staging(self, name)
                if flag is not None:
                    self.builder.store(ir.Constant(_I1, 0), flag)
                self._release_slot_call_roots((root,))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
            return
        if flag is not None:
            # ``del x`` on an unbound or already-deleted global is an error.
            self._emit_module_global_bound_check(name, None)

        # Retire the raw pinned cache while the published binding still owns
        # the function; subsequent namespace deletion owns the last release.
        _retire_module_function_caches(self, name)
        if self._cpy_module_flags.get(name, False):
            value = self.builder.load(
                gv, name=self._fresh(f"del.global.cpy.{name}")
            )
            self.builder.store(ir.Constant(value.type, None), gv)
            self.builder.call(self.runtime["py_cpy_decref"], [value])
        else:
            value_type = getattr(gv, "value_type", None)
            if self._is_valueclass_payload_type(_declared_ty):
                self._clear_module_global_valueclass_payload_roots(gv, _declared_ty)
            elif isinstance(value_type, ir.PointerType):
                value = self.builder.load(
                    gv, name=self._fresh(f"del.global.value.{name}")
                )
                self.builder.call(
                    self.runtime["pcc_gc_store_root"],
                    [
                        self._as_gc_ptr(
                            gv, name=self._fresh(f"del.global.slot.{name}")
                        ),
                        ir.Constant(value_type, None),
                    ],
                )
        if flag is not None:
            self.builder.store(ir.Constant(_I1, 0), flag)
        ast_module = getattr(self, "ast_module", None)
        if ast_module is not None:
            module_name_ptr = self._pooled_cstr_ptr(
                ast_module.name or "__main__",
                ".pcc.module.del.name",
            )
            self.builder.call(
                self.runtime["py_module_attr_del"],
                [module_name_ptr, self._attr_name_ptr(name)],
                name=self._fresh(f"del.global.{name}"),
            )

    def _emit_delete(self, stmt: Delete) -> None:
        """Lower ``del x, d[k], ...`` one target at a time; a deletion that
        fails is located at its target, as CPython locates DELETE_*."""
        previous_span = self.module.source_span
        try:
            for target in stmt.targets:
                span = getattr(target, "span", None)
                if span is not None:
                    self.module.source_span = span
                self._emit_delete_targets(Delete(span=stmt.span, targets=(target,)))
        finally:
            self.module.source_span = previous_span

    def _emit_delete_targets(self, stmt: Delete) -> None:
        """Lower ``del x`` / ``del d[k]`` / ``del xs[i]``."""
        for target in stmt.targets:
            if isinstance(target, Name):
                if local_bound_flag(self, target.ident) is not None:
                    check_local_bound(self, target)
                    mark_local_bound(self, target.ident, False)
                    slot = self.env.get(target.ident)
                    if slot is not None:
                        alloca, ir_ty, _decl_ty = slot
                        if self._is_valueclass_payload_type(_decl_ty) and isinstance(ir_ty, ir.LiteralStructType):
                            self._clear_owned_valueclass_payload(alloca)
                        elif isinstance(ir_ty, ir.PointerType):
                            if target.ident in self._owned_local_names:
                                self._emit_release_owned_local_if_flagged(target.ident, alloca)
                            else:
                                self.builder.store(ir.Constant(ir_ty, None), alloca)
                    self._clear_native_module_object_alias(target.ident)
                    self._clear_native_builtin_module_alias(target.ident)
                    self._clear_native_builtin_value_alias(target.ident)
                    self._cpy_env_flags.pop(target.ident, None)
                    self._weak_dict_env_flags.pop(target.ident, None)
                    self._weakref_env_flags.pop(target.ident, None)
                    # Keep the physical slot and its frame registration on
                    # both sides of a conditional delete. Rebinding uses the
                    # same storage; exit cleanup still balances that frame.
                    continue
                slot_info = self.env.get(target.ident)
                if (
                    target.ident in getattr(self, "_owned_local_names", set())
                    and slot_info is not None
                ):
                    alloca, ir_ty, _decl_ty = slot_info
                    if isinstance(ir_ty, ir.PointerType) and self._ir_type_matches(
                        ir_ty, _CSTR
                    ):
                        if target.ident in self._owned_local_has_value:
                            old = self.builder.load(
                                alloca,
                                name=self._fresh(f"del.{target.ident}"),
                            )
                            self._gc_release(old)
                            self.builder.store(ir.Constant(_CSTR, None), alloca)
                        self._discard_owned_local_gc_root(target.ident, alloca)
                        self._owned_local_names.discard(target.ident)
                        self._owned_local_has_value.discard(target.ident)
                self.env.pop(target.ident, None)
                self._cpy_env_flags.pop(target.ident, None)
                if hasattr(self, "env_class_hint"):
                    self.env_class_hint.pop(target.ident, None)
                self._clear_native_module_object_alias(target.ident)
                self._weak_dict_env_flags.pop(target.ident, None)
                self._weakref_env_flags.pop(target.ident, None)
                self._unbind_module_global(target.ident)
                continue
            if isinstance(target, Subscript):
                native_slice = (
                    isinstance(target.idx, Slice)
                    and isinstance(target.obj.ty, (ListType, ByteArrayType, ClassType, DynType))
                )
                if live_import_expr_binding(self, target.obj) or native_slice:
                    # Bounds can call back, collect or raise. Keep the receiver
                    # and every evaluated bound rooted until deletion finishes.
                    roots = [self._emit_slot_call_operand(target.obj, "delete.receiver")]
                    previous = self._current_try_err_block()
                    error = previous if previous is not None else self._ensure_fn_err_exit()
                    saved_cpy = self._cpy_operand_cleanup_block
                    try:
                        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), error)
                        self._cpy_operand_cleanup_block = self._try_err_block
                        parts = (target.idx.lo, target.idx.hi, target.idx.step) if isinstance(target.idx, Slice) else (target.idx,)
                        for part in parts:
                            if part is None:
                                part = NoneLit(span=target.span, ty=NoneType(name="None"))
                            roots.append(self._emit_slot_call_operand(part, "delete.key"))
                            self._try_err_block = self._slot_call_cleanup_block(tuple(roots), error)
                            self._cpy_operand_cleanup_block = self._try_err_block
                        helper = "py_obj_del_slice" if isinstance(target.idx, Slice) else "py_obj_delete_subscript"
                        status = self._slot_call_runtime_call(helper, tuple(roots), span=target.span)
                        if isinstance(target.idx, Slice):
                            self._slot_call_check_status(status, "slice deletion", target.span)
                        self._release_slot_call_roots(tuple(roots))
                    finally:
                        self._try_err_block = previous
                        self._cpy_operand_cleanup_block = saved_cpy
                    continue
                if self._emit_native_os_environ_delitem(target):
                    continue
                if isinstance(target.idx, Slice):
                    obj = self._emit_expr(target.obj)
                    obj_ty = target.obj.ty
                    if obj not in self._cpy_values:
                        raise NotImplementedError(
                            f"Layer 1 slice delete on type "
                            f"{type(obj_ty).__name__} not supported"
                        )

                    obj_cpy = self.builder.call(
                        self.runtime["py_cpy_from_pcc_obj"],
                        [obj],
                        name=self._fresh("cpy.del.obj"),
                    )
                    slice_fn = self._load_cpython_builtin("slice")

                    def _as_cpy(e):
                        if e is None:
                            gv = declare_runtime_global(
                                self.module,
                                "py_None",
                            )
                            none = self.builder.load(gv, name="none")
                            return self.builder.call(
                                self.runtime["py_cpy_from_pcc_obj"],
                                [none],
                                name=self._fresh("cpy.none"),
                            )
                        v = self._emit_expr(e)
                        obj_v = marshal.marshal_to_object(
                            self.builder,
                            self.module,
                            self.runtime,
                            v,
                            e.ty,
                        )
                        return self.builder.call(
                            self.runtime["py_cpy_from_pcc_obj"],
                            [obj_v],
                            name=self._fresh("cpy.slice.arg"),
                        )

                    lo_cpy = _as_cpy(target.idx.lo)
                    hi_cpy = _as_cpy(target.idx.hi)
                    step_cpy = _as_cpy(target.idx.step)
                    slice_obj = self.builder.call(
                        self.runtime["py_cpy_call3"],
                        [slice_fn, lo_cpy, hi_cpy, step_cpy],
                        name=self._fresh("cpy.slice"),
                    )
                    delitem_gv = self._cstr_global(
                        "__delitem__",
                        ".cpy.attr.__delitem__",
                    )
                    delitem_fn = self.builder.call(
                        self.runtime["py_cpy_getattr"],
                        [obj_cpy, self._ptr_to_cstr(delitem_gv)],
                        name=self._fresh("cpy.delitem.fn"),
                    )
                    self.builder.call(
                        self.runtime["py_cpy_call1"],
                        [delitem_fn, slice_obj],
                        name=self._fresh("cpy.delitem"),
                    )
                    continue
                obj = self._emit_expr(target.obj)
                obj_ty = target.obj.ty
                if isinstance(obj_ty, (DictType, ListType, ClassType, DynType)):
                    idx_obj = self._emit_subscript_key_object(target.idx)
                    release_on_error = []
                    if self._owned_release_needed(idx_obj, target.idx):
                        release_on_error.append(idx_obj)
                    if self._owned_release_needed(obj, target.obj):
                        release_on_error.append(obj)
                    self.builder.call(
                        self.runtime["py_obj_delete_subscript"],
                        [obj, idx_obj],
                    )
                    self._emit_post_call_err_check(
                        target.span, release_on_error=tuple(release_on_error)
                    )
                    self._gc_release_if_owned(idx_obj, target.idx)
                    self._gc_release_if_owned(obj, target.obj)
                    continue
                raise NotImplementedError(
                    f"Layer 1 'del' on subscript with container type "
                    f"{type(obj_ty).__name__} not yet wired"
                )
            if isinstance(target, Attr):
                if live_import_expr_binding(self, target.obj):
                    receiver = self._emit_slot_call_operand(target.obj, "import.delete.receiver")
                    previous = self._current_try_err_block()
                    error = previous if previous is not None else self._ensure_fn_err_exit()
                    saved_cpy = self._cpy_operand_cleanup_block
                    self._try_err_block = self._slot_call_cleanup_block((receiver,), error)
                    self._cpy_operand_cleanup_block = self._try_err_block
                    try:
                        status = self._slot_call_runtime_call(
                            "py_obj_delattr", (receiver,),
                            suffix_args=(self._attr_name_ptr(self.class_lowering.private_field_key(target.name)),), span=target.span,
                        )
                        self._emit_attribute_error_if_status_failed(status, target.name, target.span)
                        self._release_slot_call_roots((receiver,))
                    finally:
                        self._try_err_block = previous
                        self._cpy_operand_cleanup_block = saved_cpy
                    continue
                if (isinstance(target.obj, Name) and target.name in SYS_ASSIGNABLE_STREAMS
                        and self._native_builtin_module_for_name(target.obj.ident) == "sys"):
                    self.builder.call(
                        self.runtime["py_sys_stream_set"],
                        [ir.Constant(_I64, SYS_ASSIGNABLE_STREAMS.index(target.name)), ir.Constant(_CSTR, None)],
                    )
                    self._emit_post_call_err_check(target.span)
                    continue
                if isinstance(target.obj, Name):
                    if (
                        hasattr(self, "class_lowering")
                        and self._names_class(target.obj.ident)
                    ):
                        class_info = self.class_lowering.classes[target.obj.ident]
                        if self._emit_metaclass_data_descriptor_delete(
                            class_info,
                            target.name,
                            target.span,
                        ):
                            continue
                    hint = self.env_class_hint.get(target.obj.ident)
                    if hint is not None:
                        info = self._resolve_property_deleter_mro(hint, target.name)
                        if info is not None and not self._property_follows_receiver(
                                target.obj, info, target.name, "deleter"):
                            deleter_fn = info.property_deleters[target.name]
                            if self._property_accessor_takes_protocol_args(
                                info, target.name, "deleter", deleter_fn,
                            ):
                                obj_val = self._emit_expr(target.obj)
                                self._call_user(deleter_fn, [obj_val], "")
                                continue
                            # Otherwise ``py_obj_delattr`` below runs the
                            # deleter and binds its other parameters.
                        # Missing local deleter metadata does not prove that
                        # the live property has no deleter: imported classes
                        # retain their original descriptors in the owner.
                obj = self._emit_as_object(target.obj)
                status = self.builder.call(
                    self.runtime["py_obj_delattr"],
                    [obj, self._attr_name_ptr(target.name)],
                    name=self._fresh(f"delattr.{target.name}.rc"),
                )
                self._emit_attribute_error_if_status_failed(
                    status,
                    target.name,
                    target.span,
                )
                if (
                    isinstance(target.obj, Name)
                    and hasattr(self, "class_lowering")
                    and self._names_class(target.obj.ident)
                ):
                    if not hasattr(self, "_class_attr_runtime_state"):
                        self._class_attr_runtime_state = {}
                    class_info = self.class_lowering.classes[target.obj.ident]
                    if getattr(self, "_class_attr_mutation_in_loop_depth", 0):
                        state = "unknown"
                    else:
                        state = "deleted"
                    self._class_attr_runtime_state[
                        (class_info.name, target.name)
                    ] = state
                continue
            raise NotImplementedError(
                f"Layer 1 'del' on {type(target).__name__} target not supported"
            )
