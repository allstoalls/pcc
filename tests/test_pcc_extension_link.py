"""PCC package ABI and the public object-to-extension link.

https://docs.python.org/3/c-api/extension-modules.html#initialization-function
"""
import os
import subprocess
import sys

import pytest

from pcc.package.schema import darwin_extension_name, pcc_native_extension_suffix
from scripts.bootstrap_parity import native_environment
from scripts.verify_nolibpython import check_native_linkage, linked_libraries
from tests.integration.pcc_native_e2e import REPO, compile_run_assert_no_libpython, pcc1_binary


@pytest.mark.parametrize("tag", ["macosx_arm64", "macosx_11_0_arm64"])
def test_darwin_extension_uses_the_module_leaf(tag):
    suffix = pcc_native_extension_suffix(tag)
    assert darwin_extension_name("/path.with.dots/_probe" + suffix) == "_probe"
    assert darwin_extension_name("libhelper.dylib") == ""
    assert darwin_extension_name("libhelper.so") == ""


@pytest.mark.parametrize("filename", [
    "demo.cpython-314-darwin.so", "demo.abi3.so", "demo.pcc3-bad-macosx_arm64.so",
    "demo.pcc3-pcc_native-linux_aarch64.so", "demo.pcc3-pcc_native-macosx_11_0_x86_64.so",
    "demo.pcc3-pcc_native-macosx_11_x_arm64.so", "demo.pcc3-pcc_native-macosx_arm64.xyz",
    "bad.name.pcc3-pcc_native-macosx_arm64.so", "0.pcc3-pcc_native-macosx_arm64.so",
])
def test_invalid_extension_filename_is_not_an_ordinary_library(filename):
    with pytest.raises(ValueError):
        darwin_extension_name(filename)


SOURCE = r"""
#include <Python.h>
extern int answer(void);
static PyObject *get(PyObject *self, PyObject *args) {
    return PyLong_FromLong(answer());
}
static PyMethodDef methods[] = {
    {"get", get, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "probe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_probe(void) { return PyModule_Create(&module); }
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
@pytest.mark.parametrize("compiler", ["pcc0", "pcc1"])
def test_compiler_links_and_loads_its_own_extension(tmp_path, pcc_runtime_archive, compiler):
    from pcc.package.metadata import current_platform_tag

    env = native_environment(dict(os.environ, PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive)), tmp_path)
    command = [sys.executable, "-m", "pcc"]
    if compiler == "pcc1":
        compiler = pcc1_binary().resolve(strict=True)
        check_native_linkage(compiler)
        env.pop("PYTHONPATH", None)
        command = [str(compiler)]

    def run(*args, rejected=""):
        result = subprocess.run([*command, *args], cwd=REPO, env=env, capture_output=True,
                                text=True, timeout=120)
        if rejected:
            assert result.returncode != 0 and rejected in result.stderr, result
        else:
            assert result.returncode == 0, result.stderr

    first, second = tmp_path / "module.o", tmp_path / "helper.o"
    for obj, text in ((first, SOURCE), (second, "int answer(void) { return 42; }")):
        source = obj.with_suffix(".c")
        source.write_text(text)
        run("--no-cache", "--emit-obj", str(obj),
            f"--cpp-arg=-I{REPO / 'utils/fake_libc_include'}",
            f"--cpp-arg=-I{REPO / 'pcc/runtime/include'}", str(source))
    site = tmp_path / "site"
    site.mkdir()
    suffix = pcc_native_extension_suffix(current_platform_tag())
    image = site / ("probe" + suffix)
    other = site / ("wrong" + suffix)
    args = ["--link-arg", str(second), str(first)]
    run("--emit-shared", str(other), *args, rejected="PyInit_wrong")
    assert not other.exists()
    run("--emit-shared", str(image), str(first), rejected="_answer")
    assert not image.exists()
    run("--emit-shared", str(image), *args)
    assert linked_libraries(image.read_bytes()) == ["/usr/lib/libSystem.B.dylib"]
    compile_run_assert_no_libpython(
        compiler, tmp_path, driver_src="import probe\ndef value():\n    return probe.get()\nprint(value())\n",
        compile_site=str(site), expected_stdout="42", expected_extensions=(image.resolve(),),
    )
