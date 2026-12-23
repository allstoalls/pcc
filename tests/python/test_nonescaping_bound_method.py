"""Immediate ordinary bound calls avoid materializing a method object.

The external plain class is independent of the adverse class hierarchy:
its loaded route must retain the generic fallback, while a class with an
attribute hook and a call with argument callbacks keep the original path.
The native oracle covers result sinks, binder errors, lookup ordering,
descriptor/shadow mutation, finalizers, and escaping weakref semantics.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python_multi

PROVIDER = '''import gc

events = []

class Base:
    def __init__(self, value: str):
        self.value = value

    def read(self, key: str, default=None):
        return self.value + ":" + key

    def number(self, value: int) -> int:
        return value + 7

    @classmethod
    def class_value(cls, value: str):
        return "class:" + value

    @staticmethod
    def static_value(value: str):
        return "static:" + value

def independent(value: str, default=None):
    return "independent:" + value

class PropertyChild(Base):
    @property
    def read(self):
        events.append("property")
        return independent

class HookChild(Base):
    def __getattribute__(self, name):
        if name == "read":
            events.append("hook")
            return independent
        return object.__getattribute__(self, name)

class TempProperty(Base):
    @property
    def read(self):
        events.append("temp-property")
        return independent
    def __del__(self):
        events.append("temp-del")

class Plain:
    def __init__(self, value: str):
        self.value = value

    def keep(self, first, second=42):
        gc.collect()
        return [first is second, second]

    def fail(self, value):
        events.append(value)
        raise ValueError("body")

    def read(self, key: str, default=None):
        return self.value + ":" + key

    def number(self, value: int) -> int:
        return value + 7

class PlainProperty(Plain):
    @property
    def read(self):
        events.append("plain-property")
        return independent
'''

SEMANTIC_PROGRAM = '''import gc
import json
from provider import Base, PropertyChild, HookChild, TempProperty, independent, events, Plain, PlainProperty

def box(obj: Base, name: str):
    return [obj.read(name, "fallback")][0]

def scalar(obj: Base, value: int) -> int:
    return obj.number(value) + 1

def wrong(obj: Base):
    try:
        return obj.read()
    except TypeError as exc:
        return str(exc)

def shadow(obj: Base, value: str):
    obj.read = independent
    return obj.read(value)

def callback(obj: Base):
    events.append("argument")
    obj.read = independent
    return "arg"

def mutation(obj: Base):
    return obj.read(callback(obj))

def temporary() -> Base:
    return TempProperty("temp")

def make_arg():
    events.append("arg-created")
    return "x"

def temp_boundary():
    return temporary().read(make_arg())

def classes(obj: Base):
    return [obj.class_value("x"), obj.static_value("y")]

def escaping(obj: Base):
    a = obj.read
    b = obj.read
    return [a is b, a("escape"), b("escape")]

def fail_before_arg(obj: Base):
    try:
        obj.missing(make_arg())
    except AttributeError as exc:
        return str(exc)

def unbound(obj: Base, condition: bool):
    if condition:
        value = "present"
    try:
        return obj.read(value)
    except UnboundLocalError as exc:
        return str(exc)

def plain_box(obj: Plain, name: str):
    return [obj.read(name, "fallback")][0]

def plain_scalar(obj: Plain, value: int) -> int:
    return obj.number(value) + 1

def plain_wrong(obj: Plain):
    try:
        return obj.read()
    except TypeError as exc:
        return str(exc)

def plain_shadow(obj: Plain, value: str):
    obj.read = independent
    return obj.read(value)

def plain_mutation(obj: Plain):
    return obj.read(callback(obj))

def rebind(obj, value):
    obj.keep = independent
    gc.collect()
    return value

def snapshot_alias(obj: Plain, value):
    return obj.keep(rebind(obj, value), value)

def snapshot_default(obj: Plain, value):
    return obj.keep(rebind(obj, value))

def snapshot_error(obj: Plain, value):
    return obj.fail(value + 1)

def plain_unbound(obj: Plain, condition: bool):
    if condition:
        value = "present"
    try:
        return obj.read(value)
    except UnboundLocalError as exc:
        return str(exc)

def main():
    base = Base("base")
    out = [box(base, "warm"), box(base, "again"), scalar(base, 2), wrong(base)]
    out.append(box(PropertyChild("prop"), "p"))
    out.append(box(HookChild("hook"), "h"))
    out.append(classes(base))
    out.append(escaping(base))
    out.append(shadow(Base("shadow"), "s"))
    out.append(mutation(Base("mut")))
    out.append(temp_boundary())
    out.append(fail_before_arg(base))
    out.append(unbound(base, False))
    out.append(unbound(base, True))
    plain = Plain("plain")
    out.append([plain_box(plain, "warm"), plain_box(plain, "again"), plain_scalar(plain, 2), plain_wrong(plain)])
    out.append(plain_box(PlainProperty("property"), "p"))
    out.append(plain_shadow(Plain("shadow"), "s"))
    out.append(plain_mutation(Plain("mut")))
    saved = Plain("lookup")
    out.append(snapshot_alias(saved, [7]))
    out.append(saved.keep("after"))
    out.append(snapshot_default(Plain("default"), 4))
    try:
        snapshot_error(Plain("once"), 11)
    except ValueError as exc:
        out.append(str(exc))
    out.append([plain_unbound(plain, False), plain_unbound(plain, True)])
    gc.collect()
    out.append(events)
    print(json.dumps(out, sort_keys=True))

if __name__ == "__main__":
    main()
'''

WEAKREF_PROVIDER = '''events = []

class Base:
    def __init__(self, value: str):
        self.value = value

    def read(self, key: str, default=None):
        return self.value + ":" + key

    def number(self, value: int) -> int:
        return value + 7

    @classmethod
    def class_value(cls, value: str):
        return "class:" + value

    @staticmethod
    def static_value(value: str):
        return "static:" + value

def independent(value: str, default=None):
    return "independent:" + value

class PropertyChild(Base):
    @property
    def read(self):
        events.append("property")
        return independent

class HookChild(Base):
    def __getattribute__(self, name):
        if name == "read":
            events.append("hook")
            return independent
        return object.__getattribute__(self, name)

class TempProperty(Base):
    @property
    def read(self):
        events.append("temp-property")
        return independent
    def __del__(self):
        events.append("temp-del")
'''

WEAKREF_PROGRAM = '''import gc
import weakref
from provider import Base

def main():
    owner = Base("weak")
    a = owner.read
    b = owner.read
    ref = weakref.ref(a)
    print(a is b, ref() is a, a("x"), b("y"))
    del a
    gc.collect()
    print(ref() is None, b("z"))

if __name__ == "__main__":
    main()
'''

def _sources(directory, provider, program):
    entry = directory / "entry.py"
    owner = directory / "provider.py"
    entry.write_text(program, encoding="utf-8")
    owner.write_text(provider, encoding="utf-8")
    return [str(entry), str(owner)]


def _body(text, name):
    match = re.search(
        r"^define[^\n]*@user_entry_" + name + r"\([^\n]*\{\n(.*?)^\}",
        text, re.M | re.S,
    )
    assert match is not None, name
    return match[1]


def _calls(body, helper):
    return len(re.findall(r"\bcall\b[^\n]*@" + helper + r"\(", body))


def _rooted_calls(body):
    """The calls through a rooted callable slot, whatever carries the arguments."""
    return _calls(body, "py_obj_call_(?:slots|value_roots|vector_borrowed_roots)")


def test_nonescaping_bound_method_keeps_loaded_and_fallback_paths(tmp_path):
    sources = _sources(tmp_path, PROVIDER, SEMANTIC_PROGRAM)
    output = tmp_path / "fixture.ll"
    compile_python_multi(
        sources, str(output), entry_module="entry", module_names=["entry", "provider"],
        ir_scaffold_mode="on", backend="self", emit_llvm_only=True,
        target_triple="x86_64-unknown-linux-gnu",
    )
    text = output.read_text(encoding="utf-8")
    assert "strict.nolib.stub" not in text
    assert not re.search(r"\bcall\b[^\n]*@py_cpy_", text)
    # The sink, binder error, shadowed and unbound-local shapes load the
    # method and bind nothing. One entry calls it from its operands' roots,
    # whether or not a receiver came with it; without operands the call has
    # an arm for each.
    for name in ("plain_box", "plain_shadow", "plain_unbound"):
        body = _body(text, name)
        assert _calls(body, "py_obj_load_method") == 1, name
        assert _calls(body, "py_obj_call_vector_borrowed_roots") == 1, name
        assert _rooted_calls(body) == 1, name
        assert _calls(body, "py_obj_getattr") == 0, name
    body = _body(text, "plain_wrong")
    assert ".loaded.invoke" in body
    assert _calls(body, "py_obj_load_method") == 1
    assert _calls(body, "py_obj_call_method") == 1
    assert _rooted_calls(body) == 1
    assert _calls(body, "py_obj_getattr") == 0
    for name in ("box", "scalar", "wrong", "shadow", "mutation", "temp_boundary", "unbound"):
        body = _body(text, name)
        assert ".loaded.invoke" not in body and ".intercepted." in body, name
        assert _calls(body, "py_obj_getattr") and _rooted_calls(body), name
    body = _body(text, "plain_mutation")
    # Complex argument evaluation requires the lookup-time captures snapshot,
    # not the ordinary loaded route. Runtime falls back to a bound object if
    # the live function does not have an exact prepared capture-free signature.
    assert ".loaded.invoke" in body
    assert _calls(body, "py_obj_load_method_snapshot") == 1
    assert _calls(body, "py_obj_call_method_snapshot") == 1
    assert _rooted_calls(body) == 1
    assert _calls(body, "py_obj_getattr") == 0
    for name in ("snapshot_alias", "snapshot_default"):
        body = _body(text, name)
        assert _calls(body, "py_obj_load_method_snapshot") == 1, name
        assert _calls(body, "py_obj_call_method_snapshot") == 1, name
    # No subclass overrides ``number`` or ``fail``: the hinted body is called
    # when the live method is that one, and any other receiver takes the call
    # an unannotated receiver takes. Neither arm builds a bound method.
    for name, method in (("plain_scalar", "number"), ("snapshot_error", "fail")):
        body = _body(text, name)
        assert _calls(body, "py_obj_method_has_native_entry") == 1, name
        assert _calls(body, "user_provider_Plain_" + method) == 1, name
        assert _calls(body, "py_obj_load_method") == 1, name
        assert _calls(body, "py_obj_getattr") == 0, name
    for name in ("classes", "escaping"):
        body = _body(text, name)
        assert ".loaded.invoke" not in body, name
        assert _calls(body, "py_obj_getattr") and _rooted_calls(body), name


@pytest.mark.integration
@pytest.mark.parametrize("provider, program", [(PROVIDER, SEMANTIC_PROGRAM), (WEAKREF_PROVIDER, WEAKREF_PROGRAM)], ids=["semantic", "weakref"])
def test_nonescaping_bound_method_native_parity(tmp_path, threaded_pcc_runtime_archive, provider, program):
    entry, _owner = _sources(tmp_path, provider, program)
    reference = subprocess.run([sys.executable, entry], capture_output=True, timeout=30)
    assert reference.returncode == 0 and reference.stderr == b"", reference.stderr
    native = tmp_path / "native"
    env = dict(os.environ, PCC_RUNTIME_ARCHIVE=str(threaded_pcc_runtime_archive),
               PCC_NO_AUTO_PCC1="1", PCC_TEST_NO_NATIVE_PROVISIONING="1")
    built = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend", "self", "--ir-scaffold", "on", entry, "-o", str(native)],
        env=env, capture_output=True, timeout=120,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    actual = subprocess.run([str(native)], env=env, capture_output=True, timeout=30)
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, reference.stdout, b"")
