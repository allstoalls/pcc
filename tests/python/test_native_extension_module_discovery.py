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


def _lzss(text):
    """``text`` as Cython 3.3's LZSS code writes it: a byte of eight flags, a
    literal for a set one, else a reference of two or three bytes."""
    items, at = [], 0
    while at < len(text):
        for size in range(min(258, len(text) - at, at), 2, -1):
            start = text.rfind(text[at:at + size], 0, at)
            distance = at - start - size
            if start >= 0 and distance < 128 + (1 << 14):
                break
        else:
            items.append((1, text[at:at + 1]))
            at += 1
            continue
        if distance < 128:
            code = bytes((distance, size - 3))
        elif distance < 128 + 512 and size - 3 < 32:
            code = bytes((0x80 | distance - 128 & 0x7F, (distance - 128 & 0x180) >> 2 | size - 3))
        else:
            code = bytes((0x80 | distance - 128 & 0x7F, 0x80 | distance - 128 >> 7, size - 3))
        items.append((0, code))
        at += size
    out = b""
    for first in range(0, len(items), 8):
        group = items[first:first + 8]
        out += bytes((sum(flag << bit for bit, (flag, _) in enumerate(group)),)) + b"".join(code for _, code in group)
    return out


def _lzss_table(strings, raw):
    """The string table of a Cython 3.3 module, whose bytes have their own
    array of lengths, and the message of its decompressor."""
    lengths = [b"".join(struct.pack("<I", len(entry)) for entry in entries) for entries in (strings, raw)]
    return (b"\0" * 16 + lengths[1] + b"\xff" * 8 + lengths[0] + b"\xff" * 8 + _lzss(b"".join(strings + raw))
            + b"\xff" * 40 + b"LZSS string data decompression failed\0")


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


@pytest.mark.parametrize("prefix", ["", "_"])
def test_extension_implicit_frame_and_reload_dependencies(site, prefix):
    extension = site / "pkg" / "_native.so"
    extension.write_bytes((prefix + "PyImport_ReloadModule\0" + prefix + "PyEval_GetFrameBuiltins\0").encode())
    source = site / "pkg" / "user.py"
    source.write_text("from pkg import _native\n")
    names = _modules(source, "pkg.user")
    assert names.count("importlib") == names.count("builtins") == 1


def test_packed_string_table_is_split_by_its_lengths():
    data = b"\x01\x02\x03\x04" * 5 + _packed_table("secrets", "ordered", "collections.abc")
    assert closure._packed_string_table_names(data) == ["__name__", "secrets", "ordered", "collections.abc"]
    assert closure._packed_string_table_names(zlib.compress(b"__name__secrets", 9)) == []
    assert closure._packed_string_table_names(data[:-12]) == []


def test_lzss_string_table_gives_its_names():
    words = b"".join(b"%d " % (number * number) for number in range(400))
    strings = [b"", b"expected a number: ", words, words[:200], b"again: " + words[300:340], b"__main__", b"__name__",
               b"__test__", b"decimal", b"collections.abc", words[1500:1800]]
    data = _lzss_table(strings, [b"", b"\x80\x01" * 90])
    assert closure._packed_string_table_names(data)[:5] == ["__main__", "__name__", "__test__", "decimal", "collections.abc"]
    # The lengths have to put both names at the start of an entry.
    assert closure._packed_string_table_names(data.replace(struct.pack("<3I", 8, 8, 8), struct.pack("<3I", 8, 9, 7))) == []
    assert closure._packed_string_table_names(data[:-10]) == []


def test_lzss_string_table_can_start_with_a_reference_after_three_bytes():
    """uvloop's table starts with NUL, a line feed and indented words."""
    strings = [b"", b"\0", b"\n", b" ", b"        alive", b"        alive, closed", b"", b"__name__", b"__test__", b"_noop"]
    data = b"\x07\xff\x17\0" * 9 + _lzss_table(strings, [b"", b"\x80\x01" * 90])
    assert b"\x9f\0\n   \0\0" in data  # five literals, then a reference of three bytes
    assert closure._packed_string_table_names(data) == ["__name__", "__test__", "_noop"]


def test_modules_of_the_extension_s_own_package(site):
    """``from . import helper`` in an extension leaves the undotted name alone in its binary."""
    names = ("helper", "Helper", "other", "absent", "sub", "_native", "secrets", "__init__", "__main__")
    (site / "pkg" / "_native.so").write_bytes(_packed_table(*names))
    (site / "pkg" / "other.so").write_bytes(_packed_table("deeper"))
    (site / "pkg" / "helper.py").write_text("from . import used_by_helper\n")
    for name in ("used_by_helper", "deeper", "unnamed", "__main__"):
        (site / "pkg" / (name + ".py")).write_text("")
    source = site / "pkg" / "user.py"
    source.write_text("import pkg._native\n")
    found = _modules(source, "pkg.user")
    assert "secrets" in found
    assert sorted(name for name in found if name.startswith(("pkg", "helper", "__"))) == [
        "pkg.deeper", "pkg.helper", "pkg.sub", "pkg.used_by_helper"]


@pytest.mark.parametrize("symbol, found", ((b"_PyCapsule_Import", True), (b"_PyCapsule_New", False)))
def test_the_module_of_a_capsule_is_part_of_the_program(site, symbol, found):
    """``PyCapsule_Import("datetime.datetime_CAPI", 0)`` imports ``datetime``."""
    (site / "pkg" / "_native.so").write_bytes(
        b"\0datetime.datetime_CAPI\0pkg.sub.table\0see calendar.month\0" + symbol + b"\0")
    source = site / "pkg" / "user.py"
    source.write_text("import pkg._native\n")
    names = _modules(source, "pkg.user")
    assert ("datetime" in names, "pkg.sub" in names) == (found, found)
    assert "calendar" not in names


@pytest.mark.parametrize("table", (
    _packed_table("secrets", "ordered"),
    _lzss_table([b"", b"expected a number", b"__name__", b"__test__", b"ordered", b"secrets"], [b"", b"\x80"]),
), ids=("zlib", "lzss"))
def test_packed_names_bring_in_the_compiled_modules(site, table):
    (site / "pkg" / "_native.so").write_bytes(table)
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


def test_builtin_ports_that_the_sources_import(site):
    """Of the modules that the compiler lowers by name, an extension can look at those that the program imports."""
    (site / "pkg" / "_native.so").write_bytes(b"\0plain\0")
    source = site / "pkg" / "user.py"
    source.write_text(
        "from pkg import _native\n"
        "import json, \\\n    shlex as words\n"
        "from string.templatelib import Template\n"
        "class Holder:\n    import copy\n"
        "def later():\n    import inspect\n"
        "# import math\n"
        "gc = 'threading'\n"
    )
    names = _modules(source, "pkg.user")
    assert [name for name in names if name.split(".")[0] in closure._NATIVE_BUILTIN_IMPORTS] == ["shlex", "string.templatelib", "copy"]
    # A module that the program has already is not added again.
    sources, modules = [str(source)], ["pkg.user"]
    have = dict.fromkeys(["pkg.user", "shlex", "string", "copy"], str(source))
    closure._expand_native_extension_module_object_ports(sources, modules, have)
    assert modules[1:] == ["string.templatelib"]
