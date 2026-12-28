"""Run an original Spark trait on the production collector and owned linker."""
import os
from pathlib import Path
import platform
import sys

import pytest

from pcc.frontends.java import method_symbol
from pcc.frontends.scala import compile_sources
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
from tests.runtime_shared.test_managed_owned import _run_managed_fixture
from tests.scala.test_managed import partition_sources
from tests.scala.test_spark_arrays import statistics_sources


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE"))
                      and sys.platform == "linux" and platform.machine() == "x86_64")
def test_spark_partition_with_shared_collector(tmp_path, monkeypatch):
    sources = {**partition_sources(), **statistics_sources()}
    path = tmp_path / "partition.o"
    with monkeypatch.context() as denied:
        forbid_bytecode_or_external_owner(denied)
        result = compile_sources(sources, entry_class="org.apache.spark.Use", entry="run", descriptor="(I)I")
        path.write_bytes(result.emit_object())
    fixture = Path(__file__).resolve().with_name("PartitionObserve.c")
    stats = method_symbol("org/apache/spark/Read", "run", "(I)J")
    _run_managed_fixture(tmp_path, monkeypatch, fixture, extra_object=path,
                         cpp_args=["-Dpartition_value=" + result.entry_symbol, "-Dpartition_stats=" + stats])
