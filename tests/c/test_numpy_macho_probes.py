"""Prove actual Mach-O symbol use and storage for the NumPy configuration."""
from pathlib import Path
import json
import sys

import pytest

from pcc.backend import macho_exec, macho_spec as macho
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
from pcc.frontends.c.preprocessor import preprocess
from scripts import numpy_macho_probes as probes
from scripts.numpy_meson_renderer import MANIFEST, plan
from scripts.numpy_public_abi import TARGET


@pytest.fixture(scope="module")
def inventory():
    stock = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"
    return {p["name"]: p for p in plan(stock, json.loads(MANIFEST.read_bytes()))["probes"]}


def _object(source):
    text = preprocess(source, target_triple=TARGET)
    result = _compile_preprocessed_translation_unit_artifact("query.c", text, target_triple=TARGET)
    return emit_owned_object(result["ir_text"], TARGET)


def test_stock_function_probe_needs_both_relocations_from_main(inventory):
    probe = inventory["sin"]
    payload = _object(probe["source"])
    probes.check_object(probe, payload)
    with pytest.raises(ValueError, match="strong"):
        probes.check_object(inventory["cos"], payload)
    # Keep the exact import and both relocation entries. Only move the
    # low half out of the address computation in main.
    text = macho.parse_object(payload).sections()[0]
    shifted = bytearray(payload)
    start = text["reloff"]
    offset = int.from_bytes(shifted[start:start + 4], "little")
    shifted[start:start + 4] = (offset + 4).to_bytes(4, "little")
    with pytest.raises(ValueError, match="function address"):
        probes.check_object(probe, bytes(shifted))


@pytest.mark.parametrize("spelling", ("thread_local", "_Thread_local", "__thread"))
def test_stock_thread_local_storage_rejects_an_ordinary_global(inventory, spelling):
    probe = inventory[spelling]
    payload = _object(probe["source"])
    probes.check_object(probe, payload)
    plain = _object(probe["source"].replace(spelling, ""))
    with pytest.raises(ValueError, match="TLS"):
        probes.check_object(probe, plain)
    with pytest.raises(ValueError, match="strong"):
        probes.check_object(probe, payload.replace(b"__tlv_bootstrap", b"__bad_bootstrap"))


@pytest.mark.pcc_gate(probe=lambda: sys.platform == "darwin")
def test_provider_must_export_the_function_in_the_probe(inventory):
    # pcc has its own sin. The complex functions still come from the platform.
    probe = inventory["csin"]
    payload = _object(probe["source"])
    image = macho_exec.link_executable([payload])
    probes.check_link(probe, image)
    with pytest.raises(ValueError, match="strong"):
        probes.check_link(inventory["ccos"], image)
    with pytest.raises(ValueError, match="kind"):
        probes.check_link(probe, payload)
    with pytest.raises(ValueError, match="provider"):
        probes.check_link(probe, image.replace(b"libSystem.B.dylib", b"libQuoted.B.dylib"))


@pytest.mark.pcc_gate(probe=lambda: sys.platform == "darwin")
def test_a_function_of_the_c_library_may_be_in_the_image(inventory):
    # A real link takes sin from the runtime archive. A name that pcc does not own must come from the platform.
    for name, owned in (("sin", True), ("sinl", True), ("backtrace", False)):
        probe = dict(inventory["sin"], name=name)
        payload = _object(f"extern int {name}(void);\nint main(void) {{ return (int)(long)&{name}; }}")
        image = macho_exec.link_executable([payload, _object(f"void {name}(void) {{}}")])
        if owned:
            probes.check_link(probe, image)
        else:
            with pytest.raises(ValueError, match="strong"):
                probes.check_link(probe, image)
