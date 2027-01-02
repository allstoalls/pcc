"""Class namespace writes cannot add unowned slots to imported payloads."""

import pytest

from pcc.frontends.python.pipeline_context import build_closed_world_context
from pcc.frontends.python.types import PyFrontendError
from tests.python.test_valueclass_constructor_argument_abi import _generate_modules


VALUE = """from __future__ import annotations
def valueclass(cls):
    return cls
@valueclass
class Pair:
    first: int
    second: int
"""


def test_user_defined_untyped_field_is_still_an_error(tmp_path, monkeypatch):
    with pytest.raises(PyFrontendError, match="Pair.label needs an explicit type annotation"):
        _generate_modules(tmp_path, monkeypatch, {"pcc.backend.values": VALUE + '    label = "pair"\n'})


def test_only_declared_value_fields_cross_a_module_boundary(tmp_path):
    path = tmp_path / "values.py"
    path.write_text(VALUE + METADATA)
    _, exports, _ = build_closed_world_context([str(path)], ["pcc.backend.values"])
    info = exports["pcc.backend.values"]["Pair"]
    assert info["valueclass"]
    assert info["field_names"] == ("first", "second")
    assert tuple(name for name, _ in info["field_types"]) == info["field_names"]


def test_imported_payload_copy_has_no_phantom_managed_leaf(tmp_path, monkeypatch):
    sources = {
        "pcc.backend.values": VALUE + METADATA,
        "pcc.backend.consumer": """from pcc.backend.values import Pair
def make() -> Pair:
    return Pair(3, 4)
def consume() -> int:
    pair: Pair = make()
    return pair.second
""",
    }
    exports, texts, _ = _generate_modules(tmp_path, monkeypatch, sources)
    assert exports["pcc.backend.values"]["Pair"]["field_names"] == ("first", "second")
    assert "pair.value.root." not in texts["pcc.backend.consumer"]


METADATA = """
def metadata():
    return Pair.__annotations__
"""
