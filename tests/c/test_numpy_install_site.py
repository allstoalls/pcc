"""Check the sdist payload independently of the Darwin compile and loader gates."""
import json
from pathlib import Path
import shutil
import sys
import zipfile

import pytest

from scripts import numpy_install_site as install
from tests.integration.numpy_native_import import _configured_sources


@pytest.mark.parametrize("member", [install.info.PRODUCT, "numpy/_core/array.so"])
# The script publishes the macOS wheel from a POSIX host.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_private_build_paths_prevent_export_without_changing_the_original(tmp_path, member):
    wheel = tmp_path / install.WHEEL_NAME
    private = tmp_path / "producer"
    with zipfile.ZipFile(wheel, "x") as archive:
        archive.writestr(member, bytes(private) + b"/numpy/src/header.hpp:7: failed")
    before = install.digest(wheel)
    target = tmp_path / "release"
    with pytest.raises(ValueError, match="private build path"):
        install._export_wheel(wheel, target, before, roots=(private,))
    assert not list(target.iterdir()) and install.digest(wheel) == before


# The script publishes the macOS wheel from a POSIX host.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_numpy_receipt_must_belong_to_the_selected_site(tmp_path, monkeypatch):
    from pcc.driver.cli_bootstrap import _native_install_manifest_json

    source = tmp_path / "__init__.py"
    source.write_text("number = 1\n")
    metadata = tmp_path / "METADATA"
    metadata.write_text("Metadata-Version: 2.2\nName: numpy\nVersion: 2.4.4\n")
    sources = {"numpy/__init__.py": source, install.METADATA + "/METADATA": metadata}
    hashes = {name: install.digest(path) for name, path in sources.items()}
    monkeypatch.setattr(install, "_SOURCE_SHA256", install.inventory_digest(hashes))
    wheel = tmp_path / f"{install.DIST}-{install.pcc_native_wheel_tag()}.whl"
    payload = install._write_wheel(wheel, sources, {})
    site = tmp_path / "installed"
    manifest = json.loads(_native_install_manifest_json(
        str(wheel), str(site), str(tmp_path / "cache"), [], "pcc-native"))
    assert manifest["install_success"]
    receipt = dict(payload_sha256=payload, wheel_sha256=install.digest(wheel))
    install._check_site(site, receipt, wheel_name=wheel.name)
    moved = tmp_path / "moved"
    shutil.copytree(site, moved)
    with pytest.raises(ValueError, match="wrong native NumPy installation"):
        install._check_site(moved, receipt, wheel_name=wheel.name)


# The script publishes the macOS wheel from a POSIX host.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_accelerate_wheel_filename_and_metadata_require_macos_14(tmp_path, monkeypatch):
    data = tmp_path / "product"
    data.write_bytes(b"generated")
    products = {"numpy/generated.py": (data, install.digest(data))}
    monkeypatch.setattr(install, "_SOURCE_SHA256", install.inventory_digest({}))
    wheel = tmp_path / f"{install.DIST}-pcc3-pcc_native-macosx_14_0_arm64.whl"
    install._write_wheel(wheel, {}, products)
    with zipfile.ZipFile(wheel) as archive:
        metadata = archive.read(install.METADATA + "/WHEEL").decode()
        assert "Tag: pcc3-pcc_native-macosx_14_0_arm64" in metadata.splitlines()
    with pytest.raises(ValueError, match="deployment target"):
        install._write_wheel(tmp_path / wheel.name.replace("_14_", "_12_"), {}, products)
    directory = tmp_path / "wheels"
    checksum = install.digest(wheel)
    install._export_wheel(wheel, directory, checksum)
    retained = directory / wheel.name
    assert retained.read_bytes() == wheel.read_bytes() and not retained.samefile(wheel)
    with pytest.raises(FileExistsError):
        install._export_wheel(wheel, directory, checksum)
    wheel.write_bytes(b"replaced")
    with pytest.raises(ValueError, match="changed after packaging"):
        install._export_wheel(wheel, tmp_path / "another", checksum)
    assert not list((tmp_path / "another").iterdir())
    assert list(directory.iterdir()) == [retained] and install.digest(retained) == checksum


def test_accelerate_wheel_tag_cannot_override_the_extension_abi(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_PLATFORM_TAG", "macosx_14_0_arm64")
    with pytest.raises(ValueError, match="extension ABI"):
        install._products(tmp_path, tmp_path / install.DIST, {}, "")


# The script publishes the macOS wheel from a POSIX host.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_install_rules_match_the_stock_meson_paths_and_preserve_the_python_payload(tmp_path):
    source = Path(__file__).resolve().parents[2] / "projects" / install.DIST
    sources = install.source_payload(source)
    # Independent Meson intro-install_plan.json, with the 26 install_subdirs
    # expanded and the absolute paths and {py_platlib} prefix removed.
    mapping = {name: path.relative_to(source).as_posix() for name, path in sources.items()
               if name.startswith("numpy/")}
    assert len(mapping) == 858
    assert install.inventory_digest(mapping) == "8f6377b12e1ea8510f6b48b2f191c692578a65f8ec78baefd23b63521e942b65"
    assert len([name for name in sources if "/licenses/" in name]) == 17
    assert not any(name.endswith((".so", ".a", ".pyc", ".dylib")) for name in sources)

    # Exercise only the original source members through the real host installer.
    # This intentionally incomplete package must never pass the application gate.
    site = tmp_path.resolve() / "installed"
    wheel = site.parent / f"{install.DIST}-{install.pcc_native_wheel_tag()}.whl"
    payload = install._write_wheel(wheel, sources, {})
    install._install(wheel, site, [sys.executable, "-m", "pcc"])
    manifest = json.loads((site / install.MANIFEST).read_bytes())
    assert manifest["import_attempted"] is False and not (site / install.info.PRODUCT).exists()
    receipt = dict(payload_sha256=payload, wheel_sha256=install.digest(wheel))
    install._check_site(site, receipt, wheel_name=wheel.name)
    with pytest.raises(ValueError, match="different wheel"):
        install._check_site(site, receipt, wheel_name=wheel.name.replace("2.4.4", "2.4.5"))
    with pytest.raises(FileNotFoundError, match="installation.json"):
        _configured_sources(site, source, (), "pcc0")
    with pytest.raises(ValueError, match="fresh NumPy installation"):
        install.install_site(site.parent, wheel_dir=site.parent / "wheels")
    (site / "numpy/version.py").write_text("changed\n")
    with pytest.raises(ValueError, match="differs from the packaged payload"):
        install._check_site(site, receipt, wheel_name=wheel.name)
