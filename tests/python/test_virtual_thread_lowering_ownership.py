"""Static ownership regressions for native virtual-thread lowering.

Source contracts and parsed emitted ownership checks cover native lowering.
The dynamic callback test follows actual slot identities, suspension-frame
cells and cleanup edges; native controls use the same lifetime scenario.
"""

import textwrap
from pathlib import Path

import pytest

from tests.python.root_slot_contract import RootSlotContract


REPO = Path(__file__).resolve().parents[2]
LOWERING = REPO / "pcc" / "frontends" / "python" / "codegen" / "native_virtual_thread.py"


def _source() -> str:
    return LOWERING.read_text(encoding="utf-8")


def _between(source: str, start: str, end: str) -> str:
    start_index = source.index(start)
    return source[start_index:source.index(end, start_index)]


def test_worker_completion_drops_the_independent_owned_result() -> None:
    resume = _between(
        _source(),
        "    def _emit_virtual_thread_resume_function(",
        "    def _emit_virtual_thread_spawn(",
    )

    complete = resume.index('self.runtime["py_virtual_thread_complete"]')
    release = resume.index("self._gc_release(result_obj)", complete)
    returned = resume.index("self.builder.ret(rc)", release)
    assert "if ret_ty is not None and not isinstance(ret_ty, NoneType):" in resume
    assert complete < release < returned


def test_spawn_failure_releases_vthread_before_allocating_owned_error(monkeypatch) -> None:
    from tests.python.test_slot_call_operand_roots import _emit
    from tests.python.test_virtual_thread_spawn_slot_ownership import (
        _assert_spawn_contract, _spawn_source,
    )

    for direct in ("0", "1"):
        monkeypatch.setenv("PCC_DIRECT_GENERATOR_TASKS", direct)
        for generator in (False, True):
            _assert_spawn_contract(_emit(_spawn_source(generator)))


def test_dynamic_vthread_arguments_release_through_owned_expression_policy() -> None:
    source = _source()
    boundaries = (
        ("cancel", "run", "py_virtual_thread_cancel"),
        ("result", "exception", "py_virtual_thread_result"),
        ("exception", "outcome", "py_virtual_thread_exception"),
        ("outcome", "state", "py_virtual_thread_outcome"),
        ("state", "sleep", "py_virtual_thread_state"),
    )

    for operation, next_operation, runtime_name in boundaries:
        branch = _between(
            source,
            f'        if kind == "pcc.virtual_thread.{operation}":',
            f'        if kind == "pcc.virtual_thread.{next_operation}":',
        )
        emitted = branch.index("target_obj = self._emit_as_object(args[0])")
        called = branch.index(f'self.runtime["{runtime_name}"]', emitted)
        released = branch.index(
            "self._release_virtual_thread_argument(target_obj, args[0])", called
        )
        assert emitted < called < released


def test_multioperand_vthread_calls_trace_reload_and_lifo_release_early_objects() -> None:
    source = _source()
    branches = (
        ("send", "recv", "py_virtual_thread_channel_send_begin"),
        ("recv", "close_sender", "py_virtual_thread_channel_recv_begin"),
        ("select2", "join", "py_virtual_thread_channel_select2_begin"),
        ("join", "cancel", "py_virtual_thread_join"),
        ("sleep", "block_on_fd", "py_virtual_thread_sleep"),
        ("block_on_fd", "block_current_on_fd", "py_virtual_thread_block_on_fd"),
    )

    for operation, next_operation, runtime_name in branches:
        branch = _between(
            source,
            f'        if kind == "pcc.virtual_thread.{operation}":',
            f'        if kind == "pcc.virtual_thread.{next_operation}":',
        )
        rooted = branch.index("self._enter_virtual_thread_operand_root(")
        later_operand = branch.index(
            "self._emit_expr_with_cpy_operand_cleanup(", rooted
        )
        if operation == "join":
            probe = branch.index('self.runtime["py_virtual_thread_join_ready"]')
            reload_probe = branch.index("self._load_virtual_thread_operand_root(", later_operand)
            result = branch.index('self.runtime["py_virtual_thread_result"]')
            publish = branch.index("self._vthread_publish_owned_result(")
            drop = branch.index("self._release_virtual_thread_argument(")
            unroot = branch.index("self._release_rooted_pcc_lifetimes(", drop)
            wait = branch.index("self.builder.position_at_end(wait_bb)")
            assert later_operand < probe < reload_probe < result < publish < drop < unroot < wait
            assert wait < branch.index(f'self.runtime["{runtime_name}"]')
            later_operand = wait
        runtime_call = branch.index(f'self.runtime["{runtime_name}"]')
        reloaded = branch.index(
            "self._load_virtual_thread_operand_root(", later_operand
        )
        released = branch.index(
            "self._release_rooted_pcc_lifetimes(", runtime_call
        )
        assert "rooted_pcc_lifetimes=" in branch
        assert rooted < later_operand < runtime_call < reloaded < released


def test_current_wait_and_sleep_current_root_current_across_scalar_lowering() -> None:
    source = _source()
    current_wait = _between(
        source,
        "    def _emit_virtual_thread_current_fd_wait(",
        "    def _emit_virtual_thread_resume_function(",
    )
    sleep_current = _between(
        source,
        '        if kind == "pcc.virtual_thread.sleep_current":',
        '        if kind == "pcc.virtual_thread.result":',
    )

    for branch, runtime_name in (
        (current_wait, "py_virtual_thread_block_on_fd"),
        (sleep_current, "py_virtual_thread_sleep"),
    ):
        root = branch.index("self._enter_virtual_thread_operand_root(")
        scalar = branch.index("as_i64=True", root)
        reload = branch.index(
            "self._load_virtual_thread_operand_root(", scalar
        )
        runtime_call = branch.index(
            "self.runtime[runtime_name]" if branch is current_wait
            else f'self.runtime["{runtime_name}"]'
        )
        release = branch.index(
            "self._release_rooted_pcc_lifetimes(", runtime_call
        )
        assert "rooted_pcc_lifetimes=" in branch
        assert root < scalar < runtime_call < reload < release


def _callback_lifetime_program(failing_argument=False):
    # Reuse the executed may-park/finalizer scenario; make the callable itself
    # temporary so a caller-owned parameter cannot hide its missing root.
    from tests.python.test_may_park_operand_publication import _MAY_PARK_NATIVE_PROGRAM

    program = _MAY_PARK_NATIVE_PROGRAM.replace(
        "class Combine:\n", "class Combine:\n    def __del__(self):\n        events.append('callback-drop')\n",
    ).replace(
        "def handler(callback):\n    return callback(Token(), leaf())",
        "def handler():\n    return vt.call(Combine(), Token(), leaf())",
    ).replace("vt.spawn(handler, Combine())", "vt.spawn(handler)")
    program = program.replace(
        "    vt.yield_now()\n    return [2]",
        "    vt.yield_now()\n    gc.collect()\n    assert events == []\n    return [2]",
    ).replace(
        "    def __call__(self, token, value):\n",
        "    def __call__(self, token, value):\n        assert events == []\n",
    )
    if failing_argument:
        program = program.replace("    return [2]", "    raise ValueError('argument failed')")
        program = program.replace(
            "def handler():\n    return vt.call(Combine(), Token(), leaf())",
            "def handler():\n    try:\n        return vt.call(Combine(), Token(), leaf())\n"
            "    except ValueError:\n        return 17",
        )
    return program


# A status-failure edge reports only if TLS is empty. Its NEW exception is
# borrowed by py_raise, which establishes an independent TLS owner; the
# reporter must then retire its NEW owner before borrowing TLS for traceback.
_STATUS_REPORTER_CALLS = frozenset((
    "py_err_occurred", "py_exc_new", "py_raise", "pcc_gc_release",
    "py_current_exception", "py_exc_append_frame_carets",
))


def _status_reporters(module):
    """Verify every reporter path, ownership handoff and traceback operand."""
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel

    def args(ins):
        return [value for _, value in ins.data[4]]

    def called(ins, name):
        return ins.kind == "call" and not ins.data[3] and ins.data[2] == name

    reporters = set()
    for fn in module.functions:
        if not fn.name.lstrip("_").startswith("pcc_slot_call_status_report"):
            continue
        blocks = get_indexed_function_kernel(fn).materialize_legacy_blocks(fn)
        calls = [ins for block in blocks for ins in block.instructions if ins.kind == "call"]
        assert calls and all(not ins.data[3] and ins.data[2] in _STATUS_REPORTER_CALLS
                             for ins in calls), "unmodeled slot-status reporter body"
        assert not fn.is_global and fn.ret_type.is_void
        assert len(fn.args) == 7 and not fn.is_vararg
        assert all(arg.type.is_ptr for arg in fn.args[:4])
        assert all(arg.type.is_int and arg.type.width == width
                   for arg, width in zip(fn.args[4:], (32, 1, 64)))
        message, function_name, filename, source_line, line, has_frame, carets = [arg.name for arg in fn.args]
        reports = [block for block in blocks if any(called(ins, "py_exc_new")
                                                   for ins in block.instructions)]
        frames = [block for block in blocks if any(called(ins, "py_exc_append_frame_carets")
                                                  for ins in block.instructions)]
        exits = [block for block in blocks if block.terminator.kind == "ret_void"]
        assert len(reports) == len(exits) == 1
        entry, report, done = blocks[0], reports[0], exits[0]
        assert all(not block.phis for block in blocks)
        assert not done.instructions, "pending TLS must return without touching an owner"
        assert len(entry.instructions) == 2
        pending, check = entry.instructions
        assert called(pending, "py_err_occurred") and not args(pending)
        assert check.kind == "icmp" and check.data[0] == "ne"
        assert check.data[3:] == (pending.data[0], "0")
        # A pending exception stays the current one and only gains this
        # site's frame, read from TLS, when the site has one.
        by_name = {block.name: block for block in blocks}
        raised = None
        if entry.terminator.kind == "br_cond":
            raised = by_name.get(entry.terminator.data[1])
        assert (raised is not None and raised is not report and not raised.instructions
                and entry.terminator.data[0] == check.data[1]
                and entry.terminator.data[2] == report.name), (
            "status reporter must leave a pending exception unchanged"
        )
        assert len(frames) == 2
        frame = next(block for block in frames if len(block.instructions) == 1)
        raised_frame = next(block for block in frames if block is not frame)
        assert len(blocks) == len({
            entry.name, report.name, frame.name, raised.name, raised_frame.name, done.name,
        }) == 6
        assert raised.terminator.kind == "br_cond" and raised.terminator.data == (
            has_frame, raised_frame.name, done.name,
        ), "pending traceback must follow its has-frame parameter"
        assert len(raised_frame.instructions) == 2
        pending_current, pending_appended = raised_frame.instructions
        assert called(pending_current, "py_current_exception") and not args(pending_current)
        assert called(pending_appended, "py_exc_append_frame_carets") and args(pending_appended) == [
            pending_current.data[0], function_name, filename, source_line, line, carets,
        ], "pending frame must use the borrowed TLS exception and source arguments"
        assert raised_frame.terminator.kind == "br" and raised_frame.terminator.data == (done.name,)
        assert len(report.instructions) == 4 and all(
            called(ins, name) for ins, name in zip(report.instructions, (
                "py_exc_new", "py_raise", "pcc_gc_release", "py_current_exception",
            ))
        ), "status reporter must raise, release its NEW owner once, then borrow TLS"
        created, raised, released, current = report.instructions
        assert args(created) == ["7", message]
        assert args(raised) == [created.data[0]], "status reporter must raise its NEW exception"
        assert args(released) == [created.data[0]], (
            "status reporter must release its NEW exception owner"
        )
        assert not args(current)
        assert report.terminator.kind == "br_cond" and report.terminator.data == (
            has_frame, frame.name, done.name,
        ), "status reporter traceback must follow its has-frame parameter"
        assert len(frame.instructions) == 1
        appended = frame.instructions[0]
        assert called(appended, "py_exc_append_frame_carets") and args(appended) == [
            current.data[0], function_name, filename, source_line, line, carets,
        ], "status reporter frame must use the borrowed TLS exception and source arguments"
        assert frame.terminator.kind == "br" and frame.terminator.data == (done.name,)
        reporters.add(fn.name)
    return reporters


def _assert_callback_exception_owner_path(
    blocks, start, expected_roots, expected_leases, expected_target, one_slot_maps,
    reporters=frozenset(),
):
    """Follow the real cleanup CFG while tracking the selecting TLS owner."""
    by_name = {block.name: block for block in blocks}
    rows = [ins for block in blocks for ins in block.instructions]
    addresses = RootSlotContract(blocks)
    slot = addresses.slot

    def called(ins, name):
        return (ins.kind == "call" and not ins.data[3]
                and RootSlotContract.called(ins, name))

    def args(ins):
        return [value for _, value in ins.data[4]]

    swap_slots = {slot(args(ins)[0]) for ins in rows if called(ins, "py_tls_exc_swap_slot")}
    initialized = {slot(ins.data[3]) for ins in by_name["entry"].instructions
                   if ins.kind == "store" and ins.data[1] == "null"}
    acquired = {ins.data[0]: slot(args(ins)[0]) for ins in rows
                if called(ins, "pcc_gc_foreign_lease_acquire")}
    comparisons = {ins.data[1]: ins for ins in rows if ins.kind == "icmp"}
    pending_reads = {ins.data[0] for ins in rows if called(ins, "py_err_occurred")}
    incoming = object()
    tls = incoming
    saved, registered, drops, releases, trace = {}, [], [], [], []
    borrowed = set()
    block, visited = by_name[start], set()
    while block.name not in visited:
        assert block.name != expected_target, "cleanup reached its error target before disposing every operand"
        visited.add(block.name)
        for ins in block.instructions:
            if ins.kind == "call":
                assert any(called(ins, name) for name in (
                    "pcc_gc_frame_enter_lifo", "pcc_gc_frame_leave_lifo",
                    "py_tls_exc_swap_slot", "py_clear_exception", "py_err_occurred",
                    "pcc_gc_foreign_lease_release", "pcc_gc_store_root",
                    "py_current_exception", "py_exc_append_frame_carets",
                )) or (ins.data[2] in reporters and not ins.data[3]), (
                    "unmodeled runtime call on protected cleanup path"
                )
            if ins.kind == "call" and ins.data[2] in reporters:
                # It establishes the selecting exception, so it must come
                # before anything saves, disposes or replaces it.
                assert (tls is incoming and not saved and not registered
                        and not drops and not releases), (
                    "status report must precede every cleanup step"
                )
                trace.append((block.name, "report-selecting-exception", "TLS"))
            elif called(ins, "py_current_exception") or called(ins, "py_exc_append_frame_carets"):
                # The error edge appends this frame to the selecting exception,
                # borrowed from TLS, before any cleanup step saves or replaces it.
                assert (tls is incoming and not saved and not registered
                        and not drops and not releases), (
                    "traceback frame must precede every cleanup step"
                )
                if called(ins, "py_current_exception"):
                    borrowed.add(ins.data[0])
                else:
                    assert args(ins)[0] in borrowed, "traceback frame must use the borrowed TLS exception"
                    trace.append((block.name, "append-traceback-frame", "TLS"))
            elif ins.kind == "store" and slot(ins.data[3]) in swap_slots:
                owner = slot(ins.data[3])
                assert saved.get(owner) is not incoming, "direct store destroys the selecting exception owner"
                assert ins.data[1] == "null"
                saved[owner] = None
            elif called(ins, "pcc_gc_frame_enter_lifo") and slot(args(ins)[1]) in swap_slots:
                owner = slot(args(ins)[1])
                assert addresses.symbol(args(ins)[0]).lstrip("@") in one_slot_maps, (
                    "exception registration needs a real one-slot owning frame map"
                )
                assert owner in initialized and owner not in registered
                assert saved.get(owner) is None
                registered.append(owner)
                trace.append((block.name, "register-empty-exception-slot", owner))
            elif called(ins, "py_tls_exc_swap_slot"):
                owner = slot(args(ins)[0])
                assert owner in registered, "exception swap must use its live registered slot"
                if tls is incoming:
                    assert saved.get(owner) is None, "capture requires an empty exception slot"
                    tls, saved[owner] = None, incoming
                    event = "capture-incoming-exception"
                else:
                    assert saved.get(owner) is incoming, "restore must use the slot owning the incoming exception"
                    assert tls is None, "clear disposal errors before restoring the incoming exception"
                    tls, saved[owner] = incoming, None
                    event = "restore-incoming-exception"
                trace.append((block.name, event, owner))
            elif called(ins, "py_clear_exception"):
                assert tls is not incoming, "cannot clear the selecting exception in TLS"
                tls = None
                trace.append((block.name, "clear-disposal-errors", "TLS"))
            elif called(ins, "pcc_gc_frame_leave_lifo") and slot(args(ins)[0]) in swap_slots:
                owner = slot(args(ins)[0])
                assert registered and registered[-1] == owner
                assert saved.get(owner) is None and tls is incoming, (
                    "exception owner must be restored before retirement"
                )
                registered.pop()
                trace.append((block.name, "retire-empty-exception-slot", owner))
            elif called(ins, "pcc_gc_foreign_lease_release") or called(ins, "pcc_gc_store_root"):
                owner = slot(args(ins)[0])
                holder = [name for name, value in saved.items() if value is incoming]
                assert len(holder) == 1 and holder[0] in registered and tls is not incoming, (
                    "every potentially reentrant lease release/drop needs the selecting exception saved"
                )
                if called(ins, "pcc_gc_foreign_lease_release"):
                    assert acquired.get(args(ins)[1]) == owner
                    releases.append(owner)
                    event = "release-operand-lease"
                else:
                    assert args(ins)[1] == "null"
                    assert owner not in swap_slots, "operand disposal must not drop the exception owner"
                    drops.append(owner)
                    event = "drop-operand-owner"
                # A disposer is allowed to replace TLS. The selecting owner
                # must remain elsewhere until the generated clear and restore.
                tls = "possible-disposal-exception"
                trace.append((block.name, event, owner))
            assert (tls is incoming) + sum(value is incoming for value in saved.values()) == 1
        term = block.terminator
        if drops == list(expected_roots) and not registered:
            assert tls is incoming and all(value is None for value in saved.values())
            assert releases == list(expected_leases)
            assert term.kind == "br" and term.data[0] == expected_target, (
                "complete cleanup must reach its independently identified enclosing error target"
            )
            return {"trace": trace, "target": term.data[0]}
        if term.kind == "br":
            block = by_name[term.data[0]]
        elif term.kind == "br_cond":
            condition = comparisons.get(term.data[0])
            assert condition is not None and condition.data[0] == "ne"
            assert condition.data[3] in pending_reads and condition.data[4] == "0"
            assert tls is incoming, "the incoming error must select the pending-exception edge"
            block = by_name[term.data[1]]
        else:
            raise AssertionError("cleanup terminated before restoring its exception and dropping operands")
    raise AssertionError("cleanup loops before transferring the selecting exception")


def _parse_callback_module(text):
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.backend.self_backend_verify import verify_parsed_module

    module = parse_self_backend_module(text)
    verify_parsed_module(module)
    return module


def _prepare_callback_slot_contract(module, mutate_cleanup=None):
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel

    function = next(fn for fn in module.functions
                    if fn.name == "user_slot_operand_handler__gen_resume")
    blocks = get_indexed_function_kernel(function).materialize_legacy_blocks(function)
    by_name = {block.name: block for block in blocks}
    rows = [(block, index, instruction) for block in blocks
            for index, instruction in enumerate(block.instructions)]
    addresses = RootSlotContract(blocks, module.globals_)
    slot = addresses.slot
    # The cell each loaded value came from; a root read lowered by the
    # fused-protocol pass loads through a select, so name its root slot.
    loads = {}
    for _, _, ins in rows:
        source = addresses.root_read(ins)
        if source is not None:
            loads[ins.data[0]] = source
        elif ins.kind == "load":
            loads[ins.data[0]] = ins.data[3]

    def called(ins, name):
        return (ins.kind == "call" and not ins.data[3]
                and RootSlotContract.called(ins, name))

    def args(ins):
        return [value for _, value in ins.data[4]]

    def clears(instructions):
        return [slot(args(ins)[0]) for ins in instructions
                if called(ins, "pcc_gc_store_root") and args(ins)[1] == "null"]

    def straight_path(start, *, success):
        # Follow the emitted status/error branches, never textual block order.
        seen, instructions = set(), []
        block = start
        while block.name not in seen:
            seen.add(block.name)
            instructions.extend(block.instructions)
            term = block.terminator
            if term.kind == "br":
                block = by_name[term.data[0]]
            elif term.kind == "br_cond":
                block = by_name[term.data[2 if success else 1]]
            else:
                break
        return instructions

    invocations = [(block, index, ins) for block, index, ins in rows
                   if called(ins, "py_obj_call_deferred")]
    assert len(invocations) == 1
    block, index, invoke = invocations[0]
    callable_slot, args_slot = [slot(loads[value]) for value in args(invoke)[:2]]
    published = block.instructions[index + 1]
    assert published.kind == "store" and published.data[1] == invoke.data[0]
    result_slot = slot(published.data[3])
    roots = (callable_slot, args_slot, result_slot)
    assert len(set(roots)) == 3, "different operands alias the same physical root cell"
    for root in roots:
        addresses.require_owning(root)

    # Fixed-arity resumable calls evaluate into independent owning cells,
    # then allocate and fill the tuple. Follow the actual tuple publication
    # and setter operands, not the former list-to-tuple spelling.
    tuples = [(owner, position, ins) for owner, position, ins in rows
              if called(ins, "py_tuple_new") and any(
                  following.kind == "store" and following.data[1] == ins.data[0]
                  and slot(following.data[3]) == args_slot
                  for following in owner.instructions[position + 1:position + 2])]
    assert len(tuples) == 1, "callback arguments need one published tuple"
    tuple_block, _, args_tuple = tuples[0]
    assert args(args_tuple) == ["2"]
    setters = [(owner, ins) for owner, _, ins in rows
               if called(ins, "py_tuple_set_item") and args(ins)[0] in loads
               and slot(loads[args(ins)[0]]) == args_slot]
    assert [args(ins)[1] for _, ins in setters] == ["0", "1"]
    item_slots = tuple(slot(loads[args(ins)[2]]) for _, ins in setters)
    assert len(set(roots + item_slots)) == 5, "callback inputs need distinct owning cells"
    for root in item_slots:
        addresses.require_owning(root)

    # Each constructor and the suspending leaf is evaluated exactly once.
    constructors = [ins for _, _, ins in rows if called(ins, "py_obj_call_slots")]
    assert [slot(args(ins)[3]) for ins in constructors] == [callable_slot, item_slots[0]]
    for constructor, class_name in zip(constructors, ("Combine", "Token")):
        captures = [ins for _, _, ins in rows if called(ins, "pcc_gc_root_copy")
                    and slot(args(ins)[0]) == slot(args(constructor)[0])]
        assert len(captures) == 1
        assert args(captures[0])[1] == "@.class.slot_operand." + class_name
    assert len([ins for _, _, ins in rows if called(ins, "user_slot_operand_leaf")]) == 1
    built = straight_path(tuple_block, success=True)
    assert invoke in built and all(ins in built for _, ins in setters)
    before_invoke = built[:built.index(invoke)]
    assert [root for root in clears(before_invoke) if root in roots + item_slots] == list(
        reversed(item_slots)
    ), "argument temporaries must retire once after tuple insertion, before invocation"
    assert all(before_invoke.index(ins) < next(
        index for index, following in enumerate(before_invoke)
        if called(following, "pcc_gc_store_root") and args(following)[1] == "null"
        and slot(args(following)[0]) in item_slots
    ) for _, ins in setters)

    # Prove every dispatch path restores the same physical cells, including
    # both the grouped take and its scalar fallback, before selecting a PC.
    pending = [("gen.dispatch", {}, frozenset())]
    restored_paths = []
    while pending:
        name, restored, seen = pending.pop()
        assert name not in seen, "operand restore must reach resume dispatch"
        seen = seen | {name}
        candidate = by_name[name]
        restored = dict(restored)
        group = None
        for position, ins in enumerate(candidate.instructions):
            if called(ins, "py_gen_frame_take") or called(ins, "py_gen_frame_get"):
                publication = candidate.instructions[position + 1]
                assert publication.kind == "store" and publication.data[1] == ins.data[0]
                root = slot(publication.data[3])
                assert root not in restored, "operand restored twice before dispatch"
                restored[root] = args(ins)[1]
            elif called(ins, "py_gen_frame_take_group"):
                assert group is None
                base, offset = slot(args(ins)[3])
                first, count = int(args(ins)[1]), int(args(ins)[2])
                assert count > 0
                group = (ins.data[0], {
                    (base, offset + index * addresses.POINTER_BYTES): str(first + index)
                    for index in range(count)
                })
                for root in group[1]:
                    addresses.require_owning(root)
        term = candidate.terminator
        if term.kind == "switch":
            assert group is None
            restored_paths.append(restored)
        elif term.kind == "br":
            assert group is None
            pending.append((term.data[0], restored, seen))
        else:
            assert term.kind == "br_cond" and group is not None
            checks = [ins for ins in candidate.instructions if ins.kind == "icmp"
                      and ins.data[1] == term.data[0]]
            assert len(checks) == 1 and checks[0].data[0] == "ne"
            assert checks[0].data[3:] == (group[0], "0")
            assert not set(restored) & set(group[1])
            pending.append((term.data[1], restored | group[1], seen))
            pending.append((term.data[2], restored, seen))
    assert restored_paths
    assert all(restored == restored_paths[0] for restored in restored_paths)
    restored = restored_paths[0]
    assert set(roots + item_slots) <= set(restored)
    saved_groups = []
    for candidate in blocks:
        saves = {}
        for ins in candidate.instructions:
            if called(ins, "py_gen_frame_set") and args(ins)[2] in loads:
                saves[slot(loads[args(ins)[2]])] = args(ins)[1]
            elif called(ins, "py_gen_frame_move"):
                # A suspension saves an owned local by handing its slot to
                # py_gen_frame_move (dc7f4b578): the frame cell then holds
                # the slot's reference, or a retained copy of it.
                saves[slot(args(ins)[2])] = args(ins)[1]
        if callable_slot in saves and item_slots[0] in saves and result_slot not in saves:
            saved_groups.append(saves)
    assert saved_groups, "no callable/first-argument owner save across argument suspension"
    assert any(all(saved[root] == restored[root] for root in (callable_slot, *item_slots, args_slot))
               for saved in saved_groups)

    # The one collector never moves an object, so the raw ABI operands take
    # no address lease; their registered roots protect them until the clears
    # after the result move checked below. The exact result is published
    # above before any release/error check can safepoint.
    success = straight_path(block, success=True)
    assert not [ins for _, _, ins in rows
                if called(ins, "pcc_gc_foreign_lease_acquire")
                or called(ins, "pcc_gc_foreign_lease_release")]
    moves = [ins for ins in success if called(ins, "pcc_gc_root_move")
             and slot(args(ins)[1]) == result_slot]
    assert len(moves) == 1
    moved = moves[0]
    null_checks = [ins for ins in success if ins.kind == "icmp" and ins.data[0] == "eq"
                   and ins.data[4] == "null" and ins.data[3] in loads
                   and slot(loads[ins.data[3]]) == result_slot]
    assert len(null_checks) == 1
    statuses = [ins for ins in success if ins.kind == "select"
                and ins.data[2] == null_checks[0].data[1]
                and ins.data[3:] == ("-1", "0")]
    assert len(statuses) == 1 and success.index(statuses[0]) < success.index(moved)
    for checked in (statuses[0].data[0], moved.data[0]):
        checks = [(owner, ins) for owner, _, ins in rows if ins.kind == "icmp"
                  and ins.data[0] == "slt" and ins.data[3:] == (checked, "0")]
        assert len(checks) == 1
        owner, check = checks[0]
        assert owner.terminator.kind == "br_cond" and owner.terminator.data[0] == check.data[1]
        error_path = straight_path(by_name[owner.terminator.data[1]], success=False)
        assert clears(error_path)[:3] == list(reversed(roots))
    child_slot = slot(args(moved)[0])
    assert child_slot not in roots
    after_move = success[success.index(moved) + 1:]
    assert clears(after_move)[:3] == list(reversed(roots))
    tag = next(ins for ins in after_move if called(ins, "py_obj_type_tag"))
    reload = next(ins for ins in after_move if called(ins, "pcc_gc_load_ptr")
                  and ins.data[0] == args(tag)[0])
    assert slot(args(reload)[1]) == child_slot
    assert after_move.index(reload) < after_move.index(tag)

    # Result-publication/lease failures unwind every owner in reverse order,
    # while the saved exception brackets disposal. Argument errors must unwind
    # the captured argument cells and tuple before the temporary callable.
    # Identify the handler from its TLS capture and dispatch operations, not
    # from whichever destination the cleanup happened to branch to. This
    # fixture has either one ValueError handler or the generator error exit.
    # The try's error entry captures TLS first, then pushes the handled
    # context and dispatches on the handler class; a matched handler body
    # pushes again but does not dispatch.
    handlers = [candidate for candidate in blocks
                if candidate.instructions
                and called(candidate.instructions[0], "py_current_exception")
                and any(called(ins, "py_handled_context_push") for ins in candidate.instructions)
                and any(called(ins, "py_exc_match_handler") for ins in candidate.instructions)]
    assert len(handlers) <= 1
    expected_target = handlers[0].name if handlers else "err.exit"
    if not handlers:
        assert any(called(ins, "py_gen_set_done") for ins in by_name[expected_target].instructions)
    one_slot_maps = {item.name.lstrip("@") for item in module.globals_
                     if item.is_constant and item.type.describe() == "i32"
                     and item.initializer == "1"}
    cleanup_start = block.terminator.data[1]
    partial = []
    for count in (1, 2):
        expected = tuple(reversed(item_slots[:count])) + (args_slot,)
        candidates = [candidate for candidate in blocks
                      if clears(candidate.instructions) == list(expected)]
        assert candidates, "missing partial argument cleanup"
        partial.extend((candidate.name, expected + (callable_slot,)) for candidate in candidates)
    if mutate_cleanup is not None:
        from dataclasses import replace
        from pcc.backend.self_backend_ir import ParsedBlock, ParsedInstr
        from pcc.backend.self_backend_verify import verify_parsed_function

        blocks = mutate_cleanup(blocks, cleanup_start, roots)
        # A malformed mutation cannot stand in for an ownership rejection.
        verified_blocks = [ParsedBlock(
            name=candidate.name, phis=candidate.phis,
            instructions=[ParsedInstr(ins.kind, ins.data) for ins in candidate.instructions],
            terminator=ParsedInstr(candidate.terminator.kind, candidate.terminator.data),
        ) for candidate in blocks]
        verify_parsed_function(replace(
            function, blocks=verified_blocks, indexed_kernel=None, indexed_seed=None,
        ))
    reporters = _status_reporters(module)
    def check_cleanup_paths():
        traces = [_assert_callback_exception_owner_path(
            # No address lease under the one collector: the cleanup only
            # drops owners.
            blocks, cleanup_start, tuple(reversed(roots)), (), expected_target, one_slot_maps,
            reporters,
        )]
        for start, expected in partial:
            traces.append(_assert_callback_exception_owner_path(
                blocks, start, expected, (), expected_target, one_slot_maps,
                reporters,
            ))
        # ABI normalization identifies the protocol, but cannot establish
        # that each physical registration retires through the same family.
        # Check every CFG exit after preserving the specific TLS diagnostics.
        RootSlotContract(blocks, module.globals_).assert_frame_exits(exact_abi=True)
        return traces

    return check_cleanup_paths


def _assert_callback_slot_contract(text):
    return _prepare_callback_slot_contract(_parse_callback_module(text))()


def test_vthread_callback_roots_callable_during_dynamic_argument_build(tmp_path) -> None:
    from tests.python.test_slot_call_operand_roots import _emit

    for failing_argument in (False, True):
        text = _emit(_callback_lifetime_program(failing_argument))
        (tmp_path / ("callback_error.ll" if failing_argument else "callback_success.ll")).write_text(text)
        traces = _assert_callback_slot_contract(text)
        import json
        (tmp_path / ("callback_error.owners.json" if failing_argument else "callback_success.owners.json")).write_text(
            json.dumps(traces, indent=2) + "\n",
        )


@pytest.mark.parametrize("mutation, diagnostic", (
    ("restore-before-drop", "every potentially reentrant"),
    ("drop-after-restore", "every potentially reentrant"),
    ("wrong-restore-slot", "live registered slot"),
    ("missing-disposal-clear", "clear disposal errors"),
    ("retire-before-restore", None),
    ("bypass-disposal-block", "before disposing every operand"),
    ("wrong-error-target", "independently identified"),
    ("cleanup-self-loop", "independently identified"),
    ("overwrite-saved-owner", "direct store destroys"),
    ("null-frame-map", "real one-slot owning frame map"),
))
def test_callback_exception_owner_contract_rejects_wrong_cleanup(mutation, diagnostic):
    from types import SimpleNamespace
    from tests.python.test_slot_call_operand_roots import _emit

    applied = []

    def replace_instruction(instruction, data):
        if instruction.kind == "call":
            assert len(data) == len(instruction.data)
            assert data[:4] == instruction.data[:4]
            assert data[5:] == instruction.data[5:], "call mutation must preserve ABI metadata"
            assert len(data[4]) == len(instruction.data[4])
        return SimpleNamespace(kind=instruction.kind, data=data)

    def mutate(blocks, start, roots):
        copied = [SimpleNamespace(name=block.name, phis=block.phis,
                                  instructions=list(block.instructions), terminator=block.terminator)
                  for block in blocks]
        by_name = {block.name: block for block in copied}
        slot = RootSlotContract(copied).slot

        def called(ins, name):
            return (ins.kind == "call" and not ins.data[3]
                    and RootSlotContract.called(ins, name))

        path, current = [], by_name[start]
        while current.name not in {block.name for block in path}:
            path.append(current)
            if any(called(ins, "pcc_gc_store_root") and slot(ins.data[4][0][1]) in roots
                   for ins in current.instructions):
                break
            term = current.terminator
            current = by_name[term.data[0] if term.kind == "br" else term.data[1]]
        disposal = path[-1]
        instructions = disposal.instructions
        swaps = [i for i, ins in enumerate(instructions) if called(ins, "py_tls_exc_swap_slot")]
        drops = [i for i, ins in enumerate(instructions) if called(ins, "pcc_gc_store_root")
                 and slot(ins.data[4][0][1]) in roots]
        assert len(swaps) == 2 and len(drops) == 3
        if mutation == "restore-before-drop":
            restored = instructions.pop(swaps[1])
            # Reuse the already-defined capture address, keeping valid SSA
            # inputs while moving only the erroneous restoration operation.
            restored = replace_instruction(restored, data=restored.data[:4] + (instructions[swaps[0]].data[4],) + restored.data[5:])
            instructions.insert(drops[0], restored)
        elif mutation == "drop-after-restore":
            dropped = instructions.pop(drops[0])
            restore = next(i for i in range(swaps[0] + 1, len(instructions))
                           if called(instructions[i], "py_tls_exc_swap_slot"))
            instructions.insert(restore + 1, dropped)
        elif mutation == "wrong-restore-slot":
            restored = instructions[swaps[1]]
            # Another cleanup's exception slot: an entry alloca, so valid SSA,
            # but not the slot this cleanup registered.
            wrong = next(ins.data[4] for other in copied if other is not disposal
                         for ins in other.instructions
                         if called(ins, "py_tls_exc_swap_slot")
                         and slot(ins.data[4][0][1]) != slot(restored.data[4][0][1]))
            instructions[swaps[1]] = replace_instruction(restored, data=restored.data[:4] + (wrong,) + restored.data[5:])
        elif mutation == "missing-disposal-clear":
            clear = next(i for i, ins in enumerate(instructions) if called(ins, "py_clear_exception"))
            instructions.pop(clear)
        elif mutation == "null-frame-map":
            enter = next(i for i, ins in enumerate(instructions) if called(ins, "pcc_gc_frame_enter_lifo"))
            instruction = instructions[enter]
            bad_args = ((instruction.data[4][0][0], "null"),) + instruction.data[4][1:]
            instructions[enter] = replace_instruction(instruction, instruction.data[:4] + (bad_args,) + instruction.data[5:])
        elif mutation == "overwrite-saved-owner":
            capture_address = instructions[swaps[0]].data[4][0][1]
            template = next(ins for ins in by_name["entry"].instructions
                            if ins.kind == "store" and ins.data[1] == "null")
            data = template.data[:3] + (capture_address,) + template.data[4:]
            instructions.insert(swaps[0] + 1, replace_instruction(template, data))
        elif mutation in ("wrong-error-target", "cleanup-self-loop"):
            destination = "gen.dispatch" if mutation == "wrong-error-target" else disposal.name
            disposal.terminator = replace_instruction(disposal.terminator, data=(destination,))
        elif mutation == "retire-before-restore":
            leave = next(i for i, ins in enumerate(instructions) if called(ins, "pcc_gc_frame_leave_lifo"))
            retired = instructions.pop(leave)
            instructions.insert(swaps[1], retired)
        else:
            predecessor = path[-2]
            assert predecessor.terminator.kind == "br" and disposal.terminator.kind == "br"
            predecessor.terminator = replace_instruction(predecessor.terminator, data=disposal.terminator.data)
        applied.append(mutation)
        return copied

    text = _emit(_callback_lifetime_program())
    _assert_callback_slot_contract(text)
    # Mutation construction, metadata checks and SSA verification must succeed
    # outside raises. Only the intended ownership violation may satisfy it.
    check_mutated_cleanup = _prepare_callback_slot_contract(
        _parse_callback_module(text), mutate_cleanup=mutate,
    )
    with pytest.raises(AssertionError, match=diagnostic or "exception owner must be restored before retirement"):
        check_mutated_cleanup()
    assert applied == [mutation], "the negative case must reach the ownership validator"


@pytest.mark.parametrize("operation, family", (
    ("enter", "locality"),
    ("leave", "locality"),
    ("enter", "mapping"),
    ("leave", "mapping"),
))
def test_callback_exception_owner_contract_rejects_mismatched_frame_abi(operation, family):
    import re
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel
    from tests.python.test_slot_call_operand_roots import _emit

    text = _emit(_callback_lifetime_program())
    module = _parse_callback_module(text)
    _prepare_callback_slot_contract(module)()
    function = next(fn for fn in module.functions
                    if fn.name == "user_slot_operand_handler__gen_resume")
    blocks = get_indexed_function_kernel(function).materialize_legacy_blocks(function)
    roots = RootSlotContract(blocks, module.globals_)
    swap_slots = {roots.slot(roots.args(ins)[0]) for _, _, ins in roots.rows
                  if roots.called(ins, "py_tls_exc_swap_slot") and not ins.data[3]}
    candidates = [(block, position, ins) for block, position, ins in roots.rows
                  if roots.called(ins, "pcc_gc_frame_" + operation + "_lifo")
                  and not ins.data[3]
                  and roots.slot(roots.args(ins)[1 if operation == "enter" else 0]) in swap_slots]
    assert candidates, "negative control needs a real exception-owner registration"
    block, position, original = candidates[0]
    protocol, local, mapped = roots.frame_abi(original)
    changed_local = not local if family == "locality" else local
    changed_mapped = not mapped if family == "mapping" else mapped
    callee = protocol + ("_local" if changed_local else "") + ("_mapped" if changed_mapped else "")
    signature = "ptr, ptr" if operation == "enter" else "ptr"
    assert re.search(r"^declare(?: external)? void @" + re.escape(callee)
                     + r"\(" + signature + r"\)$", text, re.M), (
        "negative control must use an already declared frame ABI"
    )
    # Locate the exact instruction inside its real function and block. Only
    # its callee token changes; preserve the full emitted call and SSA text.
    function_match = re.search(
        r"^define[^\n]*@" + re.escape(function.name)
        + r"\([^\n]*\) \{\n(?P<body>.*?)^}", text, re.M | re.S,
    )
    assert function_match is not None
    block_match = re.search(
        r"^" + re.escape(block.name) + r":\n(?P<body>.*?)(?=^[^\s;][^\n]*:\n|\Z)",
        function_match["body"], re.M | re.S,
    )
    assert block_match is not None
    values = roots.args(original)
    assert all(value.startswith("@") or re.fullmatch(r"[A-Za-z_.$][A-Za-z0-9_.$]*", value)
               for value in values)
    arguments = ", ".join("ptr " + (value if value.startswith("@") else "%" + value)
                          for value in values)
    instruction = "  call void (" + signature + ") @" + original.data[2] + "(" + arguments + ")\n"
    assert block_match["body"].count(instruction) == 1
    start = (function_match.start("body") + block_match.start("body")
             + block_match["body"].index(instruction))
    changed_instruction = instruction.replace("@" + original.data[2] + "(", "@" + callee + "(", 1)
    mutated = text[:start] + changed_instruction + text[start + len(instruction):]
    assert mutated != text
    # Normal reparsing avoids reusing destructive verifier/kernel projections.
    # Mutation, metadata, SSA and setup failures cannot satisfy raises.
    mutated_module = _parse_callback_module(mutated)
    mutated_function = next(fn for fn in mutated_module.functions if fn.name == function.name)
    mutated_blocks = get_indexed_function_kernel(mutated_function).materialize_legacy_blocks(mutated_function)
    changed = next(item for item in mutated_blocks if item.name == block.name).instructions[position]
    assert changed.kind == original.kind and changed.data[2] == callee
    assert changed.data[:2] == original.data[:2] and changed.data[3:] == original.data[3:], (
        "callee-only mutation must preserve every argument and ABI metadata field"
    )
    assert roots.frame_abi(changed) == (protocol, changed_local, changed_mapped)
    check_mutated_cleanup = _prepare_callback_slot_contract(mutated_module)
    with pytest.raises(AssertionError, match="frame leave ABI does not match registration"):
        check_mutated_cleanup()


def test_callback_exception_owner_contract_rejects_unmodeled_status_reporter():
    from tests.python.test_slot_call_operand_roots import _emit

    text = _emit(_callback_lifetime_program())
    header = next(line for line in text.splitlines(keepends=True)
                  if line.startswith("define internal void @pcc_slot_call_status_report"))
    body_start = text.index(header) + len(header)
    entry = text.index("entry:\n", body_start) + len("entry:\n")
    # Clearing TLS would discard a pending selecting exception.
    mutated = text[:entry] + "  call void () @py_clear_exception()\n" + text[entry:]
    _assert_callback_slot_contract(text)
    parsed_mutation = _parse_callback_module(mutated)
    with pytest.raises(AssertionError, match="unmodeled slot-status reporter body"):
        _prepare_callback_slot_contract(parsed_mutation)()


@pytest.mark.parametrize("mutation, diagnostic", (
    ("wrong-release-object", "release its NEW exception owner"),
    ("missing-release", "release its NEW owner once"),
    ("release-before-raise", "release its NEW owner once"),
    ("double-release", "release its NEW owner once"),
    ("overwrite-pending-exception", "leave a pending exception unchanged"),
    ("wrong-frame-owner", "frame must use the borrowed TLS exception"),
    ("wrong-frame-carets", "frame must use the borrowed TLS exception and source arguments"),
    ("wrong-pending-carets", "pending frame must use the borrowed TLS exception and source arguments"),
))
def test_callback_status_reporter_rejects_wrong_owner_protocol(mutation, diagnostic):
    import re
    from tests.python.test_slot_call_operand_roots import _emit

    text = _emit(_callback_lifetime_program())
    _assert_callback_slot_contract(text)
    bodies = list(re.finditer(
        r"^define internal void @pcc_slot_call_status_report[^\n]*\{\n.*?^}",
        text, re.M | re.S,
    ))
    assert len(bodies) == 1
    match = bodies[0]
    lines = match[0].splitlines(keepends=True)
    release = next(index for index, line in enumerate(lines) if "@pcc_gc_release(" in line)
    raised = next(index for index, line in enumerate(lines) if "@py_raise(" in line)
    owner = re.search(r"@pcc_gc_release\(ptr ([^)]+)\)", lines[release])[1]
    if mutation == "wrong-release-object":
        message = re.search(r"\(ptr ([^,]+),", lines[0])[1]
        lines[release] = lines[release].replace("ptr " + owner, "ptr " + message)
    elif mutation == "missing-release":
        lines.pop(release)
    elif mutation == "release-before-raise":
        lines.insert(raised, lines.pop(release))
    elif mutation == "double-release":
        lines.insert(release, lines[release])
    elif mutation == "overwrite-pending-exception":
        branch = next(index for index, line in enumerate(lines) if "br i1" in line)
        assert "label %raised, label %report" in lines[branch]
        lines[branch] = lines[branch].replace("label %raised, label %report",
                                            "label %report, label %report")
    elif mutation in ("wrong-frame-carets", "wrong-pending-carets"):
        frames = [index for index, line in enumerate(lines) if "@py_exc_append_frame_carets(" in line]
        assert len(frames) == 2
        frame = frames[1] if mutation == "wrong-pending-carets" else frames[0]
        lines[frame] = re.sub(r", i64 %[^)]+\)", ", i64 0)", lines[frame])
    else:
        frame = next(index for index, line in enumerate(lines) if "@py_exc_append_frame_carets(" in line)
        lines[frame] = re.sub(r"(@py_exc_append_frame_carets\(ptr )[^,]+",
                             lambda found: found[1] + owner, lines[frame])
    mutated = text[:match.start()] + "".join(lines) + text[match.end():]
    assert mutated != text, "reporter negative control must change the real IR"
    # Invalid IR must fail outside raises; only the reporter ownership oracle
    # is allowed to satisfy the expected diagnostic.
    parsed_mutation = _parse_callback_module(mutated)
    with pytest.raises(AssertionError, match=diagnostic):
        _prepare_callback_slot_contract(parsed_mutation)()


def test_callback_exception_owner_contract_rejects_zero_frame_map():
    from tests.python.test_slot_call_operand_roots import _emit

    text = _emit(_callback_lifetime_program())
    declaration = "@.pcc.gc.frame.map.1 = internal constant i32 1"
    assert declaration in text
    mutated = text.replace(declaration, "@.pcc.gc.frame.map.1 = internal constant i32 0")
    _assert_callback_slot_contract(text)
    parsed_mutation = _parse_callback_module(mutated)
    with pytest.raises(AssertionError, match="real one-slot owning frame map"):
        _prepare_callback_slot_contract(parsed_mutation)()


@pytest.mark.integration
@pytest.mark.parametrize("failing_argument", [False, True], ids=["success", "argument-error"])
def test_vthread_temporary_callback_lifetime_native(
    tmp_path, pcc_runtime_archive, failing_argument,
):
    import ast
    import os
    import subprocess

    from pcc.diagnostics.gc_log import parse_log_lines
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "callback_lifetime.py"
    executable = tmp_path / "callback_lifetime"
    source.write_text(_callback_lifetime_program(failing_argument), encoding="utf-8")
    compile_python(
        str(source), str(executable), backend="self",
        ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive),
    )
    for backend in (0,):
        log = tmp_path / ("gc" + str(backend) + ".jsonl")
        ran = subprocess.run(
            [str(executable)], capture_output=True, text=True, timeout=20,
            env=dict(os.environ, PATH="/nonexistent", PCC_GC_BACKEND=str(backend),
                     PCC_LOG="gc", PCC_LOG_FORMAT="json", PCC_LOG_FILE=str(log)),
        )
        assert ran.returncode == 0, (backend, ran.stdout, ran.stderr)
        output = ran.stdout.splitlines()
        assert len(output) == 3 and output[:2] == [str(backend), "17" if failing_argument else "42"]
        assert sorted(ast.literal_eval(output[2])) == ["callback-drop", "drop"]
        assert ran.stderr == ""
        assert log.is_file()
        observed = {event.fields["value1"] for event in parse_log_lines(log.read_text().splitlines())
                    if event.fields.get("category") == "gc"
                    and event.event in ("collect_start", "collect_stop", "collect_end")}
        assert observed == {backend}


def test_vthread_callback_args_tuple_is_traced_across_each_later_operand() -> None:
    source = _source()
    builder = _between(
        source,
        "    def _emit_virtual_thread_rooted_args_tuple(",
        "    def _emit_virtual_thread_current_fd_wait(",
    )
    allocation = builder.index('self.runtime[runtime_new]')
    root = builder.index("self._enter_virtual_thread_operand_root(", allocation)
    operand = builder.index("self._emit_expr_with_cpy_operand_cleanup(", root)
    reload = builder.index(
        "self._load_virtual_thread_operand_root(", operand
    )
    store = builder.index('self.runtime["py_tuple_set_item"]', reload)
    checked = builder.index(
        "self._emit_virtual_thread_container_call_check(", store
    )
    assert allocation < root < operand < reload < store < checked
    assert "rooted_pcc_lifetimes=(container_root,)" in builder
    assert '"vthread.call.args.value"' in builder
    assert "rooted_value = self._load_virtual_thread_operand_root(value_root)" in (
        builder
    )
    assert "(container_root, value_root)" in builder
    assert "self._release_rooted_pcc_lifetimes((value_root,))" in builder
    assert 'self.runtime["pcc_gc_pin"]' not in builder
    assert 'operation = "py_list_extend_items" if is_splat else "py_list_append"' in (
        builder
    )
    assert 'self.runtime["py_tuple_from_list"]' in builder
    assert "(container_root, tuple_root)" in builder


def test_vthread_args_container_errors_unwind_before_callable_root() -> None:
    source = _source()
    check = _between(
        source,
        "    def _emit_virtual_thread_container_call_check(",
        "    def _emit_virtual_thread_rooted_args_tuple(",
    )
    wrapper = _between(
        source,
        "    def _emit_virtual_thread_dynamic_args_with_roots(",
        "    def _emit_virtual_thread_container_call_check(",
    )

    assert "rooted_pcc_lifetimes=container_roots" not in check
    assert "container_roots," in check
    assert "pinned_values" not in check
    assert "self._try_err_block = cleanup" in check
    assert "roots," in wrapper
    assert "self._try_err_block = pcc_cleanup" in wrapper


def test_rooted_operand_cleanup_reloads_and_unwinds_both_error_kinds() -> None:
    cleanup_source = (
        REPO / "pcc" / "frontends" / "python" / "codegen" / "cpy_call_lowering.py"
    ).read_text(encoding="utf-8")
    release = _between(
        cleanup_source,
        "    def _release_rooted_pcc_lifetimes(",
        "    def _emit_expr_with_cpy_operand_cleanup(",
    )
    evaluate = _between(
        cleanup_source,
        "    def _emit_expr_with_cpy_operand_cleanup(",
        "    def _release_cpy_callable_if_owned(",
    )

    assert "for root_slot, release_owned in reversed(roots):" in release
    loaded = release.index('self.runtime["pcc_gc_load_ptr"]')
    left = release.index("self._leave_container_temp_root(root_slot)", loaded)
    balanced = release.index("self._gc_release(rooted_value, known_object=True)", left)
    assert loaded < left < balanced
    # Separate pcc and CPython unwind blocks each receive the same live roots.
    assert evaluate.count("rooted_pcc_lifetimes,") >= 2
    assert "self._try_err_block = pcc_cleanup" in evaluate
    assert "self._cpy_operand_cleanup_block = cpy_cleanup" in evaluate


def test_vthread_root_helpers_are_in_the_pcc1_host_method_closure() -> None:
    host_contract = (
        REPO / "pcc" / "frontends" / "python" / "codegen" / "host_contract.py"
    ).read_text(encoding="utf-8")
    static_methods = (
        REPO
        / "pcc" / "frontends" / "python"
        / "codegen"
        / "_l1_codegen_static_methods.py"
    ).read_text(encoding="utf-8")
    helpers = (
        "_emit_virtual_thread_continuation_slot",
        "_emit_virtual_thread_generator_slot",
        "_emit_virtual_thread_spawn_allocation_check",
        "_emit_virtual_thread_owned_spawn",
        "_emit_virtual_thread_container_call_check",
        "_emit_virtual_thread_dynamic_args_with_roots",
        "_emit_virtual_thread_rooted_args_tuple",
        "_enter_virtual_thread_operand_root",
        "_load_virtual_thread_operand_root",
        "_release_rooted_pcc_lifetimes",
    )
    for helper in helpers:
        assert f'"{helper}"' in host_contract
        # The generated table stores compact ``_append_method(out, '<name>',
        # ...)`` entries; the tuple-of-dicts ``'name': ...`` schema is built
        # eagerly at import, not written to the file.
        assert f"_append_method(out, '{helper}'," in static_methods


def test_dynamic_vthread_result_producers_override_ambiguous_any_ownership() -> None:
    helper = _between(
        _source(),
        "    def _release_virtual_thread_argument(",
        "    def _emit_virtual_thread_current_fd_wait(",
    )
    for producer in ("spawn", "call", "join", "current", "result", "exception"):
        assert f'"pcc.virtual_thread.{producer}"' in helper
    assert "self._gc_release(obj)" in helper
    assert "self._gc_release_if_owned(obj, source_expr)" in helper


def test_vthread_runtime_error_helper_releases_local_exception_owner() -> None:
    helper = _between(
        _source(),
        "    def _emit_virtual_thread_rc_check(",
        "    def _emit_virtual_thread_current_fd_wait(",
    )
    raised = helper.index('self.runtime["py_raise"]')
    released = helper.index("self._gc_release(exc)", raised)
    assert raised < released


def test_vthread_owned_result_classifier_is_exact_and_raw_scaffold_equal() -> None:
    ownership = (
        REPO / "pcc" / "frontends" / "python" / "codegen" / "ownership_lowering.py"
    ).read_text(encoding="utf-8")
    object_classifier = _between(
        ownership,
        "    def _expr_returns_owned_object(",
        "    def _return_type_is_owned_object(",
    )
    raw_classifier = _between(
        ownership,
        "    def _raw_scaffold_object_rhs_is_owned(",
        "    def _valueclass_payload_expr_fields_are_owned(",
    )
    owned = ("spawn", "call", "join", "current", "result", "exception")
    scalar_or_none = ("cancel", "outcome", "state", "sleep", "block_on_fd")

    for classifier in (object_classifier, raw_classifier):
        assert "self._native_builtin_value_kind_for_expr(expr.func)" in classifier
        for operation in owned:
            assert f'"pcc.virtual_thread.{operation}"' in classifier
        for operation in scalar_or_none:
            assert f'"pcc.virtual_thread.{operation}"' not in classifier

    # C-ABI-exporting runtime modules normally opt out of automatic ownership,
    # but exact native vthread producers remain owned there as well.
    assert raw_classifier.index("native_call =") < raw_classifier.index(
        "if self._module_has_c_abi_export:"
    )


def _compile_dynamic_call_owned_ir(tmp_path, import_source: str, call_name: str) -> str:
    from pcc.frontends.python.pipeline import compile_python

    source_path = tmp_path / (call_name.replace(".", "_") + "_owned.py")
    output_path = source_path.with_suffix(".ll")
    source_path.write_text(
        textwrap.dedent(
            f"""
            from pcc.extern import c_int64, extern
            {import_source}

            monotonic_us = extern("pcc_runtime_monotonic_us", (), c_int64)

            def callback(value: int) -> str:
                return str(value)

            def dispatch(callback, value: int):
                response = {call_name}(callback, value)
                response = {call_name}(callback, value + 1)
                return response
            """
        ).lstrip(),
        encoding="utf-8",
    )
    compile_python(
        str(source_path),
        str(output_path),
        emit_llvm_only=True,
        ir_scaffold_mode="on",
    )
    return output_path.read_text(encoding="utf-8")


def test_vthread_call_module_alias_result_gets_owned_local_management(tmp_path) -> None:
    ir_text = _compile_dynamic_call_owned_ir(
        tmp_path,
        "import pcc.virtual_thread as vt",
        "vt.call",
    )
    assert "response.owned.resolve" in ir_text


def test_vthread_call_import_from_alias_result_gets_owned_local_management(
    tmp_path,
) -> None:
    ir_text = _compile_dynamic_call_owned_ir(
        tmp_path,
        "from pcc.virtual_thread import call as invoke",
        "invoke",
    )
    assert "response.owned.resolve" in ir_text
