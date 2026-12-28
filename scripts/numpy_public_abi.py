"""Generate NumPy's public ABI header from its C and C++ object producers."""
from __future__ import annotations

import json
import re

from pcc.backend import macho_spec as macho
from pcc.frontends.c.c_abi_layout import builtin_scalar_layout
from scripts import numpy_meson_renderer as meson, numpy_source_config as config
from scripts.bootstrap_parity import native_environment
from scripts.numpy_source_frontier import MANIFEST, digest

TARGET = "arm64-apple-darwin"
OUTPUT = "numpy/_core/_numpyconfig.h"
HIDDEN = '__attribute__((visibility("hidden")))'
# Translate the three typedefs at this ABI boundary. Keep their original
# spellings in the C probe so a different included declaration is visible.
TYPEDEFS = {"off_t": "long long", "PY_LONG_LONG": "long long", "Py_intptr_t": "intptr_t"}


ENDIAN = """#if !defined(__APPLE__) || !defined(__aarch64__)
#error expected Darwin arm64
#endif
#if __BYTE_ORDER__ != 1234 || __ORDER_LITTLE_ENDIAN__ != 1234
#error expected little endian
#endif
#if __has_include(<endian.h>)
#include <endian.h>
#if BYTE_ORDER != LITTLE_ENDIAN || LITTLE_ENDIAN != 1234 || BIG_ENDIAN != 4321
#error inconsistent endian.h
#endif
#define PCC_HAS_ENDIAN_H 1
#else
#define PCC_HAS_ENDIAN_H 0
#endif
"""
# A nonzero trailing byte keeps the negative result out of zerofill.
CPP_PROBE = (ENDIAN + """extern "C" {
unsigned char pcc_numpy_endian[] = { PCC_HAS_ENDIAN_H, 1 };
}
""").encode()
PROBES = (("abi.c", "abi.o", "C"), ("consumer.cpp", "consumer.o", "C++"))


def plan(source):
    rules = config.declarations(source, json.loads(MANIFEST.read_bytes()))
    fields = [f"    sizeof({spelling})," for spelling, _ in config.SIZE_FIELDS.values()]
    probe = ENDIAN + """#include <stddef.h>
#include <wchar.h>
#include <sys/types.h>
#include <Python.h>
#include <complex.h>
unsigned char pcc_numpy_sizes[] = {
""" + "\n".join(fields) + "\n    PCC_HAS_ENDIAN_H\n};\n" + rules["visibility_source"] + "\n"
    return rules, probe.encode()


def _definition(image, name, segment, section):
    rows = [row for row in image.symbols() if row["name"] == name]
    if len(rows) != 1:
        raise ValueError(f"expected one NumPy ABI definition: {name}")
    row = rows[0]
    sections = image.sections()
    if ((row["n_type"] & ~macho.N_PEXT) != (macho.N_SECT | macho.N_EXT)
            or not 1 <= row["n_sect"] <= len(sections) or row["n_desc"] & macho.N_WEAK_DEF):
        raise ValueError(f"invalid NumPy ABI symbol: {name}")
    part = sections[row["n_sect"] - 1]
    delta = row["n_value"] - part["addr"]
    if ((part["segname_str"], part["sectname_str"]) != (segment, section)
            or part["flags"] & macho.SECTION_TYPE != macho.S_REGULAR
            or not 0 <= delta < part["size"]
            or part["offset"] + part["size"] > len(image.data)):
        raise ValueError(f"invalid NumPy ABI section: {name}")
    return row, part, delta


def _table(payload, name, size):
    image = macho.parse_object(payload)
    if image.header["filetype"] != macho.MH_OBJECT or image.header["cputype"] != macho.CPU_TYPE_ARM64:
        raise ValueError("expected an arm64 NumPy ABI object")
    _, part, delta = _definition(image, name, "__DATA", "__data")
    if delta + size > part["size"] or part["nreloc"]:
        raise ValueError("truncated or relocated NumPy ABI table")
    offset = part["offset"] + delta
    return image, payload[offset:offset + size]


def facts(payload):
    """Read emitted sizeof bytes and visibility. Parsing an attribute alone is insufficient."""
    image, raw = _table(payload, "_pcc_numpy_sizes", len(config.SIZE_FIELDS) + 1)
    values = {}
    for i, (name, (spelling, _)) in enumerate(config.SIZE_FIELDS.items()):
        words = TYPEDEFS.get(spelling, spelling).replace("complex", "_Complex").split()
        if raw[i] != builtin_scalar_layout(words, TARGET).size:
            raise ValueError(f"unexpected NumPy ABI size for {name}: {raw[i]}")
        values[name] = raw[i]
    if raw[-1] not in (0, 1):
        raise ValueError("invalid NumPy endian.h probe")
    if raw[-1]:
        values["NPY_HAVE_ENDIAN_H"] = 1
    function, _, _ = _definition(image, "_foo", "__TEXT", "__text")
    values["NPY_VISIBILITY_HIDDEN"] = HIDDEN if function["n_type"] & macho.N_PEXT else ""
    return values


def _parameters(build, payload, consumer, *, profile=None):
    from scripts.numpy_compile_census import require_build_options

    source = build.parents[2]
    rules, probe = plan(source)
    require_build_options(build, {"disable-threading": bool(rules["values"]["NPY_NO_SMP"])},
                          source_options=profile.options if profile else None)
    values = {**rules["values"], **facts(payload)}
    # This public header is consumed by both languages. Requiring the C++
    # probe prevents C's compatibility headers from leaking into C++.
    _, raw = _table(consumer, "_pcc_numpy_endian", 2)
    if raw[0] not in (0, 1) or raw[1] != 1:
        raise ValueError("invalid NumPy C++ endian.h probe")
    endian = {"C": "NPY_HAVE_ENDIAN_H" in values, "C++": bool(raw[0])}
    if not endian["C++"]:
        values.pop("NPY_HAVE_ENDIAN_H", None)

    # Check the complete output of the stock renderer, including the
    # contents outside the field list and the absent endian.h case.
    def expected(match):
        key = match[1]
        if key not in values:
            if key != "NPY_HAVE_ENDIAN_H":
                raise ValueError(f"missing NumPy public field: {key}")
            return f"/* #undef {key} */"
        return f"#define {key} {values[key]}".rstrip()

    template = (source / config.TEMPLATE).read_text()
    header = re.sub(r"^#mesondefine (\w+)$", expected, template, flags=re.MULTILINE)
    return rules, probe, endian, json.dumps(values, sort_keys=True).encode(), header.encode()


def _read(path):
    if (not path.is_file() or path.resolve() != path or path.stat().st_nlink != 1
            or not path.stat().st_size):
        raise ValueError(f"missing, reused or indirect NumPy ABI product: {path}")
    return path.read_bytes()


def evidence(build, folder, cpu, *, profile=None):
    work = folder / "public-config"
    payload = _read(work / "abi.o")
    consumer = _read(work / "consumer.o")
    rules, probe, endian, values, header = _parameters(build, payload, consumer, profile=profile)
    if (_read(work / "abi.c") != probe or _read(work / "consumer.cpp") != CPP_PROBE
            or _read(work / "values.json") != values
            or _read(folder / "generated" / OUTPUT) != header
            or digest(folder / "cpu-renderer/render") != cpu["renderer_sha256"]):
        raise ValueError("NumPy public ABI inputs or header changed")
    return dict(inputs=rules["input_sha256"], compiler_sha256=cpu["compiler_sha256"],
                renderer_sha256=cpu["renderer_sha256"], source_sha256=config.sha(probe),
                object_sha256=config.sha(payload), values_sha256=config.sha(values),
                consumer_source_sha256=config.sha(CPP_PROBE), consumer_object_sha256=config.sha(consumer),
                endian_h=endian, header_sha256=config.sha(header))


def generate(build, folder, includes, compiler, cpu, *, profile=None):
    """Use the same object command and compiled Meson program as the package."""
    from scripts.numpy_compile_census import compile_unit

    source = build.parents[2]
    work = folder / "public-config"
    work.mkdir()
    _, probe = plan(source)
    objects = []
    for (name, obj, language), code in zip(PROBES, (probe, CPP_PROBE), strict=True):
        driver = work / name
        driver.write_bytes(code)
        unit = dict(source=str(driver), output=obj, group="probe", language=language, includes=[], defines=[])
        result = compile_unit(unit, work, includes, TARGET, compiler)
        if result["status"] != "object":
            raise ValueError(f"NumPy public ABI compilation failed: {result}")
        data = _read(work / obj)
        if _read(driver) != code or config.sha(data) != result["object_sha256"]:
            raise ValueError(f"changed NumPy ABI inputs: {name}")
        objects.append(data)
    _, original, _, params, _ = _parameters(build, *objects, profile=profile)
    renderer = folder / "cpu-renderer/render"
    if (original != probe
            or cpu["compiler_sha256"] != (digest(compiler) if compiler else None)
            or digest(renderer) != cpu["renderer_sha256"]):
        raise ValueError("changed NumPy ABI probe, compiler or renderer")
    values = work / "values.json"
    values.write_bytes(params)
    output = folder / "generated" / OUTPUT
    if output.is_symlink() or output.exists():
        raise ValueError("pre-existing NumPy public header")
    env = native_environment(dict(HOME=str(work), TMPDIR=str(work)), work)
    meson._run([str(renderer), str(source / config.MESON_ROOT), str(source / config.TEMPLATE),
                str(output), str(values)], work, env, "render", 60)
    receipt = evidence(build, folder, cpu, profile=profile)
    if (receipt["object_sha256"] != config.sha(objects[0])
            or receipt["consumer_object_sha256"] != config.sha(objects[1])):
        raise ValueError("NumPy ABI object changed")
    return receipt
