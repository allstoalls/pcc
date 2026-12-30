"""Check Darwin arm64 evidence for NumPy's private configuration probes.

The compiler can accept an attribute without implementing it. Keep the raw
result in the build but only publish facts established by the object, linked
program or a separate execution with valid arguments.
"""
from __future__ import annotations

from pcc.backend import macho_spec as macho
from pcc.backend.c_library_names import library_aliases
from pcc.backend.darwin_c_library import DARWIN_C_LIBRARY
from pcc.backend.macho_exec import validate_executable_imports
from scripts import numpy_public_abi as abi
from scripts.verify_nolibpython import linked_libraries


def _arm_image(payload, kind):
    image = macho.parse_object(payload)
    if image.header["filetype"] != kind or image.header["cputype"] != macho.CPU_TYPE_ARM64:
        raise ValueError("wrong NumPy probe architecture or image kind")
    return image


def _relocations(image, section):
    symbols = image.symbols()
    result = {}
    for item in image.relocations(section):
        offset = item["r_address"]
        idx = item["r_symbolnum"]
        if (not item["r_extern"] or not 0 <= idx < len(symbols) or offset in result
                or offset < 0 or offset + (1 << item["r_length"]) > section["size"]):
            raise ValueError("invalid NumPy probe relocation")
        result[offset] = (symbols[idx]["name"], item["r_type"], item["r_length"], item["r_pcrel"])
    return result


def _imported(image, name):
    rows = [s for s in image.symbols() if s["name"] == name]
    if (len(rows) != 1 or rows[0]["n_type"] != (macho.N_EXT | macho.N_UNDF)
            or rows[0]["n_sect"] or rows[0]["n_value"] or rows[0]["n_desc"] & macho.N_WEAK_REF):
        raise ValueError(f"expected one strong NumPy probe import: {name}")


def _provided(image, name):
    """The platform exports the function, or the image has pcc's own."""
    owned = name in DARWIN_C_LIBRARY or name[1:] in library_aliases()
    if owned and any(s["name"] == name and s["n_sect"] for s in image.symbols()):
        abi._definition(image, name, "__TEXT", "__text")
    else:
        _imported(image, name)


def _check_address(image, name):
    # The prologue is optional. Both halves of the GOT load must be in
    # main, adjacent and refer to the same external definition.
    main, text, start = abi._definition(image, "_main", "__TEXT", "__text")
    _imported(image, name)
    relocations = _relocations(image, text)
    offset = min(relocations, default=-1)
    if offset < start or offset % 4 or any(
        s["n_sect"] == main["n_sect"] and main["n_value"] < s["n_value"] <= text["addr"] + offset + 4
        for s in image.symbols()
    ) or relocations != {
        offset: (name, macho.ARM64_RELOC_GOT_LOAD_PAGE21, 2, 1),
        offset + 4: (name, macho.ARM64_RELOC_GOT_LOAD_PAGEOFF12, 2, 0),
    }:
        raise ValueError(f"missing NumPy function address: {name}")


def _check_thread_storage(image):
    rows = {r["name"]: r for r in image.symbols()}
    if len(rows) != len(image.symbols()):
        raise ValueError("duplicate NumPy TLS symbol")
    sections = image.sections()
    for name, kind, size in (("_foo", macho.S_THREAD_LOCAL_VARIABLES, 24),
                             ("_foo$tlv$init", macho.S_THREAD_LOCAL_REGULAR, 4)):
        item = rows.get(name)
        if (item is None or item["n_type"] != (macho.N_SECT | (macho.N_EXT if name == "_foo" else 0))
                or not 1 <= item["n_sect"] <= len(sections)):
            raise ValueError(f"invalid NumPy TLS object symbol: {name}")
        section = sections[item["n_sect"] - 1]
        if (section["flags"] & macho.SECTION_TYPE != kind or item["n_value"] != section["addr"]
                or section["size"] != size or section["offset"] + size > len(image.data)):
            raise ValueError(f"invalid NumPy TLS object section: {name}")
    _imported(image, "__tlv_bootstrap")
    if _relocations(image, sections[rows["_foo"]["n_sect"] - 1]) != {
        0: ("__tlv_bootstrap", macho.ARM64_RELOC_UNSIGNED, 3, 0),
        16: ("_foo$tlv$init", macho.ARM64_RELOC_UNSIGNED, 3, 0),
    }:
        raise ValueError("incomplete NumPy TLS descriptor")


def check_object(probe, payload):
    image = _arm_image(payload, macho.MH_OBJECT)
    if probe["kind"] == "function":
        _check_address(image, "_" + probe["name"])
    elif probe["kind"] == "tls":
        _check_thread_storage(image)
    elif probe["kind"] in ("builtin", "run"):
        abi._definition(image, "_main", "__TEXT", "__text")


def check_link(probe, payload):
    image = _arm_image(payload, macho.MH_EXECUTE)
    if linked_libraries(payload) != ["/usr/lib/libSystem.B.dylib"]:
        raise ValueError("wrong NumPy probe library provider")
    validate_executable_imports(payload)
    if probe["kind"] == "function":
        _provided(image, "_" + probe["name"])
