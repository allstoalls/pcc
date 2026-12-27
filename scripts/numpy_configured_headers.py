"""Keep a complete NumPy source replay separate from the configured build."""
from pathlib import Path

from scripts.numpy_meson_renderer import CPU_HEADER
from scripts.numpy_private_abi import OUTPUT as PRIVATE_HEADER
from scripts.numpy_public_abi import OUTPUT as PUBLIC_HEADER

# Each header and the directory containing the original quoted include.
CORE = "numpy/_core/"
CPU = "meson_cpu/" + CPU_HEADER
CONSUMERS = {
    PRIVATE_HEADER: CORE + "src/common",     # npy_config.h
    PUBLIC_HEADER: CORE + "include/numpy",   # numpyconfig.h
    CPU: CORE + "src/common",                # npy_cpu_dispatch.h
}


def check_consumers(source, generated, units, python_includes):
    """Reconstruct the search order of the three nested quoted includes."""
    if not units:
        raise ValueError("no NumPy platform header consumers")
    for name, directory in CONSUMERS.items():
        expected = generated / name
        earlier = {source / directory, *python_includes}
        for unit in units:
            includes = list(map(Path, unit["includes"]))
            if expected.parent not in includes:
                raise ValueError(f"missing NumPy platform include directory for {unit['output']}")
            earlier.update(includes[:includes.index(expected.parent)])
        if any((path / expected.name).is_file() for path in earlier):
            raise ValueError(f"shadowed NumPy platform header: {name}")


def check_products(generated, report):
    """Reject any file not accounted for by a source generator."""
    expected = {*CONSUMERS, *report["source_templates"]["destinations"]}
    for group in ("api_targets", "dispatch"):
        expected.update(CORE + name for name in report[group]["products"])
    expected.update(name for name in report["cython"]["inputs"]["copies"] if name.endswith("/__init__.py"))
    if "build_info" in report:
        expected.add("numpy/__config__.py")
    actual = set()
    for path in generated.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"indirect NumPy product: {path}")
        if not path.is_dir():
            if not path.is_file():
                raise ValueError(f"invalid NumPy product: {path}")
            if path.stat().st_nlink != 1:
                raise ValueError(f"reused output: {path}")
            actual.add(path.relative_to(generated).as_posix())
    if actual != expected:
        raise ValueError(f"NumPy generated inventory differs: {sorted(actual ^ expected)}")
