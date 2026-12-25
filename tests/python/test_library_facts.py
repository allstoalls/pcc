"""Library modules are compiled for any program: their exports do not follow
the program at hand, and the tables of what they do to each other are current."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import library_facts, pipeline_dependency_closure, pipeline_exports
from scripts import gen_library_facts

STDLIB = Path(pipeline_exports.__file__).resolve().parents[2] / "stdlib"


def test_the_table_of_assigned_names_is_current():
    assert list(library_facts.LIBRARY_ATTRIBUTE_WRITES) == gen_library_facts.attribute_writes()


def test_the_table_of_enum_sources_is_current():
    assert library_facts.LIBRARY_ENUM_SOURCES == gen_library_facts.enum_sources()


@pytest.mark.parametrize("name", sorted(library_facts.LIBRARY_ENUM_SOURCES.values()))
@pytest.mark.parametrize("imported", [True, False])
def test_the_search_for_imports_finds_enum_for_every_library_enum(name, imported):
    # What it reads of a module lacks the suites of other platforms.
    source = (STDLIB / (name.replace(".", "/") + ".py")).read_text(encoding="utf-8")
    scanned = pipeline_dependency_closure._library_scan_text(name, source, imported)
    assert "enum" in pipeline_dependency_closure._source_absolute_imports_for_discovery(scanned)


@pytest.mark.integration
def test_the_table_of_moved_fields_is_current(tmp_path):
    environment = dict(os.environ, PCC_MODULE_OBJECT_CACHE_DIR=str(tmp_path / "cache"))
    assert library_facts.LIBRARY_MOVED_FIELDS == gen_library_facts.moved_fields(environment)


_PLAIN = "import json, queue, threading\nprint(json.dumps([1]))\n"
_OTHER = '''
import dataclasses, enum, inspect, json, queue, threading, warnings

class Encoder(json.JSONEncoder):
    def default(self, value):
        return str(value)

class Named:
    def __init__(self):
        self.name = "x"

class Worker(Named, threading.Thread):
    def __init__(self):
        Named.__init__(self)
        threading.Thread.__init__(self)

    def run(self):
        pass

class Items(queue.Queue):
    def _put(self, item):
        self.queue.append((item,))

@dataclasses.dataclass
class Point:
    x: int

threading.excepthook = print
print(json.dumps([Point(1)], cls=Encoder), inspect.signature(Worker), Items().maxsize)
'''


def _library_rows(tmp_path, name, text):
    source = tmp_path / f"{name}.py"
    source.write_text(text, encoding="utf-8")
    exports = tmp_path / f"{name}.exports"
    environment = dict(os.environ, PYTHONPATH=str(gen_library_facts.ROOT), PCC_LIBRARY_OBJECTS="off",
                       PCC_MODULE_OBJECT_CACHE_DIR=str(tmp_path / "cache"))
    result = subprocess.run(
        [sys.executable, "-c", gen_library_facts.EXPORTS_OF_A_PROGRAM, str(source), str(exports)],
        cwd=tmp_path, env=environment, capture_output=True, text=True, check=False)
    assert exports.is_file(), result.stderr[-2000:]
    rows = pipeline_exports._indexed_native_export_rows(exports.read_text(encoding="utf-8"), True)[1]
    rows.pop(name)
    return rows


def test_the_exports_of_a_library_module_are_the_same_in_every_program(tmp_path):
    plain = _library_rows(tmp_path, "plain", _PLAIN)
    other = _library_rows(tmp_path, "other", _OTHER)

    assert {"json", "json.encoder", "queue", "threading"} <= set(plain) <= set(other)
    # Only what the program's own classes do to a library class remains, and
    # the names it assigns: Worker moves the fields of Thread, and
    # threading.excepthook is a variable now.
    assert {name for name in plain if plain[name] != other[name]} <= {"queue", "threading", "_threading_local"}
    assert plain["json.encoder"] == other["json.encoder"]
