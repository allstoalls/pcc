"""The whole upstream test program of TinyXML2 11.0.0, built from its unchanged sources on macOS arm64.

The command line of host pcc compiles and links the two sources with owned
code. test_cpp_projects.py holds the same project for the other platforms.
"""
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.cpp.darwin_execution import UNAVAILABLE
from tests.cpp.project_cases import assert_project_outcome, load_project, materialize_project, run_project

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_upstream_test_program_passes_with_owned_compile_and_link(tmp_path):
    fixture = load_project(variant='upstream-tests')
    units = materialize_project(fixture, tmp_path / 'source')
    assert [unit.name for unit in units] == ['tinyxml2.cpp', 'xmltest.cpp']
    program = tmp_path / 'xmltest'
    command = [sys.executable, '-m', 'pcc', '--backend', 'self', '--separate-tus', '--no-cache',
               '--cpp-arg=-std=' + fixture.standard, *('--cpp-arg=-D' + name for name in fixture.preprocessor_definitions),
               str(tmp_path / 'source'), '-o', str(program)]
    built = subprocess.run(command, capture_output=True, text=True, timeout=600,
                           env=dict(os.environ, PYTHONPATH=str(ROOT), PCC_NO_AUTO_PCC1='1'))
    assert built.returncode == 0, built.stdout + built.stderr
    assert assert_project_outcome(run_project(fixture, program, tmp_path / 'run', owner='host-pcc0'), fixture)
