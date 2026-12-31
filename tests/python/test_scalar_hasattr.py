"""Library Reference, Built-in Functions: hasattr and getattr on real values."""

import os
import subprocess
import sys

from tests.python.runtime_body_model import RUNTIME, load_functions


def test_instance_probe_uses_a_live_field_and_falls_back_on_every_miss():
    slot = ["current"]
    calls = []
    namespace = dict(
        null=lambda: None, ptr_is_null=lambda p: p is None,
        _cstr_is_dunder_class=lambda n: False, is_tagged_int=lambda o: False,
        load_i32=lambda o, n: namespace["PY_TYPE_INSTANCE"],
        pcc_diagnostics_runtime_log_event_code=lambda *args: None,
        pcc_class_attr_load_alone=lambda o, name, receiver, fallback: slot[0],
        py_instance_getattr=lambda o, name: calls.append(name),
    )
    load_functions(RUNTIME / "py_obj_ops_dispatch.py", ["py_obj_getattr_maybe"], namespace,
                   local_helpers=False)
    probe = namespace["py_obj_getattr_maybe"]
    assert probe(slot, "field") == "current"
    slot[0] = None
    assert probe(slot, "field") is None
    assert probe(slot, "field") is None
    slot[0] = "new"
    assert probe(slot, "field") == "new"
    assert calls == ["field", "field"]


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


class Box:
    def __init__(self, value):
        self.value = value


class Derived(str):
    @property
    def token(self):
        print("token")
        return 1


def check(value, names):
    for name in names:
        print(name, hasattr(value, name), hasattr(value, name))


def compared(value, expected):
    # A test gives a machine bool, also as an operand in a condition.
    found = []
    if expected == hasattr(value, "real"):
        found.append("equal")
    if hasattr(value, "real") != expected:
        found.append("not equal")
    if hasattr(value, "real") == hasattr(value, "find"):
        found.append("both")
    if not hasattr(value, "real") == bool(expected) or bool(expected) < hasattr(value, "real"):
        found.append("less")
    while expected != hasattr(value, "real"):
        expected = not expected
        found.append("turned")
    if expected == setattr(Box(1), "value", 2) or expected == delattr(Box(1), "value"):
        found.append("None")
    return found


def main():
    for value in (1, "text"):
        for expected in (True, False, 1, 0, 2.5, None, "text"):
            print(compared(value, expected))
    for value in (1, 2 ** 90, False, 2.0, "text"):
        check(value, ("__class__", "__index__", "__str__", "__doc__", "bit_length", "find", "absent"))
    print(hasattr(1, "bit_length\x00tail"), hasattr("text", "find\x00"))
    print(getattr(1, "missing", -1), hasattr(1, "missing"), getattr(1, "missing", -2))
    print(hasattr(1, "real"), getattr(3, "real", -1))
    check(Derived("str"), ("token",))
    box = Box(3)
    other = Box(None)
    check(box, ("value",))
    del box.value
    check(box, ("value",))
    check(other, ("value",))
    spelling = "".join(("va", "lue"))
    check(box, (spelling, "other", spelling))
    for public in ((), (None,), False, 0):
        box.value = public
        check(box, (spelling, "value"))
        del box.value
        check(box, ("value",))
    box.value = "bound"
    check(box, ("value",))
    print(getattr(box, "value", None))
    del box.value
    check(box, ("value",))
    Box.value = None
    check(box, ("value",))
    del Box.value
    check(box, ("value",))
    box.__dict__["value"] = None
    check(box, ("value",))
    del box.__dict__["value"]
    check(box, ("value",))
    Box.value = property(lambda self: print("recomputed"))
    check(box, ("value",))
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
