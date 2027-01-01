"""Objects that frames point to without a count, used as compiled code does."""
import pytest

from tests.python.gc_proof_witness import NATIVE_PROOF_UNAVAILABLE, run_witness

HEAD = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <string.h>
extern char *pcc_rt_deferred_alloc(const void *, int64_t, int64_t);
extern char *pcc_rt_deferred_owner(int64_t);
extern void pcc_rt_deferred_store(void *, int64_t);
extern void pcc_rt_deferred_watch(void *, int64_t);
extern void pcc_rt_deferred_on_notice(void *);
extern void pcc_rt_deferred_move(const void *, void *, const void *, int64_t);
extern void pcc_rt_deferred_clear(const void *, void *, int64_t);
extern int64_t pcc_deferred_frames, pcc_deferred_frames_end;
extern int64_t pcc_rt_deferred_settle(void *, int64_t, int64_t);
extern int64_t pcc_deferred_objects, pcc_deferred_objects_freed, pcc_deferred_allocated, pcc_deferred_freed;
extern int64_t pcc_deferred_list_count;
/* {next, number, other}, and bytes. */
static const int64_t node[] = {3, 32, 24, 3, 0, 0, 5};
static const int64_t bytes[] = {3, 32, 1, 0, 0, 0, 0};
struct Node { struct Node *next; int64_t number; char *other; };
#define LIVE (pcc_deferred_objects - pcc_deferred_objects_freed)
#define CHECK(condition) if (!(condition)) { printf("line %d: %s, %d live, %d listed\n", __LINE__, #condition, \
    (int)LIVE, (int)pcc_deferred_list_count); return 1; }
static struct Node *make(int64_t count) { char *o = pcc_rt_deferred_alloc(node, count, 1); return o ? (void *)(o + 32) : 0; }
static void set(void *slot, const void *value) { pcc_rt_deferred_store(slot, (int64_t)value); }
static int64_t settle(void *from, void *to, int cycles) {
    void *range[2] = {from, to};
    return pcc_rt_deferred_settle(range, 1, cycles);
}
'''

LIFE = HEAD + r'''
static struct Node *global;
int main(void) {
    void *frame[4] = {0};
    py_gc_init();
    /* What nothing refers to goes; what a frame refers to, also into its middle, stays. */
    frame[1] = &make(1)->other;
    make(1);
    CHECK(LIVE == 2 && settle(frame, frame + 4, 0) == 1 && LIVE == 1);
    CHECK(pcc_rt_deferred_owner((int64_t)frame[1]) + 32 + 16 == (char *)frame[1]);
    /* A chain from a global: only its memory counts, and it goes as a whole. */
    frame[1] = 0;
    set(&global, make(1));
    struct Node *last = global;
    for (int i = 0; i < 99; i++) { struct Node *more = make(1); more->number = i; set(&last->next, more); last = more; }
    CHECK(settle(frame, frame + 4, 0) == 0 && LIVE == 100);
    frame[0] = last;  /* Alive in a frame after the chain. */
    set(&global, 0);
    CHECK(settle(frame, frame + 4, 0) == 1 && LIVE == 1 && last->number == 98);
    /* The frame's object goes to memory, leaves the list, and goes at the last store. */
    set(&global, &last->other);
    frame[0] = 0;
    CHECK(settle(frame, frame + 4, 0) == 0 && LIVE == 1);
    set(&global, &last->number);
    CHECK(settle(frame, frame + 4, 0) == 0 && LIVE == 1);
    set(&global, 0);
    CHECK(settle(frame, frame + 4, 0) == 0 && LIVE == 0);
    /* Words that are no pointers of ours are left alone. */
    frame[0] = (void *)node; frame[1] = frame; frame[2] = (void *)1234567;
    set(&frame[3], node);
    CHECK(frame[3] == node && settle(frame, frame + 4, 0) == 0);
    /* Large objects, their last byte, and their addresses afterwards. */
    for (int round = 0; round < 3; round++) {
        char *large = pcc_rt_deferred_alloc(bytes, 3000001, 1) + 32;
        CHECK(large[0] == 0 && large[3000000] == 0);
        frame[0] = large + 3000000; frame[1] = frame[2] = frame[3] = 0;
        CHECK(settle(frame, frame + 4, 0) == 1 && LIVE == 1 && pcc_rt_deferred_owner((int64_t)large + 1999999) == large - 32);
        frame[0] = 0;
        CHECK(settle(frame, frame + 4, 0) == 0 && LIVE == 0 && !pcc_rt_deferred_owner((int64_t)large + 1999999));
    }
    /* A large array of pointers counts for each of its elements. */
    struct Node *array = make(5000);
    frame[0] = array;
    for (int i = 0; i < 5000; i++) set(&array[i].other, make(1));
    CHECK(settle(frame, frame + 4, 0) == 1 && LIVE == 5001);
    set(&array[4999].other, 0);
    CHECK(settle(frame, frame + 4, 0) == 1 && LIVE == 5000);
    frame[0] = array[2500].other;
    CHECK(settle(frame, frame + 4, 0) == 1 && LIVE == 1);
    frame[0] = 0;
    settle(frame, frame + 4, 0);
    CHECK(LIVE == 0 && pcc_deferred_allocated == pcc_deferred_freed);
    /* Moves count for each pointer, also where the two places overlap. */
    struct Node *from = make(6), *to = make(9);
    frame[0] = from; frame[1] = to;
    for (int i = 0; i < 6; i++) { set(&from[i].next, make(1)); from[i].number = (int64_t)from; }
    pcc_rt_deferred_move(node, to, from, 6);
    pcc_rt_deferred_move(node, to + 2, to, 6);
    CHECK(to[7].next == from[5].next && to[1].next == from[1].next && to[7].number == (int64_t)from);
    frame[0] = 0;
    CHECK(settle(frame, frame + 4, 0) == 1 && LIVE == 1 + 6);
    pcc_rt_deferred_clear(node, to, 3);
    CHECK(settle(frame, frame + 4, 0) == 1 && LIVE == 1 + 5 && !to[2].next);
    pcc_rt_deferred_clear(node, to + 3, 6);
    frame[1] = 0;
    settle(frame, frame + 4, 0);
    CHECK(LIVE == 0);
    /* What is written to a stack does not count. */
    pcc_deferred_frames = (int64_t)frame; pcc_deferred_frames_end = (int64_t)(frame + 4);
    set(&frame[1], make(1));
    struct Node copy = {make(1), 0, 0};
    pcc_rt_deferred_move(node, frame + 1, &copy, 1);
    CHECK(settle(frame, frame + 4, 0) == 1 && LIVE == 1);
    pcc_rt_deferred_clear(node, frame + 1, 1);
    CHECK(settle(frame, frame + 4, 0) == 0 && LIVE == 0);
    puts("every object went when its last reference did");
    return 42;
}
'''

CYCLES = HEAD + r'''
static int asked, keep;
static int64_t notice(void *o) { asked++; return keep; }
static struct Node *ring(int length) {
    struct Node *first = make(1), *last = first;
    for (int i = 1; i < length; i++) { struct Node *more = make(1); set(&last->next, more); last = more; }
    set(&last->next, &first->number);
    return first;
}
int main(void) {
    void *frame[4] = {0};
    static struct Node *global;
    py_gc_init();
    /* An object's pointer to itself keeps nothing, wherever in it that points. */
    for (int i = 0; i < 9; i++) ring(1);
    struct Node *self = make(1);
    set(&global, self); set(&self->next, &self->other); set(&self->other, self);
    CHECK(settle(frame, frame + 4, 0) == 0 && LIVE == 1);
    set(&self->next, 0);
    pcc_rt_deferred_move(node, self, self, 1);
    CHECK(settle(frame, frame + 4, 0) == 0 && LIVE == 1);
    set(&global, 0);
    CHECK(settle(frame, frame + 4, 0) == 0 && LIVE == 0);
    /* Counts alone keep a ring; the collector frees it, and only it. */
    for (int i = 0; i < 50; i++) ring(2 + i % 6);
    set(&global, ring(3));
    frame[2] = ring(5);
    struct Node *held = make(1);
    frame[3] = held;
    struct Node *from = ring(2);
    set(&from->other, held);   /* Garbage refers to what a frame holds. */
    from = ring(4);
    set(&from->other, make(1));  /* And to what only it refers to. */
    int before = LIVE;
    CHECK(settle(frame, frame + 4, 0) >= 2 && LIVE == before);
    CHECK(settle(frame, frame + 4, 1) == 2 && LIVE == 3 + 5 + 1);
    CHECK(held->next == 0 && pcc_rt_deferred_owner((int64_t)held) == (char *)held - 32);
    CHECK(global->next->next->next == (void *)&global->number);
    frame[2] = frame[3] = 0;
    settle(frame, frame + 4, 0);
    CHECK(LIVE == 3 + 5);
    settle(frame, frame + 4, 1);
    CHECK(LIVE == 3);
    set(&global, 0);
    settle(frame, frame + 4, 1);
    CHECK(LIVE == 0);
    /* The language hears of a watched object before it goes. */
    pcc_rt_deferred_on_notice(notice);
    struct Node *watched = make(1);
    pcc_rt_deferred_watch((char *)watched - 32, 1);
    frame[0] = watched;
    CHECK(settle(frame, frame + 4, 1) == 1 && asked == 0);
    frame[0] = 0; keep = 1;
    CHECK(settle(frame, frame + 4, 0) == 1 && asked == 1 && LIVE == 1);
    set(&global, watched);
    CHECK(settle(frame, frame + 4, 1) == 0 && asked == 1 && LIVE == 1);
    set(&global, 0); keep = 0;
    CHECK(settle(frame, frame + 4, 0) == 0 && asked == 2 && LIVE == 0);
    puts("the collector took the rings and nothing else");
    return 42;
}
'''


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NATIVE_PROOF_UNAVAILABLE)
@pytest.mark.parametrize("name,source,output", [
    ("life", LIFE, b"every object went when its last reference did\n"),
    ("cycles", CYCLES, b"the collector took the rings and nothing else\n"),
], ids=["life", "cycles"])
def test_objects_without_counts_from_frames(tmp_path, pcc_runtime_archive, name, source, output):
    assert run_witness(tmp_path, "deferred-counts-" + name, source, pcc_runtime_archive) == output
