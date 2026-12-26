"""Compare a program over NumPy's main areas with its CPython output.

``numpy_behavior.json`` holds every stdout line of ``numpy_behavior.py`` under
CPython 3.14.7 with the NumPy 2.4.4 macOS arm64 wheel. JSON preserves the
trailing space in the broadcasting error. PCC_NUMPY_SITE selects the site.
"""
import json
from pathlib import Path

import pytest

from tests.integration.numpy_native_import import check_numpy_program

pytestmark = [pytest.mark.integration, pytest.mark.pcc_gate(env="PCC_RUN_NUMPY_BEHAVIOR_INTEGRATION")]

MODULES = (("fft", "_pocketfft_umath"), ("random", "mtrand"), ("random", "_generator"),
           ("random", "bit_generator"), ("random", "_bounded_integers"), ("random", "_common"),
           ("random", "_mt19937"), ("random", "_pcg64"), ("random", "_philox"), ("random", "_sfc64"))


@pytest.mark.parametrize("compiler", ["pcc0", "pcc1"])
def test_numpy_areas_match_cpython(tmp_path, compiler):
    here = Path(__file__).parent
    expected = json.loads((here / "numpy_behavior.json").read_text(encoding="utf-8"))
    check_numpy_program(tmp_path, compiler, (here / "numpy_behavior.py").read_text(),
                        "\n".join(expected), modules=MODULES, compile_timeout=3600)
