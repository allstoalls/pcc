"""The PCC Tune probe must observe the verifier without changing its answers."""

import hashlib
import json

import pytest

from pcc.backend import BackendUnavailable
from pcc.backend.self_backend_indexed_codec import encode_indexed_module_file
from pcc.backend.self_backend_kernel import IndexedFunctionKernel, get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
from scripts import pcc_verifier_edges as probe


def test_switch_controls_change_only_phi_users(capsys):
    probe.main([])
    rows = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert len(rows) == 6
    for width, plain, phis in zip((16, 64, 256), rows[::2], rows[1::2], strict=True):
        for row in (plain, phis):
            assert row["functions"] == 1
            assert row["blocks"] == width + 1
            assert row["edges"] == row["unique_edges"] == row["widest"] == width
        assert plain["phi_blocks"] == 0
        assert phis["phi_blocks"] == width


def test_counts_only_verifier_reads(monkeypatch):
    # Inject a known number of reads. Never require a quadratic implementation.
    def visit(module):
        kernel = get_indexed_function_kernel(module.functions[0])
        for i in (1, 0, 1):
            kernel.cfg_successor_id(0, i)

    module = probe.wide_switch(2, phis=False)
    monkeypatch.setattr(probe, "verify_parsed_module", visit)
    assert probe.measure(module)["successor_reads"] == 3


def parallel_edges(incoming):
    return parse_self_backend_module(f"""target triple = "arm64-apple-darwin"
define i64 @parallel(i1 %test) {{
entry:
  br i1 %test, label %end, label %end
end:
  %v = phi i64 {incoming}
  ret i64 %v
}}
""")


def test_sidecar_counts_parallel_edges_and_binds_input(tmp_path, capsys):
    module = parallel_edges("[ 1, %entry ], [ 1, %entry ]")
    path = tmp_path / "parallel.pidx"
    encode_indexed_module_file(str(path), module)
    probe.main([str(path)])
    row = json.loads(capsys.readouterr().out)
    assert row["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert row["edges"] == 2
    assert row["unique_edges"] == row["widest"] == row["phi_blocks"] == 1
    assert row["successor_reads"] > 0


@pytest.mark.parametrize("incoming", ["[ 1, %entry ]", "[ 1, %entry ], [ 2, %entry ]"])
def test_rejection_restores_observer(incoming):
    original = IndexedFunctionKernel.cfg_successor_id
    with pytest.raises(BackendUnavailable, match="phi-predecessors"):
        probe.measure(parallel_edges(incoming))
    assert IndexedFunctionKernel.cfg_successor_id is original
