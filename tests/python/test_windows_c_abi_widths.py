"""``long`` has 32 bits on Windows, and a ``va_list`` is the pointer itself there."""

from pathlib import Path
import re

import pytest

from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
from pcc.frontends.python.owned_runtime_build import _compile_runtime_module
from tests.owned_runtime_c_fixture import runtime_ir

RUNTIME = Path(__file__).resolve().parents[2] / "pcc" / "runtime" / "py"
WINDOWS = "x86_64-pc-windows-msvc"
LONG = {WINDOWS: "i32", "x86_64-unknown-linux-gnu": "i64", "aarch64-unknown-linux-gnu": "i64",
        "arm64-apple-darwin": "i64"}

VA_LIST = """
from pcc.extern import c_abi_export
from pcc.unsafe import va_cursor, va_arg_i64
from pcc import i64
__pcc_freestanding__ = True


@c_abi_export("read_va_list")
def read_va_list(ap) -> i64:
    return va_arg_i64(va_cursor(ap))
"""


def _signature(text, symbol):
    match = re.search(r"^define (?:external )?(\w+) @" + symbol + r"\(([^)]*)\)", text, re.M)
    assert match, symbol
    return match[1], [part.strip().split()[0] for part in match[2].split(",") if part.strip()]


@pytest.mark.parametrize("target", LONG)
def test_c_library_functions_take_the_long_of_the_target(tmp_path, target):
    long = LONG[target]
    strtoint = runtime_ir(RUNTIME / "freestanding_strtoint.py", tmp_path / "strtoint.ll", target).read_text()
    assert _signature(strtoint, "strtol") == (long, ["ptr", "ptr", "i32"])
    assert _signature(strtoint, "strtoul") == (long, ["ptr", "ptr", "i32"])
    assert _signature(strtoint, "strtoll") == ("i64", ["ptr", "ptr", "i32"])


def test_python_c_api_takes_the_long_of_windows(tmp_path):
    name = "py_capi_numeric_runtime"
    output = tmp_path / "numeric.ll"
    _compile_runtime_module(name, str(RUNTIME / (name + ".py")), str(output), WINDOWS)
    text = output.read_text()
    assert _signature(text, "PyLong_FromLong") == ("ptr", ["i32"])
    assert _signature(text, "PyLong_AsLong") == ("i32", ["ptr"])
    assert _signature(text, "PyLong_AsUnsignedLong") == ("i32", ["ptr"])
    assert _signature(text, "PyLong_AsLongLong") == ("i64", ["ptr"])


@pytest.mark.parametrize("target", LONG)
def test_c_programs_call_library_functions_with_the_long_of_the_target(target):
    source = "long strtol(const char *, char **, int);\nlong read(const char *s) { return strtol(s, 0, 10); }\n"
    text = _compile_preprocessed_translation_unit_artifact("unit", source, target_triple=target)["ir_text"]
    assert re.search(r"^declare (?:external )?(\w+) @\"?strtol\"?\(", text, re.M)[1] == LONG[target]


@pytest.mark.parametrize("target", [WINDOWS, "arm64-apple-darwin"])
def test_a_va_list_passed_by_value_is_the_first_cursor(tmp_path, target):
    source = tmp_path / "read_va_list.py"
    source.write_text(VA_LIST, encoding="utf-8")
    text = runtime_ir(source, tmp_path / "read_va_list.ll", target).read_text()
    body = text[text.index("@read_va_list("):]
    slot = re.search(r"store ptr %ap\S*, ptr (%unsafe\.va\.fixed\.slot\S*)", body)
    assert slot, body[:1500]
    assert "va_arg ptr " + slot[1].rstrip(",") in body
