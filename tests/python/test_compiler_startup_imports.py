"""Modules that every compiler process loads must stay cheap to load."""

import subprocess
import sys

import pytest


@pytest.mark.parametrize("entry", [
    "pcc.frontends.python.pipeline",
    "pcc.frontends.python.pipeline_frontend_worker_execution",
    "pcc.frontends.python.codegen.layer1",
])
def test_startup_does_not_load_the_text_optimizer(entry):
    # Loading these compiles about ninety regular expressions, which took half
    # of the startup of each native compiler process.
    code = (
        "import importlib, sys\n"
        "importlib.import_module(" + repr(entry) + ")\n"
        "print(sorted(name for name in sys.modules if name.startswith('pcc.ir.optimization.')))\n"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    loaded = set(eval(result.stdout))
    assert loaded <= {"pcc.ir.optimization.text_tokens"}
