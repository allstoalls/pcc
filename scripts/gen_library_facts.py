"""Write or check ``pcc/frontends/python/library_facts.py``.

    python scripts/gen_library_facts.py [--check]

The tables hold what the modules of pcc's library do to each other. A program
with a few of them compiles each as if the rest were there, so its object is
the same in every program. A table that lags behind the library costs compiles
and changes no meaning: a program adds what its own modules do.

The script runs the export step of a program that imports the whole library.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TABLE = ROOT / "pcc" / "frontends" / "python" / "library_facts.py"

_WITHOUT_THE_TABLE = '''
from pcc.frontends.python import library_facts
library_facts.LIBRARY_MOVED_FIELDS = {}
'''
# Writes the exports of the program argv[1] to argv[2] and stops there.
EXPORTS_OF_A_PROGRAM = '''
import os, shutil, sys
import pcc.frontends.python.pipeline as pipeline
from pcc.frontends.python import module_object_cache


def copy_exports(_sources, _names, exports_path, _trees, **_options):
    shutil.copy(exports_path, sys.argv[2])
    sys.stdout.flush()
    os._exit(0)

module_object_cache.open_program = copy_exports
pipeline.compile_python(sys.argv[1], sys.argv[2] + ".out", backend="self", runtime_archive="none")
'''


def attribute_writes() -> list[tuple[str, str]]:
    """The ``(module, name)`` that one library module assigns in another."""
    from pcc.frontends.python.pipeline_closed_world import _closed_world_raw_module_attribute_writes
    from pcc.frontends.python.py_parse import parse

    library = ROOT / "pcc" / "stdlib"
    writes = {}
    names = set()
    for path in sorted(library.rglob("*.py")):
        parts = path.relative_to(library).with_suffix("").parts
        package = parts[-1] == "__init__"
        name = ".".join(parts[:-1] if package else parts)
        names.add(name)
        source = path.read_text(encoding="utf-8")
        writes[name] = _closed_world_raw_module_attribute_writes(
            parse(source, filename=str(path)), name, package, True, source)[0]
    return sorted({
        (target, attribute) for name, rows in writes.items() for target, attribute in rows
        if target in names and target != name
    })


def _imports_enum(source: str) -> bool:
    for node in ast.walk(ast.parse(source)):
        if (isinstance(node, ast.Import) and any(name.name == "enum" for name in node.names)
                or isinstance(node, ast.ImportFrom) and node.module == "enum"):
            return True
    return False


def enum_sources() -> dict[str, str]:
    """Digest of a source -> the module, for each library module whose enums
    another module's compile would expand (intenum_classes)."""
    from pcc.frontends.python import pipeline_import_scan

    library = ROOT / "pcc" / "stdlib"
    found = {}
    known = pipeline_import_scan.LIBRARY_ENUM_SOURCES
    pipeline_import_scan.LIBRARY_ENUM_SOURCES = {}
    pipeline_import_scan._ENUM_EXPANSION_CACHE.clear()
    try:
        for path in sorted(library.rglob("*.py")):
            source = path.read_text(encoding="utf-8")
            if _imports_enum(source) and pipeline_import_scan._source_expands_every_enum(source):
                name = path.relative_to(library).with_suffix("").as_posix()
                found[hashlib.sha256(source.encode("utf-8")).hexdigest()] = name
    finally:
        pipeline_import_scan.LIBRARY_ENUM_SOURCES = known
        pipeline_import_scan._ENUM_EXPANSION_CACHE.clear()
    return found


def moved_fields(environment=None) -> dict[str, tuple[str, ...]]:
    """Library class -> its fields that a library subclass keeps elsewhere."""
    from pcc.frontends.python import pipeline_exports
    from scripts.build_library_objects import public_modules

    with tempfile.TemporaryDirectory(prefix="pcc-library-facts-") as work:
        source = Path(work) / "library.py"
        source.write_text("".join(f"import {name}\n" for name in public_modules()), encoding="utf-8")
        exports = Path(work) / "exports"
        settings = dict(os.environ) if environment is None else dict(environment)
        settings.update(PYTHONPATH=str(ROOT), PCC_LIBRARY_OBJECTS="off")
        result = subprocess.run([sys.executable, "-c", _WITHOUT_THE_TABLE + EXPORTS_OF_A_PROGRAM, str(source), str(exports)],
                                cwd=ROOT, env=settings, capture_output=True, text=True, check=False)
        if result.returncode != 0 or not exports.is_file():
            raise RuntimeError("the library's exports were not made:\n" + result.stderr[-2000:])
        rows = pipeline_exports._indexed_native_export_rows(exports.read_text(encoding="utf-8"), True)[1]
    found = {}
    for name, row in rows.items():
        for info in pipeline_exports.indexed_row_exports(row).values():
            if (isinstance(info, dict) and info.get("library_class")
                    and info.get("owning_module") == name and info.get("descendant_moved_fields")):
                found[name + "." + info["class_name"]] = tuple(info["descendant_moved_fields"])
    return dict(sorted(found.items()))


def _wrapped(items, indent: str) -> str:
    lines = []
    line = indent
    for item in items:
        if len(line) + len(item) + 1 > 110:
            lines.append(line.rstrip())
            line = indent
        line += item + " "
    lines.append(line.rstrip())
    return "\n".join(lines) + "\n"


def table(writes, moved, enums) -> str:
    text = '''"""What the modules of pcc's library do to each other. Generated by
scripts/gen_library_facts.py.

``logging.captureWarnings`` sets ``warnings.showwarning``. A module keeps a
name that another one assigns as a variable, and every reader loads it as one.
``class ThreadingTCPServer(ThreadingMixIn, TCPServer)`` keeps the fields of
TCPServer after those of ThreadingMixIn, so TCPServer's methods find them by
name. A library module is compiled for any program (library_objects): these
facts hold whether or not a program has the module that makes them true.

The enums of a library module stay classes of ``enum`` in every program
(intenum_classes). The import scan, which sees only the text, knows by its
SHA-256 those that it would find to need no ``enum``.
"""

LIBRARY_ATTRIBUTE_WRITES = (
'''
    text += _wrapped([f'("{module}", "{name}"),' for module, name in writes], "    ")
    text += ")\n\nLIBRARY_MOVED_FIELDS = {\n"
    for key, fields in moved.items():
        text += f'    "{key}": (\n' + _wrapped([f'"{field}",' for field in fields], "        ") + "    ),\n"
    text += "}\n\nLIBRARY_ENUM_SOURCES = {\n"
    for digest, name in sorted(enums.items(), key=lambda row: row[1]):
        text += f'    "{digest}": "{name}",\n'
    return text + '''}


def library_attribute_writes(library_modules) -> list:
    """The rows for a program with these library modules."""
    return [(module, name) for module, name in LIBRARY_ATTRIBUTE_WRITES if module in library_modules]
'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    text = table(attribute_writes(), moved_fields(), enum_sources())
    if options.check:
        if TABLE.read_text(encoding="utf-8") != text:
            print(f"{TABLE} is stale; run scripts/gen_library_facts.py", file=sys.stderr)
            return 1
        print(f"current {TABLE}")
        return 0
    TABLE.write_text(text, encoding="utf-8")
    print(f"wrote {TABLE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
