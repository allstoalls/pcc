"""Competing PyModule_Create calls preserve each module's state and GC root.

https://docs.python.org/3/c-api/module.html#c.PyModule_GetState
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
#endif

extern void pcc_capi_state_attach_module(PyObject *);
extern void pcc_capi_visit_extension_module_state_roots(void (*)(PyObject *, void *), void *);
extern int64_t py_gc_collect(void);

#define LANES 4
#define COUNT 257
static PyModuleDef defs[COUNT];
static PyObject *modules[COUNT];
static int seen[COUNT];

static int create(int i) {
    PyModuleDef *def = &defs[i];
    def->m_name = "state_owner";
    def->m_size = sizeof(int);
    PyObject *module = PyModule_Create(def);
    if (module == NULL || PyModule_GetDef(module) != def) return 1;
    int *state = PyModule_GetState(module);
    if (!state || *state != 0) return 2;
    *state = i + 1;
    if (PyState_FindModule(def) != NULL) return 3;
    pcc_capi_state_attach_module(module);
    if (PyState_FindModule(def) != module) return 4;
    modules[i] = module;
    return 0;
}

static void *publish(void *arg) {
    PyGILState_STATE attached = PyGILState_Ensure();
    int error = 0;
    for (int i = 1 + (int)(intptr_t)arg; i < COUNT && !error; i += LANES)
        error = create(i);
    PyGILState_Release(attached);
    return (void *)(intptr_t)error;
}

static void visit(PyObject *module, void *unused) {
    for (int i = 0; i < COUNT; ++i)
        if (modules[i] == module) seen[i]++;
}

int main(void) {
    /* Initialize the module class before starting the publishers. */
    if (create(0)) return 5;
#ifndef _WIN32
    pthread_t workers[LANES];
    for (int i = 0; i < LANES; ++i)
        if (pthread_create(&workers[i], NULL, publish, (void *)(intptr_t)i)) return 6;
    PyThreadState *saved = PyEval_SaveThread();
    for (int i = 0; i < LANES; ++i) {
        void *result = NULL;
        if (pthread_join(workers[i], &result)) return 7;
        if (result) return 10 + (int)(intptr_t)result;
    }
    PyEval_RestoreThread(saved);
#else
    for (int i = 0; i < LANES; ++i)
        if (publish((void *)(intptr_t)i)) return 15;
#endif
    if (py_gc_collect() < 0) return 16;
    pcc_capi_visit_extension_module_state_roots(visit, NULL);
    for (int i = 0; i < COUNT; ++i) {
        if (seen[i] != 1 || PyState_FindModule(&defs[i]) != modules[i]) return 17;
        if (PyModule_GetDef(modules[i]) != &defs[i]) return 18;
        int *state = PyModule_GetState(modules[i]);
        if (state == NULL || *state != i + 1) return 19;
    }
    puts("module states ok");
    return 0;
}
"""


def test_native_module_state_publication(tmp_path, pcc_runtime_archive):
    source = tmp_path / "states.c"
    source.write_text(SOURCE)
    binary = compile_owned_c_with_runtime(source, tmp_path / "states", runtime_archive=pcc_runtime_archive)
    for mode in ("0", "2"):
        env = dict(os.environ, PATH="/nonexistent", PCC_GC_REFCOUNT_PROVENANCE_PROBE=mode)
        run = subprocess.run([str(binary)], env=env, capture_output=True, text=True, timeout=40)
        assert (run.returncode, run.stdout, run.stderr) == (0, "module states ok\n", ""), mode
