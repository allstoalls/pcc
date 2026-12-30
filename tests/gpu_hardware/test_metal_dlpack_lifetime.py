"""Real pcc1 DLPack/Metal ownership."""

from __future__ import annotations

import pytest

from tests.gpu_hardware.test_metal_dlpack_pcc1 import (
    run_pcc1_dlpack_capsule_gate,
)


pytestmark = [
    pytest.mark.pcc_gate(probe="metal"),
    pytest.mark.pcc_gate(env="PCC_CURRENT_PCC1"),
]


def test_pcc1_dlpack_real_metal_device_lifetime(
    tmp_path,
    monkeypatch,
):
    backend_dir = tmp_path / "gc0"
    backend_dir.mkdir()
    run_pcc1_dlpack_capsule_gate(backend_dir)

