"""The C API instance-method descriptor participates in cycle traversal/clear."""
import os
import pytest
from tests.python.capi_extension_probe import NO_EXTENSION_LOADER,run_native,run_reference
from tests.python.test_capi_instance_method import EXTENSION as BASE_EXTENSION

EXTENSION=BASE_EXTENSION.replace("return PyInstanceMethod_New(fn);",
    "PyObject *w = PyInstanceMethod_New(fn);\n"
    "    if (w && Py_TYPE(w) != &PyInstanceMethod_Type) {\n"
    "        Py_DECREF(w);\n"
    "        return PyErr_Format(PyExc_ValueError, \"wrong instance method type\");\n"
    "    }\n"
    "    return w;")

PROGRAM="""import gc, weakref, methodapi as api
class Owner:
    pass

def make_cycle():
    owner = Owner()
    def f(receiver):
        return owner
    owner.wrapper = api.wrap(f)
    ref = weakref.ref(owner)
    gc.collect()
    assert ref() is owner
    assert owner.wrapper(owner) is owner
    return ref

for i in range(5):
    ref = make_cycle()
    gc.collect()
    assert ref() is None
print("instance method cycles retired")
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name=="posix" else "requires a POSIX reference compiler")
def test_cycle_reference(tmp_path):
    run_reference(tmp_path,"methodapi",EXTENSION,PROGRAM,"instance method cycles retired\n")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
def test_cycle_owned(tmp_path,pcc_runtime_archive,monkeypatch):
    run_native(tmp_path,"methodapi",EXTENSION,PROGRAM,"instance method cycles retired\n",
               {"_PyInstanceMethod_New"},pcc_runtime_archive,monkeypatch)
