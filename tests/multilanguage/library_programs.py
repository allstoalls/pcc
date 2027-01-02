"""Execute a language fixture through PCC or its independent reference."""
import os
import shutil
import subprocess
import sys

import pytest

from pcc.driver.cli_core import cli_main


def run_program(language, program, tmp_path, pcc_runtime_archive, monkeypatch):
    name, text, output = program
    source = tmp_path / name
    source.write_text(text, encoding="utf-8")
    exe = tmp_path / ("program.exe" if os.name == "nt" else "program")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    if language in ("go", "rust"):
        monkeypatch.setenv("PATH", "")
        for key in ("GOROOT", "GOMODCACHE", "CARGO_HOME", "RUSTUP_HOME"):
            monkeypatch.setenv(key, str(tmp_path / "absent"))
    assert cli_main([str(source), "-o", str(exe)]) == 0
    result = subprocess.run([str(exe)], cwd=tmp_path, timeout=20, capture_output=True, text=True)
    expected = ("", output) if language == "go" else (output, "")
    assert (result.returncode, result.stdout, result.stderr) == (0, *expected), (result.stdout, result.stderr)


def run_reference(language, program, tmp_path):
    name, text, output = program
    source = tmp_path / name
    source.write_text(text, encoding="utf-8")
    exe = tmp_path / ("reference.exe" if os.name == "nt" else "reference")
    tool = {"python": sys.executable, "go": "go", "rust": "rustc", "typescript": "node",
            "c": "cc", "cpp": "c++", "java": "java", "ocaml": "ocaml", "haskell": "ghc"}[language]
    compiler = shutil.which(tool)
    if not compiler:
        pytest.skip("reference unavailable " + tool)
    if language in ("go", "rust", "c", "cpp", "haskell"):
        flags = {"go": ["build"], "rust": ["--edition", "2021"], "c": ["-std=c11"],
                 "cpp": ["-std=c++17"], "haskell": ["-v0"]}[language]
        subprocess.run([compiler, *flags, "-o", str(exe), str(source)], cwd=tmp_path, check=True, timeout=75,
                       env=dict(os.environ, GOTOOLCHAIN="local", GOPROXY="off", CGO_ENABLED="0"))
        command = [str(exe)]
    elif language in ("java", "ocaml"):
        command = [compiler, str(source)]
    else:
        # The TypeScript input uses ECMAScript syntax and needs no loader.
        command = [compiler, "-"] if language == "typescript" else [compiler, "-I", str(source)]
    result = subprocess.run(command, input=text, cwd=tmp_path, timeout=20, capture_output=True, text=True)
    expected = ("", output) if language == "go" else (output, "")
    assert (result.returncode, result.stdout, result.stderr) == (0, *expected), (result.stdout, result.stderr)
