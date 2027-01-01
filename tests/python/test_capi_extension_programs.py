"""C extensions and the Python programs that exercise them, against CPython.

``capi_<case>_program.py`` is the program and ``capi_<case>.txt`` CPython's
output.
"""
import os
from pathlib import Path

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


HERE = Path(__file__).parent
# case: (extension source, module name, C API functions the extension must import)
CASES = {
    # Inherited slots, special methods, descriptors and Python subclasses.
    "type_slots": ("capi_types_probe.c", "typeprobe", {"_PyType_Ready"}),
    "type_members": ("capi_types_probe.c", "typeprobe", {"_PyType_Ready"}),
    # A C function type made from a spec, its struct offsets given as members.
    "spec_types": ("capi_spec_types_probe.c", "specprobe", {"_PyType_FromSpec", "_PyType_GetSlot", "_PyMethod_New"}),
    # Slots of the type objects of Python classes and of the builtin types.
    "class_slots": ("capi_class_slots_probe.c", "iterprobe", {"_PyCallable_Check"}),
    # Classes and builtin types handed to C code and back.
    "class_values": ("capi_class_values_probe.c", "capi_class_values", {"_PyObject_IsInstance"}),
    # memoryview() of the memory that C objects export, with every kind of layout.
    "exported_views": ("capi_exported_views_probe.c", "viewprobe", {"_PyMemoryView_FromObject", "_PyObject_GetBuffer"}),
    # Every format unit of PyArg_Parse* with accepted and refused values.
    "argument_units": ("capi_argument_units_probe.c", "argparse_probe", {"_PyArg_ParseTuple"}),
    # __doc__, __text_signature__ and inspect.signature of C callables.
    "signatures": ("capi_signatures_probe.c", "sigprobe", {"_PyModule_AddType"}),
    # copy, pickle and the sequence operations C code asks of builtin objects.
    "copied_objects": ("capi_copied_objects_probe.c", "copyprobe", {"_PySequence_Repeat", "_PySequence_Concat"}),
    # Scalar types: float and complex subtypes, __index__, comparisons that give no bool.
    "scalar_types": ("capi_scalar_types_probe.c", "scalarprobe", {"_PyObject_RichCompare", "_PyModule_AddType"}),
    # The abstract object calls and the number slots that Cython's C uses.
    "object_helpers": ("capi_object_helpers_probe.c", "objprobe",
                       {"_PySequence_GetSlice", "_PyErr_PrintEx", "_PyUnicode_DecodeUTF32",
                        "_PyOS_double_to_string"}),
    # __class_getitem__ of C types, with and without a C metatype, and Py_GenericAlias.
    "generic_types": ("capi_generic_types_probe.c", "genericprobe", {"_Py_GenericAlias", "_PyObject_GetItem"}),
}


def sources(case):
    extension = CASES[case][0]
    return [(HERE / name).read_text() for name in (extension, f"capi_{case}_program.py", f"capi_{case}.txt")]


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
@pytest.mark.parametrize("case", CASES)
def test_cpython_reference(case, tmp_path):
    run_reference(tmp_path, CASES[case][1], *sources(case))


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
@pytest.mark.parametrize("case", CASES)
def test_owned_extension(case, tmp_path, pcc_runtime_archive, monkeypatch):
    _extension, name, symbols = CASES[case]
    run_native(tmp_path, name, *sources(case), symbols, pcc_runtime_archive, monkeypatch)


# The name `import a.b` binds is the package's, also when `b` is an extension.
IN_PACKAGE = """import probepkg.genericprobe
print(probepkg.level, probepkg.__name__, probepkg.genericprobe.Typed.__name__)
def local():
    import probepkg.genericprobe
    return probepkg.level
import probepkg.genericprobe as leaf
print(local(), leaf is probepkg.genericprobe, leaf.__name__)
"""
IN_PACKAGE_OUTPUT = "package probepkg Typed\npackage True probepkg.genericprobe\n"


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference_of_an_extension_in_a_package(tmp_path):
    run_reference(tmp_path, "genericprobe", sources("generic_types")[0], IN_PACKAGE, IN_PACKAGE_OUTPUT,
                  package="probepkg")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension_in_a_package(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "genericprobe", sources("generic_types")[0], IN_PACKAGE, IN_PACKAGE_OUTPUT,
               CASES["generic_types"][2], pcc_runtime_archive, monkeypatch, package="probepkg")
