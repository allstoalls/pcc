"""Exercise the source template producer independently of old Meson outputs."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts import numpy_compile_census as census
from scripts import numpy_meson_renderer as renderer
from scripts import numpy_source_templates as templates
from scripts.bootstrap_parity import native_environment
from scripts.numpy_source_frontier import digest, inventory_digest


SOURCE = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"


def _graph(tmp_path):
    source = tmp_path.resolve() / "source"
    build = source / "build/pcc-package/meson-build"
    build.mkdir(parents=True)
    lines = []
    jobs = {}
    for name in templates.source_files(SOURCE):
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SOURCE / name, path)
        if path.suffix != ".src":
            continue
        for index in range(2 if path.stem == "loops.h" else 1):
            target = f"numpy/_core/target{index}.p/{path.stem}"
            jobs[target] = name
            lines.append(f"build {target}: CUSTOM_COMMAND ../../../{name} | unused")
            lines.append(" COMMAND = do-not-execute")
    lines.append("build consumer: cc input.c || " + " ".join(jobs))
    (build / "build.ninja").write_text("\n".join(lines))
    return build, jobs


@pytest.mark.parametrize("change", ["repeat", "missing", "traversal", "renamed", "provider", "consumer"])
def test_rules_require_stock_sources_and_all_header_consumers(tmp_path, change):
    build, jobs = _graph(tmp_path)
    assert templates.destinations(build) == jobs
    graph = build / "build.ninja"
    rows = graph.read_text().splitlines()
    header = "numpy/_core/target1.p/loops.h"
    edge = next(row for row in rows if row.startswith(f"build {header}:"))
    if change == "repeat":
        rows.append(edge)
    elif change == "missing":
        rows.remove(edge)
    elif change == "traversal":
        rows[0] = rows[0].replace("target0.p", "..")
    elif change == "renamed":
        rows[0] = rows[0].replace(".src |", ".old.src |")
    elif change == "provider":
        (build.parents[2] / templates.PROCESSOR).write_text("stale")
    elif change == "consumer":
        rows[-1] = rows[-1].replace(" " + header, "")
    graph.write_text("\n".join(rows))
    with pytest.raises(ValueError, match="template"):
        templates.destinations(build)


@pytest.mark.parametrize("fault", ["none", "stale", "missing", "mismatch", "changed", "compiler"])
def test_no_template_reuse_or_unverified_expansion(tmp_path, monkeypatch, fault):
    build, jobs = _graph(tmp_path)
    generated = tmp_path.resolve() / "out/generated"
    first = sorted(set(jobs.values()))[0]
    dest = next(dest for dest, name in jobs.items() if name == first)
    (build / dest).parent.mkdir(parents=True)
    (build / dest).write_bytes(b"stale")
    census.copy_generated(build, generated, templates=jobs)
    assert not (generated / dest).exists()
    if fault == "stale":
        (generated / dest).write_bytes(b"unrelated")
    product = templates.sha(b"answer")
    monkeypatch.setattr(templates, "RESULT_SHA256", inventory_digest({n: product for n in jobs.values()}))
    calls = []

    @contextmanager
    def compile_driver(driver, *, compiler, archive):
        assert compiler == "pcc1" and archive == "runtime"
        assert driver.read_bytes() == (SOURCE / templates.GENERATOR).read_bytes()
        if fault == "compiler":
            raise RuntimeError("failed to compile")
        yield "program", {}, {"owner": "pcc1"}

    def run(argv, cwd, env, label, timeout):
        assert argv[0] == "program" and argv[1].startswith("../../../numpy/_core/src/")
        assert argv[2:] == ["--outfile", Path(argv[1]).stem]
        assert (cwd / argv[1]).read_bytes() == (SOURCE / argv[1].removeprefix("../../../")).read_bytes()
        calls.append(argv[1])
        if fault == "changed":
            (cwd.parents[2] / templates.PROCESSOR).write_text("changed")
        if fault != "missing":
            (cwd / argv[-1]).write_bytes(b"incorrect" if fault == "mismatch" else b"answer")

    monkeypatch.setattr(renderer, "built_renderer", compile_driver)
    monkeypatch.setattr(renderer, "_run", run)
    if fault == "none":
        report = templates.render_sources(build, generated, jobs, compiler="pcc1", archive="runtime")
        assert len(calls) == len(set(calls)) == len(report["products"]) == 38
        assert report["destinations"] == jobs
        assert all(digest(generated / output) == product for output in jobs)
        assert not (generated / "numpy/_core/target0.p/loops.h").samefile(
            generated / "numpy/_core/target1.p/loops.h")
    else:
        expected = {"compiler": RuntimeError, "stale": FileExistsError}.get(fault, ValueError)
        with pytest.raises(expected):
            templates.render_sources(build, generated, jobs, compiler="pcc1", archive="runtime")
        if fault == "stale":
            assert (generated / dest).read_bytes() == b"unrelated"
        else:
            assert not (generated / dest).exists()
    assert (build / dest).read_bytes() == b"stale"


@pytest.mark.parametrize("partial", [False, True])
def test_full_replay_binds_templates_before_copy(tmp_path, monkeypatch, partial):
    source = tmp_path.resolve() / "numpy-2.4.4"
    build = source / "build/pcc-package/meson-build"
    build.mkdir(parents=True)
    jobs = {"numpy/_core/example.c": "numpy/_core/src/example.c.src"}

    class Observed(Exception):
        pass

    def capture(directory, destination, *, replay_cython, templates, regenerated):
        assert directory == build
        assert replay_cython
        assert templates == ({} if partial else jobs)
        assert len(regenerated) == (0 if partial else 6)
        raise Observed()

    monkeypatch.setattr(census, "require_implicit_diagnostics", lambda *args: None)
    monkeypatch.setattr(census, "copy_generated", capture)
    monkeypatch.setattr(templates, "destinations", lambda directory: jobs)
    with pytest.raises(Observed):
        census.main(["--build-dir", str(build), "--out", str(tmp_path / "result"),
                     "--cython", "cython"] + (["--only", ".pyx.c.o"] if partial else []))


@pytest.mark.integration
@pytest.mark.parametrize("owner", ["pcc0", "pcc1"])
def test_all_stock_source_templates(tmp_path, owner, pcc_runtime_archive):
    build, jobs = _graph(tmp_path)
    compiler = Path(os.environ["PCC1_BINARY"]) if owner == "pcc1" else None
    generated = tmp_path.resolve() / "out/generated"
    proof = templates.render_sources(build, generated, jobs, compiler=compiler, archive=pcc_runtime_archive)
    work = generated.parent / "source-renderer"
    assert not list(work.rglob(".cache/pcc"))
    assert proof["renderer"]["owner"] == owner
    assert proof["renderer"]["compiler_sha256"] == (digest(compiler) if compiler else None)
    assert proof["renderer"]["runtime_sha256"] == digest(pcc_runtime_archive)
    env = native_environment({}, tmp_path)
    for i, name in enumerate(sorted(set(jobs.values()))):
        reference = tmp_path / f"reference-{i}"
        subprocess.run([sys.executable, "-I", "-B", str(SOURCE / templates.GENERATOR),
                        "../../../" + name, "-o", str(reference)],
                       env=env, cwd=build, check=True, timeout=30)
        assert digest(reference) == proof["products"][name]
        for dest, template in jobs.items():
            if template == name:
                assert (generated / dest).read_bytes() == reference.read_bytes()
