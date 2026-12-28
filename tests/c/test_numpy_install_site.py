"""Check the sdist payload independently of the Darwin compile and loader gates."""
import json
from pathlib import Path
import sys

import pytest

from scripts import numpy_install_site as install
from tests.integration.numpy_native_import import _configured_sources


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
    install._check_site(site, receipt)
    with pytest.raises(FileNotFoundError, match="installation.json"):
        _configured_sources(site, source, (), "pcc0")
    (site / "numpy/version.py").write_text("changed\n")
    with pytest.raises(ValueError, match="differs from the packaged payload"):
        install._check_site(site, receipt)
