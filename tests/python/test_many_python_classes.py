"""Ordinary classes retain type identity beyond the compact tag range.

https://docs.python.org/3.15/reference/datamodel.html#custom-classes
https://docs.python.org/3.15/c-api/structures.html#c.Py_TYPE
"""

import subprocess
import sys

from tests.owned_c_execution import compile_owned_c_with_runtime


PROGRAM = """
import gc


def make():
    class Row:
        pass
    return Row


def exercise():
    first = make()
    for i in range(65536):
        temporary = make()
    left, right = make(), make()

    class Child(left):
        def read(self):
            return self.value

    item = Child()
    item.value = 37
    gc.collect()
    print(type(item) is Child, item.read(), issubclass(Child, left), isinstance(item, left))
    print(first is not temporary, left is not right, type(right()) is right)
    print(isinstance(item, right), isinstance(left(), first), isinstance(right(), left))
    try:
        raise RuntimeError("still works")
    except RuntimeError as exc:
        print(str(exc))


exercise()
"""


def test_many_classes_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "classes.py"
    binary = tmp_path / "classes"
    source.write_text(PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, "-I", "-S", str(source)], check=True,
                               capture_output=True, timeout=40)
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, timeout=40)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, reference.stdout, reference.stderr)


C_PROGRAM = r"""
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern PyClassObject *py_class_new(const char *, PyClassObject **, int32_t, const char **, int32_t);
extern PyObject *py_instance_new(PyClassObject *);
extern void *pcc_capi_type(PyObject *);
extern void *pcc_capi_class_to_type(PyClassObject *);
extern PyClassObject *pcc_capi_class_type_owner(void *);
extern int64_t pcc_capi_is_type_object_value(void *);
extern int PyType_IsSubtype(void *, void *);

int main(void) {
    PyClassObject *first = py_class_new("First", NULL, 0, NULL, 0);
    if (!first) return 1;
    void *original = pcc_capi_class_to_type(first);
    int32_t tag;
    do { tag = py_subs_alloc_user_tag(); } while (tag >= 0);
    if (tag != -1 || py_subs_alloc_user_tag() != -1) return 2;
    PyClassObject *base = py_class_new("Base", NULL, 0, NULL, 0);
    if (!base) return 3;
    PyClassObject *child = py_class_new("Child", &base, 1, NULL, 0);
    if (!child) return 4;
    PyObject *a = py_instance_new(base);
    PyObject *b = py_instance_new(child);
    if (!a || !b) return 5;
    void *y = pcc_capi_type(b);
    void *x = pcc_capi_type(a);
    if (!x || !y || x == y || x == original || y == original) return 6;
    if (x != pcc_capi_class_to_type(base) || y != pcc_capi_class_to_type(child)) return 7;
    if (pcc_capi_class_type_owner(x) != base || pcc_capi_class_type_owner(y) != child) return 8;
    if (!PyType_IsSubtype(y, x) || PyType_IsSubtype(x, y)) return 9;
    if (pcc_capi_is_type_object_value((char *)y + 8)) return 10;
    py_decref(a);
    py_decref(b);
    py_decref((PyObject *)child);
    py_decref((PyObject *)base);
    py_decref((PyObject *)first);
    py_gc_collect();
    if (pcc_capi_class_type_owner(x) != base || pcc_capi_class_type_owner(y) != child) return 11;
    if (pcc_capi_class_type_owner(original) != first || py_err_occurred()) return 12;
    puts("ok");
    return 0;
}
"""


def test_exhausted_tags_keep_separate_c_types(tmp_path, pcc_runtime_archive):
    source = tmp_path / "class_identity.c"
    source.write_text(C_PROGRAM)
    binary = compile_owned_c_with_runtime(source, tmp_path / "class_identity", runtime_archive=pcc_runtime_archive)
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, "ok\n", "")
