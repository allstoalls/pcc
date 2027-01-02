"""Check the public C Unicode search entry points against CPython, including empty windows."""
import ctypes
import os
from pathlib import Path
import subprocess

from tests.owned_runtime_c_fixture import link_c_harness


def test_unicode_search_preserves_original_slice_bounds(tmp_path, pcc_runtime_archive):
    text = "aé😀aé😀"
    ranges = [(0, 6), (1, 5), (6, 6), (7, 20), (5, 1), (0, -8), (-5, -1), (-10, 10)]
    checks = []
    for name in ("PyUnicode_Count", "PyUnicode_Find", "PyUnicode_FindChar"):
        function = getattr(ctypes.pythonapi, name)
        char = name == "PyUnicode_FindChar"
        count = name == "PyUnicode_Count"
        function.restype = ctypes.c_ssize_t
        function.argtypes = [ctypes.py_object, ctypes.c_uint if char else ctypes.py_object,
                             ctypes.c_ssize_t, ctypes.c_ssize_t] + ([] if count else [ctypes.c_int])
        for lo, hi in ranges:
            for item in ([0x110000, 0x1F600] if char else ["", "é😀"]):
                for direction in ([()] if count else [(1,), (-1,)]):
                    expected = function(text, item, lo, hi, *direction)
                    argument = str(item) if char else "needle" if item else "empty"
                    suffix = "" if count else ", " + str(direction[0])
                    checks.append(f"if ({name}(s, {argument}, {lo}, {hi}{suffix}) != {expected}) return {1+len(checks)};")
    harness = tmp_path / "bounds.c"
    harness.write_text(r"""
#include <Python.h>
extern void py_gc_init(void);
int main(void) {
    py_gc_init();
    PyObject *s = PyUnicode_FromString("a\303\251\360\237\230\200a\303\251\360\237\230\200");
    PyObject *needle = PyUnicode_FromString("\303\251\360\237\230\200");
    PyObject *empty = PyUnicode_FromString("");
""" + "\n".join(checks) + """
    Py_DECREF(empty);
    Py_DECREF(needle);
    Py_DECREF(s);
    return 0;
}
""")
    exe = tmp_path / ("bounds.exe" if os.name == "nt" else "bounds")
    include = Path(__file__).resolve().parents[2] / "pcc/include/python"
    link_c_harness(harness, exe, extra_include_dirs=[str(include)], runtime_archive=pcc_runtime_archive)
    result = subprocess.run([str(exe)], timeout=20, capture_output=True)
    assert result.returncode == 0, (checks[result.returncode - 1] if 0 < result.returncode <= len(checks)
                                    else result.returncode, result.stderr)
