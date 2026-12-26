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


def test_census_site_uses_its_own_configuration_and_matching_image(tmp_path):
    root = tmp_path / "numpy-2.4.4"
    site = tmp_path / "site"
    extension = site / "numpy" / "_core" / "sample.pcc3-pcc_native-target.so"
    extension.parent.mkdir(parents=True)
    extension.write_bytes(b"current")
    path = tmp_path / "census.json"
    link = dict(status="linked", defines_init=True, missing=[], archive_unresolved=[],
                unavailable_imports=[], image_sha256=hashlib.sha256(b"current").hexdigest())
    report = dict(numpy=root.name, links={"numpy/_core/sample.original.so": link})
    path.write_text(json.dumps(report))
    assert _configured_sources(site, root, (extension,)) == tmp_path / "generated"
    extension.write_bytes(b"other build")
    with pytest.raises(AssertionError, match="sample"):
        _configured_sources(site, root, (extension,))
    extension.write_bytes(b"current")
    link["missing"] = ["source.o"]
    path.write_text(json.dumps(report))
    with pytest.raises(AssertionError, match="sample"):
        _configured_sources(site, root, (extension,))
    link["missing"] = []
    report["links"] = {"numpy/other/sample.original.so": link}
    path.write_text(json.dumps(report))
    with pytest.raises(AssertionError, match="sample"):
        _configured_sources(site, root, (extension,))
