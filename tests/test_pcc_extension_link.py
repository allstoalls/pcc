"""PCC package ABI and the public object-to-extension link.

https://docs.python.org/3/c-api/extension-modules.html#initialization-function
"""
import os
import shutil
import subprocess
import sys

import pytest

from pcc.package.metadata import current_platform_tag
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
#include <errno.h>
#include <langinfo.h>
#include <locale.h>
#include <setjmp.h>
#include <stdio.h>
#include <time.h>
#include <wchar.h>
extern int answer(void);
static void resume(jmp_buf env, int value) {
    _longjmp(env, value);
}
static int jump(int value) {
    jmp_buf env;
    volatile int visits = 0;
    switch (_setjmp(env)) {
    case 0:
        visits++;
        resume(env, value);
        return 0;
    case 1: return visits == 1 && value == 0;
    case 37: return visits == 1 && value == 37;
    case -7: return visits == 1 && value == -7;
    default: return 0;
    }
}
static int compare_int(const void *left, const void *right) {
    return *(const int *)left - *(const int *)right;
}
static PyObject *get(PyObject *self, PyObject *args) {
    if (!jump(0) || !jump(37) || !jump(-7))
        return PyLong_FromLong(-2);
    errno = 0;
    if (fopen("", "r") != NULL || errno != ENOENT)
        return PyLong_FromLong(-3);
    wchar_t source[4], key[4];
    if (!setlocale(LC_ALL, "C") || strcmp(localeconv()->decimal_point, ".") ||
        strcmp(nl_langinfo(CODESET), "US-ASCII") || strcmp(nl_langinfo(DAY_1), "Sunday") ||
        mbstowcs(NULL, "abc", 0) != 3 || mbstowcs(source, "abc", 4) != 3 ||
        wcsxfrm(NULL, source, 0) != 3 || wcsxfrm(key, source, 4) != 3 ||
        key[2] != 'c' || key[3] || wcscoll(source, key) || wcscoll(source, key + 1) >= 0)
        return PyLong_FromLong(-4);
    char text[64];
    time_t seconds = 0;
    struct tm date;
    int items[] = {3, 1, 2};
    qsort(items, 3, sizeof(int), compare_int);
    char *end;
    float value = strtof("1.125!", &end);
    if (items[0] != 1 || items[1] != 2 || items[2] != 3 ||
        value != 1.125f || *end != '!' || localtime_r(&seconds, &date) != &date ||
        strftime(text, sizeof(text), "%Y-%m-%d", &date) != 10 ||
        (strcmp(text, "1969-12-31") && strcmp(text, "1970-01-01")))
        return PyLong_FromLong(-1);
    return PyLong_FromLong(answer());
}
static PyMethodDef methods[] = {
    {"get", get, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "probe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_probe(void) { return PyModule_Create(&module); }
"""


def _extension_driver(tmp_path, pcc_runtime_archive, compiler, monkeypatch):
    # The object linker and compile_run_assert_no_libpython must use the same runtime.
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    env = native_environment(os.environ, tmp_path)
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
            assert result.returncode == 0, (args, result.stderr)

    return compiler, run


def _compile_object(run, source, obj, *include_dirs):
    includes = (REPO / "utils/fake_libc_include", REPO / "pcc/runtime/include", *include_dirs)
    run("--backend=self", "--no-cache", "--emit-obj", str(obj),
        *(f"--cpp-arg=-I{path}" for path in includes), str(source))


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
@pytest.mark.parametrize("compiler", ["pcc0", "pcc1"])
def test_compiler_links_and_loads_its_own_extension(tmp_path, pcc_runtime_archive, compiler, monkeypatch):
    compiler, run = _extension_driver(tmp_path, pcc_runtime_archive, compiler, monkeypatch)
    first, second = tmp_path / "module.o", tmp_path / "helper.o"
    for obj, text in ((first, SOURCE), (second, "int answer(void) { return 42; }")):
        source = obj.with_suffix(".c")
        source.write_text(text)
        _compile_object(run, source, obj)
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
    _check_bindings(tmp_path, image, {"_qsort", "_strtof", "_localtime_r", "_strftime",
                                      "_pcc_errno_location", "_fopen"} | LOCALE_SYMBOLS)


PROTOBUF = REPO / "projects/protobuf-5.29.6"
UPB_DRIVER = r"""
from google._upb import _message

def check():
    pool = _message.DescriptorPool()
    # FileDescriptorProto with field 1 (name) set to the ten bytes "test.proto".
    descriptor = pool.AddSerializedFile(b"\x0a\x0atest.proto")
    print(_message._IS_UPB, descriptor.name, pool.FindFileByName("test.proto") is descriptor)

check()
"""


def _upb_sources():
    # Mirror the four globs of the pinned setup.py without executing setuptools.
    patterns = ("google/protobuf/*.c", "python/*.c", "upb/**/*.c", "utf8_range/*.c")
    sources = [path for pattern in patterns for path in sorted(PROTOBUF.glob(pattern))]
    assert len(sources) == len(set(sources)) == 73
    return sources


def test_protobuf_upb_source_set():
    sources = _upb_sources()
    assert set(sources) == set(PROTOBUF.rglob("*.c"))
    assert PROTOBUF / "python/protobuf.c" in sources


def _stage_protobuf_site(site):
    # setup.py declares google as a namespace package. The wheel installs
    # google/protobuf and google/_upb without the source tree's google/__init__.py.
    for source in (PROTOBUF / "google/protobuf").rglob("*.py"):
        target = site / source.relative_to(PROTOBUF)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    package = site / "google/_upb"
    package.mkdir()
    return package


def test_protobuf_installs_the_python_modules_in_a_shared_namespace(tmp_path):
    package = _stage_protobuf_site(tmp_path)
    assert not (package.parent / "__init__.py").exists()
    assert not (package / "__init__.py").exists()
    assert len(list(tmp_path.rglob("*.py"))) == 55
    for module in ("message.py", "internal/enum_type_wrapper.py"):
        relative = "google/protobuf/" + module
        assert (tmp_path / relative).read_bytes() == (PROTOBUF / relative).read_bytes()


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
@pytest.mark.parametrize("compiler", ["pcc0", "pcc1"])
def test_protobuf_upb_link_and_import(tmp_path, pcc_runtime_archive, compiler, monkeypatch):
    compiler, run = _extension_driver(tmp_path, pcc_runtime_archive, compiler, monkeypatch)
    objects = []
    for source in _upb_sources():
        obj = tmp_path / "objects" / source.relative_to(PROTOBUF).with_suffix(".o")
        obj.parent.mkdir(parents=True, exist_ok=True)
        _compile_object(run, source, obj, PROTOBUF, PROTOBUF / "utf8_range")
        objects.append(obj)

    site = tmp_path / "site"
    package = _stage_protobuf_site(site)
    image = package / ("_message" + pcc_native_extension_suffix(current_platform_tag()))
    run("--backend=self", "--emit-shared", str(image),
        *(f"--link-arg={path}" for path in objects[1:]), str(objects[0]))
    assert linked_libraries(image.read_bytes()) == ["/usr/lib/libSystem.B.dylib"]
    # The namespace packages google and google._upb have no initializer.
    # PathFinder needs the installed directory on the program's search path.
    compile_run_assert_no_libpython(
        compiler, tmp_path, driver_src=UPB_DRIVER, label="google._upb._message",
        compile_site=str(site), runtime_site=str(site),
        expected_stdout="1 test.proto True", expected_extensions=(image.resolve(),),
    )
    _check_bindings(tmp_path, image, {"_malloc", "_realloc", "_free", "_strrchr",
                                      "_qsort", "_strtof", "_pcc_errno_location"})


LOCALE_SYMBOLS = {"_localeconv", "_mbstowcs", "_nl_langinfo", "_setlocale", "_wcscoll", "_wcsxfrm"}


def _check_bindings(tmp_path, image, required):
    """Check the real host export trie and each extension's dyld ordinals."""
    from tests.test_macho_extension_symbols import _exports, _imports

    imports = _imports(image.read_bytes())
    app = (tmp_path / "app").read_bytes()
    provided = _exports(app)
    assert LOCALE_SYMBOLS <= provided.keys()
    assert (LOCALE_SYMBOLS | {"__setjmp", "__longjmp"}).isdisjoint(_imports(app))
    assert {"___error", "__setjmp", "__longjmp"}.isdisjoint(imports)
    assert required <= imports.keys()
    for name, (ordinal, weak, _) in imports.items():
        assert not weak, name
        assert ordinal == -1 and name in provided, (name, ordinal)


# Standalone C extension. The complete asyncpg import also needs its two
# Cython modules. Their decoders fill the record's slots after allocation.
RECORD_DRIVER = """
from asyncpg.protocol import record

def check():
    desc = record.RecordDescriptor({'field': 0}, ('field',))
    for i in range(40):
        row = desc.make_record(record.Record, 1)
        if type(row) is not record.Record or len(row) != 1:
            raise AssertionError('record shape')
        del row
    print('record', i + 1)

check()
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_asyncpg_record_link_and_import(tmp_path, pcc_runtime_archive, monkeypatch):
    compiler, run = _extension_driver(tmp_path, pcc_runtime_archive, "pcc0", monkeypatch)
    source = REPO / "projects/asyncpg-0.32.0/asyncpg/protocol/record/recordobj.c"
    obj = tmp_path / "recordobj.o"
    _compile_object(run, source, obj, source.parent)
    site = tmp_path / "site"
    package = site / "asyncpg/protocol"
    package.mkdir(parents=True)
    image = package / ("record" + pcc_native_extension_suffix(current_platform_tag()))
    run("--backend=self", "--emit-shared", str(image), str(obj))
    assert linked_libraries(image.read_bytes()) == ["/usr/lib/libSystem.B.dylib"]
    compile_run_assert_no_libpython(
        compiler, tmp_path, driver_src=RECORD_DRIVER, label="asyncpg.protocol.record",
        compile_site=str(site), runtime_site=str(site), expected_stdout="record 40",
        expected_extensions=(image.resolve(),),
    )
    _check_bindings(tmp_path, image, {"_strrchr"})
