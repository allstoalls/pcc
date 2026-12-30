#include "py_runtime.h"
#include "vthread_io_pipe.h"
#include <stdio.h>
#include <stdlib.h>

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    int count = atoi(argv[1]);
    int later_count = atoi(argv[2]) ? count : 0;
    if (count < 1 || count > 1024) return 3;
    if (fixture_allow_descriptors(count + later_count + 64)) return 16;
    int old_fds[1024];
    PyObject *oldest = NULL;
    for (int i = 0; i < count; ++i) {
        int pair[2];
        if (fixture_pipe(pair)) return 4;
        old_fds[i] = pair[0];
        PyObject *task = py_virtual_thread_new(py_None);
        if (!task || py_virtual_thread_block_on_fd(task, pair[0], FIXTURE_POLLIN, -1)) return 5;
        if (i == 0) oldest = task;
        else py_decref(task);
        if (fixture_write(pair[1], "x", 1) != 1) return 6;
        /* Readability is queued before these peers disconnect. */
        if (py_virtual_thread_poll_io(0) != 1) return 7;
        fixture_close(pair[1]);
    }
    int pair[2];
    if (fixture_pipe(pair)) return 8;
    PyObject *fresh = py_virtual_thread_new(py_None);
    if (!fresh || py_virtual_thread_block_on_fd(
        fresh, pair[0], FIXTURE_POLLIN, later_count ? 1000 : -1
    )) return 9;
    if (fixture_write(pair[1], "y", 1) != 1 || py_virtual_thread_poll_io(0) != 1) return 10;
    int later_fds[1024];
    for (int i = 0; i < later_count; ++i) {
        int later[2];
        if (fixture_pipe(later)) return 20;
        later_fds[i] = later[0];
        PyObject *task = py_virtual_thread_new(py_None);
        if (!task || py_virtual_thread_block_on_fd(
            task, later[0], FIXTURE_POLLIN, 30000
        )) return 21;
        py_decref(task);
        if (fixture_write(later[1], "z", 1) != 1 || py_virtual_thread_poll_io(0) != 1) return 22;
        fixture_close(later[1]);
    }
    int fresh_at = -1, oldest_at = -1;
    for (int i = 0; i <= count + later_count; ++i) {
        PyObject *task = py_virtual_thread_poll_ready();
        if (!task) return 11;
        if (task == fresh) fresh_at = i;
        if (task == oldest) oldest_at = i;
        if (py_virtual_thread_complete(task, py_None)) return 12;
        py_decref(task);
    }
    py_decref(fresh);
    py_decref(oldest);
    fixture_close(pair[0]); fixture_close(pair[1]);
    for (int i = 0; i < count; ++i) fixture_close(old_fds[i]);
    for (int i = 0; i < later_count; ++i) fixture_close(later_fds[i]);
    if (py_virtual_thread_ready_count() || py_virtual_thread_io_wait_count()) return 13;
    int64_t cached = cached_pool_roots();
    if (cached < 0 || pcc_gc_scheduler_root_count() != cached) return 14;
    printf("fresh=%d oldest=%d count=%d\n", fresh_at, oldest_at, count);
    return fresh_at >= 0 && fresh_at < 2 && oldest_at >= 0 && oldest_at < 2 ? 0 : 15;
}
