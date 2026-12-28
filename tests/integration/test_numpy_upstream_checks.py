"""Exercise unchanged tests shipped in NumPy 2.4.4 against the compiler's own site."""
import json
import os
from pathlib import Path

import pytest

from tests.integration.numpy_native_import import check_numpy_program


pytestmark = [pytest.mark.integration, pytest.mark.pcc_gate(env="PCC_RUN_NUMPY_BEHAVIOR_INTEGRATION")]


PROGRAM = """import numpy as np
from numpy.tests.test__all__ import test_no_duplicates_in_np__all__
from numpy.tests.test_numpy_version import (
    test_short_version,
    test_valid_numpy_version,
    test_version_module,
)
from numpy.lib.tests.test__version import (
    test_alpha_beta_rc,
    test_main_versions,
    test_version_1_point_10,
    test_raises,
)
from numpy.matrixlib.tests.test_numeric import test_diagonal


def main():
    print(np.__version__)
    for check in (
        test_no_duplicates_in_np__all__,
        test_valid_numpy_version, test_short_version, test_version_module,
        test_main_versions, test_version_1_point_10, test_alpha_beta_rc, test_raises,
        test_diagonal,
    ):
        check()
        print(check.__name__)


main()
"""

# Each test prints its name only after its assertions return. The independent
# CPython 3.14.7 wheel has byte-identical copies of the four test modules.
EXPECTED = """2.4.4
test_no_duplicates_in_np__all__
test_valid_numpy_version
test_short_version
test_version_module
test_main_versions
test_version_1_point_10
test_alpha_beta_rc
test_raises
test_diagonal"""


@pytest.mark.parametrize("compiler", ["pcc0", "pcc1"])
def test_compiled_numpy_runs_its_own_tests(tmp_path, compiler, pcc_runtime_archive, monkeypatch):
    site = Path(os.environ["PCC_NUMPY_SITE"]).resolve(strict=True)
    report = json.loads((site.parent / "census.json").read_text(encoding="utf-8"))
    assert site.name in ("site", "installed") and report["numpy"] == "numpy-2.4.4" and not report["defines"]
    assert len(report["units"]) == 177 and len(report["links"]) == 19
    assert all(u["status"] == "object" and not u["implicit"] for u in report["units"])
    assert all(link["status"] == "linked" for link in report["links"].values())
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    check_numpy_program(tmp_path, compiler, PROGRAM, EXPECTED, compile_timeout=1800)


@pytest.mark.parametrize("compiler", ["pcc0", "pcc1"])
def test_numpy_reports_its_native_build(tmp_path, compiler, pcc_runtime_archive, monkeypatch):
    """np.show_config must describe the compiler and renderer used for this site."""
    from pcc.driver.python_target import PYTHON_TARGET_VERSION
    from scripts.numpy_source_frontier import digest

    site = Path(os.environ["PCC_NUMPY_SITE"]).resolve(strict=True)
    root = site.parent
    report = json.loads((root / "census.json").read_bytes())
    data = root / "cpu-renderer/build-info.json"
    assert digest(data) == report["build_info"]["values_sha256"]
    values = json.loads(data.read_bytes())
    generated = site if site.name == "installed" else root / "generated"
    assert digest(generated / "numpy/__config__.py") == report["build_info"]["output_sha256"]
    python = values["PYTHON_PATH"]
    cython = report["cython"]["tool"]
    if compiler == "pcc1":
        assert report["compiler"]["path"] == python
    else:
        assert report["compiler"] is None
    if "public_values_sha256" in report["build_info"]:
        public = root / "cpu-renderer/public-build-info.json"
        assert digest(public) == report["build_info"]["public_values_sha256"]
        assert digest(python) == report["build_info"]["driver_sha256"]
        assert digest(cython) == report["cython"]["sha256"]
        python = Path(python).name
        cython = Path(cython).name
    command = python if compiler == "pcc1" else python + ", -m, pcc"
    program = """import numpy as np
info = np.show_config(mode='dicts')
tools = info["Compilers"]
for key in ('c', 'c++'):
    print(tools[key]["name"], tools[key]["linker"], tools[key]["commands"])
print(tools["cython"]["name"], tools["cython"]["version"], tools["cython"]["commands"])
print(info["Python Information"]["version"], info["Python Information"]["path"])
for key in ('blas', 'lapack'):
    print(info["Build Dependencies"].get(key, {}).get("name", "none"))
"""
    expected = "\n".join((
        *([f"{compiler} pcc {command}"] * 2),
        f'cython {values["CYTHON_COMP_VERSION"]} {cython}',
        f"{PYTHON_TARGET_VERSION} {python}",
        values["BLAS_NAME"] or "none", values["LAPACK_NAME"] or "none",
    ))
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    check_numpy_program(tmp_path, compiler, program, expected)
