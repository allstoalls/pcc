"""The six py_class runtime modules, read as one source.

A test that models or inspects class functions finds them by name; which of
the modules holds a function does not matter to it.
"""
import re
import tempfile
from functools import lru_cache
from pathlib import Path

RUNTIME_PY = Path(__file__).resolve().parents[2] / "pcc/runtime/py"
PY_CLASS_MODULES = (
    "py_class", "py_class_members", "py_class_create", "py_class_special", "py_class_builtin_types",
    "py_class_bases",
)
_EXTERN = re.compile(r"^(\w+) = extern\(")
_CONSTANT = re.compile(r"^(\w+) = ")
_HELPER = re.compile(r'^@c_abi_export\("(pcc_class_\w+)"\)\ndef _', re.M)


@lru_cache(maxsize=None)
def py_class_source():
    """The modules' text in order, without what only joins them: the extern
    declarations that one has of another's functions, the symbols of their
    private helpers and the second copies of constants."""
    text = "\n".join((RUNTIME_PY / (name + ".py")).read_text(encoding="utf-8") for name in PY_CLASS_MODULES)
    text = _HELPER.sub(lambda m: "def _" if '= extern("' + m.group(1) + '"' in text else m.group(0), text)
    defined = set(re.findall(r"^def (\w+)\(", text, re.M))
    lines = []
    constants = set()
    skipping = False
    for line in text.split("\n"):
        if skipping:
            skipping = not line.endswith(")")
            continue
        declared = _EXTERN.match(line)
        constant = _CONSTANT.match(line)
        if declared is not None and declared.group(1) in defined:
            skipping = line.endswith("(")  # The declaration goes on until its ")".
            continue
        if constant is not None and declared is None:
            if constant.group(1) in constants:
                continue
            constants.add(constant.group(1))
        lines.append(line)
    return "\n".join(lines)


@lru_cache(maxsize=None)
def _joined_runtime():
    """A directory like pcc/runtime whose py/py_class.py is py_class_source()
    and whose other files are the repository's."""
    directory = tempfile.TemporaryDirectory(prefix="pcc-py-class-source-")
    ports = Path(directory.name) / "py"
    ports.mkdir()
    (ports.parent / "Makefile").symlink_to(RUNTIME_PY.parent / "Makefile")
    for port in RUNTIME_PY.glob("*.py"):
        if port.name != "py_class.py":
            (ports / port.name).symlink_to(port)
    (ports / "py_class.py").write_text(py_class_source(), encoding="utf-8")
    return directory


def joined_source_path(path):
    """``path``, or for the repository's py_class.py a file with all the
    modules. That file is for reading: it does not compile as one module."""
    if Path(path).resolve() != RUNTIME_PY / "py_class.py":
        return path
    return Path(_joined_runtime().name) / "py/py_class.py"
