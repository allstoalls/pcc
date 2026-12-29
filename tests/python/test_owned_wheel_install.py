"""Install the wheel's import tree and Core Metadata (PEP 427 and PEP 566).

The ordinary pcc1 invocation has no executable on PATH. The native program
checks imports separately from the install report.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import zipfile

import pytest

from pcc.driver import cli_bootstrap as cli
from pcc.package import install


def _write(folder, name, files, requirements=()):
    path = folder / f"{name}-1.0-py3-none-any.whl"
    meta = f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n"
    for dependency in requirements:
        meta += f"Requires-Dist: {dependency}\n"
    files = dict(files)
    files[name + "-1.0.dist-info/METADATA"] = meta
    files[name + "-1.0.dist-info/WHEEL"] = "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for entry, data in files.items():
            archive.writestr(entry, data)
    return path


@pytest.fixture
def wheels(tmp_path):
    folder = tmp_path / "local wheels"
    folder.mkdir()
    _write(folder, "optional_dev", {"optional_dev.py": "raise RuntimeError\n"})
    _write(folder, "site_leaf", {"site_leaf.py": "value = 40\n"})
    _write(folder, "site_middle", {
        "site_middle/__init__.py": "from site_leaf import value\n",
        "other_name.py": "delta = 2\n",
        "shared_pcc_space/middle.py": "middle = 1\n",
    }, ["site-leaf"])
    _write(folder, "site_demo", {
        "site_demo/__init__.py": "from site_middle import value\nfrom other_name import delta\n",
        "site_demo/data/payload": "π\n",
        "shared_pcc_space/demo.py": "demo = 2\n",
        "site_demo-1.0.data/purelib/sidecar.py": "side = 3\n",
    }, ["site-middle", 'optional-dev; extra == "dev"'])
    return folder


def _check_site(site):
    assert (site / "site_leaf.py").read_text() == "value = 40\n"
    assert (site / "sidecar.py").read_text() == "side = 3\n"
    assert (site / "shared_pcc_space/middle.py").is_file()
    assert (site / "shared_pcc_space/demo.py").is_file()
    assert (site / "other_name.py").read_text() == "delta = 2\n"
    assert (site / "site_demo/data/payload").read_bytes() == "π\n".encode()
    assert not (site / "optional_dev.py").exists()
    assert sorted(p.parent.name for p in site.glob("*.dist-info/METADATA")) == [
        f"site_{name}-1.0.dist-info" for name in ("demo", "leaf", "middle")
    ]


@pytest.mark.parametrize("owner", ["host", "bootstrap"])
def test_wheels_use_owned_files_without_losing_metadata(wheels, tmp_path, monkeypatch, owner):
    site, cache = tmp_path / "site", tmp_path / "cache"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail(f"unexpected child {a}"))
    links = [str(wheels)]
    if owner == "host":
        order = install.resolve_local_install_order(["site-demo"], cache_dir=cache, find_links=links)

        def publish(name):
            return install.install_package(name, target_dir=site, cache_dir=cache, find_links=links)
    else:
        order = cli._native_resolve_install_order(["site-demo"], str(cache), links)

        def publish(name):
            return json.loads(cli._native_install_manifest_json(name, str(site), str(cache), links, "pcc-native"))

    assert order == ["site-leaf", "site-middle", "site-demo"]
    for name in order:
        row = publish(name)
        assert row["ok"] and row["install_success"], row
        assert row["import_attempted"] is False and row["import_success"] is None
        assert row["wheel_layout"] == "site"
        receipt = Path(row["manifest_path"])
        record = json.loads(receipt.read_text(encoding="utf-8"))
        assert row["installed_payloads"] == record["installed_payloads"]
        assert row["wheel_files"] == record["wheel_files"]
        assert all(Path(f).is_file() for f in record["wheel_files"])
        assert publish(name)["install_action"] == "already-satisfied"
        outdated = dict(record)
        outdated.pop("wheel_files")
        receipt.write_text(json.dumps(outdated), encoding="utf-8")
        assert publish(name)["install_action"] == "installed"
        record.pop("wheel_layout")
        receipt.write_text(json.dumps(record), encoding="utf-8")
        assert publish(name)["install_action"] == "installed"
    _check_site(site)
    for filename in ("site_leaf.py", "site_leaf-1.0.dist-info/METADATA"):
        (site / filename).unlink()
        assert publish("site-leaf")["install_action"] == "installed"
        _check_site(site)
    for filename in ("shared_pcc_space/demo.py", "site_demo/data/payload"):
        (site / filename).unlink()
        assert publish("site-middle")["install_action"] == "already-satisfied"
        assert publish("site-demo")["install_action"] == "installed"
        _check_site(site)


@pytest.mark.parametrize("owner", ["host", "bootstrap"])
def test_shared_namespace_only_reports_members_of_the_installed_wheel(tmp_path, owner):
    site, cache = tmp_path / "site", tmp_path / "cache"
    namespace = site / "shared_pcc_space"
    namespace.mkdir(parents=True)
    other = namespace / "unrelated.cpython-313-darwin.so"
    other.write_bytes(b"separate distribution")
    path = _write(tmp_path, "sibling", {"shared_pcc_space/mod.py": "x = 2\n"})
    if owner == "host":
        result = install.install_package(str(path), target_dir=site, cache_dir=cache)
    else:
        result = json.loads(cli._native_install_manifest_json(
            str(path), str(site), str(cache), [], "pcc-native",
        ))
    assert result["ok"] and result["install_success"], result
    linkage = result["linkage"] if owner == "host" else result
    assert not linkage["uses_cpython_extension_abi"]
    files = [Path(name) for name in result["wheel_files"]]
    assert other not in files and namespace / "mod.py" in files
    assert other.read_bytes() == b"separate distribution"
    assert not list(cache.rglob(other.name))


@pytest.mark.parametrize("owner", ["host", "bootstrap"])
def test_cached_wheel_remains_an_archive_and_keeps_dependencies(wheels, tmp_path, monkeypatch, owner):
    from pcc.package.pip_shim import pip_install_plan

    cache = tmp_path / "cache"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail(f"unexpected child {a}"))

    def install_here(site, links):
        args = ["install", "site-demo", "--target", str(site), "--cache-dir", str(cache),
                "--no-index", "--json", *links]
        if owner == "host":
            return pip_install_plan(args)
        output = []
        monkeypatch.setattr(cli, "_write_text", output.append)
        rc = cli._run_native_pip_shim_from_pcc1(args)
        assert rc == 0, output
        return json.loads(output[0])

    assert install_here(tmp_path / "first", ["--find-links", str(wheels)])["ok"]
    wheels.rename(tmp_path / "moved")
    site = tmp_path / "other"
    second = install_here(site, [])
    assert second["ok"], second
    assert second["install_specs"] == ["site-leaf", "site-middle", "site-demo"]
    for item in second["installs"]:
        artifact = Path(item["source_path"])
        assert artifact.is_relative_to(cache)
        assert artifact.suffix == ".whl"
        assert artifact.read_bytes() == (tmp_path / "moved" / artifact.name).read_bytes()
    _check_site(site)
    Path(second["installs"][-1]["source_path"]).write_bytes(b"modified archive")
    if owner == "host":
        assert install._resolve_spec("site-demo", cache) is None
    else:
        assert cli._native_resolve_install_source("site-demo", str(cache)) is None


def test_distribution_description_is_not_a_dependency_list():
    from pcc.package.metadata_paths import distribution_requirements

    diagnostics = []
    text = ("Name: site-demo\nRequires-Dist: base>=2\nRequires-Dist: base\n"
            "Requires-Dist: tooling; extra == 'docs'\n\nRequires-Dist: in-an-example\n")
    assert distribution_requirements(text, diagnostics) == ["base"]
    assert diagnostics == ["unresolved_version_constraint:base"]


def test_standalone_extension_is_checked_outside_the_receipt_directory(tmp_path):
    path = _write(tmp_path, "dual", {
        "dual/__init__.py": "",
        "other.cpython-313-darwin.so": b"sample",
    })
    result = json.loads(cli._native_install_manifest_json(
        str(path), str(tmp_path / "site"), str(tmp_path / "cache"), [], "pcc-native",
    ))
    assert not result["ok"] and not result["install_success"]
    assert result["uses_cpython_extension_abi"]
    assert not result["links_libpython"] and not result["native_package_claim"]
    assert result["cpython_extension_abi_paths"] == [
        str(tmp_path / "site" / "other.cpython-313-darwin.so")
    ]
    receipt = json.loads(Path(result["manifest_path"]).read_text(encoding="utf-8"))
    assert receipt["installed_payloads"] == result["installed_payloads"]
    assert receipt["cpython_extension_abi_paths"] == result["cpython_extension_abi_paths"]


def test_failed_wheel_reports_the_archive_error_without_an_install(tmp_path):
    path = tmp_path / "bad-1.0-py3-none-any.whl"
    path.write_bytes(b"incomplete")
    result = json.loads(cli._native_install_manifest_json(
        str(path), str(tmp_path / "site"), str(tmp_path / "cache"), [], "pcc-native",
    ))
    assert not result["ok"] and not result["install_success"]
    assert "BadZipFile" in result["error"]
    assert not list((tmp_path / "site").glob("**/pcc-package.json"))


@pytest.mark.integration
def test_offline_wheels_install_then_import_with_no_tools(wheels, tmp_path, native_pcc1_compiler):
    from tests.integration.pcc_native_e2e import compile_run_assert_no_libpython

    site, cache = tmp_path / "site", tmp_path / "cache"
    empty = tmp_path / "empty"
    empty.mkdir()
    env = dict(os.environ, PATH=str(empty), HOME=str(tmp_path), PYTHONPATH="", PCC_PACKAGE_SITE="",
               PCC_HOST_PCC=str(empty / "pcc"), PCC_HOST_PYTHON=str(empty / "python"))
    compiler = Path(native_pcc1_compiler).resolve()

    def run(spec, code, target=site, use_links=True):
        links = ["--find-links", str(wheels)] if use_links else []
        process = subprocess.run(
            [str(compiler), "-m", "pip", "install", spec, "--no-index", *links,
             "--target", str(target), "--cache-dir", str(cache), "--json"],
            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
        )
        assert process.returncode == code, (process.stdout[-1600:], process.stderr[-1600:])
        return json.loads(process.stdout)

    for expected in ("installed", "already-satisfied"):
        report = run("site-demo", 0)
        assert report["ok"] and report["no_index"]
        assert report["install_specs"] == ["site-leaf", "site-middle", "site-demo"], report
        assert [r["install_action"] for r in report["installs"]] == [expected] * 3
        _check_site(site)
    (site / "site_leaf.py").unlink()
    assert run("site-demo", 0)["installs"][0]["install_action"] == "installed"
    _check_site(site)
    (site / "shared_pcc_space/demo.py").unlink()
    assert [r["install_action"] for r in run("site-demo", 0)["installs"]] == [
        "already-satisfied", "already-satisfied", "installed",
    ]
    _check_site(site)
    source = """from importlib.metadata import version
from site_demo import value, delta
from sidecar import side

def main():
    print(value + delta, side, version('site-demo'), version('site-leaf'))

main()
"""
    compile_run_assert_no_libpython(
        compiler, tmp_path, driver_src=source, expected_stdout="42 3 1.0 1.0",
        compile_site=str(site), runtime_site=str(site), label="wheel",
    )
    broken = wheels / "broken-1.0-py3-none-any.whl"
    broken.write_bytes(b"incomplete")
    failed = run(str(broken), 2)
    assert not failed["ok"] and "BadZipFile" in str(failed)
    wheels.rename(tmp_path / "moved")
    restored = tmp_path / "restored"
    replay = run("site-demo", 0, restored, use_links=False)
    assert replay["install_specs"] == ["site-leaf", "site-middle", "site-demo"]
    assert all(item["resolved_from"] == "cache" for item in replay["installs"])
    _check_site(restored)
