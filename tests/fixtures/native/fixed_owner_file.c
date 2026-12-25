/* Actual native acyclic file ownership. No fake file object or manual GC tracking. */
#include "py_runtime.h"
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

extern void *py_class_new(const char *, void **, int, const char **, int);
extern PyObject *py_instance_new(void *);
extern void pcc_gc_scheduler_root_register(PyObject **);
extern void pcc_gc_scheduler_root_unregister(PyObject **);
extern void pcc_gc_store_root(PyObject **, PyObject *);
extern int64_t pcc_gc_visit_object_slots(void *, void *, void *);
extern int64_t pcc_gc_object_slots_visit_fixed_owner_slots(void *, void *, void *);

static PyObject *weak;
static int descriptor;
static int tracked_before;
static int tracked_after;
static unsigned char *visiting;
static PyObject *lower_seen, *dict_seen;
static int bad, visited;
static void visitor(void *slot, int64_t role, void *context) {
    (void)context;
    if (role != 1) bad++;
    if (visited == 0 && slot == visiting + 56) lower_seen = *(PyObject **)slot;
    else if (visited == 1 && slot == visiting + 64) dict_seen = *(PyObject **)slot;
    else bad++;
    visited++;
}

static int make_file(void) {
    PyObject *name = py_str_new("owned-file-probe.txt", 20);
    PyObject *mode = py_str_new("w+", 2);
    if (!name || !mode) return 2;
    PyObject *file = py_file_open(name, mode);
    py_decref(name); py_decref(mode);
    if (!file || py_err_occurred()) return 3;
    tracked_before = py_gc_is_tracked(file);
    PyObject *lower = py_file_getattr(file, "buffer");
    PyObject *fd = py_file_fileno(file);
    int overflow = 0;
    if (!lower || !fd) return 4;
    descriptor = (int)py_int_to_i64(fd, &overflow);
    py_decref(fd);
    if (overflow || descriptor < 0 || fcntl(descriptor, F_GETFD) < 0) return 5;
    void *cls = py_class_new("FixedFilePayload", 0, 0, 0, 0);
    if (!cls) return 6;
    PyObject *payload = py_instance_new(cls);
    if (!payload || py_obj_setattr(file, "note", payload) != 0) return 7;
    PyObject *attrs = py_file_getattr(file, "__dict__");
    PyObject *note = py_file_getattr(file, "note");
    if (!attrs || note != payload) return 8;
    py_decref(note);
    tracked_after = py_gc_is_tracked(file);
    visiting = (unsigned char *)file;
    visited = 0;
    if (pcc_gc_visit_object_slots(file, visitor, 0) != 1 || visited != 2 || bad
            || lower_seen != lower || dict_seen != attrs) return 9;
    visited = 0;
    if (pcc_gc_object_slots_visit_fixed_owner_slots(file, visitor, 0) != 1 || visited != 2 || bad
            || lower_seen != lower || dict_seen != attrs) return 10;
    /* The independent owners returned by __dict__ and buffer must not mask
       the file's ownership or keep its cycle reachable after the factory. */
    visiting = 0; lower_seen = 0; dict_seen = 0;
    py_decref(attrs); py_decref(lower);
    PyObject *ref = py_weakref_new(payload, 0);
    if (!ref) return 11;
    pcc_gc_store_root(&weak, ref);
    py_decref(ref);
    py_decref(payload);
    py_decref(file);
    py_decref((PyObject *)cls);
    return py_err_occurred() ? 13 : 0;
}

static int clear_dead_stack(void) {
    volatile int64_t words[4096];
    for (int i = 0; i < 4096; ++i) words[i] = 0;
    return (int)words[0];
}

int main(int argc, char **argv) {
    if (argc != 2) return 1;
    if (strcmp(argv[1], "acyclic") != 0) return 1;
    py_gc_disable();
    pcc_gc_scheduler_root_register(&weak);
    int status = make_file();
    if (status) return status;
    if (clear_dead_stack()) return 14;
    /* Acyclic destruction must have released the payload and descriptor. */
    py_gc_collect();
    errno = 0;
    int closed = fcntl(descriptor, F_GETFD) < 0 && errno == EBADF;
    PyObject *remaining = py_weakref_call(weak);
    if (!remaining) return 15;
    int gone = remaining == py_None;
    py_decref(remaining);
    printf("acyclic slots=2 tracked_before=%d tracked_after=%d payload_gone=%d descriptor_closed=%d\n",
           tracked_before,tracked_after,gone,closed);
    pcc_gc_store_root(&weak, 0);
    pcc_gc_scheduler_root_unregister(&weak);
    return py_err_occurred() ? 16 : 0;
}
