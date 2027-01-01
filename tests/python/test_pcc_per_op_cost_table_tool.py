"""Contract for scripts/pcc_per_op_cost_table.py's parsing and differencing.

No compile or run: the tool's value is the (2N - N) / N differencing that
cancels process startup, and a parser that reads ``/usr/bin/time -lp``.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "scripts" / "pcc_per_op_cost_table.py"


def _load():
    spec = importlib.util.spec_from_file_location("pcc_per_op_cost_table_test", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


SAMPLE = """real 1.50
user 1.40
sys 0.05
      123456789  maximum resident set size
    31070072760  instructions retired
     9784522640  cycles elapsed
"""


def test_parse_time_lp_reads_instructions_wall_and_rss():
    tool = _load()
    m = tool.parse_time_lp(SAMPLE)
    assert m["real_s"] == 1.5
    assert m["instructions"] == 31070072760
    assert m["max_rss"] == 123456789


def test_per_op_differencing_cancels_fixed_cost():
    tool = _load()
    n = 1_000_000
    fixed = {"instructions": 5e9, "real_s": 0.2}
    m_n = {"instructions": fixed["instructions"] + 300 * n, "real_s": fixed["real_s"] + 100e-9 * n}
    m_2n = {"instructions": fixed["instructions"] + 300 * 2 * n, "real_s": fixed["real_s"] + 100e-9 * 2 * n}
    r = tool.per_op(m_n, m_2n, n)
    assert abs(r["instr_per_op"] - 300) < 1e-6
    assert abs(r["ns_per_op"] - 100) < 1e-3


def test_every_benchmark_is_a_typed_main_program():
    tool = _load()
    assert len(tool.BENCHMARKS) >= 15
    for name, body in tool.BENCHMARKS.items():
        assert "def main() -> None:" in body, name
        assert "N" in body, name
        assert "print(" in body, name


def test_statement_programs_run_each_statement():
    import contextlib
    import io
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import per_op_statements as table
    finally:
        sys.path.pop(0)
    for group, statements in table.STATEMENTS.items():
        source = table.program(group).replace("main(sys.argv[1], int(sys.argv[2]))", "")
        names = {"__name__": "statements"}
        exec(compile(source, group, "exec"), names)
        for name in statements:
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                names["main"](name, 2)
            assert output.getvalue().startswith(name + " ")


def test_statement_costs_leave_out_the_loop_and_rank_by_cycles(monkeypatch):
    tool = _load()
    costs = {("a", "nothing"): 10, ("b", "nothing"): 50, ("a", "x"): 110, ("b", "x"): 100, ("a", "y"): 30, ("b", "y"): 70}

    def run(command, env, timeout):
        arm, name, count = command
        each = costs[arm, name]
        return {"instructions": 1e6 + each * int(count), "cycles": 1e5 + each * int(count), "max_rss": 5e6}, name

    monkeypatch.setattr(tool, "_run_timed", run)
    rows = tool.measure_statements(["y", "x"], {"pcc": ["a"], "cpython": ["b"]}, 1e6, 2)
    assert [(row["op"], row["cycles"]) for row in rows] == [("x", (100, 50, 2.0)), ("y", (20, 20, 1.0))]
    assert "DIFFERS" not in tool.render_statements(rows)
