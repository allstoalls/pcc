"""A compile checks the runtime archive's contents again only after a change."""

import os
from pathlib import Path

import pytest

from pcc.frontends.python import owned_runtime_build as owned
from pcc.tools import runtime_archive_provenance as provenance
from tests.test_runtime_archive_consumers import _write_valid_runtime_archive


@pytest.fixture
def checked(tmp_path, monkeypatch):
    """A valid archive, and the checks of its contents made so far."""
    runtime = tmp_path / "runtime"
    archive = _write_valid_runtime_archive(runtime)
    checks = []
    verify = provenance.verify_runtime_archive_manifest

    def counted(path, **options):
        checks.append(path)
        return verify(path, **options)

    monkeypatch.setattr(provenance, "verify_runtime_archive_manifest", counted)
    monkeypatch.setattr(owned, "_SETTLED_NS", -(10 ** 12))
    return runtime, str(archive), checks


def _record(archive):
    return Path(archive + owned._VERIFIED_SUFFIX)


def test_unchanged_files_are_read_once(checked):
    runtime, archive, checks = checked
    manifest = owned._verified_manifest(archive, str(runtime))
    assert len(checks) == 1 and manifest["members"][0]["member"] == "cache_member.o"
    assert owned._verified_manifest(archive, str(runtime)) == manifest
    assert len(checks) == 1
    # Every file the check read, and those that decide what it answers.
    names = {Path(line.split("\t")[1]).name for line in _record(archive).read_text().split("\n")[1:-1]}
    assert names == {"libpy_runtime_pcc_py.a", "libpy_runtime_pcc_py.a.provenance.json",
                     "libpy_runtime_pcc_py.a.capi_syms", "cache_member.py",
                     "owned_runtime_build.py", "ar.py", "runtime_archive_provenance.py"}


@pytest.mark.parametrize("name", [
    "libpy_runtime_pcc_py.a", "libpy_runtime_pcc_py.a.provenance.json",
    "libpy_runtime_pcc_py.a.capi_syms", "py/cache_member.py",
])
def test_a_changed_file_is_checked_and_refused(checked, name):
    runtime, archive, checks = checked
    owned._verified_manifest(archive, str(runtime))
    path = runtime / name
    contents, state = path.read_bytes(), path.stat()
    # The same size and write time, as a careful edit could leave them. The
    # change time tells; Windows reports none, so there the write time moves.
    path.write_bytes(contents[:-2] + bytes([contents[-2] ^ 1]) + contents[-1:])
    os.utime(path, ns=(state.st_atime_ns, state.st_mtime_ns + (10**6 if os.name == "nt" else 0)))
    with pytest.raises((ValueError, KeyError)):
        owned._verified_manifest(archive, str(runtime))
    assert len(checks) == 2
    path.write_bytes(contents)
    if os.name == "nt":  # a clock tick is long enough to give the old write time again
        os.utime(path, ns=(state.st_atime_ns, state.st_mtime_ns + 2 * 10**6))
    owned._verified_manifest(archive, str(runtime))
    owned._verified_manifest(archive, str(runtime))
    assert len(checks) == 3


def test_a_missing_source_is_refused(checked):
    runtime, archive, checks = checked
    owned._verified_manifest(archive, str(runtime))
    (runtime / "py/cache_member.py").unlink()
    with pytest.raises(provenance.ProvenanceError, match="source file is missing"):
        owned._verified_manifest(archive, str(runtime))
    assert len(checks) == 2


@pytest.mark.parametrize("damage", [
    lambda text: "", lambda text: text[:-4], lambda text: "other" + text,
    lambda text: text.replace("\t", " "), lambda text: text.replace(",", ",1", 1),
])
def test_a_damaged_record_is_made_again(checked, damage):
    runtime, archive, checks = checked
    owned._verified_manifest(archive, str(runtime))
    record = _record(archive)
    whole = record.read_text()
    record.write_text(damage(whole))
    owned._verified_manifest(archive, str(runtime))
    assert len(checks) == 2 and record.read_text() == whole


def test_another_runtime_directory_is_checked_itself(checked, tmp_path):
    runtime, archive, checks = checked
    owned._verified_manifest(archive, str(runtime))
    other = tmp_path / "other"
    (other / "py").mkdir(parents=True)
    (other / "py/cache_member.py").write_text("def cache_member() -> int:\n    return 2\n")
    with pytest.raises(provenance.ProvenanceError, match="source does not match"):
        owned._verified_manifest(archive, str(other))
    assert len(checks) == 2


def test_files_written_just_now_are_not_recorded(checked, monkeypatch):
    runtime, archive, checks = checked
    monkeypatch.setattr(owned, "_SETTLED_NS", 2_000_000_000)
    for _attempt in range(2):
        owned._verified_manifest(archive, str(runtime))
    assert len(checks) == 2 and not _record(archive).exists()


# The user root, and a user of Windows, writes in such a directory too.
@pytest.mark.pcc_gate(probe=lambda: hasattr(os, "geteuid") and os.geteuid() != 0)
def test_a_directory_that_cannot_be_written_only_costs_the_check(checked):
    runtime, archive, checks = checked
    runtime.chmod(0o555)
    try:
        for _attempt in range(2):
            owned._verified_manifest(archive, str(runtime))
    finally:
        runtime.chmod(0o755)
    assert len(checks) == 2 and [path for path in runtime.iterdir() if ".verified" in path.name] == []


def test_fixture_inventory_uses_canonical_lf_and_rejects_crlf(checked):
    runtime, archive, checks = checked
    inventory = provenance.capi_inventory_path_for_archive(Path(archive))
    canonical = inventory.read_bytes()
    assert canonical == b"PyRuntime_CacheAnchor\n"
    accepted = owned._verified_manifest(archive, str(runtime))
    assert len(checks) == 1
    inventory.write_bytes(canonical.replace(b"\n", b"\r\n"))
    with pytest.raises(provenance.ProvenanceError, match="canonical newline-delimited"):
        owned._verified_manifest(archive, str(runtime))
    assert len(checks) == 2
    inventory.write_bytes(canonical)
    assert owned._verified_manifest(archive, str(runtime)) == accepted
    assert len(checks) == 3
