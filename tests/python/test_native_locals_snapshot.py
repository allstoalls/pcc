"""PEP 667 function snapshots and live module namespace dictionaries."""
import os
import subprocess
import sys

import pytest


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


VARS_SOURCE = '''class Entry:
    def __init__(self, tag):
        self.tag = tag

alpha = Entry("alpha")
beta = Entry("beta")
unrelated = 21
names = [v.tag for v in vars().values() if isinstance(v, Entry)]
print(sorted(names), "v" in vars(), vars() is globals(), vars() is locals())
vars()["published"] = alpha
print(globals()["published"] is alpha, vars(beta)["tag"])

class Table:
    item = beta
    same = vars() is locals()
    saved = vars()["item"]

print(Table.same, Table.saved is beta)

def check(item, keep):
    def callback():
        return item
    if keep:
        local = 10
    before = vars()
    print("local" in before, "before" in before, before["callback"]() is item)
    before["item"] = None
    local = 20
    after = vars()
    print(after["item"] is item, after is before, after["local"])
    del local
    print("local" in vars(), after["local"])

def shadow(vars):
    return vars()

check(alpha, True)
check(beta, False)
print(shadow(lambda: 42))
'''


@pytest.mark.parametrize("source_text", [SOURCE, VARS_SOURCE], ids=["locals", "vars"])
def test_snapshot_has_no_deferred_calls(source_text):
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.pipeline_context import count_py_cpy_fallback_calls
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift(source_text, "snapshot.py", "snapshot"))
    ir = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
    assert count_py_cpy_fallback_calls(ir) == 0
    assert "strict.nolib.stub" not in ir
    assert "locals.dict" in ir
    assert "call ptr (ptr) @py_cpy_import(" not in ir
    assert "call ptr (ptr) @py_cpy_call_noargs(" not in ir


@pytest.mark.parametrize("source_text", [SOURCE, VARS_SOURCE], ids=["locals", "vars"])
def test_locals_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler, source_text):
    source = tmp_path / "snapshot.py"
    source.write_text(source_text)
    binary = tmp_path / "snapshot"
    expected = subprocess.run([sys.executable, "-I", str(source)], cwd=tmp_path,
                              capture_output=True, timeout=15, check=True)
    python_program_compiler(str(source), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], cwd=tmp_path, env={**os.environ, "PATH": "/nonexistent"},
                            capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert (result.stdout, result.stderr) == (expected.stdout, expected.stderr)
