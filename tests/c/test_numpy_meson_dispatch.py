"""A dispatch header must describe the configured objects that consume it."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import numpy_compile_census as census, numpy_meson_dispatch as dispatch
from scripts.bootstrap_parity import native_environment
from scripts.numpy_source_frontier import digest

SOURCE = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"


def test_configured_link_cannot_copy_even_a_shadow_dispatch_header(tmp_path, monkeypatch):
    build = tmp_path / "meson-build"
    core = build / "numpy/_core"
    private = core / "target.p"
    private.mkdir(parents=True)
    for directory in (core, private):
        (directory / "_umath_tests.dispatch.h").write_bytes(b"old")
    (core / "config.h").write_bytes(b"required")
    from pcc.backend import macho_shared
    from pcc.frontends.python import owned_runtime_build
    from scripts import numpy_head_gate as head, numpy_source_templates as templates

    class Inspected(Exception):
        pass

    def inspect(source, generated, **kwargs):
        assert not list(generated.rglob("*.dispatch.h"))
        assert (generated / "numpy/_core/config.h").read_bytes() == b"required"
        assert (private / "_umath_tests.dispatch.h").read_bytes() == b"old"
        raise Inspected

    runtime = tmp_path / "runtime.a"
    runtime.write_bytes(b"runtime")
    (tmp_path / "runtime.a.capi_syms").touch()
    monkeypatch.setattr(macho_shared, "validate_target", lambda _: None)
    monkeypatch.setattr(head, "build_plan", lambda source: {})
    monkeypatch.setattr(head, "validate_plan", lambda _: None)
    monkeypatch.setattr(census, "extension_modules", lambda _: [])
    monkeypatch.setattr(census, "require_implicit_diagnostics", lambda *_: None)
    monkeypatch.setattr(owned_runtime_build, "ensure_target_runtime", lambda *a, **k: runtime)
    monkeypatch.setattr(templates, "destinations", lambda _: {"name.c": "name.c.src"})
    monkeypatch.setattr(census, "use_scalar_configuration", inspect)
    with pytest.raises(Inspected):
        census.main(["--build-dir", str(build), "--out", str(tmp_path / "out"), "--link-runtime", str(runtime)])


def _units(generated):
    # Fixture from the source files, independent of the configured directory.
    root = SOURCE / dispatch.CORE
    rows = []
    for path in sorted((root / "src").rglob("*.dispatch.*")):
        if path.name.startswith("x86_simd_"):
            continue
        final = path.name.removesuffix(".src")
        name = final.rsplit(".", 1)[0] + ".h"
        variants = ["baseline"]
        if name.startswith("highway_"):
            variants = ["ASIMDHP" if "16bit" in name else "ASIMD"]
        if name == "_umath_tests.dispatch.h":
            variants.append("ASIMDHP")
        for variant in variants:
            target = f"numpy/_core/lib{name}_{variant}.a.p"
            if path.suffix == ".src":
                source = generated / target / final
                obj = "meson-generated_" + final + ".o"
            else:
                source = path
                obj = path.relative_to(root).as_posix().replace("/", "_") + ".o"
            macro = "BASELINE" if variant == "baseline" else "CURRENT=" + variant
            rows.append(dict(source=str(source), output=target + "/" + obj,
                             includes=[str(generated / target), str(generated / dispatch.CORE)],
                             defines=["-DNPY_MTARGETS_" + macro]))
    return rows


def test_dispatch_plan_includes_disabled_targets_and_their_named_variants(tmp_path):
    generated = tmp_path.resolve() / "generated"
    units = _units(generated)
    jobs = dispatch.plan(SOURCE, generated, units)
    assert len(jobs) == 24 and sum(row["baseline"] for row in jobs.values()) == 19
    assert jobs["x86_simd_argsort.dispatch.h"] == dict(baseline=False, targets=[])
    assert jobs["_umath_tests.dispatch.h"] == dict(
        baseline=True, targets=[dict(target_name="ASIMDHP", detect=["ASIMD", "ASIMDHP"])],
    )
    assert not jobs["highway_qsort.dispatch.h"]["baseline"]
    assert dispatch.plan(SOURCE, generated, list(reversed(units))) == jobs


@pytest.mark.parametrize("fault", ["duplicate", "missing", "flag", "unknown", "input", "output", "extra"])
def test_dispatch_plan_rejects_a_different_variant_set(tmp_path, fault):
    generated = tmp_path.resolve() / "generated"
    units = _units(generated)
    if fault == "duplicate":
        units.append(units[0])
    elif fault == "missing":
        units.pop()
    elif fault == "flag":
        units[0]["defines"] = ["-DNPY_MTARGETS_CURRENT=ASIMDHP"]
    elif fault == "unknown":
        units[0]["defines"] = ["-DNPY_MTARGETS_CURRENT=OTHER"]
    elif fault == "input":
        units[0]["source"] = str(SOURCE / Path(units[0]["source"]).name)
    elif fault == "output":
        units[0]["output"] += ".old"
    else:
        units[0]["defines"] *= 2
    with pytest.raises(ValueError, match="dispatch"):
        dispatch.plan(SOURCE, generated, units)


def test_dispatch_source_rules_are_pinned(tmp_path):
    source = tmp_path.resolve() / "source"
    for name in dispatch.RULES:
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        (source / name).write_bytes((SOURCE / name).read_bytes())
    (source / "meson_cpu/arm/meson.build").write_bytes(b"other rules")
    with pytest.raises(ValueError, match="dispatch rules"):
        dispatch.plan(source, tmp_path, [])


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_dispatch_renderer_rejects_indirect_output_before_compilation(tmp_path, monkeypatch):
    generated = tmp_path.resolve() / "generated"
    (generated / "numpy").mkdir(parents=True)
    destination = tmp_path / "old"
    destination.mkdir()
    (generated / dispatch.CORE).symlink_to(destination, target_is_directory=True)
    monkeypatch.setattr(dispatch.meson, "built_renderer", lambda *a, **k: pytest.fail("renderer started"))
    with pytest.raises(ValueError, match="indirect"):
        dispatch.render(SOURCE, generated, _units(generated), compiler=None, archive=None)
    assert not list(destination.iterdir())


def test_earlier_header_in_a_private_include_directory_blocks_the_build(tmp_path):
    generated = tmp_path.resolve() / "generated"
    units = _units(generated)
    jobs = dispatch.plan(SOURCE, generated, units)
    dispatch.check_consumers(SOURCE, generated, units, jobs)
    shadow = Path(units[0]["includes"][0])
    shadow.mkdir(parents=True)
    (shadow / "loops_logical.dispatch.h").write_bytes(b"old")
    with pytest.raises(ValueError, match="shadowed"):
        dispatch.check_consumers(SOURCE, generated, units, jobs)
    units[0]["includes"] = []
    with pytest.raises(ValueError, match="missing"):
        dispatch.check_consumers(SOURCE, generated, units, jobs)


@pytest.mark.parametrize("fault", ["extra", "shared", "wrong", "missing", "stale", "plan"])
def test_header_inventory_requires_fresh_unmodified_products(tmp_path, monkeypatch, fault):
    generated = tmp_path.resolve() / "generated"
    units = _units(generated)
    core = generated / dispatch.CORE
    core.mkdir(parents=True)
    if fault == "stale":
        (core / "other.dispatch.h").write_bytes(b"old")

    @contextmanager
    def renderer(driver, **kwargs):
        yield driver, {}, {}

    def run(argv, work, *args):
        assert fault != "stale"
        params = Path(argv[3])
        jobs = json.loads(params.read_bytes())
        for name in jobs:
            (core / name).write_bytes(b"unexpected")
        if fault == "missing":
            (core / "_simd.dispatch.h").unlink()
        elif fault == "extra":
            (core / "extra.dispatch.h").write_bytes(b"extra")
        elif fault == "shared":
            (work / "other").hardlink_to(core / "_simd.dispatch.h")
        elif fault == "plan":
            params.write_bytes(b"{}")

    monkeypatch.setattr(dispatch.meson, "built_renderer", renderer)
    monkeypatch.setattr(dispatch.meson, "_run", run)
    messages = dict(extra="inventory", missing="inventory", shared="shared", wrong="stock",
                    stale="pre-existing", plan="inputs changed")
    with pytest.raises(ValueError, match=messages[fault]):
        dispatch.render(SOURCE, generated, units, compiler=None, archive=None)


REFERENCE = r"""
import sys
from pathlib import Path
from types import SimpleNamespace
import re
root, out = map(Path, sys.argv[1:3])
sys.path.insert(0, str(root / "vendored-meson/meson"))
from mesonbuild.modules.features import Module
state = SimpleNamespace(environment=SimpleNamespace(build_dir=str(out)), subdir="")
features = Module()
core = (root / "numpy/_core/meson.build").read_text()
names = re.findall(r"'(\w+\.dispatch\.h)'", core)
assert len(set(names)) == len(names) == 24
for name in names:
    baseline = not name.startswith(("highway_", "x86_simd_"))
    targets = []
    if name == "highway_qsort.dispatch.h":
        targets = [{"target_name": "ASIMD", "detect": ["ASIMD"]}]
    if name in ("_umath_tests.dispatch.h", "highway_qsort_16bit.dispatch.h"):
        targets = [{"target_name": "ASIMDHP", "detect": ["ASIMD", "ASIMDHP"]}]
    features.gen_config(state, name, targets, "NPY_", baseline)
"""


@pytest.mark.integration
@pytest.mark.parametrize("owner", ["pcc0", "pcc1"])
def test_native_features_module_matches_independent_stock_dispatch(tmp_path, owner, pcc_runtime_archive):
    generated = tmp_path.resolve() / "generated"
    compiler = Path(os.environ["PCC1_BINARY"]) if owner == "pcc1" else None
    proof = dispatch.render(SOURCE, generated, _units(generated), compiler=compiler, archive=pcc_runtime_archive)
    assert proof["renderer"]["owner"] == owner
    assert proof["renderer"]["compiler_sha256"] == (digest(compiler) if compiler else None)
    assert proof["renderer"]["runtime_sha256"] == digest(pcc_runtime_archive)
    reference = tmp_path / "reference"
    subprocess.run([sys.executable, "-I", "-B", "-S", "-c", REFERENCE, str(SOURCE), str(reference)],
                   check=True, cwd=tmp_path, timeout=30, env=native_environment({}, tmp_path))
    assert {p.name for p in reference.iterdir()} == set(proof["products"])
    for path in reference.iterdir():
        assert (generated / dispatch.CORE / path.name).read_bytes() == path.read_bytes()
