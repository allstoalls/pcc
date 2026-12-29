"""Generic pure/native package ABI matrix through one current pcc1."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.bootstrap_parity import native_environment
from scripts.verify_nolibpython import linked_libraries
from tests.integration.numpy_native_import import check_numpy_program, numpy_package_site, numpy_site_is_built
from tests.integration.pcc_native_e2e import compile_run_assert_no_libpython, install_pcc_native
from tests.integration.test_pcc1_scientific_build_replacement import (
    SIMPLEJSON_SDIST_SHA256,
    pinned_simplejson_sdist,
)
from tests.python.pcc1_gate import find_current_pcc1


pytestmark = [pytest.mark.integration, pytest.mark.pcc_gate(probe="pcc1")]

REPO = Path(__file__).resolve().parents[2]
WHEEL_DIR = REPO / "tests" / "fixtures" / "packages"


@pytest.fixture
def compiler(tmp_path, monkeypatch):
    """Use one image for installation, provenance checks and compilation."""
    pcc1 = find_current_pcc1(REPO)
    assert pcc1 is not None, "receipt-current pcc1 is required"
    pcc1 = pcc1.resolve(strict=True)
    for name, value in native_environment({}, tmp_path).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("PCC1_BINARY", str(pcc1))
    monkeypatch.setenv("PYTHONPATH", "")
    monkeypatch.setenv("PCC_PACKAGE_SITE", "")
    return pcc1


def test_pure_python_wheel_uses_explicit_non_native_capability_profile(
    tmp_path: Path, compiler: Path,
) -> None:
    wheel = WHEEL_DIR / "wheel-0.45.1-py3-none-any.whl"
    assert wheel.is_file(), f"missing pinned wheel fixture: {wheel}"
    site = tmp_path / "site"
    report = install_pcc_native(
        compiler,
        "wheel",
        find_links=[WHEEL_DIR],
        target=site,
        timeout=300,
    )
    manifest = report["installs"][0]
    assert manifest["manifest_schema"] == "pcc.package-manifest.v1"
    assert manifest["capability_profile"]["execution_mode"] == "pcc-native"
    assert manifest["install_success"] is True
    assert manifest["uses_cpython_extension_abi"] is False
    assert manifest["native_package_claim"] is False
    compile_run_assert_no_libpython(
        compiler,
        tmp_path,
        label="pure_wheel",
        driver_src="import wheel\nprint(wheel.__version__)\n",
        compile_site=str(site),
        expected_stdout="0.45.1",
    )


# Needs the pinned source archive, and only the Darwin arm64 linker makes an
# extension from pcc's own objects.
@pytest.mark.pcc_gate(env="PCC_SIMPLEJSON_411_SDIST", platforms=("darwin",), machines=("arm64",))
def test_real_simplejson_source_extension_is_pcc_native(
    tmp_path: Path, compiler: Path,
) -> None:
    sdist = pinned_simplejson_sdist()
    site = tmp_path / "site"
    report = install_pcc_native(
        compiler,
        str(sdist),
        find_links=(),
        target=site,
        timeout=600,
    )
    manifest = report["installs"][0]
    assert manifest["manifest_schema"] == "pcc.package-manifest.v1"
    assert manifest["capability_profile"]["execution_mode"] == "pcc-native"
    assert manifest["install_success"] is True
    assert manifest["uses_cpython_extension_abi"] is False
    assert manifest["artifact_sha256"] == SIMPLEJSON_SDIST_SHA256
    assert manifest["linkage_native_package_claim"] is True
    assert manifest["build_report"]["build_ownership"] == "owned"
    assert manifest["build_report"]["host_assisted"] is False
    speedups, = (site / "simplejson").glob("_speedups.pcc*-pcc_native-*.so")
    assert not any("python" in lib.lower() for lib in linked_libraries(speedups.read_bytes()))
    compile_run_assert_no_libpython(
        compiler,
        tmp_path,
        label="simplejson_package",
        expected_extensions=(speedups.resolve(strict=True),),
        compile_site=str(site),
        driver_src=(
            "import simplejson\n"
            "import simplejson.decoder as decoder\n"
            "import simplejson.encoder as encoder\n"
            "import simplejson.scanner as scanner\n"
            "native = (scanner.c_make_scanner is not None "
            "and decoder.c_scanstring is not None "
            "and encoder.c_make_encoder is not None)\n"
            "payload = {'items': [1, 'two', None], 'ok': True}\n"
            "encoded = simplejson.dumps(payload, separators=(',', ':'), "
            "sort_keys=True)\n"
            "print('native', native)\n"
            "print(encoded)\n"
            "print(simplejson.loads(encoded) == payload)\n"
        ),
        expected_stdout=(
            "native True\n"
            '{"items":[1,"two",null],"ok":true}\n'
            "True"
        ),
    )


@pytest.mark.pcc_gate(probe=numpy_site_is_built)
@pytest.mark.usefixtures("compiler")
def test_numpy_uses_same_pcc_native_loader_and_gc_contract(tmp_path: Path) -> None:
    site = numpy_package_site()
    manifest_path = site / "numpy" / "pcc-package.json"
    assert manifest_path.is_file(), manifest_path
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["manifest_schema"] == "pcc.package-manifest.v1"
    assert manifest["capability_profile"]["execution_mode"] == "pcc-native"
    assert manifest["uses_cpython_extension_abi"] is False
    check_numpy_program(
        tmp_path, "pcc1",
        source=(
            "import numpy as np\n"
            "a = np.array([1, 2, 3])\n"
            "print(np.__version__)\n"
            "print([int(x) for x in a + 1])\n"
        ),
        expected="2.4.4\n[2, 3, 4]",
    )
