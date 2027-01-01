"""pcc-native CPython extension loading under strict no-libpython.

On macOS arm64 and Linux pcc's own linker makes every program here. It exports
the C API that an extension calls back. A Linux program also exports its C
library, so the extensions that the host compiler builds here use that one. An
x86_64 Mac still uses the platform linker (``PCC_SELF_LINK=cc``), because the
owned link of these programs is not checked there.
"""

from __future__ import annotations

import os
import platform
import subprocess
import sys
from pathlib import Path

import pytest

from pcc1_gate import repo_root
from scripts.verify_nolibpython import linked_libraries

REPO = repo_root()
if not (REPO / "pcc/include/python/Python.h").exists():
    REPO = REPO / "pcc"

pytestmark = pytest.mark.pcc_gate(platforms=("darwin", "linux"))

_SELF_LINK = "cc" if sys.platform == "darwin" and platform.machine() != "arm64" else "pcc"


def _compile_extension(tmp_path: Path, module_name: str, source: str) -> Path:
    site = tmp_path / "site"
    site.mkdir(exist_ok=True)
    src = tmp_path / f"{module_name}.c"
    src.write_text(source, encoding="utf-8")
    return _compile_extension_source(tmp_path, module_name, src)


def _compile_extension_source(tmp_path: Path, module_name: str, source: Path) -> Path:
    site = tmp_path / "site"
    site.mkdir(exist_ok=True)
    out = site / f"{module_name}.so"
    cmd = [
        os.environ.get("CC", "cc"),
        "-shared",
        "-fPIC",
        "-I",
        str(REPO / "pcc/include/python"),
        "-I",
        str(REPO / "pcc" / "runtime" / "include"),
        str(source),
        "-o",
        str(out),
    ]
    if sys.platform == "darwin":
        cmd.extend(["-undefined", "dynamic_lookup"])
    elif sys.platform == "linux":
        # These fixtures import C/C-API symbols from the PCC executable.
        # GCC's default shared link may insert host CRT / ld-linux
        # dependencies even though every needed symbol is PCC-owned.
        # Do not change the runtime loader's refusal of foreign libraries.
        # GCC's own helpers, such as the conversions of the 128-bit long
        # double on AArch64, are static code that every shared link includes.
        cmd.extend(["-nostdlib", "-lgcc"])
    subprocess.run(cmd, check=True, text=True, capture_output=True, timeout=30)
    if sys.platform == "linux":
        assert linked_libraries(out.read_bytes()) == [], (
            f"extension fixture unexpectedly imports host libraries: {out}"
        )
    return site


def _compile_demo_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "demo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "\n"
        "static PyObject *demo_add(PyObject *self, PyObject *args) {\n"
        "    long a = 0;\n"
        "    long b = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "ll", &a, &b)) return NULL;\n'
        "    return PyLong_FromLong(a + b);\n"
        "}\n"
        "\n"
        "static PyMethodDef DemoMethods[] = {\n"
        '    {"add", demo_add, METH_VARARGS, "add two ints"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef demomodule = {\n"
        '    PyModuleDef_HEAD_INIT, "demo", NULL, -1, DemoMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_demo(void) {\n"
        "    return PyModule_Create(&demomodule);\n"
        "}\n",
    )


def _compile_methodflag_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "flagdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "\n"
        "static PyObject *flag_sum(PyObject *self, PyObject *args) {\n"
        "    long a = 0;\n"
        "    long b = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "ll", &a, &b)) return NULL;\n'
        "    return PyLong_FromLong(a + b);\n"
        "}\n"
        "\n"
        "static PyObject *flag_noargs(PyObject *self, PyObject *ignored) {\n"
        "    (void)ignored;\n"
        "    return PyLong_FromLong(self != NULL ? 41 : -41);\n"
        "}\n"
        "\n"
        "static PyObject *flag_one(PyObject *self, PyObject *arg) {\n"
        "    long value = PyLong_AsLong(arg);\n"
        "    if (PyErr_Occurred() != NULL) return NULL;\n"
        "    return PyLong_FromLong(value + (self != NULL ? 100 : -100));\n"
        "}\n"
        "\n"
        "static PyMethodDef FlagMethods[] = {\n"
        '    {"sum", flag_sum, METH_VARARGS, "add two ints"},\n'
        '    {"noargs", flag_noargs, METH_NOARGS, "return a constant"},\n'
        '    {"one", flag_one, METH_O, "add to one int"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef flagmodule = {\n"
        '    PyModuleDef_HEAD_INIT, "flagdemo", NULL, -1, FlagMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_flagdemo(void) {\n"
        "    return PyModule_Create(&flagmodule);\n"
        "}\n",
    )


def _compile_fastcall_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "fastdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "\n"
        "static PyObject *fast_sum(PyObject *self, PyObject *const *args, Py_ssize_t nargs) {\n"
        "    long a = 0;\n"
        "    long b = 0;\n"
        "    (void)self;\n"
        "    if (nargs != 2) {\n"
        '        PyErr_SetString(PyExc_TypeError, "fast_sum takes two arguments");\n'
        "        return NULL;\n"
        "    }\n"
        "    a = PyLong_AsLong(args[0]);\n"
        "    if (PyErr_Occurred() != NULL) return NULL;\n"
        "    b = PyLong_AsLong(args[1]);\n"
        "    if (PyErr_Occurred() != NULL) return NULL;\n"
        "    return PyLong_FromLong(a + b);\n"
        "}\n"
        "\n"
        "static PyObject *fast_kw_score(PyObject *self, PyObject *const *args,\n"
        "                               Py_ssize_t nargs, PyObject *kwnames) {\n"
        "    long positional = 0;\n"
        "    long keyword = 0;\n"
        "    Py_ssize_t nkwargs = kwnames == NULL ? 0 : PyTuple_Size(kwnames);\n"
        "    (void)self;\n"
        "    if (nargs != 1 || nkwargs != 1) {\n"
        '        PyErr_SetString(PyExc_TypeError, "expected one positional and one keyword");\n'
        "        return NULL;\n"
        "    }\n"
        "    positional = PyLong_AsLong(args[0]);\n"
        "    if (PyErr_Occurred() != NULL) return NULL;\n"
        "    keyword = PyLong_AsLong(args[1]);\n"
        "    if (PyErr_Occurred() != NULL) return NULL;\n"
        "    return PyLong_FromLong(positional * 100 + keyword * 10 + nkwargs);\n"
        "}\n"
        "\n"
        "static PyObject *method_name(PyObject *self, PyObject *args) {\n"
        "    PyObject *obj = NULL;\n"
        "    PyCFunctionObject *fn = NULL;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &obj)) return NULL;\n'
        "    if (Py_TYPE(obj) != &PyCFunction_Type) {\n"
        '        return PyUnicode_FromString("not-cfunc");\n'
        "    }\n"
        "    fn = (PyCFunctionObject *)obj;\n"
        "    if (fn->m_ml == NULL || fn->m_ml->ml_name == NULL) {\n"
        '        PyErr_SetString(PyExc_RuntimeError, "missing C method definition");\n'
        "        return NULL;\n"
        "    }\n"
        "    return PyUnicode_FromString(fn->m_ml->ml_name);\n"
        "}\n"
        "\n"
        "static PyMethodDef FastMethods[] = {\n"
        '    {"fast_sum", (PyCFunction)fast_sum, METH_FASTCALL, "add two ints"},\n'
        '    {"fast_kw_score", (PyCFunction)fast_kw_score, METH_FASTCALL | METH_KEYWORDS, "score vector layout"},\n'
        '    {"method_name", method_name, METH_VARARGS, "read C function ABI"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef fastmodule = {\n"
        '    PyModuleDef_HEAD_INIT, "fastdemo", NULL, -1, FastMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_fastdemo(void) {\n"
        "    return PyModule_Create(&fastmodule);\n"
        "}\n",
    )


def _compile_keywordflag_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "kwdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "\n"
        "static PyObject *kwdemo_mix(PyObject *self, PyObject *args, PyObject *kwargs) {\n"
        "    long value = 0;\n"
        '    const char *name = "";\n'
        "    long name_len = 0;\n"
        '    static char *kwlist[] = {"value", "name", NULL};\n'
        "    (void)self;\n"
        '    if (!PyArg_ParseTupleAndKeywords(args, kwargs, "l|s", kwlist, &value, &name)) return NULL;\n'
        "    while (name[name_len] != '\\0') name_len++;\n"
        "    return PyLong_FromLong(value + name_len);\n"
        "}\n"
        "\n"
        "static int kwdemo_keep_object(PyObject *obj, void *out) {\n"
        "    *(PyObject **)out = obj;\n"
        "    return 1;\n"
        "}\n"
        "\n"
        "static PyObject *kwdemo_options(PyObject *self, PyObject *args, PyObject *kwargs) {\n"
        "    int coerce = 1;\n"
        "    PyObject *converted = NULL;\n"
        '    static char *kwlist[] = {"coerce", "na_object", NULL};\n'
        "    (void)self;\n"
        '    if (!PyArg_ParseTupleAndKeywords(args, kwargs, "|$pO&:options", kwlist,\n'
        "                                     &coerce, kwdemo_keep_object, &converted)) return NULL;\n"
        "    long score = coerce ? 100 : 0;\n"
        "    if (converted != NULL) score += PyLong_AsLong(converted);\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "\n"
        "static PyObject *kwdemo_typed_long(PyObject *self, PyObject *args) {\n"
        "    PyObject *value = NULL;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O!:typed_long", &PyLong_Type, &value)) return NULL;\n'
        "    return PyLong_FromLong(PyLong_AsLong(value));\n"
        "}\n"
        "\n"
        "static PyMethodDef KwMethods[] = {\n"
        '    {"mix", (PyCFunction)kwdemo_mix, METH_VARARGS | METH_KEYWORDS, "mix args and kwargs"},\n'
        '    {"options", (PyCFunction)kwdemo_options, METH_VARARGS | METH_KEYWORDS, "parse optional p and O&"},\n'
        '    {"typed_long", kwdemo_typed_long, METH_VARARGS, "parse O!"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef kwmodule = {\n"
        '    PyModuleDef_HEAD_INIT, "kwdemo", NULL, -1, KwMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_kwdemo(void) {\n"
        "    return PyModule_Create(&kwmodule);\n"
        "}\n",
    )


def _compile_typedemo_extension(tmp_path: Path) -> Path:
    # A minimal custom-type extension exercising the PyType_Ready bridge: the
    # static PyTypeObject is registered via PyType_Ready, exposed on the module,
    # and instantiated through tp_new=PyType_GenericNew. This is the reduced
    # numpy type-registration pattern; it must import + instantiate under strict
    # no-libpython (--backend self).
    return _compile_extension(
        tmp_path,
        "typedemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "#include <structmember.h>\n"
        "\n"
        "typedef struct { PyObject_HEAD long val; PyObject *dict; } FooObject;\n"
        "\n"
        "static PyObject *foo_get_base(PyObject *self, void *closure) {\n"
        "    (void)self;\n"
        "    (void)closure;\n"
        "    return PyLong_FromLong(7);\n"
        "}\n"
        "\n"
        "static PyObject *foo_richcompare(PyObject *lhs, PyObject *rhs, int op) {\n"
        "    (void)lhs;\n"
        "    (void)rhs;\n"
        "    return PyBool_FromLong(op == Py_GE);\n"
        "}\n"
        "\n"
        "static PyGetSetDef FooGetSet[] = {\n"
        '    {"base", foo_get_base, NULL, NULL, NULL},\n'
        "    {NULL, NULL, NULL, NULL, NULL},\n"
        "};\n"
        "\n"
        "static PyTypeObject BaseType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "typedemo.Base",\n'
        "    .tp_basicsize = sizeof(FooObject),\n"
        "    .tp_flags = Py_TPFLAGS_DEFAULT,\n"
        "    .tp_new = PyType_GenericNew,\n"
        "};\n"
        "\n"
        "static PyMemberDef FooMembers[] = {\n"
        '    {"itemsize", T_LONG, __builtin_offsetof(FooObject, val), READONLY, NULL},\n'
        "    {NULL, 0, 0, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyTypeObject FooType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "typedemo.Foo",\n'
        "    .tp_basicsize = sizeof(FooObject),\n"
        "    .tp_flags = Py_TPFLAGS_DEFAULT,\n"
        "    .tp_getattro = PyObject_GenericGetAttr,\n"
        "    .tp_setattro = PyObject_GenericSetAttr,\n"
        "    .tp_members = FooMembers,\n"
        "    .tp_getset = FooGetSet,\n"
        "    .tp_richcompare = foo_richcompare,\n"
        "    .tp_dictoffset = __builtin_offsetof(FooObject, dict),\n"
        "    .tp_base = &BaseType,\n"
        "    .tp_new = PyType_GenericNew,\n"
        "};\n"
        "\n"
        "static PyModuleDef typemodule = {\n"
        '    PyModuleDef_HEAD_INIT, "typedemo", NULL, -1, NULL,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_typedemo(void) {\n"
        "    if (PyType_Ready(&BaseType) < 0) return NULL;\n"
        "    if (PyType_Ready(&FooType) < 0) return NULL;\n"
        "    PyObject *m = PyModule_Create(&typemodule);\n"
        "    if (m == NULL) return NULL;\n"
        "    Py_INCREF((PyObject *)&BaseType);\n"
        '    PyModule_AddObject(m, "Base", (PyObject *)&BaseType);\n'
        "    Py_INCREF((PyObject *)&FooType);\n"
        '    PyModule_AddObject(m, "Foo", (PyObject *)&FooType);\n'
        "    return m;\n"
        "}\n",
    )


def _compile_typespec_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "specdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "\n"
        "typedef struct { PyObject_HEAD long value; } SpecObject;\n"
        "\n"
        "static PyObject *spec_marker(PyObject *self, PyObject *arg) {\n"
        "    if (self == NULL || arg == NULL) return NULL;\n"
        "    Py_INCREF(arg);\n"
        "    return arg;\n"
        "}\n"
        "\n"
        "static PyMethodDef SpecTypeMethods[] = {\n"
        '    {"marker", spec_marker, METH_O, "return the marker argument"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyType_Slot SpecSlots[] = {\n"
        "    {Py_tp_new, PyType_GenericNew},\n"
        '    {Py_tp_doc, "spec-created type"},\n'
        "    {Py_tp_methods, SpecTypeMethods},\n"
        "    {0, NULL},\n"
        "};\n"
        "\n"
        "static PyType_Spec Spec = {\n"
        '    "specdemo.Spec",\n'
        "    sizeof(SpecObject),\n"
        "    0,\n"
        "    Py_TPFLAGS_DEFAULT,\n"
        "    SpecSlots,\n"
        "};\n"
        "\n"
        "static PyTypeObject MetaType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "specdemo.Meta",\n'
        "    .tp_basicsize = sizeof(PyTypeObject),\n"
        "    .tp_flags = Py_TPFLAGS_DEFAULT,\n"
        "    .tp_new = PyType_GenericNew,\n"
        "};\n"
        "\n"
        "static PyTypeObject MetaInstanceType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "specdemo.MetaInstance",\n'
        "    .tp_basicsize = sizeof(PyObject),\n"
        "    .tp_flags = Py_TPFLAGS_DEFAULT,\n"
        "    .tp_new = PyType_GenericNew,\n"
        "};\n"
        "\n"
        "static PyObject *specdemo_check(PyObject *self, PyObject *args) {\n"
        "    long score = 0;\n"
        "    (void)self; (void)args;\n"
        "    PyObject *type = PyType_FromSpec(&Spec);\n"
        "    if (type == NULL) return NULL;\n"
        "    PyObject *obj = PyType_GenericNew((PyTypeObject *)type, NULL, NULL);\n"
        "    if (type != NULL) score += 1;\n"
        "    if (Py_TYPE(type) == &PyType_Type) score += 2;\n"
        "    if (obj != NULL) score += 4;\n"
        "    if (obj != NULL && Py_TYPE(obj) == (PyTypeObject *)type) score += 8;\n"
        "    if (obj != NULL && PyObject_TypeCheck(obj, (PyTypeObject *)type)) score += 16;\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "\n"
        "static PyObject *specdemo_slots(PyObject *self, PyObject *args) {\n"
        "    long score = 0;\n"
        "    (void)self; (void)args;\n"
        "    PyObject *type = PyType_FromSpec(&Spec);\n"
        "    if (type == NULL) return NULL;\n"
        "    if (PyType_GetSlot((PyTypeObject *)type, Py_tp_new) == PyType_GenericNew) score += 1;\n"
        "    const char *doc = (const char *)PyType_GetSlot((PyTypeObject *)type, Py_tp_doc);\n"
        "    if (doc != NULL && doc[0] == 's') score += 2;\n"
        "    if (PyType_GetSlot((PyTypeObject *)type, 9999) == NULL\n"
        "        && PyErr_ExceptionMatches(PyExc_SystemError)) score += 4;\n"
        "    PyErr_Clear();\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "\n"
        "static PyObject *specdemo_metatype_check(PyObject *self, PyObject *args) {\n"
        "    long score = 0;\n"
        "    (void)self; (void)args;\n"
        "    if (Py_TYPE(&MetaInstanceType) == &MetaType) score += 1;\n"
        "    if (PyObject_TypeCheck((PyObject *)&MetaInstanceType, &MetaType)) score += 2;\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "\n"
        "static PyMethodDef SpecMethods[] = {\n"
        '    {"check", specdemo_check, METH_VARARGS, "check PyType_FromSpec"},\n'
        '    {"slots", specdemo_slots, METH_VARARGS, "check PyType_GetSlot"},\n'
        '    {"metatype_check", specdemo_metatype_check, METH_VARARGS, "check custom metaclass"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef specmodule = {\n"
        '    PyModuleDef_HEAD_INIT, "specdemo", NULL, -1, SpecMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_specdemo(void) {\n"
        "    MetaType.tp_base = &PyType_Type;\n"
        "    if (PyType_Ready(&MetaType) < 0) return NULL;\n"
        "    Py_SET_TYPE(&MetaInstanceType, &MetaType);\n"
        "    if (PyType_Ready(&MetaInstanceType) < 0) return NULL;\n"
        "    PyObject *m = PyModule_Create(&specmodule);\n"
        "    if (m == NULL) return NULL;\n"
        "    PyObject *type = PyType_FromSpec(&Spec);\n"
        "    if (type == NULL) return NULL;\n"
        '    if (PyModule_AddObject(m, "Spec", type) < 0) return NULL;\n'
        "    return m;\n"
        "}\n",
    )


def _compile_typecheck_extension(tmp_path: Path) -> Path:
    # Exercises the builtin-tag Py_TYPE mapping: Py_TYPE of pcc builtin objects
    # must resolve to the matching &PyXxx_Type token the shim provides (numpy
    # does this constantly). Returns a bitset so a partial mapping is visible.
    return _compile_extension(
        tmp_path,
        "tcdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *tc_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    PyObject *i = PyLong_FromLong(5);\n"
        '    PyObject *s = PyUnicode_FromString("x");\n'
        "    long ok = (Py_TYPE(i) == &PyLong_Type) ? 1 : 0;\n"
        "    ok += (Py_TYPE(s) == &PyUnicode_Type) ? 2 : 0;\n"
        "    return PyLong_FromLong(ok);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", tc_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "tcdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_tcdemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_subtype_extension(tmp_path: Path) -> Path:
    # Exercises PyObject_TypeCheck across a tp_base inheritance chain (numpy's
    # scalar/array type hierarchy relies on subtype checks). check() returns 7
    # when: derived is-a base, derived is-a derived, base is-NOT-a derived.
    return _compile_extension(
        tmp_path,
        "stdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "typedef struct { PyObject_HEAD long v; } BaseObj;\n"
        "typedef struct { BaseObj base; long w; } DerivedObj;\n"
        "static PyTypeObject BaseType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "stdemo.Base", .tp_basicsize = sizeof(BaseObj),\n'
        "    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_new = PyType_GenericNew,\n"
        "};\n"
        "static PyTypeObject DerivedType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "stdemo.Derived", .tp_basicsize = sizeof(DerivedObj),\n'
        "    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_base = &BaseType,\n"
        "    .tp_new = PyType_GenericNew,\n"
        "};\n"
        "static PyObject *st_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    PyObject *d = PyType_GenericNew(&DerivedType, NULL, NULL);\n"
        "    PyObject *b = PyType_GenericNew(&BaseType, NULL, NULL);\n"
        "    long r = 0;\n"
        "    if (PyObject_TypeCheck(d, &BaseType)) r += 1;\n"
        "    if (PyObject_TypeCheck(d, &DerivedType)) r += 2;\n"
        "    if (!PyObject_TypeCheck(b, &DerivedType)) r += 4;\n"
        "    if (PyType_IsSubtype(&DerivedType, &BaseType)) r += 8;\n"
        "    if (!PyType_IsSubtype(&BaseType, &DerivedType)) r += 16;\n"
        "    BaseObj *n = PyObject_New(BaseObj, &BaseType);\n"
        "    if (n != NULL) r += 32;\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyObject *st_alloc_slots(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long r = 0;\n"
        "    if (BaseType.tp_alloc != NULL) r += 1;\n"
        "    if (DerivedType.tp_alloc != NULL) r += 2;\n"
        "    if (DerivedType.tp_alloc == BaseType.tp_alloc) r += 4;\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", st_check, METH_VARARGS, ""},\n'
        '    {"alloc_slots", st_alloc_slots, METH_VARARGS, ""},\n'
        "    {NULL, NULL, 0, NULL}\n"
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "stdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_stdemo(void) {\n"
        "    if (PyType_Ready(&BaseType) < 0) return NULL;\n"
        "    if (PyType_Ready(&DerivedType) < 0) return NULL;\n"
        "    return PyModule_Create(&mod);\n"
        "}\n",
    )


def _compile_number_slot_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "numslotdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "typedef struct { PyObject_HEAD long value; } NumObject;\n"
        "static PyObject *num_int(PyObject *self) {\n"
        "    return PyLong_FromLong(((NumObject *)self)->value);\n"
        "}\n"
        "static PyObject *num_index(PyObject *self) {\n"
        "    return PyLong_FromLong(((NumObject *)self)->value);\n"
        "}\n"
        "static PyNumberMethods IntMethods = { .nb_int = num_int };\n"
        "static PyNumberMethods IndexMethods = { .nb_index = num_index };\n"
        "static PyTypeObject IntType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "numslotdemo.IntLike",\n'
        "    .tp_basicsize = sizeof(NumObject),\n"
        "    .tp_flags = Py_TPFLAGS_DEFAULT,\n"
        "    .tp_as_number = &IntMethods,\n"
        "    .tp_new = PyType_GenericNew,\n"
        "};\n"
        "static PyTypeObject IndexType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "numslotdemo.IndexLike",\n'
        "    .tp_basicsize = sizeof(NumObject),\n"
        "    .tp_flags = Py_TPFLAGS_DEFAULT,\n"
        "    .tp_as_number = &IndexMethods,\n"
        "    .tp_new = PyType_GenericNew,\n"
        "};\n"
        "static PyObject *check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    NumObject *int_obj = (NumObject *)PyType_GenericNew(&IntType, NULL, NULL);\n"
        "    NumObject *index_obj = (NumObject *)PyType_GenericNew(&IndexType, NULL, NULL);\n"
        "    if (int_obj == NULL || index_obj == NULL) return NULL;\n"
        "    int_obj->value = 40;\n"
        "    index_obj->value = 41;\n"
        "    PyObject *from_int = PyNumber_Long((PyObject *)int_obj);\n"
        "    if (from_int == NULL) return NULL;\n"
        "    PyObject *from_index_long = PyNumber_Long((PyObject *)index_obj);\n"
        "    if (from_index_long == NULL) return NULL;\n"
        "    PyObject *from_index = PyNumber_Index((PyObject *)index_obj);\n"
        "    if (from_index == NULL) return NULL;\n"
        "    long score = 0;\n"
        "    if (PyLong_AsLong(from_int) == 40) score += 1;\n"
        "    if (PyLong_AsLong(from_index_long) == 41) score += 2;\n"
        "    if (PyLong_AsLong(from_index) == 41) score += 4;\n"
        "    if (PyIndex_Check((PyObject *)index_obj)) score += 8;\n"
        "    if (PyNumber_Check((PyObject *)int_obj)) score += 16;\n"
        "    if (PyNumber_Check((PyObject *)index_obj)) score += 32;\n"
        "    Py_DECREF(from_index);\n"
        "    Py_DECREF(from_index_long);\n"
        "    Py_DECREF(from_int);\n"
        "    Py_DECREF(index_obj);\n"
        "    Py_DECREF(int_obj);\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "numslotdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_numslotdemo(void) {\n"
        "    if (PyType_Ready(&IntType) < 0) return NULL;\n"
        "    if (PyType_Ready(&IndexType) < 0) return NULL;\n"
        "    return PyModule_Create(&mod);\n"
        "}\n",
    )


def _compile_managed_dealloc_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "mdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "typedef struct { PyObject_HEAD long value; } DemoObj;\n"
        "static long dealloc_hits = 0;\n"
        "static void managed_dealloc(PyObject *self) { (void)self; dealloc_hits += 1; }\n"
        "static void plain_dealloc(PyObject *self) { dealloc_hits += 100; PyObject_Del(self); }\n"
        "static PyTypeObject ManagedType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "mdemo.Managed", .tp_basicsize = sizeof(DemoObj),\n'
        "    .tp_flags = Py_TPFLAGS_DEFAULT | PCC_TPFLAGS_MANAGED_DEALLOC,\n"
        "    .tp_dealloc = managed_dealloc, .tp_new = PyType_GenericNew,\n"
        "};\n"
        "static PyTypeObject PlainType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "mdemo.Plain", .tp_basicsize = sizeof(DemoObj),\n'
        "    .tp_flags = Py_TPFLAGS_DEFAULT,\n"
        "    .tp_dealloc = plain_dealloc, .tp_new = PyType_GenericNew,\n"
        "};\n"
        "static PyObject *md_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    dealloc_hits = 0;\n"
        "    PyObject *managed = PyType_GenericNew(&ManagedType, NULL, NULL);\n"
        "    PyObject *plain = PyType_GenericNew(&PlainType, NULL, NULL);\n"
        "    if (managed == NULL || plain == NULL) {\n"
        "        Py_XDECREF(managed); Py_XDECREF(plain); return NULL;\n"
        "    }\n"
        "    Py_DECREF(managed);\n"
        "    Py_DECREF(plain);\n"
        "    return PyLong_FromLong(dealloc_hits);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", md_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "mdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_mdemo(void) {\n"
        "    if (PyType_Ready(&ManagedType) < 0) return NULL;\n"
        "    if (PyType_Ready(&PlainType) < 0) return NULL;\n"
        "    return PyModule_Create(&mod);\n"
        "}\n",
    )


def _compile_linksym_extension(tmp_path: Path) -> Path:
    # Behavioral regression for the batch 7-9 link symbols added to
    # py_capi_shim.c for numpy's no-libpython link surface. These were
    # link-validated (the shim compiles + ext-abi gate) but not exercised at
    # runtime; this locks their BEHAVIOR under strict no-libpython. check()
    # returns a bitset; 31 = all five correct:
    #   1  PyTuple_GetSlice((10,20,30,40)[1:3]) -> (20,30)
    #   2  PyObject_AsFileDescriptor(PyLong(7)) -> 7
    #   4  Py_GenericAlias(origin=PyLong(99), None).__origin__ -> 99
    #   8  PyUnicode_AsLatin1String("Ab") -> b"Ab"
    #   16 PyErr_NormalizeException(NULL triple) -> no-op, error state stays clear
    return _compile_extension(
        tmp_path,
        "lsdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *ls_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long r = 0;\n"
        "    PyObject *t = PyTuple_New(4);\n"
        "    PyTuple_SetItem(t, 0, PyLong_FromLong(10));\n"
        "    PyTuple_SetItem(t, 1, PyLong_FromLong(20));\n"
        "    PyTuple_SetItem(t, 2, PyLong_FromLong(30));\n"
        "    PyTuple_SetItem(t, 3, PyLong_FromLong(40));\n"
        "    PyObject *sl = PyTuple_GetSlice(t, 1, 3);\n"
        "    if (sl != NULL && PyTuple_Size(sl) == 2 &&\n"
        "        PyLong_AsLong(PyTuple_GetItem(sl, 0)) == 20 &&\n"
        "        PyLong_AsLong(PyTuple_GetItem(sl, 1)) == 30) r += 1;\n"
        "    PyObject *fd = PyLong_FromLong(7);\n"
        "    if (PyObject_AsFileDescriptor(fd) == 7) r += 2;\n"
        "    PyObject *origin = PyLong_FromLong(99);\n"
        "    PyObject *ga = Py_GenericAlias(origin, Py_None);\n"
        '    PyObject *made = ga == NULL ? NULL : PyObject_GetAttrString(ga, "__origin__");\n'
        "    if (made != NULL && PyLong_AsLong(made) == 99) r += 4;\n"
        '    PyObject *u = PyUnicode_FromString("Ab");\n'
        "    PyObject *b = PyUnicode_AsLatin1String(u);\n"
        "    if (b != NULL && PyBytes_Size(b) == 2) {\n"
        "        const char *bs = PyBytes_AsString(b);\n"
        "        if (bs != NULL && bs[0] == 'A' && bs[1] == 'b') r += 8;\n"
        "    }\n"
        "    PyObject *e = NULL, *v = NULL, *tb = NULL;\n"
        "    PyErr_NormalizeException(&e, &v, &tb);\n"
        "    if (!PyErr_Occurred()) r += 16;\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", ls_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "lsdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_lsdemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_contextvar_extension(tmp_path: Path) -> Path:
    # Behavioral regression for the batch 10 single-context contextvar
    # (PyContextVar_New + PyContextVar_Get) added to py_capi_shim.c. numpy.errstate
    # creates a ContextVar AT import, so this is a real (not stub) object; check()
    # verifies correct CPython single-context Get semantics:
    #   1  Get(cv, NULL, &v) on an unset var -> the var's own default (5)
    #   2  Get(cv, PyLong(9), &v) on an unset var -> the explicit default arg (9)
    #   4  after Set(cv, 7) (batch 14): Get(cv, NULL, &v) -> the set value (7),
    #      and Set returns a non-NULL token (numpy set-and-discards it).
    # 7 = all correct.
    return _compile_extension(
        tmp_path,
        "cvdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *cv_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long r = 0;\n"
        '    PyObject *cv = PyContextVar_New("x", PyLong_FromLong(5));\n'
        "    if (cv == NULL) return PyLong_FromLong(-1);\n"
        "    PyObject *v = NULL;\n"
        "    if (PyContextVar_Get(cv, NULL, &v) == 0 && v != NULL &&\n"
        "        PyLong_AsLong(v) == 5) r += 1;\n"
        "    PyObject *v2 = NULL;\n"
        "    if (PyContextVar_Get(cv, PyLong_FromLong(9), &v2) == 0 && v2 != NULL &&\n"
        "        PyLong_AsLong(v2) == 9) r += 2;\n"
        "    PyObject *tok = PyContextVar_Set(cv, PyLong_FromLong(7));\n"
        "    PyObject *v3 = NULL;\n"
        "    if (tok != NULL && PyContextVar_Get(cv, NULL, &v3) == 0 && v3 != NULL &&\n"
        "        PyLong_AsLong(v3) == 7) r += 4;\n"
        "    if (tok != NULL) Py_DECREF(tok);\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyObject *cv_make(PyObject *self, PyObject *unused) {\n"
        "    (void)self; (void)unused;\n"
        '    return PyContextVar_New("python-visible", PyLong_FromLong(5));\n'
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", cv_check, METH_VARARGS, ""},\n'
        '    {"make", cv_make, METH_NOARGS, ""},\n'
        "    {NULL, NULL, 0, NULL}\n"
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "cvdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_cvdemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_buildvalue_dict_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "buildvaluedict",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        '    PyObject *key = PyUnicode_FromString("__signature__");\n'
        "    PyObject *value = PyLong_FromLong(42);\n"
        '    PyObject *dict = Py_BuildValue("{ON}", key, value);\n'
        "    Py_DECREF(key);\n"
        "    if (dict == NULL) return NULL;\n"
        '    PyObject *got = PyDict_GetItemString(dict, "__signature__");\n'
        "    long result = got == NULL ? -1 : PyLong_AsLong(got);\n"
        "    Py_DECREF(dict);\n"
        "    return PyLong_FromLong(result);\n"
        "}\n"
        "static PyObject *nested(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        '    PyObject *built = Py_BuildValue("{s, [(i), (i, i)]}",\n'
        '                                    "axes", -1, -2, -1);\n'
        "    if (built == NULL) return NULL;\n"
        '    PyObject *axes = PyDict_GetItemString(built, "axes");\n'
        "    if (axes == NULL) return NULL;\n"
        "    PyObject *first = PyList_GetItem(axes, 0);\n"
        "    PyObject *second = PyList_GetItem(axes, 1);\n"
        "    long score = 0;\n"
        "    if (PyList_Check(axes)) score += 1;\n"
        "    if (PyList_Size(axes) == 2) score += 2;\n"
        "    if (first != NULL && PyTuple_Check(first)) score += 4;\n"
        "    if (first != NULL && PyLong_AsLong(PyTuple_GetItem(first, 0)) == -1) score += 8;\n"
        "    if (second != NULL && PyTuple_Size(second) == 2) score += 16;\n"
        "    if (second != NULL && PyLong_AsLong(PyTuple_GetItem(second, 0)) == -2) score += 32;\n"
        "    if (second != NULL && PyLong_AsLong(PyTuple_GetItem(second, 1)) == -1) score += 64;\n"
        "    Py_DECREF(built);\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", check, METH_VARARGS, ""},\n'
        '    {"nested", nested, METH_VARARGS, ""},\n'
        "    {NULL, NULL, 0, NULL}\n"
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "buildvaluedict", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_buildvaluedict(void) {\n"
        "    return PyModule_Create(&mod);\n"
        "}\n",
    )


def _compile_vaparse_extension(tmp_path: Path) -> Path:
    # Behavioral regression for the PyArg_ParseTupleAndKeywords -> (new)
    # PyArg_VaParseTupleAndKeywords va_list-core delegation (the canonical CPython
    # refactor; PyArg_VaParseTupleAndKeywords is the symbol numpy's C core
    # references). The extension does NOT call va_start itself (the curated
    # fake-libc dir's stdarg shim is build-only); instead it calls the `...`
    # wrapper, which now routes through the va_list core. kwargs=NULL because the
    # no-libpython loader dispatches METH_VARARGS (positional). check(10, 20)
    # parses "ll" via the core and returns a*100+b = 1020.
    return _compile_extension(
        tmp_path,
        "vademo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *va_check(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    long a = 0, b = 0;\n"
        '    char *kwlist[] = {"a", "b", NULL};\n'
        '    if (!PyArg_ParseTupleAndKeywords(args, NULL, "ll", kwlist, &a, &b))\n'
        "        return PyLong_FromLong(-1);\n"
        "    return PyLong_FromLong(a * 100 + b);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", va_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "vademo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_vademo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_getbuiltins_extension(tmp_path: Path) -> Path:
    # Behavioral regression for PyEval_GetBuiltins (numpy's sole consumer is
    # npy_PyFile_OpenFile in npy_3kcompat.h: PyDict_GetItemString(
    # PyEval_GetBuiltins(), "open")).
    # check() returns 7:
    #   1  PyEval_GetBuiltins() is non-NULL (a real dict, not NULL/fake)
    #   2  numpy's pattern: "open" is there, and an absent key gives NULL
    #   4  it is a real mutable dict AND a persistent singleton (a second call
    #      returns the same pointer; set/get roundtrips) — i.e. borrowed-ref
    #      semantics, not a throwaway.
    return _compile_extension(
        tmp_path,
        "ebdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *eb_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long r = 0;\n"
        "    PyObject *b = PyEval_GetBuiltins();\n"
        "    if (b != NULL) r += 1;\n"
        '    if (PyDict_GetItemString(b, "open") != NULL\n'
        '        && PyDict_GetItemString(b, "no_such_builtin") == NULL) r += 2;\n'
        '    PyDict_SetItemString(b, "answer", PyLong_FromLong(42));\n'
        "    PyObject *b2 = PyEval_GetBuiltins();\n"
        '    PyObject *v = PyDict_GetItemString(b2, "answer");\n'
        "    if (b2 == b && v != NULL && PyLong_AsLong(v) == 42) r += 4;\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", eb_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "ebdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_ebdemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_uniqueref_extension(tmp_path: Path) -> Path:
    # Behavioral regression for PyUnstable_Object_IsUniquelyReferenced (referenced
    # by the full numpy _core for safe in-place mutation). check() returns 3:
    #   1  a freshly-created object (refcount 1) is uniquely referenced
    #   2  after Py_INCREF (refcount 2) it is NOT uniquely referenced
    return _compile_extension(
        tmp_path,
        "urdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *ur_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long r = 0;\n"
        "    PyObject *o = PyTuple_New(1);\n"
        "    PyTuple_SetItem(o, 0, PyLong_FromLong(0));\n"
        "    if (PyUnstable_Object_IsUniquelyReferenced(o)) r += 1;\n"
        "    Py_INCREF(o);\n"
        "    if (!PyUnstable_Object_IsUniquelyReferenced(o)) r += 2;\n"
        "    Py_DECREF(o);\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", ur_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "urdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_urdemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_import_vectorcall_extension(tmp_path: Path) -> Path:
    # Behavioral regression for PyImport_Import (-> PyImport_ImportModule) and
    # PyVectorcall_Call (-> PyObject_Call), both batch 14. The caller imports the
    # sibling `demo` extension by name and calls demo.add(2, 3) via the vectorcall
    # entry. Compiled into the SAME site as demo (so it is importable). check()
    # returns 7:
    #   1  PyImport_Import("demo") is non-NULL
    #   2  demo.add is reachable
    #   4  PyVectorcall_Call(add, (2,3), NULL) == 5
    return _compile_extension(
        tmp_path,
        "imdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *im_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long r = 0;\n"
        '    PyObject *m = PyImport_Import(PyUnicode_FromString("demo"));\n'
        "    if (m == NULL) return PyLong_FromLong(r);\n"
        "    r += 1;\n"
        '    PyObject *add = PyObject_GetAttrString(m, "add");\n'
        "    if (add == NULL) return PyLong_FromLong(r);\n"
        "    r += 2;\n"
        "    PyObject *t = PyTuple_New(2);\n"
        "    PyTuple_SetItem(t, 0, PyLong_FromLong(2));\n"
        "    PyTuple_SetItem(t, 1, PyLong_FromLong(3));\n"
        "    PyObject *res = PyVectorcall_Call(add, t, NULL);\n"
        "    if (res != NULL && PyLong_AsLong(res) == 5) r += 4;\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", im_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "imdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_imdemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_type_vectorcall_extension(tmp_path: Path) -> Path:
    # Reduced numpy ufunc call layout: tp_call points at PyVectorcall_Call and
    # tp_vectorcall_offset points at a per-instance vectorcallfunc slot.  The
    # shim must dispatch that slot directly instead of recursing through
    # PyObject_Call -> tp_call -> PyVectorcall_Call.
    return _compile_extension(
        tmp_path,
        "typevcdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "#include <stddef.h>\n"
        "\n"
        "typedef struct {\n"
        "    PyObject_HEAD\n"
        "    vectorcallfunc vectorcall;\n"
        "} VectorObject;\n"
        "\n"
        "static PyObject *vector_impl(PyObject *self, PyObject *const *args,\n"
        "                             size_t nargsf, PyObject *kwnames) {\n"
        "    Py_ssize_t nargs = (Py_ssize_t)PyVectorcall_NARGS(nargsf);\n"
        "    Py_ssize_t nkwargs = kwnames == NULL ? 0 : PyTuple_Size(kwnames);\n"
        "    long offset_bonus = (nargsf & PY_VECTORCALL_ARGUMENTS_OFFSET) ? 1000 : 0;\n"
        "    long first = 0;\n"
        "    long second = 0;\n"
        "    (void)self;\n"
        "    if (nargs < 1 || args == NULL || (nargs + nkwargs) != 2) {\n"
        '        PyErr_SetString(PyExc_TypeError, "expected two values");\n'
        "        return NULL;\n"
        "    }\n"
        "    first = PyLong_AsLong(args[0]);\n"
        "    if (PyErr_Occurred() != NULL) return NULL;\n"
        "    second = PyLong_AsLong(args[1]);\n"
        "    if (PyErr_Occurred() != NULL) return NULL;\n"
        "    if (nkwargs == 0) return PyLong_FromLong(first * 10 + second + offset_bonus);\n"
        "    return PyLong_FromLong(first * 100 + second * 10 + nkwargs + offset_bonus);\n"
        "}\n"
        "\n"
        "static PyObject *vector_new(PyTypeObject *type, PyObject *args,\n"
        "                            PyObject *kwargs) {\n"
        "    VectorObject *self = (VectorObject *)PyType_GenericNew(type, args, kwargs);\n"
        "    if (self != NULL) self->vectorcall = vector_impl;\n"
        "    return (PyObject *)self;\n"
        "}\n"
        "\n"
        "static PyObject *vector_iter(PyObject *self) {\n"
        "    PyObject *items = PyTuple_New(2);\n"
        "    PyObject *iter = NULL;\n"
        "    (void)self;\n"
        "    if (items == NULL) return NULL;\n"
        "    PyTuple_SetItem(items, 0, PyLong_FromLong(5));\n"
        "    PyTuple_SetItem(items, 1, PyLong_FromLong(6));\n"
        "    iter = PySeqIter_New(items);\n"
        "    Py_DECREF(items);\n"
        "    return iter;\n"
        "}\n"
        "\n"
        "static PyObject *vector_subscript(PyObject *self, PyObject *key) {\n"
        "    PyObject *first = NULL;\n"
        "    PyObject *second = NULL;\n"
        "    Py_ssize_t start = 0, stop = 0, step = 0, length = 0;\n"
        "    (void)self;\n"
        "    if (!PyTuple_Check(key) || PyTuple_Size(key) != 3) {\n"
        '        PyErr_SetString(PyExc_TypeError, "expected a 3-item index");\n'
        "        return NULL;\n"
        "    }\n"
        "    first = PyTuple_GetItem(key, 0);\n"
        "    second = PyTuple_GetItem(key, 1);\n"
        "    if (!PySlice_Check(first) || !PySlice_Check(second)\n"
        "        || PyTuple_GetItem(key, 2) != Py_None) {\n"
        '        PyErr_SetString(PyExc_TypeError, "expected slice, slice, None");\n'
        "        return NULL;\n"
        "    }\n"
        "    if (PySlice_GetIndicesEx(first, 10, &start, &stop, &step, &length) < 0\n"
        "        || start != 0 || stop != 10 || step != 1 || length != 10) {\n"
        "        return NULL;\n"
        "    }\n"
        "    if (PySlice_GetIndicesEx(second, 10, &start, &stop, &step, &length) < 0\n"
        "        || start != 1 || stop != 5 || step != 2 || length != 2) {\n"
        "        return NULL;\n"
        "    }\n"
        "    return PyLong_FromLong(73);\n"
        "}\n"
        "\n"
        "static PyMappingMethods VectorMapping = {\n"
        "    .mp_subscript = vector_subscript,\n"
        "};\n"
        "\n"
        "static PyTypeObject VectorType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "typevcdemo.Vector",\n'
        "    .tp_basicsize = sizeof(VectorObject),\n"
        "    .tp_vectorcall_offset = __builtin_offsetof(VectorObject, vectorcall),\n"
        "    .tp_call = PyVectorcall_Call,\n"
        "    .tp_iter = vector_iter,\n"
        "    .tp_as_mapping = &VectorMapping,\n"
        "    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HAVE_VECTORCALL,\n"
        "    .tp_new = vector_new,\n"
        "};\n"
        "\n"
        "static PyObject *make_vector(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    return vector_new(&VectorType, args, NULL);\n"
        "}\n"
        "\n"
        "static PyObject *call_keyword(PyObject *self, PyObject *args) {\n"
        "    PyObject *callable = NULL;\n"
        "    PyObject *values[2] = {NULL, NULL};\n"
        "    PyObject *kwnames = NULL;\n"
        "    PyObject *result = NULL;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &callable)) return NULL;\n'
        "    if (PyLong_AsLong(Py_True) != 1 || PyLong_AsLong(Py_False) != 0) {\n"
        "        return NULL;\n"
        "    }\n"
        "    if (PyLong_AsLongLong(Py_True) != 1 || "
        "PyLong_AsLongLong(Py_False) != 0) {\n"
        "        return NULL;\n"
        "    }\n"
        "    values[0] = PyLong_FromLong(2);\n"
        "    values[1] = PyLong_FromLong(4);\n"
        "    kwnames = PyTuple_New(1);\n"
        "    if (values[0] == NULL || values[1] == NULL || kwnames == NULL) {\n"
        "        Py_XDECREF(values[0]);\n"
        "        Py_XDECREF(values[1]);\n"
        "        Py_XDECREF(kwnames);\n"
        "        return NULL;\n"
        "    }\n"
        '    PyTuple_SetItem(kwnames, 0, PyUnicode_FromString("scale"));\n'
        "    result = PyObject_Vectorcall(callable, values, 1, kwnames);\n"
        "    Py_DECREF(values[0]);\n"
        "    Py_DECREF(values[1]);\n"
        "    Py_DECREF(kwnames);\n"
        "    return result;\n"
        "}\n"
        "\n"
        "static PyObject *call_method_offset(PyObject *self, PyObject *args) {\n"
        "    PyObject *storage[4] = {NULL, NULL, NULL, NULL};\n"
        "    PyObject **values = &storage[1];\n"
        '    PyObject *name = PyUnicode_FromString("offset_target");\n'
        "    PyObject *result = NULL;\n"
        "    (void)args;\n"
        "    values[0] = self;\n"
        "    values[1] = PyLong_FromLong(2);\n"
        "    values[2] = PyLong_FromLong(4);\n"
        "    if (name == NULL || values[1] == NULL || values[2] == NULL) {\n"
        "        Py_XDECREF(name);\n"
        "        Py_XDECREF(values[1]);\n"
        "        Py_XDECREF(values[2]);\n"
        "        return NULL;\n"
        "    }\n"
        "    result = PyObject_VectorcallMethod(\n"
        "        name, values, ((size_t)3) | PY_VECTORCALL_ARGUMENTS_OFFSET, NULL\n"
        "    );\n"
        "    Py_DECREF(values[1]);\n"
        "    Py_DECREF(values[2]);\n"
        "    Py_DECREF(name);\n"
        "    return result;\n"
        "}\n"
        "\n"
        "static PyObject *check_builtin_type(PyObject *self, PyObject *arg) {\n"
        "    (void)self;\n"
        "    return PyLong_FromLong(\n"
        "        PyType_Check(arg) && arg == (PyObject *)&PyLong_Type\n"
        "    );\n"
        "}\n"
        "\n"
        "static PyMethodDef Methods[] = {\n"
        '    {"make", make_vector, METH_VARARGS, "make a vectorcall object"},\n'
        '    {"call_keyword", call_keyword, METH_VARARGS, "call with keyword"},\n'
        '    {"call_method_offset", call_method_offset, METH_VARARGS, "preserve vectorcall offset bit"},\n'
        '    {"check_builtin_type", check_builtin_type, METH_O, "check int type token"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef module = {\n"
        '    PyModuleDef_HEAD_INIT, "typevcdemo", NULL, -1, Methods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_typevcdemo(void) {\n"
        "    PyObject *module_obj = NULL;\n"
        "    PyObject *empty = NULL;\n"
        "    PyObject *target = NULL;\n"
        "    if (PyType_Ready(&VectorType) < 0) return NULL;\n"
        "    module_obj = PyModule_Create(&module);\n"
        "    if (module_obj == NULL) return NULL;\n"
        "    empty = PyTuple_New(0);\n"
        "    if (empty == NULL) return NULL;\n"
        "    target = vector_new(&VectorType, empty, NULL);\n"
        "    Py_DECREF(empty);\n"
        "    if (target == NULL) return NULL;\n"
        '    if (PyObject_SetAttrString(module_obj, "offset_target", target) != 0) return NULL;\n'
        "    Py_DECREF(target);\n"
        "    return module_obj;\n"
        "}\n",
    )


def _compile_type_number_slot_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "typenumdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "\n"
        "typedef struct { PyObject_HEAD long value; } NumberObject;\n"
        "static PyTypeObject NumberType;\n"
        "\n"
        "static PyObject *number_from_long(long value) {\n"
        "    NumberObject *number = (NumberObject *)PyType_GenericNew(\n"
        "        &NumberType, NULL, NULL\n"
        "    );\n"
        "    if (number != NULL) number->value = value;\n"
        "    return (PyObject *)number;\n"
        "}\n"
        "\n"
        "static int number_as_long(PyObject *value, long *out) {\n"
        "    if (PyObject_TypeCheck(value, &NumberType)) {\n"
        "        *out = ((NumberObject *)value)->value;\n"
        "        return 1;\n"
        "    }\n"
        "    if (PyLong_Check(value)) {\n"
        "        *out = PyLong_AsLong(value);\n"
        "        return PyErr_Occurred() == NULL ? 1 : -1;\n"
        "    }\n"
        "    return 0;\n"
        "}\n"
        "\n"
        "static PyObject *number_add(PyObject *left, PyObject *right) {\n"
        "    if (PyObject_TypeCheck(left, &NumberType) && PyFloat_Check(right)) {\n"
        "        return PyFloat_FromDouble(\n"
        "            (double)((NumberObject *)left)->value + PyFloat_AsDouble(right)\n"
        "        );\n"
        "    }\n"
        "    if (PyFloat_Check(left) && PyObject_TypeCheck(right, &NumberType)) {\n"
        "        return PyFloat_FromDouble(\n"
        "            PyFloat_AsDouble(left) + (double)((NumberObject *)right)->value\n"
        "        );\n"
        "    }\n"
        "    long a = 0;\n"
        "    long b = 0;\n"
        "    int a_ok = number_as_long(left, &a);\n"
        "    int b_ok = number_as_long(right, &b);\n"
        "    if (a_ok < 0 || b_ok < 0) return NULL;\n"
        "    if (!a_ok || !b_ok) Py_RETURN_NOTIMPLEMENTED;\n"
        "    return PyLong_FromLong(a + b);\n"
        "}\n"
        "\n"
        "static PyObject *number_subtract(PyObject *left, PyObject *right) {\n"
        "    long a = 0;\n"
        "    long b = 0;\n"
        "    int a_ok = number_as_long(left, &a);\n"
        "    int b_ok = number_as_long(right, &b);\n"
        "    if (a_ok < 0 || b_ok < 0) return NULL;\n"
        "    if (!a_ok || !b_ok) Py_RETURN_NOTIMPLEMENTED;\n"
        "    return PyLong_FromLong(a - b);\n"
        "}\n"
        "\n"
        "static PyObject *number_multiply(PyObject *left, PyObject *right) {\n"
        "    long a = 0;\n"
        "    long b = 0;\n"
        "    int a_ok = number_as_long(left, &a);\n"
        "    int b_ok = number_as_long(right, &b);\n"
        "    if (a_ok < 0 || b_ok < 0) return NULL;\n"
        "    if (!a_ok || !b_ok) Py_RETURN_NOTIMPLEMENTED;\n"
        "    return PyLong_FromLong(a * b);\n"
        "}\n"
        "\n"
        "static PyObject *number_true_divide(PyObject *left, PyObject *right) {\n"
        "    long a = 0;\n"
        "    long b = 0;\n"
        "    int a_ok = number_as_long(left, &a);\n"
        "    int b_ok = number_as_long(right, &b);\n"
        "    if (a_ok < 0 || b_ok < 0) return NULL;\n"
        "    if (!a_ok || !b_ok) Py_RETURN_NOTIMPLEMENTED;\n"
        "    if (b == 0) {\n"
        '        PyErr_SetString(PyExc_ZeroDivisionError, "division by zero");\n'
        "        return NULL;\n"
        "    }\n"
        "    return PyFloat_FromDouble((double)a / (double)b);\n"
        "}\n"
        "\n"
        "static PyObject *number_absolute(PyObject *value) {\n"
        "    long raw = 0;\n"
        "    if (!PyObject_TypeCheck(value, &NumberType)) {\n"
        "        Py_RETURN_NOTIMPLEMENTED;\n"
        "    }\n"
        "    raw = ((NumberObject *)value)->value;\n"
        "    return PyLong_FromLong(raw < 0 ? -raw : raw);\n"
        "}\n"
        "\n"
        "static int number_bool(PyObject *value) {\n"
        "    return ((NumberObject *)value)->value != 0;\n"
        "}\n"
        "\n"
        "static PyObject *number_richcompare(\n"
        "    PyObject *left, PyObject *right, int op\n"
        ") {\n"
        "    long a = 0;\n"
        "    long b = 0;\n"
        "    int result = 0;\n"
        "    if (!PyObject_TypeCheck(left, &NumberType)\n"
        "        || !PyObject_TypeCheck(right, &NumberType)) {\n"
        "        Py_RETURN_NOTIMPLEMENTED;\n"
        "    }\n"
        "    a = ((NumberObject *)left)->value;\n"
        "    b = ((NumberObject *)right)->value;\n"
        "    if (op == Py_LT) result = a < b;\n"
        "    else if (op == Py_LE) result = a <= b;\n"
        "    else if (op == Py_EQ) result = a == b;\n"
        "    else if (op == Py_NE) result = a != b;\n"
        "    else if (op == Py_GT) result = a > b;\n"
        "    else if (op == Py_GE) result = a >= b;\n"
        "    return PyBool_FromLong(result);\n"
        "}\n"
        "\n"
        "static PyNumberMethods NumberMethods = {\n"
        "    .nb_add = number_add,\n"
        "    .nb_subtract = number_subtract,\n"
        "    .nb_multiply = number_multiply,\n"
        "    .nb_absolute = number_absolute,\n"
        "    .nb_bool = number_bool,\n"
        "    .nb_true_divide = number_true_divide,\n"
        "};\n"
        "\n"
        "static PyTypeObject NumberType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "typenumdemo.Number",\n'
        "    .tp_basicsize = sizeof(NumberObject),\n"
        "    .tp_as_number = &NumberMethods,\n"
        "    .tp_richcompare = number_richcompare,\n"
        "    .tp_flags = Py_TPFLAGS_DEFAULT,\n"
        "    .tp_new = PyType_GenericNew,\n"
        "};\n"
        "\n"
        "static PyObject *make_number(PyObject *self, PyObject *args) {\n"
        "    long value = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "l", &value)) return NULL;\n'
        "    return number_from_long(value);\n"
        "}\n"
        "\n"
        "static PyMethodDef Methods[] = {\n"
        '    {"make", make_number, METH_VARARGS, "make a number"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "static PyModuleDef module = {\n"
        '    PyModuleDef_HEAD_INIT, "typenumdemo", NULL, -1, Methods,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_typenumdemo(void) {\n"
        "    if (PyType_Ready(&NumberType) < 0) return NULL;\n"
        "    return PyModule_Create(&module);\n"
        "}\n",
    )


def _compile_sysflags_extension(tmp_path: Path) -> Path:
    # Behavioral regression for PySys_GetObject (batch 15). Mirrors numpy's exact
    # import-time usage (npy_static_data.c:222): PySys_GetObject("flags") then
    # PyObject_GetAttrString(flags, "optimize"). check() returns 7:
    #   1  PySys_GetObject("flags") is non-NULL (a real namespace, not NULL)
    #   2  flags.optimize == 0 (accurate for pcc's no-O compile)
    #   4  an unprovided sys attr returns NULL (honest, not a fake object)
    return _compile_extension(
        tmp_path,
        "sfdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *sf_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long r = 0;\n"
        '    PyObject *flags = PySys_GetObject("flags");\n'
        "    if (flags == NULL) return PyLong_FromLong(r);\n"
        "    r += 1;\n"
        '    PyObject *opt = PyObject_GetAttrString(flags, "optimize");\n'
        "    if (opt != NULL && PyLong_AsLong(opt) == 0) r += 2;\n"
        '    if (PySys_GetObject("nonexistent_attr_xyz") == NULL) r += 4;\n'
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", sf_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "sfdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_sfdemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_genericgetdict_extension(tmp_path: Path) -> Path:
    # Behavioral regression for PyObject_GenericGetDict (batch 16). A module-level
    # METH_VARARGS function receives the module as `self`; its __dict__ is the
    # module namespace, which holds the function "check". check() returns 3:
    #   1  PyObject_GenericGetDict(self, NULL) is a non-NULL dict
    #   2  that dict contains this module's own "check" entry
    return _compile_extension(
        tmp_path,
        "gddemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *gd_check(PyObject *self, PyObject *args) {\n"
        "    (void)args;\n"
        "    long r = 0;\n"
        "    PyObject *d = PyObject_GenericGetDict(self, NULL);\n"
        "    if (d == NULL) return PyLong_FromLong(r);\n"
        "    r += 1;\n"
        '    if (PyDict_GetItemString(d, "check") != NULL) r += 2;\n'
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", gd_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "gddemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_gddemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_seqiter_extension(tmp_path: Path) -> Path:
    # Behavioral regression for PySeqIter_New (batch 17). Build a real sequence
    # iterator over a tuple and drive it through the C-API PyIter_Next path.
    # check() returns 1 when iterating (10,20,30) yields exactly those 3 values
    # (sum 60), then NULL.
    return _compile_extension(
        tmp_path,
        "sidemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *si_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    PyObject *t = PyTuple_New(3);\n"
        "    PyTuple_SetItem(t, 0, PyLong_FromLong(10));\n"
        "    PyTuple_SetItem(t, 1, PyLong_FromLong(20));\n"
        "    PyTuple_SetItem(t, 2, PyLong_FromLong(30));\n"
        "    PyObject *it = PySeqIter_New(t);\n"
        "    if (it == NULL) return PyLong_FromLong(-1);\n"
        "    long sum = 0; int count = 0; PyObject *item;\n"
        "    while ((item = PyIter_Next(it)) != NULL) {\n"
        "        sum += PyLong_AsLong(item);\n"
        "        if (++count > 10) break;\n"
        "    }\n"
        "    return PyLong_FromLong((sum == 60 && count == 3) ? 1 : 0);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", si_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "sidemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_sidemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_pymethod_extension(tmp_path: Path) -> Path:
    # Behavioral regression for PyMethod_New (batch 17). A module-level function
    # gets the module as self; PyMethod_New binds the module's own "helper"
    # function to self and the result must be a real callable. check() returns 7:
    #   1  the func object is reachable
    #   2  PyMethod_New(func, self) is non-NULL
    #   4  the bound method is callable
    return _compile_extension(
        tmp_path,
        "mndemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *mn_helper(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args; return PyLong_FromLong(42);\n"
        "}\n"
        "static PyObject *mn_check(PyObject *self, PyObject *args) {\n"
        "    (void)args;\n"
        "    long r = 0;\n"
        '    PyObject *h = PyObject_GetAttrString(self, "helper");\n'
        "    if (h == NULL) return PyLong_FromLong(r);\n"
        "    r += 1;\n"
        "    PyObject *bm = PyMethod_New(h, self);\n"
        "    if (bm != NULL) r += 2;\n"
        "    if (bm != NULL && PyCallable_Check(bm)) r += 4;\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"helper", mn_helper, METH_VARARGS, ""},\n'
        '    {"check", mn_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "mndemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_mndemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_batch18_extension(tmp_path: Path) -> Path:
    # Behavioral regression for batch 18 host symbols (PyDict_Copy, PyDict_Merge,
    # PyUnicode_Format, PyObject_GenericGetAttr/SetAttr). check() returns 15:
    #   1  PyDict_Copy is a distinct dict carrying the original's key
    #   2  PyDict_Merge(override=1) adds the other dict's key
    #   4  PyUnicode_Format("%d", (42,)) == "42"
    #   8  PyObject_GenericSetAttr then GenericGetAttr round-trips on self
    return _compile_extension(
        tmp_path,
        "b18demo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *b18_check(PyObject *self, PyObject *args) {\n"
        "    (void)args;\n"
        "    long r = 0;\n"
        "    PyObject *d = PyDict_New();\n"
        '    PyDict_SetItemString(d, "a", PyLong_FromLong(1));\n'
        "    PyObject *c = PyDict_Copy(d);\n"
        '    if (c != NULL && c != d && PyDict_GetItemString(c, "a") != NULL) r += 1;\n'
        "    PyObject *e = PyDict_New();\n"
        '    PyDict_SetItemString(e, "b", PyLong_FromLong(2));\n'
        '    if (PyDict_Merge(d, e, 1) == 0 && PyDict_GetItemString(d, "b") != NULL) r += 2;\n'
        '    PyObject *fmt = PyUnicode_FromString("%d");\n'
        "    PyObject *ta = PyTuple_New(1);\n"
        "    PyTuple_SetItem(ta, 0, PyLong_FromLong(42));\n"
        "    PyObject *s = PyUnicode_Format(fmt, ta);\n"
        "    if (s != NULL) {\n"
        "        const char *cs = PyUnicode_AsUTF8(s);\n"
        "        if (cs != NULL && cs[0]=='4' && cs[1]=='2' && cs[2]=='\\0') r += 4;\n"
        "    }\n"
        '    PyObject *nm = PyUnicode_FromString("zz");\n'
        "    if (PyObject_GenericSetAttr(self, nm, PyLong_FromLong(9)) == 0) {\n"
        "        PyObject *got = PyObject_GenericGetAttr(self, nm);\n"
        "        if (got != NULL && PyLong_AsLong(got) == 9) r += 8;\n"
        "    }\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", b18_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "b18demo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_b18demo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_batch19_extension(tmp_path: Path) -> Path:
    # Behavioral regression for batch 19 host symbols (PySlice_New,
    # PySlice_GetIndicesEx, PyArg_UnpackTuple, PyDictProxy_New, PyObject_Init).
    # check() returns 31:
    #   1  slice(1,8,2) over len 10 -> start1 stop8 step2 slicelen4
    #   2  slice(None,None,None) over len 5 -> 0,5,1,5
    #   4  PyArg_UnpackTuple((10,20)) -> 10,20
    #   8  PyDictProxy_New(d) is a readable mapping
    #  16  PyObject_Init returns its op (passthrough on a fresh alloc)
    return _compile_extension(
        tmp_path,
        "b19demo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *b19_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long r = 0;\n"
        "    Py_ssize_t st, sp, stp, sln;\n"
        "    PyObject *sl = PySlice_New(PyLong_FromLong(1), PyLong_FromLong(8), PyLong_FromLong(2));\n"
        "    if (sl != NULL && PySlice_GetIndicesEx(sl, 10, &st, &sp, &stp, &sln) == 0\n"
        "        && st==1 && sp==8 && stp==2 && sln==4) r += 1;\n"
        "    PyObject *sl2 = PySlice_New(NULL, NULL, NULL);\n"
        "    if (sl2 != NULL && PySlice_GetIndicesEx(sl2, 5, &st, &sp, &stp, &sln) == 0\n"
        "        && st==0 && sp==5 && stp==1 && sln==5) r += 2;\n"
        "    PyObject *t = PyTuple_New(2);\n"
        "    PyTuple_SetItem(t, 0, PyLong_FromLong(10));\n"
        "    PyTuple_SetItem(t, 1, PyLong_FromLong(20));\n"
        "    PyObject *a = NULL, *b = NULL;\n"
        '    if (PyArg_UnpackTuple(t, "x", 2, 2, &a, &b) && a && b\n'
        "        && PyLong_AsLong(a)==10 && PyLong_AsLong(b)==20) r += 4;\n"
        "    PyObject *d = PyDict_New();\n"
        '    PyDict_SetItemString(d, "k", PyLong_FromLong(99));\n'
        "    PyObject *proxy = PyDictProxy_New(d);\n"
        '    if (proxy != NULL && PyDict_GetItemString(proxy, "k") != NULL) r += 8;\n'
        "    PyObject *fresh = _PyObject_New(&PyType_Type);\n"
        "    if (fresh != NULL && PyObject_Init(fresh, &PyType_Type) == fresh) r += 16;\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", b19_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "b19demo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_b19demo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_batch2021_extension(tmp_path: Path) -> Path:
    # Behavioral regression for batch 20/21 host surface (PyUnicode_KIND,
    # PyUnicode_READ_CHAR, PyUnicode_1BYTE_DATA, PyNumber_Divmod, _Py_HashDouble) —
    # the symbols that let all 98 numpy _core files compile + link. check()==15:
    #   1  KIND==1 and READ_CHAR reads the right ASCII codepoints
    #   2  1BYTE_DATA is the UTF-8 byte buffer
    #   4  PyNumber_Divmod(17,5) == (3,2)
    #   8  _Py_HashDouble(NULL,2.0)==2 (CPython congruence: hash(2.0)==hash(2))
    return _compile_extension(
        tmp_path,
        "b21demo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *b21_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long r = 0;\n"
        '    PyObject *s = PyUnicode_FromString("Abc");\n'
        "    if (PyUnicode_KIND(s)==1 && PyUnicode_READ_CHAR(s,0)=='A'\n"
        "        && PyUnicode_READ_CHAR(s,2)=='c') r += 1;\n"
        "    const char *data = (const char *)PyUnicode_1BYTE_DATA(s);\n"
        "    if (data != NULL && data[0]=='A' && data[1]=='b') r += 2;\n"
        "    PyObject *dm = PyNumber_Divmod(PyLong_FromLong(17), PyLong_FromLong(5));\n"
        "    if (dm != NULL && PyLong_AsLong(PyTuple_GetItem(dm,0))==3\n"
        "        && PyLong_AsLong(PyTuple_GetItem(dm,1))==2) r += 4;\n"
        "    if (_Py_HashDouble(NULL, 2.0) == 2) r += 8;\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", b21_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "b21demo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_b21demo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_unicode_writer_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "writerdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "#include <string.h>\n"
        "static PyObject *writer_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long score = 0;\n"
        "    PyUnicodeWriter *w = PyUnicodeWriter_Create(2);\n"
        '    PyObject *emoji = PyUnicode_FromString("\\xf0\\x9f\\x99\\x82z");\n'
        "    if (w != NULL\n"
        "        && PyUnicodeWriter_WriteChar(w, '\"') == 0\n"
        '        && PyUnicodeWriter_WriteUTF8(w, "h\\xc3\\xa9", 3) == 0\n'
        "        && PyUnicodeWriter_WriteSubstring(w, emoji, 0, 1) == 0\n"
        "        && PyUnicodeWriter_WriteStr(w, PyLong_FromLong(42)) == 0\n"
        "        && PyUnicodeWriter_WriteChar(w, '\"') == 0) {\n"
        "        PyObject *text = PyUnicodeWriter_Finish(w);\n"
        "        Py_ssize_t n = 0;\n"
        "        const char *raw = PyUnicode_AsUTF8AndSize(text, &n);\n"
        '        const char expected[] = "\\"h\\xc3\\xa9\\xf0\\x9f\\x99\\x82" "42\\"";\n'
        "        if (raw != NULL && n == 11 && strcmp(raw, expected) == 0) score += 1;\n"
        "    } else {\n"
        "        PyUnicodeWriter_Discard(w);\n"
        "    }\n"
        "    PyUnicodeWriter *stable = PyUnicodeWriter_Create(0);\n"
        '    if (stable != NULL && PyUnicodeWriter_WriteUTF8(stable, "ok", 2) == 0\n'
        '        && PyUnicodeWriter_WriteUTF8(stable, "\\xff", 1) == -1\n'
        "        && PyErr_ExceptionMatches(PyExc_UnicodeDecodeError)) {\n"
        "        PyErr_Clear();\n"
        "        PyObject *text = PyUnicodeWriter_Finish(stable);\n"
        "        const char *raw = PyUnicode_AsUTF8(text);\n"
        '        if (raw != NULL && strcmp(raw, "ok") == 0) score += 2;\n'
        "    } else {\n"
        "        PyUnicodeWriter_Discard(stable);\n"
        "    }\n"
        "    const char embedded[] = {'A', '\\0', (char)0xc3, (char)0xa9};\n"
        "    PyObject *mixed = PyUnicode_FromStringAndSize(embedded, 4);\n"
        "    int kind = PyUnicode_KIND(mixed);\n"
        "    void *data = PyUnicode_DATA(mixed);\n"
        "    if (PyUnicode_GET_LENGTH(mixed) == 3\n"
        "        && PyUnicode_READ(kind, data, 0) == 'A'\n"
        "        && PyUnicode_READ(kind, data, 1) == 0\n"
        "        && PyUnicode_READ(kind, data, 2) == 0xe9) score += 4;\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", writer_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "writerdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_writerdemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_decode_heaptype_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "decodeheapdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "#include <string.h>\n"
        'PyDoc_STRVAR(heap_doc, "module-associated heap type");\n'
        "static PyModuleDef module;\n"
        "static PyObject *HeapType = NULL;\n"
        "static int heap_traverse(PyObject *self, visitproc visit, void *arg) {\n"
        "    Py_VISIT(Py_TYPE(self));\n"
        "    return 0;\n"
        "}\n"
        "static PyType_Slot heap_slots[] = {\n"
        "    {Py_tp_doc, (void *)heap_doc},\n"
        "    {Py_tp_traverse, (void *)heap_traverse},\n"
        "    {Py_tp_new, (void *)PyType_GenericNew},\n"
        "    {0, NULL}\n"
        "};\n"
        "static PyType_Spec heap_spec = {\n"
        '    "decodeheapdemo.Heap", sizeof(PyObject), 0,\n'
        "    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HAVE_GC, heap_slots\n"
        "};\n"
        "static PyObject *decode_check(PyObject *self, PyObject *args) {\n"
        "    (void)args;\n"
        "    long score = 0;\n"
        '    PyObject *utf8 = PyUnicode_DecodeUTF8("h\\xc3\\xa9", 3, NULL);\n'
        "    if (utf8 != NULL && PyUnicode_GetLength(utf8) == 2\n"
        '        && strcmp(PyUnicode_AsUTF8(utf8), "h\\xc3\\xa9") == 0) score += 1;\n'
        "    const char latin1[] = {(char)0xe9};\n"
        '    PyObject *latin = PyUnicode_Decode(latin1, 1, "latin-1", NULL);\n'
        '    if (latin != NULL && strcmp(PyUnicode_AsUTF8(latin), "\\xc3\\xa9") == 0) score += 2;\n'
        '    if (PyUnicode_DecodeUTF8("\\xff", 1, NULL) == NULL\n'
        "        && PyErr_ExceptionMatches(PyExc_UnicodeDecodeError)) {\n"
        "        score += 4;\n"
        "        PyErr_Clear();\n"
        "    }\n"
        '    if (PyUnicode_Decode("a\\xff", 2, "ascii", NULL) == NULL\n'
        "        && PyErr_ExceptionMatches(PyExc_UnicodeDecodeError)) {\n"
        "        score += 16;\n"
        "        PyErr_Clear();\n"
        "    }\n"
        "    PyObject *dict = PyDict_New();\n"
        '    PyDict_SetItemString(dict, "x", PyLong_FromLong(1));\n'
        "    PyDict_Clear(dict);\n"
        "    if (PyDict_Size(dict) == 0\n"
        "        && PyType_GetModuleByDef((PyTypeObject *)HeapType, &module) == self) score += 8;\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", decode_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static int module_exec(PyObject *m) {\n"
        "    HeapType = PyType_FromModuleAndSpec(m, &heap_spec, NULL);\n"
        "    if (HeapType == NULL) return -1;\n"
        '    return PyModule_AddObjectRef(m, "Heap", HeapType);\n'
        "}\n"
        "static PyModuleDef_Slot module_slots[] = {\n"
        "    {Py_mod_exec, module_exec}, {0, NULL}\n"
        "};\n"
        "static PyModuleDef module = {\n"
        '    PyModuleDef_HEAD_INIT, "decodeheapdemo", NULL, 1, M, module_slots\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_decodeheapdemo(void) {\n"
        "    return PyModuleDef_Init(&module);\n"
        "}\n",
    )


def _compile_simplejson_final_api_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "sjfinaldemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *final_check(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    PyObject *target = NULL;\n"
        '    if (!PyArg_ParseTuple(args, "O", &target)) return NULL;\n'
        "    long score = 0;\n"
        '    PyObject *name = PyUnicode_FromString("combine");\n'
        "    PyObject *a = PyLong_FromLong(2);\n"
        "    PyObject *b = PyLong_FromLong(3);\n"
        "    PyObject *called = PyObject_CallMethodObjArgs(target, name, a, b, NULL);\n"
        "    if (called != NULL && PyLong_AsLong(called) == 23) score += 1;\n"
        "    Py_XDECREF(called); Py_DECREF(b); Py_DECREF(a); Py_DECREF(name);\n"
        "    PyObject *empty = PyUnicode_New(0, 127);\n"
        "    if (empty != NULL && PyUnicode_GetLength(empty) == 0) score += 2;\n"
        "    Py_XDECREF(empty);\n"
        "    PyObject *one = PyUnicode_New(1, 127);\n"
        "    if (one != NULL) PyUnicode_1BYTE_DATA(one)[0] = 'x';\n"
        "    if (one != NULL && PyUnicode_CompareWithASCIIString(one, \"x\") == 0) score += 4;\n"
        "    Py_XDECREF(one);\n"
        "    if (PyUnicode_New(1, 255) == NULL\n"
        "        && PyErr_ExceptionMatches(PyExc_NotImplementedError)) {\n"
        "        score += 16;\n"
        "        PyErr_Clear();\n"
        "    }\n"
        "    if (Py_IS_FINITE(1.0) && !Py_IS_FINITE(INFINITY)) score += 8;\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", final_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "sjfinaldemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_sjfinaldemo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_compiled_module_import_extension(tmp_path: Path) -> Path:
    site = _compile_extension(
        tmp_path,
        "compiledimportdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *lookup(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        '    PyObject *module = PyImport_ImportModule("depmod");\n'
        "    if (module == NULL) return NULL;\n"
        '    PyObject *again = PyImport_ImportModule("depmod");\n'
        "    if (again == NULL || again != module) {\n"
        "        Py_XDECREF(again); Py_DECREF(module);\n"
        '        PyErr_SetString(PyExc_RuntimeError, "module identity changed");\n'
        "        return NULL;\n"
        "    }\n"
        "    Py_DECREF(again);\n"
        '    PyObject *function = PyObject_GetAttrString(module, "value");\n'
        "    Py_DECREF(module);\n"
        "    if (function == NULL) return NULL;\n"
        "    PyObject *value = PyObject_CallNoArgs(function);\n"
        "    Py_DECREF(function);\n"
        "    return value;\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"lookup", lookup, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "compiledimportdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_compiledimportdemo(void) {\n"
        "    return PyModule_Create(&mod);\n"
        "}\n",
    )
    (site / "depmod.py").write_text(
        "VALUE = 41\n\n" "def value():\n" "    return VALUE\n",
        encoding="utf-8",
    )
    return site


def _compile_builtin_module_import_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "builtinimportdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *lookup(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        '    PyObject *module = PyImport_ImportModule("math");\n'
        "    if (module == NULL) return NULL;\n"
        '    PyObject *function = PyObject_GetAttrString(module, "floor");\n'
        "    Py_DECREF(module);\n"
        "    if (function == NULL) return NULL;\n"
        "    PyObject *argument = PyFloat_FromDouble(7.75);\n"
        "    if (argument == NULL) { Py_DECREF(function); return NULL; }\n"
        "    PyObject *value = PyObject_CallOneArg(function, argument);\n"
        "    Py_DECREF(argument); Py_DECREF(function);\n"
        "    return value;\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"lookup", lookup, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "builtinimportdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_builtinimportdemo(void) {\n"
        "    return PyModule_Create(&mod);\n"
        "}\n",
    )


def _compile_builtin_module_graph_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "builtinmodulegraphdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        '    const char *modules[] = {"math", "sys", "time", "gc", "copy"};\n'
        '    const char *attrs[] = {"floor", "getdefaultencoding", "perf_counter", "collect", "copy"};\n'
        "    long found = 0;\n"
        "    for (long i = 0; i < 5; i++) {\n"
        "        PyObject *module = PyImport_ImportModule(modules[i]);\n"
        "        if (module == NULL) return NULL;\n"
        "        PyObject *attr = PyObject_GetAttrString(module, attrs[i]);\n"
        "        Py_DECREF(module);\n"
        "        if (attr == NULL) return NULL;\n"
        "        found += 1;\n"
        "        Py_DECREF(attr);\n"
        "    }\n"
        "    return PyLong_FromLong(found);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "builtinmodulegraphdemo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_builtinmodulegraphdemo(void) {\n"
        "    return PyModule_Create(&mod);\n"
        "}\n",
    )


def _compile_batch22_extension(tmp_path: Path) -> Path:
    # Behavioral regression for batch 22 host symbols (PyLong_FromUnicodeObject,
    # PyFloat_FromString, PyLong_AsLongLongAndOverflow, PySlice_AdjustIndices) —
    # introduced by numpy's now-compiling C++ umath layer. PyFloat_FromString
    # parses as float(str): whitespace, PEP 515 underscores, correctly rounded
    # digits, inf, and ValueError for bad text. check()==255.
    return _compile_extension(
        tmp_path,
        "b22demo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyObject *b22_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long r = 0;\n"
        '    PyObject *li = PyLong_FromUnicodeObject(PyUnicode_FromString("42"), 10);\n'
        "    if (li != NULL && PyLong_AsLong(li) == 42) r += 1;\n"
        '    PyObject *fl = PyFloat_FromString(PyUnicode_FromString("3.5"));\n'
        "    if (fl != NULL && PyFloat_AsDouble(fl) == 3.5) r += 2;\n"
        '    PyObject *spaced = PyFloat_FromString(PyUnicode_FromString(" 1_000.25\\n"));\n'
        "    if (spaced != NULL && PyFloat_AsDouble(spaced) == 1000.25) r += 16;\n"
        '    PyObject *rounded = PyFloat_FromString(PyUnicode_FromString("0.3"));\n'
        "    if (rounded != NULL && PyFloat_AsDouble(rounded) == 0.3) r += 32;\n"
        '    PyObject *inf = PyFloat_FromString(PyUnicode_FromString("-inf"));\n'
        "    if (inf != NULL && PyFloat_AsDouble(inf) < -1e308) r += 64;\n"
        '    if (PyFloat_FromString(PyUnicode_FromString("1__0")) == NULL\n'
        "        && PyErr_ExceptionMatches(PyExc_ValueError)) {\n"
        "        r += 128;\n"
        "        PyErr_Clear();\n"
        "    }\n"
        "    int ov = 5;\n"
        "    long long v = PyLong_AsLongLongAndOverflow(PyLong_FromLong(7), &ov);\n"
        "    if (v == 7 && ov == 0) r += 4;\n"
        "    Py_ssize_t st = 2, sp = 8;\n"
        "    Py_ssize_t sln = PySlice_AdjustIndices(10, &st, &sp, 2);\n"
        "    if (sln == 3 && st == 2 && sp == 8) r += 8;\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", b22_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "b22demo", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_b22demo(void) { return PyModule_Create(&mod); }\n",
    )


def _compile_settype_extension(tmp_path: Path) -> Path:
    # Behavioral regression for Py_SET_TYPE -> pcc_capi_set_type (batch 23) — the
    # sole symbol that was undefined when link-testing numpy's full _core.
    # check() returns 3: a fresh Foo instance reports type Foo, then after
    # Py_SET_TYPE(o, &BarType) reports type Bar.
    return _compile_extension(
        tmp_path,
        "stdemo2",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "typedef struct { PyObject_HEAD long v; } FooObject;\n"
        "static PyTypeObject FooType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "stdemo2.Foo", .tp_basicsize = sizeof(FooObject),\n'
        "    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_new = PyType_GenericNew,\n"
        "};\n"
        "static PyTypeObject BarType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "stdemo2.Bar", .tp_basicsize = sizeof(FooObject),\n'
        "    .tp_flags = Py_TPFLAGS_DEFAULT, .tp_new = PyType_GenericNew,\n"
        "};\n"
        "static PyObject *st2_check(PyObject *self, PyObject *args) {\n"
        "    (void)self; (void)args;\n"
        "    long r = 0;\n"
        "    PyObject *o = PyType_GenericNew(&FooType, NULL, NULL);\n"
        "    if (o == NULL) return PyLong_FromLong(-1);\n"
        "    if (Py_TYPE(o) == &FooType) r += 1;\n"
        "    Py_SET_TYPE(o, &BarType);\n"
        "    if (Py_TYPE(o) == &BarType) r += 2;\n"
        "    return PyLong_FromLong(r);\n"
        "}\n"
        "static PyMethodDef M[] = {\n"
        '    {"check", st2_check, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}\n'
        "};\n"
        "static PyModuleDef mod = {\n"
        '    PyModuleDef_HEAD_INIT, "stdemo2", NULL, -1, M,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_stdemo2(void) {\n"
        "    if (PyType_Ready(&FooType) < 0) return NULL;\n"
        "    if (PyType_Ready(&BarType) < 0) return NULL;\n"
        "    return PyModule_Create(&mod);\n"
        "}\n",
    )


def _compile_multiphase_extension(tmp_path: Path) -> Path:
    # Behavioral regression for PEP 489 multi-phase init: PyInit returns
    # PyModuleDef_Init(&def) with a Py_mod_exec slot; the loader must build the
    # module + run the exec slot (where numpy's _multiarray_umath registers its
    # types). The exec slot here registers `answer` = 42. main asserts
    # mpdemo.answer == 42, proving the slot ran.
    return _compile_extension(
        tmp_path,
        "mpdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static int mp_exec(PyObject *m) {\n"
        '    PyModule_AddObject(m, "answer", PyLong_FromLong(42));\n'
        "    return 0;\n"
        "}\n"
        "static PyModuleDef_Slot mp_slots[] = {\n"
        "    {Py_mod_exec, (void *)mp_exec}, {0, NULL}\n"
        "};\n"
        "static PyModuleDef mpmod = {\n"
        '    PyModuleDef_HEAD_INIT, "mpdemo", NULL, 0, NULL, mp_slots, NULL, NULL, NULL\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_mpdemo(void) { return PyModuleDef_Init(&mpmod); }\n",
    )


def _compile_capsule_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "capsdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "\n"
        "static long secret = 37;\n"
        "static long context_secret = 11;\n"
        "static long destructor_secret = 13;\n"
        "static long destructor_hits = 0;\n"
        "\n"
        "static void capsdemo_destructor(PyObject *capsule) {\n"
        '    long *ptr = (long *)PyCapsule_GetPointer(capsule, "capsdemo.destruct");\n'
        "    if (ptr != NULL) destructor_hits += *ptr;\n"
        "}\n"
        "\n"
        "static PyObject *capsdemo_value(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        '    PyObject *capsule = PyCapsule_New(&secret, "capsdemo.secret", NULL);\n'
        "    if (capsule == NULL) return NULL;\n"
        '    if (!PyCapsule_IsValid(capsule, "capsdemo.secret")) {\n'
        "        Py_DECREF(capsule);\n"
        "        return NULL;\n"
        "    }\n"
        '    long *ptr = (long *)PyCapsule_GetPointer(capsule, "capsdemo.secret");\n'
        "    Py_DECREF(capsule);\n"
        "    if (ptr == NULL) return NULL;\n"
        "    return PyLong_FromLong(*ptr);\n"
        "}\n"
        "\n"
        "static PyObject *capsdemo_context_score(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        '    PyObject *capsule = PyCapsule_New(&secret, "capsdemo.secret", NULL);\n'
        "    if (capsule == NULL) return NULL;\n"
        "    if (!PyCapsule_CheckExact(capsule)) {\n"
        "        Py_DECREF(capsule);\n"
        '        PyErr_SetString(PyExc_RuntimeError, "capsule check failed");\n'
        "        return NULL;\n"
        "    }\n"
        "    if (PyCapsule_GetContext(capsule) != NULL || PyErr_Occurred()) {\n"
        "        Py_DECREF(capsule);\n"
        '        PyErr_SetString(PyExc_RuntimeError, "unexpected initial capsule context");\n'
        "        return NULL;\n"
        "    }\n"
        "    if (PyCapsule_SetContext(capsule, &context_secret) != 0) {\n"
        "        Py_DECREF(capsule);\n"
        "        return NULL;\n"
        "    }\n"
        "    long *ctx = (long *)PyCapsule_GetContext(capsule);\n"
        "    if (ctx == NULL || *ctx != 11) {\n"
        "        Py_DECREF(capsule);\n"
        '        PyErr_SetString(PyExc_RuntimeError, "capsule context mismatch");\n'
        "        return NULL;\n"
        "    }\n"
        '    if (PyCapsule_SetName(capsule, "capsdemo.renamed") != 0) {\n'
        "        Py_DECREF(capsule);\n"
        "        return NULL;\n"
        "    }\n"
        '    if (PyCapsule_IsValid(capsule, "capsdemo.secret")) {\n'
        "        Py_DECREF(capsule);\n"
        '        PyErr_SetString(PyExc_RuntimeError, "old capsule name still valid");\n'
        "        return NULL;\n"
        "    }\n"
        '    long *ptr = (long *)PyCapsule_GetPointer(capsule, "capsdemo.renamed");\n'
        "    if (ptr == NULL || *ptr != 37) {\n"
        "        Py_DECREF(capsule);\n"
        '        PyErr_SetString(PyExc_RuntimeError, "renamed capsule pointer mismatch");\n'
        "        return NULL;\n"
        "    }\n"
        "    const char *name = PyCapsule_GetName(capsule);\n"
        "    if (name == NULL || name[9] != 'r') {\n"
        "        Py_DECREF(capsule);\n"
        '        PyErr_SetString(PyExc_RuntimeError, "renamed capsule name mismatch");\n'
        "        return NULL;\n"
        "    }\n"
        "    Py_DECREF(capsule);\n"
        "    return PyLong_FromLong(*ptr + *ctx);\n"
        "}\n"
        "\n"
        "static PyObject *capsdemo_destructor_score(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    destructor_hits = 0;\n"
        '    PyObject *capsule = PyCapsule_New(&destructor_secret, "capsdemo.destruct", capsdemo_destructor);\n'
        "    if (capsule == NULL) return NULL;\n"
        "    Py_DECREF(capsule);\n"
        "    return PyLong_FromLong(destructor_hits);\n"
        "}\n"
        "\n"
        "static PyObject *capsdemo_pointer_score(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    long score = 0;\n"
        '    PyObject *capsule = PyCapsule_New(&secret, "capsdemo.ptr", capsdemo_destructor);\n'
        "    if (capsule == NULL) return NULL;\n"
        "    if (PyCapsule_GetDestructor(capsule) == capsdemo_destructor) score += 1;\n"
        "    if (PyCapsule_SetPointer(capsule, &context_secret) == 0) score += 2;\n"
        '    long *ptr = (long *)PyCapsule_GetPointer(capsule, "capsdemo.ptr");\n'
        "    if (ptr != NULL && *ptr == 11) score += 4;\n"
        "    if (PyCapsule_SetDestructor(capsule, NULL) == 0) score += 8;\n"
        "    if (PyCapsule_GetDestructor(capsule) == NULL && PyErr_Occurred() == NULL) score += 16;\n"
        "    Py_DECREF(capsule);\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "\n"
        "static PyMethodDef CapsDemoMethods[] = {\n"
        '    {"value", capsdemo_value, METH_VARARGS, "read through a capsule"},\n'
        '    {"context_score", capsdemo_context_score, METH_VARARGS, "read capsule context"},\n'
        '    {"destructor_score", capsdemo_destructor_score, METH_VARARGS, "run capsule destructor"},\n'
        '    {"pointer_score", capsdemo_pointer_score, METH_VARARGS, "set/get capsule pointer and destructor"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef capsmodule = {\n"
        '    PyModuleDef_HEAD_INIT, "capsdemo", NULL, -1, CapsDemoMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_capsdemo(void) {\n"
        "    return PyModule_Create(&capsmodule);\n"
        "}\n",
    )


def _compile_capsule_import_extensions(tmp_path: Path) -> Path:
    site = _compile_extension(
        tmp_path,
        "capiprov",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "\n"
        "static long secret = 73;\n"
        "static long capiprov_add_bias(long value) { return value + 78; }\n"
        "static void *api_table[] = {(void *)capiprov_add_bias, &secret};\n"
        "\n"
        "static PyMethodDef ProviderMethods[] = {\n"
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef providermodule = {\n"
        '    PyModuleDef_HEAD_INIT, "capiprov", NULL, -1, ProviderMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_capiprov(void) {\n"
        "    PyObject *module = PyModule_Create(&providermodule);\n"
        "    if (module == NULL) return NULL;\n"
        '    PyObject *capsule = PyCapsule_New(&secret, "capiprov._API", NULL);\n'
        "    if (capsule == NULL) return NULL;\n"
        '    if (PyModule_AddObject(module, "_API", capsule) != 0) return NULL;\n'
        '    capsule = PyCapsule_New(api_table, "capiprov._TABLE", NULL);\n'
        "    if (capsule == NULL) return NULL;\n"
        '    if (PyModule_AddObject(module, "_TABLE", capsule) != 0) return NULL;\n'
        "    return module;\n"
        "}\n",
    )
    _compile_extension(
        tmp_path,
        "capicons",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "\n"
        "static PyObject *capicons_value(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        '    long *ptr = (long *)PyCapsule_Import("capiprov._API", 0);\n'
        "    if (ptr == NULL) return NULL;\n"
        "    return PyLong_FromLong(*ptr);\n"
        "}\n"
        "\n"
        "static PyObject *capicons_table_score(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        '    void **api = (void **)PyCapsule_Import("capiprov._TABLE", 0);\n'
        "    if (api == NULL) return NULL;\n"
        "    long (*add_bias)(long) = (long (*)(long))api[0];\n"
        "    long *ptr = (long *)api[1];\n"
        "    if (add_bias == NULL || ptr == NULL) return NULL;\n"
        "    return PyLong_FromLong(add_bias(*ptr));\n"
        "}\n"
        "\n"
        "static PyMethodDef ConsumerMethods[] = {\n"
        '    {"value", capicons_value, METH_VARARGS, "read provider API capsule"},\n'
        '    {"table_score", capicons_table_score, METH_VARARGS, "read provider API table"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef consumermodule = {\n"
        '    PyModuleDef_HEAD_INIT, "capicons", NULL, -1, ConsumerMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_capicons(void) {\n"
        "    return PyModule_Create(&consumermodule);\n"
        "}\n",
    )
    return site


def _compile_numpy_capi_provider_extensions(tmp_path: Path) -> Path:
    site = _compile_extension_source(
        tmp_path,
        "pccnpapi",
        REPO / "utils" / "pcc_numpy_capi_provider" / "pccnpapi.c",
    )
    _compile_extension(
        tmp_path,
        "pccnpcons",
        (
            Path(__file__).resolve().parent
            / "fixtures"
            / "native_extensions"
            / "pccnpcons.c"
        ).read_text(encoding="utf-8"),
    )
    return site


def _compile_feature_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "featuredemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "\n"
        "static long init_count = 0;\n"
        "\n"
        "static PyObject *feature_count(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    return PyLong_FromLong(init_count);\n"
        "}\n"
        "\n"
        "static PyObject *feature_echo(PyObject *self, PyObject *args) {\n"
        "    const char *value = NULL;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "s", &value)) return NULL;\n'
        "    return PyUnicode_FromString(value);\n"
        "}\n"
        "\n"
        "static PyObject *feature_add(PyObject *self, PyObject *args) {\n"
        "    long a = 0;\n"
        "    long b = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "ll", &a, &b)) return NULL;\n'
        "    return PyLong_FromLong(a + b);\n"
        "}\n"
        "\n"
        "static PyObject *feature_return_none(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    Py_RETURN_NONE;\n"
        "}\n"
        "\n"
        "static PyObject *feature_return_true(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    Py_RETURN_TRUE;\n"
        "}\n"
        "\n"
        "static PyObject *feature_return_false(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    Py_RETURN_FALSE;\n"
        "}\n"
        "\n"
        "static PyObject *feature_return_notimplemented(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    Py_RETURN_NOTIMPLEMENTED;\n"
        "}\n"
        "\n"
        "static PyObject *feature_identity_score(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    long score = 0;\n"
        "    score += Py_IsNone(Py_None) ? 1 : 0;\n"
        "    score += Py_IsTrue(Py_True) ? 10 : 0;\n"
        "    score += Py_IsFalse(Py_False) ? 100 : 0;\n"
        "    score += Py_Is(Py_NotImplemented, Py_NotImplemented) ? 1000 : 0;\n"
        "    score += !Py_Is(Py_None, Py_False) ? 10000 : 0;\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "\n"
        "static PyObject *feature_fail(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        '    PyErr_SetString(PyExc_RuntimeError, "feature method failed");\n'
        "    return NULL;\n"
        "}\n"
        "\n"
        "static PyMethodDef FeatureMethods[] = {\n"
        '    {"count", feature_count, METH_VARARGS, "return init count"},\n'
        '    {"echo", feature_echo, METH_VARARGS, "echo a string"},\n'
        '    {"add", feature_add, METH_VARARGS, "add two ints"},\n'
        '    {"return_none", feature_return_none, METH_VARARGS, "return None"},\n'
        '    {"return_true", feature_return_true, METH_VARARGS, "return True"},\n'
        '    {"return_false", feature_return_false, METH_VARARGS, "return False"},\n'
        '    {"return_notimplemented", feature_return_notimplemented, METH_VARARGS, "return NotImplemented"},\n'
        '    {"identity_score", feature_identity_score, METH_VARARGS, "Py_Is macro smoke"},\n'
        '    {"fail", feature_fail, METH_VARARGS, "raise a RuntimeError"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef featuremodule = {\n"
        '    PyModuleDef_HEAD_INIT, "featuredemo", NULL, -1, FeatureMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_featuredemo(void) {\n"
        "    init_count += 1;\n"
        "    return PyModule_Create(&featuremodule);\n"
        "}\n",
    )


def _compile_buffer_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "bufdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "\n"
        "static PyObject *buffer_sum(PyObject *self, PyObject *args) {\n"
        "    PyObject *obj = NULL;\n"
        "    Py_buffer view;\n"
        "    long total = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &obj)) return NULL;\n'
        "    if (PyObject_GetBuffer(obj, &view, PyBUF_SIMPLE) != 0) return NULL;\n"
        "    unsigned char *data = (unsigned char *)view.buf;\n"
        "    for (Py_ssize_t i = 0; i < view.len; i++) {\n"
        "        total += data[i];\n"
        "    }\n"
        "    PyBuffer_Release(&view);\n"
        "    return PyLong_FromLong(total);\n"
        "}\n"
        "\n"
        "static PyObject *buffer_writable(PyObject *self, PyObject *args) {\n"
        "    PyObject *obj = NULL;\n"
        "    Py_buffer view;\n"
        "    int ok = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &obj)) return NULL;\n'
        "    if (PyObject_GetBuffer(obj, &view, PyBUF_WRITABLE) != 0) {\n"
        "        PyErr_Clear();\n"
        "        return PyLong_FromLong(0);\n"
        "    }\n"
        "    ok = view.readonly == 0;\n"
        "    PyBuffer_Release(&view);\n"
        "    return PyLong_FromLong(ok);\n"
        "}\n"
        "\n"
        "static PyObject *buffer_metadata_score(PyObject *self, PyObject *args) {\n"
        "    PyObject *obj = NULL;\n"
        "    Py_buffer view;\n"
        "    long score = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &obj)) return NULL;\n'
        "    if (PyObject_GetBuffer(obj, &view, PyBUF_STRIDES | PyBUF_FORMAT) != 0) return NULL;\n"
        "    score += view.ndim == 1 ? 1 : 0;\n"
        "    score += view.itemsize == 1 ? 10 : 0;\n"
        "    score += view.shape != NULL ? view.shape[0] * 100 : 0;\n"
        "    score += view.strides != NULL ? view.strides[0] * 1000 : 0;\n"
        "    score += view.format != NULL && view.format[0] == 'B' ? 10000 : 0;\n"
        "    score += view.readonly ? 100000 : 200000;\n"
        "    score += view.len * 1000000;\n"
        "    PyBuffer_Release(&view);\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "\n"
        "static PyObject *buffer_view_sum(PyObject *self, PyObject *args) {\n"
        "    PyObject *obj = NULL;\n"
        "    PyObject *mv = NULL;\n"
        "    Py_buffer view;\n"
        "    long total = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &obj)) return NULL;\n'
        "    mv = PyMemoryView_FromObject(obj);\n"
        "    if (mv == NULL) return NULL;\n"
        "    if (PyObject_GetBuffer(mv, &view, PyBUF_SIMPLE) != 0) {\n"
        "        Py_DECREF(mv);\n"
        "        return NULL;\n"
        "    }\n"
        "    unsigned char *data = (unsigned char *)view.buf;\n"
        "    for (Py_ssize_t i = 0; i < view.len; i++) {\n"
        "        total += data[i];\n"
        "    }\n"
        "    PyBuffer_Release(&view);\n"
        "    Py_DECREF(mv);\n"
        "    return PyLong_FromLong(total);\n"
        "}\n"
        "\n"
        "static PyObject *buffer_from_memory_sum(PyObject *self, PyObject *args) {\n"
        "    static char raw[] = {7, 8, 9};\n"
        "    PyObject *mv = NULL;\n"
        "    Py_buffer view;\n"
        "    long total = 0;\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    mv = PyMemoryView_FromMemory(raw, 3, PyBUF_READ);\n"
        "    if (mv == NULL) return NULL;\n"
        "    if (PyObject_GetBuffer(mv, &view, PyBUF_SIMPLE) != 0) {\n"
        "        Py_DECREF(mv);\n"
        "        return NULL;\n"
        "    }\n"
        "    unsigned char *data = (unsigned char *)view.buf;\n"
        "    for (Py_ssize_t i = 0; i < view.len; i++) {\n"
        "        total += data[i];\n"
        "    }\n"
        "    PyBuffer_Release(&view);\n"
        "    Py_DECREF(mv);\n"
        "    return PyLong_FromLong(total);\n"
        "}\n"
        "\n"
        "static PyObject *buffer_from_memory_write_sum(PyObject *self, PyObject *args) {\n"
        "    static char raw[] = {1, 2, 3};\n"
        "    PyObject *mv = NULL;\n"
        "    Py_buffer view;\n"
        "    long total = 0;\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    mv = PyMemoryView_FromMemory(raw, 3, PyBUF_WRITE);\n"
        "    if (mv == NULL) return NULL;\n"
        "    if (PyObject_GetBuffer(mv, &view, PyBUF_WRITABLE) != 0) {\n"
        "        Py_DECREF(mv);\n"
        "        return NULL;\n"
        "    }\n"
        "    unsigned char *data = (unsigned char *)view.buf;\n"
        "    data[0] = 10;\n"
        "    for (Py_ssize_t i = 0; i < view.len; i++) {\n"
        "        total += data[i];\n"
        "    }\n"
        "    PyBuffer_Release(&view);\n"
        "    Py_DECREF(mv);\n"
        "    return PyLong_FromLong(total);\n"
        "}\n"
        "\n"
        "static PyObject *buffer_memoryview_inspect_score(PyObject *self, PyObject *args) {\n"
        "    PyObject *obj = NULL;\n"
        "    PyObject *mv = NULL;\n"
        "    PyObject *base = NULL;\n"
        "    Py_buffer *view = NULL;\n"
        "    long score = 0;\n"
        "    long total = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &obj)) return NULL;\n'
        "    mv = PyMemoryView_FromObject(obj);\n"
        "    if (mv == NULL) return NULL;\n"
        "    score += PyMemoryView_Check(mv) ? 1 : 0;\n"
        "    score += !PyMemoryView_Check(obj) ? 10 : 0;\n"
        "    base = PyMemoryView_GET_BASE(mv);\n"
        "    if (base == NULL) {\n"
        "        Py_DECREF(mv);\n"
        "        return NULL;\n"
        "    }\n"
        "    score += base == obj ? 100 : 0;\n"
        "    view = PyMemoryView_GET_BUFFER(mv);\n"
        "    if (view == NULL) {\n"
        "        Py_DECREF(mv);\n"
        "        return NULL;\n"
        "    }\n"
        "    unsigned char *data = (unsigned char *)view->buf;\n"
        "    for (Py_ssize_t i = 0; i < view->len; i++) {\n"
        "        total += data[i];\n"
        "    }\n"
        "    score += view->len * 1000;\n"
        "    score += view->ndim == 1 ? 10000 : 0;\n"
        "    score += view->shape != NULL && view->shape[0] == view->len ? 100000 : 0;\n"
        "    score += view->strides != NULL && view->strides[0] == 1 ? 1000000 : 0;\n"
        "    score += view->format != NULL && view->format[0] == 'B' ? 10000000 : 0;\n"
        "    score += view->readonly == 0 ? 100000000 : 0;\n"
        "    score += total * 100000000;\n"
        "    Py_DECREF(mv);\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "\n"
        "static PyObject *buffer_two_live_views_score(PyObject *self, PyObject *args) {\n"
        "    PyObject *left = NULL;\n"
        "    PyObject *right = NULL;\n"
        "    PyObject *left_mv = NULL;\n"
        "    PyObject *right_mv = NULL;\n"
        "    Py_buffer *left_view = NULL;\n"
        "    Py_buffer *right_view = NULL;\n"
        "    long score = 0;\n"
        "    (void)self;\n"
        "    if (!PyArg_ParseTuple(args, \"OO\", &left, &right)) return NULL;\n"
        "    left_mv = PyMemoryView_FromObject(left);\n"
        "    if (left_mv == NULL) return NULL;\n"
        "    right_mv = PyMemoryView_FromObject(right);\n"
        "    if (right_mv == NULL) {\n"
        "        Py_DECREF(left_mv);\n"
        "        return NULL;\n"
        "    }\n"
        "    left_view = PyMemoryView_GET_BUFFER(left_mv);\n"
        "    right_view = PyMemoryView_GET_BUFFER(right_mv);\n"
        "    if (left_view != NULL && right_view != NULL) score += 1;\n"
        "    if (left_view != right_view) score += 2;\n"
        "    if (left_view != NULL && left_view->obj == left) score += 4;\n"
        "    if (right_view != NULL && right_view->obj == right) score += 8;\n"
        "    if (left_view != NULL && left_view->len == 3\n"
        "            && ((unsigned char *)left_view->buf)[0] == 'A'\n"
        "            && ((unsigned char *)left_view->buf)[2] == 'C') score += 16;\n"
        "    if (right_view != NULL && right_view->len == 3\n"
        "            && ((unsigned char *)right_view->buf)[0] == 'x'\n"
        "            && ((unsigned char *)right_view->buf)[2] == 'z') score += 32;\n"
        "    if (PyMemoryView_GET_BASE(left_mv) == left\n"
        "            && PyMemoryView_GET_BASE(right_mv) == right) score += 64;\n"
        "    Py_DECREF(right_mv);\n"
        "    Py_DECREF(left_mv);\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "\n"
        "static PyObject *buffer_check_score(PyObject *self, PyObject *args) {\n"
        "    PyObject *bytes_obj = NULL;\n"
        "    PyObject *bytearray_obj = NULL;\n"
        "    PyObject *memoryview_obj = NULL;\n"
        "    PyObject *other = NULL;\n"
        "    long score = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "OOOO", &bytes_obj, &bytearray_obj, &memoryview_obj, &other)) return NULL;\n'
        "    score += PyObject_CheckBuffer(bytes_obj) ? 1 : 0;\n"
        "    score += PyObject_CheckBuffer(bytearray_obj) ? 10 : 0;\n"
        "    score += PyObject_CheckBuffer(memoryview_obj) ? 100 : 0;\n"
        "    score += !PyObject_CheckBuffer(other) ? 1000 : 0;\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "\n"
        "static PyMethodDef BufferMethods[] = {\n"
        '    {"sum", buffer_sum, METH_VARARGS, "sum bytes through the buffer API"},\n'
        '    {"writable", buffer_writable, METH_VARARGS, "request a writable buffer"},\n'
        '    {"metadata_score", buffer_metadata_score, METH_VARARGS, "buffer metadata smoke"},\n'
        '    {"view_sum", buffer_view_sum, METH_VARARGS, "sum through PyMemoryView_FromObject"},\n'
        '    {"from_memory_sum", buffer_from_memory_sum, METH_VARARGS, "sum PyMemoryView_FromMemory"},\n'
        '    {"from_memory_write_sum", buffer_from_memory_write_sum, METH_VARARGS, "writable PyMemoryView_FromMemory"},\n'
        '    {"memoryview_inspect_score", buffer_memoryview_inspect_score, METH_VARARGS, "memoryview inspect macro smoke"},\n'
        '    {"two_live_views_score", buffer_two_live_views_score, METH_VARARGS, "two live memoryviews keep distinct buffers"},\n'
        '    {"check_score", buffer_check_score, METH_VARARGS, "PyObject_CheckBuffer smoke"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef buffermodule = {\n"
        '    PyModuleDef_HEAD_INIT, "bufdemo", NULL, -1, BufferMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_bufdemo(void) {\n"
        "    return PyModule_Create(&buffermodule);\n"
        "}\n",
    )


def _compile_call_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "calldemo",
        "#include <Python.h>\n"
        "\n"
        "static PyObject *call_noargs(PyObject *self, PyObject *args) {\n"
        "    PyObject *callable = NULL;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &callable)) return NULL;\n'
        "    return PyObject_Call(callable, NULL, NULL);\n"
        "}\n"
        "\n"
        "static PyObject *call_object_noargs(PyObject *self, PyObject *args) {\n"
        "    PyObject *callable = NULL;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &callable)) return NULL;\n'
        "    return PyObject_CallObject(callable, NULL);\n"
        "}\n"
        "\n"
        "static PyObject *call_one_arg(PyObject *self, PyObject *args) {\n"
        "    PyObject *callable = NULL;\n"
        "    PyObject *arg = NULL;\n"
        "    PyObject *result = NULL;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &callable)) return NULL;\n'
        "    arg = PyLong_FromLong(8);\n"
        "    if (arg == NULL) return NULL;\n"
        "    result = PyObject_CallFunctionObjArgs(callable, arg, NULL);\n"
        "    Py_DECREF(arg);\n"
        "    return result;\n"
        "}\n"
        "\n"
        "static PyObject *call_bad_args(PyObject *self, PyObject *args) {\n"
        "    PyObject *callable = NULL;\n"
        "    PyObject *bad_args = NULL;\n"
        "    PyObject *result = NULL;\n"
        "    int ok = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &callable)) return NULL;\n'
        "    bad_args = PyLong_FromLong(1);\n"
        "    result = PyObject_Call(callable, bad_args, NULL);\n"
        "    if (result != NULL) {\n"
        "        Py_DECREF(result);\n"
        "        Py_DECREF(bad_args);\n"
        "        return PyLong_FromLong(0);\n"
        "    }\n"
        "    ok = PyErr_Occurred() != NULL;\n"
        "    PyErr_Clear();\n"
        "    Py_DECREF(bad_args);\n"
        "    return PyLong_FromLong(ok);\n"
        "}\n"
        "\n"
        "static PyObject *call_is_none(PyObject *self, PyObject *args) {\n"
        "    PyObject *callable = NULL;\n"
        "    PyObject *result = NULL;\n"
        "    int is_none = 0;\n"
        "    (void)self;\n"
        '    if (!PyArg_ParseTuple(args, "O", &callable)) return NULL;\n'
        "    result = PyObject_Call(callable, NULL, NULL);\n"
        "    if (result == NULL) return NULL;\n"
        "    is_none = result == Py_None;\n"
        "    Py_DECREF(result);\n"
        "    return PyLong_FromLong(is_none);\n"
        "}\n"
        "\n"
        "static PyMethodDef CallMethods[] = {\n"
        '    {"call0", call_noargs, METH_VARARGS, "call with no args"},\n'
        '    {"call_object0", call_object_noargs, METH_VARARGS, "call object with no args"},\n'
        '    {"call_one", call_one_arg, METH_VARARGS, "call with one object arg"},\n'
        '    {"bad_args", call_bad_args, METH_VARARGS, "call with invalid args"},\n'
        '    {"call_is_none", call_is_none, METH_VARARGS, "call and check for None"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef callmodule = {\n"
        '    PyModuleDef_HEAD_INIT, "calldemo", NULL, -1, CallMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_calldemo(void) {\n"
        "    return PyModule_Create(&callmodule);\n"
        "}\n",
    )


def _compile_generic_vectorcall_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "genericvcdemo",
        "#include <Python.h>\n"
        "static PyObject *target(PyObject *self, PyObject *args) {\n"
        "    PyObject *arg = NULL;\n"
        '    if (!PyArg_ParseTuple(args, "O", &arg)) return NULL;\n'
        "    return PyLong_FromLong(arg == self);\n"
        "}\n"
        "static PyObject *call_one(PyObject *self, PyObject *args) {\n"
        "    PyObject *callable = PyObject_GetAttrString(self, \"target\");\n"
        "    PyObject *result = NULL;\n"
        "    (void)args;\n"
        "    if (callable == NULL) return NULL;\n"
        "    result = PyObject_CallOneArg(callable, self);\n"
        "    Py_DECREF(callable);\n"
        "    return result;\n"
        "}\n"
        "static PyObject *vectorcall_one(PyObject *self, PyObject *args) {\n"
        "    PyObject *callable = PyObject_GetAttrString(self, \"target\");\n"
        "    PyObject *values[1] = {self};\n"
        "    PyObject *result = NULL;\n"
        "    (void)args;\n"
        "    if (callable == NULL) return NULL;\n"
        "    result = PyObject_Vectorcall(callable, values, 1, NULL);\n"
        "    Py_DECREF(callable);\n"
        "    return result;\n"
        "}\n"
        "static PyObject *vectorcall_method_one(PyObject *self, PyObject *args) {\n"
        "    PyObject *name = PyUnicode_FromString(\"target\");\n"
        "    PyObject *values[2] = {self, self};\n"
        "    PyObject *result = NULL;\n"
        "    (void)args;\n"
        "    if (name == NULL) return NULL;\n"
        "    result = PyObject_VectorcallMethod(name, values, 2, NULL);\n"
        "    Py_DECREF(name);\n"
        "    return result;\n"
        "}\n"
        "static PyMethodDef Methods[] = {\n"
        '    {"target", target, METH_VARARGS, "one-argument target"},\n'
        '    {"call_one", call_one, METH_NOARGS, "PyObject_CallOneArg reference"},\n'
        '    {"vectorcall_one", vectorcall_one, METH_NOARGS, "generic vectorcall"},\n'
        '    {"vectorcall_method_one", vectorcall_method_one, METH_NOARGS, "generic method vectorcall"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "static PyModuleDef module = {\n"
        '    PyModuleDef_HEAD_INIT, "genericvcdemo", NULL, -1, Methods,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_genericvcdemo(void) { return PyModule_Create(&module); }\n",
    )


def _compile_object_api_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "objectapi",
        (
            Path(__file__).resolve().parent
            / "fixtures"
            / "native_extensions"
            / "objectapi.c"
        ).read_text(encoding="utf-8"),
    )


def _compile_errno_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "errnoapi",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "#include <errno.h>\n"
        "static PyObject *fetch_message(PyObject *filename, int code) {\n"
        "  PyObject *type = NULL, *value = NULL, *traceback = NULL;\n"
        "  errno = code;\n"
        "  if (filename == NULL) PyErr_SetFromErrno(PyExc_OSError);\n"
        "  else PyErr_SetFromErrnoWithFilenameObject(PyExc_OSError, filename);\n"
        "  PyErr_Fetch(&type, &value, &traceback);\n"
        "  if (value == NULL) { Py_XDECREF(type); Py_XDECREF(traceback); return NULL; }\n"
        "  PyObject *text = PyObject_Str(value);\n"
        "  Py_XDECREF(type); Py_DECREF(value); Py_XDECREF(traceback);\n"
        "  return text;\n"
        "}\n"
        "static PyObject *message(PyObject *self, PyObject *args) {\n"
        "  (void)self; (void)args; return fetch_message(NULL, ENOENT);\n"
        "}\n"
        "static PyObject *filename_message(PyObject *self, PyObject *args) {\n"
        "  (void)self; (void)args;\n"
        "  PyObject *name = PyUnicode_FromString(\"missing.dat\");\n"
        "  if (name == NULL) return NULL;\n"
        "  PyObject *result = fetch_message(name, ENOENT);\n"
        "  Py_DECREF(name); return result;\n"
        "}\n"
        "static PyObject *unknown_message(PyObject *self, PyObject *args) {\n"
        "  (void)self; (void)args; return fetch_message(NULL, 9999);\n"
        "}\n"
        "static PyMethodDef Methods[] = {\n"
        "  {\"message\", message, METH_NOARGS, NULL},\n"
        "  {\"filename_message\", filename_message, METH_NOARGS, NULL},\n"
        "  {\"unknown_message\", unknown_message, METH_NOARGS, NULL},\n"
        "  {NULL, NULL, 0, NULL}\n"
        "};\n"
        "static PyModuleDef module = { PyModuleDef_HEAD_INIT, \"errnoapi\", NULL, -1, Methods };\n"
        "PyMODINIT_FUNC PyInit_errnoapi(void) { return PyModule_Create(&module); }\n",
    )


def _compile_missing_init_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "badinit",
        "#include <Python.h>\n" "int not_the_init_symbol(void) { return 0; }\n",
    )


def _compile_null_init_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "nullinit",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "PyMODINIT_FUNC PyInit_nullinit(void) {\n"
        '    PyErr_SetString(PyExc_RuntimeError, "init failed intentionally");\n'
        "    return NULL;\n"
        "}\n",
    )


def _compile_retry_init_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "retryinit",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "#include <stdlib.h>\n"
        "\n"
        "#ifdef _WIN32\n"
        "extern int _putenv(const char *);\n"
        "#else\n"
        "extern int unsetenv(const char *);\n"
        "#endif\n"
        "\n"
        "static long successful_inits = 0;\n"
        "\n"
        "static PyObject *retryinit_count(PyObject *self, PyObject *args) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    return PyLong_FromLong(successful_inits);\n"
        "}\n"
        "\n"
        "static PyMethodDef RetryMethods[] = {\n"
        '    {"count", retryinit_count, METH_VARARGS, "return successful init count"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyModuleDef retrymodule = {\n"
        '    PyModuleDef_HEAD_INIT, "retryinit", NULL, -1, RetryMethods,\n'
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_retryinit(void) {\n"
        '    const char *fail_once = getenv("PCC_RETRYINIT_FAIL_ONCE");\n'
        "    if (fail_once != NULL && fail_once[0] != '\\0') {\n"
        "#ifdef _WIN32\n"
        '        _putenv("PCC_RETRYINIT_FAIL_ONCE=");\n'
        "#else\n"
        '        unsetenv("PCC_RETRYINIT_FAIL_ONCE");\n'
        "#endif\n"
        '        PyErr_SetString(PyExc_RuntimeError, "retry init failed once");\n'
        "        return NULL;\n"
        "    }\n"
        "    successful_inits += 1;\n"
        "    return PyModule_Create(&retrymodule);\n"
        "}\n",
    )


def _compile_silent_null_init_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "silentnullinit",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "PyMODINIT_FUNC PyInit_silentnullinit(void) {\n"
        "    return NULL;\n"
        "}\n",
    )


def _compile_numpy_25_capi_batch_extension(tmp_path: Path) -> Path:
    return _compile_extension(
        tmp_path,
        "capi25",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static PyTypeObject SequenceType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "capi25.Sequence",\n'
        "    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_SEQUENCE,\n"
        "};\n"
        "static PyObject *probe(PyObject *self, PyObject *args) {\n"
        "    long score = 0;\n"
        "    PyObject *zero = PyLong_FromLong(0);\n"
        "    PyObject *one = PyLong_FromLong(1);\n"
        '    PyObject *text = PyUnicode_FromString("ok");\n'
        "    PyObject *copy = NULL;\n"
        "    (void)self; (void)args;\n"
        "    if (PYMEM_DOMAIN_RAW == 0) score += 1;\n"
        "    if (PyLong_IsZero(zero) == 1 && PyLong_IsZero(one) == 0) score += 2;\n"
        "    copy = PyUnicode_FromObject(text);\n"
        "    if (copy == text) score += 4;\n"
        "    PyType_Modified(&SequenceType);\n"
        "    score += 8;\n"
        "    if (SequenceType.tp_flags & Py_TPFLAGS_SEQUENCE) score += 16;\n"
        "    if (PyLong_IsZero(text) == -1 && PyErr_ExceptionMatches(PyExc_TypeError)) score += 32;\n"
        "    PyErr_Clear();\n"
        "    Py_XDECREF(copy); Py_DECREF(text); Py_DECREF(one); Py_DECREF(zero);\n"
        "    return PyLong_FromLong(score);\n"
        "}\n"
        "static PyMethodDef Methods[] = {\n"
        '    {"probe", probe, METH_VARARGS, "probe NumPy 2.5 C-API batch"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "static PyModuleDef module = {\n"
        '    PyModuleDef_HEAD_INIT, "capi25", NULL, -1, Methods,\n'
        "};\n"
        "PyMODINIT_FUNC PyInit_capi25(void) { return PyModule_Create(&module); }\n",
    )


def _compile_main(
    site: Path, main: Path, exe: Path, *, runtime_cc: str = "cc",
    self_link: str = _SELF_LINK,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = self_link
    env["PCC_RUNTIME_CC"] = runtime_cc
    return subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )


def _run_main(
    site: Path, exe: Path, extra_env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    if extra_env is not None:
        env.update(extra_env)
    return subprocess.run(
        [str(exe)],
        text=True,
        capture_output=True,
        timeout=30,
        env=env,
    )


_IMMORTAL_SOURCE = """\
#include <Python.h>

static PyObject *probe(PyObject *self, PyObject *o) {
    return Py_BuildValue("(iiiiis)", o == Py_None, o == Py_True, o == Py_False,
                         o == Py_NotImplemented, Py_REFCNT(o) >= (1L << 30),
                         Py_TYPE(o)->tp_name);
}

static PyObject *unique(PyObject *self, PyObject *o) {
    Py_SET_REFCNT(o, 1);
    return PyLong_FromLong(PyUnstable_Object_IsUniquelyReferenced(o));
}

static PyObject *none(PyObject *self, PyObject *unused) {
    Py_RETURN_NONE;
}

static PyMethodDef methods[] = {
    {"probe", probe, METH_O, NULL},
    {"unique", unique, METH_O, NULL},
    {"none", none, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL},
};
static struct PyModuleDef def = {PyModuleDef_HEAD_INIT, "immortaldemo", NULL, -1, methods};
PyMODINIT_FUNC PyInit_immortaldemo(void) { return PyModule_Create(&def); }
"""


def test_owned_link_exports_header_runtime_symbols_and_immortal_counts(tmp_path):
    # Python.h reaches the runtime through data symbols (py_None, py_True,
    # py_False, py_NotImplemented) and pcc_capi_* accessors, not only Py*
    # functions. The owned link must export them, or dlopen fails on the
    # first Py_RETURN_NONE. Immortal objects report CPython's immortal
    # count, which Py_SET_REFCNT cannot change, and the singletons' types
    # have their CPython names.
    site = _compile_extension(tmp_path, "immortaldemo", _IMMORTAL_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(
        "import immortaldemo\n"
        "for value in (None, True, False, NotImplemented, ..., 3):\n"
        "    print(immortaldemo.probe(value))\n"
        "print(immortaldemo.unique(None))\n"
        "print(immortaldemo.none() is None)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe, runtime_cc="pcc", self_link="pcc")
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "(1, 0, 0, 0, 1, 'NoneType')",
        "(0, 1, 0, 0, 1, 'bool')",
        "(0, 0, 1, 0, 1, 'bool')",
        "(0, 0, 0, 1, 1, 'NotImplementedType')",
        "(0, 0, 0, 0, 1, 'ellipsis')",
        "(0, 0, 0, 0, 1, 'int')",
        "0",
        "True",
    ]


_TYPE_SOURCE = """\
#include <Python.h>

static PyObject *info(PyObject *self, PyObject *o) {
    PyTypeObject *t = Py_TYPE(o);
    PyTypeObject *b = t->tp_base;
    return Py_BuildValue("(sisi)", t->tp_name,
                         (t->tp_flags & Py_TPFLAGS_HEAPTYPE) != 0,
                         b ? b->tp_name : "<null>",
                         (t->tp_flags & Py_TPFLAGS_LONG_SUBCLASS) != 0);
}

static PyObject *typeobj(PyObject *self, PyObject *o) {
    return Py_NewRef((PyObject *)Py_TYPE(o));
}

static PyObject *argname(PyObject *self, PyObject *cls) {
    return PyUnicode_FromString(((PyTypeObject *)cls)->tp_name);
}

static PyObject *check(PyObject *self, PyObject *args) {
    PyObject *o, *t;
    if (!PyArg_ParseTuple(args, "OO", &o, &t)) return NULL;
    return Py_BuildValue("(ii)", PyObject_TypeCheck(o, (PyTypeObject *)t),
                         PyType_IsSubtype(Py_TYPE(o), (PyTypeObject *)t));
}

static PyObject *same(PyObject *self, PyObject *args) {
    PyObject *a, *b;
    if (!PyArg_ParseTuple(args, "OO", &a, &b)) return NULL;
    return PyLong_FromLong(Py_TYPE(a) == Py_TYPE(b));
}

static PyObject *remake(PyObject *self, PyObject *o) {
    return PyObject_CallNoArgs((PyObject *)Py_TYPE(o));
}

static PyObject *uses(PyObject *self, PyObject *o) {
    PyObject *t = (PyObject *)Py_TYPE(o);
    PyObject *name = PyObject_GetAttrString(t, "__name__");
    if (name == NULL) return NULL;
    PyObject *repr = PyObject_Repr(t);
    if (repr == NULL) return NULL;
    PyObject *type_of = PyObject_Type(o);
    int inst = PyObject_IsInstance(o, t);
    PyObject *out = Py_BuildValue("(OOsi)", name, repr,
                                  ((PyTypeObject *)type_of)->tp_name, inst);
    Py_DECREF(name);
    Py_DECREF(repr);
    Py_DECREF(type_of);
    return out;
}

static PyMethodDef methods[] = {
    {"info", info, METH_O, NULL},
    {"typeobj", typeobj, METH_O, NULL},
    {"argname", argname, METH_O, NULL},
    {"check", check, METH_VARARGS, NULL},
    {"same", same, METH_VARARGS, NULL},
    {"remake", remake, METH_O, NULL},
    {"uses", uses, METH_O, NULL},
    {NULL, NULL, 0, NULL},
};
static struct PyModuleDef def = {PyModuleDef_HEAD_INIT, "typedemo", NULL, -1, methods};
PyMODINIT_FUNC PyInit_typedemo(void) { return PyModule_Create(&def); }
"""


_TYPE_PROGRAM = """\
import typedemo as tp


class Base:
    pass


class Child(Base):
    pass


class Other:
    pass


class Both(Child, Other):
    pass


class MyInt(int):
    pass


class MyDict(dict):
    pass


class Meta(type):
    pass


class WithMeta(metaclass=Meta):
    pass


slice_type = type(slice(1, 2))
for value in (1, "s", [], None, Base(), Child(), Both(), MyInt(3), MyDict(), ValueError("x"),
              slice(1, 2), Base):
    print(tp.info(value))
print(tp.typeobj(1) is int, tp.typeobj(Child()) is Child, tp.typeobj(Base) is type,
      tp.typeobj(WithMeta) is Meta, tp.typeobj(slice(1)) is slice_type)
print(tp.argname(Base), tp.argname(int), tp.argname(Meta), tp.argname(ValueError))
print(tp.check(Child(), Base), tp.check(Base(), Child), tp.check(Both(), Other),
      tp.check(MyInt(2), int), tp.check(Child(), object), tp.check(True, int))
print(tp.same(Base(), Base()), tp.same(Base(), Child()), tp.same(ValueError(), KeyError()),
      tp.same(ValueError(), ValueError()), tp.same(1, 2), tp.same(1, "a"))
made = tp.remake(Child())
print(type(made) is Child, tp.remake(3), tp.remake("x") == "")
print(tp.uses(Child()), tp.uses(5), tp.uses(KeyError("k")))
"""


def test_py_type_gives_every_object_a_type_object(tmp_path):
    # Py_TYPE(o) of an instance of a pcc class, an exception or a class is
    # a type object of its own (it was NULL, and C code reading tp_name
    # crashed), with CPython's tp_name, heap flag and tp_base, and every
    # builtin type derives from object. PyObject_TypeCheck follows the
    # class's MRO; a class passed to C arrives as its type object; a type
    # object C returns or calls, reads or checks against is its class; and
    # two objects compare by type through Py_TYPE(a) == Py_TYPE(b). The
    # expected lines are what CPython 3.15 prints for the same extension.
    site = _compile_extension(tmp_path, "typedemo", _TYPE_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(_TYPE_PROGRAM, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe, runtime_cc="pcc", self_link="pcc")
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "('int', 0, 'object', 1)",
        "('str', 0, 'object', 0)",
        "('list', 0, 'object', 0)",
        "('NoneType', 0, 'object', 0)",
        "('Base', 1, 'object', 0)",
        "('Child', 1, 'Base', 0)",
        "('Both', 1, 'Child', 0)",
        "('MyInt', 1, 'int', 1)",
        "('MyDict', 1, 'dict', 0)",
        "('ValueError', 0, 'Exception', 0)",
        "('slice', 0, 'object', 0)",
        "('type', 0, 'object', 0)",
        'True True True True True',
        'Base int Meta ValueError',
        '(1, 1) (0, 0) (1, 1) (1, 1) (1, 1) (1, 1)',
        '1 0 0 1 1 0',
        'True 0 True',
        '(\'Child\', "<class \'__main__.Child\'>", \'Child\', 1) (\'int\', "<class \'int\'>", \'int\', 1) (\'KeyError\', "<class \'KeyError\'>", \'KeyError\', 1)',
    ]


def test_dynamic_import_of_extension_installed_after_link(tmp_path):
    """The executable must supply PyArg_ParseTuple before it knows about demo."""
    from pcc.package.environment import current_platform_tag
    from pcc.package.schema import pcc_native_extension_suffix

    empty = tmp_path / "empty"
    empty.mkdir()
    main = tmp_path / "main.py"
    main.write_text(
        "import importlib, os, sys\n"
        "sys.path.insert(0, os.environ['DEMO_SITE'])\n"
        "mod = importlib.import_module(os.environ['DEMO_NAME'])\n"
        "print(sys.implementation.name, mod.add(17, 25), mod.__file__)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    built = _compile_main(empty, main, exe)
    assert built.returncode == 0, built.stderr
    assert not any("libpython" in name.lower() for name in linked_libraries(exe.read_bytes()))
    site = _compile_demo_extension(tmp_path)
    extension = site / ("demo" + pcc_native_extension_suffix(current_platform_tag()))
    (site / "demo.so").rename(extension)
    run = _run_main(empty, exe, {"DEMO_SITE": str(site), "DEMO_NAME": "demo"})
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "pcc 42 " + str(extension)


def test_pcc_native_extension_import_runs_under_self_backend_no_libpython(tmp_path):
    site = _compile_demo_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import demo\n" "print(demo.add(2, 3))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)],
        text=True,
        capture_output=True,
        timeout=30,
        env=env,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "5"


def test_relative_extension_import_publishes_wrapper_module_binding(tmp_path):
    site = _compile_extension(
        tmp_path,
        "_native",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static struct PyModuleDef module = {\n"
        "    PyModuleDef_HEAD_INIT, \"_native\", NULL, -1, NULL,\n"
        "};\n"
        "PyMODINIT_FUNC PyInit__native(void) { return PyModule_Create(&module); }\n",
    )
    package = site / "pkg"
    package.mkdir()
    (site / "_native.so").replace(package / "_native.so")
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "wrapper.py").write_text(
        "from . import _native\n"
        + "".join(f"module_value_{index} = {index}\n" for index in range(200)),
        encoding="utf-8",
    )
    main = tmp_path / "main.py"
    main.write_text(
        "import pkg.wrapper as wrapper\n"
        "print(hasattr(wrapper, '_native'))\n"
        "print(wrapper._native.__name__)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"

    compiled = _compile_main(site, main, exe)
    assert compiled.returncode == 0, compiled.stderr
    run = _run_main(site, exe, {"PCC_PACKAGE_SITE": ""})

    assert run.returncode == 0, run.stderr
    assert run.stdout == "True\npkg._native\n"


def test_extension_package_importing_sys_initializes_the_sys_port(tmp_path):
    # A module that imports a C extension by absolute name also imports sys,
    # so the closure compiles pcc's sys port in
    # (_expand_native_extension_module_object_ports).
    # The port's own ``import sys as _native_sys`` bound the port module
    # while it was still initializing, and ``argv = _native_sys.argv``
    # raised AttributeError before main ran (protobuf's google package).
    # The extension then reads sys.hexversion and sys.maxsize through
    # PyImport_ImportModule("sys"), as upb does, and gets the port.
    site = _compile_extension(
        tmp_path,
        "_native",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static struct PyModuleDef module = {\n"
        "    PyModuleDef_HEAD_INIT, \"_native\", NULL, -1, NULL,\n"
        "};\n"
        "static long read_sys(const char *name) {\n"
        "    PyObject *sys = PyImport_ImportModule(\"sys\");\n"
        "    if (sys == NULL) return -1;\n"
        "    PyObject *value = PyObject_GetAttrString(sys, name);\n"
        "    Py_DECREF(sys);\n"
        "    if (value == NULL) return -1;\n"
        "    long out = PyLong_AsLong(value);\n"
        "    Py_DECREF(value);\n"
        "    return out;\n"
        "}\n"
        "PyMODINIT_FUNC PyInit__native(void) {\n"
        "    long hexversion = read_sys(\"hexversion\");\n"
        "    if (hexversion == -1 && PyErr_Occurred()) return NULL;\n"
        "    long maxsize = read_sys(\"maxsize\");\n"
        "    if (maxsize == -1 && PyErr_Occurred()) return NULL;\n"
        "    PyObject *m = PyModule_Create(&module);\n"
        "    if (m == NULL) return NULL;\n"
        "    PyModule_AddIntConstant(m, \"modern\", hexversion >= 0x03080000);\n"
        "    PyModule_AddIntConstant(m, \"wide\", maxsize == PY_SSIZE_T_MAX);\n"
        "    return m;\n"
        "}\n",
    )
    package = site / "pkg"
    package.mkdir()
    (site / "_native.so").replace(package / "_native.so")
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "wrapper.py").write_text(
        "import sys\n"
        "from pkg import _native\n"
        "ARGC = len(sys.argv)\n",
        encoding="utf-8",
    )
    main = tmp_path / "main.py"
    main.write_text(
        "import pkg.wrapper as wrapper\n"
        "print(wrapper.ARGC, wrapper._native.__name__,"
        " wrapper._native.modern, wrapper._native.wide)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"

    compiled = _compile_main(site, main, exe)
    assert compiled.returncode == 0, compiled.stderr
    run = _run_main(site, exe, {"PCC_PACKAGE_SITE": ""})

    assert run.returncode == 0, run.stderr
    assert run.stdout == "1 pkg._native 1 1\n"


def test_extension_package_importing_threading_initializes_its_port(tmp_path):
    # The same closure rule compiles pcc's threading port in.  That port
    # imported functools, whose port imports RLock from threading, so the
    # import stopped on an RLock threading had not defined yet
    # (protobuf's descriptor module).  Thread keywords are bound without
    # functools now.
    site = _compile_extension(
        tmp_path,
        "_native",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "static struct PyModuleDef module = {\n"
        "    PyModuleDef_HEAD_INIT, \"_native\", NULL, -1, NULL,\n"
        "};\n"
        "PyMODINIT_FUNC PyInit__native(void) { return PyModule_Create(&module); }\n",
    )
    package = site / "pkg"
    package.mkdir()
    (site / "_native.so").replace(package / "_native.so")
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "wrapper.py").write_text(
        "import threading\n"
        "from pkg import _native\n"
        "_lock = threading.RLock()\n"
        "seen = []\n"
        "\n"
        "\n"
        "def work(a, b=0):\n"
        "    with _lock:\n"
        "        with _lock:\n"
        "            seen.append(a + b)\n"
        "\n"
        "\n"
        "def run():\n"
        "    worker = threading.Thread(target=work, args=(1,), kwargs={'b': 2})\n"
        "    worker.start()\n"
        "    worker.join()\n"
        "    return seen\n",
        encoding="utf-8",
    )
    main = tmp_path / "main.py"
    main.write_text(
        "import pkg.wrapper as wrapper\n"
        "print(wrapper.run(), wrapper._native.__name__)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"

    compiled = _compile_main(site, main, exe)
    assert compiled.returncode == 0, compiled.stderr
    run = _run_main(site, exe, {"PCC_PACKAGE_SITE": ""})

    assert run.returncode == 0, run.stderr
    assert run.stdout == "[3] pkg._native\n"


def test_extension_sequence_without_tp_iter_iterates_by_index(tmp_path):
    # CPython's iter() falls back to sq_item for a type without tp_iter:
    # o[0], o[1], ... until IndexError, and any other error from the item
    # lookup propagates.  protobuf's descriptor containers (enum_types,
    # fields, ...) have no tp_iter; pcc raised "'_GenericSequence' object is
    # not iterable" building descriptor_pb2.
    site = _compile_extension(
        tmp_path,
        "seqdemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "typedef struct { PyObject_HEAD Py_ssize_t n; Py_ssize_t fail_at; } Seq;\n"
        "static Py_ssize_t seq_length(PyObject *self) { return ((Seq *)self)->n; }\n"
        "static PyObject *seq_item(PyObject *self, Py_ssize_t i) {\n"
        "    Seq *s = (Seq *)self;\n"
        "    if (i == s->fail_at) {\n"
        "        PyErr_SetString(PyExc_ValueError, \"bad item\");\n"
        "        return NULL;\n"
        "    }\n"
        "    if (i < 0 || i >= s->n) {\n"
        "        PyErr_SetString(PyExc_IndexError, \"index out of range\");\n"
        "        return NULL;\n"
        "    }\n"
        "    return PyLong_FromSsize_t(i * 10);\n"
        "}\n"
        "static PyType_Slot seq_slots[] = {\n"
        "    {Py_sq_length, seq_length},\n"
        "    {Py_sq_item, seq_item},\n"
        "    {0, NULL},\n"
        "};\n"
        "static PyType_Spec seq_spec = {\n"
        "    \"seqdemo.Seq\", sizeof(Seq), 0, Py_TPFLAGS_DEFAULT, seq_slots,\n"
        "};\n"
        "static PyObject *seq_type;\n"
        "static PyObject *make(PyObject *module, PyObject *args) {\n"
        "    Py_ssize_t n, fail_at;\n"
        "    if (!PyArg_ParseTuple(args, \"nn\", &n, &fail_at)) return NULL;\n"
        "    Seq *s = PyObject_New(Seq, (PyTypeObject *)seq_type);\n"
        "    if (s == NULL) return NULL;\n"
        "    s->n = n;\n"
        "    s->fail_at = fail_at;\n"
        "    return (PyObject *)s;\n"
        "}\n"
        "static PyMethodDef methods[] = {\n"
        "    {\"make\", make, METH_VARARGS, NULL},\n"
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "static struct PyModuleDef module = {\n"
        "    PyModuleDef_HEAD_INIT, \"seqdemo\", NULL, -1, methods,\n"
        "};\n"
        "PyMODINIT_FUNC PyInit_seqdemo(void) {\n"
        "    PyObject *m = PyModule_Create(&module);\n"
        "    if (m == NULL) return NULL;\n"
        "    seq_type = PyType_FromSpec(&seq_spec);\n"
        "    if (seq_type == NULL) return NULL;\n"
        "    return m;\n"
        "}\n",
    )
    main = tmp_path / "main.py"
    main.write_text(
        "import seqdemo\n"
        "seq = seqdemo.make(3, -1)\n"
        "total = 0\n"
        "for item in seq:\n"
        "    total += item\n"
        "print([item for item in seq], list(seq), total)\n"
        "try:\n"
        "    for item in seqdemo.make(5, 2):\n"
        "        print(item)\n"
        "except ValueError as exc:\n"
        "    print('ValueError', exc)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"

    compiled = _compile_main(site, main, exe)
    assert compiled.returncode == 0, compiled.stderr
    run = _run_main(site, exe)

    assert run.returncode == 0, run.stderr
    assert run.stdout == "[0, 10, 20] [0, 10, 20] 30\n0\n10\nValueError bad item\n"


_CLASS_METHOD_SOURCE = r"""
#define PY_SSIZE_T_CLEAN
#include <Python.h>
/* upb's Message.FromString is METH_O | METH_CLASS: the class it is
 * looked up on (or the type of the instance) arrives as self. */
static PyObject *box_make(PyObject *cls, PyObject *arg) {
    PyObject *pair = PyTuple_New(2);
    if (pair == NULL) return NULL;
    Py_INCREF(cls);
    PyTuple_SetItem(pair, 0, cls);
    Py_INCREF(arg);
    PyTuple_SetItem(pair, 1, arg);
    return pair;
}
static PyMethodDef box_methods[] = {
    {"make", box_make, METH_O | METH_CLASS, NULL},
    {NULL, NULL, 0, NULL},
};
static PyType_Slot box_slots[] = {
    {Py_tp_new, PyType_GenericNew},
    {Py_tp_methods, box_methods},
    {0, NULL},
};
static PyType_Spec box_spec = {
    "clsdemo.Box", sizeof(PyObject), 0,
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, box_slots,
};
static PyType_Slot sub_slots[] = {
    {0, NULL},
};
static PyType_Spec sub_spec = {
    "clsdemo.Sub", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT, sub_slots,
};
static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT, "clsdemo", NULL, -1, NULL,
};
PyMODINIT_FUNC PyInit_clsdemo(void) {
    PyObject *m = PyModule_Create(&module);
    if (m == NULL) return NULL;
    PyObject *box = PyType_FromSpec(&box_spec);
    if (box == NULL || PyModule_AddObject(m, "Box", box) < 0) return NULL;
    PyObject *sub = PyType_FromSpecWithBases(&sub_spec, box);
    if (sub == NULL || PyModule_AddObject(m, "Sub", sub) < 0) return NULL;
    return m;
}
"""


def test_extension_class_method_binds_the_class(tmp_path):
    # A METH_CLASS method looked up on a type, a subtype or an instance is
    # bound to that type (classmethod_get). pcc returned an unbound method
    # descriptor that wanted the class as an argument, and its call path
    # refused METH_CLASS: descriptor_pb2.FileDescriptorProto.FromString(data)
    # raised "method takes exactly one argument".
    site = _compile_extension(tmp_path, "clsdemo", _CLASS_METHOD_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(
        'import clsdemo\n'
        'r = clsdemo.Box.make(5)\n'
        'print(r[0] is clsdemo.Box, r[1])\n'
        's = clsdemo.Sub.make("x")\n'
        'print(s[0] is clsdemo.Sub, s[1])\n'
        'i = clsdemo.Sub().make(7)\n'
        'print(i[0] is clsdemo.Sub, i[1])\n'
        'f = clsdemo.Box.make\n'
        'print(f(9)[1], f.__self__ is clsdemo.Box)\n',
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"

    compiled = _compile_main(site, main, exe)
    assert compiled.returncode == 0, compiled.stderr
    run = _run_main(site, exe)

    assert run.returncode == 0, run.stderr
    # CPython 3.14 prints the same for the same extension and script.
    assert run.stdout == "True 5\nTrue x\nTrue 7\n9 True\n"


def test_pcc_native_extension_numpy_25_capi_batch_under_self_backend_no_libpython(
    tmp_path,
):
    site = _compile_numpy_25_capi_batch_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import capi25\nprint(capi25.probe())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"

    compiled = _compile_main(site, main, exe)
    assert compiled.returncode == 0, compiled.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "63"


def test_pcc_native_extension_star_import_publishes_compiled_module_names(tmp_path):
    site = _compile_demo_extension(tmp_path)
    bridge = tmp_path / "bridge.py"
    bridge.write_text(
        "from demo import *\n" "probe = add(2, 3)\n",
        encoding="utf-8",
    )
    main = tmp_path / "main.py"
    main.write_text(
        "import bridge\n" "print(bridge.probe)\n" "print(bridge.add(4, 5))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["5", "9"]


def test_pcc_native_extension_fastcall_method_is_published_and_callable(tmp_path):
    site = _compile_fastcall_extension(tmp_path)
    bridge = tmp_path / "bridge.py"
    bridge.write_text(
        "from fastdemo import *\n" "probe = fast_sum(2, 3)\n",
        encoding="utf-8",
    )
    main = tmp_path / "main.py"
    main.write_text(
        "import bridge\n"
        "print(bridge.probe)\n"
        "print(bridge.fast_sum(4, 5))\n"
        "print(bridge.fast_kw_score(7, value=9))\n"
        "print(bridge.method_name(bridge.fast_sum))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["5", "9", "791", "fast_sum"]


def test_pcc_native_extension_function_allows_module_metadata_assignment(tmp_path):
    site = _compile_fastcall_extension(tmp_path)
    bridge = tmp_path / "bridge.py"
    bridge.write_text(
        "from fastdemo import *\n" "fast_sum.__module__ = 'bridge'\n",
        encoding="utf-8",
    )
    main = tmp_path / "main.py"
    main.write_text(
        "import bridge\n" "print(bridge.fast_sum.__module__)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "bridge"


def test_pcc_native_extension_import_is_visible_inside_lambda(tmp_path):
    site = _compile_demo_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "from demo import add\n"
        "values = [3, 1, 2]\n"
        "values.sort(key=lambda value: add(value, 0))\n"
        "print(values)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "[1, 2, 3]"


def test_pcc_native_custom_type_pytype_ready_under_self_backend_no_libpython(tmp_path):
    """A C extension that registers a custom type via PyType_Ready and
    instantiates it must import + instantiate under strict no-libpython. This
    exercises the type bridge in py_capi_shim.c (PyType_Ready + the dynamic
    type_tag registry + PyType_GenericNew/Alloc). Reduced numpy
    type-registration pattern.
"""
    site = _compile_typedemo_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import typedemo\n"
        'print("has", hasattr(typedemo, "Foo"))\n'
        'print("notnone", typedemo.Foo is not None)\n'
        'print("type-meta", typedemo.Foo.__module__, typedemo.Foo.__name__)\n'
        "def read_only_doc(descriptor):\n"
        "    try:\n"
        "        setattr(descriptor, '__doc__', 'doc')\n"
        "    except AttributeError:\n"
        "        return True\n"
        "    return False\n"
        "x = typedemo.Foo()\n"
        'print("inst", x is not None)\n'
        "x.__module__ = 'demo'\n"
        "x.__qualname__ = 'Foo'\n"
        "print(x.__module__, x.__qualname__, x.itemsize)\n"
        "base_descriptor = typedemo.Foo.base\n"
        "print('base doc', read_only_doc(base_descriptor), x.base)\n"
        "member_descriptor = typedemo.Foo.itemsize\n"
        "print('member doc', read_only_doc(member_descriptor))\n"
        "ge_descriptor = typedemo.Foo.__ge__\n"
        "print('ge doc', read_only_doc(ge_descriptor), ge_descriptor(x, x))\n"
        "print(issubclass(typedemo.Foo, typedemo.Base))\n"
        "print(issubclass(typedemo.Base, typedemo.Foo))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    env["PCC_RUNTIME_CC"] = "pcc"
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)],
        text=True,
        capture_output=True,
        timeout=30,
        env=env,
    )
    assert run.returncode == 0, run.stderr
    assert "has True" in run.stdout, run.stdout
    assert "notnone True" in run.stdout, run.stdout
    assert "type-meta typedemo Foo" in run.stdout, run.stdout
    assert "inst True" in run.stdout, run.stdout
    assert "demo Foo 0" in run.stdout, run.stdout
    assert "base doc True 7" in run.stdout, run.stdout
    assert "member doc True" in run.stdout, run.stdout
    assert "ge doc True True" in run.stdout, run.stdout
    assert run.stdout.splitlines()[-2:] == ["True", "False"], run.stdout


def test_pcc_native_custom_type_from_spec_under_self_backend_no_libpython(tmp_path):
    site = _compile_typespec_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import specdemo\n" "print(specdemo.check())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "31"


def test_pcc_native_custom_type_getslot_under_self_backend_no_libpython(tmp_path):
    site = _compile_typespec_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import specdemo\n" "print(specdemo.slots())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "7"


# PyType_FromSpec types built from the mapping, sequence, attribute and
# tp_free slots that upb's Python bindings (protobuf) use.  Map answers
# through mp_*/sq_contains/tp_getattro/tp_setattro, Seq through sq_*.
_SLOT_TABLES_EXTENSION = '''\
#define PY_SSIZE_T_CLEAN
#include <Python.h>

typedef struct { PyObject_HEAD long last; } DemoObject;

static PyObject *MapType;
static PyObject *SeqType;

static Py_ssize_t map_length(PyObject *self) { (void)self; return 7; }
static PyObject *map_subscript(PyObject *self, PyObject *key) {
    (void)self;
    long k = PyLong_AsLong(key);
    if (k == -1 && PyErr_Occurred()) return NULL;
    return PyLong_FromLong(k * 10);
}
static int map_ass_subscript(PyObject *self, PyObject *key, PyObject *value) {
    long k = PyLong_AsLong(key);
    if (k == -1 && PyErr_Occurred()) return -1;
    ((DemoObject *)self)->last = value == NULL ? -k : k * 100 + PyLong_AsLong(value);
    return 0;
}
static int map_contains(PyObject *self, PyObject *item) {
    (void)self;
    if (!PyLong_Check(item)) {
        PyErr_SetString(PyExc_TypeError, "Map holds only ints");
        return -1;
    }
    return PyLong_AsLong(item) % 2 == 0;
}
static PyObject *map_getattro(PyObject *self, PyObject *name) {
    (void)self;
    Py_INCREF(name);
    return name;
}
static int map_setattro(PyObject *self, PyObject *name, PyObject *value) {
    (void)name;
    ((DemoObject *)self)->last = value == NULL ? -1 : PyLong_AsLong(value) + 1;
    return 0;
}
static void demo_free(void *op) { PyObject_Free(op); }

static Py_ssize_t seq_length(PyObject *self) { (void)self; return 5; }
static PyObject *seq_item(PyObject *self, Py_ssize_t i) {
    (void)self;
    return PyLong_FromLong((long)(i * i));
}
static int seq_ass_item(PyObject *self, Py_ssize_t i, PyObject *value) {
    ((DemoObject *)self)->last = (long)i * 100 + (value == NULL ? 0 : PyLong_AsLong(value));
    return 0;
}

static PyType_Slot MapSlots[] = {
    {Py_tp_new, PyType_GenericNew},
    {Py_mp_length, map_length},
    {Py_mp_subscript, map_subscript},
    {Py_mp_ass_subscript, map_ass_subscript},
    {Py_sq_contains, map_contains},
    {Py_tp_getattro, map_getattro},
    {Py_tp_setattro, map_setattro},
    {Py_tp_free, demo_free},
    {0, NULL},
};
static PyType_Spec MapSpec = {
    "slotdemo.Map", sizeof(DemoObject), 0, Py_TPFLAGS_DEFAULT, MapSlots,
};

static PyType_Slot SeqSlots[] = {
    {Py_tp_new, PyType_GenericNew},
    {Py_sq_length, seq_length},
    {Py_sq_item, seq_item},
    {Py_sq_ass_item, seq_ass_item},
    {0, NULL},
};
static PyType_Spec SeqSpec = {
    "slotdemo.Seq", sizeof(DemoObject), 0, Py_TPFLAGS_DEFAULT, SeqSlots,
};

static PyObject *slotdemo_last(PyObject *self, PyObject *obj) {
    (void)self;
    return PyLong_FromLong(((DemoObject *)obj)->last);
}

static PyObject *slotdemo_slots(PyObject *self, PyObject *args) {
    (void)self; (void)args;
    PyTypeObject *map = (PyTypeObject *)MapType;
    PyTypeObject *seq = (PyTypeObject *)SeqType;
    long score = 0;
    if (PyType_GetSlot(map, Py_mp_length) == (void *)map_length) score |= 1L << 0;
    if (PyType_GetSlot(map, Py_mp_subscript) == (void *)map_subscript) score |= 1L << 1;
    if (PyType_GetSlot(map, Py_mp_ass_subscript) == (void *)map_ass_subscript) score |= 1L << 2;
    if (PyType_GetSlot(map, Py_sq_contains) == (void *)map_contains) score |= 1L << 3;
    if (PyType_GetSlot(map, Py_tp_getattro) == (void *)map_getattro) score |= 1L << 4;
    if (PyType_GetSlot(map, Py_tp_setattro) == (void *)map_setattro) score |= 1L << 5;
    if (PyType_GetSlot(map, Py_tp_free) == (void *)demo_free) score |= 1L << 6;
    if (PyType_GetSlot(seq, Py_sq_length) == (void *)seq_length) score |= 1L << 7;
    if (PyType_GetSlot(seq, Py_sq_item) == (void *)seq_item) score |= 1L << 8;
    if (PyType_GetSlot(seq, Py_sq_ass_item) == (void *)seq_ass_item) score |= 1L << 9;
    /* A spec without Py_tp_free inherits object's tp_free. */
    if (PyType_GetSlot(seq, Py_tp_free) != NULL) score |= 1L << 10;
    if (PyType_GetSlot(seq, Py_mp_subscript) == NULL) score |= 1L << 11;
    /* The method tables live in the heap type, as in CPython. */
    if (map->tp_as_mapping == &((PyHeapTypeObject *)map)->as_mapping
        && seq->tp_as_sequence == &((PyHeapTypeObject *)seq)->as_sequence)
        score |= 1L << 12;
    return PyLong_FromLong(score);
}

static PyMethodDef SlotdemoMethods[] = {
    {"last", slotdemo_last, METH_O, "the last value a slot recorded"},
    {"slots", slotdemo_slots, METH_NOARGS, "check PyType_GetSlot"},
    {NULL, NULL, 0, NULL},
};

static PyModuleDef slotdemomodule = {
    PyModuleDef_HEAD_INIT, "slotdemo", NULL, -1, SlotdemoMethods,
};

PyMODINIT_FUNC PyInit_slotdemo(void) {
    PyObject *m = PyModule_Create(&slotdemomodule);
    if (m == NULL) return NULL;
    MapType = PyType_FromSpec(&MapSpec);
    if (MapType == NULL) return NULL;
    SeqType = PyType_FromSpec(&SeqSpec);
    if (SeqType == NULL) return NULL;
    Py_INCREF(MapType);
    if (PyModule_AddObject(m, "Map", MapType) < 0) return NULL;
    Py_INCREF(SeqType);
    if (PyModule_AddObject(m, "Seq", SeqType) < 0) return NULL;
    return m;
}
'''


def test_pcc_native_spec_type_mapping_sequence_and_attr_slots(tmp_path):
    site = _compile_extension(tmp_path, "slotdemo", _SLOT_TABLES_EXTENSION)
    main = tmp_path / "main.py"
    main.write_text(
        'import slotdemo\n'
        'm = slotdemo.Map()\n'
        'print(len(m), m[4])\n'
        'm[3] = 9\n'
        'print(slotdemo.last(m))\n'
        'print(4 in m, 5 in m, 6 not in m)\n'
        'try:\n'
        '    print("x" in m)\n'
        'except TypeError as exc:\n'
        '    print("TypeError", exc)\n'
        'print(m.hello)\n'
        'm.size = 41\n'
        'print(slotdemo.last(m))\n'
        's = slotdemo.Seq()\n'
        'print(len(s), s[3])\n'
        's[2] = 7\n'
        'print(slotdemo.last(s))\n'
        'print(slotdemo.slots())\n',
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.11 and 3.15 print the same for this extension and script.
    assert run.stdout.splitlines() == [
        "7 40",
        "309",
        "True False False",
        "TypeError Map holds only ints",
        "hello",
        "42",
        "5 9",
        "207",
        "8191",
    ]


# PyType_FromSpecWithBases, PyType_HasFeature, PyObject_HashNotImplemented and
# tp_hash dispatch, PyBytes_FromObject/FromFormat, PyByteArray_*, PyUnicode_Join,
# PySlice_Unpack, PyImport_ImportModuleLevel, PyState_FindModule and
# PyModule_GetDef: the C API protobuf's upb extension calls beyond pcc's set.
_CAPI_GAP_EXTENSION = '''\
#define PY_SSIZE_T_CLEAN
#include <Python.h>

typedef struct {
    PyObject_HEAD
    long v;
} BoxObject;

static struct PyModuleDef capidemo_def;
static int init_saw_null;
static PyObject *base_type;
static PyObject *child_type;
static PyObject *single_type;

static int box_traverse(PyObject *self, visitproc visit, void *arg) {
    (void)self; (void)visit; (void)arg;
    return 0;
}
static int box_clear(PyObject *self) { (void)self; return 0; }
static Py_hash_t box_hash(PyObject *self) { return ((BoxObject *)self)->v * 3 + 1; }
static PyObject *cmp_richcompare(PyObject *a, PyObject *b, int op) {
    (void)a; (void)b; (void)op;
    Py_RETURN_NOTIMPLEMENTED;
}

static PyType_Slot base_slots[] = {
    {Py_tp_new, PyType_GenericNew},
    {Py_tp_hash, box_hash},
    {Py_tp_traverse, box_traverse},
    {Py_tp_clear, box_clear},
    {0, NULL},
};
static PyType_Spec base_spec = {"capidemo.Base", sizeof(BoxObject), 0,
                                Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, base_slots};
static PyType_Slot empty_slots[] = {{0, NULL}};
static PyType_Spec child_spec = {"capidemo.Child", 0, 0, Py_TPFLAGS_DEFAULT, empty_slots};
static PyType_Spec single_spec = {"capidemo.Single", 0, 0, Py_TPFLAGS_DEFAULT, empty_slots};
static PyType_Spec modchild_spec = {"capidemo.ModChild", 0, 0, Py_TPFLAGS_DEFAULT, empty_slots};
static PyType_Slot unhashable_slots[] = {
    {Py_tp_new, PyType_GenericNew},
    {Py_tp_hash, PyObject_HashNotImplemented},
    {0, NULL},
};
static PyType_Spec unhashable_spec = {"capidemo.Unhashable", sizeof(BoxObject), 0,
                                      Py_TPFLAGS_DEFAULT, unhashable_slots};
static PyType_Slot cmp_slots[] = {
    {Py_tp_new, PyType_GenericNew},
    {Py_tp_richcompare, cmp_richcompare},
    {0, NULL},
};
static PyType_Spec cmp_spec = {"capidemo.Cmp", sizeof(BoxObject), 0, Py_TPFLAGS_DEFAULT, cmp_slots};

static PyObject *capidemo_setv(PyObject *self, PyObject *args) {
    PyObject *o;
    long v;
    (void)self;
    if (!PyArg_ParseTuple(args, "Ol", &o, &v)) return NULL;
    ((BoxObject *)o)->v = v;
    Py_RETURN_NONE;
}

static PyObject *capidemo_hash_c(PyObject *self, PyObject *o) {
    Py_hash_t h;
    (void)self;
    h = PyObject_Hash(o);
    if (h == -1 && PyErr_Occurred()) return NULL;
    return PyLong_FromSsize_t(h);
}

static PyObject *capidemo_typeinfo(PyObject *self, PyObject *unused) {
    (void)self; (void)unused;
    return Py_BuildValue(
        "(NNNNNNN)",
        PyBool_FromLong(((PyTypeObject *)child_type)->tp_basicsize == sizeof(BoxObject)),
        PyBool_FromLong(((PyTypeObject *)single_type)->tp_basicsize == sizeof(BoxObject)),
        PyBool_FromLong(PyType_HasFeature((PyTypeObject *)base_type, Py_TPFLAGS_BASETYPE)),
        PyBool_FromLong(PyType_HasFeature((PyTypeObject *)base_type, Py_TPFLAGS_HAVE_GC)),
        PyBool_FromLong(PyType_GetSlot((PyTypeObject *)base_type, Py_tp_traverse) == (void *)box_traverse),
        PyBool_FromLong(PyType_GetSlot((PyTypeObject *)base_type, Py_tp_clear) == (void *)box_clear),
        PyBool_FromLong(PyType_GetSlot((PyTypeObject *)child_type, Py_tp_base) == (void *)base_type));
}

static PyObject *capidemo_bytes_from(PyObject *self, PyObject *o) {
    (void)self;
    return PyBytes_FromObject(o);
}

static PyObject *capidemo_fmt(PyObject *self, PyObject *unused) {
    (void)self; (void)unused;
    return PyBytes_FromFormat("%s.%s|%d|%zd|%u|%x|%c|%%", "a", "b", -5, (Py_ssize_t)7,
                              42u, 255, 'Z');
}

static PyObject *capidemo_ba_check(PyObject *self, PyObject *o) {
    (void)self;
    return PyBool_FromLong(PyByteArray_Check(o));
}

static PyObject *capidemo_ba_poke(PyObject *self, PyObject *o) {
    char *s;
    Py_ssize_t n;
    (void)self;
    s = PyByteArray_AsString(o);
    n = PyByteArray_Size(o);
    if (s == NULL) return NULL;
    if (n > 0) s[0] = 'X';
    return Py_BuildValue("(nN)", n, PyBool_FromLong(s[n] == 0));
}

static PyObject *capidemo_join(PyObject *self, PyObject *args) {
    PyObject *sep, *seq;
    (void)self;
    if (!PyArg_ParseTuple(args, "OO", &sep, &seq)) return NULL;
    return PyUnicode_Join(sep == Py_None ? NULL : sep, seq);
}

static PyObject *capidemo_unpack(PyObject *self, PyObject *s) {
    Py_ssize_t start, stop, step;
    (void)self;
    if (PySlice_Unpack(s, &start, &stop, &step) < 0) return NULL;
    return Py_BuildValue("(nnn)", start, stop, step);
}

static PyObject *capidemo_imp(PyObject *self, PyObject *args) {
    const char *name;
    PyObject *fromlist;
    int level = 0;
    (void)self;
    if (!PyArg_ParseTuple(args, "sO|i", &name, &fromlist, &level)) return NULL;
    return PyImport_ImportModuleLevel(name, NULL, NULL, fromlist == Py_None ? NULL : fromlist,
                                      level);
}

static PyObject *capidemo_state(PyObject *self, PyObject *unused) {
    PyObject *pkg;
    int pkg_has_no_def;
    (void)unused;
    pkg = PyImport_ImportModule("pkg");
    if (pkg == NULL) return NULL;
    pkg_has_no_def = PyModule_GetDef(pkg) == NULL && !PyErr_Occurred();
    Py_DECREF(pkg);
    return Py_BuildValue("(NNNN)", PyBool_FromLong(init_saw_null),
                         PyBool_FromLong(PyState_FindModule(&capidemo_def) == self),
                         PyBool_FromLong(PyModule_GetDef(self) == &capidemo_def),
                         PyBool_FromLong(pkg_has_no_def));
}

static PyMethodDef capidemo_methods[] = {
    {"setv", capidemo_setv, METH_VARARGS, NULL},
    {"hash_c", capidemo_hash_c, METH_O, NULL},
    {"typeinfo", capidemo_typeinfo, METH_NOARGS, NULL},
    {"bytes_from", capidemo_bytes_from, METH_O, NULL},
    {"fmt", capidemo_fmt, METH_NOARGS, NULL},
    {"ba_check", capidemo_ba_check, METH_O, NULL},
    {"ba_poke", capidemo_ba_poke, METH_O, NULL},
    {"join", capidemo_join, METH_VARARGS, NULL},
    {"unpack", capidemo_unpack, METH_O, NULL},
    {"imp", capidemo_imp, METH_VARARGS, NULL},
    {"state", capidemo_state, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef capidemo_def = {
    PyModuleDef_HEAD_INIT, "capidemo", NULL, 0, capidemo_methods, NULL, NULL, NULL, NULL,
};

static int add_type(PyObject *m, const char *name, PyObject *type) {
    if (type == NULL) return -1;
    Py_INCREF(type);
    if (PyModule_AddObject(m, name, type) < 0) {
        Py_DECREF(type);
        return -1;
    }
    return 0;
}

PyMODINIT_FUNC PyInit_capidemo(void) {
    PyObject *m, *bases;
    init_saw_null = PyState_FindModule(&capidemo_def) == NULL;
    m = PyModule_Create(&capidemo_def);
    if (m == NULL) return NULL;
    base_type = PyType_FromSpec(&base_spec);
    if (add_type(m, "Base", base_type) < 0) return NULL;
    bases = PyTuple_Pack(1, base_type);
    if (bases == NULL) return NULL;
    child_type = PyType_FromSpecWithBases(&child_spec, bases);
    Py_DECREF(bases);
    if (add_type(m, "Child", child_type) < 0) return NULL;
    single_type = PyType_FromSpecWithBases(&single_spec, base_type);
    if (add_type(m, "Single", single_type) < 0) return NULL;
    if (add_type(m, "ModChild", PyType_FromModuleAndSpec(m, &modchild_spec, base_type)) < 0)
        return NULL;
    if (add_type(m, "Unhashable", PyType_FromSpec(&unhashable_spec)) < 0) return NULL;
    if (add_type(m, "Cmp", PyType_FromSpec(&cmp_spec)) < 0) return NULL;
    return m;
}
'''

_CAPI_GAP_MAIN = '''\
import capidemo
import pkg.sub

B = capidemo.Base
C = capidemo.Child
S = capidemo.Single
b = B()
capidemo.setv(b, 5)
c = C()
capidemo.setv(c, 7)
print(issubclass(C, B), issubclass(S, B), issubclass(capidemo.ModChild, B), isinstance(c, B))
print(hash(b), hash(c), capidemo.hash_c(c), hash(S()))
print(capidemo.typeinfo())
for o in (capidemo.Unhashable(), capidemo.Cmp()):
    try:
        hash(o)
    except TypeError as exc:
        print("TypeError", exc)
    try:
        print({o})
    except TypeError:
        print("set TypeError")
    try:
        capidemo.hash_c(o)
    except TypeError as exc:
        print("TypeError", exc)
bb = b"ab"
print(capidemo.bytes_from(bb) is bb, capidemo.bytes_from(bytearray(b"cd")),
      capidemo.bytes_from([1, 2]), capidemo.bytes_from((3,)),
      capidemo.bytes_from(iter([4, 5])), capidemo.bytes_from(memoryview(b"ef")))
for bad in ("str", 3, [256]):
    try:
        capidemo.bytes_from(bad)
    except (TypeError, ValueError) as exc:
        print(type(exc).__name__, exc)
print(capidemo.fmt())
ba = bytearray(b"abc")
print(capidemo.ba_check(ba), capidemo.ba_check(b"abc"), capidemo.ba_poke(ba), ba,
      capidemo.ba_poke(bytearray()))
print(capidemo.join(", ", ["a", "b"]), capidemo.join(None, ("x", "y")),
      capidemo.join("-", (s for s in "pq")), repr(capidemo.join("+", [])),
      capidemo.join(1, ["solo"]))
for bad in ((", ", ["a", 1]), (1, ["a", "b"]), (",", 5)):
    try:
        capidemo.join(*bad)
    except TypeError as exc:
        print("TypeError", exc)
for s in (slice(None), slice(None, None, -1), slice(1, 10**30, 2), slice(-10**30, 5),
          slice(2, -3, -(2**63))):
    print(capidemo.unpack(s))
for s in (slice(0, 1, 0), slice("a", 1)):
    try:
        capidemo.unpack(s)
    except (ValueError, TypeError) as exc:
        print(type(exc).__name__, exc)
print(capidemo.imp("pkg.sub", None).__name__, capidemo.imp("pkg.sub", ("VALUE",)).__name__,
      capidemo.imp("pkg", None).__name__)
try:
    capidemo.imp("no_such_capidemo_mod", None)
except ImportError as exc:
    print(type(exc).__name__, exc)
try:
    capidemo.imp("pkg", None, -1)
except ValueError as exc:
    print("ValueError", exc)
print(capidemo.state())
'''


def test_pcc_native_capi_gap_functions_match_cpython(tmp_path):
    site = _compile_extension(tmp_path, "capidemo", _CAPI_GAP_EXTENSION)
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "sub.py").write_text("VALUE = 1\n", encoding="utf-8")
    main = tmp_path / "main.py"
    main.write_text(_CAPI_GAP_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.14 and 3.11 print exactly this for the same extension and
    # script; 3.15 drops "or None" from the slice-index TypeError.
    assert run.stdout.splitlines() == [
        'True True True True',
        '16 22 22 1',
        '(True, True, True, False, True, True, True)',
        "TypeError unhashable type: 'capidemo.Unhashable'",
        'set TypeError',
        "TypeError unhashable type: 'capidemo.Unhashable'",
        "TypeError unhashable type: 'capidemo.Cmp'",
        'set TypeError',
        "TypeError unhashable type: 'capidemo.Cmp'",
        "True b'cd' b'\\x01\\x02' b'\\x03' b'\\x04\\x05' b'ef'",
        "TypeError cannot convert 'str' object to bytes",
        "TypeError cannot convert 'int' object to bytes",
        'ValueError bytes must be in range(0, 256)',
        "b'a.b|-5|7|42|ff|Z|%'",
        "True False (3, True) bytearray(b'Xbc') (0, True)",
        "a, b x y p-q '' solo",
        'TypeError sequence item 1: expected str instance, int found',
        'TypeError separator: expected str instance, int found',
        'TypeError can only join an iterable',
        '(0, 9223372036854775807, 1)',
        '(9223372036854775807, -9223372036854775808, -1)',
        '(1, 9223372036854775807, 2)',
        '(-9223372036854775808, 5, 1)',
        '(2, -3, -9223372036854775807)',
        'ValueError slice step cannot be zero',
        'TypeError slice indices must be integers or None or have an __index__ method',
        'pkg pkg.sub pkg',
        "ModuleNotFoundError No module named 'no_such_capidemo_mod'",
        'ValueError level must be >= 0',
        '(True, True, True, True)',
    ]


def test_pcc_native_custom_type_name_under_self_backend_no_libpython(tmp_path):
    site = _compile_typespec_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import specdemo\n" "print(specdemo.Spec.__name__)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "Spec"


def test_pcc_native_custom_type_method_descriptor_under_self_backend_no_libpython(
    tmp_path,
):
    site = _compile_typespec_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import specdemo\n"
        "obj = specdemo.Spec()\n"
        "first = specdemo.Spec.marker\n"
        "second = specdemo.Spec.marker\n"
        "print(first is second, first(obj, 41))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "True 41"


def test_pcc_native_custom_metaclass_typecheck_under_self_backend_no_libpython(
    tmp_path,
):
    site = _compile_typespec_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import specdemo\nprint(specdemo.metatype_check())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "3"


# A metaclass derived from type, built the way protobuf's upb module
# (python/message.c) builds MessageMeta: type's slots are read through a
# heap subtype of type, the metatype keeps its own data after type's
# __basicsize__, its tp_new calls type's tp_new with a C base and a Python
# base, and its tp_getattro defers to type's and caches what it computes
# with setattr on the class.  It also imports sys and collections.abc from
# C, registers a C type with an ABC and copies a Python method onto it, as
# upb's PyUpb_AddClassWithRegister does.
_METATYPE_FROM_TYPE_SOURCE = """\
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <string.h>

/* The shape of protobuf upb's python/message.c: a metaclass derived from
 * type whose instances carry trailing data after type's own layout, built
 * from type's slots fetched through a heap subtype (CPythonBits). */

typedef struct {
    PyObject_HEAD
    long value;
} Base;

static PyObject *base_new(PyTypeObject *type, PyObject *args, PyObject *kwds) {
    (void)args;
    (void)kwds;
    Base *self = (Base *)PyType_GenericAlloc(type, 0);
    if (self != NULL) self->value = 7;
    return (PyObject *)self;
}

static PyObject *base_value(PyObject *self, PyObject *unused) {
    (void)unused;
    return PyLong_FromLong(((Base *)self)->value);
}

static PyMethodDef base_methods[] = {
    {"value", base_value, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL},
};

static PyType_Slot base_slots[] = {
    {Py_tp_new, base_new},
    {Py_tp_methods, base_methods},
    {0, NULL},
};

static PyType_Spec base_spec = {
    "metademo.Base", sizeof(Base), 0,
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, base_slots,
};

typedef struct {
    long number;
} MetaData;

static struct {
    newfunc type_new;
    destructor type_dealloc;
    getattrofunc type_getattro;
    setattrofunc type_setattro;
    traverseproc type_traverse;
    inquiry type_clear;
    size_t type_basicsize;
} bits;

static PyObject *base_type;
static PyTypeObject *meta_type;

static long text_length(const char *text) {
    long n = 0;
    while (text[n] != 0) n++;
    return n;
}

static MetaData *meta_data(PyObject *cls) {
    return (MetaData *)((char *)cls + bits.type_basicsize);
}

static destructor find_type_dealloc(PyTypeObject *subtype) {
    destructor subtype_dealloc = PyType_GetSlot(subtype, Py_tp_dealloc);
    for (size_t i = 0; i < 2000; i += sizeof(uintptr_t)) {
        destructor candidate;
        memcpy(&candidate, (char *)subtype + i, sizeof(destructor));
        if (candidate == subtype_dealloc) {
            destructor found;
            memcpy(&found, (char *)&PyType_Type + i, sizeof(destructor));
            return found;
        }
    }
    return NULL;
}

static PyObject *meta_new(PyTypeObject *type, PyObject *args, PyObject *kwds) {
    const char *name;
    PyObject *bases, *dict;
    static char *kwlist[] = {"name", "bases", "dict", NULL};
    if (!PyArg_ParseTupleAndKeywords(args, kwds, "sO!O!:Meta", kwlist, &name,
                                     &PyTuple_Type, &bases, &PyDict_Type, &dict))
        return NULL;
    if (PyTuple_Size(bases) != 1) {
        PyErr_SetString(PyExc_TypeError, "Meta classes take exactly one base");
        return NULL;
    }
    PyObject *slots = PyTuple_New(0);
    if (slots == NULL || PyDict_SetItemString(dict, "__slots__", slots) < 0) return NULL;
    Py_DECREF(slots);
    PyObject *call_args = Py_BuildValue("s(OO)O", name, base_type,
                                        PyTuple_GetItem(bases, 0), dict);
    if (call_args == NULL) return NULL;
    PyObject *cls = bits.type_new(type, call_args, NULL);
    Py_DECREF(call_args);
    if (cls == NULL) return NULL;
    meta_data(cls)->number = (long)PyDict_Size(dict) * 100 + text_length(name);
    return cls;
}

static PyObject *meta_getattro(PyObject *cls, PyObject *name) {
    PyObject *ret = bits.type_getattro(cls, name);
    if (ret != NULL) return ret;
    PyErr_Clear();
    const char *text = PyUnicode_AsUTF8(name);
    if (text != NULL && strcmp(text, "NUMBER") == 0) {
        ret = PyLong_FromLong(meta_data(cls)->number + 1000);
        /* upb caches what it computes in the class dict */
        if (ret != NULL && PyObject_SetAttr(cls, name, ret) < 0) {
            Py_DECREF(ret);
            return NULL;
        }
        meta_data(cls)->number = 0;
        return ret;
    }
    PyErr_SetObject(PyExc_AttributeError, name);
    return NULL;
}

static PyType_Slot meta_slots[] = {
    {Py_tp_new, meta_new},
    {Py_tp_getattro, meta_getattro},
    {0, NULL},
};

static PyType_Spec meta_spec = {
    "metademo.Meta", 0, 0,
    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE, meta_slots,
};

static PyObject *probe(PyObject *self, PyObject *cls) {
    (void)self;
    long score = 0;
    if (bits.type_new == PyType_Type.tp_new) score += 1;
    if (bits.type_dealloc != NULL && bits.type_dealloc == PyType_Type.tp_dealloc) score += 2;
    if (bits.type_getattro == PyType_Type.tp_getattro) score += 4;
    if (bits.type_setattro == PyType_Type.tp_setattro) score += 8;
    if (bits.type_basicsize == sizeof(PyHeapTypeObject)) score += 16;
    if (Py_TYPE(cls) == meta_type) score += 32;
    if (PyType_IsSubtype((PyTypeObject *)cls, (PyTypeObject *)base_type)) score += 64;
    if (bits.type_traverse != NULL && bits.type_clear != NULL) score += 128;
    return PyLong_FromLong(score);
}

/* upb reads sys.hexversion */
static PyObject *hexmajor(PyObject *self, PyObject *unused) {
    (void)self;
    (void)unused;
    PyObject *sys = PyImport_ImportModule("sys");
    if (sys == NULL) return NULL;
    PyObject *hex = PyObject_GetAttrString(sys, "hexversion");
    Py_DECREF(sys);
    if (hex == NULL) return NULL;
    long value = PyLong_AsLong(hex);
    Py_DECREF(hex);
    return PyLong_FromLong(value >> 16);
}

/* upb's PyUpb_AddClassWithRegister: register a C type with an ABC, then
 * copy Python methods onto the C type (upb copies MutableMapping's). */
static PyObject *adopt(PyObject *self, PyObject *args) {
    (void)self;
    const char *abc_name, *method_name;
    PyObject *source;
    if (!PyArg_ParseTuple(args, "sOs", &abc_name, &source, &method_name)) return NULL;
    PyObject *abc = PyImport_ImportModule("collections.abc");
    if (abc == NULL) return NULL;
    PyObject *virtual_base = PyObject_GetAttrString(abc, abc_name);
    Py_DECREF(abc);
    if (virtual_base == NULL) return NULL;
    PyObject *registered = PyObject_CallMethod(virtual_base, "register", "O", base_type);
    if (registered == NULL) {
        Py_DECREF(virtual_base);
        return NULL;
    }
    long same = registered == base_type;
    Py_DECREF(registered);
    Py_DECREF(virtual_base);
    PyObject *method = PyObject_GetAttrString(source, method_name);
    if (method == NULL) return NULL;
    int status = PyObject_SetAttrString(base_type, method_name, method);
    Py_DECREF(method);
    if (status < 0) return NULL;
    return PyLong_FromLong(same);
}

/* upb builds UnknownField with collections.namedtuple at module init. */
static PyObject *pair(PyObject *self, PyObject *unused) {
    (void)self;
    (void)unused;
    PyObject *collections = PyImport_ImportModule("collections");
    if (collections == NULL) return NULL;
    PyObject *factory = PyObject_GetAttrString(collections, "namedtuple");
    Py_DECREF(collections);
    if (factory == NULL) return NULL;
    PyObject *cls = PyObject_CallFunction(factory, "ss", "Pair", "a b");
    Py_DECREF(factory);
    if (cls == NULL) return NULL;
    PyObject *value = PyObject_CallFunction(cls, "ii", 3, 4);
    Py_DECREF(cls);
    if (value == NULL) return NULL;
    PyObject *b = PyObject_GetAttrString(value, "b");
    Py_DECREF(value);
    return b;
}

static PyMethodDef module_methods[] = {
    {"probe", probe, METH_O, NULL},
    {"hexmajor", hexmajor, METH_NOARGS, NULL},
    {"adopt", adopt, METH_VARARGS, NULL},
    {"pair", pair, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL},
};

static PyModuleDef module_def = {
    PyModuleDef_HEAD_INIT, "metademo", NULL, -1, module_methods,
};

PyMODINIT_FUNC PyInit_metademo(void) {
    static PyType_Slot dummy_slots[] = {{0, NULL}};
    static PyType_Spec dummy_spec = {"module.DummyClass", 0, 0, Py_TPFLAGS_DEFAULT, dummy_slots};
    PyObject *bases = Py_BuildValue("(O)", &PyType_Type);
    if (bases == NULL) return NULL;
    PyTypeObject *dummy = (PyTypeObject *)PyType_FromSpecWithBases(&dummy_spec, bases);
    if (dummy == NULL) return NULL;
    bits.type_new = PyType_GetSlot(dummy, Py_tp_new);
    bits.type_dealloc = find_type_dealloc(dummy);
    bits.type_getattro = PyType_GetSlot(dummy, Py_tp_getattro);
    bits.type_setattro = PyType_GetSlot(dummy, Py_tp_setattro);
    bits.type_traverse = PyType_GetSlot(dummy, Py_tp_traverse);
    bits.type_clear = PyType_GetSlot(dummy, Py_tp_clear);
    PyObject *size = PyObject_GetAttrString((PyObject *)&PyType_Type, "__basicsize__");
    if (size == NULL) return NULL;
    bits.type_basicsize = (size_t)PyLong_AsLong(size);
    Py_DECREF(size);

    meta_spec.basicsize = (int)(bits.type_basicsize + sizeof(MetaData));
    meta_type = (PyTypeObject *)PyType_FromSpecWithBases(&meta_spec, bases);
    Py_DECREF(bases);
    if (meta_type == NULL) return NULL;
    base_type = PyType_FromSpec(&base_spec);
    if (base_type == NULL) return NULL;
    PyObject *label = PyLong_FromLong(3);
    if (label == NULL || PyObject_SetAttrString(base_type, "LABEL", label) < 0) return NULL;
    Py_DECREF(label);

    PyObject *m = PyModule_Create(&module_def);
    if (m == NULL) return NULL;
    Py_INCREF(base_type);
    if (PyModule_AddObject(m, "Base", base_type) < 0) return NULL;
    Py_INCREF(meta_type);
    if (PyModule_AddObject(m, "Meta", (PyObject *)meta_type) < 0) return NULL;
    return m;
}
"""

_METATYPE_FROM_TYPE_MAIN = """\
# metademo imports collections.abc and collections; the program does not.
import metademo


class Message(object):
    __slots__ = ()
    KIND = "native"


M = metademo.Meta("Msg", (Message,), {"x": 1})
print(metademo.probe(M))
print(M.NUMBER)
print(M.NUMBER)
print(M.LABEL)
print(M.x)
print(M.KIND)
print(M.__name__)
m = M()
print(m.value())
print(isinstance(m, Message))
print(isinstance(m, metademo.Base))
print(issubclass(M, Message))
print(issubclass(M, metademo.Base))
try:
    M.MISSING
except AttributeError:
    print("missing")
print(metademo.hexmajor())


class Helpers:
    def describe(self, prefix):
        return prefix + str(self.value())


print(metademo.adopt("MutableSequence", Helpers, "describe"))
print(M().describe("value "))
print(metademo.pair())

# A C type object reads and compares as a class, not as None.
D = metademo.Meta("Doc", (Message,), {"__module__": "fake_pb2"})
print(metademo.Base)
print(repr(metademo.Meta), str(D))
print("cls=%s" % metademo.Base)
print(type(D) is metademo.Meta, type(metademo.Base) is type, type(metademo.Meta) is type)
print(isinstance(metademo.Base, type), isinstance(D, type), isinstance(D, metademo.Meta))
print(issubclass(metademo.Meta, type), D.__qualname__, D.__module__)
print(hash(metademo.Base) == hash(metademo.Meta), len({metademo.Base: 1, D: 2, M: 3}))
"""


def test_pcc_native_metatype_derived_from_type_under_self_backend_no_libpython(
    tmp_path,
):
    site = _compile_extension(tmp_path, "metademo", _METATYPE_FROM_TYPE_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(_METATYPE_FROM_TYPE_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.14 prints the same for the same extension and script.
    assert run.stdout.splitlines() == [
        "255", "1203", "1203", "3", "1", "native", "Msg", "7",
        "True", "True", "True", "True", "missing", "783", "1", "value 7", "4",
        "<class 'metademo.Base'>",
        "<class 'metademo.Meta'> <class 'fake_pb2.Doc'>",
        "cls=<class 'metademo.Base'>",
        "True True True",
        "True True True",
        "True Doc fake_pb2",
        "False 3",
    ], run.stdout


_METATYPE_SUBCLASS_MAIN = """\
import metademo
from metademo import Meta

# protobuf's cpp_message binds the extension module by assignment.
_c = metademo


class Message(object):
    __slots__ = ()
    KIND = "native"


class Generated(metademo.Meta):
    \"\"\"Like protobuf's cpp_message.GeneratedProtocolMessageType.\"\"\"
    _DESCRIPTOR_KEY = "DESCRIPTOR"


class Bound(_c.Meta):
    @staticmethod
    def owner():
        return __class__


class Named(Meta):
    TAG = 3


G = Generated("Gen", (Message,), {"x": 5, "DESCRIPTOR": "desc"})
print(type(G) is metademo.Meta, isinstance(G, Generated), G.x, G.DESCRIPTOR, G.KIND, G.__name__)
print(G().value(), metademo.probe(G), G.NUMBER)
print(issubclass(Generated, metademo.Meta), Generated._DESCRIPTOR_KEY, Generated.__name__)
B = Bound("B", (Message,), {"y": 6})
N = Named("N", (Message,), {})
print(type(B) is Meta, B.y, issubclass(Bound, Meta), type(N).__name__, Named.TAG, issubclass(Named, Bound))
print(Bound.owner() is Bound, type("Late", (Meta,), {"LATE": 1}).LATE)
"""


def test_pcc_native_python_subclass_of_extension_metatype_under_self_backend_no_libpython(
    tmp_path,
):
    """A Python class deriving from a C metatype is a C heap type.

    protobuf's ``GeneratedProtocolMessageType(_message.MessageMeta)`` names
    its base as an attribute of a module bound by assignment; pcc dropped
    such a base, so calling the class made a plain instance. upb's
    MessageMeta.__new__ builds the class with its own metatype whatever
    type it is called with, and type.__call__ then skips __init__.
    """
    source = _METATYPE_FROM_TYPE_SOURCE.replace(
        "bits.type_new(type, call_args, NULL)",
        "bits.type_new(meta_type, call_args, NULL)",
    )
    assert source != _METATYPE_FROM_TYPE_SOURCE
    site = _compile_extension(tmp_path, "metademo", source)
    main = tmp_path / "main.py"
    main.write_text(_METATYPE_SUBCLASS_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.14 prints the same for the same extension and script.
    assert run.stdout.splitlines() == [
        "True False 5 desc native Gen",
        "7 255 1303",
        "True DESCRIPTOR Generated",
        "True 6 True Meta 3 False",
        "True 1",
    ], run.stdout


_MANY_TYPES_SOURCE = r"""
#include <Python.h>

/* upb makes one heap type per message class, past a thousand for a large
 * schema; pcc's type registry used to stop at 1024. */
typedef struct {
    PyObject_HEAD
    long n;
} Obj;

static PyObject *obj_value(PyObject *self, PyObject *unused) {
    (void)unused;
    return PyLong_FromLong(((Obj *)self)->n);
}

static PyMethodDef obj_methods[] = {
    {"value", obj_value, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL},
};

static PyType_Slot obj_slots[] = {
    {Py_tp_methods, obj_methods},
    {0, NULL},
};

/* "many.T<i>" without libc (pcc's fake headers have no snprintf). */
static void type_name(char *out, long i) {
    const char *prefix = "many.T";
    int n = 0;
    while (prefix[n]) {
        out[n] = prefix[n];
        n++;
    }
    char digits[24];
    int d = 0;
    do {
        digits[d++] = (char)('0' + i % 10);
        i /= 10;
    } while (i > 0);
    while (d > 0) out[n++] = digits[--d];
    out[n] = 0;
}

static PyObject *make(PyObject *module, PyObject *arg) {
    long count = PyLong_AsLong(arg);
    if (count < 0 && PyErr_Occurred()) return NULL;
    PyObject *out = PyList_New(0);
    if (out == NULL) return NULL;
    for (long i = 0; i < count; i++) {
        char *name = PyMem_Malloc(32);
        PyType_Spec *spec = PyMem_Malloc(sizeof(PyType_Spec));
        if (name == NULL || spec == NULL) return PyErr_NoMemory();
        type_name(name, i);
        spec->name = name;
        spec->basicsize = sizeof(Obj);
        spec->itemsize = 0;
        spec->flags = Py_TPFLAGS_DEFAULT;
        spec->slots = obj_slots;
        PyObject *type = PyType_FromModuleAndSpec(module, spec, NULL);
        if (type == NULL) return NULL;
        if (PyType_GetModule((PyTypeObject *)type) != module) {
            PyErr_SetString(PyExc_RuntimeError, "type lost its module");
            return NULL;
        }
        PyObject *obj = PyObject_CallNoArgs(type);
        Py_DECREF(type);
        if (obj == NULL) return NULL;
        ((Obj *)obj)->n = i;
        if (PyList_Append(out, obj) < 0) return NULL;
        Py_DECREF(obj);
    }
    return out;
}

static PyMethodDef module_methods[] = {
    {"make", make, METH_O, NULL},
    {NULL, NULL, 0, NULL},
};

static PyModuleDef module_def = {
    PyModuleDef_HEAD_INIT, "many", NULL, -1, module_methods,
};

PyMODINIT_FUNC PyInit_many(void) {
    return PyModule_Create(&module_def);
}
"""

_MANY_TYPES_MAIN = """\
import many

objs = many.make(1100)
last = objs[-1]
print(last.value(), type(last).__name__, objs[1023].value(), objs[1024].value())
print(len({type(o) for o in objs}), isinstance(last, type(last)), isinstance(last, type(objs[0])))
print(sum(o.value() for o in objs))
"""


def test_pcc_native_more_than_1024_heap_types_under_self_backend_no_libpython(tmp_path):
    site = _compile_extension(tmp_path, "many", _MANY_TYPES_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(_MANY_TYPES_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.14 prints the same for the same extension and script.
    assert run.stdout.splitlines() == [
        "1099 T1099 1023 1024",
        "1100 True False",
        "604450",
    ], run.stdout


def test_pcc_native_builtin_py_type_mapping_under_self_backend_no_libpython(tmp_path):
    """Py_TYPE on pcc builtin objects must resolve to the shim's &PyXxx_Type
    tokens (numpy compares Py_TYPE(o) against builtin type objects). Validates
    the builtin-tag mapping in py_capi_shim.c, including immediate (tagged) ints.
    `check()` returns 3 when both int and str map correctly."""
    site = _compile_typecheck_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import tcdemo\nprint('tc', tcdemo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "tc 3" in run.stdout, run.stdout


def test_pcc_native_subtype_check_under_self_backend_no_libpython(tmp_path):
    """Type-bridge inheritance + alloc surface under strict no-libpython.
    check() returns 63 = PyObject_TypeCheck(derived,&Base) + (derived,&Derived) +
    !(base,&Derived) + PyType_IsSubtype(&Derived,&Base) + !(&Base,&Derived) +
    PyObject_New(&Base) non-NULL — i.e. subtype walk (both PyObject_TypeCheck and
    PyType_IsSubtype) and _PyObject_New all work."""
    site = _compile_subtype_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import stdemo\nprint('st', stdemo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "st 63" in run.stdout, run.stdout


def test_pcc_native_type_ready_inherits_alloc_slot(tmp_path):
    site = _compile_subtype_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import stdemo\nprint(stdemo.alloc_slots())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "7"


def test_pcc_native_extension_numeric_conversion_slots(tmp_path):
    site = _compile_number_slot_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import numslotdemo\nprint(numslotdemo.check())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe, runtime_cc="pcc")
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.strip() == "63"


def test_pcc_native_extension_managed_dealloc_gate_under_self_backend_no_libpython(
    tmp_path,
):
    """The last Py_DECREF runs every extension type's tp_dealloc, as in
    CPython: C code drops its raw pointers to the object there (upb's
    object cache). A CPython tp_dealloc frees the body itself
    (PyObject_Del here); pcc owns that memory, frees it once afterwards,
    and must not free it twice."""
    site = _compile_managed_dealloc_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import mdemo\nprint('managed', mdemo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert "managed 101" in run.stdout, run.stdout


_OBJECT_CACHE_SOURCE = (
    '#define PY_SSIZE_T_CLEAN\n'
    '#include <Python.h>\n'
    'typedef struct { PyObject_HEAD long value; } Wrap;\n'
    "/* Borrowed, like upb's object cache: tp_dealloc drops it. */\n"
    'static PyObject *cache = NULL;\n'
    'static PyObject *wrap_type = NULL;\n'
    'static void wrap_dealloc(PyObject *self) {\n'
    '    if (cache == self) cache = NULL;\n'
    '    Py_TYPE(self)->tp_free(self);\n'
    '}\n'
    'static PyType_Slot wrap_slots[] = {{Py_tp_dealloc, wrap_dealloc}, {0, NULL}};\n'
    'static PyType_Spec wrap_spec = {\n'
    '    "cachedemo.Wrap", sizeof(Wrap), 0, Py_TPFLAGS_DEFAULT, wrap_slots,\n'
    '};\n'
    'static PyObject *get(PyObject *self, PyObject *noarg) {\n'
    '    (void)self; (void)noarg;\n'
    '    if (cache != NULL) { Py_INCREF(cache); return cache; }\n'
    '    cache = PyType_GenericNew((PyTypeObject *)wrap_type, NULL, NULL);\n'
    '    return cache;\n'
    '}\n'
    'static PyObject *alive(PyObject *self, PyObject *noarg) {\n'
    '    (void)self; (void)noarg;\n'
    '    return PyBool_FromLong(cache != NULL);\n'
    '}\n'
    'static PyMethodDef M[] = {\n'
    '    {"get", get, METH_NOARGS, ""}, {"alive", alive, METH_NOARGS, ""},\n'
    '    {NULL, NULL, 0, NULL},\n'
    '};\n'
    'static PyModuleDef mod = {PyModuleDef_HEAD_INIT, "cachedemo", NULL, -1, M};\n'
    'PyMODINIT_FUNC PyInit_cachedemo(void) {\n'
    '    wrap_type = PyType_FromSpec(&wrap_spec);\n'
    '    if (wrap_type == NULL) return NULL;\n'
    '    return PyModule_Create(&mod);\n'
    '}\n'
)

_OBJECT_CACHE_MAIN = (
    'import cachedemo\n'
    'a = cachedemo.get()\n'
    'b = cachedemo.get()\n'
    'print(a is b, cachedemo.alive())\n'
    'del a\n'
    'del b\n'
    'print(cachedemo.alive())\n'
    'c = cachedemo.get()\n'
    'print(type(c).__name__, cachedemo.alive())\n'
)


def test_extension_tp_dealloc_clears_its_object_cache(tmp_path):
    """Dropping the last Python reference runs tp_dealloc, so C code that
    keeps a borrowed pointer to its live wrapper (upb's object cache) hears
    of the death and hands out a fresh object, not the freed one."""
    site = _compile_extension(tmp_path, "cachedemo", _OBJECT_CACHE_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(_OBJECT_CACHE_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "True True\nFalse\nWrap True\n", run.stdout


_GC_CYCLE_SOURCE = (
    '#define PY_SSIZE_T_CLEAN\n'
    '#include <Python.h>\n'
    'typedef struct { PyObject_HEAD PyObject *ref; } Node;\n'
    "/* Borrowed, like upb's object cache: tp_dealloc drops it. */\n"
    'static PyObject *cache = NULL;\n'
    'static long deallocs = 0;\n'
    'static int node_traverse(PyObject *self, visitproc visit, void *arg) {\n'
    '    Py_VISIT(((Node *)self)->ref);\n'
    '    return 0;\n'
    '}\n'
    'static int node_clear(PyObject *self) {\n'
    '    Py_CLEAR(((Node *)self)->ref);\n'
    '    return 0;\n'
    '}\n'
    'static void node_dealloc(PyObject *self) {\n'
    '    PyObject_GC_UnTrack(self);\n'
    '    if (cache == self) cache = NULL;\n'
    '    deallocs += 1;\n'
    '    Py_CLEAR(((Node *)self)->ref);\n'
    '    Py_TYPE(self)->tp_free(self);\n'
    '}\n'
    'static PyObject *node_set(PyObject *self, PyObject *value) {\n'
    '    Py_INCREF(value);\n'
    '    Py_XSETREF(((Node *)self)->ref, value);\n'
    '    cache = self;\n'
    '    Py_RETURN_NONE;\n'
    '}\n'
    'static PyMethodDef node_methods[] = {\n'
    '    {"set", node_set, METH_O, ""}, {NULL, NULL, 0, NULL},\n'
    '};\n'
    'static PyType_Slot node_slots[] = {\n'
    '    {Py_tp_dealloc, node_dealloc}, {Py_tp_traverse, node_traverse},\n'
    '    {Py_tp_clear, node_clear}, {Py_tp_methods, node_methods},\n'
    '    {Py_tp_new, PyType_GenericNew}, {0, NULL},\n'
    '};\n'
    'static PyType_Spec node_spec = {\n'
    '    "cycdemo.Node", sizeof(Node), 0, Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HAVE_GC,\n'
    '    node_slots,\n'
    '};\n'
    'static PyObject *node_type = NULL;\n'
    '/* PyObject_GC_New leaves the object untracked until PyObject_GC_Track. */\n'
    'static PyObject *fresh(PyObject *self, PyObject *noarg) {\n'
    '    (void)self; (void)noarg;\n'
    '    Node *node = PyObject_GC_New(Node, (PyTypeObject *)node_type);\n'
    '    if (node == NULL) return NULL;\n'
    '    node->ref = NULL;\n'
    '    PyObject_GC_Track((PyObject *)node);\n'
    '    return (PyObject *)node;\n'
    '}\n'
    'static PyObject *alive(PyObject *self, PyObject *noarg) {\n'
    '    (void)self; (void)noarg;\n'
    '    return PyBool_FromLong(cache != NULL);\n'
    '}\n'
    'static PyObject *count(PyObject *self, PyObject *noarg) {\n'
    '    (void)self; (void)noarg;\n'
    '    return PyLong_FromLong(deallocs);\n'
    '}\n'
    'static PyMethodDef M[] = {\n'
    '    {"alive", alive, METH_NOARGS, ""}, {"deallocs", count, METH_NOARGS, ""},\n'
    '    {"fresh", fresh, METH_NOARGS, ""},\n'
    '    {NULL, NULL, 0, NULL},\n'
    '};\n'
    'static PyModuleDef mod = {PyModuleDef_HEAD_INIT, "cycdemo", NULL, -1, M};\n'
    'PyMODINIT_FUNC PyInit_cycdemo(void) {\n'
    '    PyObject *m = PyModule_Create(&mod);\n'
    '    if (m == NULL) return NULL;\n'
    '    node_type = PyType_FromSpec(&node_spec);\n'
    '    if (node_type == NULL) return NULL;\n'
    '    Py_INCREF(node_type);\n'
    '    if (PyModule_AddObject(m, "Node", node_type) < 0) return NULL;\n'
    '    return m;\n'
    '}\n'
)

_GC_CYCLE_MAIN = (
    'import gc\n'
    'import cycdemo\n'
    '\n'
    '\n'
    'class Holder:\n'
    '    pass\n'
    '\n'
    '\n'
    'h = Holder()\n'
    'n = cycdemo.Node()\n'
    'n.set(h)\n'
    'h.node = n\n'
    'print(cycdemo.alive(), cycdemo.deallocs())\n'
    'del h\n'
    'del n\n'
    'gc.collect()\n'
    'print(cycdemo.alive(), cycdemo.deallocs())\n'
    'a = cycdemo.Node()\n'
    'b = cycdemo.Node()\n'
    'a.set(b)\n'
    'b.set(a)\n'
    'del a\n'
    'del b\n'
    'gc.collect()\n'
    'print(cycdemo.alive(), cycdemo.deallocs())\n'
    'c = cycdemo.fresh()\n'
    'd = cycdemo.fresh()\n'
    'c.set(d)\n'
    'd.set(c)\n'
    'del c\n'
    'del d\n'
    'gc.collect()\n'
    'print(cycdemo.alive(), cycdemo.deallocs())\n'
)


def test_extension_gc_cycle_is_collected_through_tp_dealloc(tmp_path):
    """A cycle through an extension object of a GC type is garbage for
    gc.collect(): a Python object and a Node, two Nodes, and two Nodes made
    by PyObject_GC_New and tracked with PyObject_GC_Track. The object is
    tracked from PyType_GenericAlloc or PyObject_GC_Track, and the collector
    frees it through its tp_dealloc, which drops the borrowed cache
    pointer. pcc left every cycle alive and never ran tp_dealloc."""
    site = _compile_extension(tmp_path, "cycdemo", _GC_CYCLE_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(_GC_CYCLE_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.14 prints the same for the same extension and script.
    assert run.stdout == "True 0\nFalse 1\nFalse 3\nFalse 5\n", run.stdout


_FINALIZE_SOURCE = (
    '#include <Python.h>\n'
    '\n'
    'typedef struct {\n'
    '    PyObject_HEAD\n'
    '    PyObject *ref;\n'
    '    int resurrect;\n'
    '} Res;\n'
    '\n'
    'static Py_ssize_t finalizes = 0;\n'
    'static Py_ssize_t deallocs = 0;\n'
    'static Py_ssize_t plain_finalizes = 0;\n'
    'static PyObject *saved = NULL;\n'
    '\n'
    'static void res_finalize(PyObject *self) {\n'
    '    Res *res = (Res *)self;\n'
    '    finalizes += 1;\n'
    '    if (res->resurrect) {\n'
    '        res->resurrect = 0;\n'
    '        PyList_Append(saved, self);\n'
    '    }\n'
    '}\n'
    '\n'
    'static void res_dealloc(PyObject *self) {\n'
    '    if (PyObject_CallFinalizerFromDealloc(self) < 0) return;\n'
    '    PyObject_GC_UnTrack(self);\n'
    '    deallocs += 1;\n'
    '    Py_CLEAR(((Res *)self)->ref);\n'
    '    PyTypeObject *tp = Py_TYPE(self);\n'
    '    tp->tp_free(self);\n'
    '    Py_DECREF(tp);\n'
    '}\n'
    '\n'
    'static int res_traverse(PyObject *self, visitproc visit, void *arg) {\n'
    '    Py_VISIT(((Res *)self)->ref);\n'
    '    return 0;\n'
    '}\n'
    '\n'
    'static int res_clear(PyObject *self) {\n'
    '    Py_CLEAR(((Res *)self)->ref);\n'
    '    return 0;\n'
    '}\n'
    '\n'
    'static PyObject *res_set(PyObject *self, PyObject *other) {\n'
    '    Py_INCREF(other);\n'
    '    Py_XSETREF(((Res *)self)->ref, other);\n'
    '    Py_RETURN_NONE;\n'
    '}\n'
    '\n'
    'static PyObject *res_keep(PyObject *self, PyObject *noarg) {\n'
    '    ((Res *)self)->resurrect = 1;\n'
    '    Py_RETURN_NONE;\n'
    '}\n'
    '\n'
    'static PyMethodDef res_methods[] = {\n'
    '    {"set", res_set, METH_O, ""},\n'
    '    {"keep", res_keep, METH_NOARGS, ""},\n'
    '    {NULL, NULL, 0, NULL},\n'
    '};\n'
    '\n'
    'static PyType_Slot res_slots[] = {\n'
    '    {Py_tp_dealloc, res_dealloc},\n'
    '    {Py_tp_traverse, res_traverse},\n'
    '    {Py_tp_clear, res_clear},\n'
    '    {Py_tp_finalize, res_finalize},\n'
    '    {Py_tp_methods, res_methods},\n'
    '    {Py_tp_new, PyType_GenericNew},\n'
    '    {0, NULL},\n'
    '};\n'
    '\n'
    'static PyType_Spec res_spec = {\n'
    '    "findemo.Res", sizeof(Res), 0,\n'
    '    Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HAVE_GC, res_slots,\n'
    '};\n'
    '\n'
    '/* No tp_dealloc: the interpreter runs tp_finalize before freeing. */\n'
    'static void plain_finalize(PyObject *self) {\n'
    '    plain_finalizes += 1;\n'
    '}\n'
    '\n'
    'static PyType_Slot plain_slots[] = {\n'
    '    {Py_tp_finalize, plain_finalize},\n'
    '    {Py_tp_new, PyType_GenericNew},\n'
    '    {0, NULL},\n'
    '};\n'
    '\n'
    'static PyType_Spec plain_spec = {\n'
    '    "findemo.Plain", sizeof(PyObject), 0, Py_TPFLAGS_DEFAULT, plain_slots,\n'
    '};\n'
    '\n'
    'static PyObject *counts(PyObject *self, PyObject *noarg) {\n'
    '    return Py_BuildValue("(nnn)", finalizes, deallocs, plain_finalizes);\n'
    '}\n'
    '\n'
    'static PyObject *saved_len(PyObject *self, PyObject *noarg) {\n'
    '    return PyLong_FromSsize_t(PyList_Size(saved));\n'
    '}\n'
    '\n'
    '/* Empty the saved list (a fresh one), dropping its references. */\n'
    'static int release_saved(void) {\n'
    '    PyObject *fresh = PyList_New(0);\n'
    '    if (fresh == NULL) return -1;\n'
    '    Py_SETREF(saved, fresh);\n'
    '    return 0;\n'
    '}\n'
    '\n'
    '/* The last saved object; the list is emptied. */\n'
    'static PyObject *take(PyObject *self, PyObject *noarg) {\n'
    '    PyObject *item = PyList_GetItem(saved, PyList_Size(saved) - 1);\n'
    '    if (item == NULL) return NULL;\n'
    '    Py_INCREF(item);\n'
    '    if (release_saved() < 0) {\n'
    '        Py_DECREF(item);\n'
    '        return NULL;\n'
    '    }\n'
    '    return item;\n'
    '}\n'
    '\n'
    'static PyObject *release(PyObject *self, PyObject *noarg) {\n'
    '    if (release_saved() < 0) return NULL;\n'
    '    Py_RETURN_NONE;\n'
    '}\n'
    '\n'
    'static PyObject *is_finalized(PyObject *self, PyObject *obj) {\n'
    '    return PyBool_FromLong(PyObject_GC_IsFinalized(obj));\n'
    '}\n'
    '\n'
    'static PyMethodDef module_methods[] = {\n'
    '    {"counts", counts, METH_NOARGS, ""},\n'
    '    {"saved_len", saved_len, METH_NOARGS, ""},\n'
    '    {"take", take, METH_NOARGS, ""},\n'
    '    {"release", release, METH_NOARGS, ""},\n'
    '    {"is_finalized", is_finalized, METH_O, ""},\n'
    '    {NULL, NULL, 0, NULL},\n'
    '};\n'
    '\n'
    'static struct PyModuleDef module_def = {\n'
    '    PyModuleDef_HEAD_INIT, "findemo", NULL, -1, module_methods,\n'
    '};\n'
    '\n'
    'PyMODINIT_FUNC PyInit_findemo(void) {\n'
    '    PyObject *m = PyModule_Create(&module_def);\n'
    '    if (m == NULL) return NULL;\n'
    '    saved = PyList_New(0);\n'
    '    if (saved == NULL) return NULL;\n'
    '    PyObject *res = PyType_FromSpec(&res_spec);\n'
    '    if (res == NULL || PyModule_AddObject(m, "Res", res) < 0) return NULL;\n'
    '    PyObject *plain = PyType_FromSpec(&plain_spec);\n'
    '    if (plain == NULL || PyModule_AddObject(m, "Plain", plain) < 0) return NULL;\n'
    '    return m;\n'
    '}\n'
)

_FINALIZE_MAIN = (
    'import gc\n'
    'import findemo\n'
    '\n'
    '\n'
    'def show(label):\n'
    '    print(label, *findemo.counts(), findemo.saved_len())\n'
    '\n'
    '\n'
    'r = findemo.Res()\n'
    'del r\n'
    'show("refcount")\n'
    'a = findemo.Res()\n'
    'b = findemo.Res()\n'
    'a.set(b)\n'
    'b.set(a)\n'
    'del a\n'
    'del b\n'
    'gc.collect()\n'
    'show("cycle")\n'
    'k = findemo.Res()\n'
    'k.keep()\n'
    'del k\n'
    'show("resurrected")\n'
    'k = findemo.take()\n'
    'print(findemo.is_finalized(k))\n'
    'del k\n'
    'show("died again")\n'
    'c = findemo.Res()\n'
    'd = findemo.Res()\n'
    'c.set(d)\n'
    'd.set(c)\n'
    'c.keep()\n'
    'del c\n'
    'del d\n'
    'gc.collect()\n'
    'show("cycle resurrected")\n'
    'findemo.release()\n'
    'gc.collect()\n'
    'show("cycle collected")\n'
    'p = findemo.Plain()\n'
    'del p\n'
    'show("plain")\n'
)


def test_extension_tp_finalize_runs_once_and_may_resurrect(tmp_path):
    """tp_finalize (PEP 442) of an extension type runs once per object: from
    tp_dealloc through PyObject_CallFinalizerFromDealloc, from gc.collect()
    for a cycle (tp_dealloc then skips it), and from the interpreter for a
    type without tp_dealloc. A finalizer that stores the object resurrects
    it, from tp_dealloc or from the collector; the object is then freed
    later without a second finalizer call. pcc declared none of this API
    and never called tp_finalize."""
    site = _compile_extension(tmp_path, "findemo", _FINALIZE_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(_FINALIZE_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.14 prints the same for the same extension and script.
    assert run.stdout == (
        "refcount 1 1 0 0\n"
        "cycle 3 3 0 0\n"
        "resurrected 4 3 0 1\n"
        "True\n"
        "died again 4 4 0 0\n"
        "cycle resurrected 6 4 0 1\n"
        "cycle collected 6 6 0 0\n"
        "plain 6 6 1 0\n"
    ), run.stdout


_CAPI_GAPS_SOURCE = (
    '#include <Python.h>\n'
    '#include <stddef.h>\n'
    '#ifndef offsetof\n'
    '#define offsetof(type, member) __builtin_offsetof(type, member)\n'
    '#endif\n'
    '\n'
    'static int finalized = 0;\n'
    'static PyObject *resurrected = NULL;\n'
    '\n'
    'typedef struct {\n'
    '    PyObject_HEAD\n'
    '    PyObject *weaklist;\n'
    '    int resurrect;\n'
    '} BaseObject;\n'
    '\n'
    'static void base_finalize(PyObject *self) {\n'
    '    finalized++;\n'
    '    if (((BaseObject *)self)->resurrect) {\n'
    '        ((BaseObject *)self)->resurrect = 0;\n'
    '        Py_INCREF(self);\n'
    '        resurrected = self;\n'
    '    }\n'
    '}\n'
    '\n'
    'static void base_dealloc(PyObject *self) {\n'
    '    if (PyObject_CallFinalizerFromDealloc(self) < 0) return;\n'
    '    if (((BaseObject *)self)->weaklist != NULL) PyObject_ClearWeakRefs(self);\n'
    '    PyObject_Free(self);\n'
    '}\n'
    '\n'
    'static PyObject *base_static_o(PyObject *self, PyObject *arg) {\n'
    '    return Py_BuildValue("(iO)", self == NULL, arg);\n'
    '}\n'
    '\n'
    'static PyObject *base_static_noargs(PyObject *self, PyObject *unused) {\n'
    '    return PyBool_FromLong(self == NULL);\n'
    '}\n'
    '\n'
    'static PyMethodDef base_methods[] = {\n'
    '    {"static_o", base_static_o, METH_O | METH_STATIC, NULL},\n'
    '    {"static_noargs", base_static_noargs, METH_NOARGS | METH_STATIC, NULL},\n'
    '    {NULL, NULL, 0, NULL},\n'
    '};\n'
    '\n'
    'static PyTypeObject BaseType = {\n'
    '    PyVarObject_HEAD_INIT(NULL, 0)\n'
    '    .tp_name = "gapdemo.Base",\n'
    '    .tp_basicsize = sizeof(BaseObject),\n'
    '    .tp_dealloc = base_dealloc,\n'
    '    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,\n'
    '    .tp_weaklistoffset = offsetof(BaseObject, weaklist),\n'
    '    .tp_methods = base_methods,\n'
    '    .tp_new = PyType_GenericNew,\n'
    '    .tp_finalize = base_finalize,\n'
    '};\n'
    '\n'
    'static PyTypeObject DerivedType = {\n'
    '    PyVarObject_HEAD_INIT(NULL, 0)\n'
    '    .tp_name = "gapdemo.Derived",\n'
    '    .tp_basicsize = sizeof(BaseObject),\n'
    '    .tp_dealloc = base_dealloc,\n'
    '    .tp_flags = Py_TPFLAGS_DEFAULT,\n'
    '    .tp_weaklistoffset = offsetof(BaseObject, weaklist),\n'
    '    .tp_new = PyType_GenericNew,\n'
    '};\n'
    '\n'
    'static PyObject *finalized_count(PyObject *m, PyObject *unused) {\n'
    '    return PyLong_FromLong(finalized);\n'
    '}\n'
    '\n'
    'static PyObject *set_resurrect(PyObject *m, PyObject *o) {\n'
    '    ((BaseObject *)o)->resurrect = 1;\n'
    '    Py_RETURN_NONE;\n'
    '}\n'
    '\n'
    'static PyObject *take_resurrected(PyObject *m, PyObject *unused) {\n'
    '    PyObject *r = resurrected;\n'
    '    resurrected = NULL;\n'
    '    if (r == NULL) Py_RETURN_NONE;\n'
    '    return r;\n'
    '}\n'
    '\n'
    'static PyObject *object_check(PyObject *m, PyObject *o) {\n'
    '    return PyLong_FromLong(PyObject_TypeCheck(o, &PyBaseObject_Type));\n'
    '}\n'
    '\n'
    'static PyObject *subtype_checks(PyObject *m, PyObject *unused) {\n'
    '    return Py_BuildValue("(ii)", PyType_IsSubtype(&DerivedType, &PyBaseObject_Type),\n'
    '                         PyType_IsSubtype(&PyLong_Type, &PyBaseObject_Type));\n'
    '}\n'
    '\n'
    'static PyMethodDef module_methods[] = {\n'
    '    {"finalized", finalized_count, METH_NOARGS, NULL},\n'
    '    {"set_resurrect", set_resurrect, METH_O, NULL},\n'
    '    {"take_resurrected", take_resurrected, METH_NOARGS, NULL},\n'
    '    {"object_check", object_check, METH_O, NULL},\n'
    '    {"subtype_checks", subtype_checks, METH_NOARGS, NULL},\n'
    '    {NULL, NULL, 0, NULL},\n'
    '};\n'
    '\n'
    'static struct PyModuleDef gapdemo_module = {\n'
    '    PyModuleDef_HEAD_INIT, "gapdemo", NULL, -1, module_methods,\n'
    '};\n'
    '\n'
    'PyMODINIT_FUNC PyInit_gapdemo(void) {\n'
    '    DerivedType.tp_base = &BaseType;\n'
    '    if (PyType_Ready(&BaseType) < 0 || PyType_Ready(&DerivedType) < 0) return NULL;\n'
    '    PyObject *m = PyModule_Create(&gapdemo_module);\n'
    '    if (m == NULL) return NULL;\n'
    '    Py_INCREF(&BaseType);\n'
    '    Py_INCREF(&DerivedType);\n'
    '    if (PyModule_AddObject(m, "Base", (PyObject *)&BaseType) < 0) return NULL;\n'
    '    if (PyModule_AddObject(m, "Derived", (PyObject *)&DerivedType) < 0) return NULL;\n'
    '    return m;\n'
    '}\n'
)


_CAPI_GAPS_MAIN = (
    'import weakref\n'
    'import gapdemo\n'
    '\n'
    '\n'
    'class P:\n'
    '    pass\n'
    '\n'
    '\n'
    'print("static", gapdemo.Base.static_o(5), gapdemo.Base().static_o(6),\n'
    '      gapdemo.Base.static_noargs(), gapdemo.Derived().static_noargs())\n'
    'print("object", [gapdemo.object_check(x) for x in (1, "s", [], P(), gapdemo.Base(), gapdemo.Derived(), None)],\n'
    '      gapdemo.subtype_checks())\n'
    'before = gapdemo.finalized()\n'
    'd = gapdemo.Derived()\n'
    'del d\n'
    'print("inherited_finalize", gapdemo.finalized() - before)\n'
    'b = gapdemo.Base()\n'
    'w = weakref.ref(b)\n'
    'gapdemo.set_resurrect(b)\n'
    'del b\n'
    'back = gapdemo.take_resurrected()\n'
    'print("resurrected", back is not None, w() is back)\n'
    'del back\n'
    'print("dead", w() is None)\n'
)


def test_extension_static_methods_object_base_inherited_finalize_and_weakrefs(tmp_path):
    """Four C API behaviours CPython has and pcc lacked. A METH_STATIC
    method is looked up from the type or an instance as a function with no
    self and is called with a NULL self (pcc refused the flag, and from the
    type it bound the first argument as self). PyObject_TypeCheck(o,
    &PyBaseObject_Type) is true for every object and PyType_IsSubtype(T,
    &PyBaseObject_Type) for every type (pcc: false, since no tp_base chain
    reaches object). A C type whose tp_base has tp_finalize inherits it, as
    PyType_Ready's inherit_slots does (pcc never ran it). An extension object
    that its tp_finalize resurrects keeps its weakrefs, which die only with
    the object (pcc cleared them before tp_dealloc)."""
    site = _compile_extension(tmp_path, "gapdemo", _CAPI_GAPS_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(_CAPI_GAPS_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.15 prints the same for the same extension and script.
    assert run.stdout == (
        "static (1, 5) (1, 6) True True\n"
        "object [1, 1, 1, 1, 1, 1, 1] (1, 1)\n"
        "inherited_finalize 1\n"
        "resurrected True True\n"
        "dead True\n"
    ), run.stdout


_BUILDVALUE_SOURCE = (
    '#include <Python.h>\n'
    '\n'
    'static void dirty_stack(void) {\n'
    '    volatile long junk[64];\n'
    '    for (int i = 0; i < 64; i++) junk[i] = -1L;\n'
    '}\n'
    '\n'
    '#define CASE(name, ...) \\\n'
    '    static PyObject *name(PyObject *self, PyObject *noarg) { dirty_stack(); return Py_BuildValue(__VA_ARGS__); }\n'
    '\n'
    'CASE(longs, "(lll)", 1L, 2L, 3L)\n'
    'CASE(mixed, "(llLi)", 1L, 2L, 3LL, 4)\n'
    'CASE(neg_ints, "(bhi)", -1, -2, -3)\n'
    'CASE(unsigned_small, "(BHI)", 200, 60000, 4000000000U)\n'
    'CASE(wide, "(lkLKn)", -5L, 18446744073709551615UL, -7LL, 18446744073709551615ULL, (Py_ssize_t)-9)\n'
    'CASE(chars, "(cC)", \'A\', 0x263A)\n'
    'CASE(boolean, "(pp)", 0, 7)\n'
    'CASE(floats, "(fd)", 1.5, -2.25)\n'
    'CASE(strings, "(ss#yy#zz#)", "ab", "cdef", 2, "gh", "ijkl", 3, NULL, "zz", 1)\n'
    'CASE(empty, "")\n'
    'CASE(single, "i", 42)\n'
    'CASE(two_top, "ii", 1, 2)\n'
    'CASE(nested, "[i(s{s:i})]", 1, "x", "k", 2)\n'
    'CASE(separators, "(i, i:i\\ti)", 1, 2, 3, 4)\n'
    'CASE(cstring_u, "(UU#)", "uv", "wxyz", 2)\n'
    '\n'
    '/* Ints from variables: unoptimized code loads them with a 32-bit load,\n'
    '   so the upper half of their vararg slot is zero, not a sign extension. */\n'
    'static PyObject *int_vars(PyObject *self, PyObject *noarg) {\n'
    '    volatile int a = -1;\n'
    '    volatile short b = -2;\n'
    '    return Py_BuildValue("(ih)", a, b);\n'
    '}\n'
    '\n'
    'static PyObject *twice(void *arg) { return PyLong_FromLong(2 * *(long *)arg); }\n'
    'static PyObject *converter(PyObject *self, PyObject *noarg) {\n'
    '    long v = 21;\n'
    '    return Py_BuildValue("(iO&i)", 1, twice, &v, 3);\n'
    '}\n'
    '\n'
    "/* A NULL item fails the whole call and keeps the item's own error. */\n"
    'static PyObject *null_steal(PyObject *self, PyObject *noarg) {\n'
    '    PyErr_SetString(PyExc_KeyError, "inner");\n'
    '    return Py_BuildValue("(iN)", 1, (PyObject *)NULL);\n'
    '}\n'
    '\n'
    "/* A NULL item with no error set is CPython's SystemError. */\n"
    'static PyObject *null_object(PyObject *self, PyObject *noarg) {\n'
    '    return Py_BuildValue("(O)", (PyObject *)NULL);\n'
    '}\n'
    '\n'
    'static PyObject *many(PyObject *self, PyObject *noarg) {\n'
    '    return Py_BuildValue(\n'
    '        "(iiiiiiiiii iiiiiiiiii iiiiiiiiii iiiiiiiiii iiiiiiiiii iiiiiiiiii iiiiiiiiii)",\n'
    '        0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19,\n'
    '        20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39,\n'
    '        40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59,\n'
    '        60, 61, 62, 63, 64, 65, 66, 67, 68, 69);\n'
    '}\n'
    '\n'
    'static PyMethodDef m[] = {\n'
    '    {"longs", longs, METH_NOARGS, ""}, {"mixed", mixed, METH_NOARGS, ""},\n'
    '    {"neg_ints", neg_ints, METH_NOARGS, ""}, {"unsigned_small", unsigned_small, METH_NOARGS, ""},\n'
    '    {"wide", wide, METH_NOARGS, ""}, {"chars", chars, METH_NOARGS, ""},\n'
    '    {"boolean", boolean, METH_NOARGS, ""}, {"floats", floats, METH_NOARGS, ""},\n'
    '    {"strings", strings, METH_NOARGS, ""}, {"empty", empty, METH_NOARGS, ""},\n'
    '    {"single", single, METH_NOARGS, ""}, {"two_top", two_top, METH_NOARGS, ""},\n'
    '    {"nested", nested, METH_NOARGS, ""}, {"separators", separators, METH_NOARGS, ""},\n'
    '    {"cstring_u", cstring_u, METH_NOARGS, ""}, {"converter", converter, METH_NOARGS, ""},\n'
    '    {"null_steal", null_steal, METH_NOARGS, ""}, {"null_object", null_object, METH_NOARGS, ""},\n'
    '    {"many", many, METH_NOARGS, ""},\n'
    '    {"int_vars", int_vars, METH_NOARGS, ""},\n'
    '    {NULL, NULL, 0, NULL}};\n'
    'static struct PyModuleDef d = {PyModuleDef_HEAD_INIT, "bvdemo", NULL, -1, m};\n'
    'PyMODINIT_FUNC PyInit_bvdemo(void) { return PyModule_Create(&d); }\n'
)

_BUILDVALUE_MAIN = (
    'import bvdemo\n'
    'for name in ("longs", "mixed", "neg_ints", "unsigned_small", "wide", "chars",\n'
    '             "boolean", "floats", "strings", "empty", "single", "two_top",\n'
    '             "nested", "separators", "cstring_u", "converter", "null_steal",\n'
    '             "null_object", "int_vars"):\n'
    '    try:\n'
    '        print(name, repr(getattr(bvdemo, name)()))\n'
    '    except Exception as exc:\n'
    '        print(name, "raised", type(exc).__name__, exc)\n'
    't = bvdemo.many()\n'
    'print("many", len(t), t[0], t[63], t[-1])\n'
)


def test_py_buildvalue_formats_match_cpython(tmp_path):
    """Py_BuildValue reads each format code as CPython's do_mkvalue does:
    "ll" is two longs, B H I c C p are supported, an int code reads only
    the C int of its vararg slot (an int variable leaves the upper half
    zero, so -1 arrived as 4294967295), U is a C string, O& calls its
    converter, an empty format is None, ':' separates, a NULL object fails
    the call (keeping a pending error, else SystemError), and a tuple holds
    more than 64 items. pcc read "(lll)" as two items, rejected B H I c C
    p, ':' and O&, returned () for "" and None for a NULL object, took a
    U argument for an object, and capped a tuple at 64 items."""
    site = _compile_extension(tmp_path, "bvdemo", _BUILDVALUE_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(_BUILDVALUE_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.14 prints the same for the same extension and script.
    assert run.stdout == (
        'longs (1, 2, 3)\n'
        'mixed (1, 2, 3, 4)\n'
        'neg_ints (-1, -2, -3)\n'
        'unsigned_small (200, 60000, 4000000000)\n'
        'wide (-5, 18446744073709551615, -7, 18446744073709551615, -9)\n'
        "chars (b'A', '☺')\n"
        'boolean (False, True)\n'
        'floats (1.5, -2.25)\n'
        "strings ('ab', 'cd', b'gh', b'ijk', None, 'z')\n"
        'empty None\n'
        'single 42\n'
        'two_top (1, 2)\n'
        "nested [1, ('x', {'k': 2})]\n"
        'separators (1, 2, 3, 4)\n'
        "cstring_u ('uv', 'wx')\n"
        'converter (1, 42, 3)\n'
        "null_steal raised KeyError 'inner'\n"
        'null_object raised SystemError NULL object passed to Py_BuildValue\n'
        'int_vars (-1, -2)\n'
        'many 70 0 63 69\n'
    ), run.stdout


_CALLFUNCTION_SOURCE = (
    '#include <Python.h>\n'
    '\n'
    "/* Each call's result: the arguments f received, as a tuple. */\n"
    'static PyObject *calls(PyObject *self, PyObject *args) {\n'
    '    PyObject *f, *obj, *tup, *lst;\n'
    '    if (!PyArg_ParseTuple(args, "OOOO", &f, &obj, &tup, &lst)) return NULL;\n'
    '    PyObject *r[11];\n'
    '    r[0] = PyObject_CallFunction(f, "(ii)", 1, 2);\n'
    '    r[1] = PyObject_CallFunction(f, "O", tup);\n'
    '    r[2] = PyObject_CallFunction(f, "O", lst);\n'
    '    r[3] = PyObject_CallFunction(f, "ii", 3, 4);\n'
    '    r[4] = PyObject_CallFunction(f, "i", 5);\n'
    '    r[5] = PyObject_CallFunction(f, "");\n'
    '    r[6] = PyObject_CallFunction(f, NULL);\n'
    '    r[7] = PyObject_CallFunction(f, "((ii))", 6, 7);\n'
    '    r[8] = PyObject_CallFunction(f, "(ii)i", 8, 9, 10);\n'
    '    r[9] = PyObject_CallMethod(obj, "m", "(ii)", 11, 12);\n'
    '    r[10] = PyObject_CallMethod(obj, "m", "O", tup);\n'
    '    PyObject *out = PyTuple_New(11);\n'
    '    if (out == NULL) return NULL;\n'
    '    for (int i = 0; i < 11; i++) {\n'
    '        if (r[i] == NULL) return NULL;\n'
    '        PyTuple_SetItem(out, i, r[i]);\n'
    '    }\n'
    '    return out;\n'
    '}\n'
    '\n'
    'static PyMethodDef m[] = {{"calls", calls, METH_VARARGS, ""}, {NULL, NULL, 0, NULL}};\n'
    'static struct PyModuleDef d = {PyModuleDef_HEAD_INIT, "cfdemo", NULL, -1, m};\n'
    'PyMODINIT_FUNC PyInit_cfdemo(void) { return PyModule_Create(&d); }\n'
)

_CALLFUNCTION_MAIN = (
    'import cfdemo\n'
    '\n'
    '\n'
    'def f(*args):\n'
    '    return args\n'
    '\n'
    '\n'
    'class Obj:\n'
    '    def m(self, *args):\n'
    '        return ("m",) + args\n'
    '\n'
    '\n'
    'for result in cfdemo.calls(f, Obj(), ("a", "b"), ["c", "d"]):\n'
    '    print(result)\n'
)


def test_call_function_passes_a_single_tuple_as_the_arguments(tmp_path):
    """PyObject_CallFunction and PyObject_CallMethod build their arguments
    with Py_BuildValue's format, and a single item that is a tuple is the
    argument tuple itself, as in CPython: "(ii)" calls f(1, 2), "O" with a
    tuple calls f(*tuple), while "O" with a list, "i", "ii" and "(ii)i"
    pass their items, and "" or no format calls f(). pcc wrapped the
    single tuple again, calling f((1, 2)) and f(("a", "b"))."""
    site = _compile_extension(tmp_path, "cfdemo", _CALLFUNCTION_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(_CALLFUNCTION_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.14 prints the same for the same extension and script.
    assert run.stdout == (
        '(1, 2)\n'
        "('a', 'b')\n"
        "(['c', 'd'],)\n"
        '(3, 4)\n'
        '(5,)\n'
        '()\n'
        '()\n'
        '((6, 7),)\n'
        '((8, 9), 10)\n'
        "('m', 11, 12)\n"
        "('m', 'a', 'b')\n"
    ), run.stdout


_TUPLE_SUBCLASS_SOURCE = (
    '#include <Python.h>\n'
    '\n'
    'static PyObject *as_bool(int v) { return PyBool_FromLong(v); }\n'
    '\n'
    '/* What the tuple C API reports for obj. */\n'
    'static PyObject *probe(PyObject *self, PyObject *obj) {\n'
    '    PyObject *slice, *fast, *items;\n'
    '    Py_ssize_t n;\n'
    '    int check = PyTuple_Check(obj);\n'
    '    int exact = PyTuple_CheckExact(obj);\n'
    '    if (!check) {\n'
    '        return Py_BuildValue("(NN)", as_bool(check), as_bool(exact));\n'
    '    }\n'
    '    n = PyTuple_GET_SIZE(obj);\n'
    '    if (n < 0) return NULL;\n'
    '    items = PyList_New(0);\n'
    '    if (items == NULL) return NULL;\n'
    '    for (Py_ssize_t i = 0; i < n; i++) {\n'
    '        PyObject *item = PyTuple_GET_ITEM(obj, i);\n'
    '        if (item == NULL || PyList_Append(items, item) < 0) {\n'
    '            Py_DECREF(items);\n'
    '            return NULL;\n'
    '        }\n'
    '    }\n'
    '    slice = PyTuple_GetSlice(obj, 1, n);\n'
    '    if (slice == NULL) {\n'
    '        Py_DECREF(items);\n'
    '        return NULL;\n'
    '    }\n'
    '    fast = PySequence_Fast(obj, "not a sequence");\n'
    '    if (fast == NULL) {\n'
    '        Py_DECREF(items);\n'
    '        Py_DECREF(slice);\n'
    '        return NULL;\n'
    '    }\n'
    '    n = PySequence_Fast_GET_SIZE(fast);\n'
    '    Py_DECREF(fast);\n'
    '    return Py_BuildValue("(NNnNNnN)", as_bool(check), as_bool(exact),\n'
    '                         PyTuple_GET_SIZE(obj), items, slice, n,\n'
    '                         as_bool(PyObject_TypeCheck(obj, &PyTuple_Type)));\n'
    '}\n'
    '\n'
    '/* Calls f with obj as the argument tuple, three ways. */\n'
    'static PyObject *calls(PyObject *self, PyObject *args) {\n'
    '    PyObject *f, *obj, *a, *b, *c;\n'
    '    if (!PyArg_ParseTuple(args, "OO", &f, &obj)) return NULL;\n'
    '    a = PyObject_Call(f, obj, NULL);\n'
    '    if (a == NULL) return NULL;\n'
    '    b = PyObject_CallObject(f, obj);\n'
    '    if (b == NULL) {\n'
    '        Py_DECREF(a);\n'
    '        return NULL;\n'
    '    }\n'
    '    c = PyObject_CallFunction(f, "O", obj);\n'
    '    if (c == NULL) {\n'
    '        Py_DECREF(a);\n'
    '        Py_DECREF(b);\n'
    '        return NULL;\n'
    '    }\n'
    '    return Py_BuildValue("(NNN)", a, b, c);\n'
    '}\n'
    '\n'
    "/* PyArg_ParseTuple's O! with PyTuple_Type. */\n"
    'static PyObject *typed(PyObject *self, PyObject *args) {\n'
    '    PyObject *obj;\n'
    '    if (!PyArg_ParseTuple(args, "O!", &PyTuple_Type, &obj)) return NULL;\n'
    '    return PyLong_FromSsize_t(PyTuple_GET_SIZE(obj));\n'
    '}\n'
    '\n'
    'static PyMethodDef m[] = {\n'
    '    {"probe", probe, METH_O, ""},\n'
    '    {"calls", calls, METH_VARARGS, ""},\n'
    '    {"typed", typed, METH_VARARGS, ""},\n'
    '    {NULL, NULL, 0, NULL},\n'
    '};\n'
    'static struct PyModuleDef d = {PyModuleDef_HEAD_INIT, "tsdemo", NULL, -1, m};\n'
    'PyMODINIT_FUNC PyInit_tsdemo(void) { return PyModule_Create(&d); }\n'
)

_TUPLE_SUBCLASS_MAIN = (
    'import tsdemo\n'
    '\n'
    '\n'
    'class Pair(tuple):\n'
    '    extra = "x"\n'
    '\n'
    '\n'
    'class Named(Pair):\n'
    '    def first(self):\n'
    '        return self[0]\n'
    '\n'
    '\n'
    'def f(*args):\n'
    '    return args\n'
    '\n'
    '\n'
    'values = [\n'
    '    ("tuple", (1, 2, 3)),\n'
    '    ("subclass", Pair((4, 5, 6))),\n'
    '    ("deeper", Named(("a", "b"))),\n'
    '    ("empty_subclass", Pair()),\n'
    '    ("list", [7, 8]),\n'
    '    ("str", "ab"),\n'
    ']\n'
    'for name, value in values:\n'
    '    print(name, tsdemo.probe(value))\n'
    'for name, value in values[:4]:\n'
    '    print(name, "calls", tsdemo.calls(f, value))\n'
    'for name, value in values[:4]:\n'
    '    print(name, "typed", tsdemo.typed(value))\n'
    'try:\n'
    '    tsdemo.typed([1])\n'
    'except TypeError as exc:\n'
    '    print("typed list raised TypeError")\n'
)


def test_tuple_c_api_accepts_tuple_subclass_instances(tmp_path):
    """A tuple subclass instance is a tuple to the C API, as in CPython:
    PyTuple_Check is true (PyTuple_CheckExact stays false), PyTuple_GET_SIZE,
    PyTuple_GET_ITEM and PyTuple_GetSlice read its items, PySequence_Fast
    copies it, PyObject_Call, PyObject_CallObject and PyObject_CallFunction
    "O" take it as the argument tuple, and PyObject_TypeCheck and
    PyArg_ParseTuple "O!" accept it for PyTuple_Type. pcc answered false
    from PyTuple_Check and PyObject_TypeCheck, and PyObject_Call raised
    TypeError for it."""
    site = _compile_extension(tmp_path, "tsdemo", _TUPLE_SUBCLASS_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(_TUPLE_SUBCLASS_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.14 prints the same for the same extension and script.
    assert run.stdout == (
        'tuple (True, True, 3, [1, 2, 3], (2, 3), 3, True)\n'
        'subclass (True, False, 3, [4, 5, 6], (5, 6), 3, True)\n'
        "deeper (True, False, 2, ['a', 'b'], ('b',), 2, True)\n"
        'empty_subclass (True, False, 0, [], (), 0, True)\n'
        'list (False, False)\n'
        'str (False, False)\n'
        'tuple calls ((1, 2, 3), (1, 2, 3), (1, 2, 3))\n'
        'subclass calls ((4, 5, 6), (4, 5, 6), (4, 5, 6))\n'
        "deeper calls (('a', 'b'), ('a', 'b'), ('a', 'b'))\n"
        'empty_subclass calls ((), (), ())\n'
        'tuple typed 3\n'
        'subclass typed 3\n'
        'deeper typed 2\n'
        'empty_subclass typed 0\n'
        'typed list raised TypeError\n'
    ), run.stdout


_BUILTIN_SUBCLASS_SOURCE = (
    '#include <Python.h>\n'
    '\n'
    'static PyObject *checks(PyObject *self, PyObject *o) {\n'
    '    return Py_BuildValue("(iii)(iii)(iii)(iii)(iii)",\n'
    '        PyList_Check(o), PyList_CheckExact(o), PyObject_TypeCheck(o, &PyList_Type),\n'
    '        PyDict_Check(o), PyDict_CheckExact(o), PyObject_TypeCheck(o, &PyDict_Type),\n'
    '        PyUnicode_Check(o), PyUnicode_CheckExact(o), PyObject_TypeCheck(o, &PyUnicode_Type),\n'
    '        PyLong_Check(o), PyLong_CheckExact(o), PyObject_TypeCheck(o, &PyLong_Type),\n'
    '        PyFloat_Check(o), PyFloat_CheckExact(o), PyObject_TypeCheck(o, &PyFloat_Type));\n'
    '}\n'
    '\n'
    'static PyObject *lists(PyObject *self, PyObject *o) {\n'
    '    Py_ssize_t before = PyList_Size(o);\n'
    '    PyObject *first = PyList_GetItem(o, 0);\n'
    '    if (first == NULL) return NULL;\n'
    '    if (PyList_Append(o, first) < 0) return NULL;\n'
    '    PyObject *z = PyUnicode_FromString("z");\n'
    '    if (PyList_SetItem(o, 0, z) < 0) return NULL;\n'
    '    PyObject *as_tuple = PyList_AsTuple(o);\n'
    '    if (as_tuple == NULL) return NULL;\n'
    '    PyObject *fast = PySequence_Fast(o, "not a sequence");\n'
    '    if (fast == NULL) return NULL;\n'
    '    PyObject *fast_items = PyList_New(0);\n'
    '    for (Py_ssize_t i = 0; i < PySequence_Fast_GET_SIZE(fast); i++)\n'
    '        PyList_Append(fast_items, PySequence_Fast_GET_ITEM(fast, i));\n'
    '    PyObject *r = Py_BuildValue("(nnNN)", before, PyList_GET_SIZE(o), as_tuple, fast_items);\n'
    '    Py_DECREF(fast);\n'
    '    return r;\n'
    '}\n'
    '\n'
    'static PyObject *dicts(PyObject *self, PyObject *o) {\n'
    '    Py_ssize_t before = PyDict_Size(o);\n'
    '    PyObject *a = PyDict_GetItemString(o, "a");\n'
    '    int has_b = PyDict_Contains(o, PyUnicode_FromString("b"));\n'
    '    PyObject *one = PyLong_FromLong(1);\n'
    '    if (PyDict_SetItemString(o, "new", one) < 0) return NULL;\n'
    '    Py_DECREF(one);\n'
    '    PyObject *seen = PyList_New(0);\n'
    '    Py_ssize_t pos = 0;\n'
    '    PyObject *key, *value;\n'
    '    while (PyDict_Next(o, &pos, &key, &value)) PyList_Append(seen, key);\n'
    '    PyObject *keys = PyDict_Keys(o);\n'
    '    PyObject *mkeys = PyMapping_Keys(o);\n'
    '    if (keys == NULL || mkeys == NULL) return NULL;\n'
    '    return Py_BuildValue("(nOinNNN)", before, a ? a : Py_None, has_b,\n'
    '                         PyDict_GET_SIZE(o), seen, keys, mkeys);\n'
    '}\n'
    '\n'
    'static PyObject *strs(PyObject *self, PyObject *o) {\n'
    '    Py_ssize_t size = -1;\n'
    '    const char *utf8 = PyUnicode_AsUTF8AndSize(o, &size);\n'
    '    if (utf8 == NULL) return NULL;\n'
    '    PyObject *abc = PyUnicode_FromString("abc");\n'
    '    PyObject *bang = PyUnicode_FromString("!");\n'
    '    PyObject *b = PyUnicode_FromString("b");\n'
    '    PyObject *c = PyUnicode_FromString("c");\n'
    '    Py_ssize_t length = PyUnicode_GetLength(o);\n'
    '    return Py_BuildValue("(snnisiinii)", utf8, size, length,\n'
    '        PyUnicode_Compare(o, abc),\n'
    '        PyUnicode_AsUTF8(PyUnicode_Concat(o, bang)),\n'
    '        PyUnicode_Contains(o, b),\n'
    '        (int)PyUnicode_Find(o, c, 0, length, 1),\n'
    '        PyUnicode_GET_LENGTH(o),\n'
    '        (int)PyUnicode_ReadChar(o, 1),\n'
    '        PyUnicode_EqualToUTF8(o, "abc"));\n'
    '}\n'
    '\n'
    'static PyObject *nums(PyObject *self, PyObject *o) {\n'
    '    long as_long = PyLong_AsLong(o);\n'
    '    long long as_ll = PyLong_AsLongLong(o);\n'
    '    unsigned long long as_ull = PyLong_AsUnsignedLongLong(o);\n'
    '    Py_ssize_t as_ssize = PyLong_AsSsize_t(o);\n'
    '    double as_double = PyLong_AsDouble(o);\n'
    '    double as_fdouble = PyFloat_AsDouble(o);\n'
    '    if (PyErr_Occurred()) return NULL;\n'
    '    return Py_BuildValue("(lLKndd)", as_long, as_ll, as_ull, as_ssize, as_double, as_fdouble);\n'
    '}\n'
    '\n'
    'static PyObject *floats(PyObject *self, PyObject *o) {\n'
    '    double value = PyFloat_AsDouble(o);\n'
    '    if (PyErr_Occurred()) return NULL;\n'
    '    return PyFloat_FromDouble(value * 2);\n'
    '}\n'
    '\n'
    'static PyObject *parse(PyObject *self, PyObject *args) {\n'
    '    const char *text, *word;\n'
    '    Py_ssize_t text_len;\n'
    '    long number;\n'
    '    int small;\n'
    '    Py_ssize_t index;\n'
    '    if (!PyArg_ParseTuple(args, "s#lsin", &text, &text_len, &number, &word, &small, &index))\n'
    '        return NULL;\n'
    '    return Py_BuildValue("(snlsin)", text, text_len, number, word, small, index);\n'
    '}\n'
    '\n'
    'static PyObject *from_text(PyObject *self, PyObject *o) {\n'
    '    PyObject *as_int = PyLong_FromUnicodeObject(o, 10);\n'
    '    if (as_int == NULL) return NULL;\n'
    '    PyObject *as_float = PyFloat_FromString(o);\n'
    '    if (as_float == NULL) return NULL;\n'
    '    return Py_BuildValue("(NN)", as_int, as_float);\n'
    '}\n'
    '\n'
    'static PyMethodDef m[] = {\n'
    '    {"checks", checks, METH_O, ""},\n'
    '    {"lists", lists, METH_O, ""},\n'
    '    {"dicts", dicts, METH_O, ""},\n'
    '    {"strs", strs, METH_O, ""},\n'
    '    {"nums", nums, METH_O, ""},\n'
    '    {"floats", floats, METH_O, ""},\n'
    '    {"parse", parse, METH_VARARGS, ""},\n'
    '    {"from_text", from_text, METH_O, ""},\n'
    '    {NULL, NULL, 0, NULL},\n'
    '};\n'
    'static struct PyModuleDef d = {PyModuleDef_HEAD_INIT, "subchk", NULL, -1, m};\n'
    'PyMODINIT_FUNC PyInit_subchk(void) { return PyModule_Create(&d); }\n'
)

_BUILTIN_SUBCLASS_MAIN = (
    'import subchk\n'
    '\n'
    '\n'
    'class L(list):\n'
    '    pass\n'
    '\n'
    '\n'
    'class Dd(dict):\n'
    '    def keys(self):\n'
    '        return ["overridden"]\n'
    '\n'
    '\n'
    'class S(str):\n'
    '    pass\n'
    '\n'
    '\n'
    'class I(int):\n'
    '    pass\n'
    '\n'
    '\n'
    'class F(float):\n'
    '    pass\n'
    '\n'
    '\n'
    'for name, value in [\n'
    '    ("list", [1]), ("list_sub", L([1])), ("dict", {}), ("dict_sub", Dd()),\n'
    '    ("str", "x"), ("str_sub", S("x")), ("int", 3), ("int_sub", I(3)),\n'
    '    ("bool", True), ("float", 1.5), ("float_sub", F(1.5)),\n'
    ']:\n'
    '    print(name, subchk.checks(value))\n'
    '\n'
    'for name, value in [("list", ["a", "b"]), ("list_sub", L(["a", "b"]))]:\n'
    '    print(name, subchk.lists(value), list(value), len(value))\n'
    '\n'
    'for name, value in [("dict", {"a": 1, "b": 2}), ("dict_sub", Dd(a=1, b=2))]:\n'
    '    print(name, subchk.dicts(value), sorted(dict.keys(value)))\n'
    '\n'
    'for name, value in [("str", "abc"), ("str_sub", S("abc")), ("str_sub2", S("xbcd"))]:\n'
    '    print(name, subchk.strs(value))\n'
    '\n'
    'for name, value in [("int", 7), ("int_sub", I(7)), ("bool", True)]:\n'
    '    print(name, subchk.nums(value))\n'
    '\n'
    'for name, value in [("float", 1.25), ("float_sub", F(1.25)), ("int_sub", I(4))]:\n'
    '    print(name, subchk.floats(value))\n'
    '\n'
    'print("parse", subchk.parse("hi", 5, "yo", 6, 7))\n'
    'print("parse_sub", subchk.parse(S("hey"), I(8), S("ok"), I(9), I(10)))\n'
    'print("from_text", subchk.from_text("42"), subchk.from_text(S("42")))\n'
)


def test_c_api_accepts_list_dict_str_int_float_subclass_instances(tmp_path):
    """A list, dict, str, int or float subclass instance is that type to the
    C API, as in CPython: PyX_Check and PyObject_TypeCheck are true (and
    PyX_CheckExact false), PyList_*, PyDict_*, PyUnicode_* and PyLong_*
    read and write the value the instance holds, PySequence_Fast copies a
    list subclass, PyMapping_Keys calls a dict subclass's own keys(), and
    PyArg_ParseTuple "s", "s#", "l", "i" and "n" accept the subclasses.
    PyObject_TypeCheck(True, &PyLong_Type) is true through bool's tp_base.
    pcc answered false from every check for these subclasses and raised
    TypeError from the calls that read them."""
    site = _compile_extension(tmp_path, "subchk", _BUILTIN_SUBCLASS_SOURCE)
    main = tmp_path / "main.py"
    main.write_text(_BUILTIN_SUBCLASS_MAIN, encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.14 prints the same for the same extension and script.
    assert run.stdout == (
        'list ((1, 1, 1), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0))\n'
        'list_sub ((1, 0, 1), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0))\n'
        'dict ((0, 0, 0), (1, 1, 1), (0, 0, 0), (0, 0, 0), (0, 0, 0))\n'
        'dict_sub ((0, 0, 0), (1, 0, 1), (0, 0, 0), (0, 0, 0), (0, 0, 0))\n'
        'str ((0, 0, 0), (0, 0, 0), (1, 1, 1), (0, 0, 0), (0, 0, 0))\n'
        'str_sub ((0, 0, 0), (0, 0, 0), (1, 0, 1), (0, 0, 0), (0, 0, 0))\n'
        'int ((0, 0, 0), (0, 0, 0), (0, 0, 0), (1, 1, 1), (0, 0, 0))\n'
        'int_sub ((0, 0, 0), (0, 0, 0), (0, 0, 0), (1, 0, 1), (0, 0, 0))\n'
        'bool ((0, 0, 0), (0, 0, 0), (0, 0, 0), (1, 0, 1), (0, 0, 0))\n'
        'float ((0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0), (1, 1, 1))\n'
        'float_sub ((0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0), (1, 0, 1))\n'
        "list (2, 3, ('z', 'b', 'a'), ['z', 'b', 'a']) ['z', 'b', 'a'] 3\n"
        "list_sub (2, 3, ('z', 'b', 'a'), ['z', 'b', 'a']) ['z', 'b', 'a'] 3\n"
        "dict (2, 1, 1, 3, ['a', 'b', 'new'], ['a', 'b', 'new'], ['a', 'b', 'new']) ['a', 'b', 'new']\n"
        "dict_sub (2, 1, 1, 3, ['a', 'b', 'new'], ['a', 'b', 'new'], ['overridden']) ['a', 'b', 'new']\n"
        "str ('abc', 3, 3, 0, 'abc!', 1, 2, 3, 98, 1)\n"
        "str_sub ('abc', 3, 3, 0, 'abc!', 1, 2, 3, 98, 1)\n"
        "str_sub2 ('xbcd', 4, 4, 1, 'xbcd!', 1, 2, 4, 98, 0)\n"
        'int (7, 7, 7, 7, 7.0, 7.0)\n'
        'int_sub (7, 7, 7, 7, 7.0, 7.0)\n'
        'bool (1, 1, 1, 1, 1.0, 1.0)\n'
        'float 2.5\n'
        'float_sub 2.5\n'
        'int_sub 8.0\n'
        "parse ('hi', 2, 5, 'yo', 6, 7)\n"
        "parse_sub ('hey', 3, 8, 'ok', 9, 10)\n"
        'from_text (42, 42.0) (42, 42.0)\n'
    ), run.stdout


def test_pcc_native_link_symbols_behave_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for the batch 7-9 link symbols added to
    py_capi_shim.c for numpy's no-libpython link surface (PyTuple_GetSlice,
    PyObject_AsFileDescriptor, Py_GenericAlias, PyUnicode_AsLatin1String,
    PyErr_NormalizeException). They were link-validated only; this exercises
    them at runtime under strict --backend self.
    check() returns 31 when all five behave correctly."""
    site = _compile_linksym_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import lsdemo\nprint('ls', lsdemo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "ls 31" in run.stdout, run.stdout


def test_pcc_native_contextvar_get_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for the single-context contextvar (PyContextVar_New
    + PyContextVar_Get from batch 10, PyContextVar_Set from batch 14) in
    py_capi_shim.c — a real object, not a stub, since numpy.errstate creates a
    ContextVar at import and numpy alloc.c calls PyContextVar_Set. check() returns
    7: Get returns the var's own default (5) for a NULL default arg, the explicit
    default arg (9) when unset, and the set value (7) after Set — correct CPython
    single-context semantics under the native pipeline."""
    site = _compile_contextvar_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import cvdemo\n"
        "cv = cvdemo.make()\n"
        "token = cv.set(7)\n"
        "before = cv.get()\n"
        "cv.reset(token)\n"
        "after = cv.get()\n"
        "print('cv', cvdemo.check(), before * 10 + after)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "cv 7 75" in run.stdout, run.stdout


def test_pcc_native_buildvalue_dict_under_self_backend_no_libpython(tmp_path):
    site = _compile_buildvalue_dict_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import buildvaluedict\nprint(buildvaluedict.check())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["42"]


def test_pcc_native_buildvalue_nested_list_under_self_backend_no_libpython(tmp_path):
    site = _compile_buildvalue_dict_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import buildvaluedict\nprint(buildvaluedict.nested())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["127"]


def test_pcc_native_vaparse_tuple_and_keywords_under_self_backend_no_libpython(
    tmp_path,
):
    """Behavioral regression for the PyArg_ParseTupleAndKeywords -> (new)
    PyArg_VaParseTupleAndKeywords va_list-core delegation (canonical CPython
    refactor; PyArg_VaParseTupleAndKeywords is the symbol numpy's C core
    references). check(10, 20) parses "ll" through the core and returns 1020
    under strict --backend self."""
    site = _compile_vaparse_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import vademo\nprint('va', vademo.check(10, 20))\n", encoding="utf-8"
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "va 1020" in run.stdout, run.stdout


def test_pcc_native_eval_getbuiltins_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for PyEval_GetBuiltins — numpy's sole consumer
    (npy_PyFile_OpenFile) does PyDict_GetItemString(PyEval_GetBuiltins(), "open").
    check() returns 7: GetBuiltins is a non-NULL real dict, an absent key yields
    NULL without crashing, and it is a mutable persistent singleton (borrowed-ref
    semantics) under strict --backend self."""
    site = _compile_getbuiltins_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import ebdemo\nprint('eb', ebdemo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    env["PCC_RUNTIME_CC"] = "pcc"
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "eb 7" in run.stdout, run.stdout


def test_pcc_native_uniquely_referenced_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for PyUnstable_Object_IsUniquelyReferenced (full
    numpy _core references it for safe in-place mutation). check() returns 3 when
    a freshly-created object (refcount 1) is uniquely referenced and, after
    Py_INCREF (refcount 2), it is not — under the native pipeline."""
    site = _compile_uniqueref_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import urdemo\nprint('ur', urdemo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "ur 3" in run.stdout, run.stdout


def test_pcc_native_import_and_vectorcall_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for PyImport_Import (-> PyImport_ImportModule) and
    PyVectorcall_Call (-> PyObject_Call), batch 14, both referenced by the full
    numpy _core. The caller extension imports the sibling `demo` extension by name
    and invokes demo.add(2, 3) through the vectorcall entry. check() returns 7
    (import non-NULL, attr reachable, call == 5) under strict
    --backend self."""
    site = _compile_demo_extension(tmp_path)
    _compile_import_vectorcall_extension(tmp_path)  # same site as demo
    main = tmp_path / "main.py"
    main.write_text("import imdemo\nprint('im', imdemo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    env["PCC_RUNTIME_CC"] = "pcc"
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "im 7" in run.stdout, run.stdout


def test_pcc_native_type_vectorcall_dispatch_under_self_backend_no_libpython(tmp_path):
    """A C-extension type using NumPy's vectorcall layout dispatches its
    instance vectorcall slot for positional and keyword calls without recursing
    through ``tp_call = PyVectorcall_Call``."""
    site = _compile_type_vectorcall_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import typevcdemo\n"
        "def target(value, scale=1):\n"
        "    return value * scale\n"
        "vector = typevcdemo.make()\n"
        "def slice_vector(value):\n"
        "    return value[:, 1:5:2, None]\n"
        "items = []\n"
        "for item in vector:\n"
        "    items.append(item)\n"
        "print('typevc', vector(2, 3), vector(2, scale=4), "
        "typevcdemo.call_keyword(target), items, slice_vector(vector), "
        "typevcdemo.check_builtin_type(int), typevcdemo.call_method_offset())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe, runtime_cc="pcc")
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert "typevc 23 241 8 [5, 6] 73 1 1024" in run.stdout, run.stdout


def test_pcc_native_type_number_slot_subtract_under_self_backend_no_libpython(
    tmp_path,
):
    """Dynamic C-extension values use ``tp_as_number->nb_subtract``."""
    site = _compile_type_number_slot_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import typenumdemo\n"
        "left = typenumdemo.make(9)\n"
        "right = typenumdemo.make(4)\n"
        "negative = typenumdemo.make(-9)\n"
        "zero = typenumdemo.make(0)\n"
        "larger = typenumdemo.make(10)\n"
        "print('typenum', left - right, abs(negative), bool(zero), bool(left), left < larger, left + right, 2 + left, left + 0.5, 0.5 + left, left * right, 2 * left, left / 2, 18 / left)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert (
        "typenum 5 9 False True True 13 11 9.5 9.5 36 18 4.5 2.0" in run.stdout
    ), run.stdout


def test_pcc_native_extension_object_default_repr_names_its_c_type(tmp_path):
    """A C-extension object without tp_repr reads as object.__repr__ gives
    it: ``<module.qualname object at 0x..>`` from its PyTypeObject, as in
    CPython, never a placeholder name."""
    site = _compile_type_number_slot_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import typenumdemo\n"
        "left = typenumdemo.make(9)\n"
        "expected = '<typenumdemo.Number object at ' + hex(id(left)) + '>'\n"
        "print('typerepr', repr(left) == expected, str(left) == expected,"
        " f'{left!r}' == expected)\n"
        "print(repr(left))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines()[0] == "typerepr True True True", run.stdout


def test_module_repr_names_the_module_and_its_file(tmp_path):
    """repr(module) is CPython's ``<module 'name' from 'file'>``, for a
    compiled Python module and an extension module alike, and an extension
    module's __file__ is the shared library it was loaded from, as
    importlib's module_from_spec sets it. object.__repr__ still gives the
    default. pcc printed ``<module object at 0x..>`` for every module and
    gave an extension module no __file__."""
    site = _compile_extension(tmp_path, "clsdemo", _CLASS_METHOD_SOURCE)
    (site / "plainmod.py").write_text("VALUE = 1\n", encoding="utf-8")
    main = tmp_path / "main.py"
    main.write_text(
        'import clsdemo\n'
        'import plainmod\n'
        'print(repr(plainmod) == "<module \'plainmod\' from " + repr(plainmod.__file__) + ">")\n'
        'print(repr(clsdemo) == "<module \'clsdemo\' from " + repr(clsdemo.__file__) + ">")\n'
        'print(str(clsdemo) == repr(clsdemo), f"{plainmod!r}" == repr(plainmod))\n'
        'print(object.__repr__(plainmod) == "<module object at " + hex(id(plainmod)) + ">")\n'
        'print(clsdemo.__file__)\n',
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    # CPython 3.15 prints the same four lines for the same extension and
    # modules; its library name carries the ABI tag that pcc's does not.
    assert run.stdout == (
        "True\nTrue\nTrue True\nTrue\n" + str(site / "clsdemo.so") + "\n"
    ), run.stdout


def test_pcc_native_sys_getobject_flags_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for PySys_GetObject (batch 15) — numpy's
    npy_static_data init reads sys.flags.optimize at IMPORT and fails on NULL.
    check() returns 7: PySys_GetObject("flags") is a non-NULL real namespace,
    flags.optimize == 0 (accurate for pcc's no-O compile, matching numpy's exact
    PyObject_GetAttrString pattern), and an unprovided sys attr returns NULL —
    under strict --backend self."""
    site = _compile_sysflags_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import sfdemo\nprint('sf', sfdemo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "sf 7" in run.stdout, run.stdout


def test_pcc_native_generic_getdict_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for PyObject_GenericGetDict (batch 16), which numpy
    installs as a `__dict__` getset. A module-level function gets the module as
    self; check() returns 3 when PyObject_GenericGetDict(self, NULL) is a non-NULL
    dict that contains the module's own "check" entry — under strict
    --backend self."""
    site = _compile_genericgetdict_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import gddemo\nprint('gd', gddemo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "gd 3" in run.stdout, run.stdout


def test_pcc_native_seqiter_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for PySeqIter_New (batch 17) — a real sequence
    iterator driven through the C-API PyIter_Next path. check() returns 1 when
    iterating the tuple (10,20,30) yields exactly those 3 values (sum 60) then
    NULL, under strict --backend self."""
    site = _compile_seqiter_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import sidemo\nprint('si', sidemo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    env["PCC_RUNTIME_CC"] = "pcc"
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "si 1" in run.stdout, run.stdout


def test_pcc_native_pymethod_new_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for PyMethod_New (batch 17) — binds a function to a
    self via the runtime's instance-method machinery. check() returns 7 when the
    func is reachable, PyMethod_New(func, self) is non-NULL, and the result is a
    real callable, under strict --backend self."""
    site = _compile_pymethod_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import mndemo\nprint('mn', mndemo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "mn 7" in run.stdout, run.stdout


def test_pcc_native_batch18_host_symbols_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for batch 18 full-module host symbols (PyDict_Copy,
    PyDict_Merge, PyUnicode_Format, PyObject_GenericGetAttr/SetAttr), all routed
    to existing pcc primitives. check() returns 15 when copy/merge/format and the
    generic getattr/setattr round-trip all behave, under strict
    --backend self."""
    site = _compile_batch18_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import b18demo\nprint('b18', b18demo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "b18 15" in run.stdout, run.stdout


def test_pcc_native_batch19_host_symbols_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for batch 19 full-module host symbols (PySlice_New +
    PySlice_GetIndicesEx, PyArg_UnpackTuple, PyDictProxy_New, PyObject_Init).
    check() returns 31 when slice index computation (both an explicit and an
    all-None slice), tuple unpacking, the dict proxy read, and PyObject_Init
    passthrough all behave, under strict --backend self."""
    site = _compile_batch19_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import b19demo\nprint('b19', b19demo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "b19 31" in run.stdout, run.stdout


def test_pcc_native_batch2021_host_symbols_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for batch 20/21 host surface (PyUnicode_KIND,
    PyUnicode_READ_CHAR, PyUnicode_1BYTE_DATA, PyNumber_Divmod, _Py_HashDouble) —
    the symbols that let all 98 numpy _core files compile and link. check()
    returns 15 when KIND/READ_CHAR/1BYTE_DATA read the UTF-8 buffer correctly,
    PyNumber_Divmod(17,5)==(3,2), and _Py_HashDouble(NULL,2.0)==2, under strict
    --backend self."""
    site = _compile_batch2021_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import b21demo\nprint('b21', b21demo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "b21 15" in run.stdout, run.stdout


def test_pcc_native_unicode_writer_under_self_backend_no_libpython(tmp_path):
    site = _compile_unicode_writer_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import writerdemo\nprint('writer', writerdemo.check())\n", encoding="utf-8"
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "writer 7" in run.stdout, run.stdout


def test_pcc_native_decode_heaptype_batch_under_self_backend_no_libpython(tmp_path):
    site = _compile_decode_heaptype_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import decodeheapdemo\nprint('decodeheap', decodeheapdemo.check())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "decodeheap 31" in run.stdout, run.stdout


def test_pcc_native_simplejson_final_api_batch_under_self_backend_no_libpython(
    tmp_path,
):
    site = _compile_simplejson_final_api_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "class Target:\n"
        "    def combine(self, a, b):\n"
        "        return a * 10 + b\n"
        "import sjfinaldemo\n"
        "print('sjfinal', sjfinaldemo.check(Target()))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "sjfinal 31" in run.stdout, run.stdout


def test_capi_import_sees_compiled_python_module_under_self_backend_no_libpython(
    tmp_path,
):
    site = _compile_compiled_module_import_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import depmod\n"
        "import compiledimportdemo\n"
        "print('compiledimport', compiledimportdemo.lookup())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "compiledimport 41" in run.stdout, run.stdout


def test_capi_import_sees_native_math_module_under_self_backend_no_libpython(
    tmp_path,
):
    site = _compile_builtin_module_import_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import math\n"
        "import builtinimportdemo\n"
        "print('builtinimport', builtinimportdemo.lookup())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "builtinimport 7" in run.stdout, run.stdout


def test_capi_import_sees_explicit_pcc_python_math_port_under_self_backend(
    tmp_path,
):
    site = _compile_builtin_module_import_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import math\n"
        "import builtinimportdemo\n"
        "print('builtinimport', builtinimportdemo.lookup())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "python",
            str(REPO / "scripts" / "pcc_multi.py"),
            "--entry",
            "main",
            "--out",
            str(exe),
            "--backend",
            "self",
            "--ir-scaffold",
            "on",
            f"{main}=main",
            f"{REPO / 'pcc' / 'stdlib' / 'math.py'}=math",
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "builtinimport 7" in run.stdout, run.stdout


def test_capi_import_sees_pcc_python_builtin_module_graph_under_self_backend(
    tmp_path,
):
    site = _compile_builtin_module_graph_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import math\n"
        "import sys\n"
        "import time\n"
        "import gc\n"
        "import copy\n"
        "import builtinmodulegraphdemo\n"
        "print('builtinmodulegraph', builtinmodulegraphdemo.check())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "builtinmodulegraph 5" in run.stdout, run.stdout


def test_pcc_native_batch22_host_symbols_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for batch 22 host symbols (PyLong_FromUnicodeObject,
    PyFloat_FromString, PyLong_AsLongLongAndOverflow, PySlice_AdjustIndices) from
    numpy's C++ umath layer. check() returns 255 when str->int, str->float
    (as float(str) parses it), long-long-with-overflow, and slice-index
    adjustment all behave, under strict --backend self."""
    site = _compile_batch22_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import b22demo\nprint('b22', b22demo.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "b22 255" in run.stdout, run.stdout


def test_pcc_native_set_type_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for Py_SET_TYPE -> pcc_capi_set_type (batch 23), the
    sole symbol undefined when link-testing numpy's full _core. check() returns 3
    when a fresh Foo instance reports type Foo and, after Py_SET_TYPE(o, &BarType),
    reports type Bar, under strict --backend self."""
    site = _compile_settype_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import stdemo2\nprint('st2', stdemo2.check())\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "st2 3" in run.stdout, run.stdout


def test_pcc_native_multiphase_init_under_self_backend_no_libpython(tmp_path):
    """Behavioral regression for PEP 489 multi-phase C-extension init (numpy's
    _multiarray_umath uses it): PyInit returns PyModuleDef_Init(&def) with a
    Py_mod_exec slot, and the no-libpython loader must build the module + run the
    exec slot. The slot registers answer=42; this asserts mpdemo.answer == 42,
    proving the loader executes Py_mod_exec in the native pipeline."""
    site = _compile_multiphase_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import mpdemo\nprint('mp', mpdemo.answer)\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    assert "mp 42" in run.stdout, run.stdout


def test_pcc_native_extension_capsule_roundtrip_under_self_backend_no_libpython(
    tmp_path,
):
    site = _compile_capsule_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import capsdemo\n"
        "print(capsdemo.value())\n"
        "print(capsdemo.context_score())\n"
        "print(capsdemo.destructor_score())\n"
        "print(capsdemo.pointer_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)],
        text=True,
        capture_output=True,
        timeout=30,
        env=env,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["37", "48", "13", "31"]


def test_pcc_native_extension_capsule_import_loads_provider_under_self_backend_no_libpython(
    tmp_path,
):
    site = _compile_capsule_import_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import capicons\n"
        "print(capicons.value())\n"
        "print(capicons.table_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=180,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run = subprocess.run(
        [str(exe)],
        text=True,
        capture_output=True,
        timeout=30,
        env=env,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["73", "151"]


def test_pcc_native_extension_numpy_capi_provider_minimal_array_metadata(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n"
        "print(pccnpcons.table_shape_score())\n"
        "print(pccnpcons.type_object_score())\n"
        "print(pccnpcons.type_object_from_type_score())\n"
        "print(pccnpcons.unsupported_score())\n"
        "print(pccnpcons.ufunc_registration_score())\n"
        "print(pccnpcons.inferred_dtype_score())\n"
        "print(pccnpcons.descr_score())\n"
        "print(pccnpcons.fromany_score())\n"
        "print(pccnpcons.array_metadata_score())\n"
        "print(pccnpcons.pointer_metadata_score())\n"
        "print(pccnpcons.dtype_field_score())\n"
        "print(pccnpcons.dtype_classification_score())\n"
        "print(pccnpcons.scalar_kind_score())\n"
        "print(pccnpcons.can_coerce_scalar_score())\n"
        "print(pccnpcons.can_cast_scalar_score())\n"
        "print(pccnpcons.convert_common_type_score())\n"
        "print(pccnpcons.state_byteorder_score())\n"
        "print(pccnpcons.from_macro_score())\n"
        "print(pccnpcons.fill_byteorder_score())\n"
        "print(pccnpcons.shape_compare_score())\n"
        "print(pccnpcons.empty_zeros_score())\n"
        "print(pccnpcons.equiv_types_score())\n"
        "print(pccnpcons.new_from_descr_score())\n"
        "print(pccnpcons.new_score())\n"
        "print(pccnpcons.array_check_score())\n"
        "print(pccnpcons.size_itemsize_score())\n"
        "print(pccnpcons.array_size_score())\n"
        "print(pccnpcons.accessor_score())\n"
        "print(pccnpcons.core_provider_score())\n"
        "print(pccnpcons.base_object_score())\n"
        "print(pccnpcons.return_score())\n"
        "print(pccnpcons.flags_mutation_score())\n"
        "print(pccnpcons.copy_into_score())\n"
        "print(pccnpcons.to_scalar_score())\n"
        "print(pccnpcons.copy_score())\n"
        "print(pccnpcons.new_copy_score())\n"
        "print(pccnpcons.copy_object_score())\n"
        "print(pccnpcons.resize_score())\n"
        "print(pccnpcons.new_like_score())\n"
        "print(pccnpcons.view_score())\n"
        "print(pccnpcons.squeeze_score())\n"
        "print(pccnpcons.transpose_score())\n"
        "print(pccnpcons.swap_axes_score())\n"
        "print(pccnpcons.ravel_score())\n"
        "print(pccnpcons.flatten_score())\n"
        "print(pccnpcons.take_from_score())\n"
        "print(pccnpcons.put_to_score())\n"
        "print(pccnpcons.put_mask_score())\n"
        "print(pccnpcons.repeat_score())\n"
        "print(pccnpcons.choose_score())\n"
        "print(pccnpcons.concatenate_score())\n"
        "print(pccnpcons.arange_score())\n"
        "print(pccnpcons.arange_obj_score())\n"
        "print(pccnpcons.inner_product_score())\n"
        "print(pccnpcons.matrix_product_score())\n"
        "print(pccnpcons.matrix_product2_score())\n"
        "print(pccnpcons.correlate_score())\n"
        "print(pccnpcons.correlate2_score())\n"
        "print(pccnpcons.lexsort_score())\n"
        "print(pccnpcons.sort_score())\n"
        "print(pccnpcons.argsort_score())\n"
        "print(pccnpcons.searchsorted_score())\n"
        "print(pccnpcons.nonzero_score())\n"
        "print(pccnpcons.count_nonzero_score())\n"
        "print(pccnpcons.min_scalar_type_score())\n"
        "print(pccnpcons.sorted_stride_perm_score())\n"
        "print(pccnpcons.remove_axes_in_place_score())\n"
        "print(pccnpcons.where_score())\n"
        "print(pccnpcons.compress_score())\n"
        "print(pccnpcons.diagonal_score())\n"
        "print(pccnpcons.trace_score())\n"
        "print(pccnpcons.clip_score())\n"
        "print(pccnpcons.conjugate_score())\n"
        "print(pccnpcons.std_score())\n"
        "print(pccnpcons.round_score())\n"
        "print(pccnpcons.sum_score())\n"
        "print(pccnpcons.cumsum_score())\n"
        "print(pccnpcons.prod_score())\n"
        "print(pccnpcons.cumprod_score())\n"
        "print(pccnpcons.max_score())\n"
        "print(pccnpcons.min_score())\n"
        "print(pccnpcons.ptp_score())\n"
        "print(pccnpcons.mean_score())\n"
        "print(pccnpcons.any_score())\n"
        "print(pccnpcons.all_score())\n"
        "print(pccnpcons.argmax_score())\n"
        "print(pccnpcons.argmin_score())\n"
        "print(pccnpcons.reshape_score())\n"
        "print(pccnpcons.newshape_score())\n"
        "print(pccnpcons.ensure_array_score())\n"
        "print(pccnpcons.descr_check_score())\n"
        "print(pccnpcons.descr_new_from_type_score())\n"
        "print(pccnpcons.descr_new_score())\n"
        "print(pccnpcons.descr_new_byteorder_score())\n"
        "print(pccnpcons.can_cast_safely_score())\n"
        "print(pccnpcons.can_cast_to_score())\n"
        "print(pccnpcons.can_cast_type_array_score())\n"
        "print(pccnpcons.casting_converter_score())\n"
        "print(pccnpcons.zero_one_score())\n"
        "print(pccnpcons.object_type_score())\n"
        "print(pccnpcons.descr_from_object_score())\n"
        "print(pccnpcons.descr_converter_score())\n"
        "print(pccnpcons.descr_align_converter_score())\n"
        "print(pccnpcons.descr_from_scalar_score())\n"
        "print(pccnpcons.descr_from_type_object_score())\n"
        "print(pccnpcons.scalar_score())\n"
        "print(pccnpcons.scalar_as_ctype_score())\n"
        "print(pccnpcons.from_scalar_score())\n"
        "print(pccnpcons.cast_scalar_to_ctype_score())\n"
        "print(pccnpcons.cast_scalar_direct_score())\n"
        "print(pccnpcons.pack_score())\n"
        "print(pccnpcons.from_array_score())\n"
        "print(pccnpcons.cast_to_type_score())\n"
        "print(pccnpcons.fill_with_scalar_score())\n"
        "print(pccnpcons.to_list_score())\n"
        "print(pccnpcons.to_string_score())\n"
        "print(pccnpcons.byteswap_score())\n"
        "print(pccnpcons.from_string_score())\n"
        "print(pccnpcons.from_buffer_score())\n"
        "print(pccnpcons.buffer_converter_score())\n"
        "print(pccnpcons.from_iter_score())\n"
        "print(pccnpcons.converter_score())\n"
        "print(pccnpcons.pyint_converter_score())\n"
        "print(pccnpcons.intp_from_sequence_score())\n"
        "print(pccnpcons.intp_converter_score())\n"
        "print(pccnpcons.optional_intp_converter_score())\n"
        "print(pccnpcons.promote_types_score())\n"
        "print(pccnpcons.result_type_score())\n"
        "print(pccnpcons.priority_score())\n"
        "print(pccnpcons.check_strides_score())\n"
        "print(pccnpcons.broadcast_to_shape_score())\n"
        "print(pccnpcons.broadcast_multi_score())\n"
        "print(pccnpcons.multi_iter_from_objects_score())\n"
        "print(pccnpcons.remove_smallest_score())\n"
        "print(pccnpcons.multi_iter_score())\n"
        "print(pccnpcons.iter_all_but_axis_score())\n"
        "print(pccnpcons.list_pointer_score())\n"
        "print(pccnpcons.overflow_multiply_score())\n"
        "print(pccnpcons.endianness_score())\n"
        "print(pccnpcons.feature_version_score())\n"
        "print(pccnpcons.version_score())\n"
        "print(pccnpcons.check_axis_score())\n"
        "print(pccnpcons.clipmode_converter_score())\n"
        "print(pccnpcons.clipmode_sequence_score())\n"
        "print(pccnpcons.output_converter_score())\n"
        "print(pccnpcons.searchside_converter_score())\n"
        "print(pccnpcons.byteorder_converter_score())\n"
        "print(pccnpcons.sortkind_converter_score())\n"
        "print(pccnpcons.selectkind_converter_score())\n"
        "print(pccnpcons.order_converter_score())\n"
        "print(pccnpcons.bool_converter_score())\n"
        "print(pccnpcons.optional_bool_converter_score())\n"
        "print(pccnpcons.axis_converter_score())\n"
        "print(pccnpcons.element_strides_score())\n"
        "print(pccnpcons.valid_type_score())\n"
        "print(pccnpcons.item_refcount_score())\n"
        "print(pccnpcons.array_refcount_score())\n"
        "print(pccnpcons.allocator_score())\n"
        "print(pccnpcons.datamem_score())\n"
        "print(pccnpcons.datamem_user_score())\n"
        "print(pccnpcons.array_free_score())\n"
        "print(pccnpcons.as_carray_score())\n"
        "print(pccnpcons.fail_writeable_score())\n"
        "print(pccnpcons.writeback_if_copy_score())\n"
        "print(pccnpcons.discard_writeback_if_copy_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "123",
        "1111111111",
        "1111111",
        "101",
        "111111111111111",
        "11111111111111111",
        "11111111111111",
        "1111111111111111111",
        "1111111111111111111",
        "11111",
        "11111",
        "111111111",
        "11111111",
        "111111",
        "111111",
        "111111",
        "1111111111",
        "1111111111",
        "11111",
        "111111",
        "111111",
        "11111111",
        "11111",
        "111111",
        "1111",
        "1111",
        "1111",
        "1111111",
        "111111",
        "11111",
        "1111",
        "1111111",
        "11111",
        "111",
        "1111",
        "11111",
        "1111",
        "1111",
        "1111",
        "11",
        "111",
        "111",
        "1111111",
        "111",
        "1111",
        "1111",
        "1111",
        "111",
        "1111",
        "1111",
        "11111111",
        "111111",
        "111111",
        "111111",
        "11111111",
        "11111111",
        "111111111",
        "111111",
        "111111",
        "11111",
        "111111",
        "111111111",
        "11111",
        "11111111",
        "11111111",
        "1111",
        "11111",
        "1111111",
        "11111111",
        "11111111",
        "11111111",
        "11111111",
        "1111111",
        "11111111111",
        "11111111",
        "111111111",
        "1111111111",
        "111111111",
        "1111111111",
        "111111111",
        "111111111",
        "111111111",
        "1111111111",
        "1111111111",
        "1111111111",
        "11111111",
        "11111111",
        "111111111",
        "111111111111",
        "1111",
        "1111",
        "11111",
        "111111",
        "11111111",
        "111111111",
        "1111",
        "1111111",
        "111111111",
        "111111",
        "111111111",
        "111111",
        "111111",
        "11111",
        "11111",
        "111111",
        "111111",
        "1111",
        "11111",
        "1111",
        "1111",
        "1111",
        "111",
        "111",
        "11",
        "11",
        "11",
        "11",
        "1111",
        "111111",
        "11111",
        "1111",
        "1111",
        "11111111111111",
        "111111",
        "11111",
        "11111",
        "11111",
        "11111",
        "11111",
        "1111111",
        "111111",
        "11111",
        "111111",
        "11111",
        "111111",
        "111111",
        "11111",
        "1111",
        "111",
        "111",
        "1111",
        "1111111",
        "1111111",
        "111111",
        "111",
        "1111",
        "11111111",
        "11111111",
        "111111",
        "11111111",
        "111111",
        "111111",
        "11111",
        "111",
        "111",
        "1111",
        "1111",
        "111",
        "1111",
        "11111",
        "111",
        "111",
        "111",
        "111111111",
        "11111111",
    ]


def test_pcc_native_extension_numpy_capi_provider_debug_print(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n"
        "print('debug-start')\n"
        "print(pccnpcons.debug_print_score())\n"
        "print('debug-end')\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    lines = run.stdout.splitlines()
    assert lines[0] == "debug-start"
    assert "111" in lines
    assert lines[-1] == "debug-end"
    assert " Dump of pcc NumPy ndarray at address" in run.stdout
    assert " ndim   : 2" in run.stdout
    assert " shape  : 2 3" in run.stdout
    assert " dtype  : NPY_INT" in run.stdout
    assert " It's NULL!" in run.stdout
    assert " not a pcc NumPy array" in run.stdout


def test_pcc_native_extension_numpy_capi_provider_einstein_sum(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.einstein_sum_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1111111"]


def test_pcc_native_extension_numpy_capi_provider_partition_argpartition(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.partition_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["11111111"]


def test_pcc_native_extension_numpy_capi_provider_searchsorted_sorter(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.searchsorted_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["111111111"]


def test_pcc_native_extension_numpy_capi_provider_cumsum_out(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.cumsum_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1111111111"]


def test_pcc_native_extension_numpy_capi_provider_nonzero_2d(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.nonzero_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["11111"]


def test_pcc_native_extension_numpy_capi_provider_where_2d(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.where_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1111111"]


def test_pcc_native_extension_numpy_capi_provider_compress_2d(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.compress_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["11111111"]


def test_pcc_native_extension_numpy_capi_provider_diagonal_axes(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.diagonal_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["11111111"]


def test_pcc_native_extension_numpy_capi_provider_trace_rtype_axes(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.trace_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["11111111"]


def test_pcc_native_extension_numpy_capi_provider_std_rtype(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.std_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["11111111111"]


def test_pcc_native_extension_numpy_capi_provider_std_scalar_out(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.std_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["11111111111"]


def test_pcc_native_extension_numpy_capi_provider_sum_rtype(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.sum_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["111111111"]


def test_pcc_native_extension_numpy_capi_provider_sum_scalar_out(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.sum_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["111111111"]


def test_pcc_native_extension_numpy_capi_provider_prod_rtype(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.prod_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["111111111"]


def test_pcc_native_extension_numpy_capi_provider_prod_scalar_out(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.prod_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["111111111"]


def test_pcc_native_extension_numpy_capi_provider_cumsum_rtype(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.cumsum_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1111111111"]


def test_pcc_native_extension_numpy_capi_provider_cumprod_rtype(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.cumprod_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1111111111"]


def test_pcc_native_extension_numpy_capi_provider_cumprod_out(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.cumprod_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1111111111"]


def test_pcc_native_extension_numpy_capi_provider_max_scalar_out(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.max_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["111111111"]


def test_pcc_native_extension_numpy_capi_provider_min_scalar_out(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.min_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["111111111"]


def test_pcc_native_extension_numpy_capi_provider_ptp_scalar_out(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.ptp_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["111111111"]


def test_pcc_native_extension_numpy_capi_provider_mean_rtype(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.mean_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1111111111"]


def test_pcc_native_extension_numpy_capi_provider_mean_scalar_out(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.mean_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1111111111"]


def test_pcc_native_extension_numpy_capi_provider_check_any_scalar_exact(tmp_path):
    site = _compile_numpy_capi_provider_extensions(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import pccnpcons\n" "print(pccnpcons.check_any_scalar_exact_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["11111"]


def test_pcc_native_extension_cache_string_args_and_multiple_methods(tmp_path):
    site = _compile_feature_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import featuredemo\n"
        "import featuredemo as again\n"
        "print(featuredemo.count())\n"
        "print(again.count())\n"
        "print(featuredemo.echo('hello'))\n"
        "print(featuredemo.add(4, 5))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1", "1", "hello", "9"]


def test_pcc_native_extension_method_flags_noargs_and_o(tmp_path):
    site = _compile_methodflag_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import flagdemo\n"
        "print(flagdemo.sum(2, 3))\n"
        "print(flagdemo.noargs())\n"
        "print(flagdemo.one(7))\n"
        "try:\n"
        "    flagdemo.noargs(1)\n"
        "    print('unexpected-noargs')\n"
        "except Exception as exc:\n"
        "    print(str(exc))\n"
        "try:\n"
        "    flagdemo.one()\n"
        "    print('unexpected-one-missing')\n"
        "except Exception as exc:\n"
        "    print(str(exc))\n"
        "try:\n"
        "    flagdemo.one(1, 2)\n"
        "    print('unexpected-one-extra')\n"
        "except Exception as exc:\n"
        "    print(str(exc))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "5",
        "41",
        "107",
        "method takes no arguments",
        "method takes exactly one argument",
        "method takes exactly one argument",
    ]


def test_pcc_native_extension_method_flags_keywords(tmp_path):
    site = _compile_keywordflag_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import kwdemo\n"
        "print(kwdemo.mix(5))\n"
        "print(kwdemo.mix(5, name='abc'))\n"
        "print(kwdemo.mix(value=7, name='zz'))\n"
        "try:\n"
        "    kwdemo.mix(name='abc')\n"
        "    print('unexpected-missing')\n"
        "except Exception as exc:\n"
        "    print(str(exc))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "5",
        "8",
        "9",
        "function missing required argument 'value' (pos 1)",
    ]


def test_pcc_native_extension_optional_truth_and_converter_parse_units(tmp_path):
    site = _compile_keywordflag_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import kwdemo\n"
        "print(kwdemo.options())\n"
        "print(kwdemo.options(coerce=False))\n"
        "print(kwdemo.options(na_object=7))\n"
        "print(kwdemo.options(coerce=False, na_object=7))\n"
        "print(kwdemo.typed_long(9))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["100", "0", "107", "7", "9"]


def test_pcc_native_extension_singleton_return_macros(tmp_path):
    site = _compile_feature_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import featuredemo\n"
        "print(1 if featuredemo.return_none() is None else 0)\n"
        "print(1 if featuredemo.return_true() else 0)\n"
        "print(1 if not featuredemo.return_false() else 0)\n"
        "print(1 if featuredemo.return_notimplemented() is NotImplemented else 0)\n"
        "print(featuredemo.identity_score())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1", "1", "1", "1", "11111"]


def test_pcc_native_extension_method_exception_propagates_and_module_still_works(
    tmp_path,
):
    site = _compile_feature_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import featuredemo\n"
        "try:\n"
        "    featuredemo.fail()\n"
        "    print('unexpected-success')\n"
        "except Exception as exc:\n"
        "    print(str(exc))\n"
        "print(featuredemo.add(6, 7))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["feature method failed", "13"]


def test_pcc_native_extension_imported_callable_exception_is_catchable(tmp_path):
    site = _compile_feature_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "from featuredemo import fail\n"
        "try:\n"
        "    fail()\n"
        "except Exception:\n"
        "    pass\n"
        "print('caught')\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "caught\n"


def test_pcc_native_extension_buffer_protocol_for_bytes_bytearray_memoryview(tmp_path):
    site = _compile_buffer_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import bufdemo\n"
        "b = b'ABC'\n"
        "ba = bytearray(b'\\x01\\x02\\x03')\n"
        "mv = memoryview(b'\\x04\\x05\\x06')\n"
        "print(bufdemo.sum(b))\n"
        "print(bufdemo.sum(ba))\n"
        "print(bufdemo.sum(mv))\n"
        "print(bufdemo.writable(b))\n"
        "print(bufdemo.metadata_score(b))\n"
        "print(bufdemo.metadata_score(ba))\n"
        "print(bufdemo.view_sum(ba))\n"
        "print(bufdemo.writable(ba))\n"
        "print(bufdemo.from_memory_sum())\n"
        "print(bufdemo.from_memory_write_sum())\n"
        "print(bufdemo.memoryview_inspect_score(ba))\n"
        "print(bufdemo.check_score(b, ba, mv, 123))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe, runtime_cc="pcc")
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "198",
        "6",
        "15",
        "0",
        "3111311",
        "3211311",
        "6",
        "1",
        "24",
        "15",
        "711113111",
        "1111",
    ]


def test_pcc_native_extension_memoryviews_keep_distinct_owned_buffers(tmp_path):
    site = _compile_buffer_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import bufdemo\n"
        "print(bufdemo.two_live_views_score(b'ABC', b'xyz'))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe, runtime_cc="pcc")
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout == "127\n"


def test_pcc_native_extension_pyobject_call_class_constructor(tmp_path):
    site = _compile_call_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import calldemo\n"
        "class Box:\n"
        "    x: int\n"
        "obj = calldemo.call0(Box)\n"
        "print(isinstance(obj, Box))\n"
        "print(calldemo.bad_args(Box))\n"
        "def answer():\n"
        "    return 42\n"
        "fn = [answer][0]\n"
        "print(calldemo.call0(fn))\n"
        "print(calldemo.call_object0(fn))\n"
        "class Held:\n"
        "    def __init__(self, item):\n"
        "        self.item = item\n"
        "print(isinstance(calldemo.call_one(Held), Held))\n"
        "try:\n"
        "    calldemo.call_one(Box)\n"
        "except TypeError as exc:\n"
        "    print(exc)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe, runtime_cc="pcc")
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "True", "1", "42", "42", "True", "Box() takes no arguments",
    ]


def test_pcc_native_extension_generic_vectorcall_preserves_one_argument(tmp_path):
    site = _compile_generic_vectorcall_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import genericvcdemo\n"
        "print(genericvcdemo.call_one())\n"
        "print(genericvcdemo.vectorcall_one())\n"
        "print(genericvcdemo.vectorcall_method_one())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe, runtime_cc="pcc")
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1", "1", "1"]


def test_pcc_native_extension_pyobject_call_receives_none_return(tmp_path):
    site = _compile_call_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import calldemo\n"
        "def implicit_none():\n"
        "    value = 1\n"
        "def bare_none():\n"
        "    return\n"
        "implicit_fn = [implicit_none][0]\n"
        "bare_fn = [bare_none][0]\n"
        "print(calldemo.call_is_none(implicit_fn))\n"
        "print(calldemo.call_is_none(bare_fn))\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["1", "1"]


def test_pcc_native_extension_tuple_dict_attr_helpers(tmp_path):
    site = _compile_object_api_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import objectapi\n"
        "class Box:\n"
        "    answer: int\n"
        "box = Box()\n"
        "print(objectapi.tuple_sum())\n"
        "print(objectapi.pack_sum())\n"
        "print(objectapi.dict_answer())\n"
        "print(objectapi.list_sum())\n"
        "print(objectapi.bytes_sum())\n"
        "print(objectapi.bytes_size_sum())\n"
        "print(objectapi.unicode_prefix())\n"
        "print(objectapi.unicode_utf8_size_score())\n"
        "print(objectapi.unicode_decode_length_score())\n"
        "print(objectapi.unicode_encode_concat_score())\n"
        "print(objectapi.unicode_macro_score())\n"
        "print(objectapi.unicode_kind_score())\n"
        "print(objectapi.float_bool_score())\n"
        "print(objectapi.scalar_complex_score())\n"
        "print(objectapi.set_attr(box))\n"
        "print(objectapi.has_attr(box, 'answer'))\n"
        "print(objectapi.has_attr(box, 'missing'))\n"
        "print(objectapi.format_error())\n"
        "print(objectapi.warning_score())\n"
        "print(objectapi.gil_state_score())\n"
        "print(objectapi.error_helper_score())\n"
        "print(objectapi.exception_global_score())\n"
        "print(objectapi.module_dict_magic())\n"
        "print(objectapi.bump_module_global())\n"
        "print(objectapi.SEEN)\n"
        "print(objectapi.bump_module_global())\n"
        "print(objectapi.SEEN)\n"
        "print(objectapi.delete_module_global())\n"
        "print(objectapi.has_attr(objectapi, 'SEEN'))\n"
        "print(objectapi.str_repr_compare())\n"
        "print(objectapi.print_score())\n"
        "print(objectapi.unsigned_sum())\n"
        "print(objectapi.import_self_magic())\n"
        "print(objectapi.sequence_score())\n"
        "print(objectapi.iter_contains_score())\n"
        "print(objectapi.collection_views_score())\n"
        "print(objectapi.set_score())\n"
        "print(objectapi.frozenset_score(frozenset([2, 1])))\n"
        "print(objectapi.attr_hash_score())\n"
        "print(objectapi.build_mem_kw_score())\n"
        "print(objectapi.refcnt_macro_score())\n"
        "print(objectapi.memory_os_score())\n"
        "print(objectapi.pythoncapi_compat_score())\n"
        "print(objectapi.mapping_long_exc_score())\n"
        "print(objectapi.call_type_format_score())\n"
        "print(objectapi.call_helper_score())\n"
        "print(objectapi.number_protocol_score())\n"
        "print(objectapi.number_bitwise_score())\n"
        "print(objectapi.has_attr(objectapi, 'CustomError'))\n"
        "print(objectapi.ADDED_REF)\n"
        "print(objectapi.MAGIC)\n"
        "print(objectapi.LABEL)\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe, runtime_cc="pcc")
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == [
        "42",
        "14",
        "42",
        "12",
        "198",
        "3210",
        "abc",
        "107",
        "1111",
        "511111111",
        "1111111111",
        "11111111111111",
        "17",
        "111111111",
        "64",
        "1",
        "0",
        "1",
        "11111",
        "111",
        "111111111",
        "8191",
        "13",
        "1",
        "1",
        "2",
        "2",
        "1",
        "0",
        "111111",
        "111",
        "11",
        "12",
        "71126",
        "1531111111",
        "1111112033",
        "1111111111",
        "111111111",
        "6611123",
        "1468",
        "11",
        "11111111",
        "111111111",
        "841243",
        "172562",
        "711082",
        "1046015888",
        "8191",
        "1",
        "77",
        "12",
        "ok",
    ]


def test_pcc_native_extension_errno_messages_use_saved_thread_errno(tmp_path):
    site = _compile_errno_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import errnoapi\n"
        "print(errnoapi.message())\n"
        "print(errnoapi.filename_message())\n"
        "print(errnoapi.unknown_message())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe, runtime_cc="pcc")
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode == 0, run.stderr
    lines = run.stdout.splitlines()
    assert lines[:2] == [
        "No such file or directory",
        "No such file or directory: missing.dat",
    ]
    assert len(lines) == 3
    assert "9999" in lines[2]


def test_pcc_native_extension_missing_pyinit_symbol_fails_at_runtime(tmp_path):
    site = _compile_missing_init_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import badinit\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode != 0
    assert "dlsym failed" in run.stderr
    assert "PyInit_badinit" in run.stderr


def test_pcc_native_extension_init_returning_null_fails_at_runtime(tmp_path):
    site = _compile_null_init_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import nullinit\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode != 0
    assert "init failed intentionally" in run.stderr


def test_pcc_native_extension_failed_import_is_not_cached(tmp_path):
    site = _compile_retry_init_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "try:\n"
        "    import retryinit\n"
        "    print('unexpected-success')\n"
        "except Exception as exc:\n"
        "    print(str(exc))\n"
        "import retryinit\n"
        "print(retryinit.count())\n",
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe, {"PCC_RETRYINIT_FAIL_ONCE": "1"})
    assert run.returncode == 0, run.stderr
    assert run.stdout.splitlines() == ["retry init failed once", "1"]


def test_pcc_native_extension_init_returning_null_without_error_reports_import_failure(
    tmp_path,
):
    site = _compile_silent_null_init_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text("import silentnullinit\n", encoding="utf-8")
    exe = tmp_path / "main_bin"
    proc = _compile_main(site, main, exe)
    assert proc.returncode == 0, proc.stderr
    run = _run_main(site, exe)
    assert run.returncode != 0
    assert "native extension init failed" in run.stderr
    assert "silentnullinit" in run.stderr


def _compile_phasedemo_extension(tmp_path: Path) -> Path:
    # numpy-shaped multi-phase (PEP 489) extension covering the C-API shim
    # semantics the C->pcc-Python migration dropped (2026-08-08, see
    # docs/investigations/pcc1-pip-numpy-runtime-import-capi-regressions.md):
    # m_slots@64 (not m_doc@40), Py_mod_exec == 2, PyDict_SetItemString into
    # the live module dict, Py_BuildValue "{..}" pairs, sys.flags.optimize,
    # PyObject_CallFunction full formats, METH_FASTCALL|METH_KEYWORDS nargs,
    # PyArg_ParseTupleAndKeywords, PyMemberDef T_CHAR/T_PYSSIZET codes,
    # tp_richcompare both-operand protocol, and nb_* right-operand dispatch.
    return _compile_extension(
        tmp_path,
        "phasedemo",
        "#define PY_SSIZE_T_CLEAN\n"
        "#include <Python.h>\n"
        "#include <structmember.h>\n"
        "\n"
        "typedef struct { PyObject_HEAD Py_ssize_t psize; char letter; } PhObject;\n"
        "\n"
        "static PyObject *disp_richcompare(PyObject *l, PyObject *r, int op) {\n"
        "    (void)l;\n"
        "    (void)r;\n"
        "    if (op == Py_EQ) return PyBool_FromLong(1);\n"
        "    Py_RETURN_NOTIMPLEMENTED;\n"
        "}\n"
        "\n"
        "static PyMemberDef DispMembers[] = {\n"
        '    {"psize", T_PYSSIZET, __builtin_offsetof(PhObject, psize), READONLY, NULL},\n'
        '    {"letter", T_CHAR, __builtin_offsetof(PhObject, letter), READONLY, NULL},\n'
        "    {NULL, 0, 0, 0, NULL},\n"
        "};\n"
        "\n"
        "static PyTypeObject DispType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "phasedemo.Disp",\n'
        "    .tp_basicsize = sizeof(PhObject),\n"
        "    .tp_flags = Py_TPFLAGS_DEFAULT,\n"
        "    .tp_members = DispMembers,\n"
        "    .tp_richcompare = disp_richcompare,\n"
        "    .tp_new = PyType_GenericNew,\n"
        "};\n"
        "\n"
        "static PyTypeObject NoCmpType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "phasedemo.NoCmp",\n'
        "    .tp_basicsize = sizeof(PhObject),\n"
        "    .tp_flags = Py_TPFLAGS_DEFAULT,\n"
        "    .tp_new = PyType_GenericNew,\n"
        "};\n"
        "\n"
        "static PyObject *ph_mul(PyObject *a, PyObject *b) {\n"
        "    long v = PyLong_AsLong(a);\n"
        "    if (PyErr_Occurred()) {\n"
        "        PyErr_Clear();\n"
        "        v = PyLong_AsLong(b);\n"
        "    }\n"
        "    if (PyErr_Occurred()) {\n"
        "        PyErr_Clear();\n"
        "        Py_RETURN_NOTIMPLEMENTED;\n"
        "    }\n"
        "    return PyLong_FromLong(v * 7);\n"
        "}\n"
        "\n"
        "static PyNumberMethods NumAsNumber = {\n"
        "    .nb_multiply = ph_mul,\n"
        "};\n"
        "\n"
        "static PyTypeObject NumType = {\n"
        "    PyVarObject_HEAD_INIT(NULL, 0)\n"
        '    .tp_name = "phasedemo.Num",\n'
        "    .tp_basicsize = sizeof(PhObject),\n"
        "    .tp_flags = Py_TPFLAGS_DEFAULT,\n"
        "    .tp_as_number = &NumAsNumber,\n"
        "    .tp_new = PyType_GenericNew,\n"
        "};\n"
        "\n"
        "static PyObject *ph_callback(PyObject *self, PyObject *fn) {\n"
        "    (void)self;\n"
        '    return PyObject_CallFunction(fn, "Os", Py_None, "alias");\n'
        "}\n"
        "\n"
        "static PyObject *ph_fastkw(PyObject *self, PyObject *const *args,\n"
        "                           Py_ssize_t nargs, PyObject *kwnames) {\n"
        "    (void)self;\n"
        "    (void)args;\n"
        "    Py_ssize_t kwn = kwnames == NULL ? 0 : PyTuple_Size(kwnames);\n"
        '    return Py_BuildValue("nn", nargs, kwn);\n'
        "}\n"
        "\n"
        "static PyObject *ph_kwparse(PyObject *self, PyObject *args, PyObject *kwargs) {\n"
        "    (void)self;\n"
        "    long a = 0;\n"
        "    long b = 0;\n"
        '    static char *kwlist[] = {"a", "b", NULL};\n'
        '    if (!PyArg_ParseTupleAndKeywords(args, kwargs, "l|l:kwparse", kwlist, &a, &b)) {\n'
        "        return NULL;\n"
        "    }\n"
        "    return PyLong_FromLong(a + b);\n"
        "}\n"
        "\n"
        "static PyMethodDef PhaseMethods[] = {\n"
        '    {"callback", ph_callback, METH_O, "call fn via CallFunction Os"},\n'
        '    {"fastkw", (PyCFunction)ph_fastkw, METH_FASTCALL | METH_KEYWORDS, "report nargs/kw"},\n'
        '    {"kwparse", (PyCFunction)ph_kwparse, METH_VARARGS | METH_KEYWORDS, "a+b"},\n'
        "    {NULL, NULL, 0, NULL},\n"
        "};\n"
        "\n"
        "static int phase_exec(PyObject *m) {\n"
        "    PyObject *d = PyModule_GetDict(m);\n"
        "    if (d == NULL) return -1;\n"
        "    if (PyType_Ready(&DispType) < 0) return -1;\n"
        "    if (PyType_Ready(&NoCmpType) < 0) return -1;\n"
        "    if (PyType_Ready(&NumType) < 0) return -1;\n"
        "    Py_INCREF((PyObject *)&DispType);\n"
        '    if (PyDict_SetItemString(d, "Disp", (PyObject *)&DispType) < 0) return -1;\n'
        "    Py_INCREF((PyObject *)&NoCmpType);\n"
        '    if (PyDict_SetItemString(d, "NoCmp", (PyObject *)&NoCmpType) < 0) return -1;\n'
        "    Py_INCREF((PyObject *)&NumType);\n"
        '    if (PyDict_SetItemString(d, "Num", (PyObject *)&NumType) < 0) return -1;\n'
        '    PyObject *bv = Py_BuildValue("{ss}", "k", "v");\n'
        "    if (bv == NULL) return -1;\n"
        '    if (PyDict_SetItemString(d, "bv", bv) < 0) { Py_DECREF(bv); return -1; }\n'
        "    Py_DECREF(bv);\n"
        '    PyObject *flags = PySys_GetObject("flags");\n'
        "    if (flags == NULL) return -1;\n"
        '    PyObject *opt = PyObject_GetAttrString(flags, "optimize");\n'
        "    if (opt == NULL) return -1;\n"
        '    if (PyDict_SetItemString(d, "optimize", opt) < 0) { Py_DECREF(opt); return -1; }\n'
        "    Py_DECREF(opt);\n"
        "    return 0;\n"
        "}\n"
        "\n"
        "static PyModuleDef_Slot phase_slots[] = {\n"
        "    {Py_mod_exec, phase_exec},\n"
        "    {0, NULL},\n"
        "};\n"
        "\n"
        "static struct PyModuleDef phasemodule = {\n"
        "    PyModuleDef_HEAD_INIT,\n"
        '    .m_name = "phasedemo",\n'
        '    .m_doc = "m_doc canary: reading m_doc as m_slots must not happen",\n'
        "    .m_size = 0,\n"
        "    .m_methods = PhaseMethods,\n"
        "    .m_slots = phase_slots,\n"
        "};\n"
        "\n"
        "PyMODINIT_FUNC PyInit_phasedemo(void) {\n"
        "    return PyModuleDef_Init(&phasemodule);\n"
        "}\n",
    )


def test_pcc_native_multiphase_capi_surface_default_runtime(tmp_path):
    """Multi-phase (PEP 489) numpy-shaped C-API surface under the DEFAULT
    runtime (pcc-Python ports linked; no PCC_RUNTIME_CC=cc): every assertion
    here corresponds to a hole the 93cfbca5-era C->pcc-Python migration
    dropped and numpy 2.4.6 import tripped over."""
    site = _compile_phasedemo_extension(tmp_path)
    main = tmp_path / "main.py"
    main.write_text(
        "import phasedemo\n"
        'print("disp", phasedemo.Disp is not None)\n'
        'print("bv", phasedemo.bv["k"])\n'
        'print("opt", phasedemo.optimize)\n'
        "def f(a, b):\n"
        "    return (a is None, b)\n"
        'print("cb", phasedemo.callback(f))\n'
        'print("fk", phasedemo.fastkw(1, 2, c=3))\n'
        'print("kw", phasedemo.kwparse(5, b=7))\n'
        "d = phasedemo.Disp()\n"
        'print("mem", d.psize, len(d.letter))\n'
        'print("eq", d == 42, 42 == d)\n'
        "n = phasedemo.NoCmp()\n"
        'print("ncmp", n == 42, n == n)\n'
        "x = phasedemo.Num()\n"
        'print("mul", 6 * x, x * 6)\n',
        encoding="utf-8",
    )
    exe = tmp_path / "main_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env.pop("PCC_RUNTIME_CC", None)
    env["PCC_PACKAGE_SITE"] = str(site)
    env["PCC_SELF_LINK"] = _SELF_LINK
    proc = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(main),
            "-o",
            str(exe),
        ],
        text=True,
        capture_output=True,
        timeout=300,
        env=env,
    )
    assert proc.returncode == 0, proc.stderr
    run_env = env.copy()
    run_env["PCC_HOST_PYTHON"] = "/usr/bin/false"
    run = subprocess.run(
        [str(exe)],
        text=True,
        capture_output=True,
        timeout=30,
        env=run_env,
    )
    assert run.returncode == 0, run.stderr
    lines = run.stdout.splitlines()
    assert "disp True" in lines, run.stdout
    assert "bv v" in lines, run.stdout
    assert "opt 0" in lines, run.stdout
    assert "cb (True, 'alias')" in lines, run.stdout
    assert "fk (2, 1)" in lines, run.stdout
    assert "kw 12" in lines, run.stdout
    assert "mem 0 1" in lines, run.stdout
    assert "eq True True" in lines, run.stdout
    assert "ncmp False True" in lines, run.stdout
    assert "mul 42 42" in lines, run.stdout
