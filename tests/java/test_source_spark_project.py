"""Apache Spark 4.3.0 source frontier: pinned originals and each unit's first blocker.

projects/spark-4.3.0 is the whole release (scripts/pinned_releases.py). A recorded blocker is updated when the frontend
advances past it; a change elsewhere must not silently move it. Nothing here
builds Spark or runs an upstream test.
"""
import functools
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.pinned_releases import blob_id, digest, indexed_blobs, load_lock

ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / "projects/spark-4.3.0"
SKETCH = "common/sketch/src/main/java/org/apache/spark/util/sketch/"

# The object domain's parser on each production unit of common/sketch.
FRONTIER = {
    "BitArray": None,
    "BloomFilter": ("47:10", "member-types"),  # enum Version
    "BloomFilterBase": ("197:10", "member-types"),  # record HiLoHash
    "BloomFilterImpl": ("125:3", "annotations"),  # @Serial
    "BloomFilterImplV2": ("151:3", "annotations"),  # @Serial
    "CountMinSketch": ("56:10", "member-types"),  # enum Version
    "CountMinSketchImpl": ("321:5", "runtime-statements"),  # try
    "IncompatibleMergeException": None,
    "Murmur3_x86_32": None,
    "Platform": ("152:34", "object-expressions"),  # class literal
    "Utils": None,
}


def read(path):
    """One pinned file, checked against the index that the release digest covers."""
    value = (PROJECT / path).read_bytes()
    assert blob_id(value) == pinned()[path], path + " differs from the pinned release"
    return value.decode("utf-8")


@functools.lru_cache(maxsize=None)
def pinned():
    blobs = indexed_blobs(PROJECT.name)
    assert digest(blobs) == load_lock(PROJECT.name)["digest"]
    return blobs


def test_the_frontier_covers_the_whole_sketch_module():
    assert {path for path in pinned() if path.startswith("common/sketch/src/main/")} == {
        SKETCH + name + ".java" for name in FRONTIER}
    # The release builds with these language versions.
    pom = read("pom.xml")
    assert "<java.version>17</java.version>" in pom and "<scala.version>2.13.18</scala.version>" in pom
    # The module's production code needs no third-party source.
    imports = {line.split()[1] for name in FRONTIER
               for line in read(SKETCH + name + ".java").splitlines() if line.startswith("import ")}
    assert imports and all(name.startswith(("java.", "sun.misc.Unsafe")) for name in imports)


@pytest.mark.parametrize("name", sorted(FRONTIER))
def test_each_sketch_unit_stops_at_its_recorded_first_blocker(name):
    from pcc.frontends.java import UnsupportedJava
    from pcc.frontends.java.source_object_project import parse_object_units
    path = SKETCH + name + ".java"
    unit = [(path, read(path))]
    if FRONTIER[name] is None:
        assert len(parse_object_units(unit)) == 1
        return
    position, code = FRONTIER[name]
    with pytest.raises(UnsupportedJava) as caught:
        parse_object_units(unit)
    assert (caught.value.code, str(caught.value).startswith(path + ":" + position + ":")) == (
        "java.unsupported." + code, True), str(caught.value)


def test_the_cli_reports_that_scala_has_no_frontend(tmp_path):
    _check_scala_boundary([sys.executable, "-m", "pcc"], tmp_path)


@pytest.mark.pcc_gate(env="PCC1")
def test_pcc1_reports_that_scala_has_no_frontend(tmp_path):
    _check_scala_boundary([os.environ["PCC1"]], tmp_path)


def _check_scala_boundary(driver, tmp_path):
    name = "core/src/main/scala/org/apache/spark/Partition.scala"
    assert "trait Partition extends Serializable" in read(name)
    output = tmp_path / "partition"
    result = subprocess.run([*driver, str(PROJECT / name), "-o", str(output)],
                            capture_output=True, text=True, timeout=60, cwd=ROOT)
    assert result.returncode == 1 and not output.exists()
    assert result.stderr.startswith("Error: Scala source ") and "no Scala frontend" in result.stderr
