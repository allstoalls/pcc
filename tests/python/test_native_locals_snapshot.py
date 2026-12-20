"""PEP 667 function snapshots and live module namespace dictionaries."""
import os
import subprocess
import sys


SOURCE = '''module_item = object()
namespace = locals()
print(namespace is globals(), namespace is locals(), namespace["module_item"] is module_item)
locals()["published"] = module_item
print(globals()["published"] is module_item)
try:
    __import__("unavailable_locals_probe.command", globals(), locals(), ["one", "two"])
except ModuleNotFoundError:
    print("unavailable")

def describe(buffer, enabled):
    if enabled:
        rank = 3
    first = locals()
    assert "first" not in first
    assert ("rank" in first) == enabled
    assert first["buffer"] is buffer
    first["buffer"] = None
    rank = 5
    second = locals()
    assert second is not first
    assert second["first"] is first
    assert second["buffer"] is buffer
    del rank
    assert "rank" not in locals() and second["rank"] == 5
    return second

def get_call(name, ndim, cast):
    flags = "RW"
    return "%(name)s(%(ndim)d, %(cast)d, %(flags)s)" % locals()

class View:
    def generate(self, dst):
        src = self
        d = dict(locals())
        assert d["self"] is d["src"] is self
        return d["dst"]

def shadow(locals):
    return locals()

def enclosing(value):
    def read():
        return value, stored
    assert "stored" not in locals()
    stored = None
    view = locals()
    assert view["value"] is value and view["stored"] is None
    assert view["read"] is read
    del stored
    assert "stored" not in locals()
    stored = value
    return view

def main():
    buf = []
    for enabled in (True, False):
        got = describe(buf, enabled)
        assert got["buffer"] is buf
        print(sorted(got), got["rank"], got["enabled"])
    print(get_call("acquire", 2, 0))
    print(View().generate(buf) is buf)
    saved = enclosing(buf)
    print(saved["read"]()[1] is buf, sorted(saved))
    print(shadow(lambda: 41))
main()
'''


def test_snapshot_has_no_deferred_calls():
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(SOURCE, "snapshot.py", "snapshot"))
    ir = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
    assert "strict.nolib.stub" not in ir
    assert "locals.dict" in ir
    assert "call ptr (ptr) @py_cpy_import(" not in ir
    assert "call ptr (ptr) @py_cpy_call_noargs(" not in ir


def test_locals_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "snapshot.py"
    source.write_text(SOURCE)
    binary = tmp_path / "snapshot"
    expected = subprocess.run([sys.executable, "-I", str(source)], cwd=tmp_path,
                              capture_output=True, timeout=15, check=True)
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], cwd=tmp_path, env={**os.environ, "PATH": "/nonexistent"},
                            capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert (result.stdout, result.stderr) == (expected.stdout, expected.stderr)
