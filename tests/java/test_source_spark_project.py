"""Apache Spark 4.3.0 source frontier: pinned originals and each unit's first blocker.

projects/spark-4.3.0/PCC-README.md records the pin and selection. The files are
unchanged upstream sources. A recorded blocker is updated when the frontend
advances past it; a change elsewhere must not silently move it. Nothing here
builds Spark or runs an upstream test.
"""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from scripts.ci_source_frontier_support import load_source_lock

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "projects/spark-4.3.0"
LOCK_SHA256 = "4f94551c863649daa17efe9c0fb017d5bc0ba1a42008817dc6aa52b42f9e500a"
REVISION = "98bc0212c94705434471627068f41e374ccab143"
SKETCH = "common/sketch/src/main/java/org/apache/spark/util/sketch/"

# The object domain's parser on each production unit of common/sketch.
FRONTIER = {
    "BitArray": ("79:5", "assert-statements"),
    "BloomFilter": ("47:10", "member-types"),  # enum Version
    "BloomFilterBase": ("52:28", "object-expressions"),  # item instanceof String str
    "BloomFilterImpl": ("20:16", "on-demand-imports"),  # import java.io.*
    "BloomFilterImplV2": ("20:16", "on-demand-imports"),
    "CountMinSketch": ("56:10", "member-types"),  # enum Version
    "CountMinSketchImpl": ("20:16", "on-demand-imports"),
    "IncompatibleMergeException": None,
    "Murmur3_x86_32": ("61:5", "assert-statements"),
    "Platform": ("151:5", "runtime-statements"),  # try
    "Utils": ("30:22", "object-expressions"),  # instanceof pattern
}


def load_inputs(directory=PROJECT):
    lock, files = load_source_lock(directory, LOCK_SHA256)
    if (lock["project"], lock["version"], lock["revision"], lock["release_tag"]) != (
            "spark", "4.3.0", REVISION, "v4.3.0"):
        raise ValueError("Spark source identity differs")
    return lock, files


def production_sources():
    lock, files = load_inputs()
    return {name: files[name].decode("utf-8") for name in lock["production_units"]}


def test_lock_pins_the_whole_sketch_module_and_the_scala_roots():
    lock, files = load_inputs()
    assert len(files) == 24 and lock["license"] == "Apache-2.0"
    assert set(lock["production_units"]) == {SKETCH + name + ".java" for name in FRONTIER}
    assert len(lock["upstream_test_units"]) == 4 and len(lock["scala_roots"]) == 5
    # The release builds with these language versions.
    pom = files["pom.xml"].decode("utf-8")
    assert "<java.version>17</java.version>" in pom and lock["java_source_level"] == "17"
    assert "<scala.version>2.13.18</scala.version>" in pom and lock["scala_version"] == "2.13.18"
    # The module's production code needs no third-party source.
    imports = {line.split()[1] for text in production_sources().values()
               for line in text.splitlines() if line.startswith("import ")}
    assert imports and all(name.startswith(("java.", "sun.misc.Unsafe")) for name in imports)


def test_changed_original_bytes_are_rejected(tmp_path):
    copy = tmp_path / "project"
    shutil.copytree(PROJECT, copy)
    target = copy / (SKETCH + "BitArray.java")
    target.write_bytes(target.read_bytes().replace(b"BitArray", b"BitArraz", 1))
    with pytest.raises(ValueError, match="checksum"):
        load_inputs(copy)


@pytest.mark.parametrize("name", sorted(FRONTIER))
def test_each_sketch_unit_stops_at_its_recorded_first_blocker(name):
    from pcc.frontends.java import UnsupportedJava
    from pcc.frontends.java.source_object_project import parse_object_units
    path = SKETCH + name + ".java"
    unit = [(path, production_sources()[path])]
    if FRONTIER[name] is None:
        assert len(parse_object_units(unit)) == 1
        return
    position, code = FRONTIER[name]
    with pytest.raises(UnsupportedJava) as caught:
        parse_object_units(unit)
    assert (caught.value.code, str(caught.value).startswith(path + ":" + position + ":")) == (
        "java.unsupported." + code, True), str(caught.value)


def test_the_cli_reports_that_scala_has_no_frontend(tmp_path):
    source = PROJECT / "core/src/main/scala/org/apache/spark/Partition.scala"
    output = tmp_path / "partition"
    result = subprocess.run([sys.executable, "-m", "pcc", str(source), "-o", str(output)],
                            capture_output=True, text=True, timeout=60, cwd=ROOT)
    assert result.returncode == 1 and not output.exists()
    assert result.stderr.startswith("Error: Scala source ") and "no Scala frontend" in result.stderr
