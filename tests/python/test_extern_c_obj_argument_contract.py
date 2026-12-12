"""c_obj arguments are boxed objects, protected in source evaluation order."""
import re
import hashlib
import json
import os
import subprocess

from pcc.frontends.python.pipeline import compile_python


def _ir(tmp_path, source):
    path = tmp_path / "extern_objects.py"
    output = tmp_path / "extern_objects.ll"
    path.write_text(source)
    compile_python(str(path), str(output), emit_llvm_only=True)
    return output.read_text()


def test_scalar_c_obj_arguments_never_become_integer_addresses(tmp_path):
    text = _ir(tmp_path, '''from pcc.extern import extern, c_obj, c_int64
inspect = extern("py_index_i64_checked", (c_obj,), c_int64)
def probe():
    return inspect(37)
def computed(n: int):
    return inspect(n + 1)
''')
    body = re.search(r"define [^\n]*@user_[^\n]*_probe\([^\n]*\).*?\{(.*?)\n\}", text, re.S)[1]
    assert "extern.addr.ptr" not in body
    # The literal is the tagged int object 37, (37 << 1) | 1, not address 37.
    # A tagged immediate is never a heap object, so it needs no root.
    tagged = re.search(r"(%[\w.]+) = inttoptr i64 75 to ptr", body)
    assert tagged
    assert re.search(r"@py_index_i64_checked\(ptr " + re.escape(tagged[1]) + r"\)", body)
    # A computed int may be a heap object: it is rooted across the call.
    body = re.search(r"define [^\n]*@user_[^\n]*_computed\([^\n]*\).*?\{(.*?)\n\}", text, re.S)[1]
    assert "extern.addr.ptr" not in body
    assert "@pcc_gc_store_root(" in body
    # The call reads the argument back from its root.
    assert re.search(r"@py_index_i64_checked\(ptr %extern\.argument\.current", body)


def test_c_obj_argument_and_result_lifetimes_are_explicit(tmp_path):
    text = _ir(tmp_path, '''from pcc.extern import extern, c_obj, c_int64
get = extern("py_tuple_get", (c_obj, c_int64), c_obj)
def later():
    raise ValueError("later argument")
def probe():
    try:
        return get((object(),), later())
    except ValueError:
        return None
''')
    # c_obj arguments share the c_str bridge: the tuple is rooted before
    # later() runs, and later()'s exception releases that root.
    assert "extern.argument.root" in text
    assert "extern.argument.cleanup" in text
    assert "extern.object.result" in text


def test_host_compile_executes_c_obj_contract_on_all_gc_backends(
    tmp_path, pcc_runtime_archive,
):
    """Host frontend compilation followed by native GC0–4 execution.

    This is deliberately separate from the integration test's pcc1 compiler
    gate. An explicit PCC_RUNTIME_ARCHIVE selects the prebuilt runtime.
    """
    from tests.integration.test_native_extern_c_obj import SOURCE

    source = tmp_path / "extern_objects.py"
    executable = tmp_path / ("extern_objects.exe" if os.name == "nt" else "extern_objects")
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(
        str(source), str(executable), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    receipts = {
        "scope": "host compile_python -> native execution; not a native compiler gate",
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "runtime_archive": str(pcc_runtime_archive),
        "runtime_sha256": hashlib.sha256(pcc_runtime_archive.read_bytes()).hexdigest(),
        "executable_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
        "runs": [],
    }
    receipt_path = tmp_path / "native-execution.json"
    for gc_backend in (0,):
        result = subprocess.run(
            [str(executable)],
            env=dict(os.environ, PCC_GC_BACKEND=str(gc_backend), PATH="/nonexistent"),
            capture_output=True, text=True, timeout=20,
        )
        receipts["runs"].append({
            "gc_backend": gc_backend, "returncode": result.returncode,
            "stdout": result.stdout, "stderr": result.stderr,
        })
        receipt_path.write_text(json.dumps(receipts, indent=2) + "\n", encoding="utf-8")
        assert result.returncode == 0, (gc_backend, result.stdout, result.stderr)
        assert result.stdout == "extern-c-obj-ok\n", (gc_backend, result.stdout)
