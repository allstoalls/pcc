"""List, dict, and tuple literal lowering for L1CodeGen."""
from __future__ import annotations

import sys
import os

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import BoolLit, BoolType, BytesLit, BytesType, Call, DictExpr, DictType, DynType, Expr, FloatLit, FloatType, FuncType, IntLit, IntType, ListExpr, ListType, Name, NoneLit, NoneType, StrLit, StrType, TupleExpr, TupleType, Type, UnaryOp
from pcc.frontends.python.codegen import marshal
from pcc.frontends.python.codegen.call_object_lowering import name_keeps_operand
from pcc.frontends.python.codegen.constant_tuples import constant_tuple
from pcc.frontends.python.codegen.cpy_call_lowering import _expr_cannot_raise
from pcc.frontends.python.codegen.freestanding_abi_constants import PY_TYPE_DICT, PY_TYPE_LIST, PY_TYPE_TUPLE
from pcc.frontends.python.codegen.operand_cells import call_words_array, operand_cells
from pcc.frontends.python.codegen.operand_owner import PLAIN_OPERANDS
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.codegen.static_object_operands import dict_display_evaluates_operands_first
from pcc.frontends.python.codegen.tagged_int_words import note_literal


_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = _I8.as_pointer()


# Literal key kinds whose hash cannot raise.  ``py_dict_set`` and the 20
# functions reachable from it in ``py_dict.py`` never raise; its only
# exceptional edge is ``py_obj_hash`` on the key, and a constant of one of
# these types is hashable by construction.
_HASHABLE_LITERAL_KEYS = (IntLit, StrLit, BoolLit, NoneLit, FloatLit, BytesLit)


def _dict_literal_key_hash_cannot_raise(key_expr) -> bool:
    """True when storing under ``key_expr`` cannot set a Python exception."""
    return isinstance(key_expr, _HASHABLE_LITERAL_KEYS)


def emit_static_aggregate_descriptor(host, words, label, once=False):
    """One read-only static aggregate descriptor global; its base pointer.

    With ``once`` the runtime makes one object, which every evaluation gives,
    and keeps it in a cell that the descriptor names (_static_agg_once)."""
    counter = getattr(host, "_static_agg_counter", 0) + 1
    host._static_agg_counter = counter
    if once:
        made = ir.GlobalVariable(host.module, _CSTR, name=".pcc.static.made." + label + "." + str(counter))
        made.linkage = "internal"
        made.initializer = ir.Constant(_CSTR, None)
        words = [ir.Constant(_I64, 8).inttoptr(_CSTR), made.bitcast(_CSTR), *words]
    arr_ty = ir.ArrayType(_CSTR, len(words))
    gv = ir.GlobalVariable(
        host.module, arr_ty, name=".pcc.static.agg." + label + "." + str(counter)
    )
    gv.linkage = "internal"
    gv.global_constant = True
    gv.initializer = ir.Constant(arr_ty, words)
    zero = ir.Constant(_I32, 0)
    return host.builder.gep(
        gv, [zero, zero], inbounds=True,
        name=host._fresh("static.agg." + label),
    )

# What ``*value`` in a display does with the value: a value that has no
# iterator gets the message of the star, not that of iter().
_STAR_ITEM_CALLS = ("py_call_require_star_iterable", "py_list_extend")
# The most items of a tuple or list display that are all there before the
# object is made.
_SHORT_DISPLAY = 16


class LiteralLoweringMixin:
    def _static_literal_init_function(self) -> ir.Function:
        """``void _pcc_py_static_literals_<mod>()``: registers every pooled
        static ``str`` object with the GC provenance index.

        Static literals live in the data segment, so the allocator's granule
        check cannot vouch for them and every ``py_incref`` / ``py_decref`` /
        pin of a literal (``if op == 'add'``, ``d['key']``, ``x == 'ret'``)
        fell through the whole locked provenance chain -- including the
        linear builtin-type scan -- before answering "not managed" and
        skipping the refcount.  That chain was the top self-time leaf of the
        ``str_eq_dispatch`` per-op row (12% ``_is_type_object``).  Registering
        the literals once at module start turns each of those queries into
        one hash probe.  The body is filled in by
        ``_finalize_static_literal_init`` once the pool is complete.
        """
        fn = self._static_literal_init_fn
        if fn is not None:
            return fn
        mod_name = self.ast_module.name or "mod"
        sanitised = self._module_symbol_suffix(mod_name)
        fn = ir.Function(
            self.module,
            ir.FunctionType(ir.VoidType(), []),
            name=f"_pcc_py_static_literals_{sanitised}",
        )
        fn.linkage = "internal"
        self._static_literal_init_fn = fn
        return fn

    def _emit_static_literal_init_call(self) -> None:
        if self._freestanding_module:
            return
        self.builder.call(self._static_literal_init_function(), [])

    def _finalize_static_literal_init(self) -> None:
        fn = self._static_literal_init_fn
        if fn is None:
            return
        mod_name = self.ast_module.name or "mod"
        sanitised = self._module_symbol_suffix(mod_name)
        guard = ir.GlobalVariable(
            self.module, _I32, name=f".pcc.static.literals.init.{sanitised}"
        )
        guard.linkage = "internal"
        guard.initializer = ir.Constant(_I32, 0)
        entry = fn.append_basic_block("entry")
        body_bb = fn.append_basic_block("body")
        done_bb = fn.append_basic_block("done")
        builder = ir.IRBuilder(entry)
        seen = builder.load_atomic(guard, "acquire", 4, name="static.literals.seen")
        builder.cbranch(
            builder.icmp_signed("!=", seen, ir.Constant(_I32, 0), name="static.literals.done"),
            done_bb,
            body_bb,
        )
        builder.position_at_end(body_bb)
        # Concurrent first entrants may register the same immutable images;
        # exact registration is idempotent under the graph lock. Publish
        # completion only after all results have been checked.
        # Library objects can be linked into unloadable images. Only a plain
        # program entry establishes the process-lifetime promise here; other
        # units retain ordinary provenance and counted leases.
        register_name = "pcc_gc_pointer_register_static_literal"
        if self._python_library or self._module_has_c_abi_export:
            register_name = "pcc_gc_pointer_register"
        register = self.runtime[register_name]
        failed = ir.Constant(ir.IntType(1), 0)
        for gv in self._str_obj_pool.values():
            result = builder.call(register, [builder.bitcast(gv, _CSTR)])
            failed = builder.or_(failed, builder.icmp_signed("<", result, ir.Constant(_I64, 0)))
        # Static bytes literals (_emit_bytes_literal) are the same kind of
        # object and take the same registration.
        for gv in self._bytes_obj_pool.values():
            result = builder.call(register, [builder.bitcast(gv, _CSTR)])
            failed = builder.or_(failed, builder.icmp_signed("<", result, ir.Constant(_I64, 0)))
        # Static float literals are the same kind of object as static string
        # literals -- immortal, in the data segment, pointed at rather than
        # allocated -- so they take the same one-shot registration. The pool
        # lives on the module because `marshal.marshal_to_object` fills it and
        # is a free function without access to this host.
        for gv in marshal.float_literal_pool(self.module).values():
            result = builder.call(register, [builder.bitcast(gv, _CSTR)])
            failed = builder.or_(failed, builder.icmp_signed("<", result, ir.Constant(_I64, 0)))
        # Static ints outside the tagged lane (``_static_int_literal_object``)
        # likewise; unregistered, every refcount operation on them fails the
        # provenance audit.
        for gv in self._int_obj_pool.values():
            result = builder.call(register, [builder.bitcast(gv, _CSTR)])
            failed = builder.or_(failed, builder.icmp_signed("<", result, ir.Constant(_I64, 0)))
        for gv in self._tuple_obj_pool.values():
            result = builder.call(register, [builder.bitcast(gv, _CSTR)])
            failed = builder.or_(failed, builder.icmp_signed("<", result, ir.Constant(_I64, 0)))
        registered_bb = fn.append_basic_block("registered")
        failed_bb = fn.append_basic_block("registration_failed")
        builder.cbranch(failed, failed_bb, registered_bb)
        builder.position_at_end(failed_bb)
        # This initializer has no error return. Do not run module code with
        # unregistered image objects after an allocation failure.
        trap = self.module.globals.get("llvm.trap")
        if not isinstance(trap, ir.Function):
            trap = ir.Function(self.module, ir.FunctionType(ir.VoidType(), []), name="llvm.trap")
        builder.call(trap, [])
        builder.unreachable()
        builder.position_at_end(registered_bb)
        builder.store_atomic(ir.Constant(_I32, 1), guard, "release", 4)
        builder.branch(done_bb)
        builder.position_at_end(done_bb)
        builder.ret_void()

        if self._module_has_c_abi_export:
            # A C ABI caller enters the export directly, without importing
            # this Python module. Register its immortal literal objects when
            # the image loads, before any exported helper can retain/release
            # them. The owned emitters lower this array to the target's
            # initializer pointers; no runtime call is added to hot entries.
            ctor_type = ir.LiteralStructType([_I32, _CSTR, _CSTR])
            ctor_array_type = ir.ArrayType(ctor_type, 1)
            ctor = ir.GlobalVariable(
                self.module, ctor_array_type, name="llvm.global_ctors",
            )
            ctor.linkage = "appending"
            ctor.initializer = ir.Constant(ctor_array_type, [
                ir.Constant(ctor_type, [
                    ir.Constant(_I32, 65535), fn, ir.Constant(_CSTR, None),
                ]),
            ])

    def _emit_str_literal(self, value: str) -> ir.Value:
        existing = self._str_obj_pool.get(value)
        if existing is None:
            data = self._utf8_byte_values(value)
            body = data + [0]
            data_ty = ir.ArrayType(_I8, len(body))
            obj_ty = ir.LiteralStructType(
                [
                    _I64,
                    _I32,
                    _I32,
                    _I64,
                    _I64,
                    _I64,
                    data_ty,
                ]
            )
            self._str_counter += 1
            gv = ir.GlobalVariable(
                self.module,
                obj_ty,
                name=f".pystr.obj.{self._str_counter}",
            )
            gv.linkage = "internal"
            gv.global_constant = False
            gv.initializer = ir.Constant(
                obj_ty,
                [
                    ir.Constant(_I64, 1),
                    ir.Constant(_I32, 4),
                    ir.Constant(_I32, 1),
                    ir.Constant(_I64, len(data)),
                    ir.Constant(_I64, -1),
                    ir.Constant(_I64, -1),
                    ir.Constant(data_ty, body),
                ],
            )
            self._str_obj_pool[value] = gv
            existing = gv
        # The header above is PY_FLAG_IMMORTAL and the object is module
        # static: no collector moves or frees it, so pin/unpin/release and
        # temporary roots around it are pure protocol. Noted on every return:
        # class_gen fills the same pool.
        self._note_never_gc_object(existing)
        return existing

    def _emit_bytes_literal(self, value: bytes) -> ir.Value:
        if self._freestanding_module:
            # Freestanding modules register no static literals at module
            # start; keep their bytes literals on the runtime constructor.
            return self._emit_runtime_bytes_literal(value)
        existing = self._bytes_obj_pool.get(value)
        if existing is None:
            # py_bytes_new's layout: owner count, PY_TYPE_BYTES, flags,
            # length, then the bytes and a NUL. PY_FLAG_IMMORTAL (1) keeps
            # every collector from counting, moving or freeing it, as for a
            # string literal; bytes are immutable, so one object per value
            # serves every evaluation (CPython keeps literals as constants).
            body = [int(b) & 0xFF for b in value] + [0]
            data_ty = ir.ArrayType(_I8, len(body))
            obj_ty = ir.LiteralStructType([_I64, _I32, _I32, _I64, data_ty])
            self._str_counter += 1
            gv = ir.GlobalVariable(
                self.module, obj_ty, name=f".pybytes.obj.{self._str_counter}",
            )
            gv.linkage = "internal"
            gv.global_constant = False
            gv.initializer = ir.Constant(obj_ty, [
                ir.Constant(_I64, 1),
                ir.Constant(_I32, 17),
                ir.Constant(_I32, 1),
                ir.Constant(_I64, len(value)),
                ir.Constant(data_ty, body),
            ])
            self._bytes_obj_pool[value] = gv
            existing = gv
        # Registered with the string literals at module start; no collector
        # moves or frees it, so no pin, lease, release or temporary root.
        self._note_never_gc_object(existing)
        return existing

    def _emit_runtime_bytes_literal(self, value: bytes) -> ir.Value:
        self._str_counter += 1
        body = [int(b) & 0xFF for b in value] + [0]
        arr_ty = ir.ArrayType(_I8, len(body))
        gv = ir.GlobalVariable(
            self.module, arr_ty, name=f".pybytes.{self._str_counter}"
        )
        gv.linkage = "internal"
        gv.global_constant = True
        gv.initializer = ir.Constant(arr_ty, body)
        zero = ir.Constant(_I32, 0)
        ptr = self.builder.gep(
            gv, [zero, zero], inbounds=True, name=self._fresh("pybytes.ptr")
        )
        return self.builder.call(
            self.runtime["py_bytes_new"],
            [ptr, ir.Constant(_I64, len(value))],
            name=self._fresh("bytes.new"),
        )

    def _emit_none_literal(self) -> ir.Value:
        gv = declare_runtime_global(self.module, "py_None")
        value = self.builder.load(gv, name=self._fresh("none"))
        # This exact producer loads the immortal singleton. A Call such as
        # list.append() can return it too; semantic NoneType alone is not
        # proof that an arbitrary pointer is safe to publish or omit barriers.
        self._note_never_gc_object(value)
        return value

    def _emit_int_literal_object(self, value) -> ir.Value:
        # `value` is deliberately UNANNOTATED.  An `int`-annotated parameter is
        # an i64-backed exact-int slot in pcc, so annotating it truncated any
        # literal above 2**63-1 to 0 right at this call boundary -- the last hop
        # of the parser chain, after `int(e.text, 0)`, the IntLit field store and
        # the `int(expr.value)` re-wrap had all been fixed.  Everything this body
        # does to `value` (comparisons, shift, or, str) is valid on a bignum.
        if -((0x40000000 << 32) | 0x0) <= value <= 4611686018427387903:
            # Tagged small int, computed here instead of at run time.
            # ``py_int_from_i64`` would take this exact branch and return
            # ``(v << 1) | 1`` without allocating, so the call bought nothing
            # — and int literals are everywhere in generated code.  The
            # result is also recorded as provably-not-a-GC-object so the
            # ownership lowering can skip its GC barriers entirely (pin /
            # unpin / release each begin by testing ``is_tagged_int`` and
            # returning, i.e. they are no-ops for this value).
            # No 64-bit mask here.  `value` is in the tagged lane, so
            # `(value << 1) | 1` lands in [-2**63+1, 2**63-1] -- already a
            # valid signed i64, and for negatives its bit pattern is identical
            # to the masked form.  The mask was not merely redundant, it was
            # fatal: a *literal* integer constant above the tagged lane
            # evaluates to 0 in pcc-compiled code (computed values such as
            # `(1 << 64) - 1` are fine), so under pcc2 the mask became `& 0`
            # and every int literal lowered to a NULL pointer -- pcc2 could not
            # print any integer.  See M5-SELFHOST-BIG-INT-LITERAL.
            tagged = (value << 1) | 1
            boxed = self.builder.inttoptr(
                ir.Constant(_I64, tagged),
                _CSTR,
                name=self._fresh("int.lit.tagged"),
            )
            self._note_never_gc_object(boxed)
            note_literal(self, boxed, value)
            return boxed
        return self._static_int_literal_object(value)

    def _static_int_literal_object(self, value) -> ir.Value:
        """One module-static immortal int per literal outside the tagged lane.

        Building it at run time reparsed the decimal text (or allocated from
        an i64) on every evaluation. Ints are immutable, so like CPython's
        constants one object serves every evaluation. The layout is the
        runtime's bigint: header, i32 sign, i32 digit count, base-2**32
        magnitude digits, least significant first. ``value`` stays
        unannotated for the same reason as in the caller.
        """
        existing = self._int_obj_pool.get(value)
        if existing is None:
            magnitude = -value if value < 0 else value
            digits = []
            while magnitude:
                digit = magnitude & 0xFFFFFFFF
                # The same 32 bits as a signed i32 constant.
                digits.append(digit - 0x100000000 if digit >= 0x80000000 else digit)
                magnitude >>= 32
            digits_ty = ir.ArrayType(_I32, len(digits))
            obj_ty = ir.LiteralStructType([_I64, _I32, _I32, _I32, _I32, digits_ty])
            gv = ir.GlobalVariable(
                self.module,
                obj_ty,
                name=".pyint.obj." + str(len(self._int_obj_pool) + 1),
            )
            gv.linkage = "internal"
            gv.global_constant = False
            gv.initializer = ir.Constant(
                obj_ty,
                [
                    ir.Constant(_I64, 1),
                    ir.Constant(_I32, 2),  # PY_TYPE_INT
                    ir.Constant(_I32, 1),  # PY_FLAG_IMMORTAL
                    ir.Constant(_I32, -1 if value < 0 else 1),
                    ir.Constant(_I32, len(digits)),
                    ir.Constant(digits_ty, digits),
                ],
            )
            self._int_obj_pool[value] = gv
            existing = gv
        # Immortal module static, as for str literals: never moved or freed.
        self._note_never_gc_object(existing)
        return existing

    def _emit_literal_str(self, s: str) -> ir.Value:
        return self._emit_str_literal(s)

    def _cpy_literal_cleanup_values(
        self,
        container: ir.Value,
        first_callable,
        second_callable,
        pending_owned,
        extra_owned=(),
    ) -> tuple[ir.Value, ...]:
        """Collect unique live CPython refs for one literal error edge."""
        values = [container]
        for candidate in (first_callable, second_callable):
            if candidate is not None:
                values.append(candidate)
        for candidate in pending_owned:
            if not any(existing is candidate for existing in values):
                values.append(candidate)
        for candidate in extra_owned:
            if not any(existing is candidate for existing in values):
                values.append(candidate)
        return tuple(values)

    def _emit_expr_with_native_callable_values(self, expr: Expr) -> ir.Value:
        old = self._prefer_native_callable_values
        self._prefer_native_callable_values = True
        value = self._emit_expr(expr)
        self._prefer_native_callable_values = old
        return value

    def _container_root_place(self, persistent: bool, fresh: bool, label: str) -> ir.Value:
        """A null cell for the root of one container.

        One that an earlier statement is done with had the same form: what an
        error left there is then what it is in a loop, where each round enters
        the root again."""
        cells = operand_cells(self) if not getattr(self, "_generator_ctx_stack", ()) else None
        slot = cells.take_root((persistent, fresh)) if cells is not None else None
        if slot is None and persistent:
            from pcc.frontends.python.codegen.frame_root_groups import allocate_function_root

            slot = allocate_function_root(self, label + ".tmp.root", False)
        if slot is None:
            slot = self._alloca_in_entry(_CSTR, name=label + ".tmp.root", init_null=True)
        if cells is not None:
            cells.note_root((persistent, fresh), slot)
        return slot

    def _enter_container_temp_root(
        self,
        value: ir.Value,
        label: str,
    ) -> ir.Value:
        """Root a container while its literal elements are still being built.

        List/dict/tuple literals create the container first and then populate
        it. During that construction window the container is an SSA temporary,
        not yet stored into the assignment target's GC frame slot. Tracing
        backends can run from another real thread, so protect the temporary
        through the existing frame-root ABI until the literal is complete.
        """
        if not isinstance(value.type, ir.PointerType):
            return ir.Constant(_CSTR, None)
        persistent_thread_root = (
            self.current_func_def is not None
            and getattr(self, "_runtime_threads_enabled", False)
        )
        slot = self._container_root_place(persistent_thread_root, False, label)
        rooted_value = value
        if rooted_value.type != _CSTR:
            rooted_value = self.builder.bitcast(
                value,
                _CSTR,
                name=self._fresh(label + ".tmp.ptr"),
            )
        self.builder.call(
            self.runtime["pcc_gc_store_root"],
            [
                self._as_gc_ptr(slot, name=self._fresh(label + ".tmp.root.ptr")),
                rooted_value,
            ],
        )
        if persistent_thread_root:
            root_name = self._fresh(label + ".tmp.root.local")
            self.env[root_name] = (slot, _CSTR, DynType(name="dyn"))
            self._pinned_gc_rooted_local_names.add(root_name)
            # Route through the per-slot registry (not a raw entry enter) so
            # every function exit emits the balancing frame_leave for this
            # slot; cleanup no longer leaves roots by name.
            self._ensure_local_gc_frame_root(
                root_name,
                slot,
                _CSTR,
                self._gc_one_slot_frame_map(),
            )
        else:
            self._emit_current_gc_frame_enter_lifo(
                self._gc_one_slot_frame_map(),
                slot,
            )
        return slot

    def _enter_fresh_container_temp_root(
        self,
        value: ir.Value,
        label: str,
    ) -> ir.Value:
        """_enter_container_temp_root for the container a literal has just
        allocated and owns while it fills the elements.

        The slot and its frame registration are the same; the runtime decides
        the root's form (pcc_gc_temp_root_enter_fresh): in container mode,
        where no object a running thread names moves, the owner's reference
        keeps the container and the slot holds it uncounted and unpinned. The
        slot is recorded so every clear of it -- the literal's own leave, an
        error cleanup's, a function exit's -- takes the matching
        pcc_gc_temp_root_leave_fresh. Generator and parking frames keep the
        counted, pinned root across their suspensions.
        """
        if not isinstance(value.type, ir.PointerType) or getattr(
            self, "_generator_ctx_stack", ()
        ):
            return self._enter_container_temp_root(value, label)
        persistent_thread_root = (
            self.current_func_def is not None
            and getattr(self, "_runtime_threads_enabled", False)
        )
        slot = self._container_root_place(persistent_thread_root, True, label)
        rooted_value = value
        if rooted_value.type != _CSTR:
            rooted_value = self.builder.bitcast(
                value,
                _CSTR,
                name=self._fresh(label + ".tmp.ptr"),
            )
        self._fresh_container_root_slots.add(id(slot))
        self.builder.call(
            self.runtime["pcc_gc_temp_root_enter_fresh"],
            [
                self._as_gc_ptr(slot, name=self._fresh(label + ".tmp.root.ptr")),
                rooted_value,
            ],
        )
        if persistent_thread_root:
            root_name = self._fresh(label + ".tmp.root.local")
            self.env[root_name] = (slot, _CSTR, DynType(name="dyn"))
            self._pinned_gc_rooted_local_names.add(root_name)
            self._ensure_local_gc_frame_root(
                root_name,
                slot,
                _CSTR,
                self._gc_one_slot_frame_map(),
            )
        else:
            self._emit_current_gc_frame_enter_lifo(
                self._gc_one_slot_frame_map(),
                slot,
            )
        return slot

    def _leave_container_temp_root(self, slot: ir.Value) -> None:
        if isinstance(slot, ir.Constant):
            return
        cells = operand_cells(self)
        if cells is not None:
            cells.note_root_left(slot)
        slot_ptr = self._as_gc_ptr(
            slot,
            name=self._fresh("container.tmp.root.ptr"),
        )
        if id(slot) in self._fresh_container_root_slots:
            self.builder.call(
                self.runtime["pcc_gc_temp_root_leave_fresh"],
                [slot_ptr],
            )
            if not (
                self.current_func_def is not None
                and getattr(self, "_runtime_threads_enabled", False)
            ):
                self._emit_gc_frame_leave_lifo_for_slot(slot)
            return
        if (
            self.current_func_def is not None
            and getattr(self, "_runtime_threads_enabled", False)
        ):
            # Thread-enabled functions register this entry-block slot for the
            # whole function so the epilogue remains responsible for the
            # balancing frame_leave.  The temporary value itself is no longer
            # live, though: clear it before its owner releases the
            # container, otherwise the persistent slot becomes a dangling GC
            # root until function exit.
            self.builder.call(
                self.runtime["pcc_gc_store_root"],
                [
                    slot_ptr,
                    ir.Constant(_CSTR, None),
                ],
            )
            return
        self.builder.call(
            self.runtime["pcc_gc_store_root"],
            [
                slot_ptr,
                ir.Constant(_CSTR, None),
            ],
        )
        self._emit_gc_frame_leave_lifo_for_slot(slot)

    def _emit_native_splat_sequence_at_source_position(
        self,
        elems: tuple[Expr, ...],
        *,
        tuple_result: bool,
        prefer_native_callables: bool = False,
    ) -> ir.Value:
        """Build one native list/tuple while visiting operands in source order.

        A starred iterable is expanded before the next operand is evaluated.
        This is observable when iteration raises or mutates state, so the
        general pre-materialized ``ops`` path cannot represent a non-terminal
        splat honestly.  The caller admits only statically pcc-native operands;
        mixed CPython-container layout remains on its explicit boundary.
        """
        lst = self.builder.call(
            self.runtime["py_list_new"],
            [ir.Constant(_I64, 0)],
            name=self._fresh("literal.splat.list"),
        )
        # py_list_new / py_dict_new / py_tuple_new only allocate; neither they
        # nor anything they call sets a Python exception (py_list_append does,
        # on MemoryError, which is why its check stays).  The check here had no
        # reachable edge and cost two blocks per container literal.
        lst_root = self._enter_fresh_container_temp_root(lst, "literal.splat.list")

        for elem in elems:
            is_splat = (
                isinstance(elem, Call)
                and isinstance(elem.func, Name)
                and elem.func.ident in ("*", "__starred__")
                and len(elem.args) == 1
            )
            source_expr = elem.args[0] if is_splat else elem
            previous_preference = self._prefer_native_callable_values
            if prefer_native_callables:
                self._prefer_native_callable_values = True
            try:
                value_obj = self._emit_expr_with_cpy_operand_cleanup(
                    source_expr,
                    (),
                    ((lst, lst_root),),
                    (),
                    True,
                )
            finally:
                self._prefer_native_callable_values = previous_preference

            value_owned = self._container_store_temp_needs_release(
                source_expr,
                source_expr.ty,
                False,
                value_obj,
            )
            value_pinned = (
                isinstance(value_obj.type, ir.PointerType)
                and self._pcc_pointer_source_needs_pin(source_expr)
            )

            for runtime_name in _STAR_ITEM_CALLS if is_splat else ("py_list_append",):
                operands = [lst, value_obj] if runtime_name != _STAR_ITEM_CALLS[0] else [value_obj]
                self.builder.call(self.runtime[runtime_name], operands)
                self._emit_post_call_err_check(
                    getattr(source_expr, "span", None),
                    release_on_error=(
                        (value_obj,) if value_owned and not value_pinned else ()
                    ),
                    rooted_release_on_error=((lst, lst_root),),
                    pinned_release_on_error=(
                        ((value_obj, value_owned),) if value_pinned else ()
                    ),
                )
            if value_owned:
                self._gc_release(
                    value_obj,
                    self._release_expr_label("container", source_expr),
                )

        if not tuple_result:
            self._leave_container_temp_root(lst_root)
            return lst

        tup = self.builder.call(
            self.runtime["py_tuple_from_list"],
            [lst],
            name=self._fresh("literal.splat.tuple"),
        )
        self._emit_post_call_err_check(
            rooted_release_on_error=((lst, lst_root),),
        )
        tup_root = self._enter_fresh_container_temp_root(tup, "literal.splat.tuple")
        self._leave_container_temp_root(lst_root)
        self._gc_release(lst)
        self._leave_container_temp_root(tup_root)
        return tup

    def _emit_owned_root_list_literal(self, expr: ListExpr, prefer_native_callables: bool) -> ir.Value:
        """Evaluate elements into roots, then transfer them into a new list.

        The pointer array contains stable stack-root addresses, not raw object
        values. Generator operands retain their existing persistent-frame path.
        """
        output = self._new_slot_call_root("list.construct")
        roots = [output]
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
        self._cpy_operand_cleanup_block = self._try_err_block
        try:
            for element in expr.elems:
                previous_preference = self._prefer_native_callable_values
                if prefer_native_callables:
                    self._prefer_native_callable_values = True
                try:
                    source = self._emit_slot_call_operand(element, "list.construct.item")
                finally:
                    self._prefer_native_callable_values = previous_preference
                roots.append(source)
                self._try_err_block = self._slot_call_cleanup_block(tuple(roots), target)
                self._cpy_operand_cleanup_block = self._try_err_block
            sources = self._alloca_in_entry(
                ir.ArrayType(_CSTR, len(expr.elems)),
                name=self._fresh("list.construct.sources"),
            )
            for index, source in enumerate(roots[1:]):
                address = self.builder.gep(
                    sources, [ir.Constant(_I32, 0), ir.Constant(_I32, index)],
                    name=self._fresh("list.construct.source"),
                )
                self.builder.store(self._as_gc_ptr(source), address)
            status = self.builder.call(
                self.runtime["py_list_from_owned_roots"],
                [self._as_gc_ptr(sources), ir.Constant(_I64, len(expr.elems)),
                 self._as_gc_ptr(output)],
                name=self._fresh("list.construct.status"),
            )
            self._slot_call_note_published(output)
            self._slot_call_check_status(status, "list construction", expr.span)
            self._emit_post_call_err_check(expr.span)
            # Success consumes every element owner and leaves its root empty.
            # Retire those frames without repeating empty retaining stores.
            for source in reversed(roots[1:]):
                _slot, flag, lifo = self._slot_call_root_record(source)
                self._note_operand_end(source)
                if flag is not None:
                    self.builder.store(ir.Constant(ir.IntType(1), 0), flag)
                if lifo:
                    self._emit_gc_frame_leave_lifo_for_slot(source)
            self._try_err_block = self._slot_call_cleanup_block((output,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            return self._take_slot_call_root(output)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_list_literal(self, expr: ListExpr) -> ir.Value:
        static_list = self._maybe_emit_static_constant_sequence(
            expr.elems, "py_list_from_static_items", "list"
        )
        if static_list is not None:
            return static_list
        nested_list = self._maybe_emit_static_aggregate(expr, "list")
        if nested_list is not None:
            return nested_list
        has_splat = any(
            isinstance(el, Call)
            and isinstance(el.func, Name)
            and el.func.ident in ("*", "__starred__")
            and len(el.args) == 1
            for el in expr.elems
        )
        # ListType/FuncType are canonical across compiled-module boundaries;
        # callable materialization is therefore driven by the inferred type,
        # not by a syntax-only list-of-function-names exception.
        prefer_native_callables = isinstance(expr.ty, ListType) and isinstance(
            expr.ty.elem,
            FuncType,
        )
        has_nonterminal_splat = any(
            isinstance(el, Call)
            and isinstance(el.func, Name)
            and el.func.ident in ("*", "__starred__")
            and len(el.args) == 1
            and index + 1 < len(expr.elems)
            for index, el in enumerate(expr.elems)
        )
        at_once = self._stores_display_items_at_once(expr.elems)
        if (has_nonterminal_splat or has_splat and at_once) and not any(
            self._expr_looks_cpython(
                el.args[0]
                if (
                    isinstance(el, Call)
                    and isinstance(el.func, Name)
                    and el.func.ident in ("*", "__starred__")
                    and len(el.args) == 1
                )
                else el
            )
            for el in expr.elems
        ):
            return self._emit_native_splat_sequence_at_source_position(
                expr.elems,
                tuple_result=False,
                prefer_native_callables=(
                    isinstance(expr.ty, ListType)
                    and isinstance(expr.ty.elem, FuncType)
                ),
            )
        in_one_call = (not has_splat and not self._runtime_port_module
                       and self._makes_display_in_one_call(expr.elems))
        if not has_splat and not in_one_call and not any(
            self._expr_looks_cpython(el)
            or isinstance(el.ty, DynType) and not at_once
            or self._is_valueclass_payload_type(el.ty)
            for el in expr.elems
        ):
            if (expr.elems and not getattr(self, "_generator_ctx_stack", ())
                    and not self._runtime_port_module
                    and not any(isinstance(el.ty, DynType) for el in expr.elems)):
                return self._emit_owned_root_list_literal(expr, prefer_native_callables)
            n_val = ir.Constant(_I64, len(expr.elems))
            lst = self.builder.call(
                self.runtime["py_list_new"],
                [n_val],
                name=self._fresh("list.new"),
            )
            # py_list_new / py_dict_new / py_tuple_new only allocate; neither they
            # nor anything they call sets a Python exception (py_list_append does,
            # on MemoryError, which is why its check stays).  The check here had no
            # reachable edge and cost two blocks per container literal.
            # The root protects the container while its elements are built;
            # an empty literal builds nothing.
            lst_root = (
                self._enter_fresh_container_temp_root(lst, "list")
                if expr.elems
                else ir.Constant(_CSTR, None)
            )
            for el in expr.elems:
                previous_preference = self._prefer_native_callable_values
                if prefer_native_callables:
                    self._prefer_native_callable_values = True
                try:
                    v_obj = self._emit_expr_with_cpy_operand_cleanup(
                        el,
                        (),
                        ((lst, lst_root),),
                        (),
                        True,
                    )
                finally:
                    self._prefer_native_callable_values = previous_preference
                release_temp = self._container_store_temp_needs_release(
                    el,
                    el.ty,
                    False,
                    v_obj,
                )
                temp_pinned = (
                    isinstance(v_obj.type, ir.PointerType)
                    and self._pcc_pointer_source_needs_pin(el)
                )
                self.builder.call(
                    self.runtime["py_list_append"],
                    [lst, v_obj],
                )
                self._emit_post_call_err_check(
                    getattr(el, "span", None),
                    release_on_error=(v_obj,) if release_temp and not temp_pinned else (),
                    rooted_release_on_error=((lst, lst_root),),
                    pinned_release_on_error=(
                        ((v_obj, release_temp),) if temp_pinned else ()
                    ),
                )
                if release_temp:
                    self._gc_release(
                        v_obj,
                        self._release_expr_label("container", el),
                    )
            self._leave_container_temp_root(lst_root)
            return lst

        ops: list[tuple[str, ir.Value, Type, bool, Expr, bool]] = []
        cpy_values = self._cpy_values
        cpy_extend = False
        live_cpy_owned: list[ir.Value] = []
        live_pinned_pcc: list[tuple[ir.Value, bool]] = []
        for el_index, el in enumerate(expr.elems):
            if (
                isinstance(el, Call)
                and isinstance(el.func, Name)
                and el.func.ident in ("*", "__starred__")
                and len(el.args) == 1
            ):
                # No position restriction: every operand is evaluated here in
                # source order and recorded as an ``extend``/``append`` op, and
                # both consumers below replay ``ops`` in that same order.  A
                # splat is therefore expanded where it is written, so
                # ``[a, *b, c]`` and ``[*b, *c]`` need no special case.
                inner = self._emit_expr_with_cpy_operand_cleanup(
                    el.args[0],
                    tuple(live_cpy_owned),
                    (),
                    tuple(live_pinned_pcc),
                )
                is_cpy = inner in cpy_values
                if is_cpy:
                    self._guard_cpy_value_not_null(
                        inner,
                        tuple(live_cpy_owned),
                        (),
                        tuple(live_pinned_pcc),
                    )
                    if self._cpy_value_is_owned(inner):
                        live_cpy_owned.append(inner)
                pinned = False
                if (
                    isinstance(inner.type, ir.PointerType)
                    and not is_cpy
                    and self._pcc_pointer_source_needs_pin(el.args[0])
                ):
                    pinned = True
                    live_pinned_pcc.append(
                        (
                            inner,
                            self._owned_release_needed(inner, el.args[0]) or self._pcc_pointer_source_is_owned(el.args[0]),
                        )
                    )
                ops.append(
                    ("extend", inner, el.args[0].ty, is_cpy, el.args[0], pinned)
                )
                if is_cpy:
                    cpy_extend = True
                continue
            if prefer_native_callables:
                if live_cpy_owned or live_pinned_pcc:
                    previous_preference = self._prefer_native_callable_values
                    self._prefer_native_callable_values = True
                    try:
                        v = self._emit_expr_with_cpy_operand_cleanup(
                            el,
                            tuple(live_cpy_owned),
                            (),
                            tuple(live_pinned_pcc),
                        )
                    finally:
                        self._prefer_native_callable_values = previous_preference
                else:
                    v = self._emit_expr_with_native_callable_values(el)
            else:
                valueclass_payload = self._maybe_emit_valueclass_constructor_payload(
                    el.ty,
                    el,
                )
                if valueclass_payload is not None:
                    v = valueclass_payload
                else:
                    v = self._emit_expr_with_cpy_operand_cleanup(
                        el,
                        tuple(live_cpy_owned),
                        (),
                        tuple(live_pinned_pcc),
                        keep_object=True,
                    )
            is_cpy = v in cpy_values
            if is_cpy:
                self._guard_cpy_value_not_null(
                    v,
                    tuple(live_cpy_owned),
                    (),
                    tuple(live_pinned_pcc),
                )
                if self._cpy_value_is_owned(v):
                    live_cpy_owned.append(v)
            pinned = False
            if (
                isinstance(v.type, ir.PointerType)
                and not is_cpy
                and self._pcc_pointer_source_needs_pin(el)
            ):
                pinned = True
                v, owned = self._hold_display_item(v, el, expr.elems[el_index + 1:])
                live_pinned_pcc.append((v, owned))
            ops.append(("append", v, el.ty, is_cpy, el, pinned))
        # Build a real CPython list when the literal SPREADS a cpy iterable
        # (``cpy_extend``) OR when EVERY element is a cpy value (e.g. ``[a, a]``
        # of numpy arrays passed to ``np.concatenate([...])``): bridging those
        # cpy elements to pcc objects would round-trip a real CPython object
        # cpy->pcc->cpy and lose it, so ``_emit_cpython_list_ops`` keeps them
        # borrowed. A MIXED literal — at least one native element, e.g.
        # ``[p, x, p]`` with a native ``str`` ``p`` — is a native pcc list: the
        # path below builds ``py_list_new``/``py_list_append`` and bridges only
        # the cpy elements via ``py_cpy_to_pcc_obj``. (A native element cannot be
        # kept cpy without a native->cpy round-trip anyway, so its presence
        # signals native-list intent.) Inert for all-native lists / no cpy
        # values => bootstrap unaffected.
        cpy_all_elems = bool(ops) and all(op[3] for op in ops)
        cpy_any = cpy_extend or cpy_all_elems
        if cpy_any:
            result = self._emit_cpython_list_ops(
                [(k, v, t) for (k, v, t, _, _, _) in ops],
                tuple(live_pinned_pcc),
            )
            for _op_kind, value, _value_ty, _is_cpy, src_expr, pinned in ops:
                if pinned:
                    self._gc_release_if_owned(value, src_expr)
            return result
        if in_one_call and not any(op[3] for op in ops):
            return self._emit_display_of_values(
                "py_list_of_values", [(op[1], op[2], op[4]) for op in ops], live_pinned_pcc, expr.span,
            )
        n_val = ir.Constant(_I64, len(expr.elems))
        lst = self.builder.call(
            self.runtime["py_list_new"],
            [n_val],
            name=self._fresh("list.new"),
        )
        pending_owned = list(live_cpy_owned)
        pending_pins = list(live_pinned_pcc)
        self._emit_post_call_err_check(
            cpy_release_on_error=tuple(pending_owned),
            pinned_release_on_error=tuple(pending_pins),
        )
        lst_root = self._enter_fresh_container_temp_root(lst, "list")
        for op_kind, value, value_ty, is_cpy, src_expr, pinned in ops:
            rooted_on_error = ((lst, lst_root),)
            pin_entry = None
            if pinned:
                for candidate in pending_pins:
                    if candidate[0] is value:
                        pin_entry = candidate
                        break
            if op_kind == "extend":
                for runtime_name in _STAR_ITEM_CALLS:
                    operands = [lst, value] if runtime_name != _STAR_ITEM_CALLS[0] else [value]
                    self.builder.call(self.runtime[runtime_name], operands)
                    self._emit_post_call_err_check(
                        getattr(src_expr, "span", None),
                        cpy_release_on_error=tuple(pending_owned),
                        rooted_release_on_error=rooted_on_error,
                        pinned_release_on_error=tuple(pending_pins),
                    )
                if pinned:
                    if pin_entry is not None and pin_entry[1]:
                        self._gc_release(value)
                    pending_pins.remove(pin_entry)
                continue
            value_was_owned = is_cpy and self._cpy_value_is_owned(value)
            v_obj = self._emit_value_as_pcc_object_or_bridge(
                value,
                value_ty,
                "cpy.list.elem" if is_cpy else "list.elem",
                consume_valueclass_payload_fields=
                    self._valueclass_payload_expr_fields_are_owned(src_expr),
                cpy_owned_on_error=tuple(pending_owned),
                rooted_pcc_on_error=rooted_on_error,
                pinned_pcc_on_error=tuple(pending_pins),
            )
            if value_was_owned:
                pending_owned = [
                    owned for owned in pending_owned if owned is not value
                ]
            temp_needs_release = self._container_store_temp_needs_release(
                src_expr,
                value_ty,
                is_cpy,
                v_obj,
            )
            self.builder.call(
                self.runtime["py_list_append"],
                [lst, v_obj],
            )
            release_on_error = ()
            if temp_needs_release and not (
                pin_entry is not None
                and pin_entry[1]
                and v_obj is value
            ):
                release_on_error = (v_obj,)
            self._emit_post_call_err_check(
                getattr(src_expr, "span", None),
                release_on_error=release_on_error,
                cpy_release_on_error=tuple(pending_owned),
                rooted_release_on_error=rooted_on_error,
                pinned_release_on_error=tuple(pending_pins),
            )
            if temp_needs_release:
                self._gc_release(
                    v_obj,
                    self._release_expr_label("container", src_expr),
                )
            elif pin_entry is not None and pin_entry[1]:
                self._gc_release(value)
            if pin_entry is not None:
                pending_pins.remove(pin_entry)
        self._leave_container_temp_root(lst_root)
        return lst

    def _emit_dict_literal_with_splat(self, expr: DictExpr) -> ir.Value:
        # Share the rooted builder with call operands. In particular **m is
        # a mapping-only operation even outside calls, unlike dict.update.
        output = self._emit_slot_call_dict(expr.pairs, expr.span, "dict.splat")
        return self._take_slot_call_root(output)

    # py_int_from_i64 tags every value in this range as inttoptr((v << 1) | 1)
    # -- a pointer-sized immediate, not an allocation.  Keep in sync with
    # ``py_int_from_i64`` in pcc/runtime/py/py_int_core.py; that identity is
    # what lets a constant table become static data.
    _STATIC_TAGGED_INT_MIN = -4611686018427387904
    _STATIC_TAGGED_INT_MAX = 4611686018427387903
    # One pair already pays: the per-pair path emits ~18 calls for it, the
    # static path 16 bytes of data and a share of one call.  Measured on
    # c_parsetab, a threshold of 8 caught only 207 of ~736 inner tables --
    # an LR action table is mostly two- and three-entry rows.
    _STATIC_DICT_MIN_PAIRS = 1

    def _static_literal_int_value(self, expr):
        """The int a literal expression denotes, or None.

        ``-307`` is ``UnaryOp("-", IntLit(307))``, not ``IntLit(-307)``.  An
        LR action table is mostly negative (reduce) entries, so missing this
        left 372 of c_parsetab's 736 inner tables on the per-pair path.
        """
        if type(expr) is IntLit:
            return int(expr.value)
        if type(expr) is UnaryOp and type(expr.operand) is IntLit:
            inner = int(expr.operand.value)
            if expr.op == "-":
                return -inner
            if expr.op == "+":
                return inner
            if expr.op == "~":
                return ~inner
        return None

    def _static_literal_object_constant(self, expr, word_cache=None):
        """The compile-time object pointer for ``expr``, or None.

        Only literals whose runtime object *is* a constant: a pooled immortal
        ``str`` object in the data segment, or a tagged small int.
        """
        value = self._static_literal_int_value(expr)
        if value is not None:
            if self._STATIC_TAGGED_INT_MIN <= value <= self._STATIC_TAGGED_INT_MAX:
                bits = (value << 1) | 1
                if word_cache is not None:
                    return self._static_descriptor_word(bits, word_cache)
                return ir.Constant(_I64, bits).inttoptr(_CSTR)
            return None
        if type(expr) is StrLit:
            return self._emit_str_literal(expr.value).bitcast(_CSTR)
        return None

    def _maybe_emit_static_constant_dict(self, expr: DictExpr):
        """A constant table as static data plus one call, or None.

        The per-pair path emits ``py_dict_set`` wrapped in the rooted-temporary
        protocol.  Measured on ``pcc/frontends/c/parse/c_parsetab.py`` (16,213 pairs):
        300,891 calls in the module initialiser, of which 16,213 were the
        inserts and 263,032 -- 87% -- were pin/store_root/load_ptr/
        frame_leave/unpin/release around operands that are compile-time
        constants.  301 KB of source became 37.5 MB of IR and 4.4 MB of code.

        Key order and last-duplicate-wins match the per-pair path because the
        runtime helper inserts in the same order, and hashing a str or a
        tagged int cannot raise, so no per-pair error edge is lost.
        """
        pairs = expr.pairs
        if len(pairs) < self._STATIC_DICT_MIN_PAIRS:
            return None
        elements = []
        for k_expr, v_expr in pairs:
            k_const = self._static_literal_object_constant(k_expr)
            if k_const is None:
                return None
            v_const = self._static_literal_object_constant(v_expr)
            if v_const is None:
                return None
            elements.append(k_const)
            elements.append(v_const)
        counter = getattr(self, "_static_dict_counter", 0) + 1
        self._static_dict_counter = counter
        arr_ty = ir.ArrayType(_CSTR, len(elements))
        gv = ir.GlobalVariable(
            self.module, arr_ty, name=".pcc.static.dict." + str(counter)
        )
        gv.linkage = "internal"
        gv.global_constant = True
        gv.initializer = ir.Constant(arr_ty, elements)
        zero = ir.Constant(_I32, 0)
        base = self.builder.gep(
            gv, [zero, zero], inbounds=True, name=self._fresh("static.dict.pairs")
        )
        return self.builder.call(
            self.runtime["py_dict_from_static_pairs"],
            [base, ir.Constant(_I64, len(pairs))],
            name=self._fresh("dict.static"),
        )

    def _maybe_emit_static_constant_tuple(self, expr):
        """A constant tuple as static data plus one call, or None.

        Mirrors ``_maybe_emit_static_constant_dict``.  Element order and
        identity are unchanged; constructing a str or tagged-int element
        cannot raise, so no per-element error edge is lost.
        """
        return self._maybe_emit_static_constant_sequence(
            expr.elems, "py_tuple_from_static_items", "tuple"
        )

    _STATIC_AGG_HEADER = {"DictExpr": 2, "TupleExpr": 4, "ListExpr": 6}

    def _static_singleton_marker(self, expr, word_cache=None):
        """Descriptor leaf for None/False/True, or None.

        ``py_static_aggregate_build`` maps 10/12/14 to the immortal
        singletons; like the headers they are even and not 8-aligned.
        """
        if type(expr) is NoneLit:
            marker = 10
        elif type(expr) is BoolLit:
            marker = 14 if expr.value else 12
        else:
            return None
        if word_cache is not None:
            return self._static_descriptor_word(marker, word_cache)
        return ir.Constant(_I64, marker).inttoptr(_CSTR)

    def _static_descriptor_word(self, bits: object, word_cache):
        # Descriptor words are consumed solely by the constant initializer.
        # Share only numeric renderings within this descriptor, never user
        # objects, pooled string operations, or unrelated compiler values.
        if word_cache is None:
            return ir.Constant(_I64, bits).inttoptr(_CSTR)
        word = word_cache.get(bits)
        if word is None:
            word = ir.Constant(_I64, bits).inttoptr(_CSTR)
            if len(word_cache) < 4096:
                word_cache[bits] = word
        return word

    def _static_aggregate_words(self, expr):
        """Descriptor words for a constant aggregate, or None.

        Recursive: a leaf is its compile-time object constant; a nested
        dict/tuple/list contributes a header, a tagged count, and its own
        elements.  Any non-constant element anywhere makes the whole literal
        take the general path.
        """
        words = []
        # Large root aggregates can repeat thousands of numeric words.
        # Do not allocate a memo for ordinary small literals.
        word_cache = None
        if type(expr) is DictExpr:
            if len(expr.pairs) >= 256:
                word_cache = {}
        elif type(expr) is TupleExpr or type(expr) is ListExpr:
            if len(expr.elems) >= 256:
                word_cache = {}
        if self._append_static_aggregate_words(expr, words, word_cache):
            return words
        return None

    def _append_static_aggregate_words(self, expr, words: list, word_cache) -> bool:
        # Only the top-level caller owns the descriptor. Every recursive visit
        # appends to it in the same encounter order; a rejected prefix is
        # simply discarded rather than becoming a partial descriptor.
        leaf = self._static_literal_object_constant(expr, word_cache)
        if leaf is not None:
            words.append(leaf)
            return True
        singleton = self._static_singleton_marker(expr, word_cache)
        if singleton is not None:
            words.append(singleton)
            return True
        header = self._STATIC_AGG_HEADER.get(type(expr).__name__)
        if header is None:
            return False
        words.append(self._static_descriptor_word(header, word_cache))
        if header == 2:
            pairs = expr.pairs
            # A zero-count dictionary is an ordinary fresh mutable value;
            # the descriptor walker uses the same allocation as literal {}.
            words.append(self._static_descriptor_word((len(pairs) << 1) | 1, word_cache))
            for key_expr, value_expr in pairs:
                if isinstance(key_expr, Name) and key_expr.ident == "**":
                    return False
                key = self._static_literal_object_constant(key_expr, word_cache)
                if key is None:
                    return False
                words.append(key)
                if not self._append_static_aggregate_item(value_expr, words, word_cache):
                    return False
            return True
        elems = expr.elems
        if not elems:
            return False
        words.append(self._static_descriptor_word((len(elems) << 1) | 1, word_cache))
        for elem in elems:
            if not self._append_static_aggregate_item(elem, words, word_cache):
                return False
        return True

    def _append_static_aggregate_item(self, expr, words: list, word_cache) -> bool:
        """One item of an aggregate; a constant tuple is there already."""
        constant = constant_tuple(self, expr)
        if constant is None:
            return self._append_static_aggregate_words(expr, words, word_cache)
        words.append(constant.bitcast(_CSTR))
        return True

    def _maybe_emit_static_aggregate(self, expr, label):
        """One global + one runtime call for a nested constant table, or None.

        Runs after the flat all-constant paths declined, so reaching here
        with a descriptor means at least one element is itself an aggregate.
        The descriptor holds no heap pointers; the runtime builds every level
        (see py_static_aggregate_build), which is what keeps the freshly
        built inner objects visible to the collector.
        """
        if os.environ.get("PCC_STATIC_AGGREGATE", "1") in ("0", "off", "no"):
            # Kill switch: the descriptor path is the newest and least
            # exercised of the constant-literal lowerings, so a self-host
            # failure needs a one-variable A/B that does not require
            # reverting source.
            return None
        words = self._static_aggregate_words(expr)
        if words is None or len(words) < 3:
            return None
        return self._emit_static_aggregate_words(words, label)

    def _emit_static_aggregate_words(self, words, label, once=False):
        """One descriptor global plus one build call."""
        base = emit_static_aggregate_descriptor(self, words, label, once)
        return self.builder.call(
            self.runtime["py_static_aggregate_build"],
            [base],
            name=self._fresh(label + ".agg"),
        )

    def _maybe_emit_static_constant_sequence(self, elems, runtime_name, label):
        """Static data plus one call for an all-constant sequence, or None."""
        table = self._static_constant_table(elems, label)
        if table is None:
            return None
        return self.builder.call(
            self.runtime[runtime_name], list(table), name=self._fresh(label + ".static"),
        )

    def _static_constant_table(self, elems, label):
        """The address and length of a table of constant objects, or None."""
        if not elems:
            return None
        constants = []
        for elem in elems:
            const = self._static_literal_object_constant(elem)
            if const is None:
                return None
            constants.append(const)
        counter = getattr(self, "_static_seq_counter", 0) + 1
        self._static_seq_counter = counter
        arr_ty = ir.ArrayType(_CSTR, len(constants))
        gv = ir.GlobalVariable(
            self.module, arr_ty, name=".pcc.static." + label + "." + str(counter)
        )
        gv.linkage = "internal"
        gv.global_constant = True
        gv.initializer = ir.Constant(arr_ty, constants)
        zero = ir.Constant(_I32, 0)
        base = self.builder.gep(
            gv, [zero, zero], inbounds=True,
            name=self._fresh("static." + label + ".items"),
        )
        return base, ir.Constant(_I64, len(constants))

    def _emit_dict_literal(self, expr: DictExpr) -> ir.Value:
        # ``{**m, ...}`` — the lift encodes a ``**mapping`` splat as a pair whose
        # key is the sentinel Name("**"). Route to the splat-aware builder so the
        # sentinel isn't emitted as a real key lookup (which raised a runtime
        # NameError "name '**' is not defined").
        if any(
            isinstance(k_expr, Name) and k_expr.ident == "**"
            for k_expr, _v_expr in expr.pairs
        ):
            return self._emit_dict_literal_with_splat(expr)
        static_dict = self._maybe_emit_static_constant_dict(expr)
        if static_dict is not None:
            return static_dict
        nested_dict = self._maybe_emit_static_aggregate(expr, "dict")
        if nested_dict is not None:
            return nested_dict
        # Native dict insertion may dispatch user ``__hash__``/``__eq__``. A
        # display whose keys may do so evaluates its operands first; any other
        # one is built a pair at a time, which holds fewer owners.
        # CPython-domain operands keep using the separate bridge path below.
        if not any(
            self._expr_looks_cpython(k_expr)
            or self._expr_looks_cpython(v_expr)
            for k_expr, v_expr in expr.pairs
        ):
            if dict_display_evaluates_operands_first(expr.pairs):
                return self._take_slot_call_root(
                    self._emit_slot_call_dict(expr.pairs, expr.span, "dict.display")
                )
            d = self.builder.call(
                self.runtime["py_dict_new_presized"],
                [ir.Constant(_I64, len(expr.pairs))],
                name=self._fresh("dict.new"),
            )
            # py_list_new / py_dict_new / py_tuple_new only allocate; neither they
            # nor anything they call sets a Python exception (py_list_append does,
            # on MemoryError, which is why its check stays).  The check here had no
            # reachable edge and cost two blocks per container literal.
            dict_root = (
                self._enter_fresh_container_temp_root(d, "dict")
                if expr.pairs
                else ir.Constant(_CSTR, None)
            )
            for k_expr, v_expr in expr.pairs:
                k_obj = self._emit_expr_with_cpy_operand_cleanup(
                    k_expr,
                    (),
                    ((d, dict_root),),
                    (),
                    True,
                )
                key_owned = self._container_store_temp_needs_release(
                    k_expr,
                    k_expr.ty,
                    False,
                    k_obj,
                )
                key_pinned = (
                    isinstance(k_obj.type, ir.PointerType)
                    and self._pcc_pointer_source_needs_pin(k_expr)
                )
                key_pin_cleanup = (
                    ((k_obj, key_owned),) if key_pinned else ()
                )
                if not _expr_cannot_raise(k_expr):
                    # Evaluating a constant operand cannot set an exception, so
                    # this check has no reachable edge.  This is NOT the
                    # ``[DENIED]`` conclusion recorded beside
                    # ``_expr_cannot_raise``: the container temp root stays
                    # exactly where it is.  Removing the check removes the
                    # branch, so the managed root state stays linear instead of
                    # joining two disagreeing ones.
                    self._emit_post_call_err_check(
                        getattr(k_expr, "span", None),
                        release_on_error=(
                            (k_obj,) if key_owned and not key_pinned else ()
                        ),
                        rooted_release_on_error=((d, dict_root),),
                        pinned_release_on_error=key_pin_cleanup,
                    )
                v_obj = self._emit_expr_with_cpy_operand_cleanup(
                    v_expr,
                    (),
                    ((d, dict_root),),
                    key_pin_cleanup,
                    True,
                )
                value_owned = self._container_store_temp_needs_release(
                    v_expr,
                    v_expr.ty,
                    False,
                    v_obj,
                )
                value_pinned = (
                    isinstance(v_obj.type, ir.PointerType)
                    and self._pcc_pointer_source_needs_pin(v_expr)
                )
                pinned_on_error = key_pin_cleanup
                if value_pinned:
                    pinned_on_error = pinned_on_error + (
                        (v_obj, value_owned),
                    )
                unpinned_owned_on_error = []
                if key_owned and not key_pinned:
                    unpinned_owned_on_error.append(k_obj)
                if value_owned and not value_pinned:
                    unpinned_owned_on_error.append(v_obj)
                if not _expr_cannot_raise(v_expr):
                    self._emit_post_call_err_check(
                        getattr(v_expr, "span", None),
                        release_on_error=tuple(unpinned_owned_on_error),
                        rooted_release_on_error=((d, dict_root),),
                        pinned_release_on_error=pinned_on_error,
                    )
                self.builder.call(
                    self.runtime["py_dict_set"],
                    [d, k_obj, v_obj],
                )
                if not _dict_literal_key_hash_cannot_raise(k_expr):
                    # The store itself never raises; only hashing the key can,
                    # and a constant literal key is hashable by construction.
                    # Each check costs a py_err_occurred, a compare and two to
                    # three basic blocks, which is what made a constant table
                    # such as pcc/frontends/c/parse/c_parsetab.py 88.9 MB of IR.
                    self._emit_post_call_err_check(
                        getattr(v_expr, "span", None),
                        release_on_error=tuple(unpinned_owned_on_error),
                        rooted_release_on_error=((d, dict_root),),
                        pinned_release_on_error=pinned_on_error,
                    )
                # py_dict_set borrows (balanced store); owned key/value
                # temps must be released here, mirroring py_list_append.
                if key_owned:
                    self._gc_release(
                        k_obj,
                        self._release_expr_label("container", k_expr),
                    )
                if value_owned:
                    self._gc_release(
                        v_obj,
                        self._release_expr_label("container", v_expr),
                    )
            self._leave_container_temp_root(dict_root)
            return d

        items: list[
            tuple[
                ir.Value,
                Type,
                bool,
                bool,
                ir.Value,
                Type,
                bool,
                bool,
                Expr,
                Expr,
            ]
        ] = []
        has_cpy_key = False
        cpy_values = self._cpy_values
        live_cpy_owned: list[ir.Value] = []
        live_pinned_pcc: list[tuple[ir.Value, bool]] = []
        for k_expr, v_expr in expr.pairs:
            k_payload = self._maybe_emit_valueclass_constructor_payload(
                k_expr.ty,
                k_expr,
            )
            if k_payload is not None:
                k = k_payload
            else:
                k = self._emit_expr_with_cpy_operand_cleanup(
                    k_expr,
                    tuple(live_cpy_owned),
                    (),
                    tuple(live_pinned_pcc),
                    keep_object=True,
                )
            if k in cpy_values:
                self._guard_cpy_value_not_null(
                    k,
                    tuple(live_cpy_owned),
                    (),
                    tuple(live_pinned_pcc),
                )
                if self._cpy_value_is_owned(k):
                    live_cpy_owned.append(k)
            k_is_cpy = k in cpy_values
            k_pinned = False
            if (
                isinstance(k.type, ir.PointerType)
                and not k_is_cpy
                and self._pcc_pointer_source_needs_pin(k_expr)
            ):
                k_pinned = True
                live_pinned_pcc.append(
                    (
                        k,
                        self._owned_release_needed(k, k_expr) or self._pcc_pointer_source_is_owned(k_expr),
                    )
                )
            v_payload = self._maybe_emit_valueclass_constructor_payload(
                v_expr.ty,
                v_expr,
            )
            if v_payload is not None:
                v = v_payload
            else:
                if live_cpy_owned or live_pinned_pcc:
                    # Native-callable preference only affects callable object
                    # materialization; preserve the surrounding CPython
                    # cleanup scope while evaluating this value operand.
                    previous_preference = self._prefer_native_callable_values
                    self._prefer_native_callable_values = True
                    try:
                        v = self._emit_expr_with_cpy_operand_cleanup(
                            v_expr,
                            tuple(live_cpy_owned),
                            (),
                            tuple(live_pinned_pcc),
                            keep_object=True,
                        )
                    finally:
                        self._prefer_native_callable_values = previous_preference
                else:
                    v = self._emit_expr_with_native_callable_values(v_expr)
            if v in cpy_values:
                self._guard_cpy_value_not_null(
                    v,
                    tuple(live_cpy_owned),
                    (),
                    tuple(live_pinned_pcc),
                )
                if self._cpy_value_is_owned(v):
                    live_cpy_owned.append(v)
            v_is_cpy = v in cpy_values
            v_pinned = False
            if (
                isinstance(v.type, ir.PointerType)
                and not v_is_cpy
                and self._pcc_pointer_source_needs_pin(v_expr)
            ):
                v_pinned = True
                live_pinned_pcc.append(
                    (
                        v,
                        self._owned_release_needed(v, v_expr) or self._pcc_pointer_source_is_owned(v_expr),
                    )
                )
            items.append(
                (
                    k,
                    k_expr.ty,
                    k_is_cpy,
                    k_pinned,
                    v,
                    v_expr.ty,
                    v_is_cpy,
                    v_pinned,
                    k_expr,
                    v_expr,
                )
            )
            if k_is_cpy:
                has_cpy_key = True
        if has_cpy_key:
            # No pair-count restriction: the loop above evaluates every key
            # and value operand, in source order, before a single
            # ``_emit_cpython_dict_items`` inserts them -- which is what
            # CPython's dict display does too (all operands are pushed, then
            # one ``BUILD_MAP``), so an unhashable key raises only after the
            # later operands have run.
            result = self._emit_cpython_dict_items(
                [
                    (k, k_ty, v, v_ty)
                    for (
                        k,
                        k_ty,
                        _,
                        _,
                        v,
                        v_ty,
                        _,
                        _,
                        _,
                        _,
                    ) in items
                ],
                tuple(live_pinned_pcc),
            )
            for (
                k,
                _k_ty,
                _k_is_cpy,
                k_pinned,
                v,
                _v_ty,
                _v_is_cpy,
                v_pinned,
                k_expr,
                v_expr,
            ) in items:
                if k_pinned:
                    self._gc_release_if_owned(k, k_expr)
                if v_pinned:
                    self._gc_release_if_owned(v, v_expr)
            return result
        if len(items) > 1 and any(
            not isinstance(
                k_expr.ty,
                (BoolType, BytesType, FloatType, IntType, NoneType, StrType),
            )
            for (
                _k,
                _k_ty,
                _k_is_cpy,
                _k_pinned,
                _v,
                _v_ty,
                _v_is_cpy,
                _v_pinned,
                k_expr,
                _v_expr,
            ) in items
        ):
            raise NotImplementedError(
                "multi-pair dict literal with a user-observable key cannot "
                "delay hash/equality dispatch until after later operand "
                "evaluation"
            )
        d = self.builder.call(
            self.runtime["py_dict_new"],
            [],
            name=self._fresh("dict.new"),
        )
        pending_owned = list(live_cpy_owned)
        pending_pins = list(live_pinned_pcc)
        self._emit_post_call_err_check(
            cpy_release_on_error=tuple(pending_owned),
            pinned_release_on_error=tuple(pending_pins),
        )
        dict_root = self._enter_fresh_container_temp_root(d, "dict")
        for (
            k,
            k_ty,
            k_is_cpy,
            k_pinned,
            v,
            v_ty,
            v_is_cpy,
            v_pinned,
            k_expr,
            v_expr,
        ) in items:
            rooted_on_error = ((d, dict_root),)
            k_pin_entry = None
            v_pin_entry = None
            if k_pinned:
                for candidate in pending_pins:
                    if candidate[0] is k:
                        k_pin_entry = candidate
                        break
            if v_pinned:
                for candidate in pending_pins:
                    if candidate[0] is v and candidate is not k_pin_entry:
                        v_pin_entry = candidate
                        break
            k_obj = self._emit_value_as_pcc_object_or_bridge(
                k,
                k_ty,
                "dict.key",
                consume_valueclass_payload_fields=
                    self._valueclass_payload_expr_fields_are_owned(k_expr),
                cpy_owned_on_error=tuple(pending_owned),
                rooted_pcc_on_error=rooted_on_error,
                pinned_pcc_on_error=tuple(pending_pins),
            )
            key_temp_needs_release = self._container_store_temp_needs_release(
                k_expr,
                k_ty,
                k_is_cpy,
                k_obj,
            )
            key_release_on_error = ()
            if key_temp_needs_release and not (
                k_pin_entry is not None
                and k_pin_entry[1]
                and k_obj is k
            ):
                key_release_on_error = (k_obj,)
            self._emit_post_call_err_check(
                getattr(k_expr, "span", None),
                release_on_error=key_release_on_error,
                cpy_release_on_error=tuple(pending_owned),
                rooted_release_on_error=rooted_on_error,
                pinned_release_on_error=tuple(pending_pins),
            )
            value_was_owned = v_is_cpy and self._cpy_value_is_owned(v)
            v_obj = self._emit_value_as_pcc_object_or_bridge(
                v,
                v_ty,
                "cpy.dict.val" if v_is_cpy else "dict.val",
                consume_valueclass_payload_fields=
                    self._valueclass_payload_expr_fields_are_owned(v_expr),
                cpy_owned_on_error=tuple(pending_owned),
                rooted_pcc_on_error=rooted_on_error,
                pinned_pcc_on_error=tuple(pending_pins),
                pcc_release_on_error=key_release_on_error,
            )
            if value_was_owned:
                pending_owned = [
                    owned for owned in pending_owned if owned is not v
                ]
            value_temp_needs_release = self._container_store_temp_needs_release(
                v_expr,
                v_ty,
                v_is_cpy,
                v_obj,
            )
            value_release_on_error = ()
            if value_temp_needs_release and not (
                v_pin_entry is not None
                and v_pin_entry[1]
                and v_obj is v
            ):
                value_release_on_error = (v_obj,)
            self.builder.call(
                self.runtime["py_dict_set"],
                [d, k_obj, v_obj],
            )
            set_release_on_error = []
            for release_value in key_release_on_error + value_release_on_error:
                if not any(
                    existing is release_value
                    for existing in set_release_on_error
                ):
                    set_release_on_error.append(release_value)
            self._emit_post_call_err_check(
                getattr(v_expr, "span", None),
                release_on_error=tuple(set_release_on_error),
                cpy_release_on_error=tuple(pending_owned),
                rooted_release_on_error=rooted_on_error,
                pinned_release_on_error=tuple(pending_pins),
            )
            # py_dict_set borrows (balanced store); owned key/value temps
            # must be released here, mirroring the list-literal path.
            if key_temp_needs_release:
                self._gc_release(
                    k_obj,
                    self._release_expr_label("container", k_expr),
                )
            elif k_pin_entry is not None and k_pin_entry[1]:
                self._gc_release(k)
            if value_temp_needs_release:
                self._gc_release(
                    v_obj,
                    self._release_expr_label("container", v_expr),
                )
            elif v_pin_entry is not None and v_pin_entry[1]:
                self._gc_release(v)
            if k_pin_entry is not None:
                pending_pins.remove(k_pin_entry)
            if v_pin_entry is not None:
                pending_pins.remove(v_pin_entry)
        self._leave_container_temp_root(dict_root)
        return d

    def _emit_dict_builtin(self, expr: Call) -> ir.Value:
        if len(expr.args) > 1:
            raise NotImplementedError(
                f"dict() takes at most 1 positional arg at L2; got {len(expr.args)}"
            )
        # Share the sink-aware owner for empty/keyword/mapping construction.
        # ValueBox projection still owns a separate aggregate-payload ABI;
        # retain that established path until its producer accepts a sink.
        if not any(self._is_valueclass_payload_type(value.ty) for _name, value in expr.kwargs):
            constructed = self._maybe_emit_dict_builtin(expr)
            if constructed is not None:
                return constructed
        out = self.builder.call(
            self.runtime["py_dict_new"],
            [],
            name=self._fresh("dict.new"),
        )
        out_root = self._enter_fresh_container_temp_root(out, "dict")
        if len(expr.args) == 0:
            for kw_name, kw_expr in expr.kwargs:
                key_obj = self._emit_str_literal(kw_name)
                val_obj = self._emit_expr_with_cpy_operand_cleanup(
                    kw_expr,
                    (),
                    ((out, out_root),),
                    (),
                    True,
                )
                self.builder.call(
                    self.runtime["py_dict_set"],
                    [out, key_obj, val_obj],
                )
            self._leave_container_temp_root(out_root)
            return out

        src_expr = expr.args[0]
        # Nested error edges (e.g. the source list literal's own allocation
        # checks) must leave ``out_root`` before joining the outer error
        # path, or the precise stack-map join sees imbalanced root state.
        src_val = self._emit_expr_with_cpy_operand_cleanup(
            src_expr,
            (),
            ((out, out_root),),
        )
        src_obj = marshal.marshal_to_object(
            self.builder,
            self.module,
            self.runtime,
            src_val,
            src_expr.ty,
        )
        fn = self.current_function
        src_is_dyn = isinstance(src_expr.ty, DynType)
        if not src_is_dyn and not isinstance(
            src_expr.ty, (DictType, ListType, TupleType)
        ):
            # The walk below indexes the source positionally, which only a
            # list or tuple of pairs supports.  Every other statically known
            # type either cannot hold pairs (int, str, ...) or cannot be
            # indexed positionally (set), and previously fell through to
            # py_obj_len's silent 0 / py_obj_getitem's silent NULL and
            # produced an empty or corrupt dict with no error.  Fail closed
            # at runtime (a set of pairs is CPython-legal but unimplemented
            # here — the diagnostic is the documented interim).
            self._leave_container_temp_root(out_root)
            self._gc_release(out, self._release_context_label("dict.new"))
            message = self._ptr_to_cstr(
                self._cstr_global(
                    "dict() argument must be a mapping or a "
                    "list/tuple of pairs",
                    ".dict.dyn.typeerror",
                )
            )
            exc = self.builder.call(
                self.runtime["py_exc_new"],
                [ir.Constant(_I64, 3), message],
                name=self._fresh("dict.static.exc"),
            )
            self.builder.call(self.runtime["py_raise"], [exc])
            err_target = (
                self._current_try_err_block() or self._ensure_fn_err_exit()
            )
            self.builder.branch(err_target)
            cont_bb = fn.append_basic_block(
                name=self._fresh("dict.static.badtype.cont")
            )
            # Unreachable continuation: the enclosing statement emitter
            # keeps building here and terminates the block as usual.
            self.builder.position_at_end(cont_bb)
            return out
        cond_bb = fn.append_basic_block(name=self._fresh("dict.from.cond"))
        body_bb = fn.append_basic_block(name=self._fresh("dict.from.body"))
        step_bb = fn.append_basic_block(name=self._fresh("dict.from.step"))
        end_bb = fn.append_basic_block(name=self._fresh("dict.from.end"))
        if src_is_dyn:
            # The positional pairs walk below silently mis-handles a
            # dyn-held source: for a runtime dict, py_obj_getitem(d, i) is a
            # KEY lookup (raising KeyError mid-walk with no check); for a
            # non-iterable, py_obj_len returns 0 WITHOUT raising and the
            # result was a silent empty dict.  Dispatch on the runtime tag:
            # dict -> shallow copy (CPython semantics, via the moving-GC-safe
            # py_dict_update); list/tuple -> the pairs walk; anything else ->
            # fail closed with TypeError.
            tag = self.builder.call(
                self.runtime["py_obj_type_tag"],
                [src_obj],
                name=self._fresh("dict.src.tag"),
            )
            copy_bb = fn.append_basic_block(
                name=self._fresh("dict.dyn.copy")
            )
            notdict_bb = fn.append_basic_block(
                name=self._fresh("dict.dyn.notdict")
            )
            pairs_bb = fn.append_basic_block(
                name=self._fresh("dict.dyn.pairs")
            )
            bad_bb = fn.append_basic_block(
                name=self._fresh("dict.dyn.notiterable")
            )
            is_dict = self.builder.icmp_signed(
                "==",
                tag,
                ir.Constant(_I64, PY_TYPE_DICT),
                name=self._fresh("dict.src.is.dict"),
            )
            self.builder.cbranch(is_dict, copy_bb, notdict_bb)
            self.builder.position_at_end(notdict_bb)
            is_list = self.builder.icmp_signed(
                "==",
                tag,
                ir.Constant(_I64, PY_TYPE_LIST),
                name=self._fresh("dict.src.is.list"),
            )
            is_tuple = self.builder.icmp_signed(
                "==",
                tag,
                ir.Constant(_I64, PY_TYPE_TUPLE),
                name=self._fresh("dict.src.is.tuple"),
            )
            pairs_ok = self.builder.or_(
                is_list,
                is_tuple,
                name=self._fresh("dict.src.pairs.ok"),
            )
            self.builder.cbranch(pairs_ok, pairs_bb, bad_bb)
            self.builder.position_at_end(bad_bb)
            self._leave_container_temp_root(out_root)
            self._gc_release(out, self._release_context_label("dict.new"))
            message = self._ptr_to_cstr(
                self._cstr_global(
                    "dict() argument must be a mapping or a "
                    "list/tuple of pairs",
                    ".dict.dyn.typeerror",
                )
            )
            exc = self.builder.call(
                self.runtime["py_exc_new"],
                [ir.Constant(_I64, 3), message],
                name=self._fresh("dict.dyn.exc"),
            )
            self.builder.call(self.runtime["py_raise"], [exc])
            err_target = (
                self._current_try_err_block() or self._ensure_fn_err_exit()
            )
            self.builder.branch(err_target)
            self.builder.position_at_end(copy_bb)
            self.builder.call(
                self.runtime["py_dict_update"],
                [out, src_obj],
            )
            self.builder.branch(end_bb)
            self.builder.position_at_end(pairs_bb)
        n_val = self.builder.call(
            self.runtime["py_obj_len"],
            [src_obj],
            name=self._fresh("dict.src.len"),
        )
        idx_slot = self._alloca_in_entry(_I64, name="dict.src.idx.addr")
        self.builder.store(ir.Constant(_I64, 0), idx_slot)
        self.builder.branch(cond_bb)

        self.builder.position_at_end(cond_bb)
        cur = self.builder.load(idx_slot, name=self._fresh("dict.src.idx"))
        cond = self.builder.icmp_signed(
            "<",
            cur,
            n_val,
            name=self._fresh("dict.src.more"),
        )
        self.builder.cbranch(cond, body_bb, end_bb)

        self.builder.position_at_end(body_bb)
        idx_box = self.builder.call(
            self.runtime["py_int_from_i64"],
            [cur],
            name=self._fresh("dict.src.idx.box"),
        )
        pair_obj = self.builder.call(
            self.runtime["py_obj_getitem"],
            [src_obj, idx_box],
            name=self._fresh("dict.src.pair"),
        )
        zero_box = self.builder.call(
            self.runtime["py_int_from_i64"],
            [ir.Constant(_I64, 0)],
            name=self._fresh("dict.pair.zero"),
        )
        one_box = self.builder.call(
            self.runtime["py_int_from_i64"],
            [ir.Constant(_I64, 1)],
            name=self._fresh("dict.pair.one"),
        )
        key_obj = self.builder.call(
            self.runtime["py_obj_getitem"],
            [pair_obj, zero_box],
            name=self._fresh("dict.pair.key"),
        )
        val_obj = self.builder.call(
            self.runtime["py_obj_getitem"],
            [pair_obj, one_box],
            name=self._fresh("dict.pair.val"),
        )
        loop_temps = (
            val_obj,
            key_obj,
            pair_obj,
            one_box,
            zero_box,
            idx_box,
        )
        if src_is_dyn:
            # A dyn pair element can be a user-class object whose __getitem__
            # raises; the loop temps and the dict under construction are live
            # owned references on that edge.
            self._emit_post_call_err_check(
                src_expr.span,
                release_on_error=loop_temps,
                rooted_release_on_error=((out, out_root),),
            )
            # py_obj_getitem returns NULL WITHOUT raising for unsupported
            # tags (py_obj_ops_dispatch.c), so a non-pair element (e.g.
            # dict([(1, 2), 3])) produced NULL key/value here and previously
            # fed them straight into py_dict_set.  Fail closed.
            key_null = self.builder.icmp_unsigned(
                "==",
                key_obj,
                ir.Constant(key_obj.type, None),
                name=self._fresh("dict.pair.key.null"),
            )
            val_null = self.builder.icmp_unsigned(
                "==",
                val_obj,
                ir.Constant(val_obj.type, None),
                name=self._fresh("dict.pair.val.null"),
            )
            pair_bad = self.builder.or_(
                key_null,
                val_null,
                name=self._fresh("dict.pair.bad"),
            )
            badpair_bb = fn.append_basic_block(
                name=self._fresh("dict.pair.notpair")
            )
            pair_ok_bb = fn.append_basic_block(
                name=self._fresh("dict.pair.ok")
            )
            self.builder.cbranch(pair_bad, badpair_bb, pair_ok_bb)
            self.builder.position_at_end(badpair_bb)
            for temp in loop_temps:
                self._gc_release(
                    temp, self._release_context_label("dict.pair.bad")
                )
            self._leave_container_temp_root(out_root)
            self._gc_release(out, self._release_context_label("dict.new"))
            message = self._ptr_to_cstr(
                self._cstr_global(
                    "dict() iterable element is not a pair",
                    ".dict.pair.typeerror",
                )
            )
            exc = self.builder.call(
                self.runtime["py_exc_new"],
                [ir.Constant(_I64, 3), message],
                name=self._fresh("dict.pair.exc"),
            )
            self.builder.call(self.runtime["py_raise"], [exc])
            err_target = (
                self._current_try_err_block() or self._ensure_fn_err_exit()
            )
            self.builder.branch(err_target)
            self.builder.position_at_end(pair_ok_bb)
        self.builder.call(
            self.runtime["py_dict_set"],
            [out, key_obj, val_obj],
        )
        # py_dict_set RETAINS what it stores; every loop temp above is a NEW
        # ref (py_obj_getitem, py_int_from_i64), so without these releases
        # dict(pairs) leaked pair/key/value per entry — on the NORMAL path.
        # pcc_gc_release is NULL- and tagged-int-safe.
        for temp in loop_temps:
            self._gc_release(
                temp, self._release_context_label("dict.pair.temp")
            )
        if not self._builder_block_is_terminated():
            self.builder.branch(step_bb)

        self.builder.position_at_end(step_bb)
        cur2 = self.builder.load(idx_slot, name=self._fresh("dict.src.idx2"))
        nxt = self.builder.add(
            cur2,
            ir.Constant(_I64, 1),
            name=self._fresh("dict.src.next"),
        )
        self.builder.store(nxt, idx_slot)
        self.builder.branch(cond_bb)

        self.builder.position_at_end(end_bb)
        for kw_name, kw_expr in expr.kwargs:
            key_obj = self._emit_str_literal(kw_name)
            val_obj = self._emit_expr_with_cpy_operand_cleanup(
                kw_expr,
                (),
                ((out, out_root),),
                (),
                True,
            )
            self.builder.call(
                self.runtime["py_dict_set"],
                [out, key_obj, val_obj],
            )
        self._leave_container_temp_root(out_root)
        return out

    def _emit_suspending_tuple_literal(self, expr: TupleExpr, build_slot, item_slot) -> ir.Value:
        """Build a tuple in managed generator state, one operand at a time.

        A partially evaluated literal cannot keep earlier operands in SSA or
        stack-only temporary roots: a later operand can resume through a fresh
        activation. A private list also expands starred operands at their source
        position; no partially constructed container escapes to Python code.
        """
        builder = self.builder.call(
            self.runtime["py_list_new"], [ir.Constant(_I64, 0)],
            name=self._fresh("tuple.resume.builder"),
        )
        self.builder.call(
            self.runtime["pcc_gc_store_root_take"],
            [self._as_gc_ptr(build_slot), builder],
        )
        cleanup = self.current_function.append_basic_block(
            name=self._fresh("tuple.resume.error"),
        )
        saved_error = self._push_try_err_block(cleanup)
        saved_cpy_error = self._cpy_operand_cleanup_block
        self._cpy_operand_cleanup_block = cleanup
        try:
            for element in expr.elems:
                is_splat = (
                    isinstance(element, Call)
                    and isinstance(element.func, Name)
                    and element.func.ident in ("*", "__starred__")
                    and len(element.args) == 1
                )
                operand = element.args[0] if is_splat else element
                value = self._emit_expr_as_pcc_object(operand)
                owned = self._container_store_temp_needs_release(
                    operand, operand.ty, False, value,
                )
                store = "pcc_gc_store_root_take" if owned else "pcc_gc_store_root"
                self.builder.call(
                    self.runtime[store], [self._as_gc_ptr(item_slot), value],
                )
                container = self.builder.call(
                    self.runtime["pcc_gc_load_ptr"],
                    [ir.Constant(_CSTR, None), self._as_gc_ptr(build_slot)],
                    name=self._fresh("tuple.resume.container"),
                )
                item = self.builder.call(
                    self.runtime["pcc_gc_load_ptr"],
                    [ir.Constant(_CSTR, None), self._as_gc_ptr(item_slot)],
                    name=self._fresh("tuple.resume.item"),
                )
                for runtime_name in _STAR_ITEM_CALLS if is_splat else ("py_list_append",):
                    operands = [container, item] if runtime_name != _STAR_ITEM_CALLS[0] else [item]
                    self.builder.call(self.runtime[runtime_name], operands)
                    self._emit_post_call_err_check(operand.span)
                self.builder.call(
                    self.runtime["pcc_gc_store_root"],
                    [self._as_gc_ptr(item_slot), ir.Constant(_CSTR, None)],
                )
            container = self.builder.call(
                self.runtime["pcc_gc_load_ptr"],
                [ir.Constant(_CSTR, None), self._as_gc_ptr(build_slot)],
                name=self._fresh("tuple.resume.complete"),
            )
            result = self.builder.call(
                self.runtime["py_tuple_from_list"], [container],
                name=self._fresh("tuple.resume.result"),
            )
            self.builder.call(
                self.runtime["pcc_gc_store_root_take"],
                [self._as_gc_ptr(item_slot), result],
            )
            self._emit_post_call_err_check(expr.span)
        finally:
            self._restore_try_err_block(saved_error)
            self._cpy_operand_cleanup_block = saved_cpy_error
        self.builder.call(
            self.runtime["pcc_gc_store_root"],
            [self._as_gc_ptr(build_slot), ir.Constant(_CSTR, None)],
        )
        result = self.builder.call(
            self.runtime["pcc_gc_load_ptr"],
            [ir.Constant(_CSTR, None), self._as_gc_ptr(item_slot)],
            name=self._fresh("tuple.resume.take"),
        )
        # Transfer the slot's owner with no call/park between reload and return.
        self.builder.store(ir.Constant(_CSTR, None), item_slot)
        self._note_owned_object_value(result)
        continuation = self.builder._block
        self.builder.position_at_end(cleanup)
        for slot in (item_slot, build_slot):
            self.builder.call(
                self.runtime["pcc_gc_store_root"],
                [self._as_gc_ptr(slot), ir.Constant(_CSTR, None)],
            )
        self.builder.branch(saved_error or self._ensure_fn_err_exit())
        self.builder.position_at_end(continuation)
        return result

    def _hold_display_item(self, value, expr, later):
        """The value of the item ``expr`` until the display is made, and
        whether the display owns it.

        A borrowed value gets a reference where one of the ``later`` items can
        run code: that may bind the global or the captured name that the value
        was read from. A private local that no later item binds keeps it.
        """
        if self._owned_release_needed(value, expr) or self._pcc_pointer_source_is_owned(expr):
            return value, True
        if (all(isinstance(item, PLAIN_OPERANDS) for item in later)
                or name_keeps_operand(self, expr, later)):
            return value, False
        held = self._gc_retain(value, name=self._fresh("display.held"))
        self._note_owned_object_value(held)
        return held, True

    def _makes_display_in_one_call(self, elems) -> bool:
        """Whether one call makes a tuple or list of ``elems`` when their
        values are there. A long one gets them one by one, so few of them
        live at once."""
        return self.builder._direct_indexed_no_text and 1 <= len(elems) <= _SHORT_DISPLAY

    def _stores_display_items_at_once(self, elems) -> bool:
        """Whether each item goes into the tuple or list before the next one is
        evaluated, whatever its type.

        Items that wait for the last one are all released on the error edge of
        every later item: the code of a display then grows with the square of
        its length. A short one may hold them. An item may be an object of
        CPython only where the module has such a name.
        """
        return len(elems) > _SHORT_DISPLAY and not (
            any(self._cpy_module_flags.values()) or any(self._cpy_env_flags.values())
        )

    def _emit_display_of_values(self, maker: str, items, pins, span) -> ir.Value:
        """The tuple or list of a display by one call of ``maker``. ``items``
        has the value, type and expression of each item.

        The object gets the reference of each value that the display owns, and
        the call takes it from there whatever its answer is; until then an
        error releases them: ``pins`` as they are, and a value that was boxed
        for its item.
        """
        words: list[ir.Value] = []
        boxed: list[ir.Value] = []
        sources: list[ir.Value] = []
        given = 0
        for index, (value, value_ty, source) in enumerate(items):
            word = self._emit_value_as_pcc_object_or_bridge(
                value, value_ty, "display.item",
                consume_valueclass_payload_fields=self._valueclass_payload_expr_fields_are_owned(source),
                pinned_pcc_on_error=tuple(pins),
                pcc_release_on_error=tuple(boxed),
            )
            owned = any(pin[0] is value and pin[1] for pin in pins)
            if owned and word is value:
                given |= 1 << index
            elif self._container_store_temp_needs_release(source, value_ty, False, word):
                given |= 1 << index
                boxed.append(word)
            elif owned:
                sources.append(value)
            words.append(word)
        array = call_words_array(self, len(words), "display.items")
        for index, word in enumerate(words):
            self.builder.store(
                self._as_gc_ptr(word),
                self.builder.gep(array, [ir.Constant(_I32, 0), ir.Constant(_I32, index)], inbounds=True),
            )
        made = self.builder.call(
            self.runtime[maker],
            [self._as_gc_ptr(array), ir.Constant(_I64, len(words)), ir.Constant(_I64, given)],
            name=self._fresh("display.made"),
        )
        self._emit_post_call_err_check(
            span, pinned_release_on_error=tuple((value, True) for value in sources), error_value=made,
        )
        for value in sources:
            self._gc_release(value)
        return made

    def _emit_tuple_literal(self, expr: TupleExpr) -> ir.Value:
        constant = constant_tuple(self, expr)
        if constant is not None:
            return constant
        # Internal call-argument tuples have no source span and are not part
        # of the generator's source-AST frame plan (e.g. a zero-argument f()).
        if self._generator_ctx_stack and expr.span is not None:
            slots = self._generator_ctx_stack[-1]["frame_slots"]
            hidden = self._generator_tuple_build_name(expr)
            frame_entry = slots.get(hidden)
            if frame_entry is not None:
                return self._emit_suspending_tuple_literal(
                    expr, frame_entry[1], slots[hidden + "_item"][1],
                )
        static_tuple = self._maybe_emit_static_constant_tuple(expr)
        if static_tuple is not None:
            return static_tuple
        nested_tuple = self._maybe_emit_static_aggregate(expr, "tuple")
        if nested_tuple is not None:
            return nested_tuple
        has_splat = any(
            isinstance(el, Call)
            and isinstance(el.func, Name)
            and el.func.ident in ("*", "__starred__")
            and len(el.args) == 1
            for el in expr.elems
        )
        has_nonterminal_splat = any(
            isinstance(el, Call)
            and isinstance(el.func, Name)
            and el.func.ident in ("*", "__starred__")
            and len(el.args) == 1
            and index + 1 < len(expr.elems)
            for index, el in enumerate(expr.elems)
        )
        at_once = self._stores_display_items_at_once(expr.elems)
        if (has_nonterminal_splat or has_splat and at_once) and not any(
            self._expr_looks_cpython(
                el.args[0]
                if (
                    isinstance(el, Call)
                    and isinstance(el.func, Name)
                    and el.func.ident in ("*", "__starred__")
                    and len(el.args) == 1
                )
                else el
            )
            for el in expr.elems
        ):
            return self._emit_native_splat_sequence_at_source_position(
                expr.elems,
                tuple_result=True,
            )
        if not has_splat:
            in_one_call = self._makes_display_in_one_call(expr.elems)
            if not in_one_call and not any(
                self._expr_looks_cpython(el)
                or isinstance(el.ty, DynType) and not at_once
                or self._is_valueclass_payload_type(el.ty)
                for el in expr.elems
            ):
                n = len(expr.elems)
                n_val = ir.Constant(_I64, n)
                tup = self.builder.call(
                    self.runtime["py_tuple_new"],
                    [n_val],
                    name=self._fresh("tup.new"),
                )
                # py_list_new / py_dict_new / py_tuple_new only allocate; neither they
                # nor anything they call sets a Python exception (py_list_append does,
                # on MemoryError, which is why its check stays).  The check here had no
                # reachable edge and cost two blocks per container literal.
                tup_root = (
                    self._enter_fresh_container_temp_root(tup, "tuple")
                    if expr.elems
                    else ir.Constant(_CSTR, None)
                )
                for i, el in enumerate(expr.elems):
                    v_obj = self._emit_expr_with_cpy_operand_cleanup(
                        el,
                        (),
                        ((tup, tup_root),),
                        (),
                        True,
                    )
                    idx = ir.Constant(_I64, i)
                    release_temp = self._container_store_temp_needs_release(
                        el,
                        el.ty,
                        v_obj in self._cpy_values,
                        v_obj,
                    )
                    temp_pinned = (
                        isinstance(v_obj.type, ir.PointerType)
                        and self._pcc_pointer_source_needs_pin(el)
                    )
                    self.builder.call(
                        self.runtime["py_tuple_set_item"],
                        [tup, idx, v_obj],
                    )
                    if not _expr_cannot_raise(el):
                        # py_tuple_set_item is a plain store and never raises
                        # (unlike py_list_append, which raises MemoryError when
                        # the backing array cannot grow), so with a constant
                        # element there is no exceptional edge to publish.
                        self._emit_post_call_err_check(
                            getattr(el, "span", None),
                            release_on_error=(
                                (v_obj,)
                                if release_temp and not temp_pinned
                                else ()
                            ),
                            rooted_release_on_error=((tup, tup_root),),
                            pinned_release_on_error=(
                                ((v_obj, release_temp),) if temp_pinned else ()
                            ),
                        )
                    if release_temp:
                        self._gc_release(
                            v_obj,
                            self._release_expr_label("container", el),
                        )
                self._leave_container_temp_root(tup_root)
                return tup

            ops: list[tuple[str, ir.Value, Type, bool, bool, Expr]] = []
            live_cpy_owned: list[ir.Value] = []
            live_pinned_pcc: list[tuple[ir.Value, bool]] = []
            for el_index, el in enumerate(expr.elems):
                valueclass_payload = self._maybe_emit_valueclass_constructor_payload(
                    el.ty,
                    el,
                )
                if valueclass_payload is not None:
                    v = valueclass_payload
                else:
                    v = self._emit_expr_with_cpy_operand_cleanup(
                        el,
                        tuple(live_cpy_owned),
                        (),
                        tuple(live_pinned_pcc),
                        keep_object=True,
                    )
                is_cpy = v in self._cpy_values
                if is_cpy:
                    self._guard_cpy_value_not_null(
                        v,
                        tuple(live_cpy_owned),
                        (),
                        tuple(live_pinned_pcc),
                    )
                    if self._cpy_value_is_owned(v):
                        live_cpy_owned.append(v)
                pinned = False
                if (
                    isinstance(v.type, ir.PointerType)
                    and not is_cpy
                    and self._pcc_pointer_source_needs_pin(el)
                ):
                    pinned = True
                    v, owned = self._hold_display_item(v, el, expr.elems[el_index + 1:])
                    live_pinned_pcc.append((v, owned))
                ops.append(("append", v, el.ty, is_cpy, pinned, el))
            if in_one_call and not any(op[3] for op in ops):
                return self._emit_display_of_values(
                    "py_tuple_of_values", [(op[1], op[2], op[5]) for op in ops], live_pinned_pcc, expr.span,
                )
            n = len(ops)
            n_val = ir.Constant(_I64, n)
            tup = self.builder.call(
                self.runtime["py_tuple_new"],
                [n_val],
                name=self._fresh("tup.new"),
            )
            pending_owned = list(live_cpy_owned)
            pending_pins = list(live_pinned_pcc)
            self._emit_post_call_err_check(
                cpy_release_on_error=tuple(pending_owned),
                pinned_release_on_error=tuple(pending_pins),
            )
            tup_root = self._enter_fresh_container_temp_root(tup, "tuple")
            for i, (
                _op_kind,
                value,
                value_ty,
                is_cpy,
                pinned,
                src_expr,
            ) in enumerate(ops):
                rooted_on_error = ((tup, tup_root),)
                pin_entry = None
                if pinned:
                    for candidate in pending_pins:
                        if candidate[0] is value:
                            pin_entry = candidate
                            break
                value_was_owned = is_cpy and self._cpy_value_is_owned(value)
                v_obj = self._emit_value_as_pcc_object_or_bridge(
                    value,
                    value_ty,
                    "cpy.tup.elem" if is_cpy else "tup.elem",
                    consume_valueclass_payload_fields=
                        self._valueclass_payload_expr_fields_are_owned(src_expr),
                    cpy_owned_on_error=tuple(pending_owned),
                    rooted_pcc_on_error=rooted_on_error,
                    pinned_pcc_on_error=tuple(pending_pins),
                )
                if value_was_owned:
                    pending_owned = [
                        owned for owned in pending_owned if owned is not value
                    ]
                idx = ir.Constant(_I64, i)
                self.builder.call(
                    self.runtime["py_tuple_set_item"],
                    [tup, idx, v_obj],
                )
                temp_needs_release = self._container_store_temp_needs_release(
                    src_expr,
                    value_ty,
                    is_cpy,
                    v_obj,
                )
                release_on_error = ()
                if temp_needs_release and not (
                    pin_entry is not None
                    and pin_entry[1]
                    and v_obj is value
                ):
                    release_on_error = (v_obj,)
                self._emit_post_call_err_check(
                    getattr(src_expr, "span", None),
                    release_on_error=release_on_error,
                    cpy_release_on_error=tuple(pending_owned),
                    rooted_release_on_error=rooted_on_error,
                    pinned_release_on_error=tuple(pending_pins),
                )
                if temp_needs_release:
                    self._gc_release(
                        v_obj,
                        self._release_expr_label("container", src_expr),
                    )
                elif pin_entry is not None and pin_entry[1]:
                    self._gc_release(value)
                if pin_entry is not None:
                    pending_pins.remove(pin_entry)
            self._leave_container_temp_root(tup_root)
            return tup

        ops: list[tuple[str, ir.Value, Type, bool, bool, Expr]] = []
        cpy_extend = False
        live_cpy_owned: list[ir.Value] = []
        live_pinned_pcc: list[tuple[ir.Value, bool]] = []
        for el_index, el in enumerate(expr.elems):
            if (
                isinstance(el, Call)
                and isinstance(el.func, Name)
                and el.func.ident in ("*", "__starred__")
                and len(el.args) == 1
            ):
                # No position restriction: every operand is evaluated here in
                # source order and recorded as an ``extend``/``append`` op, and
                # both consumers below replay ``ops`` in that same order.  A
                # splat is therefore expanded where it is written, so
                # ``[a, *b, c]`` and ``[*b, *c]`` need no special case.
                inner = self._emit_expr_with_cpy_operand_cleanup(
                    el.args[0],
                    tuple(live_cpy_owned),
                    (),
                    tuple(live_pinned_pcc),
                )
                is_cpy = inner in self._cpy_values
                if is_cpy:
                    self._guard_cpy_value_not_null(
                        inner,
                        tuple(live_cpy_owned),
                        (),
                        tuple(live_pinned_pcc),
                    )
                    if self._cpy_value_is_owned(inner):
                        live_cpy_owned.append(inner)
                pinned = False
                if (
                    isinstance(inner.type, ir.PointerType)
                    and not is_cpy
                    and self._pcc_pointer_source_needs_pin(el.args[0])
                ):
                    pinned = True
                    live_pinned_pcc.append(
                        (
                            inner,
                            self._owned_release_needed(inner, el.args[0]) or self._pcc_pointer_source_is_owned(el.args[0]),
                        )
                    )
                ops.append(
                    ("extend", inner, el.args[0].ty, is_cpy, pinned, el.args[0])
                )
                if is_cpy:
                    cpy_extend = True
                continue
            valueclass_payload = self._maybe_emit_valueclass_constructor_payload(
                el.ty,
                el,
            )
            if valueclass_payload is not None:
                v = valueclass_payload
            else:
                v = self._emit_expr_with_cpy_operand_cleanup(
                    el,
                    tuple(live_cpy_owned),
                    (),
                    tuple(live_pinned_pcc),
                    keep_object=True,
                )
            is_cpy = v in self._cpy_values
            if is_cpy:
                self._guard_cpy_value_not_null(
                    v,
                    tuple(live_cpy_owned),
                    (),
                    tuple(live_pinned_pcc),
                )
                if self._cpy_value_is_owned(v):
                    live_cpy_owned.append(v)
            pinned = False
            if (
                isinstance(v.type, ir.PointerType)
                and not is_cpy
                and self._pcc_pointer_source_needs_pin(el)
            ):
                pinned = True
                v, owned = self._hold_display_item(v, el, expr.elems[el_index + 1:])
                live_pinned_pcc.append((v, owned))
            ops.append(("append", v, el.ty, is_cpy, pinned, el))
        if cpy_extend:
            result = self._emit_cpython_tuple_ops(
                [(kind, value, ty) for kind, value, ty, _, _, _ in ops],
                tuple(live_pinned_pcc),
            )
            for _op_kind, value, _value_ty, _is_cpy, pinned, src_expr in ops:
                if pinned:
                    self._gc_release_if_owned(value, src_expr)
            return result
        lst = self.builder.call(
            self.runtime["py_list_new"],
            [ir.Constant(_I64, 0)],
            name=self._fresh("tup.splat.list"),
        )
        pending_owned = list(live_cpy_owned)
        pending_pins = list(live_pinned_pcc)
        self._emit_post_call_err_check(
            cpy_release_on_error=tuple(pending_owned),
            pinned_release_on_error=tuple(pending_pins),
        )
        lst_root = self._enter_fresh_container_temp_root(lst, "tuple.splat.list")
        for op_kind, value, value_ty, is_cpy, pinned, src_expr in ops:
            rooted_on_error = ((lst, lst_root),)
            pin_entry = None
            if pinned:
                for candidate in pending_pins:
                    if candidate[0] is value:
                        pin_entry = candidate
                        break
            if op_kind == "extend":
                for runtime_name in _STAR_ITEM_CALLS:
                    operands = [lst, value] if runtime_name != _STAR_ITEM_CALLS[0] else [value]
                    self.builder.call(self.runtime[runtime_name], operands)
                    self._emit_post_call_err_check(
                        getattr(src_expr, "span", None),
                        cpy_release_on_error=tuple(pending_owned),
                        rooted_release_on_error=rooted_on_error,
                        pinned_release_on_error=tuple(pending_pins),
                    )
                if pinned:
                    if pin_entry is not None and pin_entry[1]:
                        self._gc_release(value)
                    pending_pins.remove(pin_entry)
                continue
            value_was_owned = is_cpy and self._cpy_value_is_owned(value)
            v_obj = self._emit_value_as_pcc_object_or_bridge(
                value,
                value_ty,
                "cpy.tup.splat.elem" if is_cpy else "tup.splat.elem",
                cpy_owned_on_error=tuple(pending_owned),
                rooted_pcc_on_error=rooted_on_error,
                pinned_pcc_on_error=tuple(pending_pins),
            )
            if value_was_owned:
                pending_owned = [
                    owned for owned in pending_owned if owned is not value
                ]
            self.builder.call(
                self.runtime["py_list_append"],
                [lst, v_obj],
            )
            temp_needs_release = self._container_store_temp_needs_release(
                src_expr,
                value_ty,
                is_cpy,
                v_obj,
            )
            release_on_error = ()
            if temp_needs_release and not (
                pin_entry is not None
                and pin_entry[1]
                and v_obj is value
            ):
                release_on_error = (v_obj,)
            self._emit_post_call_err_check(
                getattr(src_expr, "span", None),
                release_on_error=release_on_error,
                cpy_release_on_error=tuple(pending_owned),
                rooted_release_on_error=rooted_on_error,
                pinned_release_on_error=tuple(pending_pins),
            )
            if temp_needs_release:
                self._gc_release(v_obj)
            elif pin_entry is not None and pin_entry[1]:
                self._gc_release(value)
            if pin_entry is not None:
                pending_pins.remove(pin_entry)
        n_val = self.builder.call(
            self.runtime["py_list_len"],
            [lst],
            name=self._fresh("tup.splat.len"),
        )
        self._emit_post_call_err_check(
            rooted_release_on_error=((lst, lst_root),),
        )
        tup = self.builder.call(
            self.runtime["py_tuple_new"],
            [n_val],
            name=self._fresh("tup.splat.new"),
        )
        self._emit_post_call_err_check(
            rooted_release_on_error=((lst, lst_root),),
        )
        tup_root = self._enter_fresh_container_temp_root(tup, "tuple.splat")
        fn = self.current_function
        idx_slot = self._alloca_in_entry(_I64, name="tup.splat.idx.addr")
        self.builder.store(ir.Constant(_I64, 0), idx_slot)
        cond_bb = fn.append_basic_block(name=self._fresh("tup.sp.cond"))
        body_bb = fn.append_basic_block(name=self._fresh("tup.sp.body"))
        step_bb = fn.append_basic_block(name=self._fresh("tup.sp.step"))
        end_bb = fn.append_basic_block(name=self._fresh("tup.sp.end"))
        self.builder.branch(cond_bb)
        self.builder.position_at_end(cond_bb)
        cur = self.builder.load(idx_slot, name=self._fresh("tup.sp.i"))
        cond = self.builder.icmp_signed(
            "<",
            cur,
            n_val,
            name=self._fresh("tup.sp.i1"),
        )
        self.builder.cbranch(cond, body_bb, end_bb)
        self.builder.position_at_end(body_bb)
        elem = self.builder.call(
            self.runtime["py_list_get"],
            [lst, cur],
            name=self._fresh("tup.sp.elem"),
        )
        self._emit_post_call_err_check(
            rooted_release_on_error=((tup, tup_root), (lst, lst_root)),
        )
        self.builder.call(
            self.runtime["py_tuple_set_item"],
            [tup, cur, elem],
        )
        self._emit_post_call_err_check(
            release_on_error=(elem,),
            rooted_release_on_error=((tup, tup_root), (lst, lst_root)),
        )
        self._gc_release(elem)
        self.builder.branch(step_bb)
        self.builder.position_at_end(step_bb)
        nxt = self.builder.add(
            cur,
            ir.Constant(_I64, 1),
            name=self._fresh("tup.sp.inc"),
        )
        self.builder.store(nxt, idx_slot)
        self.builder.branch(cond_bb)
        self.builder.position_at_end(end_bb)
        self._leave_container_temp_root(tup_root)
        self._leave_container_temp_root(lst_root)
        self._gc_release(lst)
        return tup

    def _emit_cpython_list_ops(
        self,
        ops: list[tuple[str, ir.Value, Type]],
        pinned_pcc: tuple[tuple[ir.Value, bool], ...] = (),
    ) -> ir.Value:
        pending_owned = []
        for _op_kind, value, _value_ty in ops:
            if self._cpy_value_is_owned(value):
                pending_owned.append(value)
        list_ctor = self._load_cpython_builtin_with_cleanup(
            "list",
            tuple(pending_owned),
            pinned_pcc,
        )
        self._guard_cpy_value_not_null(
            list_ctor,
            tuple(pending_owned),
            (),
            pinned_pcc,
        )
        lst = self.builder.call(
            self.runtime["py_cpy_call_noargs"],
            [list_ctor],
            name=self._fresh("cpy.list"),
        )
        self.builder.call(self.runtime["py_cpy_decref"], [list_ctor])
        self._forget_owned_cpy_value(list_ctor)
        self._guard_cpy_value_not_null(
            lst,
            tuple(pending_owned),
            (),
            pinned_pcc,
        )
        self._mark_cpy_value(lst)
        append_fn = None
        extend_fn = None
        for op_kind, value, value_ty in ops:
            if op_kind == "append":
                if append_fn is None:
                    append_fn = self._emit_cpy_attr_with_cleanup(
                        lst,
                        "append",
                        self._cpy_literal_cleanup_values(
                            lst,
                            None,
                            extend_fn,
                            pending_owned,
                        ),
                        (),
                        pinned_pcc,
                    )
                    self._guard_cpy_value_not_null(
                        append_fn,
                        self._cpy_literal_cleanup_values(
                            lst,
                            None,
                            extend_fn,
                            pending_owned,
                        ),
                        (),
                        pinned_pcc,
                    )
                call_fn = append_fn
            else:
                if extend_fn is None:
                    extend_fn = self._emit_cpy_attr_with_cleanup(
                        lst,
                        "extend",
                        self._cpy_literal_cleanup_values(
                            lst,
                            append_fn,
                            None,
                            pending_owned,
                        ),
                        (),
                        pinned_pcc,
                    )
                    self._guard_cpy_value_not_null(
                        extend_fn,
                        self._cpy_literal_cleanup_values(
                            lst,
                            append_fn,
                            None,
                            pending_owned,
                        ),
                        (),
                        pinned_pcc,
                    )
                call_fn = extend_fn

            cpy_value, owned = self._marshal_to_cpython(value, value_ty)
            self._guard_cpy_value_not_null(
                cpy_value,
                self._cpy_literal_cleanup_values(
                    lst,
                    append_fn,
                    extend_fn,
                    pending_owned,
                ),
                (),
                pinned_pcc,
            )
            result = self.builder.call(
                self.runtime["py_cpy_call1"],
                [call_fn, cpy_value],
                name=self._fresh(
                    "cpy.list.append" if op_kind == "append"
                    else "cpy.list.extend"
                ),
            )
            if owned:
                self.builder.call(self.runtime["py_cpy_decref"], [cpy_value])
                self._forget_owned_cpy_value(cpy_value)
                remaining_owned = []
                for pending in pending_owned:
                    if pending is not cpy_value:
                        remaining_owned.append(pending)
                pending_owned = remaining_owned
            self._guard_cpy_value_not_null(
                result,
                self._cpy_literal_cleanup_values(
                    lst,
                    append_fn,
                    extend_fn,
                    pending_owned,
                ),
                (),
                pinned_pcc,
            )
            self.builder.call(self.runtime["py_cpy_decref"], [result])
        if append_fn is not None:
            self.builder.call(self.runtime["py_cpy_decref"], [append_fn])
            self._forget_owned_cpy_value(append_fn)
        if extend_fn is not None:
            self.builder.call(self.runtime["py_cpy_decref"], [extend_fn])
            self._forget_owned_cpy_value(extend_fn)
        return self._mark_owned_cpy_value(lst)

    def _emit_cpython_tuple_ops(
        self,
        ops: list[tuple[str, ir.Value, Type]],
        pinned_pcc: tuple[tuple[ir.Value, bool], ...] = (),
    ) -> ir.Value:
        lst = self._emit_cpython_list_ops(ops, pinned_pcc)
        tuple_ctor = self._load_cpython_builtin_with_cleanup(
            "tuple",
            (lst,),
            pinned_pcc,
        )
        self._guard_cpy_value_not_null(tuple_ctor, (lst,), (), pinned_pcc)
        tup = self.builder.call(
            self.runtime["py_cpy_call1"],
            [tuple_ctor, lst],
            name=self._fresh("cpy.tuple"),
        )
        self.builder.call(self.runtime["py_cpy_decref"], [tuple_ctor])
        self._forget_owned_cpy_value(tuple_ctor)
        self.builder.call(self.runtime["py_cpy_decref"], [lst])
        self._forget_owned_cpy_value(lst)
        self._guard_cpy_value_not_null(tup, (), (), pinned_pcc)
        return self._mark_owned_cpy_value(tup)

    def _emit_cpython_dict_items(
        self,
        items: list[tuple[ir.Value, Type, ir.Value, Type]],
        pinned_pcc: tuple[tuple[ir.Value, bool], ...] = (),
    ) -> ir.Value:
        pending_owned = []
        for k_val, _k_ty, v_val, _v_ty in items:
            if self._cpy_value_is_owned(k_val):
                pending_owned.append(k_val)
            if self._cpy_value_is_owned(v_val):
                pending_owned.append(v_val)
        dict_ctor = self._load_cpython_builtin_with_cleanup(
            "dict",
            tuple(pending_owned),
            pinned_pcc,
        )
        self._guard_cpy_value_not_null(
            dict_ctor,
            tuple(pending_owned),
            (),
            pinned_pcc,
        )
        d = self.builder.call(
            self.runtime["py_cpy_call_noargs"],
            [dict_ctor],
            name=self._fresh("cpy.dict"),
        )
        self.builder.call(self.runtime["py_cpy_decref"], [dict_ctor])
        self._forget_owned_cpy_value(dict_ctor)
        self._guard_cpy_value_not_null(
            d,
            tuple(pending_owned),
            (),
            pinned_pcc,
        )
        self._mark_cpy_value(d)
        for k_val, k_ty, v_val, v_ty in items:
            cpy_key, key_owned = self._marshal_to_cpython(k_val, k_ty)
            self._guard_cpy_value_not_null(
                cpy_key,
                self._cpy_literal_cleanup_values(
                    d,
                    None,
                    None,
                    pending_owned,
                ),
                (),
                pinned_pcc,
            )
            cpy_val, val_owned = self._marshal_to_cpython(v_val, v_ty)
            self._guard_cpy_value_not_null(
                cpy_val,
                self._cpy_literal_cleanup_values(
                    d,
                    None,
                    None,
                    pending_owned,
                    (cpy_key,) if key_owned else (),
                ),
                (),
                pinned_pcc,
            )
            status = self.builder.call(
                self.runtime["py_cpy_setitem"],
                [d, cpy_key, cpy_val],
                name=self._fresh("cpy.dict.setitem"),
            )
            if key_owned:
                self.builder.call(self.runtime["py_cpy_decref"], [cpy_key])
                self._forget_owned_cpy_value(cpy_key)
            if val_owned:
                self.builder.call(self.runtime["py_cpy_decref"], [cpy_val])
                self._forget_owned_cpy_value(cpy_val)
            remaining_owned = []
            for pending in pending_owned:
                if pending is not cpy_key and pending is not cpy_val:
                    remaining_owned.append(pending)
            pending_owned = remaining_owned
            self._guard_cpy_status_not_negative(
                status,
                self._cpy_literal_cleanup_values(
                    d,
                    None,
                    None,
                    pending_owned,
                ),
                (),
                pinned_pcc,
            )
        return self._mark_owned_cpy_value(d)
