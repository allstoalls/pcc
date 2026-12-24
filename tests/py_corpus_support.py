"""Pure discovery and oracle data for the checked-in Python corpus."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path


PY_CORPUS_ROOT = Path(__file__).absolute().parent / "py_corpus"


@dataclass(frozen=True)
class PythonCorpusCase:
    name: str
    source_path: Path
    source: str
    expected_stdout: bytes
    expected_status: int


def collect_python_corpus_cases() -> tuple[PythonCorpusCase, ...]:
    if not PY_CORPUS_ROOT.is_dir():
        raise RuntimeError(f"py_corpus not found: {PY_CORPUS_ROOT}")
    cases: list[PythonCorpusCase] = []
    for phase in sorted(PY_CORPUS_ROOT.iterdir()):
        if not phase.is_dir() or not phase.name.startswith("phase"):
            continue
        for case_dir in sorted(phase.iterdir()):
            source = case_dir / "source.py"
            stdout = case_dir / f"expected.{sys.platform}.stdout"
            if not stdout.is_file():
                stdout = case_dir / "expected.stdout"
            status = case_dir / "expected.status"
            if not (
                case_dir.is_dir()
                and source.is_file()
                and stdout.is_file()
                and status.is_file()
            ):
                continue
            relative = case_dir.relative_to(PY_CORPUS_ROOT).as_posix()
            cases.append(
                PythonCorpusCase(
                    name=relative.replace("/", "__"),
                    source_path=source,
                    source=source.read_text(encoding="utf-8"),
                    # Text output ends its lines as the platform does.
                    expected_stdout=stdout.read_bytes().replace(b"\n", os.linesep.encode()),
                    expected_status=int(status.read_text(encoding="utf-8").strip()),
                )
            )
    return tuple(cases)


PYTHON_CORPUS_CASES = collect_python_corpus_cases()

# extern() names a C library function. A Linux program is static and a Windows
# program links named system DLLs, so only macOS supplies these two.
HOST_C_LIBRARY_CASES = ("phase6c__extern_abs", "phase6c__extern_getpid")


def corpus_marks(name: str) -> list:
    """The pytest marks of the corpus program ``name``."""
    import pytest

    return [pytest.mark.pcc_gate(platforms=("darwin",))] if name in HOST_C_LIBRARY_CASES else []
