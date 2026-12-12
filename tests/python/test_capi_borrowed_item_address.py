"""Borrowed C facade results preserve object identity and the container-owned reference."""
from pathlib import Path
import os
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.integration, pytest.mark.xdist_group(name="capi_borrowed_item_address")]


@pytest.fixture(scope="module")
def borrowed_item_probe(tmp_path_factory, pcc_runtime_archive):
    from tests.owned_c_execution import compile_owned_c_with_runtime

    out = tmp_path_factory.mktemp("capi_borrowed_item_address") / "probe"
    return compile_owned_c_with_runtime(
        ROOT / "tests/fixtures/native/capi_borrowed_item.c", out,
        runtime_archive=Path(pcc_runtime_archive),
        cpp_args=("-I", str(ROOT / "pcc/runtime/src")),
    )


@pytest.mark.parametrize("kind", tuple("ltdes"), ids=["list", "tuple", "dict", "dict-error", "dict-string"])
def test_getitem_borrows_the_containers_reference(borrowed_item_probe, kind):
    actual = subprocess.run([str(borrowed_item_probe), kind], capture_output=True, text=True,
                            timeout=15, env=dict(os.environ, PATH="/nonexistent"))
    assert (actual.returncode, actual.stdout, actual.stderr) == (0, "BORROW_OK\n", ""), (kind, actual)
