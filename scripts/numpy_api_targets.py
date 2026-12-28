"""Compile and run the original NumPy 2.4.4 C API targets for a scalar build."""
from __future__ import annotations

from pathlib import Path
import shutil

from scripts import numpy_meson_renderer as renderer
from scripts import numpy_source_api as api
from scripts import numpy_source_templates as templates
from scripts.numpy_source_frontier import digest, inventory_digest

CORE = "numpy/_core/"
DOC = api.PREFIX + "generate_umath_doc.py"
UFUNC = api.PREFIX + "generate_ufunc_api.py"
# The umath source is included by umathmodule.c. Meson orders its creation
# before the multiarray tables via the --ignore dependency.
TARGETS = {
    api.UMATH: api.OUTPUTS[:1],
    DOC: ("_umath_doc_generated.h",),
    api.MULTIARRAY: api.OUTPUTS[1:],
    UFUNC: ("__ufunc_api.c", "__ufunc_api.h"),
}
PRODUCTS = tuple(name for names in TARGETS.values() for name in names)
CONSUMERS = (CORE + "src/multiarray/multiarraymodule.c", CORE + "src/umath/umathmodule.c")
# Pinned original generator package, 54 scanned files, template closure,
# Meson rules and public include sites. RESULT_SHA256 covers six files
# produced independently by the original scripts under CPython.
SOURCE_SHA256 = "337c94b7816a4a0305c1620787cf424660ad687eef902b0bb2c0b51f52c84844"
RESULT_SHA256 = "ec33c63d6617b86dd6558f557b2ae69e0ac021e351ada3a47237166c70e49e1f"


def source_files(root):
    files = templates.source_files(root)
    paths = [p for p in (root / api.PREFIX).iterdir() if p.name != "__pycache__"]
    paths.extend(root / CORE / "include/numpy" / name for name in ("ndarrayobject.h", "ufuncobject.h"))
    for path in paths:
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"missing or indirect NumPy API generator input: {path}")
        files[path.relative_to(root).as_posix()] = digest(path)
    files.update(api._scanned_source_identity(root, (root / api.GENAPI).read_bytes()))
    if inventory_digest(files) != SOURCE_SHA256:
        raise ValueError("NumPy API source inventory differs from the pinned release")
    return files


def check_rules(build):
    """Check declared outputs, prerequisites and includes without executing Ninja."""
    edges = {}
    consumers = set()
    headers = {CORE + name for name in PRODUCTS if name.endswith(".h")}
    for line in (build / "build.ninja").read_text().splitlines():
        if not line.startswith("build "):
            continue
        outputs, _, raw = line[6:].partition(": ")
        rule, _, rest = raw.partition(" ")
        inputs, _, deps = rest.partition(" | ")
        if rule == "c_COMPILER":
            source, _, order = rest.partition(" || ")
            name = source.removeprefix("../../../")
            if name in CONSUMERS and headers.issubset(order.split()):
                consumers.add(name)
        if not any(Path(dest).name in PRODUCTS for dest in outputs.split()):
            continue
        script = inputs.split()[0].removeprefix("../../../") if inputs else ""
        required = [script, api.PREFIX + "ufunc_docstrings.py"] if script == DOC else [script]
        if (rule != "CUSTOM_COMMAND" or script not in TARGETS or script in edges
                or inputs.split() != ["../../../" + name for name in required]
                or outputs.split() != [CORE + name for name in TARGETS[script]]
                or (script == api.MULTIARRAY and CORE + api.OUTPUTS[0] not in deps.split())):
            raise ValueError(f"unexpected NumPy API rule: {line}")
        edges[script] = outputs
    if set(edges) != set(TARGETS) or consumers != set(CONSUMERS):
        raise ValueError("incomplete NumPy API targets or consumers")


def check_consumers(source, generated, units):
    """Resolve quoted includes from the actual core sources in compiler order."""
    by_path = {source / name for name in CONSUMERS}
    found = set()
    for row in units:
        consumer = Path(row["source"])
        if consumer not in by_path:
            continue
        found.add(consumer)
        for name in PRODUCTS:
            if name.endswith(".c") and (name == api.OUTPUTS[0]) != (consumer.name == "umathmodule.c"):
                continue
            if name == "_umath_doc_generated.h":
                parent = generated / CORE  # included by __umath_generated.c
            elif name.endswith(".h"):
                parent = source / CORE / "include/numpy"
            else:
                parent = consumer.parent
            paths = [parent, *map(Path, row["includes"])]
            first = next((p / name for p in paths if (p / name).is_file()), None)
            if first != generated / CORE / name:
                raise ValueError(f"unresolved or shadowed NumPy API product: {name}")
    if found != by_path:
        raise ValueError("missing NumPy API consumer")


def arguments(script, out):
    names = TARGETS[script]
    args = ["-o", str(out / names[0] if len(names) == 1 else out)]
    if script == api.MULTIARRAY:
        args.extend(["--ignore", str(out / api.OUTPUTS[0])])
    return args


def _products(directory, names):
    found = {p.name for p in directory.iterdir()}
    if found != set(names):
        raise ValueError("unexpected NumPy API product inventory")
    hashes = {}
    for name in names:
        path = directory / name
        if path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError(f"missing or reused NumPy API product: {name}")
        hashes[name] = digest(path)
    return hashes


def render(build, generated, *, compiler, archive, source_plan=None):
    """Build all four tools and publish the six files only after a complete check."""
    source = build.parents[2]
    targets = TARGETS if source_plan is None else source_plan.api_targets
    if source_plan is None:
        check_rules(build)
    elif list(targets.items()) != list(TARGETS.items()):
        raise ValueError("NumPy API source target mismatch")
    inputs = source_files(source)
    if any(path.name in PRODUCTS for path in generated.rglob("*")):
        raise ValueError("pre-existing NumPy API output")
    work = generated.parent / "api-renderers"
    staged = work / "source"
    out = work / "products"
    work.mkdir()
    out.mkdir()
    for name in inputs:
        target = staged / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)
    if source_files(staged) != inputs:
        raise ValueError("NumPy API source copy differs")
    tools = {}
    products = {}
    for script, names in targets.items():
        folder = work / Path(script).stem
        folder.mkdir()
        with renderer.built_renderer(staged / script, compiler=compiler, archive=archive, work=folder) as built:
            binary, env, tools[script] = built
            renderer._run([str(binary), *arguments(script, out)], folder, env, "run", 300)
        current = _products(out, [*products, *names])
        if any(current[name] != expected for name, expected in products.items()):
            raise ValueError("a NumPy API dependency changed during generation")
        products = current
    if source_plan is None:
        check_rules(build)
    if source_files(source) != inputs or source_files(staged) != inputs:
        raise ValueError("NumPy API generator inputs changed during rendering")
    if inventory_digest(products) != RESULT_SHA256:
        raise ValueError("NumPy API output differs from the pinned rendering")
    dest = generated / CORE
    dest.mkdir(parents=True, exist_ok=True)
    for name, expected in products.items():
        with (dest / name).open("xb") as stream:
            stream.write((out / name).read_bytes())
        if digest(dest / name) != expected:
            raise ValueError(f"NumPy API product changed: {name}")
    return dict(sources=SOURCE_SHA256, renderers=tools, products=products)
