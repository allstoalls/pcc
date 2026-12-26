"""The application gate must use the images and generated Python of the measured build."""
import hashlib
import json
from pathlib import Path

import pytest

from tests.integration.numpy_native_import import _configured_sources


def test_behavior_reference_covers_all_sections_and_retains_whitespace():
    data = Path(__file__).parent / "integration" / "numpy_behavior.json"
    lines = json.loads(data.read_text(encoding="utf-8"))
    assert len([line for line in lines if line.startswith("## ")]) == 19
    assert lines[-1] == "done" and not any(line.startswith("FAILED ") for line in lines)
    assert any(line.endswith("shapes (2,) (3,) ") for line in lines)


def test_census_site_uses_its_own_configuration_and_matching_image(tmp_path, monkeypatch):
    root = tmp_path / "numpy-2.4.4"
    site = tmp_path / "site"
    extension = site / "numpy" / "_core" / "sample.pcc3-pcc_native-target.so"
    extension.parent.mkdir(parents=True)
    extension.write_bytes(b"current")
    path = tmp_path / "census.json"
    runtime = tmp_path / "runtime"
    runtime.write_bytes(b"runtime")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(runtime))
    link = dict(owner="host pcc", runtime_sha256=hashlib.sha256(b"runtime").hexdigest(),
                status="linked", defines_init=True, missing=[], archive_unresolved=[],
                unavailable_imports=[], image_sha256=hashlib.sha256(b"current").hexdigest())
    report = dict(numpy=root.name, compiler=None, links={"numpy/_core/sample.original.so": link})
    path.write_text(json.dumps(report))
    assert _configured_sources(site, root, (extension,), "pcc0") == tmp_path / "generated"
    extension.write_bytes(b"other build")
    with pytest.raises(AssertionError, match="sample"):
        _configured_sources(site, root, (extension,), "pcc0")
    extension.write_bytes(b"current")
    link["missing"] = ["source.o"]
    path.write_text(json.dumps(report))
    with pytest.raises(AssertionError, match="sample"):
        _configured_sources(site, root, (extension,), "pcc0")
    link["missing"] = []
    report["links"] = {"numpy/other/sample.original.so": link}
    path.write_text(json.dumps(report))
    with pytest.raises(AssertionError, match="sample"):
        _configured_sources(site, root, (extension,), "pcc0")


@pytest.mark.parametrize("compiler", ["pcc0", "pcc1"])
def test_census_cannot_substitute_another_compiler_or_runtime(tmp_path, monkeypatch, compiler):
    site = tmp_path / "site"
    site.mkdir()
    root = tmp_path / "numpy-2.4.4"
    binary = tmp_path / "pcc1"
    binary.write_bytes(b"compiler")
    runtime = tmp_path / "runtime"
    runtime.write_bytes(b"runtime")
    monkeypatch.setenv("PCC1_BINARY", str(binary))
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(runtime))
    native = compiler == "pcc1"
    owner = "native pcc" if native else "host pcc"
    link = dict(owner=owner, runtime_sha256=hashlib.sha256(b"runtime").hexdigest(),
                status="linked", matches_host_link=True)
    report = dict(numpy=root.name, links={"example": link},
                  compiler={"sha256": hashlib.sha256(b"compiler").hexdigest()} if native else None)

    def configure(arm=compiler):
        (tmp_path / "census.json").write_text(json.dumps(report))
        return _configured_sources(site, root, (), arm)

    assert configure() == tmp_path / "generated"
    with pytest.raises(AssertionError, match="was not built by"):
        configure("pcc0" if native else "pcc1")
    link["owner"] = "host pcc" if native else "native pcc"
    with pytest.raises(AssertionError, match="example"):
        configure()
    link["owner"] = owner
    runtime.write_bytes(b"changed")
    with pytest.raises(AssertionError, match="example"):
        configure()
    runtime.write_bytes(b"runtime")
    if native:
        link["matches_host_link"] = False
        with pytest.raises(AssertionError, match="example"):
            configure()
        link["matches_host_link"] = True
        binary.write_bytes(b"replacement")
        with pytest.raises(AssertionError, match="was not built by"):
            configure()
