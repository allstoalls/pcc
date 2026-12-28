"""An extension type's exact address survives collisions, chunk growth and concurrent publication.

The address query is also a provenance predicate. Its input may have no
object header. Only the type being registered is a trusted PyTypeObject.
https://docs.python.org/3.15/c-api/type.html#c.PyType_Check
"""
import os
import subprocess

from tests.owned_c_execution import compile_owned_c_with_runtime


SOURCE = r"""
#include <Python.h>
#include <stdint.h>
#include <stdio.h>
#ifndef _WIN32
#include <pthread.h>
#include <unistd.h>
#endif

extern int pcc_capi_cext_tag_for(PyTypeObject *);
extern void *pcc_capi_cext_type_at(int64_t);
extern void *pcc_capi_cext_type_slot(int64_t);
extern void *pcc_capi_cext_type_module_slot(int64_t);
extern int64_t pcc_capi_is_type_object_value(void *);

#define TYPES 4101
static PyTypeObject types[TYPES];
static PyTypeObject other;
static int boundary;

static int visit(int i) {
    int tag = pcc_capi_cext_tag_for(&types[i]);
    if (tag < PY_TYPE_CEXT_TAG_BASE || tag != pcc_capi_cext_tag_for(&types[i])) return 1;
    if (pcc_capi_cext_type_at(tag - PY_TYPE_CEXT_TAG_BASE) != &types[i]) return 2;
    if (!pcc_capi_is_type_object_value(&types[i])) return 3;
    if (pcc_capi_is_type_object_value((char *)&types[i] + 8)) return 4;
    if (pcc_capi_is_type_object_value(&other)) return 5;
    return 0;
}

#ifndef _WIN32
static int ready[4], start_workers;

static void *worker(void *arg) {
    int id = (int)(intptr_t)arg;
    /* Wait while detached. All contenders reach the gate before any
       publishes the first key of the next chunk. */
    __atomic_store_n(&ready[id], 1, __ATOMIC_RELEASE);
    while (!__atomic_load_n(&start_workers, __ATOMIC_ACQUIRE)) usleep(100);
    PyGILState_STATE state = PyGILState_Ensure();
    int error = visit(boundary);
    int first = boundary + 1;
    for (int i = first; i < TYPES && error == 0; ++i) {
        int index = first + (i - first + id * 113) % (TYPES - first);
        error = visit(index);
        /* Reading the old key must not call the writer to repair it. */
        if ((i & 63) == 0 && !pcc_capi_is_type_object_value(&types[0])) error = 6;
    }
    PyGILState_Release(state);
    return (void *)(intptr_t)error;
}
#endif

int main(void) {
    if (!pcc_capi_is_type_object_value(&PyLong_Type)) return 10;
    if (pcc_capi_is_type_object_value(NULL) || pcc_capi_is_type_object_value((void *)8)) return 11;
    if (pcc_capi_is_type_object_value(&types[0]) || visit(0)) return 30;
    int start = types[0].tp_version_tag - PY_TYPE_CEXT_TAG_BASE;
    boundary = 1024 - (start & 1023);
    for (int i = 1; i < boundary; ++i) {
        if (pcc_capi_is_type_object_value(&types[i])) return 12;
        if (visit(i)) return 13;
    }
#ifndef _WIN32
    if (pcc_capi_cext_type_at(start + boundary) != NULL) return 31;
    pthread_t workers[4];
    for (int i = 0; i < 4; ++i) {
        if (pthread_create(&workers[i], NULL, worker, (void *)(intptr_t)i)) return 14;
    }
    PyThreadState *saved = PyEval_SaveThread();
    for (int i = 0; i < 4; ++i) {
        while (!__atomic_load_n(&ready[i], __ATOMIC_ACQUIRE)) usleep(100);
    }
    __atomic_store_n(&start_workers, 1, __ATOMIC_RELEASE);
    for (int i = 0; i < 4; ++i) {
        void *result = NULL;
        if (pthread_join(workers[i], &result) || result) return 15 + (int)(intptr_t)result;
    }
    PyEval_RestoreThread(saved);
#else
    for (int i = boundary; i < TYPES; ++i) if (visit(i)) return 21;
#endif
    /* More keys than buckets forces collisions. A second pass must not
       repair missing entries or consume a second tag for any address. */
    if (types[boundary].tp_version_tag != PY_TYPE_CEXT_TAG_BASE + start + boundary) return 32;
    for (int i = 0; i < TYPES; ++i) {
        if (!pcc_capi_is_type_object_value(&types[i])) return 22;
        int tag = types[i].tp_version_tag;
        if (tag != pcc_capi_cext_tag_for(&types[i])) return 23;
        if (pcc_capi_cext_type_at(tag - PY_TYPE_CEXT_TAG_BASE) != &types[i]) return 24;
    }
    /* Each published chunk holds 1024 independent keys, 1024 links
       and a separate array of module slots. Check the native ABI after
       the writers finish without modifying any of the published words. */
    for (int i = start; i < start + TYPES; ++i) {
        int first = i - (i & 1023);
        uintptr_t keys = (uintptr_t)pcc_capi_cext_type_slot(first);
        uintptr_t modules = (uintptr_t)pcc_capi_cext_type_module_slot(first);
        if (!keys || !modules) return 33;
        if (keys < modules + 8192 && modules < keys + 16384) return 34;
        if ((uintptr_t)pcc_capi_cext_type_slot(i) != keys + (i - first) * 8) return 35;
        if ((uintptr_t)pcc_capi_cext_type_module_slot(i) != modules + (i - first) * 8) return 36;
    }
    if (pcc_capi_cext_type_slot(-1) || pcc_capi_cext_type_slot(262144)) return 37;
    if (pcc_capi_cext_type_module_slot(-1) || pcc_capi_cext_type_module_slot(262144)) return 38;
    if (pcc_capi_cext_type_at(start + TYPES) != NULL) return 25;
    if (pcc_capi_is_type_object_value((void *)8)) return 26;
    if (pcc_capi_is_type_object_value(&other)) return 27;
    if (pcc_capi_cext_tag_for(&other) != PY_TYPE_CEXT_TAG_BASE + start + TYPES) return 28;
    if (!pcc_capi_is_type_object_value(&other)) return 29;
    puts("registry ok");
    return 0;
}
"""


def test_registered_tag_excludes_adjacent_padding():
    """A zero uint32_t tag still requires setup, even with nonzero padding."""
    from tests.python.runtime_body_model import RUNTIME, load_functions

    image = bytearray(416)
    image[396:400] = b"\xff" * 4
    calls = []

    def read_tag(ptr, offset, order):
        assert ptr is image and (offset, order) == (392, "acquire")
        return int.from_bytes(ptr[offset:offset + 4], "little")

    def register(ptr):
        assert ptr is image
        calls.append("register")
        image[392:396] = (1000).to_bytes(4, "little")
        return 1000

    namespace = dict(
        global_addr=lambda _: image, cstr=str, function_addr=str, _fill_methods=lambda: None,
        store_i64=lambda *args: None, store_ptr=lambda *args: None,
        atomic_load_i32=read_tag,
        load_i64=lambda ptr, offset: int.from_bytes(ptr[offset:offset + 8], "little"),
        pcc_capi_cext_tag_for=register, PyType_Ready=lambda _: calls.append("ready"),
    )
    load_functions(RUNTIME / "py_capi_seqiter_runtime.py", {"_seqiter_type"}, namespace)
    assert namespace["_seqiter_type"]() is image
    assert calls == ["register", "ready"]
    assert namespace["_seqiter_type"]() is image
    assert calls == ["register", "ready"]
    assert image[396:400] == b"\xff" * 4


def test_contextvar_uses_the_python_class_without_a_second_type_registration():
    from tests.python.runtime_body_model import RUNTIME, load_functions

    cls = object()
    cache = {}
    lookups, released = [], []

    def attribute(module, name):
        lookups.append((module, name))
        return cls

    namespace = dict(
        cstr=str, ptr_is_null=lambda value: value is None,
        global_load_ptr=cache.get, global_store_ptr=cache.__setitem__,
        py_linked_module_import=lambda name: name, PyObject_GetAttrString=attribute,
        py_decref=released.append,
    )
    load_functions(RUNTIME / "py_capi_contextvar_runtime.py", {"_contextvar_class"}, namespace)
    assert namespace["_contextvar_class"]() is cls
    assert namespace["_contextvar_class"]() is cls
    assert lookups == [("_contextvars", "ContextVar")]
    assert released == ["_contextvars"]


def test_exact_extension_type_membership_on_growing_registry(tmp_path, pcc_runtime_archive):
    source = tmp_path / "registry.c"
    source.write_text(SOURCE)
    binary = compile_owned_c_with_runtime(source, tmp_path / "registry", runtime_archive=pcc_runtime_archive)
    for mode in ("0", "2"):
        env = dict(os.environ, PCC_GC_REFCOUNT_PROVENANCE_PROBE=mode, PATH="/nonexistent")
        run = subprocess.run([str(binary)], env=env, capture_output=True, text=True, timeout=40)
        assert (run.returncode, run.stdout, run.stderr) == (0, "registry ok\n", ""), mode
