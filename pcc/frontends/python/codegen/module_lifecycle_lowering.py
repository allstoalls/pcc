"""Module lifecycle lowering for L1CodeGen."""

from __future__ import annotations

import os

from pcc.ir.compat import ir
from pcc.backend.precise_stackmap import (
    PRECISE_STACKMAP_TABLE_SYMBOL,
    precise_stackmap_tables_enabled,
    precise_stackmap_target_publishes_tables,
)
from pcc.frontends.python.pipeline_import_policy import is_component_without_package
from pcc.frontends.python.pipeline_dependency_closure import (
    _native_stdlib_root_for_path,
)
from pcc.driver.paths import CPYTHON_CORE_BUILTIN_MODULES

from pcc.frontends.python.py_ast import Call, ExprStmt, Name, Stmt
from pcc.frontends.python.codegen.code_descriptors import main_module_runs_by_name
from pcc.frontends.python.codegen.generator_lowering import funcdef_has_source_yield
from pcc.frontends.python.codegen.module_name_lowering import MODULE_DESCRIPTION_NAMES
from pcc.frontends.python.codegen.process_threads import emit_foreign_access, emit_process_alone
from pcc.frontends.python.codegen.runtime_abi import declare_runtime_global
from pcc.frontends.python.codegen.native_os import (
    NATIVE_OS_OWNED_CALLABLES,
    native_os_descriptor_constant,
    native_os_descriptor_constant_names,
)

_I1 = ir.IntType(1)
_I8 = ir.IntType(8)
_I32 = ir.IntType(32)
_I64 = ir.IntType(64)
_VOID = ir.VoidType()
_CSTR = _I8.as_pointer()

# What CPython calls when the main program ends, in this order, if the
# module was imported.
_PROGRAM_END_CALLS = (
    ("threading", "_shutdown"), ("atexit", "_run_exitfuncs"), ("_posix_programs", "_forget_fork_hooks"))
# What a program with the owner calls before its own module runs: the
# processes that multiprocessing starts are the program again, with a command
# to do instead. The hook has a separate, dependency-free startup provider.
_PROGRAM_START_CALLS = (("_multiprocessing", "_pcc_multiprocessing_start", "_run_command"),)


def owned_program_start_calls(src_paths, module_names):
    """Select startup hooks only from their actual linked owned providers.

    User modules may have these names too. Match the retained source paths,
    including a configured/relocated stdlib root, rather than importing a
    same-name user file before its program starts. Only the entry asks this.
    """
    candidates = set()
    for owner, hook, _ in _PROGRAM_START_CALLS:
        candidates.add(owner)
        candidates.add(hook)
    roots = {}
    for source, name in zip(src_paths, module_names):
        if name not in candidates:
            continue
        root = _native_stdlib_root_for_path(source)
        if root is not None and os.path.abspath(source) == os.path.join(root, name + ".py"):
            roots[name] = os.path.realpath(root)
    calls = []
    for owner, hook, function in _PROGRAM_START_CALLS:
        if owner in roots and roots.get(hook) == roots[owner]:
            calls.append((hook, function))
    return calls


def _is_owned_core_builtin_port(module_name: str, source) -> bool:
    """Whether the module is pcc's own port of a module CPython links into
    the interpreter, which has no ``__file__`` there."""
    if module_name not in CPYTHON_CORE_BUILTIN_MODULES or not source:
        return False
    provider_root = _native_stdlib_root_for_path(source)
    if provider_root is None:
        return False
    return os.path.abspath(source) == os.path.join(provider_root, module_name + ".py")


def _emit_program_start_calls(host, count) -> None:
    """Run ``_PROGRAM_START_CALLS`` when the command line has the ``count``
    words of an option with its value or more."""
    linked = getattr(host, "_sibling_module_inits", ())
    for module_name, function_name in host._program_start_calls:
        if module_name not in linked:
            continue
        load = host.current_function.append_basic_block("start.load")
        done = host.current_function.append_basic_block("start.done")
        builder = host.builder
        many = builder.icmp_signed(">=", count, ir.Constant(_I32, 3), name=host._fresh("start.command"))
        builder.cbranch(many, load, done)
        builder.position_at_end(load)
        module = builder.call(
            host.runtime["py_compiled_module_import_by_name"], [host._pooled_cstr_ptr(module_name, ".pcc.start.module")],
            name=host._fresh("start.module"),
        )
        host._emit_post_call_err_check(host.module.source_span)
        function = builder.call(
            host.runtime["py_obj_getattr"], [module, host._attr_name_ptr(function_name)], name=host._fresh("start.function"),
        )
        host._emit_post_call_err_check(host.module.source_span)
        arguments = builder.call(host.runtime["py_tuple_new"], [ir.Constant(_I64, 0)], name=host._fresh("start.arguments"))
        result = builder.call(
            host.runtime["py_obj_call"], [function, arguments, ir.Constant(_CSTR, None)], name=host._fresh("start.result"),
        )
        for value in (arguments, function, module, result):
            builder.call(host.runtime["py_decref"], [value])
        host._emit_post_call_err_check(host.module.source_span)
        builder.branch(done)
        builder.position_at_end(done)


class ModuleLifecycleLoweringMixin:
    def _module_has_file(self) -> bool:
        return not _is_owned_core_builtin_port(
            self.ast_module.name or "__main__", getattr(self, "_module_source_path", ""))

    def _module_source_filename(self) -> str:
        recorded = getattr(self, "_recorded_source_path", "") or ""
        if recorded:
            return recorded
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
            source_filename = (self.ast_module.name or "pcc_py_module") + ".py"
        return source_filename

    def _emit_main_file_binding(self, source_filename: str) -> None:
        """Publish __file__ from the launch mode set by py_set_program_args.

        A command has no __file__. Redirected input publishes "<stdin>".
        A script, a module and a standalone image use the real source path,
        even if a user's script happens to have an inline scratch filename.
        """
        mode = self.builder.call(self.runtime["py_program_mode"], [], name=self._fresh("program.mode"))
        regular = self.current_function.append_basic_block(name=self._fresh("main.file"))
        stdin = self.current_function.append_basic_block(name=self._fresh("main.stdin"))
        done = self.current_function.append_basic_block(name=self._fresh("main.file.done"))
        dispatch = self.builder.switch(mode, regular)
        dispatch.add_case(ir.Constant(_I32, 3), done)
        dispatch.add_case(ir.Constant(_I32, 4), stdin)
        for block, filename in ((regular, source_filename), (stdin, "<stdin>")):
            self.builder.position_at_end(block)
            value = self._emit_str_literal(filename)
            self._publish_module_scope_import_binding("__file__", value)
            self._gc_release(value)
            self.builder.branch(done)
        self.builder.position_at_end(done)

    def _emit_module_docstring_binding(self) -> None:
        """Publish the module's finite import identity and ``__doc__``."""
        source_filename = self._module_source_filename()
        storage_module_name = self.ast_module.name or "__main__"
        module_name = storage_module_name if self._skip_program_main else "__main__"
        metadata = [("__name__", module_name)]
        if module_name != "__main__":
            package_name = module_name
            if os.path.basename(source_filename) != "__init__.py":
                package_name = module_name.rpartition(".")[0]
            metadata.append(("__package__", package_name))
        if self._module_has_file():
            metadata.append(("__file__", source_filename))
        for attr_name, text in metadata:
            if attr_name == "__file__" and not self._skip_program_main:
                self._emit_main_file_binding(text)
                continue
            if attr_name == "__name__" and main_module_runs_by_name(self):
                value = self.builder.call(self.runtime["py_main_module_name"], [], name=self._fresh("module.name"))
            else:
                value = self._emit_str_literal(text)
            self._publish_module_scope_import_binding(attr_name, value)
            self._gc_release(value)
        if module_name == "__main__":
            # How the program started decides its __package__ and __spec__.
            self.builder.call(
                self.runtime["py_main_module_describe"],
                [self._pooled_cstr_ptr(storage_module_name, ".pcc.main.module.name")],
            )
            self._emit_post_call_err_check(self.module.source_span)
        elif os.path.basename(source_filename) == "__init__.py":
            search = self.builder.call(
                self.runtime["py_list_new"], [ir.Constant(ir.IntType(64), 1)],
                name=self._fresh("package.path"),
            )
            folder = self._emit_str_literal(os.path.dirname(source_filename))
            self.builder.call(self.runtime["py_list_append"], [search, folder])
            self._gc_release(folder)
            self._publish_module_scope_import_binding("__path__", search)
            self._gc_release(search)
        docstring = self.ast_module.docstring
        if docstring is None:
            value = self._emit_none_literal()
        else:
            value = self._emit_str_literal(docstring)
        self._publish_module_scope_import_binding("__doc__", value)
        self._gc_release(value)
        for name in MODULE_DESCRIPTION_NAMES:
            if name in self._module_globals:
                self._emit_description_global(storage_module_name, name)

    def _emit_description_global(self, module_name: str, name: str) -> None:
        """Give the global ``name``, which the module's own code binds too, the
        value the module starts with, if it has one."""
        value = self._emit_module_attr_get(
            module_name, name, self._pooled_cstr_ptr(module_name, ".pcc.main.module.name"),
            self._attr_name_ptr(name), self._fresh("module.description"),
        )
        bound = self.current_function.append_basic_block(name=self._fresh("module.description.bound"))
        done = self.current_function.append_basic_block(name=self._fresh("module.description.done"))
        self.builder.cbranch(self.builder.icmp_signed("==", value, ir.Constant(_CSTR, None)), done, bound)
        self.builder.position_at_end(bound)
        slot, declared = self._module_globals[name]
        self._store_module_global_root_value(slot, value, declared_ty=declared, value_is_owned=True)
        self.builder.branch(done)
        self.builder.position_at_end(done)

    def _emit_owned_stdlib_module_bindings(self) -> None:
        """Publish real owned API values in the compiled standard port object.

        Importers with a closed module graph read this namespace. Native
        attribute shortcuts alone cannot satisfy from-import or module values.
        Only the compiler's actual os port receives these definitions; a user
        module called os keeps its own namespace and initialization behavior.
        """
        if self.ast_module.name != "os":
            return
        source = getattr(self, "_module_source_path", "") or ""
        if not source:
            return
        # Use source-discovery provenance. Compiled bootstrap codegen modules
        # have synthetic __file__ values, and configured roots can relocate
        # the actual provider. Retained-AST workers restore this input path.
        provider_root = _native_stdlib_root_for_path(source)
        if provider_root is None:
            return
        if os.path.abspath(source) != os.path.join(provider_root, "os.py"):
            return
        module_name = self._pooled_cstr_ptr("os", ".owned.module.os")
        members = [(name, producer, None) for name, producer in NATIVE_OS_OWNED_CALLABLES]
        for name in native_os_descriptor_constant_names(self._target_sys_platform_text()):
            value = native_os_descriptor_constant(name, self._target_sys_platform_text(), self._target_machine_text())
            if value is not None:
                members.append((name, "py_int_from_i64", value))
        for name, producer, constant in members:
            output = self._new_slot_call_root("owned.module.member." + name)
            previous = self._current_try_err_block()
            target = previous if previous is not None else self._ensure_fn_err_exit()
            saved_cpy = self._cpy_operand_cleanup_block
            self._try_err_block = self._slot_call_cleanup_block((output,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            try:
                arguments = () if constant is None else (ir.Constant(ir.IntType(64), constant),)
                self._slot_call_runtime_call(producer, (), result_slot=output, suffix_args=arguments)
                status = self._slot_call_runtime_call(
                    "py_module_attr_set", (output,),
                    suffix_args=(module_name, self._attr_name_ptr(name)),
                    argument_order=(1, 2, 0),
                )
                self._slot_call_check_status(status, "module member publication")
            finally:
                self._try_err_block = previous
                self._cpy_operand_cleanup_block = saved_cpy
            self._release_slot_call_roots((output,))

    def _emit_module_teardown(self) -> None:
        """Emit a per-module function that clears object globals."""
        fn_name = self._module_teardown_name()
        existing = self.module.globals.get(fn_name)
        if existing is not None:
            if existing.blocks:
                return
            fn = existing
        else:
            fnty = ir.FunctionType(_VOID, [])
            fn = ir.Function(self.module, fnty, name=fn_name)
            fn.linkage = "external"
        entry = fn.append_basic_block("entry")
        body_bb = fn.append_basic_block("body")
        done_bb = fn.append_basic_block("done")

        saved_builder = self.builder
        saved_fn = self.current_function
        saved_fd = self.current_func_def
        setattr(self, "builder", ir.IRBuilder(entry))
        setattr(self, "current_function", fn)
        setattr(self, "current_func_def", None)

        guard = self._module_teardown_guard()
        seen = self.builder.load(guard, name=self._fresh("mod.fini.seen"))
        already = self.builder.icmp_signed(
            "!=",
            seen,
            ir.Constant(_I32, 0),
            name=self._fresh("mod.fini.done"),
        )
        self.builder.cbranch(already, done_bb, body_bb)

        self.builder.position_at_end(body_bb)
        self.builder.store(ir.Constant(_I32, 1), guard)
        module_name_ptr = self._pooled_cstr_ptr(
            self.ast_module.name or "__main__",
            ".pcc.module.fini.name",
        )
        for _name, item in reversed(list(self._module_globals.items())):
            gv, declared_ty = item
            if self._is_valueclass_payload_type(declared_ty):
                self._clear_module_global_valueclass_payload_roots(gv, declared_ty)
                continue
            if not self._module_global_needs_teardown(gv, declared_ty):
                continue
            # Executed module assignments are also retained by the module
            # attribute dictionary.  Drop that duplicate owner before the
            # LLVM global root so a last-reference __del__ runs while imports
            # and the rest of the module namespace are still available.
            self.builder.call(
                self.runtime["py_module_attr_del"],
                [module_name_ptr, self._attr_name_ptr(_name)],
                name=self._fresh("mod.fini.attr.del"),
            )
            if self._cpy_module_flags.get(_name, False):
                value = self.builder.load(
                    gv,
                    name=self._fresh("mod.fini.cpy.value"),
                )
                self.builder.store(ir.Constant(value.type, None), gv)
                self.builder.call(self.runtime["py_cpy_decref"], [value])
                continue
            value = self.builder.load(
                gv,
                name=self._fresh("mod.fini.value"),
            )
            self.builder.call(
                self.runtime["pcc_gc_store_root"],
                [
                    self._as_gc_ptr(gv, name=self._fresh("mod.fini.slot")),
                    ir.Constant(_CSTR, None),
                ],
            )
        for gv in reversed(
            list(self._native_module_attr_globals.values())
        ):
            value = self.builder.load(
                gv,
                name=self._fresh("mod.attr.fini.value"),
            )
            self.builder.call(
                self.runtime["pcc_gc_store_root"],
                [
                    self._as_gc_ptr(gv, name=self._fresh("mod.attr.fini.slot")),
                    ir.Constant(_CSTR, None),
                ],
            )
        self.builder.branch(done_bb)

        self.builder.position_at_end(done_bb)
        self.builder.ret_void()

        setattr(self, "builder", saved_builder)
        setattr(self, "current_function", saved_fn)
        setattr(self, "current_func_def", saved_fd)

    def _emit_module_file_answer(self, mod_name: str, asked_bb, done_bb):
        """Start the initializer with the question why it is called. A call
        that wants the module's source file gets it and goes to ``done_bb``;
        the returned number tells the others apart."""
        name_ptr = self._pooled_cstr_ptr(mod_name, ".pcc.module.again.name")
        again = self.builder.call(
            self.runtime["py_compiled_module_runs_again"], [name_ptr], name=self._fresh("mod.again"),
        )
        file_bb = self.current_function.append_basic_block("file")
        self.builder.cbranch(
            self.builder.icmp_signed("==", again, ir.Constant(_I64, 3), name=self._fresh("mod.again.file")),
            file_bb, asked_bb,
        )
        self.builder.position_at_end(file_bb)
        file_ptr = ir.Constant(_CSTR, None)
        if self._module_has_file():
            file_ptr = self._pooled_cstr_ptr(self._module_source_filename(), ".pcc.module.file")
        self.builder.call(self.runtime["py_compiled_module_note_file"], [name_ptr, file_ptr])
        self.builder.branch(done_bb)
        return again

    def _emit_module_second_run(self, mod_name: str, again, run_bb, done_bb) -> None:
        """What the initializer of a module that ran before does: nothing,
        unless the import system runs the module's code again. A reload keeps
        the globals; an import after the module left ``sys.modules`` starts
        without any, so the module's own slots are emptied first."""
        some_bb = self.current_function.append_basic_block("again")
        empty_bb = self.current_function.append_basic_block("again.empty")
        self.builder.cbranch(
            self.builder.icmp_signed("==", again, ir.Constant(_I64, 0), name=self._fresh("mod.again.no")),
            done_bb, some_bb,
        )
        self.builder.position_at_end(some_bb)
        self.builder.cbranch(
            self.builder.icmp_signed("==", again, ir.Constant(_I64, 1), name=self._fresh("mod.again.keeps")),
            run_bb, empty_bb,
        )
        self.builder.position_at_end(empty_bb)
        self._emit_module_teardown_call(mod_name)
        self.builder.store(ir.Constant(_I32, 0), self._module_teardown_guard())
        for flag in self._module_global_init_flags.values():
            self.builder.store(ir.Constant(_I1, 0), flag)
        self.builder.branch(run_bb)

    def _module_teardown_guard(self):
        guard_name = f".pcc.module.fini.{self._module_symbol_suffix()}"
        guard = self.module.globals.get(guard_name)
        if not isinstance(guard, ir.GlobalVariable):
            guard = ir.GlobalVariable(self.module, _I32, name=guard_name)
            guard.linkage = "internal"
            guard.initializer = ir.Constant(_I32, 0)
        return guard

    def _emit_module_top_init(self, body: list["Stmt"]) -> None:
        """Emit ``void _pcc_py_module_top_<mod>()`` holding the
        module-level statements. Used when this compilation unit is a
        secondary module in a multi-file compile — the entry module's
        ``@main`` must call this before its own top-level body."""
        mod_name = self.ast_module.name or "mod"
        sanitised = self._module_symbol_suffix(mod_name)
        fnty = ir.FunctionType(_VOID, [])
        fn = ir.Function(
            self.module,
            fnty,
            name=f"_pcc_py_module_top_{sanitised}",
        )
        fn.linkage = "external"
        entry = fn.append_basic_block("entry")
        body_bb = fn.append_basic_block("body")
        done_bb = fn.append_basic_block("done")
        saved_builder = self.builder
        saved_fn = self.current_function
        saved_fd = self.current_func_def
        saved_env = self.env
        saved_loops = self.loop_stack
        saved_box_int_locals = self._box_int_locals
        saved_exact_int_flags = self._exact_int_env_flags
        setattr(self, "builder", ir.IRBuilder(entry))
        setattr(self, "current_function", fn)
        setattr(self, "current_func_def", None)
        self._open_python_activation(fn, True)
        setattr(self, "env", {})
        setattr(self, "_box_int_locals", self._should_box_python_ints())
        setattr(self, "_exact_int_env_flags", {})
        setattr(self, "loop_stack", [])
        self._emit_thread_safepoint()

        guard_name = f".pcc.module.init.{sanitised}"
        guard = self.module.globals.get(guard_name)
        if not isinstance(guard, ir.GlobalVariable):
            guard = ir.GlobalVariable(self.module, _I32, name=guard_name)
            guard.linkage = "internal"
            guard.initializer = ir.Constant(_I32, 0)
        seen = self.builder.load(guard, name=self._fresh("mod.init.seen"))
        already = self.builder.icmp_signed(
            "!=",
            seen,
            ir.Constant(_I32, 0),
            name=self._fresh("mod.init.done"),
        )
        # The runtime's own modules run once.
        runs_again = not getattr(self, "_runtime_port_module", False)
        ran_bb = fn.append_basic_block("ran") if runs_again else done_bb
        run_bb = fn.append_basic_block("run")
        if runs_again:
            asked_bb = fn.append_basic_block("asked")
            again = self._emit_module_file_answer(mod_name, asked_bb, done_bb)
            self.builder.position_at_end(asked_bb)
        self.builder.cbranch(already, ran_bb, body_bb)

        self.builder.position_at_end(body_bb)
        self.builder.store(ir.Constant(_I32, 1), guard)
        emit_foreign_access(self)
        self._emit_static_literal_init_call()
        self._emit_module_root_enters()
        self.builder.branch(run_bb)

        self.builder.position_at_end(run_bb)
        self._emit_module_docstring_binding()

        # ``@main`` and ``_pcc_py_module_top_*`` are IR functions like any other,
        # so they need the same per-function reset the user-function prologue
        # does.  Without it, module-level statements inherit whatever
        # ``_try_err_block`` / ``_active_handler_excs`` the LAST lowered
        # function left behind -- and the user-function prologue documents why
        # that is invalid: "an exception handler cannot span a Python function
        # boundary ... a retained IR value from an outer/nested emission is
        # invalid in fn".  A module-level ``try`` then branched into another
        # function's blocks, which is why pcc1 could not compile a nine-line
        # module-level try/except while the same construct inside a function was
        # fine.  It also explains the host/pcc1 split: whether the carried-over
        # block happened to be None depended on which function was lowered last.
        self._try_err_block = None
        self._cpy_operand_cleanup_block = None
        self._active_handler_excs = []
        self._emit_owned_stdlib_module_bindings()
        self._emit_stmts(tuple(body))
        self._module_body_ends = not self._builder_block_is_terminated()

        if not self._builder_block_is_terminated():
            # Make initialized sibling-module globals and classes visible to
            # the public C-API import bridge. This is the native equivalent of
            # publishing a module namespace after executing its top level;
            # extensions using PyImport_ImportModule must see the same compiled
            # modules that direct pcc imports already resolved.
            self._emit_globals_builtin()
            self.builder.branch(done_bb)
        if runs_again:
            # Last, when every global of the module is known.
            self.builder.position_at_end(ran_bb)
            self._emit_module_second_run(mod_name, again, run_bb, done_bb)

        self.builder.position_at_end(done_bb)
        if not self._builder_block_is_terminated():
            self._emit_owned_local_cleanup()
            self.builder.ret_void()
        # The module body is the ``<module>`` frame sys._getframe reaches.
        self._instrument_python_activation(fn, module_frame=True)

        setattr(self, "builder", saved_builder)
        setattr(self, "current_function", saved_fn)
        setattr(self, "current_func_def", saved_fd)
        setattr(self, "env", saved_env)
        setattr(self, "_box_int_locals", saved_box_int_locals)
        setattr(self, "_exact_int_env_flags", saved_exact_int_flags)
        setattr(self, "loop_stack", saved_loops)


    def _is_user_main_call_stmt(self, stmt) -> bool:
        """Zero-arg module-level ``main()`` expression statement (the
        user's own trailing call).  The self-backend entry skips it and
        instead calls the function directly at the end so its return
        value can become the process exit code."""
        if not isinstance(stmt, ExprStmt):
            return False
        expr = getattr(stmt, "expr", None)
        if expr is None:
            expr = getattr(stmt, "value", None)
        if not isinstance(expr, Call):
            return False
        if getattr(expr, "args", ()) or getattr(expr, "kwargs", ()):
            return False
        func = getattr(expr, "func", None)
        return isinstance(func, Name) and getattr(func, "ident", None) == "main"

    def _emit_trailing_main_exit_code(self, stmt) -> ir.Value:
        """Invoke the user's trailing module-level ``main()`` and turn
        its return value into the process exit code (self-backend pcc
        convention): ``None`` -> 0, int -> the value. Falls back to
        plain statement emission (exit 0) when a zero-arg direct call
        cannot be formed."""
        fn = self.functions.get("main")
        if not isinstance(fn, ir.Function) or len(fn.args) != 0:
            self._emit_stmts((stmt,))
            return ir.Constant(_I32, 0)
        ast_func_def = self._find_user_funcdef("main")
        if ast_func_def.is_async or funcdef_has_source_yield(ast_func_def):
            # A source generator/coroutine call constructs its object. The
            # trailing-main exit convention must neither drive that object
            # nor treat it as an integer return value.
            self._emit_stmts((stmt,))
            return ir.Constant(_I32, 0)
        # Use the ordinary call boundary. Effect analysis can give a regular
        # Python main() the resumable ABI when it reaches Event.wait() etc.
        # Expression lowering drives that child for a synchronous caller and
        # preserves call-result roots/errors. A raw builder.call would return
        # the generator without executing main's body. Its declared IR return
        # type is then also the wrong type for the eventual exit value.
        ret_val = self._emit_expr(stmt.expr)
        ret_ty = ret_val.type
        if isinstance(ret_ty, ir.VoidType):
            return ir.Constant(_I32, 0)
        if isinstance(ret_ty, ir.IntType):
            if ret_ty.width == 32:
                return ret_val
            if ret_ty.width > 32:
                return self.builder.trunc(
                    ret_val, _I32, name=self._fresh("user.main.exit")
                )
            return self.builder.zext(
                ret_val, _I32, name=self._fresh("user.main.exit")
            )
        if not isinstance(ret_ty, ir.PointerType):
            return ir.Constant(_I32, 0)
        # Boxed object return: None -> 0, otherwise unbox as int.
        none_gv = declare_runtime_global(self.module, "py_None")
        none_val = self.builder.load(none_gv, name=self._fresh("user.main.none"))
        is_none = self.builder.icmp_unsigned(
            "==", ret_val, none_val, name=self._fresh("user.main.isnone")
        )
        code_slot = self.builder.alloca(_I32, name=self._fresh("user.main.code"))
        self.builder.store(ir.Constant(_I32, 0), code_slot)
        bb_unbox = self.current_function.append_basic_block("user.main.unbox")
        bb_done = self.current_function.append_basic_block("user.main.done")
        self.builder.cbranch(is_none, bb_done, bb_unbox)
        self.builder.position_at_end(bb_unbox)
        ov_slot = self.builder.alloca(_I32, name=self._fresh("user.main.ov"))
        self.builder.store(ir.Constant(_I32, 0), ov_slot)
        as_i64 = self.builder.call(
            self.runtime["py_int_to_i64"],
            [ret_val, ov_slot],
            name=self._fresh("user.main.i64"),
        )
        self._emit_post_call_err_check(stmt.span)
        as_i32 = self.builder.trunc(
            as_i64, _I32, name=self._fresh("user.main.exit")
        )
        self.builder.store(as_i32, code_slot)
        self.builder.branch(bb_done)
        self.builder.position_at_end(bb_done)
        self._gc_release(ret_val)
        return self.builder.load(
            code_slot, name=self._fresh("user.main.code.load")
        )

    def _emit_program_end_call(self) -> None:
        """Run ``_PROGRAM_END_CALLS`` before the modules are torn down.

        A program that ends waits for its non-daemon threads, whether its
        main module returned or raised.
        """
        linked = getattr(self, "_sibling_module_inits", ())
        calls = [call for call in _PROGRAM_END_CALLS if call[0] in linked]
        if not calls:
            return
        name = "_pcc_py_program_end"
        fn = self.module.globals.get(name)
        if fn is None:
            fn = ir.Function(self.module, ir.FunctionType(_VOID, []), name=name)
            fn.linkage = "internal"
            self._build_program_end(fn, calls)
        self.builder.call(fn, [])

    def _build_program_end(self, fn, calls) -> None:
        saved_builder = self.builder
        builder = ir.IRBuilder(fn.append_basic_block("entry"))
        self.builder = builder
        null = ir.Constant(_CSTR, None)
        for module_name, function_name in calls:
            module_text = self._ptr_to_cstr(
                self._cstr_global(module_name, ".pcc.program.end.module." + module_name)
            )
            function_text = self._ptr_to_cstr(
                self._cstr_global(function_name, ".pcc.program.end.call." + module_name)
            )
            found = fn.append_basic_block("found")
            call = fn.append_basic_block("call")
            called = fn.append_basic_block("called")
            failed = fn.append_basic_block("failed")
            report = fn.append_basic_block("report")
            done = fn.append_basic_block("done")
            module = builder.call(self.runtime["py_sys_modules_find"], [module_text])
            builder.cbranch(builder.icmp_unsigned("==", module, null), failed, found)
            builder.position_at_end(found)
            function = builder.call(self.runtime["py_obj_getattr"], [module, function_text])
            builder.call(self.runtime["py_decref"], [module])
            builder.cbranch(builder.icmp_unsigned("==", function, null), failed, call)
            builder.position_at_end(call)
            arguments = builder.call(self.runtime["py_tuple_new"], [ir.Constant(_I64, 0)])
            result = builder.call(self.runtime["py_obj_call"], [function, arguments, null])
            builder.call(self.runtime["py_decref"], [arguments])
            builder.call(self.runtime["py_decref"], [function])
            builder.cbranch(builder.icmp_unsigned("==", result, null), failed, called)
            builder.position_at_end(called)
            builder.call(self.runtime["py_decref"], [result])
            builder.branch(done)
            # A module that was never imported leaves no error.
            builder.position_at_end(failed)
            pending = builder.call(self.runtime["py_err_occurred"], [])
            builder.cbranch(
                builder.icmp_signed("!=", pending, ir.Constant(_I64, 0)), report, done,
            )
            builder.position_at_end(report)
            error = builder.call(self.runtime["py_current_exception"], [])
            builder.call(self.runtime["py_exc_print_unhandled"], [error])
            builder.call(self.runtime["py_clear_exception"], [])
            builder.branch(done)
            builder.position_at_end(done)
        builder.ret_void()
        self.builder = saved_builder

    def _emit_program_main(self, body: list["Stmt"]) -> None:
        """Synthesize ``i32 @main(i32 argc, i8** argv)`` holding
        module-level statements.

        Emits each queued module-level statement; a ``class`` statement
        creates its class where it executes. Returns 0.
        """
        if self.module.globals.get("main") is not None:
            # User provided a C-style ``main`` function already; leave
            # it alone. This is a pcc-py convention for hand-written
            # entry points.
            return
        by_name = main_module_runs_by_name(self)
        if by_name:
            # The module's code is a function of its own, which main starts.
            self._emit_module_top_init(body)
        fnty = ir.FunctionType(_I32, [_I32, _CSTR.as_pointer()])
        fn = ir.Function(self.module, fnty, name="main")
        entry = fn.append_basic_block("entry")
        saved_builder = self.builder
        saved_fn = self.current_function
        saved_fd = self.current_func_def
        saved_env = self.env
        saved_loops = self.loop_stack
        saved_box_int_locals = self._box_int_locals
        saved_exact_int_flags = self._exact_int_env_flags
        setattr(self, "builder", ir.IRBuilder(entry))
        setattr(self, "current_function", fn)
        setattr(self, "current_func_def", None)
        if not by_name:
            self._open_python_activation(fn, True)
        setattr(self, "env", {})
        setattr(self, "_box_int_locals", self._should_box_python_ints())
        setattr(self, "_exact_int_env_flags", {})
        setattr(self, "loop_stack", [])
        triple = getattr(self, "_target_triple", "") or ""
        if not triple:
            from pcc.frontends.python.pipeline_targets import host_target_triple
            triple = host_target_triple()
        publishes_table = (
            precise_stackmap_target_publishes_tables(triple)
            and os.environ.get("PCC_SELF_LINK", "").strip().lower() != "cc"
        )
        if precise_stackmap_tables_enabled(triple) and publishes_table:
            # The Mach-O executable link defines this name at the start of the
            # linked table (ELF and PE links do not yet); the GC stack walk
            # finds the table through the pointer published here. It is
            # main's first instruction: every mapped frame then enters and
            # leaves under one walk state (entry-hoisted enters follow it).
            table = self.module.globals.get(PRECISE_STACKMAP_TABLE_SYMBOL)
            if table is None:
                table = ir.GlobalVariable(
                    self.module, ir.IntType(8), name=PRECISE_STACKMAP_TABLE_SYMBOL,
                )
                table.linkage = "external"
                table.global_constant = True
            self.builder.call(
                self.runtime["pcc_gc_register_precise_stackmap_table"],
                [table],
            )
        # The explicit host-cc oracle does not synthesize the owned table.
        # Without publication the mapped frame entries keep registering their
        # slots; requiring this symbol would make that valid route fail link.
        if not self.emit_cpy_main_exitcode:
            emit_process_alone(self)
        self._emit_thread_safepoint()

        self.builder.call(
            self.runtime["py_set_program_args"],
            [fn.args[0], fn.args[1]],
        )
        if self.emit_cpy_main_exitcode:
            # Establish CPython on the process main thread before any module
            # statement can launch a worker whose first action enters the
            # libpython bridge.  The per-function emission guard keeps later
            # imports in this generated main from adding a duplicate call.
            self._ensure_cpy_init()

        sibling_init_functions = []
        for sibling_mod in self._sibling_module_inits:
            sanitised_sib = self._module_symbol_suffix(sibling_mod)
            sib_top = f"_pcc_py_module_top_{sanitised_sib}"
            existing = self.module.globals.get(sib_top)
            if existing is None:
                sib_fn = ir.Function(
                    self.module,
                    ir.FunctionType(_VOID, []),
                    name=sib_top,
                )
                sib_fn.linkage = "external"
            else:
                sib_fn = existing
            sibling_init_functions.append((sibling_mod, sib_fn))

        # Register every compiled sibling before executing any of them. A C
        # extension may import a sibling that is later in the eager order; the
        # runtime can now execute that guarded top-init on demand.
        for sibling_mod, sib_fn in sibling_init_functions:
            mod_name_ptr = self._ptr_to_cstr(
                self._cstr_global(
                    sibling_mod,
                    f".pcc.compiled.init.name.{sibling_mod}",
                )
            )
            init_ptr = sib_fn
            if init_ptr.type != _CSTR:
                init_ptr = self.builder.bitcast(
                    init_ptr,
                    _CSTR,
                    name=self._fresh("compiled.init.fn"),
                )
            # A library module is registered without the packages around it.
            register = ("py_compiled_module_register_component" if is_component_without_package(sibling_mod)
                        else "py_compiled_module_register_init")
            self.builder.call(self.runtime[register], [mod_name_ptr, init_ptr])

        # Sibling top-level code runs when an import statement reaches it.
        # Eager dependency-first execution cannot preserve a package's partial
        # state across cycles (parent setup; import child; child reads parent).
        storage_name = self._pooled_cstr_ptr(self.ast_module.name or "__main__", ".pcc.main.module.name")
        user_body = [] if by_name else list(body)
        if not by_name:
            emit_foreign_access(self)
            self._emit_static_literal_init_call()
            self._emit_module_root_enters()
            self.builder.call(self.runtime["py_main_module_publish"], [storage_name])
            self._emit_module_docstring_binding()
        trailing_main_stmt = None
        if (
            not self.emit_cpy_main_exitcode
            and user_body
            and self._is_user_main_call_stmt(user_body[-1])
        ):
            trailing_main_stmt = user_body.pop()
        # ``@main`` and ``_pcc_py_module_top_*`` are IR functions like any other,
        # so they need the same per-function reset the user-function prologue
        # does.  Without it, module-level statements inherit whatever
        # ``_try_err_block`` / ``_active_handler_excs`` the LAST lowered
        # function left behind -- and the user-function prologue documents why
        # that is invalid: "an exception handler cannot span a Python function
        # boundary ... a retained IR value from an outer/nested emission is
        # invalid in fn".  A module-level ``try`` then branched into another
        # function's blocks, which is why pcc1 could not compile a nine-line
        # module-level try/except while the same construct inside a function was
        # fine.  It also explains the host/pcc1 split: whether the carried-over
        # block happened to be None depended on which function was lowered last.
        self._try_err_block = None
        self._cpy_operand_cleanup_block = None
        self._active_handler_excs = []
        if by_name:
            code = self.module.globals["_pcc_py_module_top_" + self._module_symbol_suffix(self.ast_module.name or "mod")]
            self.builder.call(
                self.runtime["py_main_module_register"],
                [storage_name, self._pooled_cstr_ptr(self._module_source_filename(), ".pcc.main.module.file"),
                 self.builder.bitcast(code, _CSTR, name=self._fresh("main.module.code"))],
            )
            _emit_program_start_calls(self, fn.args[0])
            self.builder.call(self.runtime["py_main_module_start"], [])
            self._emit_post_call_err_check(self.module.source_span)
        else:
            self._emit_owned_stdlib_module_bindings()
        self._emit_stmts(tuple(user_body))
        self._module_body_ends = not self._builder_block_is_terminated()

        if not self._builder_block_is_terminated():
            if self.emit_cpy_main_exitcode:
                exit_code = self.builder.call(
                    self.runtime["py_cpy_main_exitcode"],
                    [],
                    name=self._fresh("cpy.exitcode"),
                )
            elif trailing_main_stmt is not None:
                exit_code = self._emit_trailing_main_exit_code(
                    trailing_main_stmt
                )
            else:
                exit_code = ir.Constant(_I32, 0)
            self._emit_program_end_call()
            self._emit_module_teardown_call(self.module.name or "mod")
            # ProgramNames records an untracked full-list read on iteration.
            # Materialize that same order before reversing it for teardown.
            for sibling_mod in reversed(list(self._sibling_module_inits)):
                self._emit_module_teardown_call(sibling_mod)
            self._emit_owned_local_cleanup()
            self.builder.ret(exit_code)
        # The entry module's body is the bottom ``<module>`` frame. Its push
        # is no GC frame enter, so mapped frames still enter after the
        # stack-map table publication above.
        if not by_name:
            self._instrument_python_activation(fn, module_frame=True)

        setattr(self, "builder", saved_builder)
        setattr(self, "current_function", saved_fn)
        setattr(self, "current_func_def", saved_fd)
        setattr(self, "env", saved_env)
        setattr(self, "_box_int_locals", saved_box_int_locals)
        setattr(self, "_exact_int_env_flags", saved_exact_int_flags)
        setattr(self, "loop_stack", saved_loops)
