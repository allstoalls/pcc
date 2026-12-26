"""Replay the original scalar configuration independently of the reference process."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.bootstrap_parity import native_environment
from scripts.numpy_meson_renderer import MESONBUILD_SHA256, render_scalar_header
from scripts.numpy_private_config_plan import plan
from scripts.numpy_source_config import render_command
from scripts.numpy_source_frontier import MANIFEST, digest
from scripts.numpy_source_private_config import CPU_TEMPLATE
from tests.integration.pcc_native_e2e import REPO, pcc1_binary

pytestmark = [pytest.mark.integration, pytest.mark.pcc_gate(env="PCC_RUN_NUMPY_L4_INTEGRATION")]


@pytest.mark.parametrize("compiler", ["pcc0", "pcc1"])
def test_stock_cpu_header(tmp_path, compiler):
    if os.environ.get("PCC_RUN_NUMPY_L4_INTEGRATION") != "1":
        pytest.fail("set PCC_RUN_NUMPY_L4_INTEGRATION=1 to compile the stock Meson renderer")
    source = REPO / "projects" / "numpy-2.4.4"
    values = plan(source, json.loads(MANIFEST.read_text()))["cpu_values"]
    archive = Path(os.environ["PCC_RUNTIME_ARCHIVE"])
    native = pcc1_binary() if compiler == "pcc1" else None
    data, proof = render_scalar_header(source, tmp_path / "owned", compiler=native, archive=archive)
    assert proof["owner"] == compiler
    assert proof["mesonbuild_sha256"] == MESONBUILD_SHA256
    assert proof["compiler_sha256"] == (digest(native) if native else None)
    assert proof["runtime_sha256"] == digest(archive)
    output = tmp_path / "oracle.h"
    inputs = tmp_path / "oracle.json"
    inputs.write_text(json.dumps(values))
    subprocess.run(
        render_command(source, source / CPU_TEMPLATE, output, inputs, interpreter=sys.executable),
        env=native_environment({}, tmp_path), cwd=tmp_path, check=True, timeout=60,
    )
    assert data == output.read_bytes()
    assert proof["header_sha256"] == digest(output)
