"""JLS 14.10 assert statements in the managed object domain.

assertions/expected.json records OpenJDK 26.0.2 on assertions/Assertions.java
(javac --release 17) with -ea and with -da, without stack-trace lines.
"""
import json
from pathlib import Path

import pytest

from pcc.frontends.java import JavaError, UnsupportedJava, compile_source
from tests.java.object_execution import UNAVAILABLE, compile_and_link, run_call

HERE = Path(__file__).parent / "assertions"
SOURCES = {"features/Assertions.java": (HERE / "Assertions.java").read_text(encoding="utf-8")}
EXPECTED = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))


@pytest.mark.xdist_group(name="java-object-executables")
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("mode", ["enabled", "disabled"])
def test_assert_statements_behave_as_on_the_reference_jvm(mode, tmp_path):
    executable = compile_and_link(SOURCES, "features.Assertions", tmp_path, assertions=mode == "enabled")
    for selector, expected in enumerate(EXPECTED[mode]):
        seen = run_call(executable, selector)
        assert (seen.status, seen.output, seen.errors) == (
            expected["status"], expected["output"], expected["errors"]), selector
        if not seen.status:
            again = run_call(executable, selector, rounds=3)
            assert again.status == 0 and again.growth == (0, 0), (selector, again.growth)


def test_the_modes_differ_only_where_an_assertion_is_evaluated():
    failures = [row["status"] for row in EXPECTED["enabled"]]
    assert failures.count(1) >= 10 and all(row["status"] == 0 for row in EXPECTED["disabled"])


def program(body):
    return ("class P{static Object o=new Object();static int zero(){return 0;}static void nothing(){}"
            "static int run(){" + body + "return 42;}}")


@pytest.mark.parametrize("assertions", [False, True])
@pytest.mark.parametrize("body,message", [
    ("assert zero();", "requires boolean"),
    ("assert zero()==0:nothing();", "void"),
    ("assert zero()==0:missing;", "missing"),
    ("int k;assert (k=1)==1;zero();int j=k;", "not definitely assigned"),
    ("final int k;assert (k=1)==1;k=2;", "not definitely unassigned"),
    ("int k=assert true;", "assert is a statement"),
    ("assert zero()==0", "expected"),
])
def test_invalid_assert_statements_are_language_errors_in_both_modes(body, message, assertions):
    with pytest.raises(JavaError, match=message) as caught:
        compile_source(program(body), assertions=assertions)
    assert not isinstance(caught.value, UnsupportedJava), caught.value


def test_a_disabled_assertion_leaves_no_code_behind():
    source = program("assert zero()==1:\"detail text\";")
    assert "assert_failed" in str(compile_source(source, assertions=True).module)
    assert "assert_failed" not in str(compile_source(source).module)
