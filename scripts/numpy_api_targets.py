"""Compile and run the original NumPy C API targets for a scalar build."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil

from pcc.driver.python_program import script_command
from scripts import numpy_meson_objects as objects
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

# The 2.5.5 API targets use package-relative imports. These digests cover
# their own sdist inputs and an independent rendering by the four stock
# Python modules. They do not admit the rest of the release for compilation.
MODULE_SOURCE_SHA256 = "3b04d598087ef7603d7f90a4deda5fa39dde2f82567b93c52911ffe9ba476f96"
MODULE_RESULT_SHA256 = "6c7a13cc1f082e7d510bac815885cd30bc6b4e59511fea86aad19d53ca7f1744"


@dataclass(frozen=True)
class GeneratorPlan:
    api_generators: dict[str, objects.ApiGenerator]
    inputs: dict[str, str]
    result_sha256: str

    def verify_products(self, directory):
        products = _products(directory, PRODUCTS)
        if inventory_digest(products) != self.result_sha256:
            raise ValueError("NumPy API output differs from the pinned rendering")
        return products


def generator_plan(root):
    """Verify just the API input closure, including the original module rules."""
    core = root / templates.CORE_BUILD
    if core.resolve() != core or not core.is_file():
        raise ValueError("missing or indirect NumPy core Meson file")
    plan = objects.ObjectPlan({}, {})
    objects._custom_targets(plan, {templates.CORE_BUILD: core.read_text()})
    paths = [p for p in (root / api.PREFIX).iterdir() if p.name != "__pycache__"]
    paths.extend(root / CORE / "include/numpy" / name for name in ("ndarrayobject.h", "ufuncobject.h"))
    if all(job.module for job in plan.api_generators.values()):
        # genapi loads conv_template by filename and expands scanned .src inputs.
        files = {}
        paths.extend((root / "PKG-INFO", core, root / "numpy/_build_utils/conv_template.py"))
        paths.extend((root / CORE / "src").rglob("*.src"))
        source_hash, result_hash = MODULE_SOURCE_SHA256, MODULE_RESULT_SHA256
    else:
        files = templates.source_files(root)
        source_hash, result_hash = SOURCE_SHA256, RESULT_SHA256
    for path in paths:
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"missing or indirect NumPy API generator input: {path}")
        files[path.relative_to(root).as_posix()] = digest(path)
    if any(name not in files for job in plan.api_generators.values() for name in job.inputs):
        raise ValueError("missing NumPy API generator dependency")
    files.update(api._scanned_source_identity(root, (root / api.GENAPI).read_bytes()))
    if inventory_digest(files) != source_hash:
        raise ValueError("NumPy API source inventory differs from the pinned release")
    return GeneratorPlan(plan.api_generators, files, result_hash)


def source_files(root):
    return generator_plan(root).inputs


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


def arguments(job, out):
    names = job.outputs
    args = ["-o", str(out / names[0] if len(names) == 1 else out)]
    if job.prerequisite:
        args.extend(["--ignore", str(out / job.prerequisite)])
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
    plan = generator_plan(source)
    if source_plan is None:
        check_rules(build)
    elif list(source_plan.api_generators.items()) != list(plan.api_generators.items()):
        raise ValueError("NumPy API source target mismatch")
    if any(path.name in PRODUCTS for path in generated.rglob("*")):
        raise ValueError("pre-existing NumPy API output")
    work = generated.parent / "api-renderers"
    staged = work / "source"
    out = work / "products"
    work.mkdir()
    out.mkdir()
    for name in plan.inputs:
        target = staged / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)
    if generator_plan(staged) != plan:
        raise ValueError("NumPy API source copy differs")
    tools = {}
    products = {}
    for script, job in plan.api_generators.items():
        folder = work / Path(script).stem
        folder.mkdir()
        driver = staged / script
        options = {"package": staged / CORE} if job.module else {}
        with renderer.built_renderer(driver, compiler=compiler, archive=archive, work=folder, **options) as built:
            binary, env, tools[script] = built
            args = arguments(job, out)
            command = (script_command(str(binary), "module=" + job.module, str(driver), args)
                       if job.module else [str(binary), *args])
            renderer._run(command, folder, env, "run", 300)
        current = _products(out, [*products, *job.outputs])
        if any(current[name] != expected for name, expected in products.items()):
            raise ValueError("a NumPy API dependency changed during generation")
        products = current
    if source_plan is None:
        check_rules(build)
    if generator_plan(source) != plan or generator_plan(staged) != plan:
        raise ValueError("NumPy API generator inputs changed during rendering")
    if products != plan.verify_products(out):
        raise ValueError("NumPy API product changed after rendering")
    dest = generated / CORE
    dest.mkdir(parents=True, exist_ok=True)
    for name, expected in products.items():
        with (dest / name).open("xb") as stream:
            stream.write((out / name).read_bytes())
        if digest(dest / name) != expected:
            raise ValueError(f"NumPy API product changed: {name}")
    return dict(sources=inventory_digest(plan.inputs), renderers=tools, products=products)
