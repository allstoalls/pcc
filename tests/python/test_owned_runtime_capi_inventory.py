"""Owned runtime inventory bytes are canonical on every host newline convention."""

import builtins
import hashlib
import re
from pathlib import Path

import pytest

from pcc.frontends.python import owned_runtime_build as owned
from pcc.tools import runtime_archive_provenance as provenance
from tests.python.test_owned_runtime_selection import hermetic_runtime_admission

REPO = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("host_newline", ["\r\n", "\n"])
@pytest.mark.parametrize("target,prefix", [
    ("x86_64-pc-windows-msvc", ""),
    ("x86_64-unknown-linux-gnu", ""),
    ("arm64-apple-darwin", "_"),
])
def test_owned_runtime_writes_canonical_capi_inventory(
    tmp_path, monkeypatch, hermetic_runtime_admission, host_newline, target, prefix,
):
    runtime = tmp_path / "runtime"
    sources = runtime / "py"
    sources.mkdir(parents=True)
    modules = {
        "first": ["PyZulu", "_PyInternal", "ordinary_helper", "py_None", "py_helper"],
        "second": ["PyAlpha", "PyZulu", "pcc_capi_type_addr", "pcc_capi_helper"],
    }
    for name in modules:
        (sources / (name + ".py")).write_text("# test runtime source\n", encoding="ascii")
    monkeypatch.setattr(owned, "runtime_modules", lambda *_args: list(modules))
    monkeypatch.setattr(owned, "runtime_ir_passes", lambda *_args: "instsimplify")

    def compile_module(name, source, output, requested_target):
        assert requested_target == target
        ir = f'target triple = "{target}"\n' + "".join(
            f"define i32 @{symbol}() {{\n  ret i32 7\n}}\n"
            for symbol in modules[name]
        )
        Path(output).write_text(ir, encoding="ascii", newline="\n")

    # Parent-local mocks exercise the serial build, not worker processes.
    monkeypatch.setenv("PCC_RUNTIME_BUILD_JOBS", "1")
    monkeypatch.setattr(owned, "_compile_runtime_module", compile_module)

    def host_open(path, mode="r", *args, **kwargs):
        # Emulate Windows default text translation on any test host, while
        # retaining explicit newline choices and the real binary I/O path.
        if "b" not in mode and kwargs.get("newline") is None:
            kwargs["newline"] = host_newline
        return builtins.open(path, mode, *args, **kwargs)

    monkeypatch.setattr(owned, "open", host_open, raising=False)
    hermetic_runtime_admission()
    archive = tmp_path / "output" / "libpy_runtime_pcc_py.a"
    owned.build_runtime_archive(str(runtime), str(archive), target)

    # Py/_Py names and the runtime names Python.h reaches; other helpers stay out.
    symbols = sorted(prefix + name for name in (
        "PyAlpha", "PyZulu", "_PyInternal", "pcc_capi_type_addr", "py_None",
    ))
    expected = ("\n".join(symbols) + "\n").encode("ascii")
    inventory = Path(str(archive) + ".capi_syms")
    assert inventory.read_bytes() == expected
    assert provenance._load_capi_inventory(inventory) == (expected, symbols)
    manifest = provenance.verify_runtime_archive_manifest(archive, runtime_root=runtime)
    assert manifest["capi_symbols"] == symbols
    assert manifest["capi_symbol_count"] == 5
    assert manifest["capi_inventory_sha256"] == hashlib.sha256(expected).hexdigest()
    assert manifest["member_count"] == 2
    assert manifest["target_triple"] == target
    assert not Path(str(archive) + ".tmp").exists()
    assert not Path(str(archive) + ".tmp.capi_syms").exists()
    assert not (runtime / ".pcc-runtime-build.lock").exists()


@pytest.mark.parametrize("content", [
    b"PyAlpha\r\n_PyInternal\r\n",
    b"PyAlpha\r_PyInternal\r",
    b"PyAlpha\n_PyInternal",
    b"PyAlpha\n\n_PyInternal\n",
    b"_PyInternal\nPyAlpha\n",
    b"PyAlpha\nPyAlpha\n",
    b"PyAlph\xff\n",
    b"ordinary_helper\n",
    b"py_helper\n",
    b"",
])
def test_capi_inventory_parser_still_rejects_noncanonical_bytes(tmp_path, content):
    inventory = tmp_path / "invalid.capi_syms"
    inventory.write_bytes(content)
    with pytest.raises(provenance.ProvenanceError):
        provenance._load_capi_inventory(inventory)


def test_header_runtime_symbols_are_what_python_h_reaches():
    # Python.h's macros expand to these runtime names (Py_None is py_None,
    # Py_TYPE calls pcc_capi_type_addr); an extension linked against the
    # owned runtime needs every one exported, and nothing else is.
    # PyTraceBack_Check comes from traceback.h, which Python.h includes;
    # datetime.h is the other public header with runtime accessors.
    headers = REPO / "utils" / "fake_libc_include"
    text = (headers / "Python.h").read_text(encoding="utf-8")
    assert '#include "traceback.h"' in text
    text += (headers / "traceback.h").read_text(encoding="utf-8")
    text += (headers / "datetime.h").read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    text = re.sub(r'"(?:[^"\\\n]|\\.)*"', " ", text)
    reached = set(re.findall(r"\b(?:py|pcc)_\w+", text))
    assert reached == provenance.CAPI_HEADER_RUNTIME_SYMBOLS


def test_nm_listing_keeps_defined_capi_and_header_runtime_symbols():
    listing = "\n".join([
        "libpy_runtime_pcc_py.a(first.o):",
        "0000000000000010 T _PyLong_FromLong",
        "0000000000000020 D _py_None",
        "0000000000000030 T _pcc_capi_type_addr",
        "0000000000000040 T _py_helper",
        "                 U _PyErr_Occurred",
        "                 U _py_True",
        "0000000000000050 t _pcc_capi_refcnt",
        "0000000000000060 T __PyObject_GC_New",
        "",
    ])
    assert provenance.capi_inventory_from_nm(listing) == [
        "_PyLong_FromLong", "__PyObject_GC_New", "_pcc_capi_type_addr", "_py_None",
    ]
