"""Production vthread IO uses kqueue/epoll with an interruptible wait owner."""

from __future__ import annotations

from contextlib import ExitStack
import socket

import pytest

from tests.python.gc_production_contract.native_abi_probe import RUNTIME_DIR, run_native_abi_probe
from tests.python.vthread_pool_root_probe import CACHED_POOL_ROOT_PROBE

pytestmark = pytest.mark.xdist_group(name="vthread_io_waitset_runtime")


_SOURCE = CACHED_POOL_ROOT_PROBE + r"""
#define _POSIX_C_SOURCE 200809L
#include "py_runtime.h"
#include "py_internal.h"
#include "py_io_waitset.h"

#include <poll.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>

extern int64_t pcc_platform_socket_shutdown(int64_t fd, int64_t how);

static int64_t caller_roots;

static int64_t active_scheduler_roots(void) {
    /* Empty cached slots remain registered. Validate every cached slot,
       then count only roots that can retain a task. */
    int64_t cached = cached_pool_roots();
    if (cached < 0) return -1;
    return pcc_gc_scheduler_root_count() - cached - caller_roots;
}

static PyObject *new_vthread(void) {
    return py_virtual_thread_new(py_None);
}

static int finish_one_ready(void) {
    PyObject *ready = py_virtual_thread_poll_ready();
    if (ready == NULL) return 0;
    if (((PyVirtualThreadObject *)ready)->io_entry != NULL) return 0;
    if (py_virtual_thread_complete(ready, py_None) != 0) return 0;
    pcc_gc_release(ready);
    return 1;
}

static int check_pipe_ready(void) {
    int fds[2];
    if (pipe(fds) != 0) return 0;
    PyObject *vt = new_vthread();
    if (vt == NULL) return 0;
    if (py_virtual_thread_block_on_fd(vt, fds[0], POLLIN, -1) != 0) return 0;
    if (((PyVirtualThreadObject *)vt)->io_entry == NULL) return 0;
    pcc_gc_release(vt);
    (void)pcc_gc_collect(0);
    if (active_scheduler_roots() != 1) return 0;
    if (write(fds[1], "p", 1) != 1) return 0;
    if (py_virtual_thread_poll_io(0) != 1) return 0;
    if (py_virtual_thread_io_wait_count() != 0) return 0;
    if (active_scheduler_roots() != 1) return 0;
    if (!finish_one_ready()) return 0;
    close(fds[0]);
    close(fds[1]);
    return active_scheduler_roots() == 0;
}

static int check_socket_ready(const int fds[2]) {
    PyObject *vt = new_vthread();
    if (vt == NULL) return 0;
    if (py_virtual_thread_block_on_fd(vt, fds[0], POLLIN, -1) != 0) return 0;
    pcc_gc_release(vt);
    (void)pcc_gc_collect(0);
    if (write(fds[1], "s", 1) != 1) return 0;
    if (py_virtual_thread_poll_io(0) != 1) return 0;
    if (!finish_one_ready()) return 0;
    close(fds[0]);
    close(fds[1]);
    return active_scheduler_roots() == 0;
}

/* wait_current_on_fd contract: registration is the observation after a
 * nonblocking operation; readiness arriving on either side must not be lost. */
static int check_observed_wait(int already_ready, int timeout) {
    int fds[2];
    if (pipe(fds) != 0) return 0;
    PyObject *vt = new_vthread();
    if (vt == NULL) return 0;
    if (already_ready && write(fds[1], "a", 1) != 1) return 0;
    if (py_virtual_thread_wait_on_fd(vt, fds[0], POLLIN, timeout ? 3 : -1) != 0) return 0;
    if (((PyVirtualThreadObject *)vt)->io_entry == NULL) return 0;
    pcc_gc_release(vt);
    (void)pcc_gc_collect(0);
    if (active_scheduler_roots() != 1) return 0;
    if (timeout) {
        if (pcc_runtime_sleep_ns(8000000) != 0) return 0;
    } else if (!already_ready && write(fds[1], "b", 1) != 1) return 0;
    if (py_virtual_thread_poll_io(0) != 1 || !finish_one_ready()) return 0;
    close(fds[0]); close(fds[1]);
    return active_scheduler_roots() == 0;
}

static int check_observed_wait_completion_cancels_registration(void) {
    int fds[2];
    if (pipe(fds) != 0) return 0;
    PyObject *vt = new_vthread();
    if (vt == NULL) return 0;
    if (py_virtual_thread_wait_on_fd(vt, fds[0], POLLIN, -1) != 0) return 0;
    if (py_virtual_thread_complete(vt, py_None) != 0) return 0;
    if (((PyVirtualThreadObject *)vt)->io_entry != NULL) return 0;
    pcc_gc_release(vt);
    if (write(fds[1], "c", 1) != 1 || py_virtual_thread_poll_io(0) != 0) return 0;
    close(fds[0]); close(fds[1]);
    return py_virtual_thread_io_wait_count() == 0 && active_scheduler_roots() == 0;
}

static int check_existing_probe_keeps_immediate_ready_result(void) {
    int fds[2];
    if (pipe(fds) != 0) return 0;
    PyObject *vt = new_vthread();
    if (vt == NULL || write(fds[1], "r", 1) != 1) return 0;
    if (py_virtual_thread_block_on_fd(vt, fds[0], POLLIN, -1) != 1) return 0;
    if (((PyVirtualThreadObject *)vt)->io_entry != NULL) return 0;
    if (!finish_one_ready()) return 0;
    pcc_gc_release(vt);
    close(fds[0]); close(fds[1]);
    return active_scheduler_roots() == 0;
}

static int check_data_readiness_precedes_disconnect_cleanup(
    const int data[2], const int closed[2]
) {
    PyObject *reader = new_vthread();
    PyObject *cleanup = new_vthread();
    if (reader == NULL || cleanup == NULL) return 0;
    /* Register cleanup last so the wait-list walk encounters it first. */
    if (py_virtual_thread_block_on_fd(reader, data[0], POLLIN, -1) != 0) return 0;
    if (py_virtual_thread_block_on_fd(cleanup, closed[0], POLLIN, -1) != 0) return 0;
    /* The parent still owns its fd; shutdown is visible to both owners. */
    if (pcc_platform_socket_shutdown(closed[1], SHUT_RDWR) != 0) return 0;
    close(closed[1]);
    if (write(data[1], "r", 1) != 1) return 0;
    if (py_virtual_thread_poll_io(0) != 2) return 0;
    PyObject *ready = py_virtual_thread_poll_ready();
    if (ready != reader) return 0;
    if (py_virtual_thread_complete(ready, py_None) != 0) return 0;
    pcc_gc_release(ready);
    ready = py_virtual_thread_poll_ready();
    if (ready != cleanup) return 0;
    if (py_virtual_thread_complete(ready, py_None) != 0) return 0;
    pcc_gc_release(ready);
    pcc_gc_release(reader);
    pcc_gc_release(cleanup);
    close(data[0]);
    close(data[1]);
    close(closed[0]);
    return py_virtual_thread_ready_count() == 0
        && py_virtual_thread_io_wait_count() == 0
        && active_scheduler_roots() == 0;
}

static int check_timeout(void) {
    int fds[2];
    if (pipe(fds) != 0) return 0;
    PyObject *vt = new_vthread();
    if (vt == NULL) return 0;
    if (py_virtual_thread_block_on_fd(vt, fds[0], POLLIN, 3) != 0) return 0;
    pcc_gc_release(vt);
    (void)pcc_gc_collect(0);
    if (pcc_runtime_sleep_ns(8000000) != 0) return 0;
    if (py_virtual_thread_poll_io(0) != 1) return 0;
    if (!finish_one_ready()) return 0;
    close(fds[0]);
    close(fds[1]);
    return active_scheduler_roots() == 0;
}

static int check_same_fd_waiters(void) {
    int fds[2];
    if (pipe(fds) != 0) return 0;
    PyObject *first = new_vthread();
    PyObject *second = new_vthread();
    if (first == NULL || second == NULL) return 0;
    if (py_virtual_thread_block_on_fd(first, fds[0], POLLIN, -1) != 0) return 0;
    if (py_virtual_thread_block_on_fd(second, fds[0], POLLIN, -1) != 0) return 0;
    pcc_gc_release(first);
    pcc_gc_release(second);
    (void)pcc_gc_collect(0);
    if (py_virtual_thread_io_wait_count() != 2) return 0;
    if (active_scheduler_roots() != 2) return 0;
    if (write(fds[1], "m", 1) != 1) return 0;
    if (py_virtual_thread_poll_io(0) != 2) return 0;
    if (py_virtual_thread_ready_count() != 2) return 0;
    if (!finish_one_ready() || !finish_one_ready()) return 0;
    if (py_virtual_thread_poll_ready() != NULL) return 0;
    close(fds[0]);
    close(fds[1]);
    return py_virtual_thread_io_wait_count() == 0
        && active_scheduler_roots() == 0;
}

static int check_complete_cancels_wait(void) {
    int fds[2];
    if (pipe(fds) != 0) return 0;
    PyObject *vt = new_vthread();
    if (vt == NULL) return 0;
    if (py_virtual_thread_block_on_fd(vt, fds[0], POLLIN, -1) != 0) return 0;
    if (active_scheduler_roots() != 1) return 0;
    if (py_virtual_thread_complete(vt, py_None) != 0) return 0;
    if (((PyVirtualThreadObject *)vt)->io_entry != NULL) return 0;
    if (py_virtual_thread_io_wait_count() != 0) return 0;
    if (active_scheduler_roots() != 0) return 0;
    pcc_gc_release(vt);
    if (write(fds[1], "x", 1) != 1) return 0;
    if (py_virtual_thread_poll_io(0) != 0) return 0;
    close(fds[0]);
    close(fds[1]);
    return py_virtual_thread_poll_ready() == NULL;
}

typedef struct LiveWaitWorker {
    int64_t result;
} LiveWaitWorker;

static void *live_wait_worker(void *opaque) {
    LiveWaitWorker *worker = (LiveWaitWorker *)opaque;
    worker->result = py_virtual_thread_poll_io(-1);
    return NULL;
}

static int wait_until_live_wait_active(void) {
    for (int i = 0; i < 500; i++) {
        if (py_virtual_thread_io_wait_active() == 1) return 1;
        if (pcc_runtime_sleep_ns(1000000) != 0) return 0;
    }
    return 0;
}

static int check_live_wait_registration_and_cancel_interrupt(void) {
    if (py_virtual_thread_io_backend() == PCC_VTHREAD_IO_BACKEND_POLL) return 1;
    if (!pcc_threads_enabled()) return 1;
    int first_pipe[2];
    int second_pipe[2];
    if (pipe(first_pipe) != 0 || pipe(second_pipe) != 0) return 0;
    PyObject *first = new_vthread();
    PyObject *second = new_vthread();
    if (first == NULL || second == NULL) return 0;
    if (py_virtual_thread_block_on_fd(
        first, first_pipe[0], POLLIN, -1
    ) != 0) return 0;

    /* A concurrent registration must wake the single carrier that owns the
     * infinite live wait, without waiting for its fd to become ready. */
    LiveWaitWorker add_worker = {-99};
    PccThreadHandle *thread = NULL;
    if (pcc_thread_start(&thread, live_wait_worker, &add_worker) != 0) return 0;
    if (!wait_until_live_wait_active()) return 0;
    if (py_virtual_thread_block_on_fd(
        second, second_pipe[0], POLLIN, -1
    ) != 0) return 0;
    if (pcc_thread_join(thread, NULL) != 0) return 0;
    if (add_worker.result != 0 || py_virtual_thread_io_wait_active() != 0)
        return 0;
    if (py_virtual_thread_io_wait_count() != 2) return 0;

    /* Cancellation exercises the same interrupt channel from a second
     * scheduler mutation while another carrier is blocked indefinitely. */
    LiveWaitWorker cancel_worker = {-99};
    thread = NULL;
    if (pcc_thread_start(&thread, live_wait_worker, &cancel_worker) != 0)
        return 0;
    if (!wait_until_live_wait_active()) return 0;
    if (py_virtual_thread_complete(first, py_None) != 0) return 0;
    if (pcc_thread_join(thread, NULL) != 0) return 0;
    if (cancel_worker.result != 0 || py_virtual_thread_io_wait_active() != 0)
        return 0;
    if (py_virtual_thread_io_wait_count() != 1) return 0;
    if (py_virtual_thread_complete(second, py_None) != 0) return 0;
    if (py_virtual_thread_io_wait_count() != 0) return 0;

    pcc_gc_release(first);
    pcc_gc_release(second);
    if (py_virtual_thread_poll_ready() != NULL) return 0;
    close(first_pipe[0]);
    close(first_pipe[1]);
    close(second_pipe[0]);
    close(second_pipe[1]);
    return active_scheduler_roots() == 0;
}

static int check_pool_stop_restart_preserves_parked_io(void) {
    if (!pcc_threads_enabled()) return 1;
    int fds[2];
    if (pipe(fds) != 0) return 0;
    if (py_virtual_thread_carrier_pool_start(2) != 2) return 0;
    PyObject *vt = new_vthread();
    if (vt == NULL) return 0;
    if (py_virtual_thread_block_on_fd(vt, fds[0], POLLIN, -1) != 0) return 0;
    pcc_gc_release(vt);
    (void)pcc_gc_collect(0);
    if (py_virtual_thread_io_wait_count() != 1) return 0;
    if (active_scheduler_roots() != 1) return 0;

    /* Stop owns the initialized waitset lifetime, but the parked IO node and
     * its scheduler root remain the durable registration source. */
    if (py_virtual_thread_carrier_pool_stop() != 2) return 0;
    if (py_virtual_thread_io_wait_active() != 0) return 0;
    if (py_virtual_thread_io_wait_count() != 1) return 0;
    if (active_scheduler_roots() != 1) return 0;

    /* Starting a fresh pool must rebuild that parked fd before any carrier
     * runs.  A second clean stop must preserve the same root exactly once. */
    if (py_virtual_thread_carrier_pool_start(2) != 2) return 0;
    if (py_virtual_thread_carrier_pool_stop() != 2) return 0;
    if (py_virtual_thread_io_wait_count() != 1) return 0;
    if (active_scheduler_roots() != 1) return 0;

    if (write(fds[1], "r", 1) != 1) return 0;
    if (py_virtual_thread_poll_io(0) != 1) return 0;
    if (!finish_one_ready()) return 0;
    close(fds[0]);
    close(fds[1]);
    return py_virtual_thread_io_wait_count() == 0
        && active_scheduler_roots() == 0;
}

enum { MODE_AUTO, MODE_POLL, MODE_EPOLL };

int64_t pcc_test_gc_probe(
    int64_t mode, int64_t ready_read, int64_t ready_write,
    int64_t data_read, int64_t data_write, int64_t closed_read, int64_t closed_write
) {
    caller_roots = pcc_gc_scheduler_root_count();
    int ready[2] = {(int)ready_read, (int)ready_write};
    int data[2] = {(int)data_read, (int)data_write};
    int closed[2] = {(int)closed_read, (int)closed_write};
    int64_t expected = mode == MODE_POLL
        ? PCC_VTHREAD_IO_BACKEND_POLL
        : (mode == MODE_AUTO && pcc_io_waitset_kqueue_available())
            ? PCC_VTHREAD_IO_BACKEND_KQUEUE
            : pcc_io_waitset_epoll_available()
                ? PCC_VTHREAD_IO_BACKEND_EPOLL
                : PCC_VTHREAD_IO_BACKEND_POLL;
    if (py_virtual_thread_io_backend() != expected) return __LINE__;
    if (!check_pipe_ready()) return __LINE__;
    if (!check_socket_ready(ready)) return __LINE__;
    if (!check_observed_wait(0, 0)) return __LINE__;
    if (!check_observed_wait(1, 0)) return __LINE__;
    if (!check_observed_wait(0, 1)) return __LINE__;
    if (!check_observed_wait_completion_cancels_registration()) return __LINE__;
    if (!check_existing_probe_keeps_immediate_ready_result()) return __LINE__;
    if (!check_data_readiness_precedes_disconnect_cleanup(data, closed)) return __LINE__;
    if (!check_timeout()) return __LINE__;
    if (!check_same_fd_waiters()) return __LINE__;
    if (!check_complete_cancels_wait()) return __LINE__;
    if (!check_live_wait_registration_and_cancel_interrupt()) return __LINE__;
    if (!check_pool_stop_restart_preserves_parked_io()) return __LINE__;
    if (py_virtual_thread_io_backend() != expected) return __LINE__;
    if (py_virtual_thread_ready_count() != 0) return __LINE__;
    if (py_virtual_thread_io_wait_count() != 0) return __LINE__;
    if (active_scheduler_roots() != 0) return __LINE__;
    if (py_virtual_thread_node_pool_stat(
        PCC_VTHREAD_NODE_IO, PCC_VTHREAD_POOL_REUSES
    ) <= 0) return __LINE__;
    return 0;
}
"""


@pytest.mark.parametrize("mode", ["auto", "poll", "epoll"])
def test_production_io_waitset_modes_preserve_roots(
    tmp_path, mode, pcc_runtime_archive, python_program_compiler,
):
    with ExitStack() as stack:
        fds = tuple(
            stack.enter_context(endpoint).fileno()
            for _ in range(3) for endpoint in socket.socketpair()
        )
        run = run_native_abi_probe(
            tmp_path, _SOURCE, pcc_runtime_archive, python_program_compiler,
            run_env={"PCC_VTHREAD_IO_BACKEND": mode},
            arguments=(("auto", "poll", "epoll").index(mode), *fds),
            pass_fds=fds,
        )
    assert run.returncode == 0, run.stderr
    assert run.stdout == "0\n", f"{mode}: native waitset probe C line {run.stdout.strip()}"


def test_scheduler_owns_waitset_instead_of_per_entry_poll() -> None:
    header = (RUNTIME_DIR / "include" / "py_runtime.h").read_text(
        encoding="utf-8"
    )
    assert "py_virtual_thread_io_backend" in header
    assert "py_virtual_thread_io_wait_active" in header


def test_current_pcc1_scheduler_releases_lock_around_live_wait() -> None:
    source = (RUNTIME_DIR / "py" / "py_virtual_thread_runtime.py").read_text(
        encoding="utf-8"
    )
    poll_io = source.split(
        '@c_abi_export("py_virtual_thread_poll_io")', 1
    )[1].split('@c_abi_export("py_virtual_thread_io_wait_count")', 1)[0]
    block_at = poll_io.index("pcc_io_waitset_wait_block")
    assert poll_io.rfind("_scheduler_unlock()", 0, block_at) >= 0
    assert poll_io.find("_scheduler_lock()", block_at) > block_at
    assert "pcc_io_waitset_wait_prepare" in poll_io
    assert "pcc_io_waitset_wait_finish" in poll_io
    refresh = source.split("def _io_refresh", 1)[1].split(
        "def _io_cancel", 1
    )[0]
    assert "_io_interrupt_locked()" in refresh
    assert '@c_abi_export("py_virtual_thread_io_wait_active")' in source


def test_carrier_stop_disposes_after_join_and_restart_rehydrates_roots() -> None:
    py_source = (
        RUNTIME_DIR / "py" / "py_virtual_thread_runtime.py"
    ).read_text(encoding="utf-8")

    py_stop = py_source.split(
        '@c_abi_export("py_virtual_thread_carrier_pool_stop")', 1
    )[1].split('@c_abi_export("py_virtual_thread_current")', 1)[0]
    assert py_stop.index("pcc_thread_join") < py_stop.index(
        "_waitset_dispose_locked"
    )
    assert py_stop.count("_waitset_dispose_locked") == 1
    assert "if join_failed != 0:" in py_stop
    assert "pcc_vthread_persistent_cleanup_active_py" in py_stop
    assert "pcc_vthread_io_waits_py" not in py_stop
    py_init = py_source.split("def _waitset_init", 1)[1].split("\n\n\n", 1)[0]
    assert py_init.index("pcc_io_waitset_init(") < py_init.index("_io_refresh_registered(fd)")
    py_start = py_source.split(
        '@c_abi_export("py_virtual_thread_carrier_pool_start")', 1
    )[1].split(
        '@c_abi_export("py_virtual_thread_carrier_pool_stop")', 1
    )[0]
    assert py_start.index("_waitset_init()") < py_start.index(
        "pcc_thread_start"
    )


def test_waitset_dispose_resets_backend_generation_and_wake_state() -> None:
    py_source = (
        RUNTIME_DIR / "py" / "freestanding_io_waitset.py"
    ).read_text(encoding="utf-8")
    py_dispose = py_source.split(
        '@c_abi_export("pcc_io_waitset_dispose")', 1
    )[1].split('@c_abi_export("pcc_io_waitset_interrupt")', 1)[0]
    assert "store_i32(ws, 76, 0)" in py_dispose
    assert "store_i32(ws, 80, -1)" in py_dispose
    assert "store_i32(ws, 0, 0)" in py_dispose
