"""The fused worker advances beside a mutator and respects automatic collection disable."""
import subprocess
from pathlib import Path

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded


PROBE = r'''
#include "py_runtime.h"
#include <stdio.h>
#include <stdlib.h>

extern int64_t pcc_gc_backend0_full_set_concurrent(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    const int disable = atoi(argv[1]);
    py_gc_init();
    py_gc_disable();
    PyObject *old = py_list_new(0);
    for (int i = 0; i < 16000; ++i) {
        PyObject *child = py_list_new(0);
        if (!child) return 2;
        py_list_append(old, child);
        py_decref(child);
    }
    PyObject *cycle = py_list_new(0);
    py_list_append(cycle, cycle);
    if (py_gc_collect() != 0) return 3;
    py_decref(cycle);
    py_gc_enable();
    pcc_gc_backend0_full_set_concurrent(1);
    pcc_gc_backend0_full_set_slice_us(0);
    if (!pcc_gc_backend0_full_begin()) return 4;
    int writes = 0;
    while (!pcc_gc_backend0_full_counter(4)) {
        py_list_append(old, py_None);
        ++writes;
        pcc_thread_safepoint();
    }
    if (disable) py_gc_disable();
    while (pcc_gc_backend0_full_counter(3)) pcc_thread_safepoint();
    if (!pcc_gc_backend0_full_counter(4) || py_list_len(old) != 16000 + writes) return 5;
    if (disable) {
        if (pcc_gc_backend0_full_counter(0) || pcc_gc_backend0_full_counter(2)) return 6;
        py_gc_enable();
    } else if (pcc_gc_backend0_full_counter(0) != 1 || pcc_gc_backend0_full_counter(2) != 1) {
        return 7;
    }
    if (py_gc_collect() != 1) return 8;
    py_decref(old);
    puts("WORKER_OK");
    return 0;
}
'''


@pytest.fixture(scope="module")
def worker_probe(tmp_path_factory, threaded_pcc_runtime_archive):
    directory = tmp_path_factory.mktemp("concurrent_gc")
    source = directory / "worker.c"
    binary = directory / "worker"
    source.write_text(PROBE)
    built = link_c_harness_bounded(source, binary, runtime_archive=threaded_pcc_runtime_archive)
    assert built.returncode == 0, built.stdout + built.stderr
    return binary


@pytest.mark.integration
@pytest.mark.parametrize("disable", [False, True], ids=["enabled", "disabled-during-scan"])
def test_background_scan_with_mutator_writes(worker_probe, disable):
    run = subprocess.run([worker_probe, str(int(disable))], capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (0, "WORKER_OK\n", "")
