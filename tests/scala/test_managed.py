"""Scala 2.13 SLS 5 templates and overriding at the managed object boundary."""
import pytest

from pcc.frontends.scala import ScalaError, analyze_sources, compile_source, compile_sources
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
from tests.owned_ir_validation import verify_ir_text
from tests.scala.spark import PARTITION, read_spark


def partition_sources():
    return {
        PARTITION: read_spark(PARTITION),
        "Use.scala": """package org.apache.spark
final class Numbered(override val index: Int) extends Partition
object Use {
  def run(value: Int): Int = {
    val first: Partition = new Numbered(value)
    val alias = first
    val second: Partition = new Numbered(value)
    if (first.equals(alias) && !first.equals(second)) first.hashCode() else -1
  }
}
""",
    }


def test_spark_partition_is_type_checked_without_a_synthetic_entry():
    project = analyze_sources({PARTITION: read_spark(PARTITION)})
    part = project.canonical_classes["org/apache/spark/Partition"]
    assert part.interfaces[0].class_name == "java/io/Serializable"
    index, hash_code, equals = part.methods
    assert "abstract" in index.modifiers and index.descriptor == "()I"
    call = hash_code.body.children[0].children[0].symbol
    assert call.mode == "virtual" and call.method is index
    call = equals.body.children[0].children[0].symbol
    assert call.mode == "special" and call.method.owner == "java/lang/Object"
    assert call.method.token.text == "equals" and call.method.descriptor == "(Ljava/lang/Object;)Z"


def test_spark_partition_and_user_class_lower_to_owned_ir(monkeypatch):
    sources = partition_sources()
    forbid_bytecode_or_external_owner(monkeypatch)
    result = compile_sources(sources, entry_class="org.apache.spark.Use", entry="run", descriptor="(I)I")
    assert result.managed_runtime
    assert {
        ("org/apache/spark/Numbered", "<init>", "(I)V"),
        ("org/apache/spark/Numbered", "index", "()I"),
        ("org/apache/spark/Partition", "hashCode", "()I"),
        ("org/apache/spark/Partition", "equals", "(Ljava/lang/Object;)Z"),
    } <= set(result.emitted_class_methods)
    verify_ir_text(result.module)


def test_managed_local_assignment_and_captured_constructor_parameter():
    result = compile_source("""trait Value { def read: Int }
class Box(x: Int) extends Value { def read: Int = x }
object Use { def run(): Int = { var n = 1; n += 41; new Box(n).read } }
""", entry="run", descriptor="()I")
    assert result.managed_runtime
    verify_ir_text(result.module)


@pytest.mark.parametrize("source, reason", [
    ("trait A { def x: Int }; class B extends A", "does not implement"),
    ("trait A { def x: Int = 1 }; class B extends A { def x: Int = 2 }", "override modifier required"),
    ("trait A; trait B; class C extends A with B", "linearization"),
    ("class A { def f: Int = new Int() }", "primitive construction"),
    ("class A { def same(other: A): Boolean = this == other }", "null-safe equals"),
    ("object A { def f: Int = (1).toInt }", "managed receiver"),
    ("object A { def f: Int = 012 }", "leading zero"),
])
def test_invalid_or_unsupported_programs_have_source_positions(source, reason):
    with pytest.raises(ScalaError, match="Decl.scala:.*" + reason):
        analyze_sources({"Decl.scala": source})
