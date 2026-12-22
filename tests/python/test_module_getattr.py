"""A module's own ``__getattr__`` answers names its namespace lacks (PEP 562).

https://docs.python.org/3/reference/datamodel.html#module.__getattr__
Packages use it to import a submodule on the first read of ``package.name``.
"""
import os
import subprocess
import sys

import pytest

from pcc.frontends.python import pipeline_dependency_closure as closure
from pcc.frontends.python import pipeline_import_scan as scan

SOURCES = {
    "pkg/__init__.py": """ready = 1
if ready:
    def __getattr__(name):
        if name == "late":
            import pkg.late as late
            return late
        elif name == "number":
            return 42
        elif name == "broken":
            raise ValueError("broken " + name)
        raise AttributeError("no " + name)


    def __dir__():
        return ["late", "number", "ready"]
else:
    pass
""",
    "pkg/late.py": 'print("late runs")\nvalue = 7\n',
    "pkg/unused.py": "raise RuntimeError('nothing reads pkg.unused')\n",
    "pkg/user.py": """import pkg as p


def use():
    return p.late.value, p.number, p.ready
""",
    "plain.py": """def __getattr__(name):
    if name.startswith("__"):
        raise AttributeError(name)
    return name * 2


def own():
    return known


known = 5
""",
    "main.py": """import pkg
import plain
import pkg.user as user
print(pkg.ready, pkg.number)
print(user.use())
print(pkg.late.value, pkg.late is pkg.late, getattr(pkg, "number"), hasattr(pkg, "missing"), getattr(pkg, "missing", 3))
print(plain.ab, plain.known, plain.own())
from plain import cd
print(cd)
for round in range(3):
    try:
        pkg.missing
    except AttributeError as error:
        print("AttributeError", error)
    plain.later = round
    print(plain.later)
    del plain.later
    print(plain.later)
try:
    pkg.broken
except ValueError as error:
    print("ValueError", error)
try:
    from pkg import absent
except ImportError as error:
    print("ImportError", error.name)
try:
    try:
        raise KeyError("outer")
    finally:
        print(plain.xy)
except KeyError as error:
    print("KeyError", error)
print(sorted(dir(pkg)))
""",
}


def _write(tmp_path):
    for name, text in SOURCES.items():
        path = tmp_path / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
    return tmp_path / "main.py"


def test_attribute_reads_through_an_import_name_the_submodule():
    source = scan._source_import_discovery_text(
        "import numpy as np, os.path\n"
        "import a.b\n"
        "if x:\n"
        "    import a.lazy\n"
        "    from a.other import name\n"
        "    import numpy.fft as f\n"
        "    f.fft(x)\n"
        "y = a.b.c\n"
        "x = np.ma.array(1); y = snp.foo  # np.comment\n"
        "z = 'np.text'\n"
        "def f():\n"
        "    return np.linalg.norm(x) + self.np.other\n"
    )
    assert scan._source_module_attribute_names(source) == [
        ("numpy", "ma.array"), ("numpy", "linalg.norm"), ("a", "b.c"), ("numpy.fft", "fft")]


@pytest.mark.parametrize("source, expected", [
    ("def __getattr__(name):\n    pass\n", True),
    ("if a:\n    def __getattr__(attr: str) -> object:\n        pass\n", True),
    ("def __getattr__(\n    name,\n):\n    pass\n", True),
    ("class A:\n    def __getattr__(self, name):\n        pass\n", False),
    ("class A:\n    def __getattr__(self, name): pass\ndef __getattr__(name): pass\n", True),
    ("getattr(a, b)\n", False),
])
def test_module_getattr_takes_only_the_name(source, expected):
    assert scan._source_defines_module_getattr(source) is expected


def test_closure_holds_the_submodule_that_an_attribute_reads(tmp_path):
    main = _write(tmp_path)
    _, names = closure._collect_multi_source_relative_closure([str(main)], ["main"], entry_module="main")
    assert set(names) == {"main", "pkg", "pkg.user", "pkg.late", "plain"}
    # Without the hook the attribute cannot import anything.
    (tmp_path / "pkg/__init__.py").write_text("ready = number = 1\n")
    _, names = closure._collect_multi_source_relative_closure([str(main)], ["main"], entry_module="main")
    assert set(names) == {"main", "pkg", "pkg.user", "plain"}


@pytest.mark.integration
def test_native_module_getattr(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = _write(tmp_path)
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    assert expected.stdout.count("late runs") == 1
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")
