"""Freed mappings of 20 KiB to 1 MiB serve the next allocations of their size.

pcc/proof/kept_mappings.py proves that a mapping has one owner. Here the lists
belong to one size each for all sizes that there are, the C ABI is the one of
before, and programs that make and drop such blocks do what CPython does.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python
from tests.python.test_freestanding_allocator import ALLOCATOR_SOURCE, _build_allocator_object, _build_allocator_self_object


def _functions(*names):
    nodes = [node for node in ast.parse(ALLOCATOR_SOURCE.read_text("utf-8")).body
             if isinstance(node, ast.FunctionDef) and node.name in names]
    for node in nodes:
        node.decorator_list = []
    space = {"global_addr": lambda name: 0, "ptr_add": lambda pointer, offset: pointer + offset, "i64": int, "c_ptr": int}
    exec(compile(ast.Module(nodes, type_ignores=[]), str(ALLOCATOR_SOURCE), "exec"), space)
    return [space[name] for name in names]


def test_each_size_has_a_list_of_its_own():
    size_of, list_of = _functions("_kept_mapping_size", "_kept_mapping_list")
    lists = {}
    # Mappings have whole pages of 4 KiB.
    for size in range(0, (1 << 20) + 65536, 4096):
        mapping = size_of(size)
        if 16384 < size <= 1 << 20:
            assert size <= mapping <= min(size * 5 // 4, 1 << 20) and mapping % 4096 == 0
            # What is freed goes where the next one of its size looks.
            assert size_of(mapping) == mapping
            lists.setdefault(mapping, set()).add(list_of(mapping))
        else:
            assert mapping == 0
    assert sorted(place for places in lists.values() for place in places) == [index * 8 for index in range(24)]


HARNESS = r"""
#include <pthread.h>
#include <stddef.h>
#include <stdint.h>

void *malloc(size_t size);
void *calloc(size_t count, size_t size);
void *realloc(void *ptr, size_t size);
void free(void *ptr);
void *memalign(size_t alignment, size_t size);
size_t malloc_usable_size(void *ptr);
long pcc_allocator_mapped_bytes(void);
long pcc_allocator_live_requested_bytes(void);
long pcc_allocator_live_usable_bytes(void);
long pcc_allocator_trim(void);
extern int pcc_allocator_double_free_audit;
extern long pcc_allocator_double_frees;
extern long pcc_allocator_kept_bytes;

static void fill(unsigned char *p, size_t n, unsigned seed) {
    for (size_t i = 0; i < n; i += 97) p[i] = (unsigned char)(seed + i);
    p[n - 1] = (unsigned char)seed;
}
static int holds(const unsigned char *p, size_t n, unsigned seed) {
    for (size_t i = 0; i < n - 1; i += 97) if (p[i] != (unsigned char)(seed + i)) return 0;
    return p[n - 1] == (unsigned char)seed;
}
static int zero(const unsigned char *p, size_t n) {
    for (size_t i = 0; i < n; i++) if (p[i]) return 0;
    return 1;
}

static void *worker(void *raw) {
    unsigned seed = (unsigned)(uintptr_t)raw * 7919u;
    unsigned char *held[12] = {0};
    size_t sizes[12] = {0};
    for (unsigned round = 0; round < 6000; round++) {
        seed = seed * 1103515245u + 12345u;
        unsigned at = (seed >> 16) % 12;
        if (held[at]) {
            if (!holds(held[at], sizes[at], at + (unsigned)(uintptr_t)raw)) return (void *)1;
            free(held[at]);
            held[at] = 0;
        } else {
            sizes[at] = 16000 + (seed >> 8) % 120000;
            held[at] = (seed & 64) ? calloc(1, sizes[at]) : malloc(sizes[at]);
            if (!held[at]) return (void *)2;
            if ((seed & 64) && !zero(held[at], sizes[at])) return (void *)3;
            fill(held[at], sizes[at], at + (unsigned)(uintptr_t)raw);
        }
    }
    for (int at = 0; at < 12; at++) free(held[at]);
    return 0;
}

int main(void) {
    free(malloc(100));
    long mapped = pcc_allocator_mapped_bytes(), live = pcc_allocator_live_requested_bytes(), usable = pcc_allocator_live_usable_bytes();
    for (size_t size = 16385; size <= 1048576 - 64; size += 12345) {
        unsigned char *first = calloc(1, size);
        if (!first || (uintptr_t)first % 16 || !zero(first, size)) return 1;
        if (malloc_usable_size(first) < size) return 2;
        fill(first, malloc_usable_size(first), 5);
        free(first);
        if (pcc_allocator_live_requested_bytes() != live || pcc_allocator_live_usable_bytes() != usable) return 3;
        unsigned char *again = calloc(size, 1);
        if (again != first || !zero(again, size)) return 4;
        unsigned char *other = malloc(size);
        if (!other || other == again) return 5;
        fill(other, size, 9);
        fill(again, size, 11);
        if (!holds(other, size, 9)) return 6;
        free(other);
        free(again);
    }
    if (pcc_allocator_kept_bytes > 8388608) return 7;
    if (pcc_allocator_mapped_bytes() - mapped != pcc_allocator_kept_bytes) return 8;
    pcc_allocator_trim();
    if (pcc_allocator_kept_bytes != 0 || pcc_allocator_mapped_bytes() > mapped) return 9;
    mapped = pcc_allocator_mapped_bytes();

    /* Larger ones and those with another alignment go back at once. */
    free(malloc(1048577));
    free(memalign(4096, 40000));
    if (pcc_allocator_kept_bytes != 0 || pcc_allocator_mapped_bytes() != mapped) return 10;

    /* Freed twice: once in the list, and counted. */
    unsigned char *twice = malloc(50000);
    free(twice);
    free(twice);
    if (pcc_allocator_double_frees != 1 || pcc_allocator_live_requested_bytes() != live) return 11;
    unsigned char *one = malloc(50000), *two = malloc(50000);
    if (one != twice || two == one) return 12;
    free(one);
    free(two);
    pcc_allocator_trim();

    /* An audit of double frees unmaps at once. */
    pcc_allocator_double_free_audit = 1;
    free(malloc(50000));
    if (pcc_allocator_kept_bytes != 0 || pcc_allocator_mapped_bytes() != mapped) return 13;
    pcc_allocator_double_free_audit = 0;

    /* A block that grows keeps what it holds. */
    unsigned char *grown = malloc(10);
    fill(grown, 10, 3);
    for (size_t size = 10; size < 3000000; ) {
        size_t next = size + size / 2 + 7;
        grown = realloc(grown, next);
        if (!grown || !holds(grown, size, 3)) return 14;
        fill(grown, next, 3);
        size = next;
    }
    free(grown);

    /* The C library keeps a block for each stack that it keeps: count from the first round on. */
    for (int round = 0; round < 2; round++) {
        pthread_t threads[4];
        live = pcc_allocator_live_requested_bytes();
        usable = pcc_allocator_live_usable_bytes();
        for (uintptr_t i = 0; i < 4; i++) if (pthread_create(&threads[i], 0, worker, (void *)(i + 1))) return 15;
        for (int i = 0; i < 4; i++) {
            void *result = 0;
            if (pthread_join(threads[i], &result) || result) return 16 + (int)(uintptr_t)result;
        }
    }
    if (pcc_allocator_kept_bytes > 8388608) return 20;
    if (pcc_allocator_live_requested_bytes() != live || pcc_allocator_live_usable_bytes() != usable) return 21;
    pcc_allocator_trim();
    if (pcc_allocator_kept_bytes != 0) return 22;
    return 0;
}
"""


@pytest.mark.skipif(sys.platform == "win32", reason="the C harness is written for ELF and Mach-O hosts")
@pytest.mark.parametrize("build", [_build_allocator_object, _build_allocator_self_object], ids=["llvm", "self"])
def test_a_freed_mapping_serves_the_next_allocation_of_its_size(tmp_path, build):
    harness, program = tmp_path / "kept.c", tmp_path / "kept"
    harness.write_text(HARNESS, encoding="utf-8")
    link = subprocess.run(["clang", "-O1", "-fno-builtin", "-pthread", str(harness), str(build(tmp_path)), "-o", str(program)],
                          capture_output=True, text=True, timeout=60)
    assert link.returncode == 0, link.stdout + link.stderr
    run = subprocess.run([str(program)], capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, (run.returncode, run.stdout, run.stderr)


PROGRAM = r'''
import gc
import threading


class Node:
    def __init__(self, items):
        self.items = items
        self.me = self


def work(name, rounds, out):
    total = 0
    kept = []
    for i in range(rounds):
        numbers = list(range(i * 37 % 4000 + 1500))
        zeros = [0] * (i * 53 % 5000 + 2100)
        text = ("%d-" % i) * (i * 91 % 9000 + 3000)
        raw = bytes(i * 211 % 60000 + 17000)
        table = dict.fromkeys(numbers, i)
        whole = set(numbers)
        pair = tuple(numbers)
        half = numbers[::2]
        text2 = text + text
        assert not any(zeros) and sum(raw) == 0 and raw.count(0) == len(raw)
        assert len(table) == len(whole) == len(pair) == len(numbers)
        assert text2[:len(text)] == text and text2.count("%d-" % i) >= 6000
        grown = bytearray()
        for _ in range(9):
            grown += raw[:3000]
        assert len(grown) == 27000 and not any(grown)
        total += numbers[-1] + half[-1] + len(text2) + pair[len(pair) // 2] + table[0] + len(grown)
        kept.append(Node(numbers if i % 3 else pair))
        if len(kept) > 5:
            del kept[:3]
        if i % 20 == 0:
            gc.collect()
    for node in kept:
        total += len(node.items) + node.items[7]
    out.append((name, total))


found = []
work("alone", 60, found)
threads = [threading.Thread(target=work, args=("thread %d" % n, 25 + n, found)) for n in range(4)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
for line in sorted(found):
    print(*line)
'''


def test_programs_with_mid_size_blocks_do_what_cpython_does(tmp_path, threaded_pcc_runtime_archive):
    source, program = tmp_path / "blocks.py", tmp_path / "blocks"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    compile_python(str(source), str(program), backend="self", ir_scaffold_mode="on")
    for settings in ({}, {"PCC_GC_DEBT_THRESHOLD": "4096"}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "1"}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}):
        result = subprocess.run([str(program)], capture_output=True, text=True, timeout=180, env={**os.environ, **settings})
        assert (result.returncode, result.stdout, result.stderr) == (0, expected.stdout, ""), (settings, result.returncode, result.stderr[-600:])
