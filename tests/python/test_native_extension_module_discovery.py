"""The modules a program needs because a native extension names them."""
import struct
import zlib

import pytest

from pcc.frontends.python import pipeline_dependency_closure as closure


def _packed_table(*names):
    """The string table of a Cython 3.2 module: one zlib stream and an array
    of the string lengths."""
    entries = [name.encode() for name in ("__name__",) + names]
    lengths = b"".join(struct.pack("<I", len(entry)) for entry in entries)
    return b"\xff" * 8 + lengths + b"\xff" * 8 + zlib.compress(b"".join(entries), 9) + b"\xff" * 4


@pytest.fixture
def site(tmp_path, monkeypatch):
    root = tmp_path / "site"
    (root / "pkg" / "sub").mkdir(parents=True)
    (root / "pkg" / "__init__.py").write_text("")
    (root / "pkg" / "sub" / "__init__.py").write_text("")
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(root))
    return root


def _modules(source, name):
    sources, names = [str(source)], [name]
    closure._expand_native_extension_module_object_ports(sources, names, {name: str(source)})
    return names[1:]


def test_packed_string_table_is_split_by_its_lengths():
    data = b"\x01\x02\x03\x04" * 5 + _packed_table("secrets", "ordered", "collections.abc")
    assert closure._packed_string_table_names(data) == ["__name__", "secrets", "ordered", "collections.abc"]
    assert closure._packed_string_table_names(zlib.compress(b"__name__secrets", 9)) == []
    assert closure._packed_string_table_names(data[:-12]) == []


def test_packed_names_bring_in_the_compiled_modules(site):
    (site / "pkg" / "_native.so").write_bytes(_packed_table("secrets", "ordered"))
    source = site / "pkg" / "user.py"
    source.write_text("import pkg._native\n")
    assert "secrets" in _modules(source, "pkg.user")


def test_extension_passes_share_imports_only_within_one_discovery(site, monkeypatch):
    """Import statements at module scope and deferred function imports are separate questions."""
    from pcc.frontends.python import module_lookup, program_annotations, py_lift

    (site / "pkg" / "_native.so").write_bytes(_packed_table("secrets"))
    path = site / "pkg" / "user.py"
    path.write_text("import pkg._native\nimport os\ndef later():\n    import decimal\n")
    source = str(path)
    calls = []
    lift = py_lift.parse_and_lift

    def observe(text, filename, *args, **kwargs):
        if filename == source:
            calls.append(filename)
        return lift(text, filename, *args, **kwargs)

    monkeypatch.setattr(py_lift, "parse_and_lift", observe)
    assert module_lookup.hold()
    previous = program_annotations.set_program_reads_annotations(False)
    try:
        assert "secrets" in _modules(path, "pkg.user")
        assert "secrets" in _modules(path, "pkg.user")
        eager = closure._stdlib_absolute_imports_in(source)
        assert "os" in eager and "decimal" not in eager
        eager.clear()
        assert "os" in closure._stdlib_absolute_imports_in(source)
        assert len(calls) == 1
        assert "decimal" in closure._stdlib_absolute_imports_in(source, include_function_bodies=True)
        assert len(calls) == 2
        program_annotations.set_program_reads_annotations(True)
        assert "os" in closure._stdlib_absolute_imports_in(source)
        assert len(calls) == 3
        module_lookup.forget()
        path.write_text("import statistics\n")
        assert closure._stdlib_absolute_imports_in(source) == ["statistics"]
        assert len(calls) == 4
    finally:
        program_annotations.set_program_reads_annotations(previous)
        module_lookup.release()
    path.write_text("import csv\n")
    assert closure._stdlib_absolute_imports_in(source) == ["csv"]
    assert len(calls) == 5


@pytest.mark.parametrize(("where", "name", "text"), [
    ("pkg/user.py", "pkg.user", "from . import _native\n"),
    ("pkg/user.py", "pkg.user", "from ._native import value\n"),
    ("pkg/__init__.py", "pkg", "from ._native import value\n"),
    ("pkg/sub/user.py", "pkg.sub.user", "from .. import _native\n"),
    ("pkg/sub/__init__.py", "pkg.sub", "from .._native import value\n"),
])
def test_relative_import_finds_the_extension(site, where, name, text):
    extension = site / "pkg" / "_native.so"
    extension.write_bytes(b"")
    source = site / where
    source.write_text(text)
    assert closure._source_pcc_native_extension_paths(str(source), name) == [str(extension)]
    assert closure._source_pcc_native_extension_paths(str(source)) == []


def test_relative_import_above_the_top_package_names_nothing(site):
    (site / "_native.so").write_bytes(b"")
    source = site / "pkg" / "user.py"
    source.write_text("from .. import _native\n")
    assert closure._source_pcc_native_extension_paths(str(source), "pkg.user") == []


def test_extension_named_only_by_another_extension_is_scanned(site):
    (site / "pkg" / "_first.so").write_bytes(b"\0pkg._second\0abc\0")
    (site / "pkg" / "_second.so").write_bytes(b"\0pkg._first\0secrets\0")
    source = site / "pkg" / "user.py"
    source.write_text("import pkg._first\n")
    modules = _modules(source, "pkg.user")
    assert "secrets" in modules
    assert "abc" not in modules


def test_a_word_of_a_message_is_not_a_module(site):
    (site / "pkg" / "_native.so").write_bytes(b"\0no secrets here\0")
    source = site / "pkg" / "user.py"
    source.write_text("import pkg._native\n")
    assert "secrets" not in _modules(source, "pkg.user")
