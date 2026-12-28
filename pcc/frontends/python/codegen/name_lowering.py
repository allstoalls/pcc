"""Name expression lowering helpers for L1CodeGen."""

from __future__ import annotations

import os
from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.builtin_function_values import (
    BUILTIN_HELPER_PREFIX,
    BUILTIN_VALUE_PREFIX,
    SITE_BUILTIN_NAMES,
    SYS_EXIT_VALUE,
    builtin_call_needs_wrapper,
    builtin_function_value_name_exists,
    builtin_function_value_names,
)
from pcc.frontends.python.py_ast import BoolType, ByteArrayType, BytesType, Call, ClassType, ComplexType, DictType, DynType, FloatType, IntType, ListType, MemoryViewType, Name, NoneType, StrLit, StrType, TupleType, Type
from pcc.frontends.python.codegen.builtin_exceptions import BUILTIN_EXC_TAG as _BUILTIN_EXC_TAG
from pcc.frontends.python.codegen.builtin_exceptions import builtin_name_uses_module_lookup, is_builtin_name
from pcc.frontends.python.codegen.builtin_exceptions import BUILTIN_CLASS_KINDS
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.replaced_builtins import live_name
from pcc.frontends.python.codegen.freestanding_abi_constants import (
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CLASS,
    PY_TYPE_CLASSMETHOD,
    PY_TYPE_COMPLEX,
    PY_TYPE_DICT,
    PY_TYPE_FLOAT,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_PROPERTY,
    PY_TYPE_SET,
    PY_TYPE_STATICMETHOD,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
)
from pcc.frontends.python.codegen.code_descriptors import main_module_runs_by_name
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.codegen.local_bound_lowering import check_local_bound
from pcc.frontends.python.codegen.cpy_import_state import live_import_name_slot
from pcc.frontends.python.codegen.native_os import native_os_descriptor_constant

_I1 = ir.IntType(1)
_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_DOUBLE = ir.DoubleType()
_CSTR = _I8.as_pointer()
_MODULE_ATTR_SITE_WORDS = 3  # PccModuleAttrSite in py_runtime.h
_CPY_BUILTIN_TYPE_NAMES = frozenset(
    {
        "int",
        "str",
        "list",
        "dict",
        "tuple",
        "float",
        "bool",
        "bytes",
        "bytearray",
        "set",
        "frozenset",
        "complex",
        "memoryview",
        "object",
        "type",
        "Exception",
        "BaseException",
    }
)
_NATIVE_BUILTIN_CALLABLE_NAMES = frozenset(
    {
        "staticmethod",
        "classmethod",
        "property",
        "abs",
        "bool",
        "bytes",
        "bytearray",
        "chr",
        "complex",
        "dict",
        "float",
        "id",
        "int",
        "isinstance",
        "iter",
        "list",
        "memoryview",
        "object",
        "range",
        "repr",
        "set",
        "frozenset",
        "str",
        "tuple",
        "type",
    }
)


def _is_nested_hoist_collision_name(name: str, direct_hoist: str) -> bool:
    prefix = f"{direct_hoist}_"
    if not name.startswith(prefix):
        return False
    suffix = name[len(prefix) :]
    return suffix.isdigit()


def builtin_type_value_tag(name: str):
    """Class tag used by native bare names, imports and module attributes."""
    builtin_tags = {
        "staticmethod": PY_TYPE_STATICMETHOD,
        "classmethod": PY_TYPE_CLASSMETHOD,
        "property": PY_TYPE_PROPERTY,
        "bool": PY_TYPE_BOOL,
        "int": PY_TYPE_INT,
        "float": PY_TYPE_FLOAT,
        "str": PY_TYPE_STR,
        "list": PY_TYPE_LIST,
        "dict": PY_TYPE_DICT,
        "set": PY_TYPE_SET,
        # frozenset shares the set tag; py_builtin_type_for_tag names
        # its class -6.
        "frozenset": -6,
        "tuple": PY_TYPE_TUPLE,
        "bytes": PY_TYPE_BYTES,
        "bytearray": PY_TYPE_BYTEARRAY,
        "memoryview": PY_TYPE_MEMORYVIEW,
        "complex": PY_TYPE_COMPLEX,
        # The class of classes, the same object type(cls) returns.
        "type": PY_TYPE_CLASS,
        # ``py_builtin_type_for_tag`` maps unknown tags to the runtime's
        # canonical object class. There is deliberately no object-instance
        # tag in the object header enum: ordinary instances carry their
        # concrete user class.
        "object": -1,
    }
    return builtin_tags.get(name)


def check_class_bound(host, expr) -> None:
    """Raise NameError when the module class ``expr`` names is not made yet,
    or its class statement failed. Only a name that may be read then
    (module_unbound_reads.py) is checked."""
    if expr.ident not in getattr(host, "_module_unbound_classes", ()) or expr.ident in host.env:
        return
    info = host.class_lowering.classes.get(expr.ident)
    if info is None or info.owning_module:
        return
    current = host.builder.load(info.global_var, name=host._fresh("class.bound"))
    unbound = host.current_function.append_basic_block(name=host._fresh("class.unbound"))
    bound = host.current_function.append_basic_block(name=host._fresh("class.bound.ok"))
    host.builder.cbranch(
        host.builder.icmp_unsigned("==", current, ir.Constant(current.type, None)), unbound, bound)
    host.builder.position_at_end(unbound)
    host._emit_builtin_exception_and_branch(
        "NameError", "name '" + expr.ident + "' is not defined", expr.span, about=expr.ident)
    host.builder.position_at_end(bound)


class NameLoweringMixin:
    def _emit_module_attr_get(
        self, module_name: str, attr_name: str, module_name_ptr, attr_name_ptr, name: str = "",
    ) -> ir.Value:
        """A NEW reference to ``module_name``'s current binding of ``attr_name``, or NULL.

        A plain identifier reads through a static cell of this compiled
        module, one per (module, name). py_module_attr_get_site_indexed resolves the
        namespace and the name's key on the first read and reuses them,
        instead of hashing and comparing both names' bytes at every read.
        The binding itself is read on every call. Other names (a getattr
        literal need not be an identifier) take py_module_attr_get, and so
        do non-ASCII names, which an unquoted IR symbol cannot carry.
        """
        if not (attr_name.isascii() and attr_name.isidentifier()
                and module_name.isascii() and module_name.replace(".", "_").isidentifier()):
            return self.builder.call(
                self.runtime["py_module_attr_get"], [module_name_ptr, attr_name_ptr], name=name,
            )
        # An identifier has no dot, so the last component names the attribute.
        symbol = ".pcc.module.attr.site." + module_name + "." + attr_name
        cell = self.module.globals.get(symbol)
        if cell is None:
            cell = ir.GlobalVariable(self.module, ir.ArrayType(_I64, _MODULE_ATTR_SITE_WORDS), name=symbol)
            cell.linkage = "internal"
        return self.builder.call(
            self.runtime["py_module_attr_get_site_indexed"],
            [self.builder.bitcast(cell, _CSTR), module_name_ptr, attr_name_ptr],
            name=name,
        )

    def _emit_owned_namespace_runtime_value(self, runtime_name, arguments, expr=None):
        """Publish a native namespace API's NEW reference before any check."""
        sink = self._slot_call_result_sink(expr) if expr is not None else None
        output = sink
        if output is None:
            output = self._new_slot_call_root("namespace.value")
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = () if sink is not None else (output,)
        self._try_err_block = self._slot_call_cleanup_block(roots, target)
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            descriptor_name = {
                "py_os_open_function": "open", "py_os_close_function": "close",
                "py_file_fdopen_function": "fdopen", "py_os_mkdir_function": "mkdir",
                "py_os_pwrite_function": "pwrite", "py_os_ftruncate_function": "ftruncate",
            }.get(runtime_name)
            span = expr.span if expr is not None else None
            if descriptor_name is not None and "os" in getattr(self, "_sibling_module_inits", ()):
                value = self._emit_module_attr_get(
                    "os",
                    descriptor_name,
                    self._pooled_cstr_ptr("os", ".owned.module.os"),
                    self._attr_name_ptr(descriptor_name),
                    self._fresh("owned.module.member.current"),
                )
                self._publish_slot_call_owned(output, value, label="owned module member")
                self._emit_attribute_error_if_null(
                    self.builder.load(output), descriptor_name, span,
                )
            else:
                self._slot_call_runtime_call(
                    runtime_name, (), result_slot=output, suffix_args=arguments, span=span,
                )
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            return self.builder.load(output, name=self._fresh("namespace.value.current"))
        return self._take_slot_call_root(output)

    def _emit_abc_value(self, qualified, expr):
        """The runtime owns ABC, its metaclass and abc's functions, not an abc
        provider.

        A class statement recognizes a method's abstractmethod itself.
        """
        if qualified == "abc.ABC":
            return self._emit_owned_namespace_runtime_value("py_abc_class", (), expr)
        if qualified == "abc.ABCMeta":
            return self._emit_owned_namespace_runtime_value("py_abc_metaclass", (), expr)
        return self._emit_owned_namespace_runtime_value(
            "py_abc_member", (self._attr_name_ptr(qualified[4:]),), expr,
        )

    def _emit_owned_builtin_exception_class(self, tag, expr=None):
        """Copy a canonical class from its mapped cache into a real owner."""
        sink = self._slot_call_result_sink(expr) if expr is not None else None
        output = sink
        if output is None:
            output = self._new_slot_call_root("builtin.exception.class")
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = () if sink is not None else (output,)
        self._try_err_block = self._slot_call_cleanup_block(roots, target)
        self._cpy_operand_cleanup_block = self._try_err_block
        span = expr.span if expr is not None else None
        try:
            tag_value = ir.Constant(_I64, tag)
            # This initializes the canonical cache and returns a BORROWED
            # value. Never transport that raw value across another call.
            self.builder.call(self.runtime["py_exc_builtin_class"], [tag_value])
            self._emit_post_call_err_check(span)
            source = self.builder.call(
                self.runtime["py_subs_exc_cache_slot"], [tag_value],
                name=self._fresh("builtin.exception.cache.slot"),
            )
            # The cache is a mapped owning root. Copying from its physical
            # slot permits relocation while establishing the caller's owner.
            self._slot_call_copy_source(output, source, span=span)
            self._slot_call_note_published(output)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            return self.builder.load(output, name=self._fresh("builtin.exception.class.current"))
        return self._take_slot_call_root(output)

    def _name_returns_native_builtin_callable_value(self, name: str) -> bool:
        value = self._native_builtin_value_for_name(name)
        if value is not None and value.startswith("builtins."):
            canonical = value[len("builtins."):]
            return (canonical in _NATIVE_BUILTIN_CALLABLE_NAMES
                    or self._builtin_function_wrapper(canonical) is not None)
        # Native builtin spelling is a fallback after actual local/global
        # bindings. Imported aliases were resolved above; an ordinary module
        # value or function with the same spelling keeps its own identity.
        if name in self.env or name in self._module_globals or name in self.functions:
            return False
        return (name in _NATIVE_BUILTIN_CALLABLE_NAMES
                or self._builtin_function_wrapper(name) is not None)

    def _builtin_function_wrapper(self, name: str):
        """The injected Python wrapper of builtin function ``name``, if any."""
        if name not in builtin_function_value_names():
            return None
        return self.functions.get(BUILTIN_VALUE_PREFIX + name)

    def _builtin_call_takes_wrapper(self, expr, name: str) -> bool:
        """A call of the unshadowed builtin ``name`` its direct lowering does
        not parse (a * or ** argument, a keyword it does not take): the call
        goes through the builtin's Python wrapper, CPython's own parsing.
        The wrappers themselves call builtins directly."""
        if not builtin_function_value_name_exists(name):
            return False
        if self.functions.get(BUILTIN_VALUE_PREFIX + name) is None:
            return False
        if name in self.env or name in self._module_globals or name in self.functions:
            return False
        current = self.current_func_def
        if current is not None and current.name.startswith(BUILTIN_HELPER_PREFIX):
            return False
        return builtin_call_needs_wrapper(name, expr)

    def _loop_builtin_root(self, name):
        """Borrow a published builtin for the lifetime of an ordinary call.

        The runtime's registered builtin dictionary owns its winners and
        never replaces them. A module's candidate can lose publication, so
        only remember the returned object. Keep the slot private to this
        activation and out of Python's locals and suspended frames.
        """
        if (not self.loop_stack or self.current_func_def is None or self._runtime_port_module
                or self._suppress_implicit_gc_roots or self._generator_ctx_stack
                or self.current_func_def.is_async or self._async_body_depth):
            return None
        label = ".builtin.published." + name
        for key, slot in self._fn_gc_root_slot_registry.get(self.current_function.name, ()):
            if key == label:
                return slot
        slot = self._alloca_in_entry(_CSTR, name=label, init_null=True)
        self._ensure_borrowed_local_gc_root(label, slot, _CSTR)
        return slot

    def _emit_builtin_function_value(self, name, wrapper, expr=None, module=None):
        """Publish the process-wide builtin function object for ``name``.

        The module's wrapper becomes a candidate function object (cached per
        module like any module-level def); the runtime keeps the first one
        published under ``name`` and flags it as a builtin, so every module
        reads the same object.
        """
        sink = self._slot_call_result_sink(expr) if expr is not None else None
        output = sink if sink is not None else self._new_slot_call_root("builtin.function.value")
        cache = self._loop_builtin_root(name) if module is None else None
        if cache is not None:
            cached = self.builder.call(
                self.runtime["pcc_gc_load_borrowed_ptr"],
                [ir.Constant(_CSTR, None), self._as_gc_ptr(cache)],
                name=self._fresh("builtin.cached"),
            )
            missing = self.builder.icmp_unsigned("==", cached, ir.Constant(_CSTR, None))
            publish = self.current_function.append_basic_block(self._fresh("builtin.publish"))
            reuse = self.current_function.append_basic_block(self._fresh("builtin.reuse"))
            ready = self.current_function.append_basic_block(self._fresh("builtin.ready"))
            self.builder.cbranch(missing, publish, reuse)
            self.builder.position_at_end(reuse)
            self.builder.call(self.runtime["py_incref"], [cached])
            self._publish_slot_call_owned(output, cached, label="published builtin")
            self.builder.branch(ready)
            self.builder.position_at_end(publish)
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = [] if sink is not None else [output]
        candidate = self._new_slot_call_root("builtin.function.candidate")
        roots.append(candidate)
        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        span = expr.span if expr is not None else None
        try:
            # The wrapper def: __pcc_builtin_value_len, or for another
            # module's function __pcc_builtin_value_sys_exit.
            symbol = BUILTIN_VALUE_PREFIX + (name if module is None else module + "_" + name)
            value = self._emit_native_func_value(name, symbol, wrapper, (), symbol)
            self._publish_slot_call_owned(candidate, value, label="builtin function candidate")
            if module is None:
                self._slot_call_runtime_call(
                    "py_builtin_function_publish", (candidate,), result_slot=output,
                    suffix_args=(self._pooled_cstr_ptr(name, ".builtin.function.name"),), span=span,
                )
            else:
                # A builtin function of another module (sys.exit): its own
                # __module__, cached under its qualified name.
                self._slot_call_runtime_call(
                    "py_builtin_function_publish_in", (candidate,), result_slot=output,
                    suffix_args=(
                        self._pooled_cstr_ptr(module, ".builtin.function.module"),
                        self._pooled_cstr_ptr(name, ".builtin.function.name"),
                        self._pooled_cstr_ptr(module + "." + name, ".builtin.function.key"),
                    ),
                    span=span,
                )
            self._release_slot_call_roots((candidate,))
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if cache is not None:
            self.builder.store(self.builder.load(output), cache)
            self.builder.branch(ready)
            self.builder.position_at_end(ready)
        if sink is not None:
            return self.builder.load(output, name=self._fresh("builtin.function.current"))
        return self._take_slot_call_root(output)

    def _emit_native_builtin_callable_type_error(
        self,
        builder: ir.IRBuilder,
        message: str,
        name: str,
        suffix: str,
    ) -> None:
        zero = ir.Constant(_I32, 0)
        gv = self._cstr_global(message, f".builtin.{name}.{suffix}.type_error")
        msg_ptr = builder.gep(gv, [zero, zero], inbounds=True)
        exc = builder.call(
            self.runtime["py_exc_new"],
            [ir.Constant(_I64, 3), msg_ptr],
            name=f"{name}.type_error",
        )
        builder.call(self.runtime["py_raise"], [exc])
        builder.ret(ir.Constant(_CSTR, None))

    def _emit_native_builtin_callable_value(self, name: str, expr=None) -> Optional[ir.Value]:
        builtin_value = self._native_builtin_value_for_name(name)
        canonical_names = {
            "builtins.staticmethod": "staticmethod",
            "builtins.classmethod": "classmethod",
            "builtins.property": "property",
            "builtins.bool": "bool",
            "builtins.bytes": "bytes",
            "builtins.bytearray": "bytearray",
            "builtins.complex": "complex",
            "builtins.dict": "dict",
            "builtins.float": "float",
            "builtins.int": "int",
            "builtins.list": "list",
            "builtins.memoryview": "memoryview",
            "builtins.object": "object",
            "builtins.range": "range",
            "builtins.set": "set",
            "builtins.frozenset": "frozenset",
            "builtins.str": "str",
            "builtins.tuple": "tuple",
            "builtins.type": "type",
        }
        canonical_name = (name[len("builtins."):] if name.startswith("builtins.")
                          else canonical_names.get(builtin_value, name))
        if (builtin_value is not None and builtin_value.startswith("builtins.")
                and not name.startswith("builtins.")):
            canonical_name = builtin_value[len("builtins."):]
        wrapper = self._builtin_function_wrapper(canonical_name)
        if wrapper is not None:
            return self._emit_builtin_function_value(canonical_name, wrapper, expr)
        if canonical_name in _BUILTIN_EXC_TAG:
            return self._emit_owned_builtin_exception_class(_BUILTIN_EXC_TAG[canonical_name])
        if canonical_name not in _NATIVE_BUILTIN_CALLABLE_NAMES:
            return None
        if canonical_name == "range":
            # The class range itself (py_iter's range slot).
            range_cls = self.builder.call(
                self.runtime["py_iter_adapter_type"],
                [ir.Constant(_I64, BUILTIN_CLASS_KINDS["range"])],
                name=self._fresh("range.type.value"),
            )
            self._note_owned_object_value(range_cls)
            return range_cls
        tag = builtin_type_value_tag(canonical_name)
        if tag is not None:
            return self._emit_owned_namespace_runtime_value(
                "py_builtin_type_for_tag",
                (ir.Constant(_I64, tag),), expr,
            )
        if canonical_name == "abs":
            fn_obj = self.builder.call(
                self.runtime["py_builtin_function_value"],
                [self.runtime["py_builtin_abs_entry"], self._attr_name_ptr("abs")],
                name=self._fresh("abs.builtin.func"),
            )
            self._note_owned_object_value(fn_obj)
            return fn_obj
        if canonical_name in ("chr", "id", "isinstance", "iter", "repr"):
            name = canonical_name
            adapter_name = f"__pcc_builtin_callable_{name}"
            adapter = self.module.globals.get(adapter_name)
            if not isinstance(adapter, ir.Function):
                fnty = ir.FunctionType(_CSTR, [_CSTR, _CSTR])
                adapter = ir.Function(self.module, fnty, name=adapter_name)
                adapter.linkage = "internal"
                builder = ir.IRBuilder(adapter.append_basic_block("entry"))
                args_arg = adapter.args[1]
                argc = builder.call(
                    self.runtime["py_tuple_len"],
                    [args_arg],
                    name=f"{name}.argc",
                )
                expected = 2 if name == "isinstance" else 1
                is_valid = builder.icmp_signed(
                    "==",
                    argc,
                    ir.Constant(_I64, expected),
                    name=f"{name}.arity.ok",
                )
                ok_bb = adapter.append_basic_block("arity.ok")
                error_bb = adapter.append_basic_block("arity.error")
                builder.cbranch(is_valid, ok_bb, error_bb)

                builder.position_at_end(error_bb)
                self._emit_native_builtin_callable_type_error(
                    builder,
                    f"{name}() takes exactly {expected} argument"
                    + ("s" if expected != 1 else ""),
                    name,
                    "arity",
                )

                builder.position_at_end(ok_bb)
                arg0 = builder.call(
                    self.runtime["py_tuple_get"],
                    [args_arg, ir.Constant(_I64, 0)],
                    name=f"{name}.arg0",
                )
                if name == "chr":
                    codepoint = builder.call(
                        self.runtime["py_chr_codepoint"],
                        [arg0],
                        name="chr.index",
                    )
                    result = builder.call(
                        self.runtime["py_chr_from_i64"],
                        [codepoint],
                        name="chr.result",
                    )
                elif name == "id":
                    address = builder.call(
                        self.runtime["py_obj_id"], [arg0], name="id.address"
                    )
                    result = builder.call(
                        self.runtime["py_int_from_i64"],
                        [address],
                        name="id.result",
                    )
                elif name == "iter":
                    result = builder.call(
                        self.runtime["py_obj_iter"],
                        [arg0],
                        name="iter.result",
                    )
                elif name == "repr":
                    result = builder.call(
                        self.runtime["py_obj_repr"],
                        [arg0],
                        name="repr.result",
                    )
                else:
                    arg1 = builder.call(
                        self.runtime["py_tuple_get"],
                        [args_arg, ir.Constant(_I64, 1)],
                        name="isinstance.arg1",
                    )
                    bit = builder.call(
                        self.runtime["py_obj_isinstance"],
                        [arg0, arg1],
                        name="isinstance.bit",
                    )
                    result = builder.call(
                        self.runtime["py_bool_from_bit"],
                        [builder.trunc(bit, _I32)],
                        name="isinstance.result",
                    )
                    builder.call(self.runtime["py_decref"], [arg1])
                builder.call(self.runtime["py_decref"], [arg0])
                builder.ret(result)

            fn_obj = self.builder.call(
                self.runtime["py_builtin_function_value"],
                [adapter, self._attr_name_ptr(name)],
                name=self._fresh(f"{name}.builtin.func"),
            )
            self._note_owned_object_value(fn_obj)
            return fn_obj
        adapter_name = f"__pcc_builtin_callable_{name}"
        adapter = self.module.globals.get(adapter_name)
        if not isinstance(adapter, ir.Function):
            fnty = ir.FunctionType(_CSTR, [_CSTR, _CSTR])
            adapter = ir.Function(self.module, fnty, name=adapter_name)
            adapter.linkage = "internal"
            builder = ir.IRBuilder(adapter.append_basic_block("entry"))
            captures_arg, args_arg = adapter.args
            del captures_arg
            argc = builder.call(
                self.runtime["py_tuple_len"],
                [args_arg],
                name=f"{name}.argc",
            )
            no_args_bb = adapter.append_basic_block(f"{name}.no_args")
            one_arg_bb = adapter.append_basic_block(f"{name}.one_arg")
            too_many_bb = adapter.append_basic_block(f"{name}.too_many")
            has_no_args = builder.icmp_signed(
                "==",
                argc,
                ir.Constant(_I64, 0),
                name=f"{name}.argc0",
            )
            has_one_arg = builder.icmp_signed(
                "==",
                argc,
                ir.Constant(_I64, 1),
                name=f"{name}.argc1",
            )
            argc_check_bb = adapter.append_basic_block(f"{name}.argc_check")
            builder.cbranch(has_no_args, no_args_bb, argc_check_bb)

            builder.position_at_end(argc_check_bb)
            builder.cbranch(has_one_arg, one_arg_bb, too_many_bb)

            builder.position_at_end(no_args_bb)
            if name == "int":
                zero_obj = builder.call(
                    self.runtime["py_int_from_i64"],
                    [ir.Constant(_I64, 0)],
                    name="int.zero",
                )
                builder.ret(zero_obj)
            elif name == "float":
                zero_obj = builder.call(
                    self.runtime["py_float_from_f64"],
                    [ir.Constant(_DOUBLE, 0.0)],
                    name="float.zero",
                )
                builder.ret(zero_obj)
            else:
                empty_gv = self._cstr_global("", ".builtin.str.empty")
                empty_ptr = builder.gep(
                    empty_gv,
                    [ir.Constant(_I32, 0), ir.Constant(_I32, 0)],
                    inbounds=True,
                )
                empty = builder.call(
                    self.runtime["py_str_new"],
                    [empty_ptr, ir.Constant(_I64, 0)],
                    name="str.empty",
                )
                builder.ret(empty)

            builder.position_at_end(too_many_bb)
            self._emit_native_builtin_callable_type_error(
                builder,
                f"{name}() takes at most 1 argument",
                name,
                "arity",
            )

            builder.position_at_end(one_arg_bb)
            arg = builder.call(
                self.runtime["py_tuple_get"],
                [args_arg, ir.Constant(_I64, 0)],
                name=f"{name}.arg",
            )
            if name == "str":
                result = builder.call(
                    self.runtime["py_obj_str"],
                    [arg],
                    name="str.result",
                )
                builder.call(self.runtime["py_decref"], [arg])
                builder.ret(result)
            elif name == "float":
                value = builder.call(
                    self.runtime["py_float_value_of"],
                    [arg],
                    name="float.value",
                )
                builder.call(self.runtime["py_decref"], [arg])
                result = builder.call(
                    self.runtime["py_float_from_f64"],
                    [value],
                    name="float.result",
                )
                builder.ret(result)
            else:
                # ``int`` as a first-class callable: the one runtime owner
                # converts (exact floats, __int__/__index__, CPython's
                # TypeError).  This adapter had its own fptosi, which
                # saturated int(1e20), and a message without the type name.
                result = builder.call(
                    self.runtime["py_obj_as_int_object"],
                    [arg, ir.Constant(_I32, 10)],
                    name="int.result",
                )
                builder.call(self.runtime["py_decref"], [arg])
                builder.ret(result)

        fn_obj = self.builder.call(
            self.runtime["py_builtin_function_value"],
            [adapter, self._attr_name_ptr(name)],
            name=self._fresh(f"{name}.builtin.func"),
        )
        self._note_owned_object_value(fn_obj)
        return fn_obj

    def _static_runtime_type_name(self, ty: Type) -> Optional[str]:
        if isinstance(ty, StrType):
            return "str"
        if isinstance(ty, BytesType):
            return "bytes"
        if isinstance(ty, ByteArrayType):
            return "bytearray"
        if isinstance(ty, MemoryViewType):
            return "memoryview"
        if isinstance(ty, BoolType):
            return "bool"
        if isinstance(ty, IntType):
            return "int"
        if isinstance(ty, FloatType):
            return "float"
        if isinstance(ty, ComplexType):
            return "complex"
        if isinstance(ty, ListType):
            return "list"
        if isinstance(ty, DictType):
            return "dict"
        if isinstance(ty, TupleType):
            return "tuple"
        if isinstance(ty, NoneType):
            return "NoneType"
        if isinstance(ty, ClassType):
            # Class types (including exceptions) are subclassable; their dynamic type at
            # runtime can differ from the static type. We return None so that
            # type(obj).__name__ resolves dynamically at run time.
            return None
        return None

    def _emit_owned_module_name_lookup(self, expr, builtin_fallback_tag=-1, builtin_fallback=False):
        """Read a live module binding into a NEW owner, preserving NameError.

        With ``builtin_fallback`` a missing binding reads the builtin of the
        same name instead (``_emit_builtin_name_value``), as CPython's
        global lookup does.
        """
        sink = self._slot_call_result_sink(expr)
        output = sink
        if output is None:
            output = self._new_slot_call_root("name.dynamic")
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        roots = () if sink is not None else (output,)
        self._try_err_block = self._slot_call_cleanup_block(roots, target)
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            self._emit_module_name_lookup_into(
                expr, output, builtin_fallback_tag, builtin_fallback,
            )
            if sink is not None:
                return self.builder.load(output, name=self._fresh("name.dynamic.current"))
            return self._take_slot_call_root(output)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_module_name_lookup_into(self, expr, output, builtin_fallback_tag=-1,
                                      builtin_fallback=False) -> None:
        """Publish the live module binding of ``expr.ident`` into ``output``.

        This is CPython's global lookup: a missing binding raises NameError,
        or with a builtin fallback reads the builtin of the same name. The
        caller owns ``output`` and has installed its cleanup block; the
        builder ends on the bound path.
        """
        module_name = self.ast_module.name or "__main__"
        live = live_name(expr.ident)
        if live:
            module_name = "builtins"
            expr = Name(expr.span, expr.ty, live)
            builtin_fallback = is_builtin_name(live)
        module_name_ptr = self._ptr_to_cstr(
            self._cstr_global(
                module_name,
                self._fresh(".name.module"),
            )
        )
        dynamic_value = self._emit_module_attr_get(
            module_name,
            expr.ident,
            module_name_ptr,
            self._pooled_cstr_ptr(expr.ident, ".name.dynamic.attr"),
            self._fresh(f"name.dynamic.{expr.ident}"),
        )
        self._publish_slot_call_owned(output, dynamic_value, label="module name lookup")
        dynamic_value = self.builder.load(output, name=self._fresh("name.dynamic.current"))
        missing = self.builder.icmp_signed(
            "==",
            dynamic_value,
            ir.Constant(_CSTR, None),
            name=self._fresh(f"name.dynamic.{expr.ident}.missing"),
        )
        err_bb = self.current_function.append_basic_block(
            name=self._fresh(f"name.dynamic.{expr.ident}.err")
        )
        ok_bb = self.current_function.append_basic_block(
            name=self._fresh(f"name.dynamic.{expr.ident}.ok")
        )
        self.builder.cbranch(missing, err_bb, ok_bb)

        self.builder.position_at_end(err_bb)
        if builtin_fallback_tag >= 0 or builtin_fallback:
            # A failed lookup must preserve its TLS exception. Only a
            # successful missing/deleted binding falls through to builtin.
            self._emit_post_call_err_check(expr.span)
            if not hasattr(self, "_slot_call_result_sinks"):
                self._slot_call_result_sinks = []
            self._slot_call_result_sinks.append((expr, output, False))
            published = False
            try:
                if builtin_fallback_tag >= 0:
                    self._emit_owned_builtin_exception_class(builtin_fallback_tag, expr)
                    published = True
                else:
                    value = self._emit_builtin_name_value(expr)
                    if value is None and not self._slot_call_result_sinks[-1][2]:
                        # A builtin function: its first-class value.
                        value = self._emit_native_builtin_callable_value(expr.ident, expr)
                    published = self._slot_call_result_sinks[-1][2]
                    if not published and value is not None:
                        # A builtin produced as a fresh call result.
                        self._publish_slot_call_owned(output, value, label="builtin fallback")
                        published = True
            finally:
                self._slot_call_result_sinks.pop()
            if published:
                self.builder.branch(ok_bb)
            else:
                # No native object stands for this builtin yet: the
                # unbound case raises where it runs instead of reading
                # a different object.
                self._emit_builtin_exception_and_branch(
                    "NotImplementedError",
                    "builtin " + repr(expr.ident) + " has no native value",
                    expr.span,
                )
            self.builder.position_at_end(ok_bb)
            return
        # The shared raise releases the exception after py_raise retains it.
        self._emit_builtin_exception_and_branch(
            "NameError",
            "name '" + expr.ident + "' is not defined",
            getattr(expr, "span", None),
            about=expr.ident,
        )
        self.builder.position_at_end(ok_bb)

    def _name_is_builtin_value(self, name: str) -> bool:
        """``_emit_builtin_name_value`` gives ``name`` its builtin meaning."""
        return (name in ("NotImplemented", "super", "slice") or name in BUILTIN_CLASS_KINDS
                or name in _BUILTIN_EXC_TAG or name in _CPY_BUILTIN_TYPE_NAMES
                or name in SITE_BUILTIN_NAMES
                and self.functions.get(BUILTIN_HELPER_PREFIX + "site") is not None)

    def _emit_builtin_name_value(self, expr: Name) -> Optional[ir.Value]:
        """The builtin object a name means when no binding shadows it."""
        if expr.ident == "NotImplemented":
            gv = declare_runtime_global(self.module, "py_NotImplemented")
            sink = self._slot_call_result_sink(expr)
            if sink is not None:
                # py_substrate defines this exact global as the immortal
                # singleton's physical pointer slot. Shadowed Names have
                # already taken the normal local/global source path.
                self._slot_call_copy_source(sink, gv, span=expr.span)
                self._slot_call_note_published(sink)
                return self.builder.load(sink, name=self._fresh("notimplemented.current"))
            return self.builder.load(gv, name=self._fresh("notimplemented"))
        if expr.ident == "super":
            # ``super`` is also a first-class built-in type object.  The
            # call-lowering path handles actual ``super(...)`` semantics;
            # value-position uses (for example copyreg's dispatch table)
            # need a stable, hashable native identity of their own.
            return self._emit_owned_namespace_runtime_value(
                "py_builtin_type_for_tag", (ir.Constant(_I64, -3),), expr)
        if expr.ident == "slice":
            # The class every slice is an instance of (immortal, made once).
            return self._emit_owned_namespace_runtime_value("py_slice_type", (), expr)
        if expr.ident in BUILTIN_CLASS_KINDS:
            # map, filter, zip, enumerate, reversed (lazy iterator classes)
            # and range.
            return self._emit_owned_namespace_runtime_value(
                "py_iter_adapter_type",
                (ir.Constant(_I64, BUILTIN_CLASS_KINDS[expr.ident]),), expr,
            )
        if expr.ident in _BUILTIN_EXC_TAG:
            # Exception classes are values too: packages capture them in
            # defaults (``ValueError=ValueError``), containers, and
            # aliases.  Reuse the runtime's cached native class object so
            # these value-position uses stay no-libpython and preserve
            # identity with exception matching/constructors.
            return self._emit_owned_builtin_exception_class(_BUILTIN_EXC_TAG[expr.ident], expr)
        # Built-in type names at value position (``isinstance(x,
        # int)`` already folds compile-time; this covers the
        # residual ``obj_type = int`` / ``self.ty = str`` uses).
        # pcc-native callable values must stay native; real type-object
        # identity/equality
        # cases are handled before name lowering by type-tag compare
        # fast paths.
        if expr.ident in _CPY_BUILTIN_TYPE_NAMES:
            native_callable = self._emit_native_builtin_callable_value(expr.ident, expr)
            if native_callable is not None:
                return native_callable
            return self._load_cpython_builtin(expr.ident)
        if (expr.ident in SITE_BUILTIN_NAMES
                and self.functions.get(BUILTIN_HELPER_PREFIX + "site") is not None):
            return self._emit_site_builtin_value(expr)
        return None

    def _emit_site_builtin_value(self, expr: Name) -> ir.Value:
        """``exit`` or ``quit``: the Quitter object CPython's site module
        puts in builtins, read from _sitebuiltins by the injected helper."""
        span = expr.span
        dyn = DynType(name="dyn")
        call = Call(
            span=span,
            ty=dyn,
            func=Name(span=span, ty=dyn, ident=BUILTIN_HELPER_PREFIX + "site"),
            args=(StrLit(span=span, ty=StrType(name="str"), value=expr.ident),),
            kwargs=(),
        )
        sink = self._slot_call_result_sink(expr)
        output = sink if sink is not None else self._new_slot_call_root("builtin.site")
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        self._try_err_block = self._slot_call_cleanup_block(() if sink is not None else (output,), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        if not hasattr(self, "_slot_call_result_sinks"):
            self._slot_call_result_sinks = []
        self._slot_call_result_sinks.append((call, output, False))
        try:
            value = self._emit_expr(call)
            if not self._slot_call_result_sinks[-1][2]:
                self._publish_slot_call_owned(output, value, label="site builtin")
        finally:
            self._slot_call_result_sinks.pop()
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy
        if sink is not None:
            self._slot_call_note_published(sink)
            return self.builder.load(sink, name=self._fresh("site.builtin.current"))
        return self._take_slot_call_root(output)

    def _emit_sys_exit_value(self, expr=None) -> Optional[ir.Value]:
        """``sys.exit`` as a value: the one builtin function of module sys
        whose wrapper the module injected (NEW), or None without one."""
        wrapper = self.functions.get(SYS_EXIT_VALUE)
        if wrapper is None:
            return None
        return self._emit_builtin_function_value("exit", wrapper, expr, module="sys")

    def _emit_ellipsis_literal(self, expr: Name) -> ir.Value:
        # py_substrate owns this exact physical singleton pointer slot. A
        # slot-call consumer copies from that authoritative source directly.
        gv = declare_runtime_global(self.module, "py_Ellipsis")
        sink = self._slot_call_result_sink(expr)
        if sink is not None:
            self._slot_call_copy_source(sink, gv, span=expr.span)
            self._slot_call_note_published(sink)
            return self.builder.load(sink, name=self._fresh("ellipsis.current"))
        return self.builder.load(gv, name=self._fresh("ellipsis"))

    def _emit_name(self, expr: Name) -> ir.Value:
        # Both parsers use this impossible identifier for literal syntax.
        # It cannot be shadowed by local, global or class namespace bindings.
        if expr.ident == "...":
            return self._emit_ellipsis_literal(expr)
        class_value = self._emit_class_namespace_name_root(expr, "class.name.value")
        if class_value is not None:
            return self._take_slot_call_root(class_value)
        check_local_bound(self, expr)
        if live_import_name_slot(self, expr.ident) is not None:
            return self._emit_owned_module_name_lookup(
                expr, builtin_fallback=builtin_name_uses_module_lookup(self, expr.ident))
        slot = self.env.get(expr.ident)
        if slot is None:
            # Method-body ``__class__`` is a compiler-created cell in
            # CPython. A module-scope class keeps it in its module cell;
            # function-local class methods capture theirs (a local binding).
            if expr.ident == "__class__":
                current_class = getattr(self, "current_class", None)
                if current_class is not None:
                    value, _owned = self.class_lowering.emit_defining_class(
                        current_class, expr.span,
                    )
                    return value
            # Module-level dunder that pcc can resolve at compile time.
            # The entry module matches CPython's ``python myscript.py``
            # behavior; sibling modules in a multi-file compile see their
            # own module name so ``if __name__ == "__main__":`` blocks
            # stay dead in them (they are only entry-skipped via
            # _skip_program_main, not omitted from codegen).
            if (expr.ident in ("__name__", "__file__", "__package__", "__path__")
                    and expr.ident in self._module_globals):
                # The module binds the name again (``__name__ = "datetime"``).
                return self._emit_owned_module_name_lookup(expr, builtin_fallback=False)
            if expr.ident == "__name__":
                if main_module_runs_by_name(self):
                    value = self.builder.call(self.runtime["py_main_module_name"], [], name=self._fresh("module.name"))
                    self._note_owned_object_value(value)
                    self._emit_post_call_err_check(expr.span)
                    return value
                if self._skip_program_main and self.ast_module.name:
                    return self._emit_str_literal(self.ast_module.name)
                return self._emit_str_literal("__main__")
            if expr.ident == "__file__":
                if not self._skip_program_main:
                    # The launcher determines whether this binding exists.
                    # Read the same object as globals() and __main__.__file__.
                    return self._emit_owned_module_name_lookup(expr, builtin_fallback=False)
                # Source spans retain the parser input path. Use the same
                # value published on the compiled module object so code inside
                # a module and ``module.__file__`` agree.
                source_filename = getattr(self, "_module_source_path", "") or ""
                if source_filename:
                    source_filename = os.path.abspath(source_filename)
                else:
                    for stmt in self.ast_module.body:
                        span = getattr(stmt, "span", None)
                        filename = getattr(span, "file", "")
                        if filename and not filename.startswith("<"):
                            source_filename = os.path.abspath(filename)
                            break
                if source_filename == "":
                    source_filename = (
                        (self.ast_module.name or "pcc_py_module") + ".py"
                    )
                return self._emit_str_literal(source_filename)
            if expr.ident == "__package__" and not self._skip_program_main:
                return self._emit_owned_namespace_runtime_value("py_main_module_package", (), expr)
            if expr.ident in ("__spec__", "__loader__"):
                return self._emit_owned_namespace_runtime_value(
                    "py_module_import_attribute",
                    (self._pooled_cstr_ptr(self.ast_module.name or "__main__", ".import.importer"),
                     self._attr_name_ptr(expr.ident)),
                    expr,
                )
            if expr.ident == "__package__":
                module_name = self.ast_module.name or ""
                source_filename = getattr(self, "_module_source_path", "") or ""
                if source_filename == "":
                    for stmt in self.ast_module.body:
                        span = getattr(stmt, "span", None)
                        filename = getattr(span, "file", "")
                        if filename and not filename.startswith("<"):
                            source_filename = filename
                            break
                if os.path.basename(source_filename) == "__init__.py":
                    return self._emit_str_literal(module_name)
                if "." in module_name:
                    return self._emit_str_literal(module_name.rsplit(".", 1)[0])
                return self._emit_str_literal("")
            if (expr.ident == "__path__" and self._skip_program_main and self.ast_module.name
                    and os.path.basename(getattr(self, "_module_source_path", "") or "") == "__init__.py"):
                return self._emit_owned_namespace_runtime_value(
                    "py_module_attr_get",
                    (self._pooled_cstr_ptr(self.ast_module.name, ".package.path.module"),
                     self._attr_name_ptr("__path__")),
                    expr,
                )
            if expr.ident == "__doc__":
                module_global = self._module_globals.get("__doc__")
                if module_global is not None:
                    return self.builder.load(
                        module_global[0],
                        name=self._fresh("__doc__"),
                    )
                imported = getattr(
                    self,
                    "_native_extension_module_env",
                    {},
                ).get("__doc__")
                if imported is not None:
                    return self.builder.load(
                        imported,
                        name=self._fresh("pcc.ext.__doc__"),
                    )
                if self.ast_module.docstring is None:
                    return self._emit_none_literal()
                return self._emit_str_literal(self.ast_module.docstring)
            if expr.ident in ("True", "False"):
                return ir.Constant(_I1, 1 if expr.ident == "True" else 0)
            if builtin_name_uses_module_lookup(self, expr.ident):
                # The module's own binding comes first; the builtin is read
                # only while that binding is unbound, as CPython's global
                # lookup does (``tuple = 1`` then ``tuple`` is 1).
                return self._emit_owned_module_name_lookup(expr, builtin_fallback=True)
            builtin = self._emit_builtin_name_value(expr)
            if builtin is not None:
                return builtin
            if self._name_returns_native_builtin_callable_value(expr.ident):
                native_callable = self._emit_native_builtin_callable_value(expr.ident, expr)
                if native_callable is not None:
                    return native_callable
            builtin_value = self._native_builtin_value_for_name(expr.ident)
            if builtin_value == "sys.exit":
                sys_exit = self._emit_sys_exit_value(expr)
                if sys_exit is not None:
                    return sys_exit
            if builtin_value is not None and builtin_value.startswith("abc."):
                return self._emit_abc_value(builtin_value, expr)
            if builtin_value in ("typing.Generic", "typing.Protocol", "typing.TypeVar"):
                return self._emit_typing_runtime_value(builtin_value, expr)
            if builtin_value in ("os.fdopen", "os.open", "os.close", "os.mkdir", "os.pwrite", "os.ftruncate"):
                provider = {"os.fdopen": "py_file_fdopen_function", "os.open": "py_os_open_function",
                            "os.close": "py_os_close_function", "os.mkdir": "py_os_mkdir_function",
                            "os.pwrite": "py_os_pwrite_function", "os.ftruncate": "py_os_ftruncate_function"}[builtin_value]
                return self._emit_owned_namespace_runtime_value(provider, (), expr)
            if builtin_value is not None and builtin_value.startswith("os.O_"):
                flag = native_os_descriptor_constant(builtin_value[3:], self._target_sys_platform_text(), self._target_machine_text())
                if flag is not None:
                    return self._emit_native_module_constant({"value_kind": "int", "value": flag})
            if builtin_value == "os.name":
                return self._emit_str_literal("nt" if self._target_sys_platform_text() == "win32" else "posix")
            if builtin_value == "os.sep":
                return self._emit_str_literal("\\" if self._target_sys_platform_text() == "win32" else "/")
            if builtin_value == "os.linesep":
                return self._emit_str_literal("\r\n" if self._target_sys_platform_text() == "win32" else "\n")
            if builtin_value == "os.altsep":
                return self._emit_str_literal("/") if self._target_sys_platform_text() == "win32" else self._emit_none_literal()
            if builtin_value == "os.pathsep":
                return self._emit_str_literal(";" if self._target_sys_platform_text() == "win32" else ":")
            if builtin_value in ("sys.prefix", "sys.base_prefix"):
                return self._emit_owned_namespace_runtime_value(
                    "py_sys_prefix_str",
                    (ir.Constant(_I64, 1 if builtin_value == "sys.base_prefix" else 0),),
                    expr,
                )
            if builtin_value == "pcc.optional_import_missing.None":
                return self._emit_none_literal()
            # Module-level constant? Emit a load of the global.
            module_globals = self._module_globals
            if expr.ident in module_globals:
                gv, _declared_ty = module_globals[expr.ident]
                # Names that can be unbound have a separate initialized bit;
                # ordinary globals keep a plain load with no added branch.
                if self._module_global_needs_bound_check(expr.ident):
                    self._emit_module_global_bound_check(expr.ident, expr)
                if self._is_valueclass_payload_type(_declared_ty) and isinstance(gv.value_type, ir.LiteralStructType):
                    return self._load_valueclass_payload(gv, _declared_ty, module_source=True)
                val = self.builder.load(
                    gv,
                    name=self._fresh(expr.ident),
                )
                if self._cpy_module_flags.get(expr.ident, False):
                    self._cpy_values.add(val)
                return val
            # User class reference at value position — load the class
            # global so ``ClassName.ATTR`` and similar look-ups work.
            if (
                hasattr(self, "class_lowering")
                and expr.ident in self.class_lowering.classes
            ):
                info = self.class_lowering.classes[expr.ident]
                check_class_bound(self, expr)
                return self.builder.load(
                    info.global_var,
                    name=self._fresh(f"cls.{expr.ident}"),
                )
            native_alias_module = getattr(
                self,
                "_native_module_aliases",
                {},
            ).get(expr.ident)
            native_ext_gv = getattr(self, "_native_extension_module_env", {}).get(
                expr.ident
            )
            if native_alias_module is not None:
                # Compiled sibling imports keep both a static alias (for
                # direct ``mod.attr`` lowering) and the real live module
                # object.  In value position Python passes the object, not
                # the historical module-name string placeholder.
                if (native_ext_gv is not None
                        or native_alias_module in getattr(self, "_sibling_module_inits", ())):
                    return self._emit_owned_module_name_lookup(expr)
                return self._emit_native_module_placeholder(native_alias_module)
            native_constant = getattr(
                self,
                "_native_module_constant_bindings",
                {},
            ).get(expr.ident)
            if native_constant is not None:
                return self._emit_native_module_constant(native_constant)
            if native_ext_gv is not None:
                return self._emit_owned_module_name_lookup(expr)
            builtin_module = self._native_builtin_module_for_name(expr.ident)
            if builtin_module is not None:
                if builtin_module in getattr(self, "_sibling_module_inits", ()):
                    # Builtin dispatch lowers the module's calls, but the
                    # module itself, passed as a value, is its compiled
                    # provider's module object.
                    return self._emit_compiled_module_value(builtin_module, expr.span)
                return self._emit_cpython_module_value(builtin_module)
            star_val = self._load_from_native_extension_star_imports(expr)
            if star_val is not None:
                self._note_owned_object_value(star_val)
                return star_val
            if expr.ident in self.functions and expr.ident in self._star_function_names:
                # The object of the module that a star import took it from.
                return self._emit_owned_module_name_lookup(expr)
            if (expr.ident in self.functions
                    and self._module_def_binds_decorated_value(expr.ident)):
                # The decorators' result, as the definition bound it.
                decorated = self._emit_published_function_binding(expr.ident, expr.span)
                self._note_owned_object_value(decorated)
                return decorated
            # User FuncDef at value position: wrap the pcc function
            # pointer as a CPython PyCFunction so it can be passed to
            # ``re.sub(pat, <repl>, text)`` / ``am.register(KEY, <fn>)``
            # / ``{c_ast.FileAST: _children_FileAST}`` / any other
            # CPython API that consumes a callable. Covers 1 / 2 / 3
            # arg DynType-in / DynType-out. Higher arity still falls
            # through.
            resolved_name = expr.ident
            fn_ir = self.functions.get(expr.ident)
            if fn_ir is None:
                direct_hoist = f"__nested_{expr.ident}"
                if direct_hoist in self.functions:
                    resolved_name = direct_hoist
                    fn_ir = self.functions[direct_hoist]
                else:
                    matches = [
                        name
                        for name in self.functions
                        if _is_nested_hoist_collision_name(name, direct_hoist)
                    ]
                    if len(matches) == 1:
                        resolved_name = matches[0]
                        fn_ir = self.functions[resolved_name]
            # Adapter-wrap path: the ident may originally have been
            # a nested def flagged for captures-via-globals wrap.
            # ``rename_map`` at hoist time remapped the original name
            # to the hoisted one already, but the metadata dict is
            # keyed on the original name. Try both.
            adapter_entry = None
            for candidate in (expr.ident, resolved_name):
                adapter_entry = getattr(
                    self,
                    "_hoist_wrap_caps",
                    {},
                ).get(candidate)
                if adapter_entry is not None:
                    break
            if fn_ir is None and adapter_entry is not None:
                hoisted_name = adapter_entry.get("hoisted_name")
                if hoisted_name:
                    fn_ir = self.functions.get(hoisted_name)
                    resolved_name = hoisted_name
            if (
                adapter_entry is None
                and fn_ir is not None
                and resolved_name != expr.ident
            ):
                free_names = getattr(
                    self,
                    "_hoisted_capture_params",
                    {},
                ).get(resolved_name, ())
                if free_names:
                    fnty = getattr(fn_ir, "function_type", None)
                    total_arity = len(getattr(fnty, "args", ()))
                    adapter_entry = {
                        "original_arity": max(total_arity - len(free_names), 0),
                        "free_names": tuple(free_names),
                        "hoisted_name": resolved_name,
                        "original_name": expr.ident,
                    }
            if fn_ir is not None:
                native_free_names = getattr(
                    self,
                    "_hoisted_capture_params",
                    {},
                ).get(resolved_name)
                if native_free_names is not None or getattr(
                    self,
                    "_prefer_native_callable_values",
                    False,
                ):
                    return self._emit_native_func_value(
                        expr.ident,
                        resolved_name,
                        fn_ir,
                        tuple(native_free_names or ()),
                    )
                fnty = getattr(fn_ir, "function_type", None)
                all_ptr_args = fnty is not None and all(
                    isinstance(a, ir.PointerType) for a in fnty.args
                )
                ret_ok = fnty is not None and isinstance(
                    fnty.return_type, ir.PointerType
                )
                ret_void = fnty is not None and isinstance(
                    fnty.return_type, ir.VoidType
                )
                ret_int_width = (
                    fnty.return_type.width
                    if fnty is not None
                    and isinstance(
                        fnty.return_type,
                        ir.IntType,
                    )
                    else 0
                )
                wrap_helper = None
                arity = None
                if all_ptr_args and (ret_ok or ret_void or ret_int_width in (1, 64)):
                    arity = len(fnty.args)
                    # Captures-adapter has original arity.
                    if adapter_entry is not None and adapter_entry.get("hoisted_name"):
                        arity = adapter_entry["original_arity"]
                    wrap_helper = {
                        0: "py_cpy_wrap_pcc_0arg",
                        1: "py_cpy_wrap_pcc_1arg",
                        2: "py_cpy_wrap_pcc_2arg",
                        3: "py_cpy_wrap_pcc_3arg",
                        4: "py_cpy_wrap_pcc_4arg",
                        5: "py_cpy_wrap_pcc_5arg",
                        6: "py_cpy_wrap_pcc_6arg",
                        7: "py_cpy_wrap_pcc_7arg",
                        8: "py_cpy_wrap_pcc_8arg",
                        9: "py_cpy_wrap_pcc_9arg",
                    }.get(arity)
                if wrap_helper is not None:
                    target_fn = fn_ir
                    if adapter_entry is not None and adapter_entry.get("free_names"):
                        # Hoisted-captures adapter. ``_emit_hoist_adapter``
                        # already boxes non-ptr returns internally.
                        target_fn = self._emit_hoist_adapter(
                            expr.ident,
                            fn_ir,
                            adapter_entry,
                        )
                    elif not ret_ok:
                        # Standalone adapter for a value-position ref to
                        # a pcc FuncDef whose return is void / bool / int.
                        # Box the result via the appropriate py_* helper.
                        adapter_name = f"{fn_ir.name}_v2pyobj_{arity}"
                        existing_adapter = self.module.globals.get(adapter_name)
                        if isinstance(existing_adapter, ir.Function):
                            target_fn = existing_adapter
                        else:
                            adapter_fnty = ir.FunctionType(
                                _CSTR,
                                [_CSTR] * arity,
                            )
                            target_fn = ir.Function(
                                self.module,
                                adapter_fnty,
                                name=adapter_name,
                            )
                            target_fn.linkage = "internal"
                            ab = target_fn.append_basic_block("entry")
                            ab_b = ir.IRBuilder(ab)
                            if ret_void:
                                ab_b.call(fn_ir, list(target_fn.args))
                                py_none_gv = declare_runtime_global(
                                    self.module,
                                    "py_None",
                                )
                                ab_b.ret(ab_b.load(py_none_gv, name="none"))
                            elif ret_int_width == 1:
                                raw = ab_b.call(
                                    fn_ir,
                                    list(target_fn.args),
                                    name="raw",
                                )
                                bit = ab_b.zext(raw, _I32, name="b2i32")
                                boxed = ab_b.call(
                                    self.runtime["py_bool_from_bit"],
                                    [bit],
                                    name="boxed",
                                )
                                ab_b.ret(boxed)
                            else:
                                # ret_int_width == 64
                                raw = ab_b.call(
                                    fn_ir,
                                    list(target_fn.args),
                                    name="raw",
                                )
                                boxed = ab_b.call(
                                    self.runtime["py_int_from_i64"],
                                    [raw],
                                    name="boxed",
                                )
                                ab_b.ret(boxed)
                    fn_ptr = self.builder.bitcast(
                        target_fn,
                        _CSTR,
                        name=self._fresh(f"{expr.ident}.fnptr"),
                    )
                    result = self.builder.call(
                        self.runtime[wrap_helper],
                        [fn_ptr],
                        name=self._fresh(f"cpy.{expr.ident}"),
                    )
                    return self._mark_owned_cpy_value(result)
            # Ordinary lexical/import/class/function bindings above outrank
            # the builtin. Literal ``...`` took the unshadowable entry path.
            if expr.ident == "Ellipsis":
                return self._emit_ellipsis_literal(expr)
            # ``globals()[dynamic_name] = value`` writes the shared module
            # namespace even when no statically declared LLVM global exists.
            # Python's LOAD_GLOBAL observes those writes before consulting
            # builtins / raising NameError, so make the dynamic namespace the
            # final lookup before the existing missing-name error.
            if getattr(self, "_freestanding_module", False) or getattr(
                self, "_runtime_port_module", False
            ):
                # Runtime modules have no module namespace, so this lookup
                # could only ever raise NameError when the line runs.  That
                # hid real bugs: a telemetry query calling an unimported
                # helper allocated a NameError on every call and returned 0.
                raise NameError(
                    "runtime module "
                    + (self.ast_module.name or "<module>")
                    + ": name '"
                    + expr.ident
                    + "' is not defined (import it or declare it with extern())"
                )
            return self._emit_owned_module_name_lookup(expr)
        alloca, ir_ty, declared_ty = slot
        module_binding = self._module_globals.get(expr.ident)
        if self._is_valueclass_payload_type(declared_ty) and isinstance(ir_ty, ir.LiteralStructType):
            module_source = module_binding is not None and module_binding[0] is alloca
            if module_source and self._module_global_needs_bound_check(expr.ident):
                self._emit_module_global_bound_check(expr.ident, expr)
            return self._load_valueclass_payload(alloca, declared_ty, module_source=module_source)
        if (
            module_binding is not None
            and module_binding[0] is alloca
            and self._module_global_needs_bound_check(expr.ident)
        ):
            # Module-body bindings also live in env. Their slot can remain
            # empty after a zero-iteration loop or be cleared by del; a bare
            # expression read needs the same check as a call operand.
            if builtin_name_uses_module_lookup(self, expr.ident):
                return self._emit_owned_module_name_lookup(expr, builtin_fallback=True)
            self._emit_module_global_bound_check(expr.ident, expr)
        if (
            expr.ident in getattr(self, "_gc_rooted_local_names", set())
            and isinstance(ir_ty, ir.PointerType)
            and self._ir_type_matches(ir_ty, _CSTR)
        ):
            load_name = "pcc_gc_load_ptr"
            if expr.ident in getattr(
                self, "_current_param_names", set()
            ) or expr.ident in self._borrowed_gc_rooted_local_names:
                load_name = "pcc_gc_load_borrowed_ptr"
            val = self.builder.call(
                self.runtime[load_name],
                [
                    ir.Constant(_CSTR, None),
                    self._as_gc_ptr(
                        alloca,
                        name=self._fresh(expr.ident + ".gc.slot"),
                    ),
                ],
                name=self._fresh(expr.ident),
            )
        else:
            val = self.builder.load(alloca, name=self._fresh(expr.ident))
        # Re-tag as a CPython value when the binding was recorded as
        # one. Without this, downstream coercions see a bare DynType
        # and route through the pcc (non-CPython) unbox path.
        if self._cpy_env_flags.get(expr.ident, False):
            # J2': inside a generator, cpy loop targets live in their
            # slot as CpyHandle boxes (frame-safe). Unbox here — every
            # downstream consumer keeps receiving the raw cpy pointer.
            gen_stack = getattr(self, "_generator_ctx_stack", ())
            if len(gen_stack) > 0 and expr.ident in gen_stack[-1].get(
                "cpy_boxed_names", ()
            ):
                val = self.builder.call(
                    self.runtime["py_cpy_handle_get"],
                    [val],
                    name=self._fresh(expr.ident + ".cpy.unbox"),
                )
            self._cpy_values.add(val)
        return val
