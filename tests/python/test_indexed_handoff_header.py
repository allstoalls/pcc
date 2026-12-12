"""Sealed PIDX canonical header parity on the host and owned runtime."""

import os
from pathlib import Path
import sys

import pytest

from pcc.frontends.python.pipeline_indexed_handoff import HandoffError, _header_size
from tests.python.owned_regression_support import explicit_owned_runtime


# Independent wire spellings, including the exact maximum and malformed
# values that a permissive int() or an unchecked accumulation could admit.
CASES = (
    (b"1\n", 1),
    (b"11106881\n", 11106881),
    (b"536870912\n", 536870912),
    (b"0\n", None),
    (b"01\n", None),
    (b"+1\n", None),
    (b"-1\n", None),
    (b"1 \n", None),
    (b"1\r\n", None),
    (b"\n", None),
    (b"1", None),
    (b"536870913\n", None),
    (b"9999999999999999999999999999999999\n", None),
    (b"\xff\n", None),
)
MAGIC = b"PCCIDXMOD1\n"
PROBE = '''import sys
from pcc.frontends.python.pipeline_indexed_handoff import _header_size

def main():
    assert sys.implementation.name == "pcc"
    for path in sys.argv[1:]:
        try:
            size, prefix = _header_size(path)
        except Exception as exc:
            assert "PIDX header length invalid" in str(exc)
            print("rejected")
        else:
            print(size, prefix)

main()
'''


@pytest.mark.parametrize("line,expected", CASES)
def test_canonical_pidx_header_host(tmp_path, line, expected):
    path = tmp_path / "header.pidx"
    path.write_bytes(MAGIC + line)
    if expected is None:
        with pytest.raises(HandoffError, match="PIDX header length invalid"):
            _header_size(str(path))
    else:
        assert _header_size(str(path)) == (expected, len(MAGIC) + len(line))


@pytest.mark.integration
def test_canonical_pidx_header_owned_runtime(tmp_path, monkeypatch, explicit_owned_runtime):
    """Compile the real provider and execute its helper, not a copied parser."""
    from pcc.frontends.python.pipeline import compile_python_multi
    from pcc.frontends.python import pipeline_indexed_handoff
    from scripts.owned_image_linkage import inspect_owned_image
    from tests.python.process_timeout import run_process_group_timeout

    assert sys.implementation.name == "cpython"
    source = tmp_path / "header_probe.py"
    source.write_text(PROBE, encoding="utf-8")
    binary = tmp_path / ("header_probe.exe" if sys.platform == "win32" else "header_probe")
    provider = Path(pipeline_indexed_handoff.__file__).resolve()
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "1")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    monkeypatch.setenv("PCC_TEST_NO_NATIVE_PROVISIONING", "1")
    compile_python_multi(
        [str(source), str(provider)], str(binary),
        module_names=["header_probe", "pcc.frontends.python.pipeline_indexed_handoff"],
        entry_module="header_probe", backend="self", ir_scaffold_mode="on",
        runtime_archive=str(explicit_owned_runtime),
    )
    assert inspect_owned_image(binary.read_bytes())["libpython"] == "off"
    args = []
    expected_lines = []
    for index, (line, expected) in enumerate(CASES):
        path = tmp_path / ("header_" + str(index) + ".pidx")
        path.write_bytes(MAGIC + line)
        args.append(str(path))
        expected_lines.append("rejected" if expected is None
                              else str(expected) + " " + str(len(MAGIC) + len(line)))
    result = run_process_group_timeout(
        [str(binary), *args], timeout=30,
        env=dict(os.environ, PATH="", PCC_HOST_PYTHON="/nonexistent/host-python",
                 PCC_HOST_PCC="/nonexistent/host-pcc"),
    )
    assert (result.returncode, result.stdout.splitlines(), result.stderr) == (
        0, expected_lines, "",
    )
