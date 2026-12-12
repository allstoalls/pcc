"""Native property getter vector dispatch: exact semantics and allocation work."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python


SEMANTICS = """import gc
class Value:
    def __init__(self, n):
        self.n = n
        self.calls = 0
    @property
    def value(self):
        self.calls += 1
        gc.collect()
        return self.n + 1
    @property
    def self_value(self):
        gc.collect()
        return self
    @property
    def default_value(self, inc=3):
        return self.n + inc
    @property
    def failing(self):
        self.calls += 1
        raise ValueError("property failed")
    @property
    def writable(self):
        return self.n
    @writable.setter
    def writable(self, value):
        self.n = value

class Child(Value):
    @property
    def value(self):
        return self.n * 2

class CallableGetter:
    def __call__(self, obj):
        return obj.n + 4
class Custom:
    n = 13
    value = property(CallableGetter())

def read(obj):
    return obj.value
def default_read(obj):
    return obj.default_value
def read_self(obj):
    return obj.self_value
def fail(obj):
    return obj.failing
def set_value(obj, value):
    obj.writable = value

v = Value(7)
print(read(v), v.calls, read_self(v) is v, default_read(v))
print(read(Child(7)), read(Custom()))
try:
    fail(v)
except ValueError as exc:
    print(str(exc), v.calls)
set_value(v, 11)
print(read(v), v.calls)
"""


ALLOCATIONS = """from pcc.extern import extern, c_int64
allocation_count = extern("pcc_gc_metric_allocation_count", (), c_int64)

class Value:
    @property
    def value(self):
        return 7

def dynamic_read(obj):
    return obj.value

v = Value()
for i in range(100):
    dynamic_read(v)
before = allocation_count()
i = 0
total = 0
while i < 20000:
    total += dynamic_read(v)
    i += 1
after = allocation_count()
print(total, after - before)
"""


def _compile(tmp_path, name, program, archive, monkeypatch):
    monkeypatch.setenv("PCC_VECTOR_VALUES", "1")
    source = tmp_path / (name + ".py")
    source.write_text(program)
    binary = tmp_path / name
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(archive))
    return source, binary


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_property_vector_matches_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    source, binary = _compile(tmp_path, "property_semantics", SEMANTICS,
                              pcc_runtime_archive, monkeypatch)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120)
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120,
                            env=dict(os.environ, PATH="/nonexistent"))
    assert expected.returncode == 0, expected.stderr
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, expected.stdout, "")


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_property_vector_avoids_positional_argument_tuple(tmp_path, pcc_runtime_archive, monkeypatch):
    _, binary = _compile(tmp_path, "property_allocations", ALLOCATIONS,
                         pcc_runtime_archive, monkeypatch)
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120,
                            env=dict(os.environ, PATH="/nonexistent"))
    assert actual.returncode == 0, actual.stderr
    total, allocations = map(int, actual.stdout.split())
    assert total == 140000
    # The dynamic-read loop still has two allocations per read unrelated to
    # the descriptor getter. The original path produced 60,003 events; the
    # vector getter removes exactly one argument tuple per read (40,003).
    assert allocations <= 42000, actual.stdout
