"""Run the same Python source with each compiler and its native NumPy site.

This boundary tests application compilation and loading. Rebuilding NumPy from
source is covered separately by the package gate.
"""
from __future__ import annotations

import hashlib
import json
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


def _configured_sources(
    site: Path, root: Path, extensions: tuple[Path, ...], compiler: str,
) -> Path:
    """Keep a census site with its own generated sources and exact linked images."""
    receipt = site.parent / "census.json"
    installed = site.name == "installed"
    if installed:
        from scripts.numpy_install_site import verify_installed

        verify_installed(site)
    elif not receipt.exists():
        # The standalone loader gate also accepts an installed package site.
        return root / "build" / "pcc-package" / "meson-build"
    report = json.loads(receipt.read_text(encoding="utf-8"))
    assert report["numpy"] == root.name, receipt
    assert installed or site.resolve().name == "site", site
    assert compiler in ("pcc0", "pcc1")
    native = compiler == "pcc1"
    if native:
        binary = pcc1_binary()
        assert report["compiler"] and report["compiler"]["sha256"] == hashlib.sha256(
            binary.read_bytes()
        ).hexdigest(), f"{receipt} was not built by {binary}"
    else:
        assert report["compiler"] is None, f"{receipt} was not built by pcc0"
    runtime = os.environ.get("PCC_RUNTIME_ARCHIVE")
    assert runtime, "set PCC_RUNTIME_ARCHIVE to the runtime that linked this site"
    runtime_hash = hashlib.sha256(Path(runtime).read_bytes()).hexdigest()
    for key, link in report["links"].items():
        assert link["owner"] == ("native pcc" if native else "host pcc"), key
        assert link["runtime_sha256"] == runtime_hash, key
        if native and link["status"] == "linked":
            assert link["matches_host_link"] is True, key
    for extension in extensions:
        rel = extension.relative_to(site.resolve())
        matches = [link for path, link in report["links"].items()
                   if Path(path).parent == rel.parent
                   and Path(path).name.split(".")[0] == rel.name.split(".")[0]]
        assert len(matches) == 1, rel
        link = matches[0]
        assert link["status"] == "linked" and link["defines_init"] and not link["missing"], rel
        assert not link["archive_unresolved"] and not link["unavailable_imports"], rel
        assert hashlib.sha256(extension.read_bytes()).hexdigest() == link["image_sha256"], rel
    return site if installed else site.parent / "generated"


def numpy_site_is_built() -> bool:
    return bool(os.environ.get("PCC_NUMPY_SITE")) or (REPO / "build/head-truth/numpy-core/site").is_dir()


def numpy_package_site() -> Path:
    """Select the same package site for the loader and the ABI checks."""
    return Path(
        os.environ.get("PCC_NUMPY_SITE") or REPO / "build" / "head-truth" / "numpy-core" / "site"
    ).resolve(strict=True)


def check_numpy_program(
    tmp_path: Path, compiler: str, source: str, expected: str, *,
    modules: tuple[tuple[str, str], ...] = (), compile_timeout: int = 600,
) -> None:
    # PCC_NUMPY_SITE names extensions built elsewhere, such as the site that
    # scripts/numpy_compile_census.py --link-runtime writes.
    site = numpy_package_site()
    root = REPO / "projects" / "numpy-2.4.4"
    extensions = tuple(
        _extension(site, package, module)
        for package, module in (("_core", "_multiarray_umath"), ("linalg", "_umath_linalg"), *modules)
    )
    generated = _configured_sources(site, root, extensions, compiler)
    paths = (site,) if generated == site else (site, generated, root)
    for path in (paths[-1] / "numpy" / "__init__.py", generated / "numpy" / "__config__.py"):
        assert path.is_file(), path
    assert compiler in ("pcc0", "pcc1")
    compile_run_assert_no_libpython(
        pcc1_binary() if compiler == "pcc1" else "pcc0",
        tmp_path,
        driver_src=source,
        expected_stdout=expected,
        compile_site=os.pathsep.join(map(str, paths)),
        label="numpy",
        compile_timeout=compile_timeout,
        expected_extensions=extensions,
    )
