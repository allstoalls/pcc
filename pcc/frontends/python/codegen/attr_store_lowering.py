"""Attribute-store lowering helpers for L1CodeGen."""

from __future__ import annotations

from pcc.ir.compat import ir

from pcc.frontends.python.export_meta import decode_type
from pcc.frontends.python.py_ast import Attr, BoolType, Call, DictExpr, DynType, Expr, FloatType, IntType, Lambda, ListExpr, Name, Type
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.attr_load_lowering import SYS_ASSIGNABLE_LISTS, SYS_ASSIGNABLE_STREAMS, _is_literal_class_value
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.cpy_import_state import live_import_expr_binding


_I32 = ir.IntType(32)
_I64 = ir.IntType(64)

# Builtin constructors whose instances define no ``__set__``/``__delete__``.
_NON_DESCRIPTOR_BUILTIN_CALLS = (
    "bool", "bytes", "classmethod", "dict", "float", "frozenset", "int",
    "list", "object", "set", "staticmethod", "str", "tuple",
)


def rooted_attribute_store(host, target):
    if host._shared_module_variable(target) is not None:
        return False
    # Keep the existing proven managed-provider cell+dictionary writer.
    # Other imported object receivers must use their actual current value.
    if live_import_expr_binding(host, target.obj):
        module_name = None
        if isinstance(target.obj, Name):
            module_name = host._native_module_for_name(target.obj.ident)
        info = (host._native_module_exports or {}).get(module_name, {}).get(target.name)
        if info is None or info.get("kind") not in ("module_global", "constant"):
            # Functions and other attributes have no managed value cell.
            # Their actual module/object namespace owns a replacement value.
            return True
    if isinstance(target.obj, Name):
        return ("sys" in getattr(host, "_sibling_module_inits", ())
                and host._native_builtin_module_for_name(target.obj.ident) == "sys"
                and host._sys_attribute_lives_on_module(target.name))
    # A computed receiver can produce a new owner and can run callbacks while
    # evaluating. Root the RHS first, then the receiver, and retire both on
    # normal and exceptional exits. Native values keep their existing field
    # lowering; CPython handles keep their bridge-specific lifetime protocol.
    return not (
        getattr(host, "_freestanding_module", False)
        or host._expr_looks_cpython(target.obj)
        or host._expr_returns_unsafe_raw_pointer(target.obj)
        or host._is_valueclass_payload_type(target.obj.ty)
    )


def emit_rooted_attribute_store(host, target, value_root):
    receiver = host._emit_slot_call_operand(target.obj, "attribute.store.receiver")
    previous = host._current_try_err_block()
    error = previous if previous is not None else host._ensure_fn_err_exit()
    saved_cpy = host._cpy_operand_cleanup_block
    host._try_err_block = host._slot_call_cleanup_block((receiver,), error)
    host._cpy_operand_cleanup_block = host._try_err_block
    try:
        status = host._slot_call_runtime_call(
            "py_obj_setattr", (receiver, value_root),
            suffix_args=(host._attr_name_ptr(host.class_lowering.private_field_key(target.name)),),
            argument_order=(0, 2, 1), span=target.span,
        )
        host._emit_attribute_error_if_status_failed(status, target.name, target.span)
        host._release_slot_call_roots((receiver,))
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cpy


class AttrStoreLoweringMixin:
    def _class_value_may_be_data_descriptor(self, class_name: str, attr_name: str) -> bool:
        """Whether a class attribute ``attr_name`` can be a data descriptor.

        ``obj.name = value`` calls ``__set__`` of a data descriptor found on
        the class before it reaches the instance (Language Reference
        3.3.2.2), so the store must not take an instance field that some
        method's ``self.name = ...`` declared. Literal and container values
        are not descriptors; an instance of a known class is one when that
        class or a base defines ``__set__`` or ``__delete__``. Any other
        value is unknown, and the run-time store decides.
        """
        lowering = self.class_lowering
        info = lowering.classes.get(class_name)
        if info is None:
            return False
        runtime_attr_name = lowering.mangle_private_attr_name(info, attr_name)
        owner = self._resolve_class_attr_mro(class_name, runtime_attr_name)
        if owner is None:
            return False
        values = [
            value_expr
            for name, value_expr in owner.class_attr_initializers
            if name == runtime_attr_name
        ]
        if not values:
            # Bound by a compound class-body statement: its value is unknown.
            return True
        for value_expr in values:
            if self._class_value_expr_may_be_data_descriptor(value_expr):
                return True
        return False

    def _class_value_expr_may_be_data_descriptor(self, value_expr) -> bool:
        if _is_literal_class_value(value_expr):
            return False
        if isinstance(value_expr, (DictExpr, Lambda, ListExpr)):
            return False
        if not (isinstance(value_expr, Call) and isinstance(value_expr.func, Name)):
            return True
        classes = self.class_lowering.classes
        callee = value_expr.func.ident
        if callee in _NON_DESCRIPTOR_BUILTIN_CALLS and callee not in classes:
            return False
        if callee not in classes:
            return True
        seen: set[str] = set()
        pending = [callee]
        while pending:
            current = pending.pop()
            if current in seen:
                continue
            seen.add(current)
            current_info = classes.get(current)
            if current_info is None:
                # A base this module cannot see may define __set__.
                return True
            methods = getattr(current_info, "methods", {})
            if "__set__" in methods or "__delete__" in methods:
                return True
            for base in getattr(current_info, "bases_ast", ()) or ():
                base_name = getattr(base, "ident", None)
                if base_name is None:
                    return True
                if base_name != "object":
                    pending.append(base_name)
        return False

    def _typed_instance_field_slot(self, target: Attr):
        """Slot index for ``<Name>.<field>`` when the receiver's class is
        statically known, the field is a declared instance field, and neither
        the class nor any base overrides ``__setattr__``; else ``None``."""
        if not isinstance(target.obj, Name) or not hasattr(self, "class_lowering"):
            return None
        if self._cpy_env_flags.get(target.obj.ident, False):
            return None
        hint = self._class_hint_for_expr(target.obj)
        if hint is None:
            return None
        classes = self.class_lowering.classes
        info = classes.get(hint)
        if info is None:
            return None
        seen: set[str] = set()
        pending = [info]
        while pending:
            current = pending.pop()
            if current.name in seen:
                continue
            seen.add(current.name)
            if "__setattr__" in getattr(current, "methods", {}):
                return None
            for base in getattr(current, "bases_ast", ()) or ():
                base_name = getattr(base, "ident", None)
                base_info = classes.get(base_name) if base_name else None
                if base_info is not None:
                    pending.append(base_info)
        if self._class_has_property(info.name, target.name):
            return None
        if self._class_value_may_be_data_descriptor(info.name, target.name):
            return None
        return self.class_lowering.lookup_field_index(info, target.name)

    def _emit_attr_store_value(
        self,
        target: Attr,
        value: ir.Value,
        value_ty: Type,
        release_on_error: tuple[ir.Value, ...] = (),
    ) -> None:
        """Store ``value`` in ``target``. The caller still owns the values in
        ``release_on_error``, which a store that raises releases."""
        runtime_attr_name = target.name
        lexical_class = self.current_class
        if lexical_class is not None and hasattr(self, "class_lowering"):
            runtime_attr_name = self.class_lowering.mangle_private_attr_name(
                lexical_class,
                target.name,
            )
        if isinstance(target.obj, Name):
            if (
                hasattr(self, "class_lowering")
                and self._names_class(target.obj.ident)
            ):
                info = self.class_lowering.classes[target.obj.ident]
                metaclass_descr = self._metaclass_data_descriptor_info(
                    info,
                    target.name,
                )
                if metaclass_descr is not None:
                    value_obj = marshal.marshal_to_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        value,
                        value_ty,
                    )
                    if self._emit_metaclass_data_descriptor_set(
                        info,
                        target.name,
                        value_obj,
                    ):
                        return
                if self.class_lowering.emit_class_attr_store(
                    info,
                    target.name,
                    value,
                    value_ty,
                    target.span,
                ):
                    if not hasattr(self, "_class_attr_runtime_state"):
                        self._class_attr_runtime_state = {}
                    if getattr(self, "_class_attr_mutation_in_loop_depth", 0):
                        state = "unknown"
                    else:
                        state = "live"
                    self._class_attr_runtime_state[(info.name, target.name)] = state
                    return
            if (
                self.current_class is not None
                and target.obj.ident == "cls"
                and self.current_method_kind == "classmethod"
            ):
                cls_obj = self._emit_expr(target.obj)
                value_obj = marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    value,
                    value_ty,
                )
                status = self.builder.call(
                    self.runtime["py_obj_setattr"],
                    [cls_obj, self._attr_name_ptr(runtime_attr_name), value_obj],
                    name=self._fresh(f"cls.setattr.{target.name}.rc"),
                )
                self._emit_attribute_error_if_status_failed(
                    status,
                    target.name,
                    target.span,
                    release_on_error,
                )
                return
            builtin_module = self._native_builtin_module_for_name(target.obj.ident)
            native_module = self._native_module_for_name(target.obj.ident)
            shared_module = self._shared_module_variable(target)
            if shared_module is not None:
                native_module = shared_module
                builtin_module = None
            if builtin_module is not None:
                value_obj = marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    value,
                    value_ty,
                )
                if builtin_module == "sys" and target.name in SYS_ASSIGNABLE_STREAMS:
                    # print and every module of the program read these names,
                    # so the runtime keeps them, not this module.
                    self.builder.call(
                        self.runtime["py_sys_stream_set"],
                        [ir.Constant(_I64, SYS_ASSIGNABLE_STREAMS.index(target.name)), value_obj],
                    )
                    self._emit_post_call_err_check(target.span, release_on_error=release_on_error)
                    return
                if builtin_module == "sys" and target.name in SYS_ASSIGNABLE_LISTS:
                    # One list for the whole program, as the streams are.
                    self.builder.call(self.runtime["py_sys_" + target.name + "_set"], [value_obj])
                    self._emit_post_call_err_check(target.span, release_on_error=release_on_error)
                    return
                gv = self._native_module_attr_global(builtin_module, target.name)
                old_value = self.builder.load(
                    gv,
                    name=self._fresh(f"modattr.{target.name}.old"),
                )
                self.builder.call(
                    self.runtime["pcc_gc_store_root"],
                    [
                        self._as_gc_ptr(
                            gv,
                            name=self._fresh(f"modattr.{target.name}.slot"),
                        ),
                        value_obj,
                    ],
                )
                return
            if native_module is not None:
                info = (self._native_module_exports or {}).get(native_module, {}).get(target.name)
                kind = info.get("kind") if info is not None else None
                if kind not in ("module_global", "constant"):
                    raise NotImplementedError(
                        "compiled module attribute assignment requires a value export: "
                        + native_module + "." + target.name
                    )
                if kind == "constant" and not info.get("has_module_storage"):
                    raise NotImplementedError(
                        "compiled module constant has no provider storage metadata: "
                        + native_module + "." + target.name
                    )
                declared_ty = decode_type(info.get("value_ty", ("dyn",))) or DynType(name="dyn")
                if isinstance(declared_ty, IntType):
                    if "box_int_abi" not in info:
                        raise NotImplementedError("compiled module integer storage ABI is unknown")
                    storage_ty = self._abi_ir_type(declared_ty, box_int_abi=bool(info["box_int_abi"]))
                elif self._is_object(declared_ty):
                    storage_ty = ir.IntType(8).as_pointer()
                else:
                    storage_ty = self._storage_ir_type(declared_ty)
                if not isinstance(storage_ty, ir.PointerType):
                    raise NotImplementedError(
                        "compiled module attribute assignment to raw typed storage is not supported: "
                        + native_module + "." + target.name
                    )
                if info.get("storage_owner") != "managed":
                    raise NotImplementedError(
                        "compiled module attribute mutation requires proven managed provider storage: "
                        + native_module + "." + target.name
                    )
                owning_module = info.get("owning_module", native_module)
                export_name = info.get("export_name", target.name)
                if owning_module != native_module or export_name != target.name:
                    raise NotImplementedError(
                        "compiled reexport attribute mutation needs binding-local storage metadata: "
                        + native_module + "." + target.name
                    )
                symbol = self._module_global_symbol_name(owning_module, export_name)
                gv = self.module.globals.get(symbol)
                if gv is None:
                    gv = ir.GlobalVariable(self.module, storage_ty, name=symbol)
                    gv.linkage = "external"
                elif not self._ir_type_matches(gv.value_type, storage_ty):
                    raise NotImplementedError("compiled module attribute storage ABI mismatch: " + symbol)
                value_obj = marshal.marshal_to_object(
                    self.builder,
                    self.module,
                    self.runtime,
                    value,
                    value_ty,
                )
                # Both RHS and displaced value need an owned keeper:
                # namespace publication allocates, and dropping the last old
                # reference may run a finalizer which reads both representations.
                new_root = self._enter_container_temp_root(value_obj, "module.attr.new")
                old_value = self.builder.load(gv, name=self._fresh("module.attr.old"))
                old_root = self._enter_container_temp_root(old_value, "module.attr.old")
                value_obj = self.builder.load(new_root, name=self._fresh("module.attr.new.live"))
                self.builder.call(
                    self.runtime["pcc_gc_store_root"],
                    [self._as_gc_ptr(gv, name=self._fresh("module.attr.slot")), value_obj],
                )
                self.builder.call(
                    self.runtime["py_module_attr_set"],
                    [self._pooled_cstr_ptr(native_module, ".pcc.attr.binding.module"),
                     self._attr_name_ptr(target.name), value_obj],
                    name=self._fresh("module.attr.publish"),
                )
                # Unregister in LIFO order while both keepers own their objects.
                # In threaded functions these entry slots stay registered
                # until the ordinary function epilogue; take clears the slot.
                persistent = self.current_func_def is not None and getattr(self, "_runtime_threads_enabled", False)
                if not persistent:
                    self._emit_gc_frame_leave_lifo_for_slot(old_root)
                    self._emit_gc_frame_leave_lifo_for_slot(new_root)
                new_owned = self.builder.call(
                    self.runtime["pcc_gc_take_slot"],
                    [self._as_gc_ptr(new_root)],
                    name=self._fresh("module.attr.new.take"),
                )
                self._gc_release(new_owned)
                if not isinstance(value.type, ir.PointerType):
                    self._gc_release(new_owned)
                # Publish has finished before either old owner is released.
                old_owned = self.builder.call(
                    self.runtime["pcc_gc_take_slot"],
                    [self._as_gc_ptr(old_root)],
                    name=self._fresh("module.attr.old.take"),
                )
                self._gc_release(old_owned)
                self._emit_post_call_err_check(target.span)
                return
        # Property setter fast path.
        if isinstance(target.obj, Name):
            hint = self.env_class_hint.get(target.obj.ident)
            if hint is not None:
                hint_info = self.class_lowering.classes.get(hint)
                in_init = (
                    self.current_func_def is not None
                    and self.current_func_def.name == "__init__"
                    and self.current_class is hint_info
                )
                if (
                    hint_info is not None
                    and hint_info.valueclass
                    and target.name in hint_info.field_names
                    and not in_init
                ):
                    self._emit_builtin_exception_and_branch(
                        "AttributeError",
                        "cannot assign to field",
                        target.span,
                    )
                    return
                info = self._resolve_property_setter_mro(hint, target.name)
                proven = self._receiver_class_is_proven(target.obj)
                if (
                    info is not None
                    and self._property_follows_receiver(target.obj, info, target.name, "setter")
                ) or (
                    info is None
                    and self._resolve_property_mro(hint, target.name) is not None
                ) or (
                    info is not None
                    and not self._property_accessor_takes_protocol_args(
                        info, target.name, "setter", info.property_setters[target.name],
                    )
                ):
                    # Another class than the hinted one stores in its own way.
                    # Imported class metadata can retain a getter without its
                    # setter. That is not proof that the live descriptor is
                    # read-only. Let the runtime select the setter (including
                    # its other parameters) or report a real missing setter.
                    obj_val = self._emit_expr(target.obj)
                    value_obj = marshal.marshal_to_object(
                        self.builder,
                        self.module,
                        self.runtime,
                        value,
                        value_ty,
                    )
                    status = self.builder.call(
                        self.runtime["py_obj_setattr"],
                        [obj_val, self._attr_name_ptr(runtime_attr_name), value_obj],
                        name=self._fresh(f"prop.setattr.{target.name}.rc"),
                    )
                    self._emit_attribute_error_if_status_failed(
                        status,
                        target.name,
                        target.span,
                        release_on_error,
                    )
                    return
                if info is not None:
                    setter_fn = info.property_setters[target.name]
                    obj_val = self._emit_expr(target.obj)
                    if len(setter_fn.args) >= 2:
                        param_ty = setter_fn.args[1].type
                        if isinstance(param_ty, ir.IntType) and param_ty.width == 64:
                            value = self._coerce(value, value_ty, IntType(name="int"))
                        elif isinstance(param_ty, ir.DoubleType):
                            value = self._to_double(value, value_ty)
                        elif isinstance(param_ty, ir.PointerType):
                            value = marshal.marshal_to_object(
                                self.builder,
                                self.module,
                                self.runtime,
                                value,
                                value_ty,
                            )
                    self._call_user(setter_fn, [obj_val, value], "")
                    return
                data_descr = self._class_attr_descriptor_class(
                    hint,
                    target.name,
                )
                if data_descr is not None:
                    _owner_info, desc_info = data_descr
                    if "__set__" in desc_info.methods and proven:
                        obj_val = self._emit_expr(target.obj)
                        value_obj = marshal.marshal_to_object(
                            self.builder,
                            self.module,
                            self.runtime,
                            value,
                            value_ty,
                        )
                        if self._emit_data_descriptor_set(
                            hint,
                            target.name,
                            obj_val,
                            value_obj,
                        ):
                            return

        current_class = self.current_class
        if (
            current_class is not None
            and isinstance(target.obj, Name)
            and target.obj.ident == "self"
            and self._receiver_class_is_proven(target.obj)
        ):
            receiver_class_name = self._self_receiver_class_name()
            receiver_info = None
            if receiver_class_name is not None:
                receiver_info = self.class_lowering.classes.get(receiver_class_name)
            if receiver_info is None:
                receiver_info = current_class
            in_init = (
                self.current_func_def is not None
                and self.current_func_def.name == "__init__"
            )
            if (
                receiver_info.valueclass
                and target.name in receiver_info.field_names
                and not in_init
            ):
                self._emit_builtin_exception_and_branch(
                    "AttributeError",
                    "cannot assign to field",
                    target.span,
                )
                return
            self_val = self.builder.load(self.env["self"][0], name=self._fresh("self"))
            value = marshal.marshal_to_object(
                self.builder,
                self.module,
                self.runtime,
                value,
                value_ty,
            )
            if self._class_has_property(
                receiver_info.name, target.name,
            ) or self._class_value_may_be_data_descriptor(receiver_info.name, target.name):
                # A data descriptor's setter (or a property's missing-setter
                # error) runs even though the store also declared a
                # same-named field.
                through_object = (
                    not receiver_info.valueclass
                    and self.class_lowering.is_generated_init_store(receiver_info, target.name)
                )
                status = self.builder.call(
                    self.runtime["py_obj_generic_setattr" if through_object else "py_obj_setattr"],
                    [self_val, self._attr_name_ptr(runtime_attr_name), value],
                    name=self._fresh(f"self.prop.setattr.{target.name}.rc"),
                )
                self._emit_attribute_error_if_status_failed(
                    status,
                    target.name,
                    target.span,
                    release_on_error,
                )
                return
            status, by_name = self.class_lowering.emit_self_attr_store(
                receiver_info, target.name, self_val, value
            )
            if by_name:
                self._emit_attribute_error_if_status_failed(
                    status,
                    target.name,
                    target.span,
                    release_on_error,
                )
            elif status is not None:
                self._emit_post_call_err_check(
                    target.span, release_on_error=release_on_error, error_status=status,
                )
            return
        obj = self._emit_expr(target.obj)
        name_ptr = self._attr_name_ptr(runtime_attr_name)
        class_object_hint = None
        if isinstance(target.obj, Name):
            class_object_hint = getattr(self, "env_class_object_hint", {}).get(
                target.obj.ident
            )
        if obj in self._cpy_values or (
            isinstance(target.obj, Name)
            and self._cpy_env_flags.get(
                target.obj.ident,
                False,
            )
        ):
            cpy_value, owned = self._marshal_to_cpython(value, value_ty)
            self.builder.call(
                self.runtime["py_cpy_setattr"], [obj, name_ptr, cpy_value]
            )
            if owned:
                self.builder.call(self.runtime["py_cpy_decref"], [cpy_value])
            return
        value = marshal.marshal_to_object(
            self.builder,
            self.module,
            self.runtime,
            value,
            value_ty,
        )
        slot_index = self._typed_instance_field_slot(target)
        if slot_index is not None:
            # The expected class keeps the field in a slot and no class in its
            # MRO overrides __setattr__. Another object can still be here, so
            # the runtime stores to the slot only after it has checked the
            # receiver's own class, and otherwise as py_obj_setattr does.
            setter = "py_obj_set_declared_field"
        else:
            setter = "py_obj_setattr"
        status = self.builder.call(
            self.runtime[setter],
            [obj, name_ptr, value],
            name=self._fresh(f"setattr.{target.name}.rc"),
        )
        self._emit_attribute_error_if_status_failed(
            status,
            target.name,
            target.span,
            release_on_error,
        )
        if (
            class_object_hint is not None
            and hasattr(self, "class_lowering")
            and class_object_hint in self.class_lowering.classes
        ):
            if not hasattr(self, "_class_attr_runtime_state"):
                self._class_attr_runtime_state = {}
            state = (
                "unknown"
                if getattr(self, "_class_attr_mutation_in_loop_depth", 0)
                else "live"
            )
            info = self.class_lowering.classes[class_object_hint]
            self._class_attr_runtime_state[(info.name, runtime_attr_name)] = state

    def _emit_attr_store(self, target: Attr, value_expr: Expr) -> None:
        if rooted_attribute_store(self, target):
            value_root = self._emit_slot_call_operand(value_expr, "attribute.store.value")
            previous = self._current_try_err_block()
            error = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            self._try_err_block = self._slot_call_cleanup_block((value_root,), error)
            self._cpy_operand_cleanup_block = self._try_err_block
            try:
                emit_rooted_attribute_store(self, target, value_root)
                self._release_slot_call_roots((value_root,))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
            return
        if (isinstance(target.obj, Name) and hasattr(self, "class_lowering")
                and self._names_class(target.obj.ident)):
            info = self.class_lowering.classes[target.obj.ident]
            if self.class_lowering.uses_live_class_attribute(info, target.name, value_expr.ty):
                self.class_lowering.emit_live_class_attribute_store(target, value_expr, info)
                return
        if (
            isinstance(target.obj, Name)
            and self._native_module_for_name(target.obj.ident) is not None
            and self._expr_returns_unsafe_raw_pointer(value_expr)
        ):
            raise NotImplementedError(
                "compiled module attribute assignment cannot store an unsafe raw pointer as a Python object"
            )
        prefer_native_callable = (
            isinstance(value_expr, Name) and value_expr.ident in self.functions
        )
        if prefer_native_callable:
            old_prefer_native = self._prefer_native_callable_values
            self._prefer_native_callable_values = True
            try:
                value = self._emit_expr(value_expr)
            finally:
                self._prefer_native_callable_values = old_prefer_native
        else:
            valueclass_payload = self._maybe_emit_valueclass_constructor_payload(
                value_expr.ty,
                value_expr,
            )
            if valueclass_payload is not None:
                boxed_valueclass = self._emit_valueclass_payload_to_object(
                    valueclass_payload,
                    value_expr.ty,
                    consume_fields=True,
                )
                if boxed_valueclass is not None:
                    self._emit_attr_store_value(
                        target,
                        boxed_valueclass,
                        DynType(name="dyn"),
                        (boxed_valueclass,),
                    )
                    self._gc_release(
                        boxed_valueclass,
                        self._release_expr_label("owned", value_expr),
                    )
                    return
            if self._int_expr_needs_exact_object_boundary(value_expr):
                # The field holds an object: an int of any size stays one.
                value = self._emit_exact_int_operand_object(value_expr)
            elif isinstance(target.ty, (IntType, FloatType, BoolType)):
                value = self._emit_expr(value_expr)
            else:
                value = self._emit_expr_keeping_object(value_expr)
        if (
            self._is_valueclass_payload_type(value_expr.ty)
            and not isinstance(value.type, ir.PointerType)
        ):
            # A conditional, local or native call can produce the same typed
            # payload as a constructor. Box from that producer's ownership
            # record, never infer a class from the aggregate's field layout.
            root = self._new_slot_call_root("attribute.store.payload")
            previous = self._current_try_err_block()
            error = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            root_cleanup = self._slot_call_cleanup_block((root,), error)
            self._try_err_block = root_cleanup
            self._cpy_operand_cleanup_block = root_cleanup
            try:
                boxed_payload = self._emit_valueclass_payload_to_object(
                    value, value_expr.ty, result_slot=root,
                )
                if boxed_payload is None:
                    raise L1CodegenError("attribute payload boxing did not publish a value")
                # Only the published root is authoritative from this point.
                # Do not reuse the pre-boxing aggregate across safepoints.
                # One collector: an address lease is token 0 and its release answers 0.
                token = ir.Constant(ir.IntType(64), 0)
                self._slot_call_check_status(token, "attribute payload lease", target.span)
                leased_cleanup = self._slot_call_cleanup_block(
                    (root,), error, ((root, token),),
                )
                self._try_err_block = leased_cleanup
                self._cpy_operand_cleanup_block = leased_cleanup
                boxed = self.builder.load(root, name=self._fresh("attribute.store.payload.current"))
                self._emit_attr_store_value(target, boxed, DynType(name="dyn"))
                self._emit_post_call_err_check(target.span)
                # One collector: an address lease is token 0 and its release answers 0.
                released = ir.Constant(ir.IntType(64), 0)
                # A negative release status leaves the token outstanding.
                # Keep lease cleanup until the success edge has checked it.
                self._slot_call_check_status(released, "attribute payload lease release", target.span)
                self._try_err_block = root_cleanup
                self._cpy_operand_cleanup_block = root_cleanup
                self._release_slot_call_roots((root,))
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
            return
        if (
            not isinstance(value.type, ir.PointerType)
            and isinstance(value_expr.ty, (FloatType, IntType))
            and not (
                isinstance(target.obj, Name)
                and self._native_module_for_name(target.obj.ident) is not None
            )
        ):
            # The store keeps its own reference, so the box ends here.
            value = self._note_scalar_box(value, marshal.marshal_to_object(
                self.builder, self.module, self.runtime, value, value_expr.ty,
            ))
        self._emit_attr_store_value(
            target, value, value_expr.ty,
            (value,) if self._owned_release_needed(value, value_expr) else (),
        )
        self._gc_release_if_owned(value, value_expr)
