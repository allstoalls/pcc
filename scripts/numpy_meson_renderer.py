"""Build native generators for NumPy's Meson rules with the selected PCC."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys

from scripts.bootstrap_parity import native_environment
from scripts.numpy_private_config_plan import plan
from scripts.numpy_source_config import MESON_ROOT, STOCK_RENDER, sha
from scripts.numpy_source_frontier import MANIFEST, digest, inventory_digest
from scripts.numpy_source_private_config import CPU_TEMPLATE
from scripts.verify_nolibpython import check_native_linkage

ROOT = Path(__file__).resolve().parents[1]
CPU_HEADER = "npy_cpu_dispatch_config.h"
# Isolated stock renderer over the pinned template with empty feature lists.
# The integration test also independently regenerates the reference bytes.
CPU_SHA256 = "3ce3d22145ea1e2cb32afd83814b37ef9d51c7d8c253ebf2bd2c059db5aca7f1"


# NumPy 2.4.4, tree a9a79aa3af7f1cf4452c7759870971c77fed867b. The
# configuration plan authenticates specific inputs. The renderer also
# imports Python code outside that list, including configuration options.
MESONBUILD_SHA256 = "5565478f4e6f9782836ba65d154563248ba1b915283af21b249e35080cc73e45"


def _mesonbuild_digest(source: Path) -> str:
    package = source / MESON_ROOT / "mesonbuild"
    if package.resolve() != package or not package.is_dir():
        raise ValueError("expected the original mesonbuild package directory")
    entries = {}
    for path in package.rglob("*"):
        relative = path.relative_to(package)
        if path.is_symlink():
            raise ValueError(f"unexpected link in mesonbuild: {relative}")
        if "__pycache__" in relative.parts or path.is_dir():
            continue
        if not path.is_file():
            raise ValueError(f"invalid mesonbuild input: {relative}")
        entries[relative.as_posix()] = digest(path)
    return inventory_digest(entries)


def _run(argv, work, env, label, timeout):
    with (work / (label + ".stdout")).open("xb") as stdout, (
        work / (label + ".stderr")
    ).open("xb") as stderr:
        result = subprocess.run(argv, cwd=work, env=env, stdout=stdout, stderr=stderr, timeout=timeout)
    if result.returncode:
        detail = (work / (label + ".stderr")).read_text(errors="replace")
        raise RuntimeError(f"NumPy renderer {label} failed ({result.returncode}) in {work}\n{detail[-2000:]}")


def is_renderer_record(record):
    """The exact provenance published for one compiled generator."""
    return isinstance(record, dict) and set(record) == {
        "owner", "compiler_sha256", "runtime_sha256", "driver_sha256", "renderer_sha256", "libraries",
    }


@contextmanager
def built_renderer(driver, *, compiler, archive, package=None, work=None):
    """Compile a generator once, isolate execution and recheck its inputs on success."""
    work = driver.parent if work is None else work
    renderer = work / ("render.exe" if os.name == "nt" else "render")
    if renderer.exists() or renderer.is_symlink():
        raise ValueError("expected a fresh renderer output")
    driver_hash = digest(driver)
    env = native_environment(
        {name: os.environ[name] for name in ("LC_ALL", "LANG", "SYSTEMROOT") if name in os.environ},
        work,
    )
    env.update(HOME=str(work), TMPDIR=str(work), TEMP=str(work), TMP=str(work))
    # Each generator is built once in its own home. The translation-unit
    # --no-cache flag does not cover Python module or link caches.
    build = dict(env, PCC_NO_AUTO_PCC1="1", PYTHONDONTWRITEBYTECODE="1",
                 PCC_MODULE_OBJECT_CACHE_DIR="off", PCC_LIBRARY_LINK_CACHE_DIR="off",
                 PCC_RUNTIME_LINK_CACHE_DIR="off",
                 PCC_SOURCE_ROOT=str(ROOT), PCC_REPO_ROOT=str(ROOT),
                 PCC_PY_FRONTEND_IR_CACHE_DIR=str(work / "ir"),
                 PCC_SELF_BACKEND_OBJECT_CACHE_DIR=str(work / "objects"))
    if package is not None:
        build["PCC_PACKAGE_SITE"] = str(package)
    archive = archive or os.environ.get("PCC_RUNTIME_ARCHIVE")
    if archive:
        archive = Path(archive).resolve(strict=True)
        build["PCC_RUNTIME_ARCHIVE"] = str(archive)
    runtime_hash = digest(archive) if archive else None
    if compiler:
        compiler = Path(compiler).resolve(strict=True)
        check_native_linkage(compiler)
        command = [str(compiler)]
        compiler_hash = digest(compiler)
    else:
        command = [sys.executable, "-S", "-m", "pcc"]
        build["PYTHONPATH"] = str(ROOT)
        compiler_hash = None
    _run([*command, "--backend=self", "--no-cache", str(driver), "-o", str(renderer)],
         work, build, "build", 1500)
    if renderer.is_symlink() or not renderer.is_file():
        raise ValueError("expected a fresh native renderer")
    libraries = check_native_linkage(renderer)
    renderer_hash = digest(renderer)
    yield renderer, env, {
        "owner": "pcc1" if compiler else "pcc0",
        "compiler_sha256": compiler_hash,
        "runtime_sha256": runtime_hash,
        "driver_sha256": driver_hash,
        "renderer_sha256": renderer_hash,
        "libraries": libraries,
    }
    if (renderer.is_symlink() or digest(renderer) != renderer_hash or digest(driver) != driver_hash
            or (compiler and digest(compiler) != compiler_hash)
            or (archive and digest(archive) != runtime_hash)):
        raise ValueError("native renderer or its inputs changed during configuration")


def render_scalar_header(source: Path, work: Path, *, compiler=None, archive=None):
    """Return verified bytes and their provenance. Never invoke a reference renderer."""
    source = source.resolve(strict=True)
    work = work.resolve()
    work.mkdir()
    manifest = json.loads(MANIFEST.read_text())
    proof = plan(source, manifest)
    package_hash = _mesonbuild_digest(source)
    if package_hash != MESONBUILD_SHA256:
        raise ValueError("mesonbuild package differs from pinned source")
    values = json.dumps(proof["cpu_values"], sort_keys=True).encode()
    inputs = work / "values.json"
    inputs.write_bytes(values)
    driver = work / "render.py"
    driver.write_bytes(STOCK_RENDER.encode())
    meson = source / MESON_ROOT
    output = work / CPU_HEADER

    with built_renderer(driver, compiler=compiler, archive=archive, package=meson) as built:
        renderer, env, facts = built
        if output.exists() or output.is_symlink():
            raise ValueError("unexpected pre-rendered CPU header")
        _run([str(renderer), str(meson), str(source / CPU_TEMPLATE), str(output), str(inputs)],
             work, env, "run", 60)
    if (driver.read_bytes() != STOCK_RENDER.encode() or inputs.read_bytes() != values
            or plan(source, manifest) != proof or _mesonbuild_digest(source) != package_hash):
        raise ValueError("Meson renderer or its inputs changed during configuration")
    if output.is_symlink() or not output.is_file():
        raise ValueError("Meson renderer did not emit a regular CPU header")
    data = output.read_bytes()
    if sha(data) != CPU_SHA256:
        raise ValueError(f"scalar CPU header differs from pinned stock output: {sha(data)}")
    return data, {
        **facts,
        "source_sha256": proof["source_sha256"],
        "mesonbuild_sha256": package_hash,
        "values_sha256": sha(values),
        "header_sha256": sha(data),
    }
