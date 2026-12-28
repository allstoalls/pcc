"""Spark's actual production exit codes, imported from a sibling package."""
import subprocess

import pytest

from pcc.driver.cli_java_program import DARWIN, LINUX, host_go_target, link_java_program
from pcc.frontends.scala import ScalaError, compile_source, compile_sources
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
from tests.owned_ir_validation import verify_ir_text
from tests.scala.spark import CORE, read_spark


CODES = {
    "EXIT_SUCCESS": 0, "EXIT_FAILURE": 1, "ERROR_MISUSE_SHELL_BUILTIN": 2, "ERROR_PATH_NOT_FOUND": 3,
    "EXCEED_MAX_EXECUTOR_FAILURES": 11, "UNCAUGHT_EXCEPTION": 50, "UNCAUGHT_EXCEPTION_TWICE": 51,
    "OOM": 52, "CLASS_NOT_FOUND": 101, "DRIVER_TIMEOUT": 124, "ERROR_COMMAND_NOT_FOUND": 127,
}


def sources(package="org.apache.spark.deploy"):
    path = CORE + "util/SparkExitCode.scala"
    main = ("package " + package + "\nimport org.apache.spark.util.SparkExitCode\n"
            "object Main { def main(args: Array[String]): Unit = {\n"
            + "".join("  println(SparkExitCode." + key + ")\n" for key in CODES) + "} }")
    return {path: read_spark(path), "Main.scala": main}


def test_spark_exit_codes_are_checked_and_lowered_as_immutable_values():
    result = compile_sources(sources(), entry_class="org.apache.spark.deploy.Main")
    assert not result.managed_runtime
    assert {(name, descriptor) for owner, name, descriptor in result.emitted_class_methods
            if owner == "org/apache/spark/util/SparkExitCode"} == {(key, "()I") for key in CODES}
    verify_ir_text(result.module)


def test_spark_exit_codes_are_private_to_spark():
    with pytest.raises(ScalaError, match="Main.scala:.*private to package org.apache.spark"):
        compile_sources(sources("external"), entry_class="external.Main")


def test_object_initializer_is_not_repeated_inside_a_getter():
    with pytest.raises(ScalaError, match="effect-free scalar literal"):
        compile_source("object App { val side = println(1); def main(args: Array[String]): Unit = () }")


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: host_go_target() in (DARWIN, LINUX))
def test_run_unmodified_spark_exit_codes(tmp_path, monkeypatch):
    units = sources()
    target = host_go_target()
    with monkeypatch.context() as denied:
        forbid_bytecode_or_external_owner(denied)
        program = compile_sources(units, entry_class="org.apache.spark.deploy.Main", target=target)
        image = link_java_program(program, target)
    output = tmp_path / "codes"
    output.write_bytes(image)
    output.chmod(0o755)
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=15)
    expected = "".join(str(value) + "\n" for value in CODES.values())
    assert (result.returncode, result.stdout, result.stderr) == (0, expected, "")
