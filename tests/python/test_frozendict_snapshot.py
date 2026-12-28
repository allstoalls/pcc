"""Run the owned frozendict and CPython's builtin against the same controls."""
import gc
import importlib
from pathlib import Path
import runpy
import threading
import weakref

import pytest


@pytest.fixture(params=["owned", "cpython"])
def freeze(request, monkeypatch):
    if request.param == "cpython":
        return frozendict
    # Only thread identity and the native builtin-type registration are
    # external. Keep the constructor, reads and error handling unchanged.
    entries = {
        "py_threading_get_ident": threading.get_ident,
        "py_frozendict_type_init": lambda cls: 0,
    }
    with monkeypatch.context() as patch:
        patch.setattr(importlib.import_module("pcc.extern"), "extern",
                      lambda name, arguments, result: entries[name])
        path = Path(__file__).resolve().parents[2] / "pcc/stdlib/_pcc_frozendict.py"
        return runpy.run_path(str(path))["frozendict"]


def test_each_snapshot_owns_its_entries(freeze):
    class Token:
        pass

    key, value = Token(), Token()
    key_ref, value_ref = weakref.ref(key), weakref.ref(value)
    source, keywords = {key: value}, {}
    first = freeze(source)
    second = freeze(source, **keywords)
    assert not keywords and first is not second
    assert freeze(first) is first and first.copy() is first
    original_hash = hash(first)
    source.clear()
    keywords["extra"] = 3
    del key, value, first
    gc.collect()
    assert key_ref() is not None and value_ref() is not None
    assert len(second) == 1 and second[key_ref()] is value_ref()
    assert hash(second) == original_hash
    with pytest.raises(TypeError):
        second[key_ref()] = 0
    del second
    gc.collect()
    assert key_ref() is value_ref() is None


def test_snapshot_keyword_order_and_subclass_lookup(freeze):
    class Child(freeze):
        def __missing__(self, key):
            return ("absent", key)

    source = {"a": 1, "b": 2}
    child = Child(source)
    merged = freeze(source, a=3, c=4)
    source["a"] = 9
    assert list(merged.items()) == [("a", 3), ("b", 2), ("c", 4)]
    assert child["a"] == 1 and child["x"] == ("absent", "x")
    assert type(freeze(child)) is freeze
    with pytest.raises(KeyError) as missing:
        merged["x"]
    assert missing.value.args == ("x",)
    with pytest.raises(TypeError):
        merged[[]]
