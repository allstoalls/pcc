from __future__ import annotations

import os
import subprocess
import textwrap

from tests.runtime_build_cache import runtime_source_root
from tests.owned_c_execution import run_c_build


def test_format_runtime_builtin_and_user_dunder(tmp_path, pcc_runtime_archive):
    src = tmp_path / "format_probe.c"
    exe = tmp_path / "format_probe"
    src.write_text(
        textwrap.dedent(
            """
            #include "py_internal.h"
            #include <stdio.h>
            #include <stdint.h>
            #include <string.h>

            static PyObject *fmt(PyObject *captures, PyObject *args) {
                (void)captures; (void)args;
                return py_str_new("custom-format", 13);
            }

            int main(void) {
                PyObject *seven = py_int_from_i64(255);
                PyObject *hex = py_obj_format(seven, py_str_new("x", 1));
                if (strcmp(py_str_utf8(hex), "ff") != 0) return 1;

                PyClassObject *cls = py_class_new("Fmt", NULL, 0, NULL, 0);
                py_class_add_method(cls, "__format__", py_func_new((void *)(uintptr_t)fmt, NULL));
                PyObject *obj = py_instance_new(cls);
                PyObject *out = py_obj_format(obj, py_str_new("", 0));
                if (strcmp(py_str_utf8(out), "custom-format") != 0) return 2;
                printf("format-ok\\n");
                return 0;
            }
            """
        ),
        encoding="utf-8",
    )
    run_c_build(
        [
            os.environ.get("CC", "cc"),
            "-I", str(runtime_source_root(pcc_runtime_archive) / "include"),
            "-I", str(runtime_source_root(pcc_runtime_archive) / "src"),
            str(src), str(pcc_runtime_archive),
            "-lm", "-o", str(exe),
        ],
        check=True,
    )
    proc = subprocess.run([str(exe)], check=True, text=True, capture_output=True)
    assert proc.stdout.strip() == "format-ok"
