"""Check the NumPy version through a freshly compiled self-backend application."""
import os

import pytest

from tests.integration.numpy_native_import import check_numpy_program

pytestmark = [pytest.mark.integration, pytest.mark.pcc_gate(env="PCC_RUN_NUMPY_L4_INTEGRATION")]


@pytest.mark.parametrize("compiler", ["pcc0", "pcc1"])
def test_numpy_import_and_version_no_libpython(tmp_path, compiler):
    if os.environ.get("PCC_RUN_NUMPY_L4_INTEGRATION") != "1":
        pytest.fail("set PCC_RUN_NUMPY_L4_INTEGRATION=1 to run the real NumPy import gate")
    check_numpy_program(tmp_path, compiler, "import numpy as np\nprint(np.__version__)\n", "2.4.4")
