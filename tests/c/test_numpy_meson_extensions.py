"""NumPy's installed extension names come from the upstream Meson files."""
import json
from pathlib import Path
import shutil

import pytest

from scripts import numpy_api_targets as api, numpy_compile_census as census, numpy_head_gate as head
from scripts import numpy_meson_extensions as modules, numpy_meson_objects as plans
from scripts.numpy_source_frontier import inventory_digest

STOCK = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"
SUFFIX = ".cpython-314-darwin.so"
SUPPORT = "numpy/_core/libnpymath.a.p/support.o"
SOURCES = {
    "_core": ["_multiarray_tests", "_umath_tests", "_rational_tests", "_struct_ufunc_tests",
              "_operand_flag_tests", "_multiarray_umath", "_simd"],
    "fft": ["_pocketfft_umath"],
    "linalg": ["lapack_lite", "_umath_linalg"],
    "random": ["_bounded_integers", "_common", "_mt19937", "_philox", "_pcg64", "_sfc64",
               "bit_generator", "_generator", "mtrand"],
}
LIBRARIES = {
    "numpy/_core/_multiarray_umath": ("blas_dep",),
    "numpy/linalg/lapack_lite": ("blas_dep", "lapack_dep"),
    "numpy/linalg/_umath_linalg": ("blas_dep", "lapack_dep"),
}
PATHS = [f"numpy/{directory}/{name}" for directory, names in SOURCES.items() for name in names]


@pytest.fixture
def source(tmp_path):
    root = tmp_path.resolve() / "numpy-2.4.4"
    for name in modules.RULES:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(STOCK / name, root / name)
    return root


def test_all_installed_extensions_and_foreach_rows_come_from_source(source):
    assert not (source / "build").exists()
    plan = modules.source_plan(source)
    assert list(plan) == PATHS
    assert {name: deps for name, deps in plan.items() if deps} == LIBRARIES


def test_stock_darwin_object_plan_without_a_configured_tree(source):
    assert not (source / "build").exists()
    plan = plans.source_plan(source, SUFFIX)
    assert list(plan.links) == [name + SUFFIX for name in PATHS]
    assert len(plan.inputs) == 177
    assert sum(len(objects) for _, objects, _ in plan.links.values()) == 236
    # Independent reference: all ordered Ninja closures and the matching
    # compile_commands paths, relative to their source or generated root.
    evidence = plans.evidence(plan)
    assert evidence["links_sha256"] == "ea72f4ec7c70458e7a02299874725ebaa495c4d3ce8e1da1dac65fa06ed34e27"
    assert evidence["inputs_sha256"] == "5b10a9ffe475c8a19380f532c4ef3e60e365df78a130a83ffcf2f9e2de1613c8"
    assert len(plan.templates) == 77 and len(set(plan.templates.values())) == 38
    assert inventory_digest(plan.templates) == "416fd980a0c2ee1ac8246329374721ec6ae2e3f0f42c5dcf35aa294d4ba9fdbe"
    assert list(plan.api_targets.items()) == list(api.TARGETS.items())
    assert len(plan.cython) == 9
    assert {tuple(flags) for flags, _ in plan.cython.values()} == {
        ("-M", "--fast-fail", "-3", "-Xfreethreading_compatible=True"),
    }
    assert {path.name for _, path in plan.cython.values() if not path.is_absolute()} == {
        "_bounded_integers.pyx", "_generator.pyx", "mtrand.pyx",
    }


@pytest.mark.parametrize("change", ["changed", "indirect"])
def test_extension_rules_must_be_the_original_files(source, change):
    path = source / "numpy/random/meson.build"
    if change == "changed":
        path.write_text(path.read_text().replace("mtrand", "replacement"))
    else:
        path.rename(path.with_suffix(".original"))
        path.symlink_to(path.with_suffix(".original"))
    with pytest.raises(ValueError, match="NumPy extension rule"):
        modules.source_plan(source)


@pytest.fixture
def graph(source):
    # The names in the configured graph arrive in a different order. Each
    # module has a direct object and one object from a shared archive.
    build = source / "build/pcc-package/meson-build"
    build.mkdir(parents=True)
    shutil.copyfile(STOCK / "PKG-INFO", source / "PKG-INFO")
    (build / "input.c").write_text("int input;\n")
    edges = [f"build lib.a: archive {SUPPORT}"]
    commands = [dict(file="input.c", output=SUPPORT, command="cc -c input.c")]
    for name in reversed(PATHS):
        target = name + SUFFIX
        obj = target + ".p/input.c.o"
        edges.append(f"build {target}: c_LINKER {obj} | lib.a")
        flags = ("-DHAVE_CBLAS -DACCELERATE_NEW_LAPACK '-DBLAS_SYMBOL_SUFFIX=$NEWLAPACK'"
                 if name in LIBRARIES else "")
        commands.append(dict(file="input.c", output=obj, command=f"cc {flags} -c input.c"))
    (build / "compile_commands.json").write_text(json.dumps(commands))
    (build / "build.ninja").write_text("\n".join(edges) + "\n")
    return build


def test_ninja_reference_does_not_need_introspection_targets(graph):
    assert not (graph / "meson-info").exists()
    links = modules.ninja_plan(graph)
    assert list(links) == [name + SUFFIX for name in PATHS]
    for target, (name, objects, args) in links.items():
        module = target.removesuffix(SUFFIX)
        assert name == Path(module).name
        assert objects == (target + ".p/input.c.o", SUPPORT)
        assert args == (("-framework", "Accelerate") if module in LIBRARIES else ())
    modules.check_consumers(links, census.read_units(graph, graph))
    fresh = graph.parents[2] / "generated"
    fresh.mkdir()
    (fresh / "input.c").write_text("int fresh;\n")
    plan = head.build_plan(graph.parents[2], source_links=links, generated_root=fresh)
    assert {action.source for action in plan.compile_surface} == {fresh / "input.c"}
    assert plan.module_target == "numpy/_core/_multiarray_umath" + SUFFIX
    assert plan.link_closure_outputs == links[plan.module_target][1]


@pytest.mark.parametrize("fault", ["missing", "extra", "duplicate", "redirected", "different-abi"])
def test_source_rules_set_the_extension_inventory(graph, fault):
    ninja = graph / "build.ninja"
    lines = ninja.read_text().splitlines()
    if fault == "missing":
        lines.pop()
    elif fault == "extra":
        lines.append(f"build numpy/_core/unknown{SUFFIX}: c_LINKER extra.o")
    elif fault == "duplicate":
        lines.append(lines[-1])
    elif fault == "redirected":
        lines[-1] = lines[-1].replace("_core", "random")
    elif fault == "different-abi":
        lines[-1] = lines[-1].replace("314", "315")
    ninja.write_text("\n".join(lines))
    with pytest.raises((head.GateError, ValueError), match="duplicate Ninja|extension (suffix|targets)"):
        modules.ninja_plan(graph)


@pytest.mark.parametrize("fault", ["missing", "duplicate", "misplaced", "missing-provider", "extra-provider"])
def test_every_direct_object_belongs_to_its_link_and_uses_its_provider(graph, fault):
    links = modules.ninja_plan(graph)
    units = census.read_units(graph, graph)
    if fault == "missing":
        units.pop()
    elif fault == "duplicate":
        units.append(units[-1])
    elif fault == "misplaced":
        target = PATHS[0] + SUFFIX
        name, _, args = links[target]
        links[target] = name, (units[1]["output"],), args
    elif fault == "missing-provider":
        next(u for u in units if u["defines"])["defines"].clear()
    elif fault == "extra-provider":
        units[-1]["defines"].append("-DHAVE_CBLAS")
    with pytest.raises(ValueError, match="extension object|BLAS compiler definitions"):
        modules.check_consumers(links, units)
