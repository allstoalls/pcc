#include "py_runtime.h"
#include <stdio.h>
#include <stdlib.h>
extern int64_t pcc_thread_start(void **, void *(*)(void *), void *);
extern int64_t pcc_thread_join(void *, void **);
struct Context { PyObject *destination; int split; int status; };
static void *copy_worker(void *payload) {
    struct Context *ctx = payload;
    PyObject *source = NULL;
    int32_t map[] = {1};
    pcc_gc_frame_enter_lifo(map, &source);
    source = py_list_new(0);
    if (!source) return NULL;
    int64_t initial = pcc_refcount_load(source);
    int64_t token;
    if (ctx->split) {
        int64_t plan[64] = {0};
        pcc_py_gc_minor_graph_lock();
        token = pcc_gc_root_copy_lease_prepare_locked(&ctx->destination, &source, 0, plan);
        pcc_py_gc_minor_graph_unlock();
        pcc_gc_root_copy_lease_finish(plan);
    } else {
        token = pcc_gc_root_copy_lease(&ctx->destination, &source);
    }
    ctx->status = token == 0 && ctx->destination == source && pcc_refcount_load(source) == initial + 1;
    pcc_gc_store_root(&source, NULL);
    pcc_gc_frame_leave_lifo(&source);
    return NULL;
}
int main(int argc, char **argv) {
    if (argc != 2) return 1;
    struct Context *context = calloc(1, sizeof(struct Context));
    if (!context) return 2;
    context->split = atoi(argv[1]);
    void *thread = NULL;
    if (pcc_thread_start(&thread, copy_worker, context) != 0) return 3;
    if (pcc_thread_join(thread, NULL) != 0 || !context->status) return 4;
    py_gc_collect();
    if (py_list_len(context->destination) != 0 || pcc_refcount_load(context->destination) != 1) return 5;
    pcc_gc_store_root(&context->destination, NULL);
    free(context);
    puts("ROOT_COPY_DESTINATION_OK");
    return 0;
}
