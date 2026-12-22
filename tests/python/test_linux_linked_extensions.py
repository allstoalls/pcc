"""Run unmodified upstream extension sources in a no-libpython executable."""

import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest

from pcc.package.build_exec import _materialize_pcc_capi_include
from scripts.verify_nolibpython import check_native_linkage


ROOT = Path(__file__).resolve().parents[2]
NUMPY = ROOT / "projects" / "numpy-2.4.4"

REGISTER = r"""
#include <Python.h>
extern int pcc_register_linked_extension(const char *, PyObject *(*)(void));
extern PyObject *PyInit_tachyon(void);
extern PyObject *PyInit__dummy(void);
int register_linked_tests(void) {
    char name[] = "tachyon";
    if (pcc_register_linked_extension("", PyInit_tachyon) != -1) return 1;
    if (pcc_register_linked_extension("tachyon", 0) != -1) return 2;
    if (pcc_register_linked_extension(name, PyInit_tachyon) != 0) return 3;
    name[0] = 'z';
    if (pcc_register_linked_extension("tachyon", PyInit_tachyon) != 0) return 4;
    if (pcc_register_linked_extension("tachyon", PyInit__dummy) != -1) return 5;
    return pcc_register_linked_extension("_dummy", PyInit__dummy);
}
"""

DRIVER = r"""
from pcc.extern import extern, c_int
reg = extern("register_linked_tests", (), c_int)
def require(ok: bool, message: str):
    if not ok:
        raise RuntimeError(message)
def load_linked(name: str):
    return __import__(name)
def main():
    require(reg() == 0, "registration failed")
    tachyon = load_linked("tachyon")
    require(tachyon is load_linked("tachyon"), "tachyon identity changed")
    require(tachyon.phaserize("shoot") == 1, "expected phaserize(shoot) = 1")
    require(tachyon.phaserize("hold") == 0, "expected phaserize(hold) = 0")
    require(not hasattr(tachyon, "__file__"), "unexpected file-based origin")
    dummy = load_linked("_dummy")
    require(dummy is load_linked("_dummy"), "dummy identity changed")
    print("tachyon", tachyon.phaserize("shoot"), tachyon.phaserize("hold"))
    print("numpy", dummy.__name__)
    try:
        load_linked("ztachyon")
    except ModuleNotFoundError:
        print("unregistered name rejected")
    else:
        raise AssertionError("name was not copied")
main()
"""


@pytest.mark.integration
def test_linux_linked_pyinit_uses_regular_by_name_import(tmp_path, pcc_runtime_archive):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        pytest.skip("checks the owned static Linux x86-64 executable")
    capi = _materialize_pcc_capi_include(tmp_path, execute=True)
    registration = tmp_path / "register.c"
    registration.write_text(REGISTER)
    script = tmp_path / "driver.py"
    script.write_text(DRIVER)
    env = dict(os.environ, PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
               CC="/nonexistent", CXX="/nonexistent", PCC_SELF_LINK="pcc",
               PCC_C_WARN_IMPLICIT_DECLARATIONS="1")
    command = [sys.executable, "-m", "pcc", "--backend=self", "--no-cache"]

    def compile_checked(args):
        result = subprocess.run(command + args, cwd=ROOT, env=env,
                                text=True, capture_output=True, timeout=180)
        assert result.returncode == 0, result.stderr
        assert "implicit declaration" not in result.stderr

    sources = {
        "tachyon": NUMPY / "vendored-meson/meson/test cases/python/2 extmodule/ext/tachyon_module.c",
        "dummy": NUMPY / "numpy/_core/src/dummymodule.c",
        "registration": registration,
    }
    objects = []
    for name, source in sources.items():
        obj = tmp_path / (name + ".o")
        compile_checked(["--emit-obj", str(obj), f"--cpp-arg=-I{capi}",
                         f"--cpp-arg=-I{ROOT / 'pcc/runtime/include'}", str(source)])
        objects.append(obj)

    launcher = tmp_path / "launcher"
    compile_checked([*(f"--link-arg={obj}" for obj in objects), str(script), "-o", str(launcher)])
    assert check_native_linkage(launcher) == []

    run_env = dict(env, PATH="/nonexistent", PCC_HOST_PYTHON="/nonexistent",
                   PCC_HOST_PCC="/nonexistent")
    for name in ("PCC_PACKAGE_SITE", "PYTHONPATH", "PYTHONHOME", "LD_LIBRARY_PATH", "LD_PRELOAD"):
        run_env.pop(name, None)
    ran = subprocess.run([str(launcher)], cwd=tmp_path, env=run_env,
                         text=True, capture_output=True, timeout=30)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout == "tachyon 1 0\nnumpy dummy\nunregistered name rejected\n"
