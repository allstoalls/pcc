"""The compiler's ASCII polynomial is content-based, with exact Unicode fallback."""

import ast
import os
from pathlib import Path

import pytest
from tests.python.owned_regression_support import explicit_owned_runtime
from tests.python.process_timeout import run_process_group_timeout

from pcc.backend import self_backend_ir as ir
from pcc.backend.self_backend_analysis import _stable_text_bucket_key


def _reference(text):
    value = 0
    for char in text:
        value = (value * 131 + ord(char)) & ((1 << 40) - 1)
    return value


def _raw_leaf():
    # Execute the exact production leaf through a small checked byte-layout
    # oracle. Native execution is covered separately by the owned probe.
    source = Path(__file__).parents[2] / "pcc/runtime/py/py_str_accessors.py"
    tree = ast.parse(source.read_text())
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef)
                    and node.name == "pcc_compiler_ascii_text_bucket")
    function.decorator_list = []
    class Obj:
        def __init__(self, data, tag=4):
            self.data = data
            self.tag = tag
    def load32(obj, offset):
        assert offset == 8
        return obj.tag
    def load64(obj, offset):
        assert offset == 16
        return len(obj.data)
    def add(obj, offset):
        assert offset == 40
        return obj.data
    def load8(data, index):
        return data[index]
    ns = dict(ptr_is_null=lambda obj: obj is None,
              is_tagged_int=lambda obj: isinstance(obj, int),
              load_i32=load32, load_i64=load64, ptr_add=add, load_i8=load8,
              PYOBJECTHEADER_TYPE_TAG_OFFSET=8, PYSTROBJECT_BYTE_LEN_OFFSET=16,
              PYSTROBJECT_DATA_OFFSET=40, PY_TYPE_STR=4)
    exec(compile(ast.Module(body=[function], type_ignores=[]),
                 str(source), "exec"), ns)
    return ns["pcc_compiler_ascii_text_bucket"], Obj


def test_ascii_leaf_exact_polynomial_and_fallback():
    leaf, obj = _raw_leaf()
    texts = ["", "a\0b", ".0", "%.012", "local.999.phi.1",
             "".join(chr(i) for i in range(128)), "a" * 4097]
    for text in texts + [f"fn.roots.owned.{i}.phi.1" for i in range(1000)]:
        assert leaf(obj(text.encode("ascii"))) == _reference(text)
    assert leaf(obj("é".encode())) == -1
    assert leaf(obj("abc雪".encode())) == -1
    assert leaf(obj(b"abc", tag=9)) == -1
    assert leaf(None) == -1
    assert leaf(1) == -1


def test_compiler_host_and_native_fallback_routes(monkeypatch):
    calls = []
    def fast(text):
        calls.append(text)
        return _reference(text) if text.isascii() else -1
    monkeypatch.setattr(ir, "_native_ascii_text_bucket", fast)
    for native in (False, True):
        calls.clear()
        monkeypatch.setattr(ir, "_NATIVE_TEXT_BUCKET", native)
        texts = ["", "local.1.phi.1", ".0", "%.012", "a\0b", "雪é", "\ud800"]
        for text in texts:
            assert ir._text_key_bucket_id(text) == _reference(text)
        assert calls == texts if native else calls == []


def test_definition_alias_lane_remains_distinct():
    assert _stable_text_bucket_key(".0012") == -13
    assert _stable_text_bucket_key("%.12") == -13
    assert _stable_text_bucket_key("local.12.phi.1") == _reference("local.12.phi.1")
    assert _stable_text_bucket_key("雪") == _reference("雪")


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64",))
def test_owned_text_bucket_actual_backend_and_runtime(tmp_path, monkeypatch,
                                                     explicit_owned_runtime):
    from pcc.frontends.python.pipeline import compile_python_multi
    from scripts.owned_image_linkage import inspect_owned_image

    source = tmp_path / "text_bucket_probe.py"
    source.write_text(r'''import gc
import sys
from pcc.backend.self_backend_ir import _NATIVE_TEXT_BUCKET, _text_key_bucket_id
from pcc.backend.self_backend_analysis import _stable_text_bucket_key
from pcc.extern import c_int64, c_obj, extern
leaf = extern("pcc_compiler_ascii_text_bucket", (c_obj,), c_int64)
assert sys.implementation.name == "pcc"
assert _NATIVE_TEXT_BUCKET

def reference(text: str) -> int:
    value = 0
    i = 0
    while i < len(text):
        value = (value * 131 + ord(text[i])) & 1099511627775
        i += 1
    return value

def verify():
    for text in ["", "a\0b", "local.1.phi.1", "a" * 4097, "雪é",
                 "".join([chr(i) for i in range(128)])]:
        assert _text_key_bucket_id(text) == reference(text)
        assert leaf(text) == (reference(text) if text.isascii() else -1)
    for i in range(1000):
        text = "fn.roots.owned." + str(i) + ".phi.1"
        assert leaf(text) == reference(text)
        assert _stable_text_bucket_key(text) == reference(text)
    assert _stable_text_bucket_key(".0012") == -13
    assert _stable_text_bucket_key("%.12") == -13
    assert leaf(1) == -1
    assert leaf([1]) == -1
    gc.collect()
    assert _text_key_bucket_id("a" * 4097) == reference("a" * 4097)
    print("COMPILER_TEXT_BUCKET_OK")

def corpus(mode: str, path: str) -> int:
    with open(path, "r", encoding="utf-8") as stream:
        names = stream.read().splitlines()
    result = 0
    for text in names:
        if mode == "base":
            result = (result + reference(text)) & 1099511627775
        else:
            result = (result + _text_key_bucket_id(text)) & 1099511627775
    return result

if len(sys.argv) == 1:
    verify()
else:
    print(corpus(sys.argv[1], sys.argv[2]))
''', encoding="utf-8")
    binary = tmp_path / "text_bucket_probe"
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "2")
    monkeypatch.setenv("PCC_SELF_BACKEND_JOBS", "2")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    root = Path(__file__).resolve().parents[2]
    names = ["text_bucket_probe", "pcc.backend.self_backend_ir",
             "pcc.backend.self_backend_analysis"]
    sources = [str(source)] + [
        str(root / (name.replace(".", "/") + ".py")) for name in names[1:]
    ]
    compile_python_multi(
        sources, str(binary), module_names=names,
        entry_module="text_bucket_probe", backend="self", ir_scaffold_mode="on",
        runtime_archive=str(explicit_owned_runtime),
    )
    assert inspect_owned_image(binary.read_bytes())["libpython"] == "off"
    environment = dict(os.environ, PATH="", PCC_HOST_PYTHON="/nonexistent/host-python",
                       PCC_HOST_PCC="/nonexistent/host-pcc")
    result = run_process_group_timeout([str(binary)], env=environment, timeout=30)
    assert (result.returncode, result.stdout.splitlines(), result.stderr) == (
        0, ["COMPILER_TEXT_BUCKET_OK"], "",
    )
