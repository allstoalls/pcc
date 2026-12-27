"""Bounded host-PCC development producer of the original public NumPy config.

Only Linux x86-64 LP64 is admitted here. This is a compile-only proof of the
public header's configuration facts, using the pinned stock Meson renderer.
It is not Meson setup, native pcc1 admission or complete NumPy configuration.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import time

TEMPLATE = "numpy/_core/include/numpy/_numpyconfig.h.in"
BUILD = "numpy/_core/meson.build"
OPTIONS = "meson.options"
MESON_ROOT = "vendored-meson/meson"
ATTRIBUTES = MESON_ROOT + "/mesonbuild/compilers/c_function_attributes.py"
CLIKE = MESON_ROOT + "/mesonbuild/compilers/mixins/clike.py"
RENDERER = MESON_ROOT + "/mesonbuild/utils/universal.py"
DATA_OWNER = MESON_ROOT + "/mesonbuild/build.py"
# Optional bounded preparation must not consume the original two 90 s
# translation-unit budgets or the hosted job's five-minute deadline.
CONFIG_PROOF_SECONDS = 30
INPUTS = (TEMPLATE, BUILD, OPTIONS, ATTRIBUTES, CLIKE, RENDERER, DATA_OWNER)
# These are the expected SysV LP64 values, not a generated header. Each is
# required to pass a real owned compiler static assertion before rendering.
SIZE_FIELDS = {
    "NPY_SIZEOF_SHORT": ("short", 2),
    "NPY_SIZEOF_INT": ("int", 4),
    "NPY_SIZEOF_LONG": ("long", 8),
    "NPY_SIZEOF_LONGLONG": ("long long", 8),
    "NPY_SIZEOF_FLOAT": ("float", 4),
    "NPY_SIZEOF_DOUBLE": ("double", 8),
    "NPY_SIZEOF_LONGDOUBLE": ("long double", 16),
    "NPY_SIZEOF_INTP": ("size_t", 8),
    "NPY_SIZEOF_UINTP": ("size_t", 8),
    "NPY_SIZEOF_WCHAR_T": ("wchar_t", 4),
    "NPY_SIZEOF_OFF_T": ("off_t", 8),
    "NPY_SIZEOF_PY_INTPTR_T": ("Py_intptr_t", 8),
    "NPY_SIZEOF_PY_LONG_LONG": ("PY_LONG_LONG", 8),
    "NPY_SIZEOF_COMPLEX_FLOAT": ("complex float", 8),
    "NPY_SIZEOF_COMPLEX_DOUBLE": ("complex double", 16),
    "NPY_SIZEOF_COMPLEX_LONGDOUBLE": ("complex long double", 32),
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def host_supported() -> bool:
    return sys.platform == "linux" and platform.machine().lower() in ("x86_64", "amd64")


def _input(source: Path, manifest: dict, relative: str) -> bytes:
    path = source / relative
    if path.is_symlink() or not path.resolve().is_relative_to(source.resolve()):
        raise ValueError("public config input must be an original regular file: " + relative)
    raw = path.read_bytes()
    if sha(raw) != manifest["sha256"].get(relative):
        raise ValueError("public config source pin mismatch: " + relative)
    return raw


def _single(pattern: str, text: str) -> str:
    matches = re.findall(pattern, text, flags=re.MULTILINE)
    if len(matches) != 1:
        raise ValueError("pinned Meson configuration declaration changed")
    return matches[0]


def _visibility_probe(raw: bytes) -> str:
    matches = []
    for node in ast.walk(ast.parse(raw)):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values):
                if isinstance(key, ast.Constant) and key.value == "visibility:hidden":
                    if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
                        raise ValueError("stock Meson visibility probe changed")
                    matches.append(value.value)
    if len(matches) != 1:
        raise ValueError("stock Meson visibility probe unavailable")
    return matches[0]


def declarations(source: Path, manifest: dict) -> dict:
    """Validate NumPy's public rules independently of the target ABI."""
    inputs = {name: _input(source, manifest, name) for name in INPUTS}
    build = inputs[BUILD].decode()
    vals = {}
    for name, (typename, _) in SIZE_FIELDS.items():
        # Both supported targets use the non-MSVC branch.
        if re.search(r"'" + re.escape(name) + r"'\s*,\s*(?:cc\.sizeof\(\s*)?'" +
                     re.escape(typename) + r"'", build) is None:
            raise ValueError("original Meson size field changed: " + name)
    vals["NPY_ABI_VERSION"] = _single(r"^C_ABI_VERSION\s*=\s*'(0x[0-9a-fA-F]+)'$", build)
    vals["NPY_API_VERSION"] = _single(r"^C_API_VERSION\s*=\s*'(0x[0-9a-fA-F]+)'$", build)
    disabled = _single(r"^option\('disable-threading',\s*type:\s*'boolean',\s*value:\s*(true|false),",
                       inputs[OPTIONS].decode())
    vals["NPY_NO_SMP"] = int(disabled == "true")
    template = inputs[TEMPLATE].decode()
    fields = re.findall(r"^#mesondefine ([A-Za-z0-9_]+)$", template, flags=re.MULTILINE)
    expected = {*vals, *SIZE_FIELDS, "NPY_HAVE_ENDIAN_H", "NPY_VISIBILITY_HIDDEN"}
    if len(fields) != len(expected) or set(fields) != expected:
        raise ValueError("public template fields differ from proved configuration")
    return {"input_sha256": {name: sha(raw) for name, raw in inputs.items()},
            "values": vals, "visibility_source": _visibility_probe(inputs[ATTRIBUTES])}


def plan(source: Path, manifest: dict) -> dict:
    """Derive the Linux x86-64 LP64 proof from the stock declarations."""
    rules = declarations(source, manifest)
    vals = {name: size for name, (_type, size) in SIZE_FIELDS.items()}
    vals.update(rules["values"], NPY_HAVE_ENDIAN_H=1, NPY_VISIBILITY_HIDDEN="")
    types = dict(SIZE_FIELDS.values())
    lines = ["#include <stddef.h>", "#include <wchar.h>", "#include <sys/types.h>",
             "#include <Python.h>", "#include <complex.h>", "#include <endian.h>"]
    symbols = []
    for index, (typename, value) in enumerate(types.items()):
        name = "pcc_numpy_config_size_" + str(index)
        symbols.append(name)
        lines += [f'_Static_assert(sizeof({typename}) == {value}, "{typename}");',
                  f"int {name}(void) {{ return sizeof({typename}); }}"]
    symbols.append("pcc_numpy_config_endian")
    lines += ['_Static_assert(LITTLE_ENDIAN == 1234 && BIG_ENDIAN == 4321, "endian constants");',
              '_Static_assert(BYTE_ORDER == LITTLE_ENDIAN, "endian");',
              "int pcc_numpy_config_endian(void) { return BYTE_ORDER; }"]
    return {**rules, "values": vals, "size_source": "\n".join(lines) + "\n",
            "size_symbols": tuple(symbols)}


def _elf_functions(payload: bytes):
    from pcc.backend.elf_x86_64 import EM_X86_64, STB_GLOBAL, STT_FUNC, parse_relocatable
    obj = parse_relocatable(payload)
    if obj.machine != EM_X86_64:
        raise ValueError("public config proof object must be owned x86-64 ELF")
    return {s.name: s for s in obj.symbols if s.section_index and s.binding == STB_GLOBAL and s.type == STT_FUNC}


def prove_visibility(payload: bytes) -> bool:
    from pcc.backend.elf_x86_64 import STV_DEFAULT, STV_HIDDEN
    symbol = _elf_functions(payload).get("foo")
    if symbol is None or symbol.visibility not in (STV_DEFAULT, STV_HIDDEN):
        raise ValueError("stock visibility probe has no unambiguous global function symbol")
    return symbol.visibility == STV_HIDDEN


# Run the exact pinned vendored renderer, not a replacement implementation.
# The child is isolated and bytecode writes are disabled, so it cannot add
# __pycache__ to the original authenticated source tree.
STOCK_RENDER = """
import json
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from mesonbuild import build
from mesonbuild.utils import universal
root = Path(sys.argv[1]).resolve()
assert Path(build.__file__).resolve() == root / "mesonbuild/build.py"
assert Path(universal.__file__).resolve() == root / "mesonbuild/utils/universal.py"
values = json.loads(Path(sys.argv[4]).read_text())
missing, useless = universal.do_conf_file(sys.argv[2], sys.argv[3],
                                        build.ConfigurationData(values), "meson")
assert not missing and not useless
"""


def render_command(source: Path, template: Path, output: Path, values: Path, *, interpreter):
    return [str(interpreter), "-I", "-B", "-c", STOCK_RENDER, str(source / MESON_ROOT),
            str(template), str(output), str(values)]


def validate_rendered(payload: bytes, values: dict):
    text = payload.decode()
    rows = re.findall(r"^#define (NPY_[A-Za-z0-9_]+)(?: ([^\r\n]*))?$", text, flags=re.MULTILINE)
    fields = dict(rows)
    expected = {name: str(value) for name, value in values.items()}
    if len(rows) != len(fields) or fields != expected or "#mesondefine" in text:
        raise ValueError("stock rendered public configuration does not match proved fields")


def produce(source, manifest, out, includes, *, run, compile_command, env, cwd,
            timeout, rss_limit, report, interpreter):
    """Emit only a proved development include. A failure never publishes one."""
    if not host_supported():
        report.update(status="BLOCKED", reason="public config development owner requires Linux x86-64",
                      production_qualified=False)
        return None
    proof = plan(source, manifest)
    report.update(status="UNRUN", mode="host-PCC/public-config/compile-only",
                  production_qualified=False, input_sha256=proof["input_sha256"], probes=[],
                  proof_total_seconds=CONFIG_PROOF_SECONDS)
    work = out / "public-config-proofs"
    work.mkdir()
    cfg = out / "public-config"
    deadline = time.monotonic() + min(timeout, CONFIG_PROOF_SECONDS)
    def remaining():
        value = deadline - time.monotonic()
        if value <= 0:
            raise TimeoutError("public configuration proof total deadline elapsed")
        return value
    try:
        for kind in ("size", "visibility"):
            path, obj = work / (kind + ".c"), work / (kind + ".o")
            path.write_text(proof[kind + "_source"], encoding="utf-8")
            row = {"kind": kind, "source": str(path), "source_sha256": sha(path.read_bytes()),
                   "object": str(obj), "status": "UNRUN"}
            report["probes"].append(row)
            command = compile_command(path, obj, includes, interpreter=interpreter)
            row["command"] = command
            row["process"] = run(command, cwd=cwd, env=env, log_path=work / (kind + ".log"),
                                 timeout=remaining(), rss_limit=rss_limit, native=False)
            payload = obj.read_bytes()
            if sha(path.read_bytes()) != row["source_sha256"]:
                raise ValueError("compiler changed public config proof source")
            row["object_sha256"] = sha(payload)
            if kind == "size":
                if set(_elf_functions(payload)) != set(proof["size_symbols"]):
                    raise ValueError("public config size proof object lacks required functions")
                row["status"] = "PASS"
                row["facts"] = {name: value for name, (_type, value) in SIZE_FIELDS.items()}
                row["facts"]["NPY_HAVE_ENDIAN_H"] = 1
            else:
                hidden = prove_visibility(payload)
                row.update(status="PASS", symbol_visibility="HIDDEN" if hidden else "DEFAULT",
                           hidden_supported=hidden)
                proof["values"]["NPY_VISIBILITY_HIDDEN"] = '__attribute__((visibility("hidden")))' if hidden else ""
        values_file = work / "configuration.json"
        values_file.write_text(json.dumps(proof["values"], sort_keys=True) + "\n")
        # The renderer candidate is deliberately separate from the include
        # path until output and all source pins have been rechecked.
        generated = work / "_numpyconfig.h"
        command = render_command(source, source / TEMPLATE, generated, values_file, interpreter=interpreter)
        report["renderer"] = {"command": command, "configuration_sha256": sha(values_file.read_bytes())}
        report["renderer"]["process"] = run(command, cwd=cwd, env=env, log_path=work / "render.log",
                                             timeout=remaining(), rss_limit=rss_limit, native=False)
        data = generated.read_bytes()
        validate_rendered(data, proof["values"])
        if sha(values_file.read_bytes()) != report["renderer"]["configuration_sha256"]:
            raise ValueError("stock renderer changed configuration data")
        if any(sha(_input(source, manifest, name)) != expected for name, expected in proof["input_sha256"].items()):
            raise ValueError("original public configuration inputs changed")
        for row in report["probes"]:
            if (sha(Path(row["source"]).read_bytes()) != row["source_sha256"]
                    or sha(Path(row["object"]).read_bytes()) != row["object_sha256"]):
                raise ValueError("public config proof bytes changed")
        cfg.mkdir()
        header = cfg / "_numpyconfig.h"
        generated.rename(header)
        report.update(status="PUBLIC_HEADER_EMITTED", header=str(header), header_sha256=sha(data),
                      values=proof["values"], production_qualified=False)
        return cfg
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError, TimeoutError) as exc:
        for row in report["probes"]:
            if row["status"] == "UNRUN":
                row["status"] = "FAILED"
        report.update(status="BLOCKED", reason=str(exc))
        return None
