"""What only CPython runs brings no process pool into a native program."""
from __future__ import annotations

from pathlib import Path

from pcc.frontends.python import pipeline_dependency_closure as closure

_ROOT = Path(__file__).resolve().parents[2]
_POOL = "concurrent.futures.process"


def test_a_pool_that_only_cpython_uses_is_not_linked():
    used = "from concurrent.futures import ProcessPoolExecutor\n"
    assert _POOL in closure._named_provider_edges("program", used)
    guarded = 'import sys\nif sys.implementation.name != "pcc":\n    ' + used + "print(1)\n"
    assert _POOL not in closure._named_provider_edges("program", guarded)
    assert _POOL in closure._named_provider_edges("program", guarded.replace("!=", "=="))


def test_the_native_compiler_has_no_process_pool():
    for path in sorted((_ROOT / "pcc").glob("frontends/c/**/*.py")):
        source = path.read_text(encoding="utf-8")
        assert _POOL not in closure._named_provider_edges("pcc." + path.stem, source), path
        text = closure._without_inactive_runtime_imports(source)
        assert "multiprocessing" not in closure._iter_source_import_specs(text, top_level_only=False), path
