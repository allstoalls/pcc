import json
import sys
from pathlib import Path

import pytest

from tests.corpus_manifest import runtime_cases_except
from tests.gcc_torture_cases import (
    GCC_TORTURE_PLATFORMS,
    gcc_torture_applies,
    gcc_torture_platform,
    gcc_torture_program,
    gcc_torture_refusals,
    run_native_and_pcc,
    run_pcc,
    without_crash_report,
)

REPO_ROOT = Path(__file__).absolute().parents[2]
GCC_TORTURE_DIR = REPO_ROOT / "projects" / "gcc-torture-execute"
GCC_TORTURE_MANIFEST_PATH = REPO_ROOT / "tests" / "gcc_torture_manifest.json"
GCC_TORTURE_MANIFEST = json.loads(GCC_TORTURE_MANIFEST_PATH.read_text(encoding="utf-8"))
GCC_TORTURE_GAPS_PATH = REPO_ROOT / "tests" / "gcc_torture_gaps.json"
#: What pcc does not support yet, with the message of its refusal: {case: message}.
#: Such a program has a test of its own here. All others are run and compared.
GCC_TORTURE_REFUSED = {
    case: message
    for case, message in gcc_torture_refusals(GCC_TORTURE_GAPS_PATH, gcc_torture_platform()).items()
    if any(case in cases for cases in GCC_TORTURE_MANIFEST.values())
}

GCC_TORTURE_RUNTIME_EXACT_MATCH_CASES = GCC_TORTURE_MANIFEST.get(
    "runtime_exact_match", []
)
GCC_TORTURE_RUNTIME_RETURNCODE_CASES = GCC_TORTURE_MANIFEST.get(
    "runtime_returncode_match_only", []
)
GCC_TORTURE_RUNTIME_COMPARISON_CASES = (
    GCC_TORTURE_RUNTIME_EXACT_MATCH_CASES
    + runtime_cases_except(
        GCC_TORTURE_MANIFEST,
        {
            "runtime_exact_match",
            "runtime_returncode_match_only",
            "runtime_both_fail",
            "runtime_native_fail_pcc_pass",
            "runtime_native_pass_pcc_fail",
        },
    )
)
GCC_TORTURE_RUNTIME_BOTH_FAIL_CASES = GCC_TORTURE_MANIFEST.get("runtime_both_fail", [])
GCC_TORTURE_RUNTIME_NATIVE_FAIL_PCC_PASS_CASES = GCC_TORTURE_MANIFEST.get(
    "runtime_native_fail_pcc_pass", []
)
GCC_TORTURE_RUNTIME_NATIVE_PASS_PCC_FAIL_CASES = GCC_TORTURE_MANIFEST.get(
    "runtime_native_pass_pcc_fail", []
)
GCC_TORTURE_RUNTIME_TIMEOUT_CASES = GCC_TORTURE_MANIFEST.get("runtime_timeout", [])

pytestmark = pytest.mark.integration


def _program_name(relative_path: str) -> str:
    """Cases of one program share a worker, which builds the program once."""
    return gcc_torture_program(_case_path(relative_path))[0].relative_to(GCC_TORTURE_DIR).as_posix()


def _case_params(cases, refused=False):
    return [
        pytest.param(
            relative_path,
            marks=pytest.mark.xdist_group(name=f"gcc_torture:{_program_name(relative_path)}"),
        )
        for relative_path in cases
        if refused == (relative_path in GCC_TORTURE_REFUSED)
        and gcc_torture_applies(_case_path(relative_path), gcc_torture_platform())
    ]


def _case_path(relative_path: str) -> Path:
    return GCC_TORTURE_DIR / relative_path


def _lacks_a_gcc_builtin(native_result):
    """Whether Apple's clang could not link a program that calls GCC's own builtins.

    ``__builtin_puts`` is one of them. The programs of the suite abort on a
    wrong result, so without a reference the status has to be 0.
    """
    last = native_result.stages[-1]
    return (sys.platform == "darwin" and last.stage == "link" and last.returncode != 0
            and '"___builtin_' in last.stderr)


if GCC_TORTURE_RUNTIME_RETURNCODE_CASES:

    @pytest.mark.parametrize(
        "relative_path", _case_params(GCC_TORTURE_RUNTIME_RETURNCODE_CASES)
    )
    def test_gcc_torture_runtime_returncode_matches_native(relative_path):
        case_path = _case_path(relative_path)
        assert case_path.is_file(), f"missing gcc torture case: {case_path}"

        native_result, pcc_result = run_native_and_pcc(case_path, REPO_ROOT)

        pcc_result.require_execution("owned pcc")
        if _lacks_a_gcc_builtin(native_result):
            assert pcc_result.returncode == 0, pcc_result.stderr
            return
        native_result.require_execution("host reference")

        assert (
            pcc_result.returncode == native_result.returncode
        ), f"{relative_path} return code mismatch:\nnative={native_result.returncode}\npcc={pcc_result.returncode}\npcc stderr:\n{pcc_result.stderr}"


if GCC_TORTURE_RUNTIME_COMPARISON_CASES:

    @pytest.mark.parametrize(
        "relative_path", _case_params(GCC_TORTURE_RUNTIME_COMPARISON_CASES)
    )
    def test_gcc_torture_runtime_matches_native_exactly(relative_path):
        case_path = _case_path(relative_path)
        assert case_path.is_file(), f"missing gcc torture case: {case_path}"

        native_result, pcc_result = run_native_and_pcc(case_path, REPO_ROOT)

        native_result.require_execution("host reference")
        pcc_result.require_execution("owned pcc")

        assert (
            pcc_result.returncode == native_result.returncode
        ), f"{relative_path} return code mismatch:\nnative={native_result.returncode}\npcc={pcc_result.returncode}\npcc stderr:\n{pcc_result.stderr}"
        assert (
            pcc_result.stdout == native_result.stdout
        ), f"{relative_path} stdout mismatch:\nnative={native_result.stdout!r}\npcc={pcc_result.stdout!r}"
        assert (
            without_crash_report(pcc_result.stderr, native_result.returncode) == native_result.stderr
        ), f"{relative_path} stderr mismatch:\nnative={native_result.stderr!r}\npcc={pcc_result.stderr!r}"


if GCC_TORTURE_RUNTIME_BOTH_FAIL_CASES:

    @pytest.mark.parametrize(
        "relative_path", _case_params(GCC_TORTURE_RUNTIME_BOTH_FAIL_CASES)
    )
    def test_gcc_torture_runtime_both_native_and_pcc_reject_case(relative_path):
        case_path = _case_path(relative_path)
        assert case_path.is_file(), f"missing gcc torture case: {case_path}"

        native_result, pcc_result = run_native_and_pcc(case_path, REPO_ROOT)

        native_result.require_execution("host reference")
        pcc_result.require_execution("owned pcc")

        assert (
            native_result.returncode != 0
        ), f"native runtime unexpectedly succeeded for {relative_path}"
        assert pcc_result.returncode != 0, f"pcc unexpectedly accepted {relative_path}"


if GCC_TORTURE_RUNTIME_NATIVE_FAIL_PCC_PASS_CASES:

    @pytest.mark.parametrize(
        "relative_path", _case_params(GCC_TORTURE_RUNTIME_NATIVE_FAIL_PCC_PASS_CASES)
    )
    def test_gcc_torture_runtime_native_rejects_but_pcc_accepts_case(relative_path):
        case_path = _case_path(relative_path)
        assert case_path.is_file(), f"missing gcc torture case: {case_path}"

        native_result, pcc_result = run_native_and_pcc(case_path, REPO_ROOT)

        # The programs check themselves. Clang fails these; GCC runs most of
        # them, and then its output is compared too.
        pcc_result.require_execution("owned pcc")
        assert (
            pcc_result.returncode == 0
        ), f"pcc unexpectedly rejected {relative_path}:\n{pcc_result.stderr}"
        if native_result.executed and native_result.returncode == 0:
            assert (pcc_result.stdout, pcc_result.stderr) == (native_result.stdout, native_result.stderr)


if GCC_TORTURE_RUNTIME_NATIVE_PASS_PCC_FAIL_CASES:

    @pytest.mark.parametrize(
        "relative_path", _case_params(GCC_TORTURE_RUNTIME_NATIVE_PASS_PCC_FAIL_CASES)
    )
    def test_gcc_torture_runtime_native_accepts_but_pcc_rejects_case(relative_path):
        case_path = _case_path(relative_path)
        assert case_path.is_file(), f"missing gcc torture case: {case_path}"

        native_result, pcc_result = run_native_and_pcc(case_path, REPO_ROOT)

        native_result.require_execution("host reference")
        pcc_result.require_execution("owned pcc")

        assert (
            native_result.returncode == 0
        ), f"native runtime unexpectedly rejected {relative_path}:\n{native_result.stderr}"
        assert pcc_result.returncode != 0, f"pcc unexpectedly accepted {relative_path}"


if GCC_TORTURE_REFUSED:

    @pytest.mark.parametrize("relative_path", _case_params(sorted(GCC_TORTURE_REFUSED), refused=True))
    def test_gcc_torture_gap_is_refused_with_its_message(relative_path):
        """pcc names what it lacks and never builds a wrong program instead.

        A program that builds now leaves gcc_torture_gaps.json. The ordinary
        comparison takes it from there.
        """
        result = run_pcc(_case_path(relative_path), REPO_ROOT)
        assert result.stages[-1].stage in ("compile", "link"), (
            f"pcc builds {relative_path} now: remove it from {GCC_TORTURE_GAPS_PATH.name}")
        assert result.returncode != 0 and GCC_TORTURE_REFUSED[relative_path] in result.stderr, (
            f"{relative_path} is refused with another message:\n{result.stderr}")


def test_gcc_torture_gaps_name_known_programs_once_for_each_platform():
    seen = set()
    for gap in json.loads(GCC_TORTURE_GAPS_PATH.read_text(encoding="utf-8")):
        assert gap["gap"] and gap["message"] and gap["platforms"] and gap["cases"]
        assert set(gap["platforms"]) <= set(GCC_TORTURE_PLATFORMS)
        for case in gap["cases"]:
            assert _case_path(case).is_file(), f"missing gcc torture case: {case}"
            for platform in gap["platforms"]:
                assert (case, platform) not in seen, f"{case} is listed twice for {platform}"
                seen.add((case, platform))


def test_gcc_torture_runtime_timeout_cases_are_explicitly_tracked():
    for relative_path in GCC_TORTURE_RUNTIME_TIMEOUT_CASES:
        assert _case_path(
            relative_path
        ).is_file(), f"missing gcc torture timeout case: {relative_path}"


def test_gcc_torture_manifest_covers_all_cases():
    manifest_files = {}
    duplicate_categories = {}
    for category, cases in GCC_TORTURE_MANIFEST.items():
        for case in cases:
            previous_category = manifest_files.setdefault(case, category)
            if previous_category != category:
                duplicate_categories.setdefault(case, {previous_category}).add(category)

    assert (
        not duplicate_categories
    ), f"duplicate manifest categories: {duplicate_categories}"

    actual_files = {
        path.relative_to(GCC_TORTURE_DIR).as_posix()
        for path in GCC_TORTURE_DIR.rglob("*.c")
    }
    assert set(manifest_files) == actual_files
