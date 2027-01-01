/* Bound methods own one or two GC edges. A receiver cycle must remain
 * while a method root exists and retire once that root is removed. */
extern void *py_list_new(long cap);
extern void py_list_append(void *list, void *obj);
extern void *py_tuple_new(long n);
extern void *py_func_new_named(void *entry, void *captures, const char *name);
extern void *py_instance_bind_method(void *method, void *receiver, const char *name);
extern void *py_bound_method_function(void *method);
extern void *py_bound_method_self(void *method);
extern void py_incref(void *p);
extern void py_decref(void *p);
extern long pcc_gc_pointer_is_managed(void *p);
extern long pcc_gc_collect(int reason);
extern long py_err_occurred(void);
extern void py_gc_disable(void);
extern void pcc_gc_frame_enter(void *map, void *slots);
extern void pcc_gc_frame_leave(void *slots);
extern void pcc_gc_store_root_take(void *slot, void *p);
extern void pcc_gc_store_root(void *slot, void *p);

static void *entry(void *captures, void *args) {
    (void)captures;
    py_incref(args);
    return args;
}
static void *c_entry(void *receiver) {
    py_incref(receiver);
    return receiver;
}
static int cycle(void *function, int kind) {
    void *roots[2] = {0, 0}; int map[1] = {2};
    pcc_gc_frame_enter(map, roots);
    pcc_gc_store_root_take(&roots[0], py_list_new(0));
    void *receiver = roots[0];
    if (!receiver) return 10;
    void *callable = kind == 0 ? function : (kind == 1 ? receiver : (void *)c_entry);
    pcc_gc_store_root_take(&roots[1], py_instance_bind_method(callable, receiver, "cycle"));
    void *method = roots[1];
    if (!method) return 11;
    void *same = py_bound_method_self(method);
    if (same != receiver) return 12;
    py_decref(same);
    void *held = py_bound_method_function(method);
    if (held != (kind == 2 ? 0 : callable)) return 13;
    if (held) py_decref(held);
    py_list_append(receiver, method);
    if (py_err_occurred()) return 14;
    pcc_gc_store_root(&roots[0], 0);
    if (pcc_gc_collect(1) < 0 || !pcc_gc_pointer_is_managed(receiver)
        || !pcc_gc_pointer_is_managed(method)) return 15;
    pcc_gc_store_root(&roots[1], 0);
    if (pcc_gc_collect(1) != 2 || pcc_gc_pointer_is_managed(receiver)
        || pcc_gc_pointer_is_managed(method) || py_err_occurred()) return 16;
    pcc_gc_frame_leave(roots);
    return 0;
}
int main(void) {
    py_gc_disable();
    void *roots[2] = {0,0}; int map[1] = {2};
    pcc_gc_frame_enter(map, roots);
    pcc_gc_store_root_take(&roots[0], py_tuple_new(0));
    pcc_gc_store_root_take(&roots[1], py_func_new_named((void *)entry, roots[0], "entry"));
    if (!roots[0] || !roots[1] || pcc_gc_collect(1) < 0) return 1;
    for (int kind = 0; kind < 3; kind++) {
        for (int i = 0; i < 20; ++i) {
            int result = cycle(roots[1], kind);
            if (result) return 20 * kind + result;
        }
        if (!pcc_gc_pointer_is_managed(roots[1])) return 90;
    }
    pcc_gc_store_root(&roots[1],0);
    pcc_gc_store_root(&roots[0],0);
    pcc_gc_frame_leave(roots);
    return pcc_gc_collect(1) < 0;
}
