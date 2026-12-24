"""Core LLVM/helper utilities for L1CodeGen."""

from __future__ import annotations

from pcc.ir.compat import ir
from pcc.ir.optimization.text_tokens import SAFEPOINT_POLL_LOAD_ORDERING

from pcc.frontends.python.builtin_function_values import BUILTIN_HELPER_PREFIX
from pcc.frontends.python.codegen.debug_info_lowering import debug_source_path
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.codegen.runtime_call_effects import NO_SAFEPOINT_RUNTIME_FUNCTIONS
from pcc.frontends.python.py_ast import Assign, Name, StrLit, TupleExpr
from pcc.frontends.python.symbol_names import identifier_symbol

_I1 = ir.IntType(1)
_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_CSTR = _I8.as_pointer()
# Function frame descriptors; see py_recursion_runtime's PCC_FRAME_DESC_*.
_FRAME_CODE_PREFIX = ".pcc.frame.code."


def recursion_counted_names(module):
    """The functions that ``__pcc_recursion_counts__`` lists, or None.

    A library module that stands for C code of CPython, such as the parser,
    must not use up the program's recursion limit with its helper functions.
    It names one function of every cycle of its calls; only those count. Like
    C code, its functions are in no traceback and have no frame.
    """
    for statement in module.body:
        if isinstance(statement, Assign) and isinstance(statement.value, TupleExpr):
            for target in statement.targets:
                if isinstance(target, Name) and target.ident == "__pcc_recursion_counts__":
                    names: set = set()
                    for element in statement.value.elems:
                        if isinstance(element, StrLit):
                            names.add(element.value)
                    return names
    return None


def _instruction_opname_text(instr) -> str:
    """Return an LLVM instruction opname without reading cached metadata.

    pcc1/pcc2 can cross an object boundary where InstructionRecord.opname is
    not visible even though the textual instruction is intact. The text form is
    the source of truth for these small placement checks.
    """
    stripped = str(instr).strip()
    if stripped.startswith("%"):
        eq = stripped.find(" = ")
        if eq >= 0:
            stripped = stripped[eq + 3 :]
    if stripped.startswith("call "):
        return "call"
    if stripped.startswith("br "):
        return "br"
    if stripped.startswith("ret void"):
        return "ret void"
    if stripped.startswith("ret "):
        return "ret"
    if stripped.startswith("switch "):
        return "switch"
    if stripped.startswith("alloca "):
        return "alloca"
    if stripped.startswith("load "):
        return "load"
    if stripped.startswith("store "):
        return "store"
    if stripped.startswith("unreachable"):
        return "unreachable"
    if stripped.startswith("phi "):
        return "phi"
    idx = stripped.find(" ")
    if idx >= 0:
        return stripped[:idx]
    return stripped


def _instruction_is_terminator_text(instr) -> bool:
    opname = _instruction_opname_text(instr)
    if opname == "br":
        return True
    if opname == "ret":
        return True
    if opname == "ret void":
        return True
    if opname == "unreachable":
        return True
    if opname == "switch":
        return True
    return False


class CoreHelperMixin:
    def _instruction_opname_text(self, instr) -> str:
        return _instruction_opname_text(instr)

    def _record_defines_value(self, record, value) -> bool:
        """Whether ``record`` is the instruction that defines ``value``.

        A direct-indexed worker emits records without text, so a text prefix
        match would silently miss every definition there; its compact plane
        names the destination value of each published record instead.
        """
        if record.text:
            return record.text.startswith(str(value) + " = ")
        direct = getattr(self.current_function, "_direct_indexed_builder", None)
        value_id = getattr(value, "_direct_value_id", -1)
        record_id = getattr(record, "_direct_record_id", -1)
        if direct is None or value_id < 0 or record_id < 0:
            return False
        return direct.record_metadata.get4_unchecked(record_id).third == value_id

    def _instruction_is_terminator(self, instr) -> bool:
        return _instruction_is_terminator_text(instr)

    def _builder_block_is_terminated(self) -> bool:
        block = getattr(self.builder, "_block", None)
        if block is None:
            return True
        instrs = block._instrs
        if len(instrs) == 0:
            return False
        return self._instruction_is_terminator(instrs[len(instrs) - 1])

    def _zero_of(self, ir_ty: ir.Type) -> ir.Value:
        if isinstance(ir_ty, ir.IntType):
            return ir.Constant(ir_ty, 0)
        if isinstance(ir_ty, (ir.FloatType, ir.DoubleType)):
            return ir.Constant(ir_ty, 0.0)
        if isinstance(ir_ty, ir.PointerType):
            # NULL pointer — used as a safe fall-through return for
            # object-typed functions.
            return ir.Constant(ir_ty, None)
        if isinstance(ir_ty, ir.LiteralStructType):
            return ir.Constant(ir_ty, None)
        raise NotImplementedError(f"no zero value for type {ir_ty}")

    def _ir_type_matches(self, actual: ir.Type, expected: ir.Type) -> bool:
        if actual is None or expected is None:
            return False
        if actual is expected:
            return True
        try:
            actual_width = actual.width
            expected_width = expected.width
            return actual_width == expected_width
        except AttributeError:
            pass
        try:
            actual_pointee = actual.pointee
            expected_pointee = expected.pointee
            return self._ir_type_matches(actual_pointee, expected_pointee)
        except AttributeError:
            pass
        return False

    def _emit_thread_safepoint(self) -> None:
        """Emit the cheap thread safepoint poll used by loop/function gates."""
        if not getattr(self, "_thread_safepoints_enabled", False):
            return
        if (self.current_function is not None
                and self.current_function.name in NO_SAFEPOINT_RUNTIME_FUNCTIONS):
            # The completed definition is checked for calls and cycles.
            return
        if self._builder_block_is_terminated():
            return
        # The stop request is the only one. The second request a poll used
        # to read, pcc_gc_gray_worklist_flush_requested, asked the removed
        # tracing collectors' mutators to publish their gray batches;
        # nothing has set it since the one collector, yet every loop
        # back edge loaded it and or-ed it in (6 instructions instead of 3,
        # 512 polls per handler request).
        flag_gv = declare_runtime_global(self.module, "pcc_thread_stop_requested")
        flag = self.builder.load_atomic(
            flag_gv,
            SAFEPOINT_POLL_LOAD_ORDERING,
            4,
            name=self._fresh("thread.safepoint.flag"),
        )
        need_slow = self.builder.icmp_unsigned(
            "!=",
            flag,
            ir.Constant(_I32, 0),
            name=self._fresh("thread.safepoint.need"),
        )
        fn = self.current_function
        slow_block = fn.append_basic_block(
            name=self._fresh("thread.safepoint.slow"),
        )
        cont_block = fn.append_basic_block(
            name=self._fresh("thread.safepoint.cont"),
        )
        self.builder.cbranch(need_slow, slow_block, cont_block)
        self.builder.position_at_end(slow_block)
        # Compiled program code polls at an application gate (its managed
        # references are rooted and reloaded after the poll), where a
        # moving collector may relocate. Runtime library code keeps the
        # plain poll: it may hold raw object pointers across it.
        poll = "pcc_thread_safepoint"
        if not (
            getattr(self, "_python_library", False)
            or getattr(self, "_runtime_port_module", False)
        ):
            poll = "pcc_thread_safepoint_gate"
        self.builder.call(self.runtime[poll], [])
        if not self._builder_block_is_terminated():
            self.builder.branch(cont_block)
        self.builder.position_at_end(cont_block)

    def _emit_application_safepoint(self, runs_signal_handlers: bool = False) -> None:
        """Park threads and service relocation only at managed, rooted gates.

        A loop's back edge also runs the Python handlers of signals that
        arrived. Its iteration may call no function whose entry would.
        """
        self._emit_thread_safepoint()
        if (
            getattr(self, "_freestanding_module", False)
            or getattr(self, "_module_has_c_abi_export", False)
            or self._builder_block_is_terminated()
        ):
            return
        pending = declare_runtime_global(self.module, "pcc_gc_backend4_auto_step_pending")
        flag = self.builder.load_atomic(
            pending, "acquire", 4, name=self._fresh("gc.safepoint.pending"),
        )
        needed = self.builder.icmp_unsigned(
            "!=", flag, ir.Constant(_I32, 0), name=self._fresh("gc.safepoint.needed"),
        )
        slow = self.current_function.append_basic_block(name=self._fresh("gc.safepoint.slow"))
        continuation = self.current_function.append_basic_block(name=self._fresh("gc.safepoint.cont"))
        self.builder.cbranch(needed, slow, continuation)
        self.builder.position_at_end(slow)
        self.builder.call(self.runtime["pcc_gc_safepoint"], [])
        if runs_signal_handlers and not getattr(self, "_runtime_port_module", False):
            status = self.builder.call(
                self.runtime["py_signal_poll"], [], name=self._fresh("signal.status"),
            )
            self._emit_post_call_err_check(error_status=status)
        self.builder.branch(continuation)
        self.builder.position_at_end(continuation)

    def _instrument_python_activation(self, fn, qualname=None, module_frame=False) -> None:
        """Pair an active Python entry with every normal or exceptional return.

        The entry also links a frame record, in this native frame, onto the
        thread's chain of Python frames that ``sys._getframe`` walks; its
        static descriptor names the code, and its first word is the line the
        body stores before calls (_publish_frame_line). A module body
        (``module_frame``) links its record without counting toward the
        recursion limit, so its entry cannot fail. A function that stands for
        C code links no record, and counts only if its module lists it.
        """
        if (
            self._freestanding_module or self._runtime_port_module
            or not fn.blocks or fn.blocks[0].name == "strict.nolib.stub"
        ):
            return
        for block in fn.blocks:
            if not block.is_terminated:
                return
        has_frame = module_frame or not self._stands_for_c_code()
        if not has_frame and not self._counts_toward_recursion(qualname):
            return
        if has_frame and fn.frame_record is None:
            fn.open_frame_record()
        original_entry = fn.blocks[0]
        guard = fn.append_basic_block(name=self._fresh("activation.entry"))
        fn.blocks.insert(0, fn.blocks.pop())
        builder = ir.IRBuilder(guard)
        record = ir.Constant(_CSTR, None)
        descriptor = ir.Constant(_CSTR, None)
        if has_frame:
            record_storage = builder.define_frame_record(ir.ArrayType(_I64, 3))
            record = builder.bitcast(record_storage, _CSTR, name="activation.frame.record")
            descriptor_global = self._python_frame_descriptor(fn, qualname, module_frame)
            descriptor = builder.bitcast(descriptor_global, _CSTR, name="activation.frame.code")
        if module_frame:
            table = self._python_frame_code_table(descriptor_global)
            if table is not None:
                builder.call(
                    self.runtime["py_frame_code_register"],
                    [builder.bitcast(table, _CSTR, name="activation.frame.table")],
                )
            builder.call(self.runtime["py_frame_push"], [record, descriptor])
            builder.branch(original_entry)
            entered = None
        else:
            failure = fn.append_basic_block(name=self._fresh("activation.failure"))
            entered = builder.call(
                self.runtime["py_recursion_enter"], [record, descriptor],
                name="activation.entered",
            )
            success = builder.icmp_signed("!=", entered, ir.Constant(ir.IntType(64), 0))
            builder.cbranch(success, original_entry, failure)
            builder.position_at_end(failure)
            return_type = fn.function_type.return_type
            if isinstance(return_type, ir.VoidType):
                builder.ret_void()
            else:
                builder.ret(self._zero_of(return_type))
        for block in fn.blocks:
            terminator = block._instrs[-1]
            if _instruction_opname_text(terminator) in ("ret", "ret void", "ret_void"):
                anchor = terminator
                for owner, return_block, handoff in self._return_handoff_sites:
                    if owner is fn and return_block is block:
                        anchor = handoff
                        break
                builder.position_before(anchor)
                if entered is None:
                    builder.call(self.runtime["py_frame_pop"], [record])
                else:
                    builder.call(self.runtime["py_recursion_leave"], [record, entered])

    def _stands_for_c_code(self) -> bool:
        """Whether the function being lowered is written in C in CPython: one
        of a module with ``__pcc_recursion_counts__`` or a builtin's wrapper."""
        if self._recursion_counted_names is not None:
            return True
        fd = self.current_func_def
        return fd is not None and fd.name.startswith(BUILTIN_HELPER_PREFIX)

    def _counts_toward_recursion(self, qualname) -> bool:
        """Whether a function that stands for C code counts."""
        names = self._recursion_counted_names
        if names is None:
            return False
        fd = self.current_func_def
        if not qualname:
            qualname = self._hoisted_qualnames.get(fd.name) or fd.name
        return qualname.rsplit(".", 1)[-1] in names

    def _open_python_activation(self, fn, module_frame=False) -> None:
        """Let the body of ``fn``, about to be lowered, record its lines in
        the frame record _instrument_python_activation links."""
        if not (self._freestanding_module or self._runtime_port_module):
            if module_frame or not self._stands_for_c_code():
                fn.open_frame_record()

    def _python_frame_descriptor(self, fn, qualname, module_frame) -> ir.GlobalVariable:
        """The constant {module, name, qualname, filename, firstlineno,
        flags} descriptor a frame record of ``fn`` points at
        (py_recursion_runtime's ``PCC_FRAME_DESC_*``)."""
        symbol = _FRAME_CODE_PREFIX + fn.name
        existing = self.module.globals.get(symbol)
        if isinstance(existing, ir.GlobalVariable):
            return existing
        module_name = self.ast_module.name or "__main__"
        fd = None if module_frame else self.current_func_def
        span = getattr(fd, "span", None) if fd is not None else None
        if fd is None:
            name = "<module>"
            qualname = "<module>"
            filename = debug_source_path(self.ast_module)
            firstlineno = 1
        else:
            if not qualname:
                qualname = getattr(self, "_hoisted_qualnames", {}).get(fd.name) or fd.name
            name = qualname.rsplit(".", 1)[-1]
            filename = (span.file if span is not None else None) or ""
            firstlineno = int(span.line) if span is not None else 0
        if not filename:
            filename = "<unknown>"
        struct_type = ir.LiteralStructType([_CSTR, _CSTR, _CSTR, _CSTR, _I64, _I64])
        descriptor = ir.GlobalVariable(self.module, struct_type, name=symbol)
        descriptor.linkage = "internal"
        descriptor.global_constant = True
        descriptor.initializer = ir.Constant(struct_type, [
            ir.Constant(_CSTR, self._pooled_cstr_global(module_name, ".pcc.frame.module")),
            ir.Constant(_CSTR, self._pooled_cstr_global(name, ".pcc.frame.name")),
            ir.Constant(_CSTR, self._pooled_cstr_global(qualname, ".pcc.frame.qualname")),
            ir.Constant(_CSTR, self._pooled_cstr_global(filename, ".pcc.frame.file")),
            ir.Constant(_I64, firstlineno),
            ir.Constant(_I64, 1 if module_frame else 0),
        ])
        return descriptor

    def _python_frame_code_table(self, module_descriptor) -> "ir.GlobalVariable | None":
        """The {module name, count, descriptors} table of this module's
        function frame descriptors, which a function's lazily built
        ``__code__`` reads its file, first line and qualname from
        (py_frame_code_register). The module body is generated last, so
        every instrumented function of the module is already described."""
        descriptors = [
            value for name, value in self.module.globals.items()
            if name.startswith(_FRAME_CODE_PREFIX) and value is not module_descriptor
        ]
        if not descriptors:
            return None
        # Functions record the module's __name__ as __module__.
        public_name = (self.ast_module.name or "__main__") if self._skip_program_main else "__main__"
        array_type = ir.ArrayType(_CSTR, len(descriptors))
        struct_type = ir.LiteralStructType([_CSTR, _I64, array_type])
        table = ir.GlobalVariable(self.module, struct_type, name=self._fresh(".pcc.frame.table"))
        table.linkage = "internal"
        table.global_constant = True
        table.initializer = ir.Constant(struct_type, [
            ir.Constant(_CSTR, self._pooled_cstr_global(public_name, ".pcc.frame.module")),
            ir.Constant(_I64, len(descriptors)),
            ir.Constant(array_type, [value.bitcast(_CSTR) for value in descriptors]),
        ])
        return table

    def _alloca_in_entry(
        self,
        ir_ty: ir.Type,
        name: str,
        *,
        init_null: bool = False,
    ) -> ir.Value:
        """Emit an alloca into the function's entry block.

        Uses ``self.builder`` with position save/restore rather than a
        local ``tmp_builder = ir.IRBuilder(entry)`` alias: under pcc-py
        self-host, local IRBuilder aliases don't reliably register in
        ``_ir_builder_env_flags``, so ``tmp_builder.METHOD`` falls
        through scaffold dispatch into a same-named method on a
        different class (``LowBuilder.store`` etc.). Same fix as in
        ``_emit_entry_gc_frame_enter`` and ``_store_entry_initializer``.
        """
        fn = self.current_function
        entry = getattr(self, "_current_entry_block", None)
        if entry is None:
            entry = fn.blocks[0]
        # O(1) insertion cursor: a per-function numeric index, bumped per
        # insert. The earlier shape cached the first non-alloca INSTRUCTION
        # and repositioned with ``position_before(instr)``, which rescans
        # the entry block's instruction list on every call (one identity
        # compare per record). A function with N rooted calls grows an
        # N-alloca entry prefix, so codegen went O(N^2) per function —
        # invisible at host list speed, but the pcc1-executed stage2
        # regressed 282s -> 5245s (and the pcc1 self-host getattr-default
        # bug made the instr cache never hit there; see marshal
        # ``_stash_overflow_slot``'s NOTE, same discipline used here:
        # direct attribute reads, attrs initialised in layer1_init).
        # Ordering among entry allocas is irrelevant — each executes once.
        if self._entry_alloca_insert_before_function is not fn:
            insert_index = 0
            n_entry = len(entry._instrs)
            while insert_index < n_entry and (
                self._instruction_opname_text(entry._instrs[insert_index])
                == "alloca"
            ):
                insert_index = insert_index + 1
            self._entry_alloca_insert_before_function = fn
            self._entry_alloca_insert_index = insert_index
        insert_index = self._entry_alloca_insert_index
        saved_block = self.builder._block
        saved_pos = self.builder._pos
        end_marker = self.builder._END
        self.builder._block = entry
        self.builder._pos = insert_index
        alloca = self.builder.alloca(ir_ty, name=identifier_symbol(name))
        emitted = 1
        if init_null and isinstance(ir_ty, ir.PointerType):
            if self._ir_type_matches(ir_ty, _CSTR):
                self.builder.store(
                    ir.Constant(ir_ty, None),
                    alloca,
                )
                emitted = 2
        self._entry_alloca_insert_index = insert_index + emitted
        # Restore the caller's insertion point; if the caller was emitting
        # into the entry block itself at/after the insertion cursor, the
        # inserted records shifted its position.
        if saved_block is not None:
            self.builder._block = saved_block
            if (
                saved_block is entry
                and saved_pos != end_marker
                and saved_pos >= insert_index
            ):
                self.builder._pos = saved_pos + emitted
            else:
                self.builder._pos = saved_pos
        from pcc.frontends.python.codegen.private_frame_scopes import record_private_root_address
        root_capacity = 0
        if isinstance(ir_ty, ir.PointerType):
            root_capacity = 1
        elif isinstance(ir_ty, ir.ArrayType) and isinstance(ir_ty.element, ir.PointerType):
            root_capacity = ir_ty.count
        record_private_root_address(self, alloca, root_capacity)
        return alloca
