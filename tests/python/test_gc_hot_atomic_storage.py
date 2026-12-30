"""Hot runtime words sit on separate cache lines in the owned runtime."""

import os
from pathlib import Path
import subprocess

from tests.owned_c_execution import compile_owned_c_with_runtime

ROOT = Path(__file__).resolve().parents[2]


def test_hot_atomic_storage_keeps_hot_words_on_separate_lines(
    tmp_path, pcc_runtime_archive,
):
    # The pin half of this test went with the pin protocol: on the one
    # collector nothing moves and pcc_gc_pin sets no flag.
    source = "#include <stdint.h>\n#include <stdio.h>\n"
    # Refer to the live scalar neighbours, not the padding symbols: a future
    # linker that discards padding must still fail this actual layout check.
    source += r'''
extern int32_t pcc_gc_metric_safepoint;
extern int64_t pcc_gc_metric_pause_count;
extern int64_t pcc_gc_metric_shards[];
extern int32_t g_pcc_py_gc_minor_graph_lock;
extern void *pcc_allocator_side_arena;
extern void *pcc_gc_tracked_shard_address(int64_t index);
extern void *pcc_gc_tracked_primary_index_cells(void *object);
enum { TRACKING_SHARDS = 32, TRACKING_STRIDE = 128, PRIMARY_RECORD_OFFSET = 32 };
extern int64_t pcc_gc_foreign_lease_active;
extern int64_t pcc_py_gc_scheduler_root_free_count;
static int separate(void *a, void *b) {
    uintptr_t x = (uintptr_t)a, y = (uintptr_t)b;
    return x > y ? x - y >= 128 : y - x >= 128;
}
/* The pin balance shards span 64 strides of 128 bytes. */
static int outside_shards(void *a) {
    uintptr_t x = (uintptr_t)a, base = (uintptr_t)pcc_gc_metric_shards;
    return x + 128 <= base || x >= base + 64 * 128;
}
int main(void) {
    if (!outside_shards(&pcc_gc_metric_safepoint)) return 60;
    if (!outside_shards(&pcc_gc_metric_pause_count)) return 61;
    if (!separate(&g_pcc_py_gc_minor_graph_lock, &pcc_allocator_side_arena)) return 62;
    for (int64_t index = 0; index < TRACKING_SHARDS; index++) {
        uintptr_t shard = (uintptr_t)pcc_gc_tracked_shard_address(index);
        if ((shard & (TRACKING_STRIDE - 1)) != 0) return 63;
        if (index > 0 && shard != (uintptr_t)pcc_gc_tracked_shard_address(index - 1)
                                  + TRACKING_STRIDE) return 66;
        /* For these small synthetic addresses the production hash is index.
           This ABI selects metadata only; it never dereferences the key. */
        void *key = (void *)((uintptr_t)index << 4);
        void *primary = pcc_gc_tracked_primary_index_cells(key);
        if ((uintptr_t)primary != shard + PRIMARY_RECORD_OFFSET) return 67;
        if (!separate(&g_pcc_py_gc_minor_graph_lock, primary)) return 68;
    }
    if (!separate(&pcc_gc_foreign_lease_active, &pcc_py_gc_scheduler_root_free_count)) return 64;
    printf("hot-storage-spacing-ok\n");
    return 0;
}
'''
    src = tmp_path / "pin_storage.c"
    binary = tmp_path / "pin_storage"
    src.write_text(source)
    compile_owned_c_with_runtime(
        src, binary, runtime_archive=Path(pcc_runtime_archive),
    )
    run = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=20,
        env=dict(os.environ, PATH="/nonexistent"),
    )
    assert (run.returncode, run.stdout, run.stderr) == (0, "hot-storage-spacing-ok\n", "")
