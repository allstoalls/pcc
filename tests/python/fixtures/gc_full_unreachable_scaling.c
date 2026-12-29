/* n [grouped|sliced|racing-young|disabled|abort-sweep|pieces]: native full-to-young handover. */
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern int64_t pcc_gc_backend0_full_begin(void);
extern int64_t pcc_gc_backend0_full_step(void);
extern int64_t pcc_gc_backend0_full_counter(int64_t);
extern int64_t pcc_gc_backend0_full_set_slice_us(int64_t);
extern void pcc_gc_young_request_set(int64_t);
extern int32_t pcc_gc_young_log_lost;
extern int32_t pcc_gc_full_handover_active;
extern void *pcc_gc_young_handover_blocks;
extern int32_t pcc_gc_full_slice_pending;
extern int32_t pcc_gc_backend4_auto_step_pending;
/* pcc_gc_backend0_full_counter(3) reports the internal phase ordinal. */
enum { SWEEP_PHASE = 5, HANDOVER_PHASE = 7 };
/* _PIECE_ITEMS: a piece takes whole groups until it has this many objects. */
enum { PIECE_ITEMS = 1024 };
static int continuation_roots(void) {
    int32_t descriptor = 64;
    PyObject *slots[64];
    py_gc_init();
    py_gc_disable();
    PyObject *cycle = py_list_new(0);
    py_list_append(cycle, cycle);
    for (int i = 0; i < 64; i++) slots[i] = cycle;
    void *frame = pcc_gc_register_continuation_root_node(&descriptor, slots);
    if (!frame) return 30;
    py_decref(cycle);
    if (py_gc_collect() != 0 || py_list_len(cycle) != 1) return 31;
    pcc_gc_unregister_continuation_root_node(frame);
    return py_gc_collect() != 1;
}

static int mixed_cycle(void) {
    py_gc_init();
    py_gc_disable();
    PyObject *list = py_list_new(0);
    PyObject *tuple = py_tuple_new(1);
    PyObject *dict = py_dict_new();
    PyObject *set = py_set_new();
    PyObject *live = py_list_new(0);
    if (!list || !tuple || !dict || !set || !live) return 10;
    py_tuple_set_item(tuple, 0, list);
    py_dict_set(dict, py_None, tuple);
    py_list_append(list, dict);
    py_list_append(list, set);
    py_list_append(list, live);
    py_set_add(set, py_None);
    py_decref(list);
    py_decref(tuple);
    py_decref(dict);
    py_decref(set);
    if (py_gc_collect() != 4 || py_gc_get_count(0) != 1) return 11;
    if (py_list_len(live) != 0) return 12;
    py_decref(live);
    return py_gc_get_count(0) != 0;
}

/* Every stop removes most of the nodes, leaving alternating rooted cycles.
 * The next stop rematerializes the retained cycles and allocates new nodes.
 * No retired node may still be indexed or reachable from the tracked list. */
static int repeat_exact(void) {
    enum { CYCLES = 768, ROUNDS = 3, KEEP_EVERY = 4 };
    PyObject *roots[CYCLES / KEEP_EVERY];
    py_gc_init();
    py_gc_disable();
    for (int round = 0; round < ROUNDS; round++) {
        for (int i = 0; i < CYCLES; i++) {
            PyObject *obj = py_list_new(0);
            if (!obj) return 21;
            py_list_append(obj, obj);
            if (i % KEEP_EVERY == 0) roots[i / KEEP_EVERY] = obj;
            else py_decref(obj);
        }
        if (py_gc_collect() != CYCLES - CYCLES / KEEP_EVERY
            || py_gc_get_count(0) != CYCLES / KEEP_EVERY) return 22;
        for (int i = 0; i < CYCLES / KEEP_EVERY; i++) {
            if (py_list_len(roots[i]) != 1) return 23;
            py_decref(roots[i]);
        }
        if (py_gc_collect() != CYCLES / KEEP_EVERY || py_gc_get_count(0) != 0)
            return 24;
    }
    return 0;
}

/* n separate rings of RING lists, all garbage. No stop may judge more than one
 * piece, no ring may be split between two (its garbage would survive this
 * cycle), and no piece may follow before the last one is judged. */
static int pieces(int n) {
    enum { RING = 3 };
    PyObject **first = calloc((size_t)n, sizeof(*first));
    PyObject **last = calloc((size_t)n, sizeof(*last));
    if (!first || !last) return 40;
    py_gc_init();
    py_gc_disable();
    /* Layer by layer: the members of a ring lie far from each other. */
    for (int i = 0; i < n; i++) first[i] = last[i] = py_list_new(0);
    for (int k = 1; k < RING; k++)
        for (int i = 0; i < n; i++) {
            PyObject *next = py_list_new(0);
            py_list_append(next, last[i]);
            if (last[i] != first[i]) py_decref(last[i]);
            last[i] = next;
        }
    for (int i = 0; i < n; i++) {
        py_list_append(first[i], last[i]);
        py_decref(last[i]);
    }
    if (py_gc_collect() != 0) return 41;
    for (int i = 0; i < n; i++) py_decref(first[i]);
    free(first);
    free(last);
    py_gc_enable();
    if (!pcc_gc_backend0_full_begin()) return 42;
    int64_t total = 0, largest = 0, handed = 0;
    int judged = 0;
    while (pcc_gc_backend0_full_counter(3) != 0) {
        if (pcc_gc_backend0_full_step() != 2) continue;
        int64_t candidates = pcc_gc_backend0_full_counter(2);
        if (pcc_gc_backend0_full_counter(3) != 0
            && (pcc_gc_backend0_full_step() != 1 || pcc_gc_backend0_full_counter(2) != candidates))
            return 43;
        pcc_gc_young_request_set(1);
        int64_t reclaimed = pcc_gc_collect(0);
        pcc_gc_young_request_set(0);
        if (reclaimed != candidates - handed) return 44;
        handed = candidates;
        total += reclaimed;
        if (reclaimed > largest) largest = reclaimed;
        judged++;
    }
    printf("rings %d pieces %d largest %lld stw max %lld us\n", n, judged, (long long)largest,
        (long long)pcc_gc_telemetry(PCC_GC_COUNTER_COLLECTION_STW_MAX_US));
    if (total != (int64_t)n * RING || py_gc_get_count(0) != 0) return 45;
    if (largest >= PIECE_ITEMS + RING || judged != (n * RING + PIECE_ITEMS) / (PIECE_ITEMS + RING - 1)) return 46;
    return pcc_gc_backend0_full_counter(0) != 1;
}

int main(int argc, char **argv) {
    if (argc == 2 && strcmp(argv[1], "continuation-roots") == 0) return continuation_roots();
    if (argc == 2 && strcmp(argv[1], "repeat-exact") == 0) return repeat_exact();
    if (argc == 2 && strcmp(argv[1], "mixed") == 0) return mixed_cycle();
    if (argc != 2 && argc != 3) return 2;
    const char *mode = argc == 3 ? argv[2] : "flat";
    if (strcmp(mode, "pieces") == 0) return pieces(atoi(argv[1]));
    const int grouped = strcmp(mode, "grouped") == 0;
    const int mixed_log = strcmp(mode, "mixed-log") == 0;
    const int racing = strcmp(mode, "racing-young") == 0;
    const int linked_abort = strcmp(mode, "linked-abort") == 0;
    const int linked = linked_abort || strcmp(mode, "linked-racing") == 0;
    const int disabled = strcmp(mode, "disabled") == 0;
    const int abort_sweep = strcmp(mode, "abort-sweep") == 0;
    const int slices = abort_sweep || racing || linked || disabled || strcmp(mode, "sliced") == 0;
    int n = atoi(argv[1]);
    py_gc_init();
    py_gc_disable();
    PyObject *keep = py_list_new(0);
    PyObject *batch = keep;
    for (int i = 0; i < n; i++) {
        if (grouped && i % 256 == 0) {
            batch = py_list_new(0);
            if (batch == 0) return 5;
            py_list_append(keep, batch);
            py_decref(batch);
        }
        PyObject *obj = py_list_new(0);
        if (obj == 0) return 3;
        py_list_append(batch, obj);
        py_decref(obj);
    }
    py_list_append(keep, keep);
    py_gc_collect();
    py_decref(keep);
    py_gc_enable();
    pcc_gc_backend0_full_set_slice_us(slices ? 0 : 200);
    printf("tracked %lld before stw max %lld\n", (long long)py_gc_get_count(0),
        (long long)pcc_gc_telemetry(PCC_GC_COUNTER_COLLECTION_STW_MAX_US));
    if (pcc_gc_backend0_full_begin() == 0) return 4;
    int64_t peak[10] = {0};
    int count = 0;
    int64_t handover = 0;
    int demote_steps = 0;
    int sweep_steps = 0;
    int observed_linked = 0;
    while (pcc_gc_backend0_full_counter(3) != 0 && count < 100000) {
        int64_t phase = pcc_gc_backend0_full_counter(3);
        int64_t before = pcc_gc_telemetry(PCC_GC_COUNTER_COLLECTION_STW_SUM_US);
        pcc_gc_backend0_full_step();
        int64_t delta = pcc_gc_telemetry(PCC_GC_COUNTER_COLLECTION_STW_SUM_US) - before;
        if (phase > 0 && phase < 10 && delta > peak[phase]) peak[phase] = delta;
        if (pcc_gc_backend0_full_counter(3) == 0) handover = delta;
        if (abort_sweep && phase == SWEEP_PHASE && ++sweep_steps == 45) {
            /* Past one complete node block and well into the next one. An
             * explicit full collection must release both representations
             * of the approximate cycle and still see the complete graph. */
            if (pcc_gc_backend0_full_counter(3) != SWEEP_PHASE) return 18;
            if (py_gc_collect() != n + 1 || py_gc_get_count(0) != 0
                || pcc_gc_backend0_full_counter(3) != 0) return 19;
            /* A subsequent allocation and exact cycle may reuse storage. */
            PyObject *next = py_list_new(0);
            if (!next) return 20;
            py_list_append(next, next);
            py_decref(next);
            return py_gc_collect() != 1 || py_gc_get_count(0) != 0;
        }
        if (linked && !observed_linked &&
            pcc_gc_backend0_full_counter(3) == HANDOVER_PHASE &&
            __atomic_load_n(&pcc_gc_full_handover_active, __ATOMIC_ACQUIRE) != 0 &&
            pcc_gc_young_handover_blocks != NULL) {
            void *first = pcc_gc_young_handover_blocks;
            pcc_gc_young_request_set(1);
            int64_t reclaim = py_gc_collect();
            pcc_gc_young_request_set(0);
            if (reclaim != 0 || py_gc_get_count(0) != n + 1 ||
                pcc_gc_young_handover_blocks != first ||
                __atomic_load_n(&pcc_gc_full_handover_active, __ATOMIC_ACQUIRE) == 0)
                return 21;
            observed_linked = 1;
            puts("linked incomplete piece survived young read/reset");
            if (linked_abort) {
                if (py_gc_collect() != n + 1 || py_gc_get_count(0) != 0 ||
                    pcc_gc_backend0_full_counter(3) != 0 ||
                    pcc_gc_young_handover_blocks != NULL ||
                    __atomic_load_n(&pcc_gc_full_handover_active, __ATOMIC_ACQUIRE) != 0)
                    return 22;
                return py_gc_collect() != 0;
            }
        }
        if (phase == HANDOVER_PHASE) {
            demote_steps++;
            if (slices && pcc_gc_backend0_full_counter(3) == HANDOVER_PHASE && demote_steps == 1) {
                if (pcc_gc_backend0_full_counter(2) != 0 || py_gc_get_count(0) != n + 1)
                    return 13;
                if (racing) {
                    /* A young request that raced admission must leave the
                     * incomplete piece alone, and must not fall back to one
                     * stop over the whole heap. */
                    pcc_gc_young_request_set(1);
                    int64_t reclaim = py_gc_collect();
                    pcc_gc_young_request_set(0);
                    if (reclaim != 0 || py_gc_get_count(0) != n + 1
                        || pcc_gc_backend0_full_counter(3) != HANDOVER_PHASE) return 15;
                }
                if (disabled) {
                    py_gc_disable();
                } else if (!racing && !linked) {
                    /* Normal admission should advance without collecting a partial batch. */
                    pcc_gc_full_slice_pending = 0;
                    pcc_gc_backend4_auto_step_pending = 1;
                    pcc_gc_safepoint();
                    if (pcc_gc_backend0_full_counter(3) != HANDOVER_PHASE
                        || py_gc_get_count(0) != n + 1) return 17;
                }
            }
        }
        count++;
    }
    printf("demote steps %d\n", demote_steps);
    if (slices && demote_steps <= 1) return 14;
    if (abort_sweep || linked_abort || (linked && !observed_linked)) return 15;
    if (disabled) {
        if (py_gc_get_count(0) != n + 1) return 16;
        py_gc_enable();
    }
    printf("n %d steps %d completed %lld phase maxima us", n, count,
        (long long)pcc_gc_backend0_full_counter(0));
    for (int p=1; p<10; p++) printf(" %lld", (long long)peak[p]);
    puts("");
    int64_t demoted = pcc_gc_backend0_full_counter(2);
    if (mixed_log) {
        /* This mutator cycle is in the ordinary log, outside the retired
         * full-view blocks. The exact verdict must include both sources. */
        PyObject *fresh = py_list_new(0);
        py_list_append(fresh, fresh);
        py_decref(fresh);
    }
    const int64_t before_reclaim = py_gc_get_count(0);
    int64_t before = pcc_gc_telemetry(PCC_GC_COUNTER_COLLECTION_STW_SUM_US);
    int lost = pcc_gc_young_log_lost;
    pcc_gc_young_request_set(1);
    int64_t reclaimed = pcc_gc_collect(0);
    pcc_gc_young_request_set(0);
    int64_t confirmation = pcc_gc_telemetry(PCC_GC_COUNTER_COLLECTION_STW_SUM_US) - before;
    printf("handover %lld us young confirmation %lld us candidates %lld young log overflow %d reclaimed %lld remainder %lld\n",
        (long long)handover, (long long)confirmation, (long long)demoted, lost,
        (long long)reclaimed, (long long)py_gc_get_count(0));
    const int64_t expected = (int64_t)n + 1 + (grouped ? ((int64_t)n + 255) / 256 : 0);
    if (linked && (pcc_gc_young_handover_blocks != NULL ||
        __atomic_load_n(&pcc_gc_full_handover_active, __ATOMIC_ACQUIRE) != 0 ||
        py_gc_collect() != 0)) return 23;
    return pcc_gc_backend0_full_counter(0) != 1 || demoted != expected
        || lost != 0 || before_reclaim != expected + mixed_log
        || reclaimed != expected + mixed_log || py_gc_get_count(0) != 0;
}
