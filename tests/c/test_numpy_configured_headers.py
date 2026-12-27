"""Complete Darwin source replays must build into an empty include tree."""
import pytest

from scripts import numpy_compile_census as census, numpy_configured_headers as headers


@pytest.mark.parametrize("prior_cpu", [True, False])
def test_complete_link_uses_only_the_configured_private_header(tmp_path, monkeypatch, prior_cpu):
    from pcc.backend import macho_shared
    from pcc.frontends.python import owned_runtime_build
    from scripts import numpy_head_gate as head, numpy_meson_renderer as meson
    from scripts import numpy_source_templates as templates

    build = tmp_path.resolve() / "numpy/build/pcc-package/meson-build"
    core = build / "numpy/_core"
    (core / "private").mkdir(parents=True)
    (core / "private/config.h").write_bytes(b"shadow")
    (core / "stale.h").write_bytes(b"old")
    (build / "numpy/old.py").write_bytes(b"old")
    (build / "numpy/unused.c").write_bytes(b"old")
    expected = {"numpy/_core/config.h": b"private", "numpy/_core/_numpyconfig.h": b"new ABI"}
    (core / "config.h").write_bytes(b"private")
    if prior_cpu:
        (core / "_numpyconfig.h").write_bytes(b"old ABI")
    cpu = "meson_cpu/npy_cpu_dispatch_config.h"
    if prior_cpu:
        (build / cpu).parent.mkdir()
        (build / cpu).write_bytes(b"old CPU")
    expected[cpu] = b"rendered"
    runtime = tmp_path / "runtime.a"
    runtime.write_bytes(b"runtime")
    (tmp_path / "runtime.a.capi_syms").touch()

    class Checked(Exception):
        pass

    def inspect(directory, generated, defines):
        assert directory == build
        assert {p.relative_to(generated).as_posix(): p.read_bytes()
                for p in generated.rglob("*") if p.is_file()} == expected
        assert not any((build / name).samefile(generated / name)
                       for name in expected if (build / name).exists())
        assert (core / "private/config.h").read_bytes() == b"shadow"
        assert (build / cpu).exists() == prior_cpu
        assert (core / "_numpyconfig.h").exists() == prior_cpu
        if prior_cpu:
            assert (core / "_numpyconfig.h").read_bytes() == b"old ABI"
            assert (build / cpu).read_bytes() == b"old CPU"
        raise Checked

    def generate(directory, folder, includes, compiler, renderer):
        assert directory == build
        with (folder / "generated/numpy/_core/_numpyconfig.h").open("xb") as stream:
            stream.write(b"new ABI")
        return {}

    monkeypatch.setattr(macho_shared, "validate_target", lambda _: None)
    monkeypatch.setattr("scripts.numpy_public_abi.generate", generate)
    monkeypatch.setattr(head, "build_plan", lambda source: {})
    monkeypatch.setattr(head, "validate_plan", lambda _: None)
    monkeypatch.setattr(census, "extension_modules", lambda _: [])
    monkeypatch.setattr(census, "require_implicit_diagnostics", lambda *_: None)
    monkeypatch.setattr(owned_runtime_build, "ensure_target_runtime", lambda *a, **k: runtime)
    monkeypatch.setattr(templates, "destinations", lambda _: {"code.c": "code.c.src"})
    monkeypatch.setattr(meson, "render_scalar_header", lambda *a, **k: (b"rendered", {}))
    monkeypatch.setattr(census, "read_units", inspect)
    with pytest.raises(Checked):
        census.main(["--build-dir", str(build), "--out", str(tmp_path / "out"),
                     "--link-runtime", str(runtime), "--cython", "cython"])


@pytest.mark.parametrize("change", ["missing", "empty", "symlink", "shared", "changed", "stale"])
def test_platform_inputs_must_be_independent_and_stable(tmp_path, change):
    build = tmp_path.resolve() / "build"
    generated = tmp_path.resolve() / "generated"
    for name in headers.CONFIGURED:
        path = build / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
    if change in {"changed", "stale"}:
        inputs = headers.stage(build, generated)
        root = build if change == "changed" else generated
        (root / headers.CONFIGURED[0]).write_bytes(b"changed")
        with pytest.raises(ValueError, match="platform headers"):
            headers.verify(build, generated, inputs)
        return
    other = build / "unrelated.h"
    other.write_bytes(b"unrelated")
    path.unlink()
    if change == "empty":
        path.touch()
    elif change == "symlink":
        path.symlink_to(other)
    elif change == "shared":
        path.hardlink_to(other)
    with pytest.raises(ValueError, match="platform header"):
        headers.stage(build, generated)
    assert not generated.exists()


@pytest.mark.parametrize("name", list(headers.CONSUMERS))
@pytest.mark.parametrize("location", ["python", "nested", "early", "late", "missing"])
def test_actual_quoted_include_search_order(tmp_path, name, location):
    source = tmp_path / "source"
    generated = tmp_path / "generated"
    target = generated / name
    early, late, capi = (tmp_path / key for key in ("early", "late", "capi"))
    includes = [early, generated / "meson_cpu", generated / "numpy/_core", late]
    units = [dict(output="sample.o", includes=includes)]
    if location == "missing":
        includes.remove(target.parent)
    else:
        folder = {"nested": source / headers.CONSUMERS[name], "python": capi,
                  "early": early, "late": late}[location]
        folder.mkdir(parents=True)
        (folder / target.name).write_bytes(b"other")
    if location == "late":
        headers.check_consumers(source, generated, units, [capi])
    else:
        with pytest.raises(ValueError, match="shadowed|missing"):
            headers.check_consumers(source, generated, units, [capi])
