"""The four Meson C API targets must be regenerated for each compiler."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import pytest

from scripts import numpy_compile_census as census
from scripts import numpy_meson_renderer as renderer
from scripts.bootstrap_parity import native_environment
from scripts.numpy_source_frontier import digest, inventory_digest

SOURCE = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"
TARGETS = {
    "generate_umath.py": ("__umath_generated.c",),
    "generate_umath_doc.py": ("_umath_doc_generated.h",),
    "generate_numpy_api.py": ("__multiarray_api.c", "__multiarray_api.h"),
    "generate_ufunc_api.py": ("__ufunc_api.c", "__ufunc_api.h"),
}
NAMES = [name for outputs in TARGETS.values() for name in outputs]


@pytest.fixture
def module_source(tmp_path):
    """Extract only the core API sources from the original sdist, outside the checkout."""
    archive = Path(os.environ["PCC_NUMPY_255_SDIST"])
    assert digest(archive) == "5cddc243c75114ba845f01b1f87aca1572dbf7b6c2d88636ed3e1d2bccd7f1bf"
    root = tmp_path.resolve() / "numpy-2.5.5"
    fixed = {"PKG-INFO", "numpy/_core/meson.build", "numpy/_build_utils/conv_template.py",
             "numpy/_core/include/numpy/ndarrayobject.h", "numpy/_core/include/numpy/ufuncobject.h"}
    with tarfile.open(archive, "r|gz") as tar:
        for member in tar:
            name = member.name.removeprefix(root.name + "/")
            if member.isfile() and (name in fixed or name.startswith((
                "numpy/_core/code_generators/", "numpy/_core/src/",
            ))):
                tar.extract(member, tmp_path, filter="data")
    return root


@pytest.mark.pcc_gate(env="PCC_NUMPY_255_SDIST")
def test_255_api_inputs_and_products_match_the_stock_modules(module_source, tmp_path):
    """Independent CPython reference, never a source of files for the native compiler."""
    from scripts import numpy_api_targets as api

    plan = api.generator_plan(module_source)
    assert len(plan.inputs) == 103
    reference = tmp_path / "reference"
    reference.mkdir()
    env = native_environment({"PYTHONPATH": str(module_source / api.CORE)}, tmp_path)
    for script, names in TARGETS.items():
        module = "code_generators." + Path(script).stem
        args = ["-o", str(reference / names[0] if len(names) == 1 else reference)]
        if script == "generate_numpy_api.py":
            args.extend(["--ignore", str(reference / "__umath_generated.c")])
        job = plan.api_generators["numpy/_core/code_generators/" + script]
        assert job.module == module and api.arguments(job, reference) == args
        subprocess.run([sys.executable, "-B", "-P", "-S", "-m", module, *args],
                       cwd=reference, env=env, check=True, timeout=15)
    assert api.generator_plan(module_source) == plan
    assert set(plan.verify_products(reference)) == set(NAMES)
    (reference / "__ufunc_api.h").write_bytes(b"changed")
    with pytest.raises(ValueError, match="pinned rendering"):
        plan.verify_products(reference)
    (module_source / "numpy/_build_utils/conv_template.py").write_bytes(b"changed")
    with pytest.raises(ValueError, match="source inventory"):
        api.generator_plan(module_source)


@pytest.mark.integration
@pytest.mark.pcc_gate(env="PCC_NUMPY_255_SDIST")
@pytest.mark.parametrize("owner", ["pcc0", "pcc1"])
def test_255_api_renderers_match_the_stock_outputs(module_source, tmp_path, owner, pcc_runtime_archive):
    from scripts import numpy_api_targets as api

    compiler = Path(os.environ["PCC1_BINARY"]) if owner == "pcc1" else None
    plan = api.generator_plan(module_source)
    build = module_source / census.SOURCE_BUILD_DIR
    generated = tmp_path.resolve() / "generated"
    report = api.render(build, generated, compiler=compiler, archive=pcc_runtime_archive, source_plan=plan)
    assert report["sources"] == api.MODULE_SOURCE_SHA256
    assert report["products"] == plan.verify_products(generated / api.CORE)
    for name, tool in report["renderers"].items():
        assert tool["owner"] == owner and tool["driver_sha256"] == plan.inputs[name]
        assert tool["compiler_sha256"] == (digest(compiler) if compiler else None)
        assert tool["runtime_sha256"] == digest(pcc_runtime_archive)


def test_full_census_cannot_copy_configured_api_files(tmp_path, monkeypatch):
    build = tmp_path.resolve() / "numpy-2.4.4/build/pcc-package/meson-build"
    stale = build / "numpy/_core"
    stale.mkdir(parents=True)
    for name in [*NAMES, "config.h"]:
        (stale / name).write_bytes(b"configured")
    duplicate = stale / "other.p"
    duplicate.mkdir()
    (duplicate / "__ufunc_api.h").write_bytes(b"old")

    class Copied(Exception):
        pass

    def after_copy(source, generated, **kwargs):
        for name in NAMES:
            assert not list(generated.rglob(name)), name
        assert (generated / "numpy/_core/config.h").read_bytes() == b"configured"
        raise Copied

    from scripts import numpy_source_templates as templates
    monkeypatch.setattr(census, "require_implicit_diagnostics", lambda *_: None)
    monkeypatch.setattr(templates, "destinations", lambda _: {"numpy/_core/loops.c": "loops.c.src"})
    monkeypatch.setattr(census, "use_scalar_configuration", after_copy)
    with pytest.raises(Copied):
        census.main(["--build-dir", str(build), "--out", str(tmp_path / "trial"), "--cython", "cython"])
    assert (duplicate / "__ufunc_api.h").read_bytes() == b"old"


def _graph(tmp_path):
    from scripts import numpy_api_targets as api

    source = tmp_path.resolve() / "numpy-2.4.4"
    build = source / "build/pcc-package/meson-build"
    build.mkdir(parents=True)
    for name in api.source_files(SOURCE):
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SOURCE / name, path)
    lines = []
    for name, targets in TARGETS.items():
        outputs = " ".join("numpy/_core/" + item for item in targets)
        script = "../../../numpy/_core/code_generators/" + name
        if name == "generate_umath_doc.py":
            script += " ../../../numpy/_core/code_generators/ufunc_docstrings.py"
        requires = " numpy/_core/__umath_generated.c" if name == "generate_numpy_api.py" else ""
        lines.append(f"build {outputs}: CUSTOM_COMMAND {script} | /not/a/python{requires}")
        lines.append(" COMMAND = never-execute-the-recorded-interpreter")
    headers = " ".join("numpy/_core/" + item for item in NAMES if item.endswith(".h"))
    for relative in ("multiarray/multiarraymodule.c", "umath/umathmodule.c"):
        lines.append(f"build {relative}.o: c_COMPILER ../../../numpy/_core/src/{relative} || {headers}")
    (build / "build.ninja").write_text("\n".join(lines))
    return build


@pytest.mark.parametrize("fault", ["missing", "repeat", "input", "prerequisite", "consumer", "escape"])
def test_api_graph_rejects_changed_generator_edges(tmp_path, fault):
    from scripts import numpy_api_targets as api

    build = _graph(tmp_path)
    api.check_rules(build)
    graph = build / "build.ninja"
    lines = graph.read_text().splitlines()
    if fault == "missing":
        lines.pop(0)
    elif fault == "repeat":
        lines.append(lines[4])
    elif fault == "input":
        lines[2] = lines[2].replace("ufunc_docstrings.py", "different.py")
    elif fault == "prerequisite":
        lines[4] = lines[4].replace(" numpy/_core/__umath_generated.c", "")
    elif fault == "consumer":
        lines[-1] = lines[-1].replace("__ufunc_api.h", "alternate.h")
    elif fault == "escape":
        lines[6] = lines[6].replace("numpy/_core/__ufunc_api.c", "../__ufunc_api.c")
    graph.write_text("\n".join(lines))
    with pytest.raises(ValueError, match="NumPy API"):
        api.check_rules(build)


@pytest.mark.parametrize("change", ["source", "template", "driver", "extra"])
def test_api_inputs_cover_the_scanned_c_sources(tmp_path, change):
    from scripts import numpy_api_targets as api

    root = _graph(tmp_path).parents[2]
    inputs = api.source_files(root)
    assert len(inputs) == 104
    path = root / {
        "source": "numpy/_core/src/multiarray/alloc.c",
        "template": "numpy/_core/src/umath/loops.c.src",
        "driver": "numpy/_core/code_generators/ufunc_docstrings.py",
        "extra": "numpy/_core/code_generators/argparse.py",
    }[change]
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="NumPy"):
        api.source_files(root)


@pytest.mark.parametrize("fault", ["missing", "changed", "extra", "alias", "overwrite", "stale"])
def test_api_producer_rejects_preexisting_and_invalid_files(tmp_path, monkeypatch, fault):
    from scripts import numpy_api_targets as api

    build = _graph(tmp_path)
    generated = tmp_path.resolve() / "generated"
    core = generated / api.CORE
    core.mkdir(parents=True)
    stale = core / "__ufunc_api.h"
    if fault == "stale":
        stale.write_bytes(b"stale")

    @contextmanager
    def fake(driver, *, work, compiler, archive):
        yield driver, {}, {}

    def run(argv, work, env, label, timeout):
        script = Path(argv[0]).name
        target = Path(argv[2])
        for name in TARGETS[script]:
            if name == "__umath_generated.c" and fault == "missing":
                continue
            (target / name if target.is_dir() else target).write_bytes(b"invalid")
        if script == "generate_numpy_api.py":
            assert argv[3:] == ["--ignore", str(target / "__umath_generated.c")]
            if fault == "overwrite":
                (target / "__umath_generated.c").write_bytes(b"overwritten")
            if fault == "alias":
                (target / "__multiarray_api.c").unlink()
                (target / "__multiarray_api.c").hardlink_to(target / "__multiarray_api.h")
            if fault == "extra":
                (target / "other.h").write_bytes(b"unexpected")

    monkeypatch.setattr(renderer, "built_renderer", fake)
    monkeypatch.setattr(renderer, "_run", run)
    error = {"missing": "inventory", "changed": "pinned rendering", "extra": "inventory",
             "alias": "reused", "overwrite": "dependency", "stale": "pre-existing"}[fault]
    with pytest.raises(ValueError, match=error):
        api.render(build, generated, compiler=None, archive=None)
    assert not (core / "__umath_generated.c").exists()
    if fault == "stale":
        assert stale.read_bytes() == b"stale"


def test_real_api_includes_use_the_generated_files(tmp_path):
    from scripts import numpy_api_targets as api

    build = _graph(tmp_path)
    source = build.parents[2]
    generated = tmp_path.resolve() / "generated"
    core = generated / api.CORE
    shadow = core / "target.p"
    shadow.mkdir(parents=True)
    for name in NAMES:
        (core / name).write_bytes(b"rendered")
    units = [dict(source=str(source / p), includes=[str(shadow), str(core)]) for p in api.CONSUMERS]
    api.check_consumers(source, generated, units)
    with pytest.raises(ValueError, match="missing NumPy API consumer"):
        api.check_consumers(source, generated, units[:1])
    for name in NAMES:
        if name == "_umath_doc_generated.h":
            continue  # included directly from its own generated directory
        (shadow / name).write_bytes(b"old")
        with pytest.raises(ValueError, match="shadowed"):
            api.check_consumers(source, generated, units)
        (shadow / name).unlink()


@pytest.mark.integration
@pytest.mark.parametrize("owner", ["pcc0", "pcc1"])
def test_stock_api_targets_match_separate_python_generators(tmp_path, owner, pcc_runtime_archive):
    from scripts import numpy_api_targets as api

    build = _graph(tmp_path)
    compiler = Path(os.environ["PCC1_BINARY"]) if owner == "pcc1" else None
    output = tmp_path.resolve() / "out"
    output.mkdir()
    report = api.render(build, output / "generated", compiler=compiler, archive=pcc_runtime_archive)
    reference = tmp_path / "reference"
    reference.mkdir()
    env = native_environment({}, tmp_path)
    for script, names in TARGETS.items():
        driver = SOURCE / "numpy/_core/code_generators" / script
        tool = report["renderers"][driver.relative_to(SOURCE).as_posix()]
        assert tool["owner"] == owner and tool["driver_sha256"] == digest(driver)
        assert tool["compiler_sha256"] == (digest(compiler) if compiler else None)
        assert tool["runtime_sha256"] == digest(pcc_runtime_archive)
        args = ["-o", str(reference / names[0] if len(names) == 1 else reference)]
        if script == "generate_numpy_api.py":
            args += ["--ignore", str(reference / "__umath_generated.c")]
        subprocess.run([sys.executable, "-B", "-E", "-s", "-S", str(driver), *args],
                       check=True, env=env, cwd=reference, timeout=30)
    assert {p.name for p in reference.iterdir()} == set(NAMES)
    for name in NAMES:
        assert (output / "generated/numpy/_core" / name).read_bytes() == (reference / name).read_bytes()
    assert inventory_digest({name: digest(reference / name) for name in NAMES}) == api.RESULT_SHA256
