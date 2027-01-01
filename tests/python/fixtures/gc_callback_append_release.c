/* Exercise the real captured-record append/free helper with a stopped
 * diagnostic view. Frame roots protect objects; the view itself owns
 * no GC holds and the normal prefix is not an extra retained credit. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern void *py_gc_index_find(PyObject *);
extern int64_t pcc_gc_tracked_materialize(void);
extern void pcc_gc_tracked_dematerialize(int64_t);
extern void pcc_gc_default_table_lock(void), pcc_gc_default_table_unlock(void);
extern void *pcc_gc_cycle_capture_callback_holds(void **, int64_t);
extern int64_t pcc_gc_cycle_append_dropped_holds(void *, int64_t, PyObject **, int64_t);

typedef struct { PyObject *object; int64_t state; } Record;

int main(void) {
    enum { N = 7, ROWS = N + 2 };
    py_gc_init(); py_gc_disable(); (void)py_gc_collect();
    PyObject *roots[N] = {0};
    int32_t map = N;
    pcc_gc_frame_enter(&map, roots);
    for (int i = 0; i < N; ++i) {
        roots[i] = py_list_new(0);
        if (!roots[i]) return 1;
        py_list_append(roots[i], roots[i]);
    }
    if (pcc_stop_the_world() != 0) return 2;
    pcc_gc_default_table_lock();
    int64_t owned = pcc_gc_tracked_materialize();
    if (owned < 0) return 3;
    void *rows[ROWS] = {0};
    int64_t counts[N];
    for (int i = 0; i < N; ++i) {
        rows[i + 1] = py_gc_index_find(roots[i]);
        if (!rows[i + 1] || *(PyObject **)rows[i + 1] != roots[i]) return 4;
        counts[i] = ((PyObjectHeader *)roots[i])->refcount;
    }
    Record *records = (Record *)pcc_gc_cycle_capture_callback_holds(rows, ROWS);
    if (!records) return 5;
    for (int i = 0; i < N; ++i)
        if (records[i + 1].object != roots[i] || records[i + 1].state != 0) return 6;
    if (records[0].object || records[ROWS - 1].object) return 7;
    records[2].state = 2; records[4].state = 2; records[6].state = 2;
    records[5].state = 1;
    PyObject *survivors[ROWS] = {roots[0], roots[6], NULL, NULL, NULL, roots[2]};
    if (pcc_gc_cycle_append_dropped_holds(NULL, ROWS, survivors, 2) != 2) return 8;
    if (pcc_gc_cycle_append_dropped_holds(records, ROWS, survivors, 2) != 5) return 9;
    if (survivors[0] != roots[0] || survivors[1] != roots[6] ||
        survivors[2] != roots[1] || survivors[3] != roots[3] ||
        survivors[4] != roots[5] || survivors[5] != roots[2]) return 10;
    for (int i = 0; i < N; ++i)
        if (((PyObjectHeader *)roots[i])->refcount != counts[i] ||
            py_gc_index_find(roots[i]) != rows[i + 1]) return 11;
    pcc_gc_tracked_dematerialize(owned);
    pcc_gc_default_table_unlock();
    if (pcc_resume_world() != 0) return 12;
    for (int i = 0; i < N; ++i) pcc_gc_store_root(&roots[i], NULL);
    if (py_gc_collect() != N || py_gc_collect() != 0) return 13;
    pcc_gc_frame_leave(roots);
    puts("normal prefix and dropped suffix exact; seven cycles reclaimed");
    return 42;
}
