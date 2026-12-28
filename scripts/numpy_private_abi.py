"""Run NumPy 2.4.4's private header checks using the selected Darwin compiler."""
from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys

from scripts import numpy_macho_probes as macho, numpy_meson_renderer as meson
from scripts import numpy_private_config_plan as stock, numpy_public_abi as abi
from scripts.bootstrap_parity import native_environment
from scripts.numpy_source_frontier import MANIFEST, digest
from scripts.numpy_source_private_config import PRIVATE_TEMPLATE

OUTPUT = "numpy/_core/config.h"
CONSUMER = "numpy/_core/src/common/npy_config.h"
OPTIONS = {
    "disable-optimization": False, "disable-threading": False, "enable-openmp": False,
    "blas": "auto", "lapack": "auto", "use-ilp64": False,
}
# The original compiler probes for these features are link checks. In
# particular their overflow destination must never be dereferenced. Check
# the actual operations with live values in a separate, executable program.
BUILTINS = r"""
#include <math.h>

static volatile double zero = 0.0;
static volatile int number = 5;
int main(void) {
    double inf = 1.0 / zero;
    double nan = zero / zero;
    if (!__builtin_isnan(nan) || __builtin_isnan(inf)) return 1;
    if (!__builtin_isinf(inf) || __builtin_isinf(nan)) return 2;
    if (__builtin_isfinite(inf) || !__builtin_isfinite(zero)) return 3;
    if (__builtin_signbit(zero) || !__builtin_signbit(-zero)) return 10;
    if (__builtin_bswap32((unsigned int)number) != 0x05000000U) return 4;
    if (__builtin_bswap64((unsigned long long)number) != 0x0500000000000000ULL) return 5;
    if (__builtin_expect(number, 0) != 5) return 6;
    int product = 0;
    if (__builtin_mul_overflow((long long)number, 5, &product) || product != 25) return 7;
    if (!__builtin_mul_overflow((long long)number, 2147483647, &product)) return 8;
    int *address = &product;
    __builtin_prefetch(address++, 0, 3);
    if (address != &product + 1) return 9;
    return 0;
}
"""
SEMANTICS = {"name": "builtin-operations", "kind": "run", "source": BUILTINS, "mandatory": True}


def plan(build, *, profile=None):
    from scripts.numpy_compile_census import require_build_options

    require_build_options(build, OPTIONS, source_options=profile.options if profile else None)
    source = build.parents[2]
    manifest = json.loads(MANIFEST.read_bytes())
    result = stock.plan(source, manifest)
    # npy_config.h includes some optional headers in both C and C++.
    # Others (such as xlocale.h in numpyos.c) are only needed by C.
    shared = source / CONSUMER
    expected = manifest["sha256"][CONSUMER]
    if shared.resolve() != shared or digest(shared) != expected:
        raise ValueError("changed NumPy private header consumer")
    result["source_sha256"][CONSUMER] = expected
    text = shared.read_text(encoding="utf-8")
    for probe in result["probes"]:
        if probe["kind"] == "header" and f'#include <{probe["name"]}>' in text:
            probe["consumer"] = _consumer(probe["name"])
    return result


def _consumer(name):
    # A successful object records even a negative __has_include response.
    # An unrelated C++ compilation failure cannot disable a capability.
    code = f"""#if __has_include(<{name}>)
#include <{name}>
#define PCC_AVAILABLE 1
#else
#define PCC_AVAILABLE 0
#endif
extern "C" {{ unsigned char pcc_available[] = {{ PCC_AVAILABLE, 1 }}; }}
"""
    return dict(name=name, kind="cpp-header", source=code)


def _source_path(path, probe):
    return path.with_suffix(".cpp" if probe["kind"] == "cpp-header" else ".c")


def _code(probe, values, variant):
    code = probe[variant]
    if probe["name"] == "strtold_l" and values.get("HAVE_XLOCALE_H"):
        # The prefix in the stock check is extended after probing xlocale.h.
        code = code.replace("#include <stdlib.h>\n", "#include <stdlib.h>\n#include <xlocale.h>")
    return code.encode()


def _command(driver, path, includes):
    return [*driver, "--backend=self", "--no-cache", *("--cpp-arg=-I" + str(p) for p in includes),
            str(path.with_suffix(".c")), "-o", str(path)]


def _link(driver, path, includes, archive):
    env = native_environment(dict(HOME=str(path.parent), TMPDIR=str(path.parent), PCC_NO_AUTO_PCC1="1",
                                  PYTHONDONTWRITEBYTECODE="1", PCC_TEST_NO_NATIVE_PROVISIONING="1",
                                  PCC_SOURCE_ROOT=str(meson.ROOT), PCC_REPO_ROOT=str(meson.ROOT),
                                  PCC_RUNTIME_ARCHIVE=str(archive)), path.parent)
    if len(driver) == 3:
        env["PYTHONPATH"] = str(meson.ROOT)
    command = _command(driver, path, includes)
    result = subprocess.run(command, env=env, cwd=meson.ROOT, capture_output=True, timeout=90)
    if result.returncode or result.stdout or result.stderr:
        raise ValueError(f"NumPy probe link failed: {path} ({result.returncode}) "
                         f"{result.stdout[-300:]!r} {result.stderr[-600:]!r}")
    return {"command": command, "image": digest(path)}


def _run(path):
    result = subprocess.run([str(path)], env=native_environment({}, path.parent), cwd=path.parent,
                            capture_output=True, timeout=15)
    if result.returncode or result.stderr:
        raise ValueError(f"NumPy probe failed: {path} ({result.returncode}) {result.stderr[-240:]!r}")
    return result.stdout.decode("ascii")


def _compile(path, code, probe, includes, compiler, archive, driver):
    from scripts.numpy_compile_census import compile_unit

    src = _source_path(path, probe)
    src.write_bytes(code)
    obj = path.with_suffix(".o")
    language = "C++" if src.suffix == ".cpp" else "C"
    unit = dict(source=str(src), output=obj.name, group="probe", language=language, includes=[], defines=[])
    result = compile_unit(unit, path.parent, includes, abi.TARGET, compiler)
    state = {"source": result["source_sha256"], "object": result["object_sha256"],
             "status": result["status"], "error": result["error"], "exit": result["returncode"]}
    if state["status"] == "object" and probe["kind"] in ("function", "run", "builtin"):
        state.update(_link(driver, path, includes, archive))
        if probe["kind"] == "run":
            state["stdout"] = _run(path)
    return state


def _negative(probe, error):
    """A failed build is not evidence that an optional capability is absent."""
    name = probe["name"]
    if probe["kind"] == "header-symbol":
        return error == f"Error: use of undeclared identifier '{name}'"
    if probe["kind"] == "function":
        return error in (
            f"Error: use of undeclared identifier '{name}'",
            f'Error: owned preprocessor: #error "__builtin_{name} not found"',
            f'Error: owned preprocessor: #error "No definition for __builtin_{name} found in the prefix"',
        )
    if probe["kind"] == "header":
        return error == f'Error: owned preprocessor: #error "Header \'{name}\' could not be found"'
    return name == "__declspec(thread)" and bool(re.fullmatch(r"Error: <input>:\d+: before 'ID' \('foo'\)", error))


def _attempt(path, code, probe, includes, driver, state):
    src = _source_path(path, probe)
    obj = path.with_suffix(".o")
    command = [*driver, "--target=" + abi.TARGET, "--backend=self", "--no-cache", "--emit-obj", str(obj),
               *("--cpp-arg=-I" + str(p) for p in includes), str(src)]
    log = abi._read(path.with_suffix(".o.log")).decode().splitlines()
    if (shlex.split(log[0]) != command or abi._read(src) != code or state["source"] != meson.sha(code)
            or type(state["exit"]) is not int):
        raise ValueError(f"changed NumPy probe inputs: {path}")
    keys = {"source", "object", "status", "error", "exit"}
    if state["status"] == "failed":
        error = state["error"]
        if (state["exit"] != 1 or not _negative(probe, error) or error not in log[1:]
                or state["object"] is not None or set(state) != keys
                or obj.exists() or path.exists() or any("Traceback" in line for line in log)):
            raise ValueError(f"invalid negative NumPy probe: {path} {error}")
        return False
    if (state["status"] != "object" or state["exit"] or state["error"]
            or meson.sha(payload := abi._read(obj)) != state["object"]):
        raise ValueError(f"invalid NumPy probe object: {path}")
    # A stock C99 macro recheck asks __has_builtin rather than taking
    # a function's address. SEMANTICS executes those operations separately.
    witness = stock.fallback_witness(probe) if path.name.endswith("-fallback") else probe
    macho.check_object(witness, payload)
    if probe["kind"] in ("function", "run", "builtin"):
        keys.update(("command", "image"))
        if (state["command"] != _command(driver, path, includes)
                or meson.sha(image := abi._read(path)) != state["image"]):
            raise ValueError(f"changed NumPy probe link: {path}")
        macho.check_link(witness, image)
    if probe["kind"] == "run":
        keys.add("stdout")
        expected = "IEEE_DOUBLE_LE" if probe["name"] == "longdouble" else ""
        if state["stdout"] != expected:
            raise ValueError(f"unexpected NumPy probe output: {path} {state['stdout']!r}")
    if set(state) != keys:
        raise ValueError(f"unexpected NumPy probe records: {path}")
    if probe["kind"] == "cpp-header":
        _, data = abi._table(payload, "_pcc_available", 2)
        if data not in (b"\x00\x01", b"\x01\x01"):
            raise ValueError(f"invalid NumPy C++ header probe: {path}")
        return bool(data[0])
    return True


def _probes(build, work, includes, driver, proof, *, rows=None, compiler=None, archive=None):
    """The generator and independent reader follow the same conditional checks."""
    source = build.parents[2]
    includes = [*includes, source / "numpy/_core"]
    generation = rows is None
    if generation:
        rows = {}
    checked = set()
    values = {}
    passed = {}

    def attempt(key, probe, variant):
        path = work / key
        checked.add(key)
        code = _code(probe, values, variant)
        if generation:
            rows[key] = _compile(path, code, probe, includes, compiler, archive, driver)
            with (work / "rows.jsonl").open("a") as stream:
                print(json.dumps([key, rows[key]], sort_keys=True), file=stream)
        if key not in rows:
            raise ValueError(f"missing NumPy probe: {probe['name']} {key}")
        return _attempt(path, code, probe, includes, driver, rows[key])

    for index, probe in enumerate([*proof["probes"], SEMANTICS]):
        kind, name = probe["kind"], probe["name"]
        if name in ("ftello", "fseeko") and passed.get(probe["define"]):
            continue
        for variant in ("source", "fallback"):
            if variant not in probe:
                break
            if attempt(f"{index:03d}-{variant}", probe, variant):
                ok = True
                break
            ok = False
        if not ok and (probe["mandatory"] or kind == "builtin"):
            raise ValueError(f"required NumPy configuration probe failed: {name}")
        if ok and "macro_symbol" in probe:
            attempt(f"{index:03d}-header", stock.macro_header(probe), "source")
        if ok and "consumer" in probe:
            ok = attempt(f"{index:03d}-consumer", probe["consumer"], "source")
        passed[name] = ok
        define = probe.get("define")
        if name == "longdouble":
            define = "HAVE_LDOUBLE_IEEE_DOUBLE_LE"
        # PCC currently accepts GCC attribute syntax without establishing
        # the optimization or nonnull behaviour queried here.
        if ok and define and kind != "attribute":
            values[define] = 1
    if set(rows) != checked or len(proof["probes"]) != 134:
        raise ValueError("NumPy private probe inventory differs")
    return values


def _parameters(build, proof, values, *, profile=None):
    from scripts.numpy_compile_census import core_framework_args, extension_modules

    # The selected graph must request LAPACK. The linked images must
    # independently demonstrate its symbols in check_lapack.
    if profile:
        targets = [arguments for path, (_, _, arguments) in profile.plan.links.items()
                   if path.startswith("numpy/linalg/")]
    else:
        targets = [tuple(core_framework_args(build, module)) for module, _ in extension_modules(build)
                   if module.startswith("numpy/linalg/")]
    if not targets or any(args != ("-framework", "Accelerate") for args in targets):
        raise ValueError("expected NumPy's Accelerate LAPACK targets")
    values = {**values, "HAVE_EXTERNAL_LAPACK": 1}
    fields = set(proof["private_template_fields"])
    if not values.keys() <= fields:
        raise ValueError(f"NumPy private fields absent from template: {values.keys() - fields}")

    def replacement(match):
        name = match[1]
        return f"#define {name} 1" if name in values else f"/* #undef {name} */"

    template = (build.parents[2] / PRIVATE_TEMPLATE).read_text()
    expected = re.sub(r"^#mesondefine (\w+)$", replacement, template, flags=re.MULTILINE)
    return json.dumps(values, sort_keys=True).encode(), expected.encode()


def check_lapack(folder, links):
    """Confirm the header's external LAPACK claim in each affected extension."""
    from scripts.numpy_build_info import _accelerate_imports

    targets = [(name, link) for name, link in links.items() if name.startswith("numpy/linalg/")]
    if not targets or any(not any(re.fullmatch(r"_[cdsz]ge(lsd|sdd)\$NEWLAPACK", s)
                                  for s in _accelerate_imports(folder, name, link)) for name, link in targets):
        raise ValueError("NumPy private configuration requires linked LAPACK imports")


def _read_rows(work):
    rows = {}
    for line in abi._read(work / "rows.jsonl").splitlines():
        name, state = json.loads(line)
        if name in rows:
            raise ValueError(f"duplicate private probe: {name}")
        rows[name] = state
    return rows


def check_output(folder, header):
    if abi._read(folder / "generated" / OUTPUT) != header:
        raise ValueError("NumPy private configuration output changed")


def evidence(build, folder, includes, driver, cpu, *, profile=None):
    """Reconstruct the decisions from pinned inputs and independent file reads."""
    work = folder / "private-config"
    proof = plan(build, profile=profile)
    rows = _read_rows(work)
    values = _probes(build, work, includes, driver, proof, rows=rows)
    data, header = _parameters(build, proof, values, profile=profile)
    check_output(folder, header)
    if (abi._read(work / "values.json") != data
            or digest(folder / "cpu-renderer/render") != cpu["renderer_sha256"]):
        raise ValueError("private NumPy probe inputs or output changed")
    products = {name: (state["source"], state["object"], state["status"], state.get("stdout"))
                for name, state in rows.items()}
    return dict(probes=len(proof["probes"]), attempts=len(rows), inputs=proof["source_sha256"],
                compiler_sha256=cpu["compiler_sha256"], runtime_sha256=cpu["runtime_sha256"],
                renderer_sha256=cpu["renderer_sha256"], rows_sha256=digest(work / "rows.jsonl"),
                products_sha256=meson.sha(json.dumps(products, sort_keys=True).encode()),
                values_sha256=meson.sha(data), header_sha256=meson.sha(header))


def generate(build, folder, includes, compiler, archive, cpu, *, profile=None):
    work = folder / "private-config"
    work.mkdir()
    output = folder / "generated" / OUTPUT
    if output.exists() or output.is_symlink():
        raise ValueError("pre-existing NumPy private configuration")
    renderer = folder / "cpu-renderer/render"
    if (cpu["compiler_sha256"] != (digest(compiler) if compiler else None)
            or cpu["runtime_sha256"] != digest(archive) or digest(renderer) != cpu["renderer_sha256"]):
        raise ValueError("NumPy private configuration driver changed")
    proof = plan(build, profile=profile)
    driver = [str(compiler)] if compiler else [sys.executable, "-m", "pcc"]
    values = _probes(build, work, includes, driver, proof, compiler=compiler, archive=archive)
    params, _ = _parameters(build, proof, values, profile=profile)
    path = work / "values.json"
    path.write_bytes(params)
    output.parent.mkdir(parents=True, exist_ok=True)
    source = build.parents[2]
    env = native_environment(dict(HOME=str(work), TMPDIR=str(work)), work)
    meson._run([str(renderer), str(source / meson.MESON_ROOT), str(source / PRIVATE_TEMPLATE),
                str(output), str(path)], work, env, "render", 60)
    return evidence(build, folder, includes, driver, cpu, profile=profile)
