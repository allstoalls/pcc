"""Scala 2.13 SLS 4.6 and 6.11, checked at the shared source-to-IR boundary."""
import pytest

from pcc.frontends.java import compile_source as compile_java, method_symbol
from pcc.frontends.scala import ScalaError, compile_source, compile_sources
from tests.owned_ir_validation import verify_ir_text


MAIN = "object Main { def main(args: Array[String]): Unit = { println(6 * 7) } }"


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin"])
def test_scala_main_reaches_the_shared_output_intrinsic(target):
    result = compile_source(MAIN, filename="Main.scala", target=target)
    expected = compile_java(
        "public final class Main { public static void main(String[] args) { System.out.println(6 * 7); } }",
        filename="Main.java", entry="main", descriptor="()V", target=target)
    assert result.entry_symbol == expected.entry_symbol
    assert str(result.module) == str(expected.module)
    assert not result.managed_runtime
    assert "__pcc_java_out_write_integer" in str(result.module)
    verify_ir_text(result.module)


def test_cli_dependency_cannot_supply_the_primary_entry_or_be_overwritten(tmp_path):
    from pcc.driver.cli_java_program import compile_scala_program

    entry = tmp_path / "Caller.scala"
    other = tmp_path / "Other.scala"
    entry.write_text("object Library { def id(x: Int): Int = x }")
    other.write_text(MAIN)
    reasons = []
    for dep, output, reason in (
        (other, tmp_path / "out", "declares no object"),
        (other, other, "overwrite"),
        (entry, tmp_path / "out", "duplicate"),
        (tmp_path / "Wrong.java", tmp_path / "out", "individual Scala source"),
    ):
        assert compile_scala_program(str(entry), str(output), reasons.append, emit_ir=True,
                                     dependencies=[str(dep)], target="arm64-apple-darwin") == 1
        assert reason in reasons[-1]
        assert other.read_text() == MAIN
        assert not (tmp_path / "out").exists()


def test_all_units_are_checked_and_emitted():
    result = compile_sources({
        "Times.scala": "package work\nobject Times { def scale(x: Int): Int = if (x > 0) x * 7 else 0 }",
        "Main.scala": """package work
object Main {
  def input: Int = 6
  def main(args: Array[String]): Unit = {
    val bound = input
    var n: Int = 0
    while (n < bound) { n += 1 }
    println(Times.scale(n))
  }
}
""",
    }, entry_class="work.Main")
    assert set(result.emitted_class_methods) == {
        ("work/Times", "scale", "(I)I"), ("work/Main", "input", "()I"), ("work/Main", "main", "()V")}
    assert method_symbol("work/Times", "scale", "(I)I") in str(result.module)
    verify_ir_text(result.module)


@pytest.mark.parametrize("source, reason", [
    ("object X { def main(): Unit = () }", "expected a public def main"),
    (MAIN.replace("6 * 7", "args"), "startup arguments"),
    (MAIN.replace("6 * 7", "args.length"), "startup arguments"),
    (MAIN.replace("println(6 * 7)", "val n = 1; n = 2"), "final"),
    (MAIN + "\nobject Other { def f: Int = true }", "integer value required.*got boolean"),
    (MAIN + "\nobject Other { def f(n: Int): Unit = { n += 1 } }", "final"),
])
def test_rejects_invalid_programs_even_in_unused_methods(source, reason):
    with pytest.raises(ScalaError, match="Example.scala:.*" + reason):
        compile_source(source, filename="Example.scala")
