"""The fused generator factory provides inline frame storage and owns its child."""

import os
from pathlib import Path

import pytest

from tests.owned_c_execution import compile_owned_c_with_runtime
from tests.python.owned_regression_support import _record_execution, explicit_owned_runtime


@pytest.mark.integration
def test_inline_generator_factory_uses_owned_inline_layout(tmp_path, explicit_owned_runtime):
    source = tmp_path / "inline_factory.c"
    source.write_text(r"""
#include "py_runtime.h"
#include "py_internal.h"
int main(void) {
    PyObject *frame = py_gen_inline_frame_new(2);
    PyObject *child = py_list_new(0);
    if (!frame || !child || py_gen_frame_len(frame) != 2) return 1;
    if (py_obj_type_tag(frame) != PY_TYPE_GEN ||
        !(py_header_flags_load(py_header(frame)) & PY_FLAG_GEN_INLINE_FRAME)) return 2;
    py_gen_frame_set(frame, 0, child);
    PyObject *held = py_gen_frame_get(frame, 0);
    if (held != child) return 3;
    py_decref(held);
    py_decref(child);
    py_decref(frame);
    return 0;
}
""")
    binary = tmp_path / "inline_factory"
    runtime = Path(__file__).resolve().parents[2] / "pcc/runtime/src"
    compile_owned_c_with_runtime(source, binary, runtime_archive=explicit_owned_runtime,
                                 cpp_args=("-I", str(runtime)))
    result = _record_execution(tmp_path, "inline", [str(binary)], dict(os.environ))
    assert (result["returncode"], result["stdout"], result["stderr"]) == (0, "", ""), result
