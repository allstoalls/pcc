"""Python script publication, reader coordination and disk accounting."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import threading
import time

import pytest

from pcc.driver.cli_shared_paths import SCRIPT_RECEIPT, ScriptRunCache
from pcc.tools import compiler_cache_retention as retention


pytestmark = pytest.mark.pcc_gate(platforms=("linux", "darwin"))


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("PCC_PY_RUN_CACHE_DIR", raising=False)
    monkeypatch.setenv("PCC_COMPILER_CACHE_MAX_UNUSED_DAYS", "1")
    return tmp_path / ".cache/pcc/py-run-cache"


def _publish(cache):
    assert cache.path and not cache.hit
    image = Path(cache.pending)
    image.write_bytes(b"compiled")
    image.chmod(0o755)
    assert cache.publish()


def test_concurrent_launch_rechecks_published_image(root, monkeypatch):
    import fcntl

    image = root / ("a" * 64) / "app"
    attempted = threading.Event()
    lock = fcntl.flock

    def waiter():
        with ScriptRunCache(str(image)) as entry:
            return entry.hit, entry.pending, image.read_bytes()

    def observe(fd, op):
        attempted.set()
        return lock(fd, op)

    with ThreadPoolExecutor(max_workers=1) as pool:
        with ScriptRunCache(str(image)) as owner:
            assert not os.get_inheritable(owner._fd)
            monkeypatch.setattr(fcntl, "flock", observe)
            reader = pool.submit(waiter)
            assert attempted.wait(5)
            assert not reader.done()
            _publish(owner)
        assert reader.result(timeout=5) == (True, "", b"compiled")


def test_private_files_survive_only_until_failed_publication_returns(root, monkeypatch):
    image = root / ("b" * 64) / "app"
    with ScriptRunCache(str(image)) as cache:
        partial = Path(cache.pending)
        partial.write_bytes(b"partial")
    assert not partial.exists() and not image.exists()

    def denied(*args):
        raise OSError("no publication")

    monkeypatch.setattr(os, "replace", denied)
    with ScriptRunCache(str(image)) as cache:
        private = Path(cache.pending)
        private.write_bytes(b"complete")
        assert not cache.publish() and cache._fd == -1
        assert private.read_bytes() == b"complete"
    assert not list(image.parent.iterdir())


def test_cache_excludes_custom_roots_and_existing_scratch(root, monkeypatch):
    image = root / ("b" * 64) / "app"
    scratch = image.parent / (".tmp." + str(os.getpid()))
    scratch.mkdir(parents=True)
    other = scratch / "other"
    other.write_text("keep")
    with ScriptRunCache(str(image)) as cache:
        assert not cache.path
    assert other.read_text() == "keep"

    monkeypatch.setenv("PCC_PY_RUN_CACHE_DIR", str(root))
    image = root / ("c" * 64) / "app"
    with ScriptRunCache(str(image)) as cache:
        _publish(cache)
    assert list(image.parent.iterdir()) == [image]


@pytest.mark.parametrize("change", [
    "truncated", "same-size", "replaced", "symlink", "hardlink", "permission",
    "lost-receipt", "lost-image", "broken-receipt", "receipt-link",
])
def test_invalid_entry_is_neither_executed_nor_replaced(root, change):
    image = root / ("a" * 64) / "app"
    with ScriptRunCache(str(image)) as cache:
        _publish(cache)
    receipt = image.parent / SCRIPT_RECEIPT
    other = root / "other"
    state = image.stat()
    if change == "truncated":
        image.write_bytes(b"")
    elif change == "same-size":
        image.write_bytes(b"modified")
        os.utime(image, ns=(state.st_atime_ns, state.st_mtime_ns))
    elif change == "replaced":
        other.write_bytes(image.read_bytes())
        other.chmod(0o755)
        os.utime(other, ns=(state.st_atime_ns, state.st_mtime_ns))
        os.replace(other, image)
    elif change == "symlink":
        image.rename(other)
        image.symlink_to(other)
    elif change == "hardlink":
        os.link(image, other)
    elif change == "permission":
        image.chmod(0o600)
    elif change == "lost-receipt":
        receipt.unlink()
    elif change == "lost-image":
        image.unlink()
    elif change == "broken-receipt":
        receipt.write_bytes(b"x" * 1025)
    elif change == "receipt-link":
        receipt.rename(other)
        receipt.symlink_to(other)

    def snapshot():
        return {p.name: (p.is_symlink(), p.lstat().st_ino, p.read_bytes())
                for p in image.parent.iterdir()}

    before = snapshot()
    with ScriptRunCache(str(image)) as entry:
        assert not entry.hit and not entry.path and not entry.pending
        assert entry._fd == -1
    assert retention._script_cache_entry(image.parent) is None
    assert snapshot() == before


def test_custom_root_rejects_empty_and_indirect_images(root, monkeypatch):
    monkeypatch.setenv("PCC_PY_RUN_CACHE_DIR", str(root))
    image = root / ("b" * 64) / "app"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"")
    with ScriptRunCache(str(image)) as entry:
        assert not entry.hit and not entry.path
    image.unlink()
    other = root / "elsewhere"
    other.write_bytes(b"preserve")
    image.symlink_to(other)
    with ScriptRunCache(str(image)) as entry:
        assert not entry.hit and not entry.path
    assert image.is_symlink() and other.read_bytes() == b"preserve"


def test_user_sweep_only_removes_receipted_idle_images(root, tmp_path):
    images = [root / (key * 64) / "app" for key in "abcdef01"]
    old = time.time() - 3 * 86400
    for image in images:
        with ScriptRunCache(str(image)) as cache:
            _publish(cache)
        os.utime(image.parent, (old, old))
    cold, active, hot, changed, unmarked, extra, protected, link = images
    changed.write_bytes(b"unrelated")
    (unmarked.parent / SCRIPT_RECEIPT).unlink()
    (extra.parent / "other").write_bytes(b"keep")
    link.unlink()
    link.symlink_to(protected)
    with ScriptRunCache(str(hot)) as hit:
        assert hit.hit
    for image in (changed, unmarked, extra, link):
        os.utime(image.parent, (old, old))
    with ScriptRunCache(str(active)) as reader:
        assert reader.hit
        # Force it to qualify by age, so only the live lock can save it.
        os.utime(active.parent, (old, old))
        for dry in (True, False):
            report = retention.sweep_user_caches(
                home=tmp_path, dry_run=dry, protected_paths=[protected],
            )
            assert report["entries"] == 4
            assert report["removed"] == 1
            assert report["reclaimed_bytes"] > len(b"compiled")
            assert cold.parent.exists() == dry
    assert all(image.is_file() for image in images[1:])
    assert (extra.parent / "other").read_bytes() == b"keep"
    assert link.is_symlink()


def _former(root, name, age_days, files):
    directory = root / name
    directory.mkdir(parents=True)
    used = time.time() - age_days * 86400
    for file in files:
        path = directory / file
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"former")
        os.utime(path, (used, used))
    os.utime(directory, (used, used))
    return directory


def test_publication_holds_the_cache_to_its_size(root, monkeypatch):
    monkeypatch.setenv("PCC_COMPILER_CACHE_MAX_UNUSED_DAYS", "30")
    monkeypatch.setitem(retention.CACHE_LIMITS, "py-run-cache", 400)
    images = [root / (key * 64) / "app" for key in "abcd"]
    for days, image in zip((4, 3, 2), images):
        with ScriptRunCache(str(image)) as cache:
            _publish(cache)
        os.utime(image.parent, (time.time() - days * 86400,) * 2)
    each = retention._script_cache_entry(images[0].parent)[1]
    # Room for two of them: the oldest idle entry goes, a running launch stays.
    monkeypatch.setitem(retention.CACHE_LIMITS, "py-run-cache", each * 3)
    (root / ".swept").unlink()
    with ScriptRunCache(str(images[0])) as reader:
        assert reader.hit
        os.utime(images[0].parent, (time.time() - 4 * 86400,) * 2)
        with ScriptRunCache(str(images[3])) as cache:
            _publish(cache)
        assert images[0].is_file()
    assert [image.is_file() for image in images] == [True, False, True, True]
    with ScriptRunCache(str(images[3])) as hit:
        assert hit.hit


def test_names_of_earlier_versions_go_after_thirty_days(root, monkeypatch):
    monkeypatch.setenv("PCC_COMPILER_CACHE_MAX_UNUSED_DAYS", "30")
    image = root / ("a" * 64) / "app"
    old = _former(root, "0123456789abcdef", 31, ("app", "app.77/module.ll"))
    empty = _former(root, "1123456789abcdef", 31, ())
    recent = _former(root, "2123456789abcdef", 29, ("app",))
    other = _former(root, "notes", 90, ("text",))
    target = _former(root.parent, "elsewhere", 90, ("text",))
    link = root / "3123456789abcdef"
    link.symlink_to(target, target_is_directory=True)
    with ScriptRunCache(str(image)) as cache:
        _publish(cache)
    assert not old.exists() and not empty.exists()
    assert (recent / "app").is_file() and (other / "text").is_file()
    assert link.is_symlink() and (target / "text").is_file()


def test_publication_leaves_custom_roots_to_their_owner(root, monkeypatch):
    monkeypatch.setenv("PCC_PY_RUN_CACHE_DIR", str(root))
    old = _former(root, "0123456789abcdef", 90, ("app",))
    with ScriptRunCache(str(root / ("a" * 64) / "app")) as cache:
        _publish(cache)
    assert old.is_dir() and not (root / ".swept").exists()


def test_directory_replacement_and_recent_use_cancel_a_pending_sweep(root):
    image = root / ("f" * 64) / "app"
    with ScriptRunCache(str(image)) as cache:
        _publish(cache)
    old = time.time() - 3 * 86400
    os.utime(image.parent, (old, old))
    rows = retention._entries_at_depth(root, 1)
    with ScriptRunCache(str(image)) as hit:
        assert hit.hit
    assert retention._sweep_victims(root, rows, dry_run=False, now=time.time()) == (0, 0)
    moved = root / "elsewhere"
    image.parent.rename(moved)
    image.parent.symlink_to(moved, target_is_directory=True)
    assert retention._sweep_victims(root, rows, dry_run=False, now=time.time()) == (0, 0)
    assert image.read_bytes() == b"compiled"
