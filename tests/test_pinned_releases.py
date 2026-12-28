"""The whole releases under projects/ stay the bytes that scripts/pinned_releases.py pinned."""
import subprocess

import pytest

from scripts import pinned_releases as pins


@pytest.mark.parametrize("directory", sorted(pins.RELEASES))
def test_the_tracked_files_are_the_pinned_release(directory):
    lock, blobs = pins.load_lock(directory), pins.indexed_blobs(directory)
    assert (pins.digest(blobs), len(blobs)) == (lock["digest"], lock["files"])
    release = pins.RELEASES[directory]
    assert all(lock[key] == value for key, value in release.items() if key != "archives")
    assert lock["archives"] == [{"url": url, "sha256": value} for url, value in release.get("archives", [])]
    assert set(release["prebuilt"]) <= blobs.keys()
    # One version, without Git metadata and without another project's instructions.
    assert not any(part in (".git", *pins.OMITTED) for name in blobs for part in name.split("/"))


def test_a_changed_or_missing_file_changes_the_digest():
    blobs = {"a": pins.blob_id(b"1"), "b/c": pins.blob_id(b"2")}
    assert pins.digest(blobs) == pins.digest(dict(reversed(blobs.items())))
    assert len({pins.digest(blobs), pins.digest({**blobs, "a": blobs["b/c"]}), pins.digest({"a": blobs["a"]})}) == 3


def test_a_clone_is_copied_from_its_objects_and_not_from_its_worktree(tmp_path):
    def git(*arguments):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(tmp_path),
                               *arguments], check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q")
    (tmp_path / "run.cmd").write_bytes(b"line\n")
    (tmp_path / "AGENTS.md").write_text("instructions of another project")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/agents.md").write_text("also active on case-insensitive systems")
    git("add", ".")
    git("commit", "-q", "-m", "one")
    (tmp_path / "run.cmd").write_bytes(b"line\r\n")
    members = dict((name, value) for name, _, value in pins.clone_members(tmp_path, git("rev-parse", "HEAD^{tree}")))
    assert members == {"run.cmd": b"line\n", "AGENTS.md": None, "docs/agents.md": None}
