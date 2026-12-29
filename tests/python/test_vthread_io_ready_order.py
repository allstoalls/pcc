"""New readiness and old ready owners must both progress under I/O churn."""

import ast
import os
from pathlib import Path
import subprocess

import pytest

from tests.python.test_virtual_thread_ready_entry_pool import _compile
from tests.python.test_vthread_ready_claims import Cell, Model, SOURCE

NATIVE_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/native"


def io_model():
    model = Model()
    slots = {
        "pcc_vthread_io_ready_head_py": model.io_head,
        "pcc_vthread_io_ready_tail_py": model.io_tail,
        "pcc_vthread_io_ready_priority_py": Cell(),
        "pcc_vthread_io_ready_pending_py": Cell({0: 0}),
        "pcc_vthread_io_ready_turn_py": Cell({0: 0}),
        "pcc_vthread_ready_count_py": model.count,
    }
    model.namespace.update({
        "global_addr": slots.__getitem__,
        "global_load_ptr": lambda name: model.load(slots[name], 0),
        "global_store_ptr": lambda name, value: model.store(slots[name], 0, value),
        "store_i32": model.store,
        "_counter_set": lambda slot, value: model.store(slot, 0, value),
    })
    selected = []
    for node in ast.parse(SOURCE.read_text()).body:
        if isinstance(node, ast.FunctionDef) and node.name in {
            "_io_ready_push", "_dequeue_io_ready",
        }:
            selected.append(node)
        elif (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id in {
                    "READY_NODE_SIZE", "READY_NODE_PREVIOUS_OFFSET",
                    "READY_NODE_DEADLINE_OFFSET", "READY_NODE_NO_DEADLINE",
                }):
            selected.append(node)
    exec(compile(ast.Module(selected, type_ignores=[]), str(SOURCE), "exec"), model.namespace)
    return model, slots


def admit(model, deadline=None):
    thread = model.thread(state=3)
    node = model.node(thread)
    node.fields[model.namespace["READY_NODE_DEADLINE_OFFSET"]] = (
        model.namespace["READY_NODE_NO_DEADLINE"] if deadline is None else deadline
    )
    model.namespace["_ready_commit"](thread, node, 1)
    return thread


def take(model):
    thread = model.namespace["_dequeue_io_ready"]()
    if thread is not None:
        assert thread.references == 1
        model.retain(thread, -1)
    return thread


@pytest.mark.parametrize("count", [64, 256, 1024])
def test_new_readiness_and_oldest_owner_progress_without_draining_cohort(count):
    model, slots = io_model()
    old = [admit(model) for _ in range(count)]
    fresh = admit(model)
    first = [take(model), take(model)]
    assert fresh in first and old[0] in first
    all_threads = first + [take(model) for _ in range(count - 1)]
    assert len(set(all_threads)) == count + 1
    assert set(all_threads) == set(old + [fresh])
    assert take(model) is None
    assert model.count.fields[0] == 0
    assert slots["pcc_vthread_io_ready_pending_py"].fields[0] == 0
    assert len(model.released) == count + 1


def test_continuous_new_arrivals_do_not_starve_old_readiness():
    model, _slots = io_model()
    old = [admit(model) for _ in range(64)]
    serviced = []
    for _ in range(2 * len(old)):
        admit(model)
        serviced.append(take(model))
    assert set(old).issubset(serviced)
    assert len(set(serviced)) == len(serviced)


@pytest.mark.parametrize("count", [64, 256, 1024])
def test_short_deadline_owner_is_not_buried_inside_a_mixed_ready_batch(count):
    model, slots = io_model()
    old = [admit(model) for _ in range(count)]
    urgent = admit(model, 1000)
    later = [admit(model, 30000) for _ in range(count)]
    first = [take(model), take(model)]
    assert urgent in first and old[0] in first
    serviced = first + [take(model) for _ in range(2 * count - 1)]
    assert len(set(serviced)) == 2 * count + 1
    assert set(serviced) == set(old + [urgent] + later)
    assert take(model) is None
    assert slots["pcc_vthread_io_ready_priority_py"].fields[0] is None
    assert model.count.fields[0] == 0


def test_expired_priority_claim_does_not_retain_a_stale_node():
    model, slots = io_model()
    live = admit(model, 30000)
    cancelled = admit(model, 1000)
    cancelled.fields[32] = 4
    assert take(model) is live
    assert take(model) is None
    assert slots["pcc_vthread_io_ready_priority_py"].fields[0] is None
    assert model.count.fields[0] == 0


def test_stale_claims_at_both_ends_leave_one_live_owner():
    model, _slots = io_model()
    first, live, last = [admit(model) for _ in range(3)]
    first.fields[32] = last.fields[32] = 4
    assert take(model) is live
    assert take(model) is None
    assert model.io_head.fields[0] is None and model.io_tail.fields[0] is None
    assert model.count.fields[0] == 0 and len(model.released) == 3


@pytest.mark.integration
@pytest.mark.parametrize("mixed", [False, True], ids=["single-arrival", "mixed-batch"])
def test_native_late_io_readiness_overtakes_an_already_ready_cohort(
    tmp_path, threaded_pcc_runtime_archive, mixed,
):
    """External C ABI reference of the owned scheduler, including all GCs."""
    source = (NATIVE_FIXTURES / "vthread_io_ready_order.c").read_text()
    binary = _compile(tmp_path, source, threaded_pcc_runtime_archive,
                      extra_include_dirs=(NATIVE_FIXTURES,))
    for count in (64, 256, 1024):
        result = subprocess.run(
            [str(binary), str(count), str(int(mixed))],
            env=dict(os.environ),
            capture_output=True, text=True, timeout=15,
        )
        assert result.returncode == 0 and not result.stderr, (
            count, result.returncode, result.stdout, result.stderr,
        )


@pytest.mark.integration
def test_native_new_fd_wait_interrupts_a_preselected_compute_batch(
    tmp_path, threaded_pcc_runtime_archive,
):
    source = (NATIVE_FIXTURES / "vthread_new_fd_wait.c").read_text()
    binary = _compile(tmp_path, source, threaded_pcc_runtime_archive,
                      extra_include_dirs=(NATIVE_FIXTURES,))
    result = subprocess.run(
        [str(binary)],
        env=dict(os.environ),
        capture_output=True, text=True, timeout=15,
    )
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "IO_OBSERVED_AFTER_CPU_STEPS=1\n", "",
    )

    # With the same wait already registered, the first task signals the pipe
    # without changing the epoch. The clock tick may shorten this batch.
    existing = subprocess.run(
        [str(binary), "existing"],
        env=dict(os.environ),
        capture_output=True, text=True, timeout=15,
    )
    assert existing.returncode == 0 and not existing.stderr, existing
    assert existing.stdout.startswith("IO_OBSERVED_AFTER_CPU_STEPS=")
    assert 1 <= int(existing.stdout.split("=")[1]) <= 8


@pytest.mark.parametrize("fixture", ["vthread_io_ready_order.c", "vthread_new_fd_wait.c"])
@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"])
def test_io_ready_fixture_uses_target_descriptor_abi(tmp_path, fixture, target):
    """Cross-emit the actual witness; do not let Windows regress to CRT fds."""
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from tests.owned_runtime_c_fixture import object_symbols
    from tests.python.vthread_pool_root_probe import CACHED_POOL_ROOT_PROBE

    root = NATIVE_FIXTURES.parents[2]
    path = NATIVE_FIXTURES / fixture
    units = CEvaluator(target_triple=target, backend="self").compile_translation_units(
        [TranslationUnit(path.name, str(path), CACHED_POOL_ROOT_PROBE + path.read_text())],
        use_compile_cache=False, use_system_cpp=False,
        include_dirs=[str(root / "pcc/runtime/include"), str(root / "pcc/runtime/src"),
                      str(NATIVE_FIXTURES), str(root / "utils/fake_libc_include")],
    )
    obj = tmp_path / "witness.o"
    obj.write_bytes(emit_owned_object(units[0][1], target))
    symbols = set(object_symbols(obj, undefined=True).stdout.splitlines())
    assert "py_virtual_thread_block_on_fd" in symbols
    if "windows" in target:
        assert {"pcc_win_open_pipe", "pcc_platform_write", "pcc_platform_close"} <= symbols
        assert not {"pipe", "write", "close", "poll", "_pipe", "_close", "_write"} & symbols
        if fixture == "vthread_new_fd_wait.c":
            assert "pcc_platform_sleep_ns" in symbols
    else:
        assert {"pipe", "write", "close"} <= symbols
        assert "pcc_win_open_pipe" not in symbols
        if fixture == "vthread_new_fd_wait.c":
            assert "poll" in symbols
