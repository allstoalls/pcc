"""Scala 2.13 SLS chapters 1, 5 and 6, including Spark's original Partition."""
import pytest

from pcc.frontends.scala import ScalaError, parse_source
from tests.scala.spark import PARTITION, read_spark


def test_unchanged_spark_partition():
    partition, = parse_source(read_spark(PARTITION), filename=PARTITION)
    assert (partition.kind, partition.name) == ("trait", "org.apache.spark.Partition")
    assert [str(parent) for parent in partition.parents] == ["Serializable"]
    index, hash_code, equals = partition.methods
    assert index.token.text == "index" and str(index.result) == "Int"
    assert not index.has_parentheses and index.body is None
    assert hash_code.has_parentheses and hash_code.body.value == "index"
    assert "override" in equals.modifiers and str(equals.parameters[0].dtype) == "Any"
    assert equals.body.value == "equals" and equals.body.children[0].kind == "super"
    assert equals.body.children[1].value == "other"


def test_scala_shift_precedence_and_multiline_block():
    owner, = parse_source("""/* nested /* header */ comment */
object Math {
  def answer(x: Int): Int = {
    val y = x
    y << 1 +
      2
  }
}
""")
    local, shift = owner.methods[0].body.children
    assert local.is_final and local.token.text == "y"
    assert shift.value == "<<" and shift.children[1].value == "+"
    assert shift.children[1].children[1].token.line == 6


@pytest.mark.parametrize("source, reason", [
    ("/* unclosed", "unterminated block comment"),
    ("object X { def f: Int = 1 def g: Int = 2 }", "newline"),
    ("object X { def f: Int = 1 } ignored", "newline"),
    ("object X { def f: Int = 1 }\ncase class Y()", "expected an object"),
    ("object X { def f: Int = 1", "expected a def"),
])
def test_reject_incomplete_or_unconsumed_source(source, reason):
    with pytest.raises(ScalaError, match="Sample.scala:.*" + reason):
        parse_source(source, filename="Sample.scala")
