"""Replay NumPy's original C loops through both uncached compiler paths."""

import hashlib
import json
import os
from pathlib import Path
import subprocess

import pytest

from pcc.frontends.c.evaluator.native_artifact import (
    REQUEST_SCHEMA,
    RESPONSE_SCHEMA,
    artifact_from_wire,
    compile_request,
)
from pcc.frontends.python.pipeline_targets import host_target_triple
from pcc.package.build_exec import _materialize_pcc_capi_include, _pcc_runtime_include_dir
from scripts import numpy_compile_census as census
from scripts.bootstrap_parity import _checked_pass_report, native_environment
from scripts.verify_nolibpython import check_native_linkage
from tests.integration.pcc_native_e2e import REPO, pcc1_binary


pytestmark = [pytest.mark.integration, pytest.mark.pcc_gate(env="PCC_RUN_NUMPY_L4_INTEGRATION")]


def _compare_artifacts(unit, includes, target, compiler, directory):
    source = Path(unit["source"])
    options = [f"-I{path}" for path in [*includes, *unit["includes"]]]
    request = {
        "schema": REQUEST_SCHEMA,
        "unit": {"name": source.name, "path": str(source), "source": source.read_text()},
        "base_dir": str(source.parent), "use_system_cpp": False, "include_dirs": [],
        "cpp_args": options + unit["defines"], "cache_dir": None, "use_compile_cache": False,
        "frontend_opt_level": 2, "backend_sig": None, "target_triple": target,
        "fsanitize": None, "evaluation_entry": None,
    }
    inputs = directory / "request.json"
    output = directory / "response.json"
    raw = json.dumps(request, sort_keys=True).encode("utf-8")
    inputs.write_bytes(raw)
    reference = compile_request(request)
    env = native_environment(dict(os.environ, PCC_REPO_ROOT=str(REPO),
                                  PCC_SOURCE_ROOT=str(REPO), PYTHONPATH=""), directory)
    subprocess.run(
        [str(compiler), "--pcc-c-unit-artifact-worker", str(inputs), str(output)],
        cwd=REPO, env=env, check=True, timeout=80,
    )
    response = json.loads(output.read_bytes())
    assert response["schema"] == RESPONSE_SCHEMA and response["outcome"] == "passed"
    assert response["request_sha256"] == hashlib.sha256(raw).hexdigest()
    actual = artifact_from_wire(response["artifact"], source.name)
    expected = _checked_pass_report(reference["pass_report"], "pcc0")
    observed = _checked_pass_report(actual["pass_report"], "pcc1")
    assert observed == expected, unit["output"]
    assert all(row["runs"] and not row["skips"] for row in observed["passes"].values())
    for field in ("ir_text", "external_defs", "func_return_types", "function_symbols", "return_type"):
        assert actual[field] == reference[field], (unit["output"], field)


def test_numpy_xerbla_optimizer_parity(tmp_path, monkeypatch):
    if os.environ.get("PCC_RUN_NUMPY_L4_INTEGRATION") != "1":
        pytest.fail("set PCC_RUN_NUMPY_L4_INTEGRATION=1 to replay NumPy's configured C sources")
    compiler = pcc1_binary().resolve(strict=True)
    check_native_linkage(compiler)
    source = (REPO / "projects" / "numpy-2.4.4").resolve(strict=True)
    build = source / "build" / "pcc-package" / "meson-build"
    generated = tmp_path / "generated"
    census.copy_generated(build, generated, replay_cython=True)
    census.use_scalar_configuration(source, generated)
    units = [u for u in census.read_units(build, generated)
             if Path(u["source"]).name == "python_xerbla.c"]
    # One core source and one LAPACK source with two different Meson targets.
    assert len(units) == len({u["output"] for u in units}) == 3
    assert len({u["source"] for u in units}) == 2
    includes = [_materialize_pcc_capi_include(tmp_path, execute=True), _pcc_runtime_include_dir()]
    target = host_target_triple()
    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.setenv("PCC_DISABLE_PARALLEL", "1")
    monkeypatch.setenv("PCC_C_WARN_IMPLICIT_DECLARATIONS", "1")
    for index, unit in enumerate(units):
        directory = tmp_path / str(index)
        directory.mkdir()
        _compare_artifacts(unit, includes, target, compiler, directory)
        objects = []
        for name, tool in (("pcc0", None), ("pcc1", compiler)):
            dest = directory / name
            result = census.compile_unit(unit, dest, includes, target, tool)
            assert result["status"] == "object", result
            objects.append((dest / unit["output"]).read_bytes())
        assert objects[0] and objects[0] == objects[1], unit["output"]
