"""Compare a program over NumPy's main areas with its CPython output.

``numpy_behavior.txt`` is the output of ``numpy_behavior.py`` under CPython
3.14 with the NumPy 2.4.4 wheel. The site must hold every
extension module of the package; ``PCC_NUMPY_SITE`` selects it.
"""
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
    check_numpy_program(tmp_path, compiler, (here / "numpy_behavior.py").read_text(),
                        (here / "numpy_behavior.txt").read_text().removesuffix("\n"),
                        modules=MODULES, compile_timeout=3600)
