"""A codegen worker reuses its Darwin object when the emitter input is unchanged.

The worker's self backend is about 90% of a Stage1 codegen worker. Its object
depends on the captured indexed kernel, the emitter sources, the target and
the PCC_ settings; pcc/frontends/python/direct_object_cache.py keys the
object on those four, so a second compile of unchanged modules reruns only
the frontend. Replaying three Stage1 workers: array_core 8.5 -> 1.6 s,
py_ast 25.2 -> 3.0 s, objects byte-identical.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import sys
import textwrap
import time

import pytest

from pcc.frontends.python import direct_object_cache
from tests.python.process_timeout import run_process_group_timeout


def test_cache_is_off_without_the_bootstrap_identity(monkeypatch, tmp_path):
    monkeypatch.delenv("PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY", raising=False)
    monkeypatch.setenv("PCC_SELF_BACKEND_OBJECT_CACHE_DIR", str(tmp_path))
    assert direct_object_cache.cache_path(object(), "arm64-apple-darwin", str(tmp_path), 0) == ""
    monkeypatch.setenv("PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY", "emitter")
    monkeypatch.setenv("PCC_SELF_BACKEND_OBJECT_CACHE", "off")
    assert direct_object_cache.cache_path(object(), "arm64-apple-darwin", str(tmp_path), 0) == ""


def test_settings_that_steer_only_scheduling_stay_out_of_the_key(monkeypatch):
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "6")
    monkeypatch.setenv("PCC_WORKER_RESOURCE_TOKEN", "attempt")
    monkeypatch.setenv("PCC_SELF_CALLEE_SAVED_REGISTERS", "0")
    monkeypatch.setenv("PCC_COMPILE_PROFILE_DIR", "/samples")
    rows = direct_object_cache._keyed_settings()
    assert "PCC_SELF_CALLEE_SAVED_REGISTERS=0" in rows
    assert not any(row.startswith(("PCC_PY_FRONTEND_JOBS=", "PCC_WORKER_", "PCC_COMPILE_PROFILE_"))
                   for row in rows)


def test_settings_of_the_frontend_are_left_to_the_kernel_here_only(monkeypatch):
    """The kernel in the key of an object shows what they did. A cache that is
    asked before code generation has no kernel yet and keeps them."""
    monkeypatch.setenv("PCC_SELF_LINK", "cc")
    asked_first = direct_object_cache._keyed_settings()
    assert "PCC_SELF_LINK=cc" in asked_first
    here = direct_object_cache._keyed_settings(direct_object_cache._CARRIED_BY_KERNEL)
    assert sorted(set(asked_first) - set(here)) == ["PCC_SELF_LINK=cc"]


def test_cache_limits_link_caches_and_test_switches_stay_out_of_the_key(monkeypatch):
    before = direct_object_cache._keyed_settings()
    monkeypatch.setenv("PCC_COMPILER_CACHE_HIGH_BYTES", "1")
    monkeypatch.setenv("PCC_CACHE_TOTAL_HIGH_BYTES", "1")
    monkeypatch.setenv("PCC_TEST_NO_NATIVE_PROVISIONING", "1")
    monkeypatch.setenv("PCC_LIBRARY_LINK_CACHE_DIR", "off")
    monkeypatch.setenv("PCC_RUNTIME_LINK_CACHE_DIR", "/elsewhere")
    assert direct_object_cache._keyed_settings() == before


def _read_by_the_compiler():
    """The PCC_ names in the compiler's modules, without this list of names
    and the launcher, which hands a test's command to another pcc."""
    package = Path(direct_object_cache.__file__).resolve().parents[2]
    places = [path for part in ("backend", "driver", "extern", "frontends", "ir", "stdlib")
              for path in (package / part).rglob("*.py")]
    left_out = {package / "frontends/python/direct_object_cache.py", package / "driver/cli_launcher.py"}
    return set(re.findall(r"\bPCC_[A-Z0-9_]+", "\n".join(
        path.read_text(encoding="utf-8") for path in places if path not in left_out)))


def test_the_test_suites_own_variables_cost_no_compile(monkeypatch):
    """A pytest worker has its own Go cache, and a CI job names its shard."""
    names = {
        "PCC_GO_REFERENCE_CACHE", "PCC_MARKER_SHARD", "PCC_MARKER_REPORT_DIR", "PCC_CI_STAGE1_MANIFEST",
        "PCC_TEST_COMPILER", "PCC_TEST_COMPILER_LOG", "PCC_TEST_COMPILER_ROUTED", "PCC_CPP_REFERENCE",
        "PCC_RESEARCH_SOURCE", "PCC_CLANG_C_REFERENCE", "PCC_CURRENT_PCC1", "PCC_REQUIRE_CURRENT_PCC1",
        "PCC_RUN_CPYTHON_REFERENCE", "PCC_JAVA_REFERENCE", "PCC_DS4_ROOT", "PCC_PYTEST_AUTO_CLEAN",
        "PCC_BUILD_BACKEND", "PCC_ACQUIRE_TEST_PCC1", "PCC_PLATFORM_TEST_COMPILER",
        "PCC_SHARED_MANAGED_OBJECT", "PCC_PCC1_THREADED_GC_STRESS_RUNS",
    }
    for name in names:
        monkeypatch.delenv(name, raising=False)
    before = direct_object_cache._keyed_settings()
    for name in names:
        monkeypatch.setenv(name, "/one/worker")
    assert direct_object_cache._keyed_settings() == before
    read = _read_by_the_compiler()
    assert not names & read
    suite = ("PCC_TEST_COMPILER", "PCC_CI_", "PCC_MARKER_", "PCC_RESEARCH_", "PCC_CPP_", "PCC_CLANG_C_REFERENCE")
    assert set(suite) <= set(direct_object_cache._UNKEYED_PREFIXES)
    assert not [name for name in read if name.startswith(suite)]


def test_a_test_job_compiles_with_the_library_of_its_wheel_job(monkeypatch):
    """The library was compiled without settings. One setting in the key of a
    test's compile makes that compile build every library module again."""
    root = Path(direct_object_cache.__file__).resolve().parents[3]
    workflow = (root / ".github/workflows/pcc1-package-parity.yml").read_text(encoding="utf-8")
    start = workflow.index("\n  pytest-markers:\n")
    following = re.search(r"\n  [\w-]+:\n", workflow[start + 5:])
    job = workflow[start:start + 5 + following.start()] if following else workflow[start:]
    names = set(re.findall(r"\b(PCC_[A-Z0-9_]+)(?=[:=])", job))
    for path in ("tests/pcc1_route.py", "tests/python/conftest.py"):
        names.update(re.findall(r"^\s+(PCC_[A-Z0-9_]+)=", (root / path).read_text(encoding="utf-8"), re.M))
    assert {"PCC_PPROXY_SOURCE", "PCC_DEBUG_WORKER_RERAISE", "PCC_RUNTIME_CC"} <= names
    for name in os.environ:
        if name.startswith("PCC_"):
            monkeypatch.delenv(name)
    for name in names - set(direct_object_cache._DEFAULTS):
        monkeypatch.setenv(name, "set by the job")
    assert direct_object_cache._keyed_settings() == []


@pytest.mark.parametrize("name,default,other", [
    ("PCC_SELF_LINK", "pcc", "cc"), ("PCC_SELF_OBJ", "pcc", "system-as"), ("PCC_WITH_THREADS", "1", "0"),
    ("PCC_REFCOUNT_KIND", "atomic", "plain"), ("PCC_IR_TO_OBJ_EMITTER", "pcc", "clang"),
])
def test_a_setting_that_names_its_default_is_no_setting(monkeypatch, name, default, other):
    monkeypatch.delenv(name, raising=False)
    before = direct_object_cache._keyed_settings()
    monkeypatch.setenv(name, default)
    assert direct_object_cache._keyed_settings() == before
    monkeypatch.setenv(name, other)
    assert name + "=" + other in direct_object_cache._keyed_settings()


def test_store_and_read_round_trip(tmp_path):
    path = str(tmp_path / "ab" / "key.pco")
    assert direct_object_cache.read(path) is None
    assert not (tmp_path / "ab").exists()
    direct_object_cache.store(path, b"object bytes")
    assert os.listdir(tmp_path / "ab") == ["key.pco"]
    assert direct_object_cache.read(path) == b"object bytes"
    # A hit leaves the time of the use, which retention orders by.
    assert sorted(os.listdir(tmp_path / "ab")) == ["key.pco", "key.pco.pcc-last-used"]


@pytest.fixture
def small_cache(tmp_path, monkeypatch):
    """Four objects of 100 bytes, a day apart, in a cache for three."""
    monkeypatch.setenv("PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY", "emitter")
    monkeypatch.setenv("PCC_SELF_BACKEND_OBJECT_CACHE_DIR", str(tmp_path))
    monkeypatch.delenv("PCC_SELF_BACKEND_OBJECT_CACHE", raising=False)
    monkeypatch.delenv("PCC_COMPILER_CACHE_RETENTION", raising=False)
    monkeypatch.setenv("PCC_COMPILER_CACHE_HIGH_BYTES", "350")
    monkeypatch.setenv("PCC_COMPILER_CACHE_LOW_BYTES", "330")
    paths = []
    for index, shard in enumerate(("01", "dd", "e0", "ff")):
        path = tmp_path / "direct" / shard / (shard + "0" * 62 + ".pco")
        direct_object_cache.store(str(path), bytes(100))
        used = time.time() - (4 - index) * 86400
        os.utime(path, (used, used))
        paths.append(path)
    return paths


def test_maintenance_deletes_the_object_unused_for_longest(small_cache):
    direct_object_cache.maintain()
    assert [path.exists() for path in small_cache] == [False, True, True, True]


def test_a_hit_protects_an_old_object(small_cache):
    assert direct_object_cache.read(str(small_cache[0])) == bytes(100)
    direct_object_cache.maintain()
    assert [path.exists() for path in small_cache] == [True, False, True, True]


@pytest.mark.parametrize("name,value", [
    ("PCC_COMPILER_CACHE_RETENTION", "off"), ("PCC_SELF_BACKEND_OBJECT_CACHE", "off"),
    ("PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY", ""),
])
def test_maintenance_leaves_a_cache_alone_that_is_switched_off(small_cache, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    direct_object_cache.maintain()
    assert all(path.exists() for path in small_cache)


FILES = {
    "helper.py": """
        class Box:
            def __init__(self, value):
                self.value = value

            def doubled(self):
                return self.value * 2


        def make(value):
            return Box(value)
    """,
    "main.py": """
        import helper

        total = 0
        for value in range(5):
            total += helper.make(value).doubled()
        print(total)
    """,
}


def test_second_compile_reuses_every_worker_object(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.driver.bootstrap_cache_identity import bootstrap_object_cache_identity
    from pcc.frontends.python.pipeline import compile_python_multi

    for name, value in {
        "PCC_DIRECT_INDEXED_KERNEL_CAPTURE": "1", "PCC_DIRECT_INDEXED_KERNEL_EMIT": "1",
        "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK": "1",
        "PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND": "1",
        "PCC_PY_FRONTEND_JOBS": "2",
        "PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY": bootstrap_object_cache_identity(),
        "PCC_SELF_BACKEND_OBJECT_CACHE_DIR": str(tmp_path / "cache"),
    }.items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("PCC_SELF_BACKEND_OBJECT_CACHE", raising=False)
    paths = []
    for name, source in FILES.items():
        path = tmp_path / name
        path.write_text(textwrap.dedent(source).lstrip())
        paths.append(str(path))
    reference = run_process_group_timeout(
        [sys.executable, "-E", "-B", str(tmp_path / "main.py")], timeout=30,
    )
    assert reference.returncode == 0, reference.stderr

    def compile_once(name):
        binary = tmp_path / name
        compile_python_multi(paths, str(binary), entry_module="main", backend="self",
                             ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
        ran = run_process_group_timeout([str(binary)], timeout=30)
        assert (ran.returncode, ran.stderr) == (0, ""), ran.stderr[-2000:]
        assert ran.stdout == reference.stdout
        cached = sorted(
            os.path.join(root, entry)
            for root, _dirs, entries in os.walk(tmp_path / "cache")
            for entry in entries if entry.endswith(".pco")
        )
        return cached, {path: os.stat(path).st_mtime_ns for path in cached}

    first, first_times = compile_once("first")
    if sys.platform != "darwin":
        # Only the Darwin object route consults the cache.
        assert first == []
        return
    assert len(first) >= 2, first
    # Neither setting can change an object, so neither may cost a compile.
    monkeypatch.setenv("PCC_TEST_NO_NATIVE_PROVISIONING", "0")
    monkeypatch.setenv("PCC_COMPILER_CACHE_HIGH_BYTES", str(1 << 40))
    second, second_times = compile_once("second")
    # The second compile found every object: nothing new, nothing rewritten.
    assert second == first and second_times == first_times
