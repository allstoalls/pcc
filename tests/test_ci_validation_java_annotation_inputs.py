"""Source-only annotation prerequisite admission contracts, not JUnit results."""
import os
from pathlib import Path
import shutil

import pytest

from scripts import ci_java_annotation_inputs as inputs

ROOT = Path(__file__).resolve().parents[1]


def lock_only(tmp_path):
    lock = tmp_path / inputs.LOCK
    lock.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / inputs.LOCK, lock)
    return lock


def test_exact_existing_lock_and_no_packet_keeps_prerequisite_unavailable(tmp_path):
    rows = inputs.lock_entries(ROOT)
    assert len(rows) == 18
    assert sum(row["size"] for row in rows) == 275193
    assert {role: sum(row["kind"] == role for row in rows) for role in inputs.ROLES} == {
        "standard": 8, "declaration": 3, "inventory": 1, "license": 4, "notice": 2}
    env = {"PCC_JAVA_RAW_REFERENCE": "unchanged"}
    report = inputs.bind_java_annotation_inputs(tmp_path, env)
    assert report["annotation"]["status"] == "UNAVAILABLE"
    assert report["commons"]["status"] == "UNAVAILABLE"
    assert env == {"PCC_JAVA_RAW_REFERENCE": "unchanged"}


def test_modified_tracked_lock_cannot_admit_an_alternative_inventory(tmp_path):
    lock = lock_only(tmp_path)
    lock.write_bytes(lock.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="lock SHA256"):
        inputs.lock_entries(tmp_path)


@pytest.mark.parametrize("choice", ("", "missing", "partial", "extra"))
def test_explicit_invalid_packet_fails_instead_of_becoming_unavailable(tmp_path, choice):
    lock_only(tmp_path)
    packet = tmp_path / "packet"
    if choice in {"partial", "extra"}:
        packet.mkdir()
    if choice == "extra":
        (packet / "unlocked.java").write_text("not an admitted source")
    env = {inputs.ANNOTATION_ENV: "" if not choice else str(packet)}
    with pytest.raises((ValueError, FileNotFoundError)):
        inputs.bind_java_annotation_inputs(tmp_path, env)
    assert inputs.PRIMES_ENV not in env


def test_existing_default_packet_is_not_treated_as_missing_when_invalid(tmp_path):
    lock_only(tmp_path)
    (tmp_path / inputs.PACKET).mkdir(parents=True)
    with pytest.raises(ValueError, match="missing exact inputs"):
        inputs.bind_java_annotation_inputs(tmp_path, {})


def test_historical_transport_metadata_is_not_payload_or_source(tmp_path):
    packet = tmp_path / "packet"
    packet.mkdir()
    shutil.copyfile(ROOT / inputs.LOCK, packet / "packet-lock.json")
    with pytest.raises(ValueError, match="unpinned"):
        inputs.load_pinned_packet(packet, ROOT)


def test_bound_regular_read_rejects_large_or_directory_inputs(tmp_path):
    path = tmp_path / "file"
    path.write_bytes(b"abcd")
    assert inputs.regular_bytes(path, 4) == b"abcd"
    with pytest.raises(ValueError, match="bounded regular"):
        inputs.regular_bytes(path, 3)
    with pytest.raises(ValueError, match="bounded regular"):
        inputs.regular_bytes(tmp_path, 4)


@pytest.mark.skipif(os.name == "nt", reason="POSIX symlink/FIFO admission controls")
def test_symlink_or_fifo_is_rejected_without_reading(tmp_path):
    packet = tmp_path / "packet"
    packet.mkdir()
    symlink = packet / "packet-lock.json"
    symlink.symlink_to(ROOT / inputs.LOCK)
    with pytest.raises(ValueError, match="symlink"):
        inputs.load_pinned_packet(packet, ROOT)
    symlink.unlink()
    os.mkfifo(symlink)
    with pytest.raises(ValueError, match="bounded regular"):
        inputs.regular_bytes(symlink, 8192)
    with pytest.raises(ValueError, match="unpinned"):
        inputs.load_pinned_packet(packet, ROOT)


def test_runner_binds_metadata_before_collection_and_rechecks_after():
    source = (ROOT / "scripts/ci_validation_run.py").read_text()
    first = source.index("annotation_inputs = bind_java_annotation_inputs(ROOT, env)")
    assert source.index('if args.domain == "java":\n            bind_java_darwin_clang') < first
    assert first < source.index("shards = collection_plan(files)")
    after = source.index("checked = bind_java_annotation_inputs(ROOT, env)")
    assert source.index("final_source = identity()") < after
    assert 'if checked != annotation_inputs:' in source[after:]
    assert 'java_annotation_inputs_error=' in source[after:]
    # The original project runner shares input admission, not project
    # acceptance. It must separately snapshot/recheck the originals, pass the
    # verified annotation maps only to the upstream test compilation, and
    # retain the strict incomplete-project result.
    project = (ROOT / "scripts/ci_java_primes_project.py").read_text()
    assert "annotation = prepare_annotation_sources(directory)" in project
    assert 'if stage == "upstream_test_compile" and annotation_sources is not None:' in project
    assert 'report["annotation_inputs"]["after"] = verify_annotation_sources(annotation)' in project
    assert '"project_accepted": False, "complete_build_closure": False' in project
    assert "return 1  # Missing dependency/execution closure cannot become project PASS." in project
