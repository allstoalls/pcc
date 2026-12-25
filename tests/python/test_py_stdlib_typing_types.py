from __future__ import annotations

from pcc.stdlib import types as ty  # typing: test_typing_module.py


def test_types_simple_namespace_and_module_type():
    ns = ty.SimpleNamespace(a=1, b="x")
    assert ns.a == 1
    assert ns.b == "x"
    assert "a=1" in repr(ns)

    mod = ty.ModuleType("demo", "doc")
    assert mod.__name__ == "demo"
    assert mod.__doc__ == "doc"
    assert "demo" in repr(mod)


def test_types_mapping_proxy_is_read_only_view():
    data = {"a": 1}
    proxy = ty.MappingProxyType(data)
    assert proxy["a"] == 1
    assert "a" in proxy
    assert len(proxy) == 1
    data["b"] = 2
    assert proxy["b"] == 2
