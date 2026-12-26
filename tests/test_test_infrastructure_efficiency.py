"""Structural guards against repeating native-runtime builds in pytest.

The runtime probes intentionally compile real pcc-Python archives.  The
guard is about build ownership: a configuration is built once per pytest
process/fixture, probe sources remain per-test, and no test deletes shared
repository build products to force a rebuild.
"""

from __future__ import annotations

import ast
from pathlib import Path
import os
import re
import subprocess
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).absolute().parents[1]
TESTS = ROOT / "tests"
THIS_FILE = Path(__file__).absolute()

# Runtime variants are built only by tests/runtime_build_cache.py; a test that
# copies the runtime tree and force-rebuilds it must be listed here with the
# marker that bounds how often it runs.
_RUNTIME_COPY_BUILD_STRATEGIES: dict[str, str] = {}

_STATELESS_GC_COMPILE_SUITES = (
    "tests/python/test_gc_api.py",
    "tests/python/test_gc_effectiveness.py",
    "tests/python/test_gc_finalizer_corner.py",
    "tests/python/test_gc_performance.py",
    "tests/python/test_gc_regression_bugs.py",
    "tests/python/test_gc_resurrection.py",
    "tests/python/test_gc_trashcan.py",
)

_HEAVY_EXTERNAL_CORPUS_SUITES = (
    "tests/c/test_c_testsuite.py",
    "tests/c/test_c_testsuite_self.py",
    "tests/c/test_gcc_torture_execute.py",
    "tests/c/test_gcc_torture_self.py",
)

_FULL_BOOTSTRAP_INTEGRATION_GATES = tuple(
    f"tests/python/gc/test_pcc_bootstrap_full_gc{backend}.py" for backend in (0,)
)

_RUNTIME_SOURCE_COPY_SUITES = (
    *_RUNTIME_COPY_BUILD_STRATEGIES,
    "tests/runtime_build_cache.py",
)

_NESTED_PYTEST_STRATEGIES = {
    "tests/test_gc_bootstrap_xdist_group.py": "test_full_gc_bootstraps_remain_independently_schedulable",
    # Inner runs over a two-test temporary file under ``-c /dev/null``.
    "tests/python/test_pytest_live_report_tool.py": '"/dev/null"',
    # Inner runs only collect a temporary source tree, bounded by timeout=15.
    "tests/python/test_install_pcc1_toolchain.py": '"--collect-only"',
    # Inner runs execute only generated, compiler-free probes with timeout=30.
    "tests/test_xdist_cpu_budget.py": "test_real_xdist_budget_contract",
    # Temporary source tree; the child pytest gets a 90s/1 GiB process-tree guard.
    "tests/test_runtime_shared_collection.py": '"--max-tree-rss-bytes", "1073741824"',
    # A two-file temporary corpus that never invokes a PCC compiler, runtime
    # builder or probe; each inner run is bounded by timeout=60.
    "tests/test_ci_pytest_markers.py": "test_complete_marker_entry_real_six_worker_execution",
    # Generated temporary collection-only corpus, no compiler.
    "tests/test_directory_collection.py": '"--collect-only"',
    # Temporary failing/skip/collection-error fixtures for the CI observer.
    "tests/test_ci_failed_tests.py": "test_failed_tests_of_a_real_run",
    # Generated two-test files, two xdist workers, no compiler invocations.
    "tests/test_ci_marker_numeric_progress.py": "test_real_harmless_xdist_uses_same_selection_with_or_without_checkpoint",
    # One synthetic compiler exception in an isolated test file, no compiler.
    "tests/cpp/test_cpp_projects.py": "test_cpp_project_compiler_diagnostic_note_reaches_live_and_junit",
}
_NESTED_PYTEST_ARGV = re.compile(r"""["']-m["'],\s*["']pytest["']""")
# Exact direct subprocess.run budgets for the newly audited temporary corpora.
_DIRECT_NESTED_PYTEST_TIMEOUTS = {
    "tests/test_directory_collection.py": 30,
    "tests/test_ci_failed_tests.py": 120,
    "tests/test_ci_marker_numeric_progress.py": 30,
    "tests/cpp/test_cpp_projects.py": 30,
}


def _direct_pytest_timeouts(source):
    timeouts = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        if not (isinstance(node.func, ast.Attribute) and node.func.attr == "run"
                and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"):
            continue
        argv = node.args[0]
        if not isinstance(argv, (ast.List, ast.Tuple)):
            continue
        values = [item.value if isinstance(item, ast.Constant) else None for item in argv.elts]
        if not any(values[i:i+2] == ["-m", "pytest"] for i in range(len(values) - 1)):
            continue
        timeout = next((kw.value for kw in node.keywords if kw.arg == "timeout"), None)
        timeouts.append(timeout.value if isinstance(timeout, ast.Constant) else None)
    return timeouts



def _pcc_gate_test_item(*markers, nodeid="probe"):
    return SimpleNamespace(
        nodeid=nodeid,
        iter_markers=lambda name: iter(mark for mark in markers if mark.name == name),
    )


@pytest.mark.parametrize("available", [True, False])
def test_pcc_gate_callable_probe_runs_once(available):
    from tests.conftest import _pcc_gate_blocked_reason

    calls = []

    def probe():
        calls.append(True)
        return available

    item = _pcc_gate_test_item(pytest.mark.pcc_gate(probe=probe).mark)
    reason = _pcc_gate_blocked_reason(item)
    assert calls == [True]
    assert reason == (None if available else "callable probe returned False")


@pytest.mark.parametrize("error_type", [RuntimeError, ValueError, TypeError])
def test_pcc_gate_callable_probe_errors_are_not_deselections(error_type):
    from tests.conftest import _pcc_gate_blocked_reason

    error = error_type("broken probe")
    calls = []

    def probe():
        calls.append(True)
        raise error

    item = _pcc_gate_test_item(pytest.mark.pcc_gate(probe=probe).mark)
    with pytest.raises(error_type, match="broken probe") as raised:
        _pcc_gate_blocked_reason(item)
    assert raised.value is error
    assert calls == [True]


@pytest.mark.parametrize("result", [None, 0, 1, "unavailable", [], object()])
def test_pcc_gate_callable_probe_requires_boolean_result(result):
    from tests.conftest import _pcc_gate_blocked_reason

    calls = []

    def probe():
        calls.append(True)
        return result

    item = _pcc_gate_test_item(pytest.mark.pcc_gate(probe=probe).mark)
    with pytest.raises(TypeError, match="pcc_gate callable probe must return bool"):
        _pcc_gate_blocked_reason(item)
    assert calls == [True]


@pytest.mark.parametrize(
    "sys_platform,system,machine,available",
    [
        ("linux", "Linux", "x86_64", True),
        ("darwin", "Darwin", "arm64", False),
        ("darwin", "Darwin", "x86_64", False),
        ("linux", "Linux", "aarch64", False),
    ],
)
def test_pcc_gate_linux_execution_markers_respect_simulated_platform(
    monkeypatch, sys_platform, system, machine, available
):
    from tests.conftest import pytest_collection_modifyitems
    from tests.python import (
        test_direct_indexed_syscall,
        test_freestanding_libc_numeric,
        test_freestanding_linux_libc,
        test_typed_indirect_c_abi,
    )

    def unexpected_execution(*args, **kwargs):
        raise AssertionError("platform gate simulation must not execute binaries")

    monkeypatch.setattr(subprocess, "run", unexpected_execution)
    platform = SimpleNamespace(system=lambda: system, machine=lambda: machine)
    items = []
    for module in (
        test_direct_indexed_syscall,
        test_freestanding_libc_numeric,
        test_freestanding_linux_libc,
        test_typed_indirect_c_abi,
    ):
        monkeypatch.setattr(module, "platform", platform)
        if hasattr(module, "sys"):
            monkeypatch.setattr(module, "sys", SimpleNamespace(platform=sys_platform))
        for name, function in vars(module).items():
            if not name.startswith("test_"):
                continue
            for marker in getattr(function, "pytestmark", ()):
                if marker.name == "pcc_gate" and callable(marker.kwargs.get("probe")):
                    items.append(_pcc_gate_test_item(marker, nodeid=name))
    # Ten Linux x86_64 execution gates (three binary64 gates from
    # f2f23fdbd, ba4a0532e and 9a4ea8df9), and one (e190cc4f3) that also
    # runs on Darwin arm64.
    also_darwin_arm64 = {"test_numeric_errno_and_fenv_contract_executes_in_both_backends"}
    assert len(items) == 12
    assert {item.nodeid for item in items} >= also_darwin_arm64
    original = items.copy()
    expected = [
        item for item in original
        if available or (
            item.nodeid in also_darwin_arm64
            and (sys_platform, system, machine) == ("darwin", "Darwin", "arm64")
        )
    ]
    deselected = []
    config = SimpleNamespace(
        hook=SimpleNamespace(pytest_deselected=lambda *, items: deselected.extend(items))
    )
    pytest_collection_modifyitems(config, items)
    assert items == expected
    assert deselected == [item for item in original if item not in expected]


def _python_test_sources():
    for path in TESTS.rglob("*.py"):
        if path.absolute() != THIS_FILE:
            yield path, path.read_text(encoding="utf-8")


def test_all_copy_and_force_build_tests_have_an_audited_reuse_strategy():
    discovered = {
        path.relative_to(ROOT).as_posix()
        for path, source in _python_test_sources()
        if "copytree(" in source and '"-B"' in source
    }
    assert discovered == set(_RUNTIME_COPY_BUILD_STRATEGIES)
    for relative, marker in _RUNTIME_COPY_BUILD_STRATEGIES.items():
        source = (ROOT / relative).read_text(encoding="utf-8")
        assert marker in source, f"{relative} lost audited build strategy {marker!r}"


def test_nested_pytest_invocations_are_finite_and_audited():
    # File-level matching intentionally covers both an inline argv and the
    # common ``cmd = [...]`` followed by ``subprocess.run(cmd)`` form.
    discovered = {
        path.relative_to(ROOT).as_posix()
        for path, source in _python_test_sources()
        if "subprocess.run(" in source and _NESTED_PYTEST_ARGV.search(source)
    }

    assert discovered == set(_NESTED_PYTEST_STRATEGIES)
    for relative, marker in _NESTED_PYTEST_STRATEGIES.items():
        source = (ROOT / relative).read_text(encoding="utf-8")
        assert marker in source, f"{relative} lost audited strategy {marker!r}"
    for relative, seconds in _DIRECT_NESTED_PYTEST_TIMEOUTS.items():
        assert _direct_pytest_timeouts((ROOT / relative).read_text(encoding="utf-8")) == [seconds]


def test_l1_codegen_static_method_table_matches_host_contract():
    import inspect

    from pcc.frontends.python.codegen._l1_codegen_static_methods import (
        L1_CODEGEN_STATIC_METHODS,
    )
    from pcc.frontends.python.codegen.host_contract import L1_CODEGEN_HOST_METHODS
    from pcc.frontends.python.codegen.layer1 import L1CodeGen

    generated_names = tuple(entry["name"] for entry in L1_CODEGEN_STATIC_METHODS)
    assert generated_names == L1_CODEGEN_HOST_METHODS
    assert len(generated_names) == len(set(generated_names))

    expected = []
    for method_name in L1_CODEGEN_HOST_METHODS:
        signature = inspect.signature(getattr(L1CodeGen, method_name))
        call_sig = []
        param_types = []
        kw_only_emitted = False
        for param in signature.parameters.values():
            kind = "pos"
            if param.kind is inspect.Parameter.VAR_POSITIONAL:
                kind = "*args"
            elif param.kind is inspect.Parameter.VAR_KEYWORD:
                kind = "**kwargs"
            elif param.kind is inspect.Parameter.KEYWORD_ONLY:
                # A keyword-only formal binds only by keyword, as in
                # _export_call_sig; the bare * separator precedes the first.
                kind = "kw_only"
                if not kw_only_emitted:
                    call_sig.append(
                        {
                            "name": "",
                            "kind": "kw_only",
                            "annotation": ("dyn",),
                            "default": None,
                            "has_default": False,
                        }
                    )
                    kw_only_emitted = True
            call_sig.append(
                {
                    "name": param.name,
                    "kind": kind,
                    "annotation": ("dyn",),
                    "default": None,
                    "has_default": param.default is not inspect.Parameter.empty,
                }
            )
            param_types.append(("dyn",))
        expected.append(
            {
                "name": method_name,
                "kind": "instance",
                "return_ty": ("dyn",),
                "param_types": tuple(param_types),
                "call_sig": tuple(call_sig),
                "box_int_abi": False,
            }
        )

    assert L1_CODEGEN_STATIC_METHODS == tuple(expected)


def test_runtime_source_copies_exclude_repository_build_products():
    required_ignores = ('"_native"', '"__pycache__"', '"build_*"', '"*.a.target"')
    violations = []
    for relative in _RUNTIME_SOURCE_COPY_SUITES:
        source = (ROOT / relative).read_text(encoding="utf-8")
        missing = [token for token in required_ignores if token not in source]
        if missing:
            violations.append(f"{relative}: missing {', '.join(missing)}")
    assert violations == []


def test_tests_do_not_delete_shared_runtime_archives_or_skip_under_xdist():
    forbidden = (
        "_wipe_repo_runtime_archive",
        "mutate libpy_runtime",
        'rmtree(RUNTIME / "build"',
    )
    violations = []
    for path, source in _python_test_sources():
        for token in forbidden:
            if token in source:
                violations.append(f"{path.relative_to(ROOT)}: {token}")
        if "PYTEST_XDIST_WORKER" in source and "pytest.skip(" in source:
            violations.append(f"{path.relative_to(ROOT)}: worker-specific pytest skip")
    assert violations == []


def test_tests_use_only_the_content_addressed_pcc_python_runtime():
    """The C runtime is retired: no test builds, links or names its archives.

    Native probes consume the immutable content-addressed pcc-Python fixtures.
    """

    retired = re.compile(
        r"\b(?:libpy_runtime|libpy_runtime_pcc|libpy_runtime_libpython)\.a\b"
        r"|\b(?:threaded_)?c_runtime_archive\b"
        r"|\bcached_(?:threaded_)?c_runtime\b"
    )
    violations = [
        f"{path.relative_to(ROOT)}: {match.group(0)}"
        for path, source in _python_test_sources()
        for match in retired.finditer(source)
    ]
    assert violations == []

    # One definition, in the root conftest, visible to every test tree.
    fixtures = (ROOT / "tests/conftest.py").read_text(encoding="utf-8")
    python_fixtures = (ROOT / "tests/python/conftest.py").read_text(encoding="utf-8")
    cache = (ROOT / "tests/runtime_build_cache.py").read_text(encoding="utf-8")
    assert "def pcc_runtime_archive" in fixtures
    assert "def threaded_pcc_runtime_archive" in fixtures
    assert "def pcc_runtime_archive" not in python_fixtures
    assert "def threaded_pcc_runtime_archive" not in python_fixtures
    assert "def cached_pcc_python_runtime" in cache
    assert "def cached_threaded_pcc_python_runtime" in cache
    # The runtime is threaded only (0df9b0b6a), so there is one build command.
    assert cache.count('"pcc.frontends.python.owned_runtime_build"') == 1
    assert '_PCC_RUNTIME_CACHE_MARKER_SCHEMA = "pcc.runtime-build-cache.v5"' in cache
    for source in (fixtures, python_fixtures):
        assert "_runtime_archive_stale" not in source
        assert "_PCC_PY_RUNTIME_ARCHIVE" not in source
    assert "fcntl.flock" in cache
    assert "os.replace(work_runtime, runtime)" in cache


def test_default_xdist_keeps_bounded_workers_for_compiler_heavy_suite():
    config = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "-n 6 --dist=loadgroup -m 'not integration'" in config
    conftest = (ROOT / "tests/conftest.py").read_text(encoding="utf-8")
    assert "def pytest_xdist_auto_num_workers" not in conftest
    assert "from tests.xdist_cpu_budget import (" in conftest


def test_boc_speedup_proofs_share_one_measured_performance_lane():
    from tests.python import test_boc_benchmarks as ring
    from tests.python import test_boc_threading_proof as bank

    assert ring.MIN_RING_SPEEDUP == 1.5
    assert bank.MIN_SPEEDUP == 2.5
    assert ring.pytestmark.mark.kwargs["name"] == "pcc_heavy_llvm"
    assert bank.pytestmark.mark.kwargs["name"] == "pcc_heavy_llvm"
    assert callable(ring.test_boc_ring_correctness)
    assert callable(bank.test_pcc_threads_complete_all_workers)

    ring_gate = next(
        mark
        for mark in ring.test_boc_ring_correctness_and_speedup.pytestmark
        if mark.name == "pcc_gate"
    )
    bank_gate = next(
        mark
        for mark in bank.test_pcc_threads_give_real_parallel_speedup.pytestmark
        if mark.name == "pcc_gate"
    )
    assert ring_gate.kwargs["env"] == "PCC_RUN_BOC_SPEEDUP"
    assert bank_gate.kwargs["env"] == "PCC_RUN_BOC_SPEEDUP"


def test_lock_owned_self_host_warmer_has_independent_inner_budget(monkeypatch):
    from tests.python import test_self_host_oracle_diff as oracle

    monkeypatch.setenv("PCC_OUTER_PARALLELISM", "6")
    monkeypatch.delenv("PCC_PY_FRONTEND_JOBS", raising=False)
    assert oracle._child_env()["PCC_PY_FRONTEND_JOBS"] == "4"

    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "3")
    assert oracle._child_env()["PCC_PY_FRONTEND_JOBS"] == "3"


def test_runtime_and_self_host_oracles_share_one_heavy_xdist_lane():
    from tests.python import test_runtime_oracle_diff as runtime_oracle
    from tests.python import test_self_host_oracle_diff as self_host_oracle

    for oracle in (runtime_oracle, self_host_oracle):
        assert oracle.HEAVY_LANE.mark.kwargs["name"] == "pcc_heavy_self"
        # A CI job has an admitted Stage1; nothing is left to build in one lane.
        admitted = bool(os.environ.get("PCC_CI_STAGE1_MANIFEST"))
        assert oracle.pytestmark == ([] if admitted else [oracle.HEAVY_LANE])


def test_stateless_gc_compile_suites_are_not_forced_onto_one_worker():
    for relative in _STATELESS_GC_COMPILE_SUITES:
        source = (ROOT / relative).read_text(encoding="utf-8")
        assert "xdist_group" not in source, relative


def test_csmith_seeds_remain_independently_schedulable():
    source = (ROOT / "tests/c/test_csmith.py").read_text(encoding="utf-8")
    assert "xdist_group" not in source
    # flat per-seed parametrize over the vetted corpus — one xdist item per
    # seed, never grouped (corpus rationale lives in test_csmith.py)
    assert (
        '@pytest.mark.parametrize("seed", CSMITH_SEED_CORPUS[:DEFAULT_SEEDS])'
        in source
    )


def test_heavy_external_c_corpora_are_in_the_integration_gate():
    for relative in _HEAVY_EXTERNAL_CORPUS_SUITES:
        source = (ROOT / relative).read_text(encoding="utf-8")
        assert "pytestmark = pytest.mark.integration" in source, relative

    promotion = (ROOT / "scripts/run_self_backend_promotion_gate.py").read_text(
        encoding="utf-8"
    )
    for relative in (
        "tests/c/test_c_testsuite_self.py",
        "tests/c/test_gcc_torture_self.py",
    ):
        start = promotion.index(relative) - 80
        assert '"-m", "integration"' in promotion[start : start + 160]


def test_full_three_stage_gc_bootstraps_are_in_the_integration_gate():
    for relative in _FULL_BOOTSTRAP_INTEGRATION_GATES:
        source = (ROOT / relative).read_text(encoding="utf-8")
        assert "pytestmark = pytest.mark.integration" in source, relative

    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    commands = [
        line
        for line in agents.splitlines()
        if "test_pcc_bootstrap_full_gc" in line and "pytest" in line
    ]
    assert commands
    assert all("-m integration" in line for line in commands)


def test_gc_root_graph_programs_share_the_session_runtime():
    # 7ec14d388 removed the module fixture that compiled every program on
    # each xdist worker. Each case compiles only its own program against
    # the session's content-addressed runtime, so no worker rebuilds it.
    source = (
        ROOT / "tests/python/gc_production_contract/test_root_graphs.py"
    ).read_text(encoding="utf-8")
    assert "pcc_runtime_archive" in source
    assert 'scope="module"' not in source


def test_fallback_closure_fixture_is_not_rebuilt_by_every_xdist_worker():
    source = (ROOT / "tests/python/test_fallback_baseline.py").read_text(
        encoding="utf-8"
    )
    assert 'xdist_group(name="fallback_baseline")' in source


def test_pcc1_threaded_runtime_fixture_is_not_rebuilt_by_every_xdist_worker():
    source = (ROOT / "tests/python/test_pcc1_threading_gc_runtime.py").read_text(
        encoding="utf-8"
    )
    assert 'xdist_group(name="pcc1_threaded_gc")' in source


@pytest.mark.parametrize("system,machine,admitted", (
    ("darwin", "arm64", True), ("linux", "x86_64", True),
    ("linux", "aarch64", True), ("win32", "AMD64", True),
    ("win32", "arm64", False), ("linux", "riscv64", False),
))
def test_oracle_platform_and_executable_name(monkeypatch, system, machine, admitted):
    from tests.python import test_self_host_oracle_diff as oracle

    monkeypatch.setattr(oracle, "sys", SimpleNamespace(platform=system))
    monkeypatch.setattr(oracle, "platform", SimpleNamespace(machine=lambda: machine))
    assert oracle._supported_self_host() is admitted
    assert oracle._stage_filename("pcc2") == ("pcc2.exe" if system == "win32" else "pcc2")


def test_oracle_checks_windows_python_imports(tmp_path):
    import struct

    from tests.python import test_self_host_oracle_diff as oracle
    from tests.python.test_platform_bootstrap_failure_receipts import _pe_image

    binary = tmp_path / "pcc2.exe"
    image = bytearray(_pe_image())
    # The second section maps the import directory at RVA 0x2000 to 1024.
    struct.pack_into("<I", image, 1024 + 12, 0x2040)
    image[1088:1101] = b"kernel32.dll\0"
    binary.write_bytes(image)
    assert not oracle._links_libpython(binary)
    image[1088:1102] = b"Python315.dll\0"
    binary.write_bytes(image)
    assert oracle._links_libpython(binary)


def test_oracle_accepts_static_elf_and_rejects_malformed_headers(tmp_path):
    from tests.python import test_self_host_oracle_diff as oracle

    binary = tmp_path / "pcc1"
    binary.write_bytes(b"\x7fELF\x02\x01" + bytes(58))
    assert not oracle._links_libpython(binary)
    binary.write_bytes(b"\x7fELF" + bytes(60))
    with pytest.raises(ValueError, match="ELF class"):
        oracle._links_libpython(binary)


def test_self_host_oracle_shares_one_stage1_across_xdist_workers():
    source = (ROOT / "tests/python/test_self_host_oracle_diff.py").read_text(
        encoding="utf-8"
    )
    cache = (ROOT / "tests/runtime_build_cache.py").read_text(encoding="utf-8")
    assert "cached_self_host_oracle_dir()" in source
    assert "self_host_source_key()" in source
    assert "self_backend_object_cache_key()" in source
    assert "PCC_PY_FRONTEND_IR_CACHE_IDENTITY" in source
    assert "PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY" in source
    from scripts.file_lock import exclusive_file_lock
    from tests.python import test_self_host_oracle_diff as oracle

    assert oracle._self_host_artifact_lock is exclusive_file_lock
    assert "os.replace(temporary, pcc1)" in source
    assert "pcc.self-host-test-artifact.v2" in cache
    assert "self-host-oracle" in cache


def test_successor_compiler_check_reports_every_different_program(tmp_path, monkeypatch):
    import subprocess

    from tests.python import test_self_host_oracle_diff as oracle

    def build_and_run(compiler, source, output):
        text = "wrong" if compiler == ["pcc2"] and source.stem in different else source.stem
        return subprocess.CompletedProcess([], 0, text, "")

    monkeypatch.setattr(oracle, "_compile_and_run", build_and_run)
    monkeypatch.setattr(oracle, "_links_libpython", lambda path: False)
    different = ()
    oracle.check_successor_compiler(Path("pcc2"), tmp_path)
    different = ("lambda_add", "nested_def_across_try")
    with pytest.raises(AssertionError) as failure:
        oracle.check_successor_compiler(Path("pcc2"), tmp_path)
    assert all(name + ": " in str(failure.value) for name in different)
    assert "ternary_inline: " not in str(failure.value)


def test_uv_locked_wheel_bundles_a_current_source_pcc1():
    source = (ROOT / "tests/integration/test_uv_locked_pcc_sync.py").read_text(
        encoding="utf-8"
    )

    assert "find_current_pcc1(REPO)" in source
    assert 'REPO / "build" / "bootstrap" / "pcc1"' not in source
