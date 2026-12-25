"""Installed-wheel qualification cannot silently select the source checkout."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import venv
import zipfile

import pytest

from scripts import ci_native_wheel_gate as gate


def library_header(target, compiler):
    native = hashlib.sha256(compiler.read_bytes()).hexdigest()
    return "\t".join(["pcc.library-objects.v1", "a" * 64, target, native, "0", "0"]) + "\n"


@pytest.mark.parametrize("platform", gate.RELEASE_TARGETS)
def test_release_requires_the_exact_stage1_and_target(tmp_path, platform):
    tag, target = gate.RELEASE_TARGETS[platform]
    version = "1.2.3"
    tag = "py3-none-" + tag
    binary = "pcc1.exe" if platform.startswith("windows-") else "pcc1"
    compiler = tmp_path / binary
    compiler.write_bytes(b"admitted stage1 fixture")
    wheel = tmp_path / f"python_cc-{version}-{tag}.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.write(compiler, f"python_cc-{version}.data/scripts/{binary}")
        archive.writestr("pcc/runtime/libpy_runtime_pcc_py.a.provenance.json",
                         json.dumps({"target_triple": target}))
        archive.writestr(f"pcc/runtime/library/{target}.pcl", library_header(target, compiler))
    with zipfile.ZipFile(wheel) as archive:
        gate._verify_release_wheel(archive, platform, version, [tag], compiler)
        with pytest.raises(RuntimeError, match="tagged"):
            gate._verify_release_wheel(archive, platform, version, ["py3-none-any"], compiler)
        compiler.write_bytes(b"unrelated compiler")
        with pytest.raises(RuntimeError, match="admitted Stage1"):
            gate._verify_release_wheel(archive, platform, version, [tag], compiler)
    compiler.write_bytes(b"admitted stage1 fixture")
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.write(compiler, f"python_cc-{version}.data/scripts/{binary}")
        archive.writestr("pcc/runtime/libpy_runtime_pcc_py.a.provenance.json",
                         json.dumps({"target_triple": "wrong"}))
        archive.writestr(f"pcc/runtime/library/{target}.pcl", library_header(target, compiler))
    with zipfile.ZipFile(wheel) as archive, pytest.raises(RuntimeError, match="runtime"):
        gate._verify_release_wheel(archive, platform, version, [tag], compiler)
    for header in (library_header("wrong", compiler), library_header(target, Path(__file__))):
        with zipfile.ZipFile(wheel, "w") as archive:
            archive.write(compiler, f"python_cc-{version}.data/scripts/{binary}")
            archive.writestr(f"pcc/runtime/library/{target}.pcl", header)
        with zipfile.ZipFile(wheel) as archive, pytest.raises(RuntimeError, match="another compiler or target"):
            gate._verify_release_wheel(archive, platform, version, [tag], compiler)



@pytest.mark.parametrize("bad", [None, *gate._REQUIRED_RUNTIME_MEMBERS])
@pytest.mark.parametrize("duplicate", [False, True])
def test_wheel_runtime_payload_requires_exact_canonical_members(tmp_path, bad, duplicate):
    wheel = tmp_path / "fixture.whl"
    payload = b"ABI source fixture"
    with zipfile.ZipFile(wheel, "w") as archive:
        for name in gate._REQUIRED_RUNTIME_MEMBERS:
            if name != bad or duplicate:
                archive.writestr(name, payload)
        if bad is not None and duplicate:
            with pytest.warns(UserWarning, match="Duplicate name"):
                archive.writestr(bad, payload)
    with zipfile.ZipFile(wheel) as archive:
        if bad is None:
            assert gate._wheel_abi_source_sha256(archive) == hashlib.sha256(payload).hexdigest()
        else:
            with pytest.raises(RuntimeError, match="exactly one"):
                gate._wheel_abi_source_sha256(archive)


def test_release_bundle_requires_all_four_tags_and_matching_sdist(tmp_path):
    names = ["python_cc-1.2.3.tar.gz"] + [
        f"python_cc-1.2.3-py3-none-{tag}.whl"
        for tag in ("macosx_12_0_arm64", "manylinux_2_17_aarch64",
                    "manylinux_2_17_x86_64", "win_amd64")
    ]
    for name in names:
        (tmp_path / name).write_bytes(b"fixture")
    gate._verify_release_set(tmp_path, "1.2.3")
    for name in names:
        path = tmp_path / name
        path.unlink()
        with pytest.raises(RuntimeError, match="missing="):
            gate._verify_release_set(tmp_path, "1.2.3")
        path.write_bytes(b"fixture")
    (tmp_path / "python_cc-1.2.2.tar.gz").touch()
    with pytest.raises(RuntimeError, match="unexpected="):
        gate._verify_release_set(tmp_path, "1.2.3")


@pytest.mark.parametrize("suffix", [".tar.gz", "-py3-none-win_amd64.whl"])
def test_pypi_size_limit_applies_per_archive(tmp_path, monkeypatch, suffix):
    assert gate.PYPI_FILE_LIMIT == 314_572_800
    monkeypatch.setattr(gate, "PYPI_FILE_LIMIT", 8)
    for tag, _ in gate.RELEASE_TARGETS.values():
        (tmp_path / f"python_cc-1.2.3-py3-none-{tag}.whl").write_bytes(b"x" * 8)
    (tmp_path / "python_cc-1.2.3.tar.gz").write_bytes(b"x" * 8)
    gate._verify_release_set(tmp_path, "1.2.3")
    oversized = tmp_path / ("python_cc-1.2.3" + suffix)
    oversized.write_bytes(b"x" * 9)
    with pytest.raises(RuntimeError, match="exceeds PyPI file limit") as error:
        gate._verify_release_set(tmp_path, "1.2.3")
    assert oversized.name in str(error.value)


def test_only_the_verified_release_bundle_can_be_published():
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/workflow.yml").read_text()
    jobs, publish = workflow.split("\n  pypi-publish:\n")
    assert "PCC_RELEASE_PLATFORM: ${{ matrix.platform }}" in jobs
    verify = jobs.split("\n  verify-release:\n")[1]
    assert "needs: [sdist, native-wheel]" in verify and "always()" not in verify
    assert "ci_native_wheel_gate.py --release-set dist" in verify
    assert "needs: verify-release" in publish and "always()" not in publish
    assert "github.event_name == 'release'" in publish
    assert "artifact-ids: ${{ needs.verify-release.outputs.artifact }}" in publish


def test_install_environment_removes_checkout_and_pip_routes_without_mutation():
    original = {
        "PATH": "/system/bin",
        "SystemRoot": "C:\\Windows",
        "HOME": "/home/user",
        "PCC_CURRENT_PCC1": "/checkout/pcc1",
        "PCC_RUNTIME_ARCHIVE": "/checkout/runtime.a",
        "PCC_RUNTIME_DIR": "/checkout/runtime",
        "PYTHONPATH": "/checkout",
        "PYTHONHOME": "/other/python",
        "PIP_TARGET": "/outside/venv",
        "PIP_CONFIG_FILE": "/user/pip.conf",
        "VIRTUAL_ENV": "/outer/venv",
    }
    before = dict(original)
    assert gate._isolated_environment(original) == {
        "PATH": "/system/bin",
        "SystemRoot": "C:\\Windows",
        "HOME": "/home/user",
        "PYTHONNOUSERSITE": "1",
        "PIP_CONFIG_FILE": os.devnull,
    }
    assert original == before


@pytest.fixture
def installed_identity(tmp_path, monkeypatch):
    root = tmp_path / "venv"
    identity = {
        "package": str(root / "site-packages/pcc/__init__.py"),
        "target_module": str(root / "site-packages/pcc/driver/python_target.py"),
        "distribution_root": str(root / "site-packages"),
        "runtime_locations": [str(root / "site-packages/pcc/runtime")],
        "runtime_py_locations": [str(root / "site-packages/pcc/runtime/py")],
        "abi_source": str(root / "site-packages" / gate._RUNTIME_ABI_SOURCE),
        "abi_source_sha256": "a" * 64,
        "version": "1.2.3",
        "target": [3, 15, 3],
    }

    def run(command, *, cwd, env, timeout):
        assert command[:3] == [str(root / "python"), "-I", "-c"]
        assert cwd == tmp_path
        assert timeout == 30
        return json.dumps(identity)

    monkeypatch.setattr(gate, "_run", run)

    def probe():
        return gate._installed_identity(
            root / "python", root, cwd=tmp_path, env={}, wheel_version="1.2.3",
            abi_source_sha256="a" * 64,
        )

    return identity, probe


def test_installed_identity_uses_installed_target(installed_identity):
    identity, probe = installed_identity
    identity["target"] = [3, 27, 4]
    assert probe() == ((3, 27, 4), Path(identity["distribution_root"]) / "pcc")


@pytest.mark.parametrize("field", ["package", "target_module", "distribution_root"])
def test_installed_identity_rejects_checkout_or_external_modules(installed_identity, field):
    identity, probe = installed_identity
    identity[field] = str(Path(identity["distribution_root"]).parent.parent / "outside")
    with pytest.raises(RuntimeError, match="escaped its venv"):
        probe()



@pytest.mark.parametrize("field,value", [
    ("runtime_locations", []),
    ("runtime_locations", ["/checkout/pcc/runtime"]),
    ("runtime_py_locations", ["/checkout/pcc/runtime/py"]),
    ("runtime_py_locations", ["/one", "/another"]),
    ("abi_source", None),
    ("abi_source", "/checkout/pcc/runtime/py/py_abi_constants.py"),
    ("abi_source_sha256", "b" * 64),
])
def test_installed_runtime_source_identity_cannot_fall_back(installed_identity, field, value):
    identity, probe = installed_identity
    identity[field] = value
    with pytest.raises(RuntimeError, match="installed-wheel"):
        probe()


def test_installed_identity_rejects_distribution_version_mismatch(installed_identity):
    identity, probe = installed_identity
    identity["version"] = "1.2.2"
    with pytest.raises(RuntimeError, match="does not match wheel"):
        probe()


@pytest.mark.parametrize("target", [None, "3.15.0", [], [3, 15], [3, 15, 0, 0], [3, "15", 0], [3, True, 0], [3, -1, 0]])
def test_installed_identity_rejects_malformed_target(installed_identity, target):
    identity, probe = installed_identity
    identity["target"] = target
    with pytest.raises(RuntimeError, match="invalid installed Python target"):
        probe()


def test_real_isolated_probe_ignores_checkout_pythonpath(tmp_path):
    """Real interpreter/import proof; the fixture package is not a native wheel."""
    root = tmp_path / "venv"
    venv.EnvBuilder(with_pip=False).create(root)
    python = gate._installed_command(root, "python")
    purelib = Path(subprocess.check_output(
        [str(python), "-I", "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"],
        text=True,
        timeout=30,
    ).strip())
    package = purelib / "pcc"
    driver = package / "driver"
    driver.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (driver / "__init__.py").write_text("")
    (driver / "python_target.py").write_text("PYTHON_TARGET_VERSION_INFO = (3, 27, 4)\n")
    abi = purelib / gate._RUNTIME_ABI_SOURCE
    abi.parent.mkdir(parents=True)
    abi.write_bytes(b"ABI_SOURCE = 42\n")
    metadata = purelib / "python_cc-1.2.3.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text("Metadata-Version: 2.1\nName: python-cc\nVersion: 1.2.3\n")
    checkout = tmp_path / "checkout"
    (checkout / "pcc").mkdir(parents=True)
    (checkout / "pcc/__init__.py").write_text("raise RuntimeError('checkout selected')\n")
    env = dict(os.environ, PYTHONPATH=str(checkout))
    assert gate._installed_identity(
        python, root, cwd=checkout, env=env, wheel_version="1.2.3",
        abi_source_sha256=hashlib.sha256(abi.read_bytes()).hexdigest(),
    ) == ((3, 27, 4), package.resolve())
    # No __init__.py file in either runtime namespace was required.
    assert not (package / "runtime/__init__.py").exists()
    assert not (package / "runtime/py/__init__.py").exists()
    abi.unlink()
    with pytest.raises(RuntimeError, match="runtime ABI source"):
        gate._installed_identity(
            python, root, cwd=checkout, env=env, wheel_version="1.2.3",
            abi_source_sha256="a" * 64,
        )


@pytest.mark.parametrize("number,suffix", [(0, ".py"), (0, ".c"), (1, ".py"), (2, ".py")])
@pytest.mark.parametrize("inherited_observer", [False, True])
def test_observation_selects_only_original_absolute_python(
    number, suffix, inherited_observer, tmp_path,
):
    inherited = {"PATH": "old", "UNCHANGED": "value"}
    if inherited_observer:
        inherited.update({"PCC_WHEEL_OBSERVE_PACKAGE": "untrusted",
                          "pcc_wheel_observe_package": "untrusted-lower"})
    before = dict(inherited)
    package = tmp_path / "verified-package"
    actual = gate._compile_environment(inherited, "new", number, Path("main" + suffix), package)
    expected = {"PATH": "new", "UNCHANGED": "value"}
    if number == 0 and suffix == ".py":
        expected["PCC_WHEEL_OBSERVE_PACKAGE"] = str(package)
    assert actual == expected
    assert inherited == before


@pytest.mark.parametrize("stage,same,has_leaf,observe", [
    (1, True, True, True), (2, False, False, True), (2, True, True, False),
    (2, False, True, True),
])
def test_host_worker_keeps_original_error_and_only_reports_fixed_fields(
    stage, same, has_leaf, observe, tmp_path, monkeypatch, capsys,
):
    import builtins

    from pcc.frontends.python import pipeline, pipeline_dependency_closure

    expected = tmp_path / "installed" / "pcc"
    selected = expected if same else tmp_path / "other" / "pcc"
    selected.mkdir(parents=True)
    if has_leaf:
        abi = selected / "runtime/py/py_abi_constants.py"
        abi.parent.mkdir(parents=True)
        abi.write_text("VALUE = 42\n", encoding="utf-8")
    monkeypatch.setattr(pipeline_dependency_closure, "_PCC_DIR", str(selected))
    monkeypatch.delenv("PCC_WHEEL_OBSERVE_PACKAGE", raising=False)
    monkeypatch.delenv("PCC_DEBUG_WORKER_RERAISE", raising=False)
    monkeypatch.setenv("PCC_DIAGNOSTIC_FORMAT", "text")
    if observe:
        monkeypatch.setenv("PCC_WHEEL_OBSERVE_PACKAGE", str(expected.resolve()))
    result = tmp_path / "worker.result"
    monkeypatch.setattr(pipeline, "_read_python_frontend_worker_manifest",
                        lambda _: {"result_path": str(result), "job_kind": "codegen"})
    original_import = builtins.__import__
    imported = ("pcc.frontends.python.type_infer" if stage == 1
                else "pcc.frontends.python.codegen.layer1")

    def fail_at_import(name, *args, **kwargs):
        if name == imported:
            raise ModuleNotFoundError("No module named 'pcc.runtime'")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fail_at_import)
    assert pipeline.run_python_multi_codegen_worker("unused") == 1
    original = "ModuleNotFoundError: No module named 'pcc.runtime'"
    assert result.read_text(encoding="utf-8") == "ERR\t" + original + "\n"
    lines = capsys.readouterr().err.splitlines()
    assert "pcc frontend worker failed: " + original in lines
    receipt = [line for line in lines if line.startswith("pcc-wheel-worker-v1")]
    assert receipt == ([f"pcc-wheel-worker-v1 phase={stage} root={int(same)} abi={int(has_leaf)}"]
                       if observe else [])


def test_observation_preserves_successful_host_codegen_bytes(tmp_path, monkeypatch, capsys):
    from pcc.frontends.python import pipeline

    source = tmp_path / "main.py"
    source.write_text("def add(left: int, right: int) -> int:\n    return left + right\n",
                      encoding="utf-8")
    result, manifest = tmp_path / "worker.result", tmp_path / "manifest"
    pipeline._write_python_frontend_worker_manifest(
        str(manifest), str(result), str(tmp_path), "", "", [str(source)], ["main"], [0],
        entry_module="main", sibling_inits=(), ir_scaffold_mode="off", verbose=False,
    )
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "0")
    monkeypatch.setenv("PCC_TEXT_INDEXED_KERNEL_EMIT", "0")
    monkeypatch.setenv("PCC_PY_FRONTEND_WORKER_TIMING", "0")
    monkeypatch.delenv("PCC_WHEEL_OBSERVE_PACKAGE", raising=False)
    assert pipeline.run_python_multi_codegen_worker(str(manifest)) == 0
    ir = tmp_path / "module_0.ll"
    before = ir.read_bytes(), result.read_bytes()
    assert b"define" in before[0] and before[1].startswith(b"OK\t")
    monkeypatch.setenv("PCC_WHEEL_OBSERVE_PACKAGE", str(tmp_path / "unused"))
    assert pipeline.run_python_multi_codegen_worker(str(manifest)) == 0
    assert (ir.read_bytes(), result.read_bytes()) == before
    assert "pcc-wheel-worker-v1" not in capsys.readouterr().err
