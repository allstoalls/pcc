"""Scala 2.13 Array application and update on Spark's map output statistics."""
import pytest

from pcc.frontends.scala import ScalaError, analyze_sources, compile_sources
from tests.owned_ir_validation import verify_ir_text
from tests.scala.spark import CORE, read_spark


def statistics_sources():
    path = CORE + "MapOutputStatistics.scala"
    return {path: read_spark(path), "Read.scala": """package org.apache.spark
object Read {
  def run(id: Int): Long = {
    val data = new Array[Long](2)
    data(0) = 6L
    val stats = new MapOutputStatistics(id, data)
    val sizes = stats.bytesByPartitionId
    sizes(1) = 7L
    if (sizes.length == 2 && stats.shuffleId == id) sizes(0) * data(1) else -1L
  }
}
"""}


def test_spark_map_output_statistics_keeps_a_long_array():
    result = compile_sources(statistics_sources(), entry_class="org.apache.spark.Read", entry="run", descriptor="(I)J")
    owner = "org/apache/spark/MapOutputStatistics"
    assert result.managed_runtime and {
        (owner, "<init>", "(I[J)V"), (owner, "bytesByPartitionId", "()[J"), (owner, "shuffleId", "()I"),
    } <= set(result.emitted_class_methods)
    verify_ir_text(result.module)


@pytest.mark.parametrize("expression, reason", [
    ("a(1L)", "array index or dimension"),
    ("{ a(0) = true; 1L }", "boolean"),
    ("new Array[Long](1, 2)", "exactly one length"),
    ("n(0)", "array required"),
])
def test_array_storage_and_index_types_are_checked(expression, reason):
    source = "object Use { def f(a: Array[Long], n: Int): Long = " + expression + " }"
    with pytest.raises(ScalaError, match="Use.scala:.*" + reason):
        analyze_sources({"Use.scala": source})
