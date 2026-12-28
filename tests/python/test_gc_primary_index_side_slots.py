"""The primary tracked-object index keeps object cells in slab side arrays.

Tracking and untracking every container used to insert into and remove from
one global pointer hash.  An exact object-family allocator cell now keeps its
tracked node in a per-slab side word instead, and only keys the object
allocator does not own (static storage, large or raw allocations) still use
address-selected hash tables. This drives the real allocator and tracking objects of the
production archive through both provenances.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import textwrap
from tests.owned_c_execution import run_c_build


REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"

HARNESS = r'''
    #define _GNU_SOURCE
    #include "py_internal.h"
    #include <sys/mman.h>
    #include <stdint.h>
    #include <stdio.h>
    #include <stdlib.h>

    extern void *pcc_allocator_object_side_slot(void *ptr, int64_t create);
    extern void *pcc_gc_tracked_shard_address(int64_t index);
    extern void pcc_gc_default_table_lock(void);
    extern void pcc_gc_default_table_unlock(void);
    enum {
        TRACKING_SHARDS = 32,
        PRIMARY_RECORD_OFFSET = 32,
        PRIMARY_COUNT_OFFSET = 16
    };

    static int64_t primary_count(void) {
        int64_t total = 0;
        pcc_gc_default_table_lock();
        for (int64_t index = 0; index < TRACKING_SHARDS; index++) {
            char *shard = pcc_gc_tracked_shard_address(index);
            int64_t *count = (int64_t *)(shard + PRIMARY_RECORD_OFFSET
                                         + PRIMARY_COUNT_OFFSET);
            total += *count;
        }
        pcc_gc_default_table_unlock();
        return total;
    }

    typedef union {
        uint64_t align[2];
        unsigned char bytes[16];
    } ObjectStorage;

    static ObjectStorage foreign;

    static void *side_word(void *object) {
        void **slot = pcc_allocator_object_side_slot(object, 0);
        return slot == NULL ? (void *)-1 : *slot;
    }

    int main(void) {
        py_gc_init();
        void *base = mmap(NULL, 65536, PROT_READ | PROT_WRITE,
                          MAP_PRIVATE | MAP_ANON, -1, 0);
        if (base == MAP_FAILED) return 1;
        if (pcc_gc_granule_register_slab(base, 1, 112) != 1) return 2;
        PyObject *first = (PyObject *)((char *)base + 48);
        PyObject *middle = (PyObject *)((char *)base + 48 + 112);
        PyObject *last = (PyObject *)((char *)base + 48 + 584 * 112);
        void *interior = (char *)first + 16;

        /* A slab has no side array until one of its cells is tracked. */
        if (pcc_allocator_object_side_slot(first, 0) != NULL) return 3;
        int64_t hashed = primary_count();
        int64_t tracked = py_gc_get_count(0);

        py_gc_track(first);
        py_gc_track(last);
        py_gc_track(first);
        PyGcNode *first_node = py_gc_index_find(first);
        PyGcNode *last_node = py_gc_index_find(last);
        if (first_node == NULL || last_node == NULL) return 4;
        if (*(void **)first_node != first || *(void **)last_node != last) return 5;
        if (side_word(first) != first_node || side_word(last) != last_node) {
            return 6;
        }
        if (side_word(middle) != NULL || py_gc_index_find(middle) != NULL) {
            return 7;
        }
        if (primary_count() != hashed) return 8;
        if (py_gc_get_count(0) != tracked + 2) return 9;

        /* Interior pointers never alias a cell's side word. */
        if (pcc_allocator_object_side_slot(interior, 1) != NULL) return 11;
        if (py_gc_index_find(interior) != NULL) return 12;

        /* Storage the object allocator does not own stays in the hash. */
        py_gc_track((PyObject *)foreign.bytes);
        if (pcc_allocator_object_side_slot(foreign.bytes, 1) != NULL) return 13;
        if (primary_count() != hashed + 1) return 14;
        if (py_gc_index_find((PyObject *)foreign.bytes) == NULL) return 15;
        py_gc_untrack((PyObject *)foreign.bytes);
        if (primary_count() != hashed) return 16;

        py_gc_untrack(first);
        if (py_gc_index_find(first) != NULL || side_word(first) != NULL) return 17;
        if (py_gc_is_tracked(first) != 0) return 18;
        if (py_gc_index_find(last) != last_node) return 19;
        py_gc_untrack(last);
        if (py_gc_get_count(0) != tracked) return 20;
        printf("side-slots-ok\n");
        return 0;
    }
'''


def test_object_cells_use_side_words_and_foreign_keys_use_the_hash(
    tmp_path: Path, pcc_runtime_archive: Path,
) -> None:
    source = tmp_path / "side_slots.c"
    output = tmp_path / "side_slots"
    source.write_text(textwrap.dedent(HARNESS), encoding="utf-8")
    built = run_c_build(
        [os.environ.get("CC", "cc"), "-std=c11", "-pthread",
         f"-I{RUNTIME_DIR / 'include'}", f"-I{RUNTIME_DIR / 'src'}",
         str(source), str(pcc_runtime_archive), "-lm", "-o", str(output)],
        capture_output=True, text=True, timeout=60,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    for backend in (0,):
        ran = subprocess.run(
            [str(output)], capture_output=True, text=True, timeout=10,
            env=dict(os.environ, PCC_GC_BACKEND=str(backend)),
        )
        assert ran.returncode == 0, f"GC{backend}: {ran.stdout}{ran.stderr}"
        assert ran.stdout == "side-slots-ok\n"


EVERY_CELL = r'''
    #include <stdint.h>
    #include <stdio.h>
    extern void *pcc_allocator_alloc_object(int64_t size);
    extern void *pcc_allocator_object_side_slot(void *ptr, int64_t create);
    extern void *pcc_allocator_object_side_slot_general(void *ptr, int64_t create);
    static char *cells[4096];
    int main(void) {
        /* The usual way and the general one, for each size of cell, for the
         * object, for each address before the next one and for a slab that
         * has no side array yet. */
        for (int64_t size = 16; size <= 1100; size += 16) {
            int count = (int)(200000 / size) < 4096 ? (int)(200000 / size) : 4096;
            for (int i = 0; i < count; i++) {
                cells[i] = pcc_allocator_alloc_object(size);
                if (!cells[i]) return 2;
            }
            for (int pass = 0; pass < 2; pass++) {
                for (int i = 0; i < count; i++) {
                    void **slot = pcc_allocator_object_side_slot(cells[i], pass);
                    if (slot != pcc_allocator_object_side_slot_general(cells[i], 0)) return 3;
                    if (pass) {
                        if (!slot || *slot) return 4;
                        *slot = cells[i];
                    }
                    for (int inside = 1; inside < 48 && inside < size; inside += 5)
                        if (pcc_allocator_object_side_slot(cells[i] + inside, pass)) return 5;
                }
            }
            for (int i = 0; i < count; i++)
                if (*(void **)pcc_allocator_object_side_slot(cells[i], 0) != cells[i]) return 6;
        }
        puts("every-cell-ok");
        return 0;
    }
'''


def test_the_usual_way_gives_each_cell_the_side_word_of_the_general_way(tmp_path, pcc_runtime_archive):
    source, output = tmp_path / "every_cell.c", tmp_path / "every_cell"
    source.write_text(textwrap.dedent(EVERY_CELL), encoding="utf-8")
    built = run_c_build(
        [os.environ.get("CC", "cc"), "-std=c11", "-pthread", f"-I{RUNTIME_DIR / 'include'}", str(source), str(pcc_runtime_archive), "-lm", "-o", str(output)],
        capture_output=True, text=True, timeout=60,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    ran = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
    assert (ran.returncode, ran.stdout) == (0, "every-cell-ok\n"), ran.stderr
