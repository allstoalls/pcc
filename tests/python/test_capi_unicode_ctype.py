"""Py_UNICODE_IS* in pcc's Python.h agree with CPython for every code point.

The runtime carries the properties as range tables that
scripts/gen_unicode_ctype.py writes. Both sides follow Unicode 17.0.0, so the
comparison has no exceptions; an interpreter with another version is reported
instead of compared.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
import subprocess
import sys
import types
import unicodedata

import pytest

from tests.python.capi_extension_probe import NO_EXTENSION_LOADER

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import gen_unicode_ctype as generator  # noqa: E402

RUNTIME = ROOT / "pcc/runtime/py/py_capi_unicode_ctype_runtime.py"
# The bit order of `masks` in EXTENSION.
MACROS = ("lowercase", "uppercase", "titlecase", "alpha", "decimal", "digit", "numeric", "whitespace")
# Tables behind str.isidentifier() and str.lower(), which Python.h gives no macro for.
STRING_TABLES = ("xid_start", "xid_continue", "case_ignorable")

EXTENSION = r"""
#define PY_SSIZE_T_CLEAN
#include <Python.h>

static int once(Py_UCS4 *next) { return (int)(*next)++; }

static PyObject *masks(PyObject *self, PyObject *args) {
    PyObject *result = PyBytes_FromStringAndSize(NULL, 3 * 0x110000);
    if (result == NULL) return NULL;
    char *out = PyBytes_AsString(result);
    for (Py_UCS4 ch = 0; ch < 0x110000; ch++) {
        out[3 * ch] = (char)((Py_UNICODE_ISLOWER(ch) != 0) | (Py_UNICODE_ISUPPER(ch) != 0) << 1
            | (Py_UNICODE_ISTITLE(ch) != 0) << 2 | (Py_UNICODE_ISALPHA(ch) != 0) << 3
            | (Py_UNICODE_ISDECIMAL(ch) != 0) << 4 | (Py_UNICODE_ISDIGIT(ch) != 0) << 5
            | (Py_UNICODE_ISNUMERIC(ch) != 0) << 6 | (Py_UNICODE_ISSPACE(ch) != 0) << 7);
        out[3 * ch + 1] = (char)(Py_UNICODE_ISALNUM(ch) != 0);
        out[3 * ch + 2] = (char)(Py_UNICODE_TODECIMAL(ch) + 1);
    }
    return result;
}

/* Values that are no code points, and arguments with side effects. */
static PyObject *edges(PyObject *self, PyObject *args) {
    static const Py_UCS4 outside[] = {0x110000, 0x7fffffff, 0x80000000, 0xffffff41, 0xffffffff};
    long found = 0;
    for (int i = 0; i < 5; i++) {
        Py_UCS4 ch = outside[i];
        found += Py_UNICODE_ISLOWER(ch) || Py_UNICODE_ISUPPER(ch) || Py_UNICODE_ISTITLE(ch) || Py_UNICODE_ISALPHA(ch)
            || Py_UNICODE_ISDECIMAL(ch) || Py_UNICODE_ISDIGIT(ch) || Py_UNICODE_ISNUMERIC(ch)
            || Py_UNICODE_ISSPACE(ch) || Py_UNICODE_ISALNUM(ch) || Py_UNICODE_TODECIMAL(ch) != -1;
    }
    Py_UCS4 digit = 0xFF15;
    if (Py_UNICODE_TODECIMAL(once(&digit)) != 5 || digit != 0xFF16) found++;
    Py_UCS4 next = 'a';
    int yes = Py_UNICODE_ISALNUM(once(&next)) && Py_UNICODE_ISALPHA(once(&next)) && Py_UNICODE_ISLOWER(once(&next));
    return PyLong_FromLong(found * 1000 + (yes ? 100 : 0) + (long)(next - 'a'));
}

static PyMethodDef Methods[] = {
    {"masks", masks, METH_NOARGS, NULL}, {"edges", edges, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "ctypeapi", NULL, -1, Methods};
PyMODINIT_FUNC PyInit_ctypeapi(void) { return PyModule_Create(&module); }
"""


def _same_unicode_version():
    assert unicodedata.unidata_version == generator.UNIDATA_VERSION, (
        "the runtime follows Unicode " + generator.UNIDATA_VERSION)


def _tables():
    tables = {}
    for node in ast.parse(RUNTIME.read_text()).body:
        call = getattr(node, "value", None)
        if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "define_global_i32_array":
            # The case-mapping tables hold negative differences.
            tables[call.args[0].value] = [ast.literal_eval(arg) for arg in call.args[1:]]
    return tables


def _lookup(name="_in_ranges"):
    function = next(node for node in ast.parse(RUNTIME.read_text()).body
                    if isinstance(node, ast.FunctionDef) and node.name == name)
    code = next(const for const in compile(ast.Module([function], []), str(RUNTIME), "exec").co_consts
                if isinstance(const, types.CodeType) and const.co_name == function.name)
    defaults = tuple(ast.literal_eval(node) for node in function.args.defaults)
    return types.FunctionType(code, {"load_i32": lambda table, offset: table[offset // 4]}, argdefs=defaults)


def test_tables_are_what_the_generator_writes():
    _same_unicode_version()
    source = RUNTIME.read_text()
    assert generator.render() in source


def test_runtime_lookup_matches_cpython_on_every_range_boundary():
    _same_unicode_version()
    tables, lookup = _tables(), _lookup()
    ranges = [name for name in tables if name.endswith("_ranges")]
    assert len(ranges) == len(generator.PROPERTIES) == len(MACROS + STRING_TABLES)
    for name, _, predicate in generator.PROPERTIES:
        values = tables["pcc_unicode_%s_ranges" % name]
        assert len(values) % 2 == 0 and values == sorted(set(values))
        probes = {0, 0x10FFFF}
        for value in values:
            probes.update((value - 1, value, value + 1))
        for code in sorted(code for code in probes if 0 <= code <= 0x10FFFF):
            assert lookup(values, len(values) // 2, code) == int(predicate(chr(code))), (name, hex(code))
        for code in (-1, -2**31, 0x110000, 2**31 - 1):
            assert lookup(values, len(values) // 2, code) == 0, (name, code)


def test_decimal_values_include_adjacent_sets_and_exclude_nondecimal_digits():
    _same_unicode_version()
    ranges = _tables()["pcc_unicode_decimal_ranges"]
    lookup = _lookup()
    probes = {ord("²"), ord("Ⅵ"), 0x10FFFF}
    for lower, upper in zip(ranges[::2], ranges[1::2], strict=True):
        probes.update(range(lower - 1, upper + 1))
    for code in probes:
        assert lookup(ranges, len(ranges) // 2, code, 1) == unicodedata.decimal(chr(code), -1)
    for code in (-1, 0x110000, 2 ** 31 - 1):
        assert lookup(ranges, len(ranges) // 2, code, 1) == -1


def test_case_mappings_match_cpython_around_every_row():
    # _PyUnicode_ToLowercase and _PyUnicode_ToUppercase give the first
    # character of the full mapping, as CPython's do.
    _same_unicode_version()
    tables, mapped = _tables(), _lookup("_mapped")
    for name, _, mapping in generator.MAPPINGS:
        values = tables["pcc_unicode_%s_rows" % name]
        assert len(values) % 4 == 0
        probes = set(range(0, 0x110000, 97)) | {0, 0x10FFFF}
        for row in range(0, len(values), 4):
            first, last = values[row], values[row + 1]
            probes.update((first - 1, first, first + 1, (first + last) // 2, last - 1, last, last + 1))
        for code in sorted(code for code in probes if 0 <= code <= 0x10FFFF):
            assert mapped(values, len(values) // 4, code) == ord(mapping(chr(code))[0]), (name, hex(code))


def _expected():
    predicates = {name: predicate for name, _, predicate in generator.PROPERTIES}
    ordered = [predicates[name] for name in MACROS]
    expected = bytearray(3 * 0x110000)
    for code in range(0x110000):
        char = chr(code)
        expected[3 * code] = sum(bool(predicate(char)) << bit for bit, predicate in enumerate(ordered))
        expected[3 * code + 1] = char.isalnum()
        expected[3 * code + 2] = unicodedata.decimal(char, -1) + 1
    return bytes(expected)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_EXTENSION_LOADER)
@pytest.mark.parametrize("producer", ["pcc", "host"])
def test_extension_macros_match_cpython_for_every_code_point(tmp_path, pcc_runtime_archive, producer):
    from pcc.frontends.python.pipeline import compile_python

    _same_unicode_version()
    if producer == "pcc":
        from tests.python.capi_extension_probe import extension_library

        c_source = tmp_path / "ctypeapi.c"
        c_source.write_text(EXTENSION)
        library = extension_library(c_source, "ctypeapi", {"__PyUnicode_ToDecimalDigit"},
                                    pcc_runtime_archive, tmp_path)
        site = tmp_path / "site"
        site.mkdir()
        (site / "ctypeapi.so").write_bytes(library)
    else:
        # Retain the external object producer as a separate ABI interop check.
        from tests.python.test_pcc_native_extension_loader import _compile_extension

        site = _compile_extension(tmp_path, "ctypeapi", EXTENSION)
    output = tmp_path / "masks.bin"
    source = tmp_path / "main.py"
    source.write_text(
        "import ctypeapi\n"
        "with open(%r, 'wb') as stream:\n"
        "    stream.write(ctypeapi.masks())\n"
        "print(ctypeapi.edges())\n" % str(output), encoding="utf-8")
    binary = tmp_path / "main"
    environment = dict(os.environ, PCC_PACKAGE_SITE=str(site))
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("PCC_PACKAGE_SITE", str(site))
        compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, env=environment)
    assert (run.returncode, run.stdout, run.stderr) == (0, "103\n", "")
    actual, expected = output.read_bytes(), _expected()
    assert len(actual) == len(expected)
    different = [hex(index // 3) for index in range(len(expected)) if actual[index] != expected[index]]
    assert different == []
