"""Generate the per-source dispatch headers for NumPy's configured Darwin arm64 link."""
from __future__ import annotations

import json
from pathlib import Path
import re

from scripts import numpy_meson_renderer as meson
from scripts.numpy_source_frontier import digest, inventory_digest

CORE = "numpy/_core"
RULES = ("numpy/_core/meson.build", "meson_cpu/meson.build", "meson_cpu/arm/meson.build")
RULES_SHA256 = "088e05d376ef0d72f56745e2545c8d2fd2ebd6800c39842573a16bf5f09fd4ca"
# Object, source and symbol suffix for each selected variant. The independent
# stock features module run binds the 24 headers, including disabled targets.
UNITS_SHA256 = "4cc386ea56f1ba7cbf2f8fc087417019278e1cd0beb93a3f88876c8c4cf4406e"
RESULT_SHA256 = "f128d1c072d189a710647b09f2befa8974312303867f79da166a3cbabc26a4a6"
# meson_cpu/arm/meson.build replaces NEON* detection with ASIMD. ASIMDHP
# implies ASIMD. Preserve the selected symbol names even in a scalar build.
DETECT = {"ASIMD": ["ASIMD"], "ASIMDHP": ["ASIMD", "ASIMDHP"]}

DRIVER = """
import json
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, sys.argv[1])
from mesonbuild.modules.features import module
assert Path(module.__file__).resolve() == Path(sys.argv[1]) / "mesonbuild/modules/features/module.py"
state = SimpleNamespace(environment=SimpleNamespace(build_dir=sys.argv[2]), subdir="numpy/_core")
features = module.Module()
jobs = json.loads(Path(sys.argv[3]).read_text())
for name, job in jobs.items():
    path = features.gen_config(state, name, job["targets"], "NPY_", job["baseline"])
    assert Path(path) == Path(sys.argv[2]) / "numpy/_core" / name
"""


def plan(source, generated, units):
    """Bind each target to a real object. Never read a configured dispatch header."""
    rules = {}
    for name in RULES:
        path = source / name
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"missing or indirect NumPy dispatch input: {name}")
        rules[name] = digest(path)
    if inventory_digest(rules) != RULES_SHA256:
        raise ValueError("changed NumPy dispatch rules")
    names = re.findall(r"'(\w+\.dispatch\.h)'", (source / RULES[0]).read_text())
    jobs = {name: dict(baseline=False, targets=[]) for name in names}
    variants = []
    for unit in units:
        path = Path(unit["source"])
        flags = [f for f in unit["defines"] if f.startswith("-DNPY_MTARGETS")]
        if not flags and ".dispatch." not in path.name:
            continue
        name = path.with_suffix(".h").name
        if name not in jobs or len(flags) != 1:
            raise ValueError(f"unexpected dispatch source or flags: {path}")
        if path.is_relative_to(generated):
            origin = "generated/" + path.relative_to(generated).as_posix()
        else:
            origin = "source/" + path.relative_to(source).as_posix()
        variants.append((unit["output"], origin, flags[0]))
        if flags[0] == "-DNPY_MTARGETS_BASELINE":
            jobs[name]["baseline"] = True
        else:
            target = flags[0].removeprefix("-DNPY_MTARGETS_CURRENT=")
            if target not in DETECT:
                raise ValueError(f"unsupported NumPy dispatch variant: {target}")
            jobs[name]["targets"].append(dict(target_name=target, detect=DETECT[target]))
    if inventory_digest(sorted(variants)) != UNITS_SHA256:
        raise ValueError("changed NumPy dispatch object inventory")
    return jobs


def products(generated, jobs):
    expected = {generated / CORE / name for name in jobs}
    if set(generated.rglob("*.dispatch.h")) != expected:
        raise ValueError("wrong NumPy dispatch header inventory")
    hashes = {}
    for path in sorted(expected):
        if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError(f"missing, indirect or shared dispatch header: {path}")
        hashes[path.name] = digest(path)
    if inventory_digest(hashes) != RESULT_SHA256:
        raise ValueError("NumPy dispatch headers differ from stock rendering")
    return hashes


def check_consumers(source, generated, units, names):
    """Reject an earlier quoted-include match, including a target-private copy."""
    core = generated / CORE
    dirs = set()
    for unit in units:
        if not unit["output"].startswith(CORE + "/"):
            continue
        includes = list(map(Path, unit["includes"]))
        if core not in includes:
            raise ValueError(f"missing NumPy dispatch include directory: {unit['output']}")
        dirs.update(includes[:includes.index(core)])
        dirs.add(Path(unit["source"]).parent)
    dirs.discard(core)
    # Nested includes such as _simd.h search their own directory first.
    if (any(path.name in names for path in (source / CORE / "src").rglob("*.dispatch.h"))
            or any(path.name in names for folder in dirs for path in folder.glob("*.dispatch.h"))):
        raise ValueError("shadowed NumPy dispatch header")


def render(source, generated, units, *, compiler, archive):
    jobs = plan(source, generated, units)
    if (generated / CORE).resolve() != generated / CORE:
        raise ValueError("indirect NumPy dispatch output")
    if any(generated.rglob("*.dispatch.h")):
        raise ValueError("pre-existing NumPy dispatch header")
    if meson._mesonbuild_digest(source) != meson.MESONBUILD_SHA256:
        raise ValueError("changed Meson features package")
    work = generated.parent / "dispatch-renderer"
    work.mkdir()
    driver, params = work / "dispatch.py", work / "jobs.json"
    driver.write_bytes(DRIVER.encode())
    values = json.dumps(jobs, sort_keys=True).encode()
    params.write_bytes(values)
    package = source / meson.MESON_ROOT
    with meson.built_renderer(driver, compiler=compiler, archive=archive, package=package) as built:
        binary, env, facts = built
        meson._run([str(binary), str(package), str(generated), str(params)], work, env, "dispatch", 60)
    if (plan(source, generated, units) != jobs or params.read_bytes() != values
            or meson._mesonbuild_digest(source) != meson.MESONBUILD_SHA256):
        raise ValueError("NumPy dispatch inputs changed during rendering")
    hashes = products(generated, jobs)
    check_consumers(source, generated, units, hashes)
    return dict(renderer=facts, rules=RULES_SHA256, variants=UNITS_SHA256,
                jobs_sha256=meson.sha(values), products=hashes)
