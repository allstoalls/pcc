"""Unmodified upstream packages, compiled whole and run by a small driver.

The recorded output is that of the same package and driver on OpenJDK 17.0.8
without stack-trace lines. This runs the packages' public behaviour; it is not
an execution of their upstream JUnit tests, which need JUnit itself.
"""
import json
from pathlib import Path

import pytest

from tests.java.object_execution import UNAVAILABLE, compile_and_link, run_call
from tests.java.project_programs import primes_production, reed_solomon_production

# One at a time: each worker keeps several hundred megabytes of linker state.
pytestmark = pytest.mark.xdist_group(name="java-object-executables")
HERE = Path(__file__).parent / "object_projects"
EXPECTED = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
CASES = (("PrimesDrive", "org.apache.commons.numbers.primes", primes_production),
         ("ReedSolomonDrive", "com.google.zxing.common.reedsolomon", reed_solomon_production))


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("driver,package,production", CASES, ids=[case[0] for case in CASES])
def test_original_package_behaves_as_on_the_reference_jvm(driver, package, production, tmp_path):
    sources = {**production(), driver + ".java": (HERE / (driver + ".java")).read_text(encoding="utf-8")}
    executable = compile_and_link(sources, package + "." + driver, tmp_path)
    for selector, expected in enumerate(EXPECTED[driver]):
        seen = run_call(executable, selector)
        assert (seen.status, seen.output, seen.errors) == (expected["status"], expected["output"], expected["errors"])
    repeated = run_call(executable, 0, rounds=2)
    assert repeated.status == 0 and repeated.growth == (0, 0), (repeated.status, repeated.growth, repeated.errors)
