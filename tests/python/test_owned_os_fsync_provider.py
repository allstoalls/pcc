"""Reference semantics for the owned os.fsync source provider.

CPython and the native program execute the same control, the latter with an
explicit source-matched archive.
"""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
CONTROL = ROOT / 'tests/fixtures/owned_output_writer/native_fsync_provider.py'


def test_control_describes_cpython(tmp_path):
    spec = importlib.util.spec_from_file_location('fsync_control', CONTROL)
    control = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(control)
    control.main(str(tmp_path / 'reference'))


@pytest.mark.integration
def test_owned_fsync_provider_native_all_collectors(
        tmp_path, monkeypatch, pcc_runtime_archive, python_program_compiler):
    monkeypatch.setenv('PCC_TEST_NO_NATIVE_PROVISIONING', '1')
    monkeypatch.setenv('PCC_NO_AUTO_PCC1', '1')
    monkeypatch.setenv('PCC_PYTHON_IR_PASSES', 'off')
    binary = tmp_path / 'native_fsync_provider'
    python_program_compiler(str(CONTROL), str(binary), backend='self',
                            ir_scaffold_mode='on', runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        path = tmp_path / ('gc' + str(backend))
        result = subprocess.run([str(binary), str(path)], capture_output=True, text=True,
                                timeout=30, env=dict(os.environ, PCC_GC_BACKEND=str(backend),
                                PCC_GC_REFCOUNT_PROVENANCE_PROBE='2'))
        assert (result.returncode, result.stdout, result.stderr) == (0, 'OWNED_FSYNC_PROVIDER_OK\n', ''), (
            backend, result.returncode, result.stdout, result.stderr)
        assert not path.exists()
