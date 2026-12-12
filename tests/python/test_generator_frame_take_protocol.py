"""Taking a frame value transfers one counted owner, like get followed by clear."""
import pytest

from tests.python.test_generator_moving_frame_take import _native, _run

PROBE = r'''#include "py_runtime.h"
#include <stdio.h>

int main(void) {
    int32_t map[] = {4};
    PyObject *roots[4] = {0};
    pcc_gc_frame_enter(map, roots);
    roots[0] = py_gen_frame_new(2);
    roots[1] = py_list_new(0);
    if (!roots[0] || !roots[1]) return 1;
    py_gen_frame_set(roots[0], 0, roots[1]);
    py_gen_frame_set(roots[0], 1, roots[1]);
    int64_t before = pcc_refcount_load(roots[1]);
    roots[2] = py_gen_frame_take(roots[0], 0);
    if (roots[2] != roots[1] || pcc_refcount_load(roots[1]) != before) return 2;
    roots[3] = py_list_get(roots[0], 1);
    py_list_set(roots[0], 1, NULL);
    if (roots[3] != roots[1] || pcc_refcount_load(roots[1]) != before) return 3;
    if (py_gen_frame_get(roots[0], 0) || py_gen_frame_get(roots[0], 1)) return 4;
    py_gc_collect();
    if (py_list_len(roots[2]) || py_list_len(roots[3])) return 5;
    for (int i = 3; i >= 0; --i) pcc_gc_store_root(&roots[i], NULL);
    pcc_gc_frame_leave(roots);
    puts("FRAME_TAKE_OK");
    return 0;
}
'''


@pytest.mark.integration
def test_native_take_matches_split_counted_handoff(tmp_path, pcc_runtime_archive):
    exe = _native(tmp_path, pcc_runtime_archive, "take", PROBE)
    result = _run(exe)
    assert (result.returncode, result.stdout.strip(), result.stderr) == (0, "FRAME_TAKE_OK", "")
