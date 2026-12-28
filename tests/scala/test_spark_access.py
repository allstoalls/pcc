"""Scala 2.13 SLS 5.2 access qualifiers and 5.3 primary constructors."""
import pytest

from pcc.frontends.scala import ScalaError, analyze_sources, compile_sources
from tests.owned_ir_validation import verify_ir_text
from tests.scala.spark import CORE, UTILS, read_spark


def test_spark_task_and_rpc_exceptions_forward_constructor_arguments():
    paths = [
        CORE + "TaskNotSerializableException.scala", CORE + "TaskOutputFileAlreadyExistException.scala",
        CORE + "rpc/RpcEnvStoppedException.scala", CORE + "metrics/sink/Sink.scala",
        CORE + "security/SecurityConfigurationLock.scala", UTILS + "util/SparkFatalException.scala",
    ]
    sources = {path: read_spark(path) for path in paths}
    sources["TaskFailure.scala"] = """package org.apache.spark.rpc
import org.apache.spark.util.SparkFatalException
import org.apache.spark.TaskNotSerializableException
import org.apache.spark.TaskOutputFileAlreadyExistException
object TaskFailure {
  def run(): Boolean = {
    val cause = new RpcEnvStoppedException()
    val fatal = new SparkFatalException(cause)
    val task = new TaskNotSerializableException(fatal)
    val file = new TaskOutputFileAlreadyExistException(task)
    file.getCause().equals(task) && task.getCause().equals(fatal) && fatal.throwable.equals(cause)
  }
}
"""
    project = analyze_sources(sources)
    task = project.canonical_classes["org/apache/spark/TaskNotSerializableException"]
    # The plain parameter is forwarded to Exception, not retained as an extra field.
    assert not task.fields and task.constructors[0].descriptor == "(Ljava/lang/Throwable;)V"
    fatal = project.canonical_classes["org/apache/spark/util/SparkFatalException"]
    assert [field.token.text for field in fatal.fields] == ["throwable"]
    assert fatal.constructors[0].body.children[0].kind == "constructor_call"
    result = compile_sources(sources, entry_class="org.apache.spark.rpc.TaskFailure", entry="run", descriptor="()Z")
    assert result.managed_runtime
    verify_ir_text(result.module)


@pytest.mark.parametrize("source, reason", [
    ("package org.apache.sparkle\nimport org.apache.spark.metrics.sink.Sink\ntrait Fake extends Sink",
     "private to package org.apache.spark"),
    ("package org.apache.spark\nclass Fake extends org.apache.spark.rpc.RpcEnvStoppedException",
     "private to package org.apache.spark.rpc"),
    ("package test\nprivate[spark] class Fake", "must name an enclosing package"),
])
def test_spark_private_scope_does_not_leak(source, reason):
    paths = [CORE + "metrics/sink/Sink.scala", CORE + "rpc/RpcEnvStoppedException.scala"]
    units = {path: read_spark(path) for path in paths}
    units["Bad.scala"] = source
    with pytest.raises(ScalaError, match="Bad.scala:.*" + reason):
        analyze_sources(units)
