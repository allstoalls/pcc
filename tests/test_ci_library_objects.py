"""One compiled library for the wheel and the test jobs of a CI run."""
from __future__ import annotations

import hashlib

import pytest

from pcc.frontends.python import library_objects
from pcc.tools import runtime_archive_provenance
from scripts import ci_library_objects

TARGET = "x86_64-unknown-linux-gnu"
SOURCES = "a" * 64


@pytest.fixture
def run(tmp_path, monkeypatch):
    """What a test job downloads: the library file, and the admitted pcc1."""
    monkeypatch.setattr(runtime_archive_provenance, "program_codegen_checksum", lambda _directory="": SOURCES)
    monkeypatch.setenv(library_objects.SETTING, "off")
    compiler = tmp_path / "pcc1"
    compiler.write_bytes(b"the pcc1 of this run")
    (tmp_path / "checkout").mkdir()

    def write(sources=SOURCES, native=compiler.read_bytes(), target=TARGET):
        library_objects.write_library(
            str(tmp_path / "library" / (TARGET + ".pcl")), target, sources,
            [hashlib.sha256(native).hexdigest()], [("ab12", "leaf.pcm", library_objects.pack(b"object"))])
        return ci_library_objects.install(tmp_path / "library", tmp_path / "checkout", TARGET, compiler)

    return write


def test_the_file_goes_where_both_compilers_look(run, tmp_path, monkeypatch):
    row = run()
    path = tmp_path / "checkout" / row["path"]
    assert row["path"] == f"pcc/runtime/library/{TARGET}.pcl"
    assert row["size"] == path.stat().st_size
    monkeypatch.setenv(library_objects.SETTING, str(path))
    library = library_objects.open_library(TARGET, SOURCES)
    assert library.read("ab12", "leaf.pcm") == b"object"


@pytest.mark.parametrize("change,refused", [
    ({"sources": "b" * 64}, "pcc0"), ({"native": b"another pcc1"}, "pcc1"),
    ({"target": "aarch64-unknown-linux-gnu"}, "pcc0 and pcc1"),
])
def test_a_file_that_pcc_would_silently_ignore_is_an_error(run, tmp_path, change, refused):
    with pytest.raises(ValueError, match=refused + "$"):
        run(**change)
    assert not (tmp_path / "checkout" / "pcc").exists()


def test_a_missing_or_a_second_file_is_refused(run, tmp_path):
    with pytest.raises(ValueError, match="has no library file"):
        ci_library_objects.install(tmp_path / "library", tmp_path / "checkout", TARGET, tmp_path / "pcc1")
    run()
    with pytest.raises(ValueError, match="refuse existing"):
        run()
