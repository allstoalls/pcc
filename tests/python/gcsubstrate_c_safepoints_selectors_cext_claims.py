"""Safepoint emission, colored aging and relocation selectors, cext claim unlock contracts, graph-lock no-park leases.

Split from ``test_gc_threading_substrate.py``; collected only through
that facade so pytest node ids stay stable.
"""
from _gc_substrate_common import *  # noqa: F401,F403


def test_gc_safepoint_polls_thread_gate_in_c_and_pcc_python_runtime():

    py_src = PY_OBJ_PORT.read_text(encoding="utf-8")
    py_body = py_src.split('@c_abi_export("pcc_gc_safepoint")', 1)[1]
    py_body = py_body.split('@c_abi_export("pcc_gc_collect")', 1)[0]
    assert "pcc_gc_note_safepoint()" in py_body
    # Compiled-code polls are application gates (095b286f0): GC4 relocates
    # only while every other mutator is parked at one.
    assert "pcc_thread_safepoint_gate()" in py_body


def test_gc_alloc_polls_thread_gate_without_non_threaded_gc_step():

    py_src = PY_OBJ_PORT.read_text(encoding="utf-8")
    py_body = py_src.split('@c_abi_export("pcc_gc_alloc")', 1)[1]
    py_body = py_body.split('@c_abi_export("pcc_gc_retain")', 1)[0]
    assert "pcc_thread_safepoint()" in py_body
    assert py_body.index("pcc_thread_safepoint()") < py_body.index("pcc_gc_note_alloc(size)")
    assert "pcc_gc_safepoint()" not in py_body
    assert "pcc_gc_step(" not in py_body


def test_python_codegen_emits_thread_safepoint_at_loop_backedges_and_function_entry():
    core_src = CORE_HELPERS.read_text(encoding="utf-8")
    assert "def _emit_thread_safepoint" in core_src
    # Runtime library code polls pcc_thread_safepoint; compiled program code
    # polls the application gate, where a moving collector may relocate.
    assert 'poll = "pcc_thread_safepoint"' in core_src
    assert 'poll = "pcc_thread_safepoint_gate"' in core_src
    assert "self.builder.call(self.runtime[poll], [])" in core_src
    core_poll = core_src.split("def _emit_thread_safepoint", 1)[1].split(
        "def _alloca_in_entry", 1
    )[0]
    assert "self.builder.load_atomic(" in core_poll
    # The one request load (the stop request; the gray-worklist flush
    # request went with the tracing collectors) uses the ordering the
    # inliner's exact poll recognizer accepts. Only the slow path needs
    # acquire (checked below).
    assert core_poll.count("SAFEPOINT_POLL_LOAD_ORDERING,") == 1
    assert "\n            4,\n" in core_poll
    assert "self.builder.load(" not in core_poll

    while_src = CONTROL_FLOW_LOWERING.read_text(encoding="utf-8")
    assert 'name=self._fresh("while.latch")' in while_src
    assert (
        "self.loop_stack.append((latch_bb, end_bb, self._loop_finally_base()))"
        in while_src
    )
    # Loop latches poll at an application gate, which is the thread poll
    # followed by the check for a collection step or a waiting signal.
    assert "self._emit_application_safepoint(runs_signal_handlers=True)" in while_src
    application = core_src.split("def _emit_application_safepoint", 1)[1].split("def ", 1)[0]
    assert application.split('"""')[2].strip().startswith("self._emit_thread_safepoint()\n")
    assert "self.builder.branch(cond_bb)" in while_src

    for_src = FOR_LOOP_LOWERING.read_text(encoding="utf-8")
    assert (
        for_src.count("self._emit_thread_safepoint()")
        + for_src.count("self._emit_application_safepoint(runs_signal_handlers=True)")
    ) >= 8
    for marker in [
        '"for.cpy.latch"',
        '"for.obj.latch"',
        '"for.iter.latch"',
        '"comp.latch"',
    ]:
        assert marker in for_src

    user_src = USER_FUNCTION_LOWERING.read_text(encoding="utf-8")
    assert "def _low_builder_thread_safepoint" in user_src
    assert '"pcc_thread_safepoint"' in user_src
    # A user function polls at its entry gate (thread poll, then the
    # automatic-collection check).
    assert "self._emit_application_safepoint()" in user_src
    low_poll = user_src.split("def _emit_thread_safepoint_poll_llvm", 1)[1].split(
        "def _low_builder_branch", 1
    )[0]
    assert "builder.load_atomic(" in low_poll
    assert low_poll.count("SAFEPOINT_POLL_LOAD_ORDERING,") == 1  # the stop request only
    # The fast path only selects pcc_thread_safepoint, which re-reads the
    # stop request with acquire before deciding not to park.
    kernel = THREAD_KERNEL_PTHREAD.read_text(encoding="utf-8")
    slow = kernel.split("def pcc_thread_safepoint() -> None:", 1)[1].split("\n@c_abi_export", 1)[0]
    assert ('atomic_load_i32(global_addr("pcc_thread_stop_requested"), 0, "acquire")'
            in slow)
    assert "\n        4,\n" in low_poll
    assert "builder.load(" not in low_poll


def test_python_codegen_ir_contains_loop_and_entry_thread_safepoints(
    tmp_path,
    monkeypatch,
):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    src = tmp_path / "loop_safepoints.py"
    out_ll = tmp_path / "loop_safepoints.ll"
    src.write_text(textwrap.dedent("""
        def spin(n: int) -> int:
            acc = 0
            while acc < n:
                acc = acc + 1
                if acc == 3:
                    continue
            for i in range(0, n):
                acc = acc + i
            return acc
        """).lstrip(), encoding="utf-8")

    compile_python(
        str(src),
        str(out_ll),
        ir_scaffold_mode="on",
        emit_llvm_only=True,
    )
    ir_text = out_ll.read_text(encoding="utf-8")
    assert "@pcc_thread_stop_requested = external global i32" in ir_text
    # The slow path parks at an application gate (095b286f0).
    assert (
        "declare external void @pcc_thread_safepoint_gate()" in ir_text
        or "declare void @pcc_thread_safepoint_gate()" in ir_text
    )
    assert ir_text.count("@pcc_thread_safepoint_gate()") >= 4
    stop_loads = [
        line.strip()
        for line in ir_text.splitlines()
        if "@pcc_thread_stop_requested" in line and "load" in line
    ]
    assert len(stop_loads) >= 4
    assert all("load atomic i32" in line for line in stop_loads)
    from pcc.ir.optimization.inline import SAFEPOINT_POLL_LOAD_ORDERING
    assert all(" " + SAFEPOINT_POLL_LOAD_ORDERING + ", align 4" in line for line in stop_loads)
    assert not any(" load i32" in line for line in stop_loads)
    assert "while.latch" in ir_text
    assert "for.step" in ir_text


def test_python_codegen_compiled_hot_loop_parks_via_generated_acquire_poll(
    tmp_path,
    monkeypatch,
    threaded_pcc_runtime_archive: Path,
):
    """A generated infinite loop must be the worker's only STW entry path."""
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    monkeypatch.delenv("PCC_SELF_LINK", raising=False)
    src = tmp_path / "generated_stop_poll.py"
    exe = tmp_path / "generated_stop_poll"
    src.write_text(textwrap.dedent(r'''
        from pcc.extern import c_abi_typed_export, c_int64, c_ptr, extern
        from pcc.unsafe import (
            atomic_load_i32,
            atomic_store_i32,
            define_global_i32,
            function_addr,
            global_addr,
            load_ptr,
            null,
            stack_alloc,
        )

        pcc_thread_start = extern(
            "pcc_thread_start", (c_ptr, c_ptr, c_ptr), c_int64
        )
        pcc_thread_join = extern("pcc_thread_join", (c_ptr, c_ptr), c_int64)
        pcc_threads_enabled = extern("pcc_threads_enabled", (), c_int64)
        pcc_stop_the_world = extern("pcc_stop_the_world", (), c_int64)
        pcc_resume_world = extern("pcc_resume_world", (), c_int64)
        sched_yield = extern("sched_yield", (), c_int64)

        define_global_i32("generated_poll_entered", 0)
        define_global_i32("generated_poll_release", 0)
        define_global_i32("generated_poll_exited", 0)

        @c_abi_typed_export("generated_poll_worker", "ptr", ("ptr",))
        def generated_poll_worker(arg):
            atomic_store_i32(
                global_addr("generated_poll_entered"), 0, 1, "release"
            )
            # This loop has no call or finite bound that could satisfy STW.
            # Its gate load is deliberately relaxed: the generated stop poll
            # is the worker's only acquire and only safepoint after entry.
            while atomic_load_i32(
                global_addr("generated_poll_release"), 0, "relaxed"
            ) == 0:
                pass
            atomic_store_i32(
                global_addr("generated_poll_exited"), 0, 1, "release"
            )
            return null()

        def main() -> None:
            if pcc_threads_enabled() != 1:
                print("threads-disabled")
                return
            handle_out = stack_alloc(8)
            if pcc_thread_start(
                handle_out, function_addr("generated_poll_worker"), null()
            ) != 0:
                print("start-failed")
                return
            while atomic_load_i32(
                global_addr("generated_poll_entered"), 0, "acquire"
            ) == 0:
                pass

            # The gate is still closed, so this cannot succeed by natural
            # worker completion.  Only the generated loop poll can park it.
            if pcc_stop_the_world() != 0:
                print("stop-failed")
                return
            atomic_store_i32(
                global_addr("generated_poll_release"), 0, 1, "release"
            )
            turns = 0
            while turns < 256:
                sched_yield()
                turns = turns + 1
            if atomic_load_i32(
                global_addr("generated_poll_exited"), 0, "relaxed"
            ) != 0:
                print("worker-escaped-stw")
                return
            if pcc_resume_world() != 0:
                print("resume-failed")
                return
            if pcc_thread_join(load_ptr(handle_out, 0), null()) != 0:
                print("join-failed")
                return
            if atomic_load_i32(
                global_addr("generated_poll_exited"), 0, "acquire"
            ) != 1:
                print("worker-did-not-exit")
                return
            print("generated-stop-poll-ok")

        main()
        ''').lstrip(), encoding="utf-8")

    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
        backend="self",
        runtime_archive=str(threaded_pcc_runtime_archive),
    )
    result = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=20
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "generated-stop-poll-ok"


def test_python_codegen_zero_poll_env_disables_implicit_safepoints(
    tmp_path,
    monkeypatch,
):
    """``PCC_IMPLICIT_THREAD_SAFEPOINTS=0`` (runtime poll owners) means no polls."""
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.delenv("PCC_WITH_THREADS", raising=False)
    monkeypatch.setenv("PCC_IMPLICIT_THREAD_SAFEPOINTS", "0")
    src = tmp_path / "no_implicit_safepoints.py"
    out_ll = tmp_path / "no_implicit_safepoints.ll"
    src.write_text(
        "def identity(value: int) -> int:\n"
        "    return value\n",
        encoding="utf-8",
    )

    compile_python(
        str(src),
        str(out_ll),
        ir_scaffold_mode="on",
        emit_llvm_only=True,
    )

    ir_text = out_ll.read_text(encoding="utf-8")
    assert "call void @pcc_thread_safepoint()" not in ir_text
    assert not [
        line
        for line in ir_text.splitlines()
        if "@pcc_thread_stop_requested" in line and "load" in line
    ]


def test_refcount_cycle_gc_collect_wraps_stw_gate_in_c_and_pcc_python_runtime():

    py_src = PY_OBJ_GC_PORT.read_text(encoding="utf-8")
    py_body = py_src.split('@c_abi_export("py_gc_collect")', 1)[1]
    assert 'extern("pcc_stop_the_world"' in py_src
    assert 'extern("pcc_resume_world"' in py_src
    assert "pcc_stop_the_world()" in py_body
    assert "while stw != 0:" in py_body
    assert "pcc_thread_safepoint()" in py_body
    assert "pcc_gc_default_table_lock()" in py_body
    assert "pcc_gc_default_table_unlock()" in py_body
    assert "pcc_resume_world()" in py_body
    assert py_body.index("pcc_gc_default_table_lock()") < py_body.index(
        'atomic_store_i32(collecting_slot, 0, 1, "release")'
    )
    assert py_body.rindex("pcc_gc_default_table_unlock()") < py_body.rindex(
        "pcc_resume_world()"
    )


def test_graph_lock_outermost_ownership_is_one_no_park_lease():

    strict = (
        RUNTIME_DIR / "py" / "freestanding_runtime_high_substrate.py"
    ).read_text(encoding="utf-8")
    strict_lock = strict.split("def pcc_py_gc_minor_graph_lock() -> None:", 1)[
        1
    ].split('@c_abi_export("pcc_py_gc_minor_graph_lock_for")', 1)[0]
    # The acquisition is the thread kernel's: the outermost one registers the
    # thread, takes the word and then raises the no-park depth together with
    # the lock's own depth, in the kernel's one thread state word.
    assert 'pcc_thread_graph_lock_acquire_for(global_addr("g_pcc_py_gc_minor_graph_lock"), 0)' in strict_lock
    kernel = (
        RUNTIME_DIR / "py" / "freestanding_thread_kernel_pthread.py"
    ).read_text(encoding="utf-8")
    kernel_enter = kernel.split(
        "def pcc_thread_graph_lock_acquire_for(lock_word, site: i64) -> None:", 1
    )[1].split('@c_abi_export("pcc_thread_graph_lock_release")', 1)[0]
    strict_registration = kernel_enter.index("pcc_current_thread_id()")
    strict_cas = kernel_enter.index("atomic_cas_i32(lock_word")
    strict_enter = kernel_enter.index("store_i64(state_slot, 0, state + 16777217)")
    assert strict_registration < strict_cas < strict_enter
    # The outermost release frees the word first; a deferred tripwire is
    # handed back before the no-park exit, which the caller then performs
    # after reporting it.
    kernel_release = kernel.split(
        "def pcc_thread_graph_lock_release(lock_word) -> int:", 1
    )[1].split('@c_abi_export("pcc_thread_graph_lock_depth")', 1)[0]
    strict_physical = kernel_release.index('atomic_store_i32(lock_word, 0, 0, "release")')
    strict_handback = kernel_release.index("return 1", strict_physical)
    strict_own_exit = kernel_release.index("pcc_thread_safepoint()", strict_handback)
    assert strict_physical < strict_handback < strict_own_exit
    strict_unlock = strict.split(
        "def pcc_py_gc_minor_graph_unlock() -> None:", 1
    )[1]
    strict_release = strict_unlock.index("pcc_thread_graph_lock_release(")
    strict_deferred = strict_unlock.index(
        "_finish_deferred_tripwire()", strict_release
    )
    strict_exit = strict_unlock.index(
        "pcc_thread_no_park_exit()", strict_deferred
    )
    assert strict_release < strict_deferred < strict_exit
