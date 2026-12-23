"""Programs of the managed object domain, run natively.

The recorded output, uncaught exceptions included, is that of the same sources
on OpenJDK 17.0.8 without stack-trace lines. ``object_domain_programs.json``
holds small programs that the static domain rejects (its tests keep asserting
those diagnostics); each one lives in its own package so that one executable
holds a whole batch. ``object_domain/`` holds one larger program per feature.
Every call runs in its own process; a call that returns is repeated to observe
that the program gives back every handle and object it created.
"""
import json
from pathlib import Path

import pytest

from tests.java.object_execution import UNAVAILABLE, build_calls, run_call

HERE = Path(__file__).parent
PROGRAMS = json.loads((HERE / "object_domain_programs.json").read_text(encoding="utf-8"))
FEATURES = json.loads((HERE / "object_domain/expected.json").read_text(encoding="utf-8"))
FEATURE_SOURCES = {"features/" + path.name: path.read_text(encoding="utf-8")
                   for path in sorted((HERE / "object_domain").glob("*.java"))}
BATCH = 80
# One at a time: each worker keeps several hundred megabytes of linker state.
pytestmark = pytest.mark.xdist_group(name="java-object-executables")
native = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)


def check(executable, rows):
    problems = []
    for selector, row in enumerate(rows):
        seen = run_call(executable, selector)
        expected = (row.get("status", 1 if row["errors"] else 0), row["output"], row["errors"])
        if (seen.status, seen.output, seen.errors) != expected:
            problems.append((row["name"], (seen.status, seen.output, seen.errors), expected))
        elif not expected[0]:
            again = run_call(executable, selector, rounds=3)
            if again.status or again.growth != (0, 0):
                problems.append((row["name"], again.status, again.growth, again.errors))
    assert not problems, problems[:5]


@native
@pytest.mark.parametrize("start", range(0, len(PROGRAMS), BATCH))
def test_programs_behave_as_on_the_reference_jvm(start, tmp_path):
    rows = PROGRAMS[start:start + BATCH]
    sources = {name: text for row in rows for name, text in row["sources"].items()}
    check(build_calls(sources, [row["call"] for row in rows], tmp_path), rows)


@native
def test_language_and_library_features_behave_as_on_the_reference_jvm(tmp_path):
    check(build_calls(FEATURE_SOURCES, [row["call"] for row in FEATURES], tmp_path), FEATURES)
