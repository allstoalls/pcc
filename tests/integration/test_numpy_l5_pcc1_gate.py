"""Check array addition, scalar conversion and the numerical result of polyfit."""
import os

import pytest

from tests.integration.numpy_native_import import check_numpy_program

pytestmark = [pytest.mark.integration, pytest.mark.pcc_gate(env="PCC_RUN_NUMPY_L5_ARRAY_INTEGRATION")]


@pytest.mark.parametrize("compiler", ["pcc0", "pcc1"])
def test_numpy_array_add_no_libpython(tmp_path, compiler):
    if os.environ.get("PCC_RUN_NUMPY_L5_ARRAY_INTEGRATION") != "1":
        pytest.fail("set PCC_RUN_NUMPY_L5_ARRAY_INTEGRATION=1 to run the real NumPy array gate")
    # NumPy's macOS startup check catches ValueError. Repeat its inputs
    # outside that handler and compare the actual fit to the polynomial.
    source = """import numpy as np
print(np.__version__)
print([int(x) for x in np.array([1, 2, 3]) + 1])
x = np.linspace(0, 2, 5)
y = np.polyval(np.array([3., 2., 1.]), x)
fit, covariance = np.polyfit(x, y, 2, cov=True)
print(len(x), len(y), fit.shape, covariance.shape)
print([abs(float(fit[index]) - expected) < 1e-10 for index, expected in enumerate([3., 2., 1.])])
"""
    expected = "2.4.4\n[2, 3, 4]\n5 5 (3,) (3, 3)\n[True, True, True]"
    check_numpy_program(tmp_path, compiler, source, expected)
