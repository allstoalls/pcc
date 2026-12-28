"""A complete NumPy input plan must not read any previous Meson build."""
import json
from pathlib import Path
import shutil

import pytest

from scripts import numpy_darwin_source as darwin, numpy_meson_extensions as modules
from scripts import numpy_private_abi as private, numpy_public_abi as public
from scripts.numpy_source_frontier import inventory_digest
from tests.c.test_numpy_public_abi import consumer_object, probe_object


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    stock = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"
    source = root / stock.name
    for name in {*modules.RULES, *private.stock.PINS, *public.config.INPUTS, private.CONSUMER}:
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(stock / name, source / name)
    sdk = root / "MacOSX.sdk"
    framework = sdk / "System/Library/Frameworks/Accelerate.framework/Accelerate.tbd"
    framework.parent.mkdir(parents=True)
    framework.write_text("test SDK identity")
    (sdk / "SDKSettings.json").write_text(json.dumps({"Version": "27.2", "CanonicalName": "macosx27.2"}))
    monkeypatch.setenv("SDKROOT", str(sdk))
    monkeypatch.setenv("MACOSX_DEPLOYMENT_TARGET", "14.0")
    return source


def test_unconfigured_sources_match_the_recorded_darwin_arm64_compiler_inputs(inputs):
    profile = darwin.configure(inputs, "0x030e0000")
    units = darwin.units(profile, Path("/generated"))
    assert len(units) == 177
    # All C/C++ source paths, outputs, groups, ordered includes and macros
    # from the independent SDK 27.2 configuration, with just its roots rebased.
    def normalized_path(value):
        return Path(value).as_posix().replace(inputs.as_posix(), "/source")

    normalized = [dict(u, source=normalized_path(u["source"]),
                       includes=[normalized_path(p) for p in u["includes"]]) for u in units]
    assert inventory_digest(normalized) == "3a79d48fe0200965d271ad1baffbecd05ec6fbb7ea09593667337442aadd5eb1"
    build = inputs / "build/pcc-package/meson-build"
    proof = private.plan(build, profile=profile)
    assert len(proof["probes"]) == 134
    _, header = private._parameters(build, proof, {}, profile=profile)
    assert b"#define HAVE_EXTERNAL_LAPACK 1" in header
    public._parameters(build, probe_object(), consumer_object(), profile=profile)
    assert not (inputs / "build").exists()


def test_darwin_source_rejects_legacy_accelerate(inputs, monkeypatch):
    monkeypatch.setenv("MACOSX_DEPLOYMENT_TARGET", "13.2")
    with pytest.raises(ValueError, match="13.3"):
        darwin.configure(inputs, "0x030e0000")
