"""Run the same Python source with each compiler and the prebuilt native NumPy site.

This boundary tests application compilation and loading. Rebuilding NumPy from
source is covered separately by the package gate.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from pcc.package.schema import PCC_NATIVE_ABI_TAG, PCC_NATIVE_PYTHON_TAG
from scripts.verify_nolibpython import linked_libraries
from tests.integration.pcc_native_e2e import REPO, compile_run_assert_no_libpython, pcc1_binary


def _extension(site: Path, package: str, module: str) -> Path:
    pattern = f"{module}.{PCC_NATIVE_PYTHON_TAG}-{PCC_NATIVE_ABI_TAG}-*.so"
    candidates = list((site / "numpy" / package).glob(pattern))
    if len(candidates) != 1:
        pytest.fail(f"expected one pcc-native {module} in {site}, got {candidates}")
    extension = candidates[0].resolve(strict=True)
    # A loadable extension imports Py* from PCC. Only an application or
    # compiler must have no unresolved Python API symbols of its own.
    dependencies = linked_libraries(extension.read_bytes())
    assert not any("python" in lib.lower() for lib in dependencies), dependencies
    return extension


def check_numpy_program(
    tmp_path: Path, compiler: str, source: str, expected: str, *,
    modules: tuple[tuple[str, str], ...] = (), compile_timeout: int = 600,
) -> None:
    # PCC_NUMPY_SITE names extensions built elsewhere, such as the site that
    # scripts/numpy_compile_census.py --link-runtime writes.
    site = Path(os.environ.get("PCC_NUMPY_SITE") or REPO / "build" / "head-truth" / "numpy-core" / "site")
    root = REPO / "projects" / "numpy-2.4.4"
    meson = root / "build" / "pcc-package" / "meson-build"
    extensions = tuple(
        _extension(site, package, module)
        for package, module in (("_core", "_multiarray_umath"), ("linalg", "_umath_linalg"), *modules)
    )
    for path in (root / "numpy" / "__init__.py", meson / "numpy" / "__config__.py"):
        assert path.is_file(), path
    assert compiler in ("pcc0", "pcc1")
    compile_run_assert_no_libpython(
        pcc1_binary() if compiler == "pcc1" else "pcc0",
        tmp_path,
        driver_src=source,
        expected_stdout=expected,
        compile_site=os.pathsep.join(map(str, (site, meson, root))),
        label="numpy",
        compile_timeout=compile_timeout,
        expected_extensions=extensions,
    )
