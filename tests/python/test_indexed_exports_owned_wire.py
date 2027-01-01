"""Indexed export readers consume private JSON dictionaries without copying."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python import pipeline_exports as exports


def _rows():
    return [
        ("D", {"Base": ["dep", "Child"]}),
        ("F", [["root", {"name": "entry"}]]),
        ("P", {"root": ["dep"], "contextual": ["dep"]}),
        ("C", ["contextual"]),
        ("H", {"dep": {"extra": {"kind": "constant", "value": 7}},
               "host": {"provided": {"kind": "constant", "value": 8}}}),
        ("M\troot", {"entry": {"kind": "function", "args": [
            {"name": "value", "annotation": ["int", 64, True],
             "default": {exports._EXPORT_DEFAULT_WIRE_KEY: "int", "value": 23}},
        ]}}),
        ("M\tdep", {"Child": {"kind": "class", "field_names": ["value"]}}),
        ("M\tcontextual", {"context": {"kind": "constant", "value": 6}}),
        ("M\thost", {"unselected": {"kind": "constant", "value": 9}}),
        ("M\tunused", {"unused": {"kind": "constant", "value": 10}}),
    ]


def _document(rows):
    return exports._NATIVE_EXPORT_INDEXED_SCHEMA + "\n" + "".join(
        tag + "\t" + json.dumps(value) + "\n" for tag, value in rows
    )


@pytest.mark.parametrize("count", (4, 16, 64))
def test_scalar_exports_preserve_reference_order_without_recursive_dispatch(monkeypatch, count):
    # References can be keys, string values or list elements. A decoded
    # default is opaque even if the literal spells a module name.
    value = {
        "key": {"ref": "by_value", "numbers": list(range(count))},
        "items": ["by_item", "key", {"another": "by_value"}, None, False],
        "default": {exports._EXPORT_DEFAULT_WIRE_KEY: "str", "value": "hidden"},
    }
    known = {"hidden", "key", "by_value", "by_item", "another"}
    expected = exports._native_export_from_wire(value)
    visits = []
    convert = exports._native_export_from_owned_wire_collect_refs

    def observe(node, *args):
        visits.append(type(node))
        return convert(node, *args)

    monkeypatch.setattr(exports, "_native_export_from_owned_wire_collect_refs", observe)
    refs = []
    result = observe(value, known, set(), refs)
    assert result is value and result == expected
    assert refs == ["key", "by_value", "by_item", "another"]
    assert visits == [dict, dict, list, list, dict, dict]


def test_private_export_json_decline_and_operational_error(monkeypatch):
    fallback = []
    loads = json.loads
    wire = exports._pipeline_ast_wire
    monkeypatch.setattr(exports.json, "loads", lambda text: fallback.append(text) or loads(text))
    owned = {"v": [False, None]}
    monkeypatch.setattr(wire, "_try_owned_json_object", lambda text: owned)
    assert exports._load_export_json('{"v":[false,null]}') is owned
    assert not fallback
    monkeypatch.setattr(wire, "_try_owned_json_object", lambda text: None)
    for text in ('{"i":12345678901234567890123}', '{"f":1.25}', '[1,2]', '{"x":"雪"}'):
        assert exports._load_export_json(text) == loads(text)
        assert fallback[-1] is text
    with pytest.raises(json.JSONDecodeError):
        exports._load_export_json('{"bad":}')

    def fail(text):
        raise MemoryError("private parser")

    monkeypatch.setattr(wire, "_try_owned_json_object", fail)
    with pytest.raises(MemoryError, match="private parser"):
        exports._load_export_json('{}')
    assert fallback[-1] == '{"bad":}'


@pytest.mark.parametrize("root", ["", "root", "contextual"])
def test_indexed_reader_reuses_each_selected_json_dictionary(monkeypatch, root):
    rows = _rows()
    text = _document(rows)
    with monkeypatch.context() as borrowed:
        borrowed.setattr(exports, "_native_export_from_owned_wire", exports._native_export_from_wire)
        expected = exports._read_indexed_native_exports_wire(text, root)

    original_loads = json.loads
    captured = {}

    def load_private_row(document):
        value = original_loads(document)
        captured[document] = value
        return value

    monkeypatch.setattr(exports.json, "loads", load_private_row)
    actual = exports._read_indexed_native_exports_wire(text, root)
    assert actual == expected
    native, derived, uses = actual
    raw = {tag: json.dumps(value) for tag, value in rows}
    assert derived is captured[raw["D"]]
    assert uses[0][1] is captured[raw["F"]][0][1]
    selected = (
        ("root", "dep", "contextual", "host", "unused") if not root
        else ("root", "dep") if root == "root"
        else ("dep", "contextual", "host")
    )
    assert tuple(native) == selected
    for name in selected:
        if root == "contextual" and name == "host":
            assert native[name] is captured[raw["H"]]["host"]
        else:
            assert native[name] is captured[raw["M\t" + name]]
    if root:
        assert raw["M\tunused"] not in captured
    if root != "contextual":
        assert raw["H"] not in captured
    else:
        assert native["dep"]["extra"] is captured[raw["H"]]["dep"]["extra"]
        assert "unselected" not in native["host"]
    if not root or root == "root":
        default = native["root"]["entry"]["args"][0]["default"]
        assert exports._export_default_to_wire(default) == {
            exports._EXPORT_DEFAULT_WIRE_KEY: "int", "value": 23,
        }
        assert isinstance(native["root"]["entry"]["args"], tuple)


@pytest.fixture
def placed_file(tmp_path):
    """An exports file with an index, as a compile writes it."""
    rows = dict(_rows())
    modules = {tag[2:]: exports._native_export_from_owned_wire(value)
               for tag, value in rows.items() if tag.startswith("M\t")}
    path = str(tmp_path / "exports.json")
    exports._write_indexed_native_exports_wire(
        path, modules, rows["D"], tuple(rows["F"]), rows["P"], tuple(rows["C"]), rows["H"],
    )
    yield path
    exports.share_native_exports("")


def _comparable(view):
    return json.dumps(exports._native_export_to_wire(view[0]), sort_keys=True), view[1:]


@pytest.mark.parametrize("root", ["root", "contextual", "unused"])
def test_a_shared_file_gives_every_module_the_view_of_its_own_reader(placed_file, monkeypatch, root):
    expected = _comparable(exports._read_native_exports_wire_for_module(placed_file, root))
    exports.share_native_exports(placed_file)
    decoded = []
    read = exports._load_export_json
    monkeypatch.setattr(exports, "_load_export_json", lambda text: decoded.append(text) or read(text))
    view = exports._read_native_exports_wire_for_module(placed_file, root)
    assert _comparable(view) == expected
    assert not [text for text in decoded if '"kind"' in text and '"provided"' not in text], "a module was decoded again"
    # What one reader changes in its view does not reach the next one.
    for module in view[0].values():
        module["added"] = {"kind": "constant", "value": 11}
    assert _comparable(exports._read_native_exports_wire_for_module(placed_file, root)) == expected


def test_a_shared_file_is_not_used_for_a_file_written_later(placed_file):
    exports.share_native_exports(placed_file)
    os.remove(placed_file)
    exports._write_indexed_native_exports_wire(
        placed_file, {"root": {"other": {"kind": "constant", "value": 12}}}, {}, (), {}, (), {},
    )
    assert list(exports._read_native_exports_wire_for_module(placed_file, "root")[0]["root"]) == ["other"]


@pytest.mark.parametrize("root", ["", "root", "contextual"])
@pytest.mark.parametrize("tag,bad_value", [
    ("D", []), ("F", {}), ("P", []), ("C", {}),
    ("H", []), ("M\troot", []), ("M\tdep", []),
    ("M\troot", {"bad": {exports._EXPORT_DEFAULT_WIRE_KEY: "int", "value": "invalid"}}),
    ("M\tdep", {"bad": {exports._EXPORT_DEFAULT_WIRE_KEY: "bytes", "value": [256]}}),
])
def test_owned_indexed_errors_and_lazy_validation_match_borrowed_decoder(
    monkeypatch, root, tag, bad_value,
):
    text = _document([(name, bad_value if name == tag else value) for name, value in _rows()])

    def outcome():
        try:
            return ("value", exports._read_indexed_native_exports_wire(text, root))
        except Exception as exc:
            cause = exc.__cause__
            return ("error", type(exc), str(exc), type(cause), str(cause))

    with monkeypatch.context() as borrowed:
        borrowed.setattr(exports, "_native_export_from_owned_wire", exports._native_export_from_wire)
        expected = outcome()
    assert outcome() == expected


@pytest.mark.parametrize("metadata_tag", ["D", "F", "P", "C", "H"])
@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("error_type", [MemoryError, RecursionError, ValueError])
def test_indexed_metadata_conversion_failure_preserves_destination(
    tmp_path, monkeypatch, metadata_tag, existing, error_type,
):
    # The existing writer converts all metadata before opening the output.
    # This protects that boundary only; later M writes are not atomic.
    output = tmp_path / "exports.indexed"
    previous = b"previous complete export\n"
    if existing:
        output.write_bytes(previous)
    error = error_type("metadata conversion failed: " + metadata_tag)
    original_convert = exports._native_export_to_wire
    tags = ("D", "F", "P", "C", "H")
    converted_tags = []
    depth = 0

    def fail_selected_conversion(value):
        nonlocal depth
        if depth == 0:
            tag = tags[len(converted_tags)]
            converted_tags.append(tag)
            if tag == metadata_tag:
                raise error
        depth += 1
        try:
            return original_convert(value)
        finally:
            depth -= 1

    monkeypatch.setattr(exports, "_native_export_to_wire", fail_selected_conversion)
    with pytest.raises(error_type) as caught:
        exports._write_native_exports_wire(
            str(output), {"root": {}}, {}, module_dependencies={"root": ()},
        )
    assert caught.value is error
    assert converted_tags == list(tags[:tags.index(metadata_tag) + 1])
    if existing:
        assert output.read_bytes() == previous
    else:
        assert not output.exists()


_NATIVE_PROGRAM = '''import json
import sys
import gc
from pcc.frontends.python.pipeline_exports import (
    _load_export_json,
    _native_export_from_owned_wire, _native_export_from_wire,
    _read_native_exports_wire, _read_native_exports_wire_for_module,
    _write_native_exports_wire,
)

def main():
    for text in ('{"float":1.25}', '{"big":4611686018427387905}',
                 '{"list":[true,null,"abc",{"v":-123}]}', '[false,42]'):
        assert _load_export_json(text) == json.loads(text)
    private = json.loads('{"nested": {"items": [1, {"value": 23}]}}')
    nested = private["nested"]
    leaf = nested["items"][1]
    consumed = _native_export_from_owned_wire(private)
    assert consumed is private
    assert consumed["nested"] is nested
    assert consumed["nested"]["items"][1] is leaf
    assert consumed["nested"]["items"] == (1, {"value": 23})
    shared = {"nested": {"items": [1, 2]}}
    copied = _native_export_from_wire(shared)
    assert copied is not shared
    assert copied["nested"] is not shared["nested"]
    assert isinstance(shared["nested"]["items"], list)
    native = {
        "root": {"entry": {"kind": "function", "param_types": (("int", 64, True),)}},
        "dep": {"Child": {"kind": "class", "field_names": ("value",)}},
        "unused": {"unused": {"kind": "constant", "value": 17}},
    }
    derived = {"Base": ("dep", "Child")}
    path = sys.argv[1]
    _write_native_exports_wire(
        path, native, derived, (("root", "entry"),),
        module_dependencies={"root": ("dep",)},
    )
    with open(path, "r", encoding="utf-8") as stream:
        assert stream.read().startswith("pcc.frontends.python.native_exports.indexed.v3\\n")
    count = 0
    while count < 8:
        full, classes, uses = _read_native_exports_wire(path, True)
        assert full == native
        assert classes == derived
        assert uses == (("root", "entry"),)
        selected, classes, view, indexed = _read_native_exports_wire_for_module(path, "root")
        assert indexed
        assert tuple(selected) == ("root", "dep")
        assert selected["dep"] == native["dep"]
        assert classes == derived
        assert view is None
        gc.collect()
        assert selected["root"]["entry"]["param_types"] == (("int", 64, True),)
        count += 1
    print("INDEXED_EXPORT_OWNERS_OK")

main()
'''


@pytest.mark.integration
def test_native_indexed_export_lifecycle_all_collectors(
    tmp_path, monkeypatch, pcc_runtime_archive, python_program_compiler,
):
    # A scratch entry point cannot implicitly import arbitrary compiler
    # internals. Admit this repository's exact source graph explicitly.
    repo = str(Path(__file__).resolve().parents[2])
    monkeypatch.setenv("PCC_PACKAGE_SITE", repo)
    monkeypatch.setenv("PYTHONPATH", repo, prepend=os.pathsep)
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    source = tmp_path / "indexed_export_owners.py"
    source.write_text(_NATIVE_PROGRAM, encoding="utf-8")
    reference_path = tmp_path / "reference.indexed"
    reference = subprocess.run(
        [sys.executable, str(source), str(reference_path)],
        capture_output=True, text=True, timeout=30,
    )
    assert reference.returncode == 0, reference.stdout + reference.stderr
    assert reference.stdout == "INDEXED_EXPORT_OWNERS_OK\n"
    binary = tmp_path / "indexed_export_owners"
    python_program_compiler(
        str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive),
    )
    output = tmp_path / ("gc0.indexed")
    result = subprocess.run(
        [str(binary), str(output)], env=dict(os.environ),
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert result.stdout == reference.stdout
    assert result.stderr == ""
    assert output.read_bytes() == reference_path.read_bytes()
