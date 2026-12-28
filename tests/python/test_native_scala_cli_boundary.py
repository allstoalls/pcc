"""The native CLI must recognize a Scala trait without inventing a program entry.

The host Spark frontier and its exact pinned Scala source observer live in
the Java source lane. This separate shared-native node exercises the same
observer using the current native compiler; it cannot be satisfied by host
Python or an unavailable compiler.
"""
import os
from pathlib import Path

import pytest

from tests.python.pcc1_gate import find_current_pcc1, skip_or_fail_no_current_pcc1
from tests.java.test_source_spark_project import ROOT, _check_scala_boundary


def _native_boundary_requested():
    return bool(os.environ.get("PCC_CURRENT_PCC1", "").strip() or os.environ.get("PCC1", "").strip())


@pytest.mark.pcc_gate(probe=_native_boundary_requested)
def test_pcc1_rejects_a_scala_library_without_main(tmp_path):
    # Hosted source/complete pytest admission explicitly sets CURRENT_PCC1.
    # Preserve the existing shared_backend.txt manual invocation's PCC1
    # contract only when no current artifact was supplied.
    legacy = os.environ.get("PCC1") if not os.environ.get("PCC_CURRENT_PCC1") else None
    compiler = Path(legacy) if legacy else find_current_pcc1(ROOT)
    if compiler is None or not compiler.is_file():
        skip_or_fail_no_current_pcc1("no current native pcc1 for Scala CLI source boundary")
    from scripts.verify_nolibpython import check_native_linkage

    check_native_linkage(compiler)
    _check_scala_boundary([str(compiler)], tmp_path)
