"""Static/focused contract for pcc1 diagnostics and developer tooling."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_tooling_manifest_is_mode_labelled_and_fail_closed():
    from pcc.driver.cli_bootstrap import python_tooling_capabilities_json

    manifest = json.loads(python_tooling_capabilities_json())
    assert manifest["schema"] == "pcc.python-tooling.v1"
    assert manifest["claim_mode"] == "pcc1/pcc-native/self/no-libpython"
    assert {
        "traceback",
        "source-map",
        "inspect",
        "compiler-profile",
        "warning-filters",
    } <= set(manifest["supported"])
    assert manifest["unsupported"] == {
        "interactive-repl": "PCC-CPY-UNSUPPORTED-L3-TOOLING-INTERACTIVE-REPL",
        "line-debugger": "PCC-CPY-UNSUPPORTED-L3-TOOLING-DEBUGGER",
        "runtime-profiler": "PCC-CPY-UNSUPPORTED-L3-TOOLING-PROFILER",
        "coverage": "PCC-CPY-UNSUPPORTED-L3-TOOLING-COVERAGE",
    }


def test_tooling_manifest_cli_is_native_and_machine_readable(capsys):
    from pcc.driver.cli_bootstrap import bootstrap_cli_main

    assert bootstrap_cli_main(["--tooling-capabilities"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "pcc.python-tooling.v1"


def test_traceback_runtime_mirrors_keep_source_line_and_function_frames():
    py_source = (ROOT / "pcc/runtime/py/py_exc_traceback.py").read_text(
        encoding="utf-8"
    )
    for source in (py_source,):
        assert "source_line" in source
        assert "func_name" in source
        assert "line" in source
        assert "Traceback (most recent call last):" in source


def test_inspect_is_not_answered_by_the_compiler():
    """Every function is the module's, which is CPython's file: getsource
    once gave the whole file for a function of the program."""
    inspect_source = (ROOT / "pcc/stdlib/inspect.py").read_text(encoding="utf-8")
    for name in ("signature", "isfunction", "ismethod", "isclass", "getfullargspec", "getsource", "getmro"):
        assert "def " + name + "(" in inspect_source
    inspect_lowering = (ROOT / "pcc/frontends/python/codegen/native_modules.py").read_text(encoding="utf-8")
    assert "getsource" not in inspect_lowering


def test_compiler_profile_schema_names_mode_and_phase(tmp_path, monkeypatch):
    import pcc.driver.cli_bootstrap as cli

    source = tmp_path / "profile.py"
    output = tmp_path / "profile.out"
    profile = tmp_path / "profile.json"
    source.write_text("print('profile')\n", encoding="utf-8")
    monkeypatch.setattr(cli, "_compile_python", lambda *_a, **_k: None)

    assert cli.bootstrap_cli_main(
        ["--profile-json", str(profile), "-o", str(output), str(source)]
    ) == 0
    payload = json.loads(profile.read_text(encoding="utf-8"))
    assert payload["schema"] == "pcc.profile.v1"
    assert payload["metadata"]["entry"] == "cli_bootstrap"
    assert payload["metadata"]["backend"] == "self"
    assert "python_libpython" not in payload["metadata"]
