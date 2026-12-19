"""PyMutex contention in a real extension, both attached and detached.

https://docs.python.org/3/c-api/init.html#c.PyMutex_Lock
"""
import os
from pathlib import Path
import platform
import subprocess
import sys
import sysconfig

import pytest


ROOT = Path(__file__).resolve().parents[2]
EXTENSION = r"""
#include <Python.h>
#include <pthread.h>
#include <unistd.h>

/* Adjacent, independently held mutexes must not share a lock word. */
static struct {
    unsigned char before;
    PyMutex outer;
    PyMutex inner;
    unsigned char after;
} locks;
static int ready, waiting, finished;

static void *owner(void *unused) {
    PyMutex_Lock(&locks.inner);
    __atomic_store_n(&ready, 1, __ATOMIC_RELEASE);
    while (!__atomic_load_n(&waiting, __ATOMIC_ACQUIRE)) usleep(100);
    usleep(30000);
    __atomic_store_n(&finished, 1, __ATOMIC_RELAXED);
    PyMutex_Unlock(&locks.inner);
    return NULL;
}

static int contend(void) {
    pthread_t thread;
    ready = waiting = finished = 0;
    locks.before = 37;
    locks.after = 83;
    if (pthread_create(&thread, NULL, owner, NULL)) return -1;
    PyMutex_Lock(&locks.outer);
    while (!__atomic_load_n(&ready, __ATOMIC_ACQUIRE)) usleep(100);
    __atomic_store_n(&waiting, 1, __ATOMIC_RELEASE);
    PyMutex_Lock(&locks.inner);
    int observed = __atomic_load_n(&finished, __ATOMIC_RELAXED);
    PyMutex_Unlock(&locks.inner);
    PyMutex_Unlock(&locks.outer);
    if (pthread_join(thread, NULL)) return -2;
    if (sizeof(PyMutex) != 1 || locks.before != 37 || locks.after != 83) return -3;
    return observed;
}

static PyObject *check(PyObject *self, PyObject *args) {
    int attached = contend();
    int detached;
    Py_BEGIN_ALLOW_THREADS
    detached = contend();
    Py_END_ALLOW_THREADS
    return PyLong_FromLong(10 * attached + detached);
}

static PyMethodDef methods[] = {
    {"check", check, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "mutexprobe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_mutexprobe(void) { return PyModule_Create(&module); }
"""
PROGRAM = "import mutexprobe\nprint(mutexprobe.check())\nprint(mutexprobe.check())\n"


def run_probe(command, cwd):
    run = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (0, "11\n11\n", "")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" and sys.version_info >= (3, 13)
                      else "requires pthreads and CPython PyMutex")
def test_cpython_mutex_reference(tmp_path):
    source = tmp_path / "mutexprobe.c"
    source.write_text(EXTENSION)
    command = [os.environ.get("CC", "cc"), "-shared", "-fPIC", "-pthread",
               "-I" + sysconfig.get_paths()["include"], str(source), "-o", str(tmp_path / "mutexprobe.so")]
    if sys.platform == "darwin":
        command.extend(["-undefined", "dynamic_lookup"])
    subprocess.run(command, check=True, timeout=30)
    run_probe([sys.executable, "-c", PROGRAM], tmp_path)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if sys.platform == "darwin" and platform.machine() == "arm64"
                      else "requires owned Darwin arm64 shared libraries")
def test_owned_mutex_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc import build
    from pcc.backend.macho_exec import _external_symbol_state
    from pcc.backend.macho_shared import link_shared_library
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "mutexprobe.c"
    source.write_text(EXTENSION)
    artifact = build(source, kind="object", backend="self", use_compile_cache=False,
                     out_dir=tmp_path / "obj", include_dirs=[
                         ROOT / "utils/fake_libc_include", ROOT / "pcc/runtime/include"])
    objects = [Path(artifact.output_path).read_bytes()]
    _, imports = _external_symbol_state(objects)
    capi = set(Path(str(pcc_runtime_archive) + ".capi_syms").read_text().splitlines())
    assert {"_PyMutex_Lock", "_PyMutex_Unlock"} <= imports & capi
    site = tmp_path / "site"
    site.mkdir()
    (site / "mutexprobe.so").write_bytes(link_shared_library(
        objects, target="arm64-apple-darwin", identity="mutexprobe",
        host_import_symbols=sorted(imports & capi), export_symbols=["_PyInit_mutexprobe"]))
    main, binary = tmp_path / "main.py", tmp_path / "main"
    main.write_text(PROGRAM)
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run_probe([str(binary)], tmp_path)
