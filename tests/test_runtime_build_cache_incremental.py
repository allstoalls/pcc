"""The runtime pytest links is rebuilt from the modules an edit affects.

Every lookup here is a process of its own, as a test run is, in a private
checkout with a runtime of a few small modules. A snapshot keeps the files a
module compiled to with their times, so comparing two snapshots shows which
modules the second one compiled.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import pytest

from pcc.tools.runtime_archive_provenance import verify_runtime_archive_manifest
from tests.test_runtime_incremental_build import KERNEL, MODULES, ROOT, Tree


ARCHIVE = "libpy_runtime_pcc_py.a"
LOOKUP = "from tests.runtime_build_cache import cached_pcc_python_runtime; print(cached_pcc_python_runtime())"


class CachedTree(Tree):
    """A private checkout whose tests look their runtime up in a private cache."""

    def __init__(self, root: Path, cache: Path):
        super().__init__(root)
        self.cache = cache
        (root / "tests").mkdir()
        for name in ("__init__.py", "runtime_build_cache.py", "native_provisioning.py"):
            if (ROOT / "tests" / name).is_file():
                shutil.copy2(ROOT / "tests" / name, root / "tests" / name)

    def start(self, **environment) -> subprocess.Popen:
        env = {name: value for name, value in os.environ.items() if not name.startswith("PCC_")}
        env.update(PYTHONPATH=str(self.root), PCC_TEST_RUNTIME_CACHE_ROOT=str(self.cache),
                   PCC_RUNTIME_BUILD_JOBS="3", **environment)
        return subprocess.Popen([sys.executable, "-P", "-c", LOOKUP], cwd=self.root, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def finish(self, process: subprocess.Popen) -> Path:
        output, errors = process.communicate(timeout=600)
        assert process.returncode == 0, errors[-4000:]
        snapshot = Path(output.splitlines()[-1])
        verify_runtime_archive_manifest(snapshot / ARCHIVE, runtime_root=snapshot)
        return snapshot

    def lookup(self, **environment) -> Path:
        return self.finish(self.start(**environment))

    def wait_for_build(self, process: subprocess.Popen) -> None:
        """Return once ``process``'s builder compiles its copy of the sources."""
        deadline = time.monotonic() + 300
        while not list(self.cache.glob("work-*/build-*/py_runtime/*.objects/worker-*.json")):
            assert process.poll() is None, process.communicate()[1][-4000:]
            assert time.monotonic() < deadline
            time.sleep(0.02)

    def clean_build(self) -> Path:
        shutil.rmtree(self.cache)
        self.cache.mkdir()
        return self.lookup()


def _times(snapshot: Path, suffix: str) -> dict[str, int]:
    objects = snapshot / (ARCHIVE + ".objects")
    return {path.name.removesuffix(suffix): path.stat().st_mtime_ns
            for path in objects.iterdir() if path.name.endswith(suffix)}


def compiled(before: Path, after: Path) -> tuple[list[str], list[str]]:
    """The modules whose IR, and whose object, ``after`` did not take over."""
    changed = []
    for suffix in (".opt.ll", ".o"):
        old, new = _times(before, suffix), _times(after, suffix)
        assert set(old) == set(new) == {*MODULES, *new} and KERNEL in new
        changed.append(sorted(name for name in new if new[name] != old[name]))
    return changed[0], changed[1]


def _contents(snapshot: Path) -> dict[str, str]:
    return {str(path.relative_to(snapshot)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in snapshot.rglob("*") if path.is_file()}


def _archive(snapshot: Path) -> list[bytes]:
    return [(snapshot / (ARCHIVE + suffix)).read_bytes()
            for suffix in ("", ".capi_syms", ".provenance.json", ".target")]


@pytest.fixture
def tree(tmp_path):
    cache = tmp_path / "cache"
    cache.mkdir()
    return CachedTree(tmp_path / "checkout", cache)


def test_an_edit_compiles_only_what_it_affects_and_keeps_the_old_snapshot(tree):
    first = tree.lookup()
    original = _contents(first)
    # Neither the width of the test run nor the back end under test counts.
    assert tree.lookup(PCC_OUTER_PARALLELISM="3", PCC_BACKEND="self") == first

    tree.edit("pcc/runtime/py/probe_neighbour.py", "value - 1", "value - 2")
    second = tree.lookup()
    assert compiled(first, second) == (["probe_neighbour"], ["probe_neighbour"])

    # A compiler file that no runtime module's compile can load.
    tree.edit("pcc/backend/aarch64_kernel_image.py")
    third = tree.lookup()
    assert compiled(second, third) == ([], [])

    # A module that does not compile is named, and the others are kept.
    good = tree.module("probe_neighbour").read_text(encoding="utf-8")
    tree.edit("pcc/runtime/py/probe_neighbour.py", "value - 2", "missing_name(value)")
    broken = tree.start()
    _output, errors = broken.communicate(timeout=600)
    assert broken.returncode != 0
    message = errors[errors.index("RuntimeBuildFailed: "):].splitlines()
    assert message[1].startswith("py/probe_neighbour.py: error: PCC-PY-COMPILE-001: "), message[:5]
    assert "missing_name" in message[1]
    tree.module("probe_neighbour").write_text(good.replace("value - 2", "value - 3"), encoding="utf-8")
    fourth = tree.lookup()
    assert compiled(third, fourth) == (["probe_neighbour"], ["probe_neighbour"])

    assert len({first, second, third, fourth}) == 4
    assert _contents(first) == original
    assert not list(tree.cache.glob("work-*/build-*"))
    built = _archive(fourth)
    assert tree.clean_build() == fourth
    assert _archive(fourth) == built


def test_test_runs_at_the_same_time_get_the_archive_of_their_own_sources(tree):
    # Two workers of one run, then a run that starts after an edit.
    workers = [tree.start(), tree.start()]
    tree.wait_for_build(workers[0])
    tree.edit("pcc/runtime/py/probe_neighbour.py", "value - 1", "value - 4")
    later = tree.start()
    first, same = (tree.finish(process) for process in workers)
    second = tree.finish(later)
    assert first == same != second
    assert "value - 1" in (first / "py/probe_neighbour.py").read_text(encoding="utf-8")
    assert "value - 4" in (second / "py/probe_neighbour.py").read_text(encoding="utf-8")
    assert compiled(first, second) == (["probe_neighbour"], ["probe_neighbour"])


def test_a_builder_that_outlives_its_test_run_cannot_reach_the_next_build(tree):
    tree.lookup()
    tree.edit("pcc/runtime/py/probe_definer.py", "value + 7", "value + 8")
    killed = tree.start()
    tree.wait_for_build(killed)
    killed.send_signal(signal.SIGKILL)
    killed.communicate(timeout=60)
    tree.edit("pcc/runtime/py/probe_definer.py", "value + 8", "value + 9")
    built = tree.lookup()
    assert "value + 9" in (built / "py/probe_definer.py").read_text(encoding="utf-8")
    archive = _archive(built)
    assert tree.clean_build() == built
    assert _archive(built) == archive
