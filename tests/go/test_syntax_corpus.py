"""Real Go is accepted, or stops at a declared capability boundary.

The files of the pinned upstream projects, and with a reference toolchain its
whole standard library, compile with Go. A GoDiagnostic there calls valid Go a
source error, so only an UnsupportedGo may stop the parser.
"""
import os
from pathlib import Path
import subprocess

import pytest

from pcc.frontends.go import UnsupportedGo
from pcc.frontends.go.syntax import GoParser

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = ("projects/go-enry-2.9.6", "projects/datasketches-go-0.3.0")


def source_errors(paths):
    """Files that parse, files at a boundary, and what else the parser raised."""
    accepted, declared, failures = 0, 0, []
    for path in paths:
        try:
            GoParser().parse(path.read_text(encoding="utf-8"), str(path), require_main=False)
            accepted += 1
        except UnsupportedGo:
            declared += 1
        except Exception as error:
            failures.append(f"{type(error).__name__}: {error}"[-300:])
    return accepted, declared, failures


@pytest.mark.parametrize("project", PROJECTS)
def test_upstream_project_has_no_syntax_errors(project):
    paths = sorted((ROOT / project).rglob("*.go"))
    accepted, declared, failures = source_errors(paths)
    assert paths
    assert failures == []
    # Most of a real package is ordinary syntax, not a declared gap.
    assert accepted > declared


@pytest.mark.integration
@pytest.mark.pcc_gate(env="PCC_GO_REFERENCE")
@pytest.mark.parametrize("shard", range(6))
def test_reference_standard_library_has_no_syntax_errors(shard):
    root = subprocess.run([os.environ["PCC_GO_REFERENCE"], "env", "GOROOT"],
                          capture_output=True, text=True, check=True).stdout.strip()
    paths = sorted(path for path in Path(root, "src").rglob("*.go") if "testdata" not in path.parts)
    assert len(paths) > 5000
    accepted, declared, failures = source_errors(paths[shard::6])
    assert failures == []
    assert accepted > 20 * declared
