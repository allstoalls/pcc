"""Run both compilers' native output against a separate CPython oracle.

This is the compact release gate for ``CPY-P0-LANGUAGE-SEMANTIC-COMPATIBILITY``.
It does not replace the exhaustive host-pcc/pcc1 manifests in
``test_self_host_oracle_diff.py``.  Instead it keeps one deliberately small
cross-section of the representation, object-model, exception and suspended-frame
boundaries most likely to diverge between host pcc and pcc1. Only the pcc1
run qualifies the native compiler.
"""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import textwrap

import pytest

from scripts.qualification.cpython_replacement.workloads import ORACLE_BASELINE
from scripts.verify_nolibpython import check_native_linkage
from tests.python.pcc1_gate import find_current_pcc1, repo_root
from tests.python.package_import_program import FILES as PACKAGE_FILES
from tests.py_corpus_support import PYTHON_CORPUS_CASES


REPO = repo_root()


@dataclass(frozen=True)
class LanguageCase:
    name: str
    source: str
    expected_stdout: bytes | None = None
    expected_status: int = 0


_CORPUS_NAMES = (
    "phase2__bignum_object_boundaries",
    "phase2__for_tuple_target",
    "phase3__property_with_validation",
    "phase3__raise_from",
    "phase3__finally_with_raise",
)
_CORPUS_BY_NAME = {case.name: case for case in PYTHON_CORPUS_CASES}


def _corpus_case(name: str) -> LanguageCase:
    case = _CORPUS_BY_NAME[name]
    return LanguageCase(
        name=name,
        source=case.source,
        # A checkout on Windows can end the lines of the file with \r\n.
        expected_stdout=case.expected_stdout and case.expected_stdout.replace(b"\r\n", b"\n"),
        expected_status=case.expected_status,
    )


CUSTOM_CASES = (
    LanguageCase(
        "lazy_import_first_use",
        """
        lazy import missing_language_matrix_module
        print("bound")
        try:
            missing_language_matrix_module.value
        except ModuleNotFoundError as error:
            print(type(error).__name__, str(error))
        """,
        b"bound\nModuleNotFoundError No module named 'missing_language_matrix_module'\n",
    ),
    LanguageCase(
        "unpacking_comprehensions",
        """
        pairs = [(1, 2), (), (3, 4)]
        print([*pair for pair in pairs])
        first = frozendict(a=1, b=2)
        print({**part for part in (first, {"a": 3})})
        print(first["a"], first.copy() is first)
        """,
        b"[1, 2, 3, 4]\n{'a': 3, 'b': 2}\n1 True\n",
    ),
    LanguageCase(
        "cycle_resurrection",
        """
        import gc
        import weakref

        events = []
        saved = []

        class Node:
            def __del__(self):
                events.append("finalized")
                saved.append(self)

        def remember(ref):
            events.append("weak")

        def make():
            node = Node()
            node.link = node
            return weakref.ref(node, remember)

        ref = make()
        gc.collect()
        print(ref() is None, saved[0].link is saved[0], events)
        saved.clear()
        gc.collect()
        print(len(saved), events)
        """,
        b"True True ['weak', 'finalized']\n0 ['weak', 'finalized']\n",
    ),
    LanguageCase(
        "generator_resume_state",
        """
        def values():
            yield 3
            yield 5
            return 8

        it = values()
        print(next(it))
        print(it.send(None))
        try:
            next(it)
        except StopIteration as exc:
            print(exc.value)
        """,
    ),
    LanguageCase(
        "coroutine_send_result",
        """
        async def answer():
            return 42

        task = answer()
        try:
            task.send(None)
        except StopIteration as exc:
            print(exc.value)
        """,
    ),
    LanguageCase(
        "weakref_and_finalizer",
        """
        import gc
        from weakref import ref

        events = []

        class Item:
            def __del__(self):
                events.append("del")

        item = Item()
        weak = ref(item)
        del item
        gc.collect()
        print(weak() is None)
        print(events)
        """,
    ),
    LanguageCase(
        "thread_local_exception_state",
        """
        from threading import Lock, Thread

        results = []
        lock = Lock()

        def worker(label: str) -> None:
            try:
                raise ValueError(label)
            except ValueError as exc:
                lock.acquire()
                results.append(str(exc))
                lock.release()

        first = Thread(target=worker, args=("first",))
        second = Thread(target=worker, args=("second",))
        first.start()
        second.start()
        first.join()
        second.join()
        results.sort()
        print(results)
        """,
    ),
    LanguageCase(
        "search_in_displays",
        """
        NAMES = ("x", "y")

        def searched(value, *more):
            return (value in {"a", "b"}, value not in {1, 2, 3}, value in {*NAMES, "z"}, value in ("a", None),
                    value in [*more, "y"], value in {**{"a": 1}, "b": 2})

        for value in ("a", "b", "x", "z", 1, 2.0, True, None, (1,), 2 ** 70):
            print(searched(value), searched(value, "a", value))
        try:
            [] in {"a", "b"}
        except TypeError as error:
            print(type(error).__name__)
        """,
    ),
    LanguageCase(
        "import_and_reflection",
        """
        import json

        class Box:
            def __init__(self, value: int):
                self.value = value

        box = Box(7)
        payload = json.loads('{"items": [2, 3, 5]}')
        print(getattr(box, "value"))
        print(sum(payload["items"]))
        print(type(box).__name__)
        """,
    ),
)


LANGUAGE_CASES = tuple(_corpus_case(name) for name in _CORPUS_NAMES) + CUSTOM_CASES


def _source(case: LanguageCase) -> str:
    return textwrap.dedent(case.source).lstrip()


def _run_cpython(case: LanguageCase, directory: Path) -> tuple[Path, subprocess.CompletedProcess[bytes]]:
    assert sys.implementation.name == "cpython"
    assert "CPython " + ".".join(map(str, sys.version_info[:3])) == ORACLE_BASELINE
    assert not sysconfig.get_config_var("Py_GIL_DISABLED")
    source = directory / (case.name + ".py")
    source.write_text(_source(case), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(source)],
        cwd=str(directory),
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == case.expected_status, result.stderr.decode(
        "utf-8", errors="replace"
    )
    if case.expected_stdout is not None:
        # Windows ends printed lines with \r\n; the native run is compared
        # with this CPython run and not with the table.
        assert result.stdout.replace(b"\r\n", b"\n") == case.expected_stdout
    return source, result


@pytest.mark.parametrize("case", LANGUAGE_CASES, ids=lambda case: case.name)
def test_language_matrix_has_separate_cpython_oracle(tmp_path: Path, case: LanguageCase) -> None:
    _run_cpython(case, tmp_path)


@pytest.fixture(scope="session")
def current_pcc1() -> Path:
    binary = find_current_pcc1(REPO)
    if binary is None:
        pytest.fail(
            "the native language matrix needs a current Stage1 pcc1"
        )
    check_native_linkage(binary)
    return binary


def _compare_native(case: LanguageCase, executable: Path, oracle: subprocess.CompletedProcess[bytes]) -> None:
    check_native_linkage(executable)
    env = {key: os.environ[key] for key in ("LANG", "LC_ALL", "SYSTEMROOT") if key in os.environ}
    env.update(PATH="/nonexistent", PCC_WITH_THREADS="1")
    result = subprocess.run(
        [str(executable)], cwd=executable.parent, env=env,
        capture_output=True, timeout=60, check=False,
    )
    assert (result.returncode, result.stdout, result.stderr) == (
        oracle.returncode, oracle.stdout, oracle.stderr
    ), case.name


@pytest.mark.integration
@pytest.mark.parametrize("case", LANGUAGE_CASES, ids=lambda case: case.name)
def test_host_pcc_self_no_libpython_language_matrix(tmp_path, case, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source, oracle = _run_cpython(case, tmp_path)
    executable = tmp_path / "program.out"
    compile_python(
        str(source), str(executable), backend="self",
        ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive),
    )
    _compare_native(case, executable, oracle)


@pytest.mark.pcc_gate(probe="pcc1")
@pytest.mark.parametrize("case", LANGUAGE_CASES, ids=lambda case: case.name)
def test_current_pcc1_self_no_libpython_language_matrix(tmp_path, case, current_pcc1, pcc_runtime_archive):
    source, oracle = _run_cpython(case, tmp_path)
    executable = tmp_path / "program.out"
    env = os.environ.copy()
    env.update(
        PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
        PCC_HOST_PYTHON=os.devnull,
        PCC_HOST_PCC=os.devnull,
        PCC_RUNTIME_CC=os.devnull,
    )
    result = subprocess.run(
        [
            str(current_pcc1), "--backend", "self", "--ir-scaffold=on",
            str(source), "-o", str(executable),
        ],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=180, check=False,
    )
    assert result.returncode == 0, (
        f"current pcc1 failed to compile language case {case.name}\n"
        f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )
    assert executable.is_file()
    _compare_native(case, executable, oracle)


def test_imports_between_package_modules_match_cpython(
    tmp_path: Path, python_program_compiler, pcc_runtime_archive: Path,
) -> None:
    """Relative, cyclic, late, failing and star imports of one source tree."""
    for name, text in PACKAGE_FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    source = tmp_path / "main.py"
    executable = tmp_path / "main.out"
    env = {name: value for name, value in os.environ.items() if name not in ("LC_ALL", "PYTHONPATH")}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    oracle = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
    )
    assert (oracle.returncode, oracle.stderr) == (0, "")
    python_program_compiler(
        str(source), str(executable), backend="self", runtime_archive=pcc_runtime_archive,
    )
    result = subprocess.run(
        [str(executable)], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, oracle.stdout, "")
