"""The native loader must keep constructor-published type storage live."""
from pathlib import Path
import os
import subprocess
import pytest
from test_pcc_native_extension_loader import _compile_main

pytestmark=pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
ROOT=Path(__file__).resolve().parents[2]


def test_failed_import_retains_image_once(tmp_path):
    site=tmp_path/"site"
    site.mkdir()
    c=tmp_path/"regular_type.c"
    c.write_text(r'''
#include <Python.h>
#include <unistd.h>
static PyTypeObject TestType = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "badinit.RegularType",
    .tp_basicsize = sizeof(PyObject),
    .tp_flags = Py_TPFLAGS_DEFAULT,
    .tp_new = PyType_GenericNew,
};
__attribute__((constructor)) static void initialize(void) {
    int ok = PyType_Ready(&TestType);
    if (ok == 0) {
        const char msg[]="constructor type ready\n";
        write(2,msg,sizeof(msg)-1);
    }
}
__attribute__((destructor)) static void marker_close(void) {
    const char msg[]="image destructor ran\n";
    write(2,msg,sizeof(msg)-1);
}
''')
    build=subprocess.run([os.environ.get("CC","cc"),"-shared","-fPIC","-nostdlib",
         "-Wl,--hash-style=sysv","-I",str(ROOT/"pcc/include/python"),"-I",
         str(ROOT/"pcc/runtime/include"),str(c),"-o",str(site/"badinit.so")],
         capture_output=True,text=True,timeout=30)
    assert build.returncode==0,build.stderr
    main=tmp_path/"main.py"
    main.write_text('''__pcc_runtime_port__ = True
from pcc.unsafe import global_addr, atomic_load_i32
def type_count() -> int:
    return atomic_load_i32(global_addr("pcc_capi_cext_type_count"), 0, "acquire")
print("before", type_count())
for attempt in range(2):
    try:
        import badinit
    except Exception:
        print("import rejected")
    print("after", type_count())
print("done")
''')
    exe=tmp_path/"run"
    compile_result=_compile_main(site,main,exe)
    assert compile_result.returncode==0,compile_result.stderr
    env=dict(os.environ,PCC_PACKAGE_SITE=str(site))
    result=subprocess.run([str(exe)],env=env,stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT,text=True,timeout=30)
    assert result.returncode==0,result.stdout
    assert result.stdout.splitlines()==[
        "before 0","constructor type ready","import rejected","after 1",
        "import rejected","after 1","done","image destructor ran",
    ]
