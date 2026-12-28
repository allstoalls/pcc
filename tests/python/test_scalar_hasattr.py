"""Library Reference, Built-in Functions: hasattr and getattr on real values."""

import os
import subprocess
import sys

from tests.python.runtime_body_model import RUNTIME, load_functions


def test_only_exact_immutable_scalars_remember_success_and_absence():
    calls = []
    cache = {}
    epoch = [1]

    def probe(tag, name):
        calls.append((tag, name))
        return {"real": 1, "missing": 0}.get(name, -1)

    def store(key, name, kind, bit, seen):
        cache[key, name, kind, seen] = (bit,)

    namespace = dict(
        ptr_is_null=lambda p: p is None,
        _type_of=lambda tag: tag,
        py_builtin_attr_name_text=lambda s: s.partition("\\0")[0],
        py_str_byte_len=len,
        strlen=len,
        global_addr=lambda name: 64,
        ptr_add=lambda p, n: p + n,
        _probe_attribute=probe,
        _class_attr_cache_epoch=lambda: epoch[0],
        _attr_res_find=lambda k, n, t: cache.get((k, n, t, epoch[0])),
        _attr_res_store=store,
        load_i64=lambda p, n: p[0],
    )
    load_functions(RUNTIME / "py_obj_ops_dispatch.py", ["py_builtin_hasattr"], namespace)
    has = namespace["py_builtin_hasattr"]
    for tag in range(1, 5):
        for _ in range(2):
            assert has(tag, "real") == 1
            assert has(tag, "missing") == 0
            assert has(tag, "real\\0other") == 0
            assert has(tag, "error") == -1
        assert calls.count((tag, "real")) == calls.count((tag, "missing")) == 1
        assert calls.count((tag, "error")) == 2
    epoch[0] += 1
    assert has(2, "real") == 1
    assert calls.count((2, "real")) == 2
    for tag in (0, 5, 500):
        for _ in range(2):
            assert has(tag, "real") == 1
        assert calls.count((tag, "real")) == 2


_PROGRAM = r"""
class Index:
    def __getattr__(self, name):
        print("ask", name)
        if name == "bad":
            raise ValueError("bad")
        raise AttributeError(name)


class Derived(str):
    @property
    def token(self):
        print("token")
        return 1


def check(value, names):
    for name in names:
        print(name, hasattr(value, name), hasattr(value, name))


def main():
    for value in (1, 2 ** 90, False, 2.0, "text"):
        check(value, ("__class__", "__index__", "__str__", "__doc__", "bit_length", "find", "absent"))
    print(hasattr(1, "bit_length\x00tail"), hasattr("text", "find\x00"))
    print(getattr(1, "missing", -1), hasattr(1, "missing"), getattr(1, "missing", -2))
    print(hasattr(1, "real"), getattr(3, "real", -1))
    check(Derived("str"), ("token",))
    value = Index()
    check(value, ("__index__",))
    value.__index__ = 42
    check(value, ("__index__",))
    for i in range(2):
        try:
            print(hasattr(value, "bad"))
        except ValueError:
            print("propagated")
    try:
        print(hasattr(2, 0))
    except TypeError:
        print("invalid")


main()
"""


def test_native_scalar_hasattr(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "hasattr.py"
    binary = tmp_path / "hasattr"
    source.write_text(_PROGRAM)
    reference = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=30,
    )
    assert reference.returncode == 0, reference.stderr
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    actual = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=30,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert (actual.returncode, actual.stderr) == (0, "")
    assert actual.stdout == reference.stdout
