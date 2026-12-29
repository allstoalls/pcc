"""Go's cross-platform raw collection identities are part of source CI."""
import runpy
from pathlib import Path

from pcc.driver import cli_go_program


ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "tests/go/test_go_cli_program.py"
PROGRAM_NAMES = (
    "divide-by-zero", "empty-main", "integer-extremes", "negative-shift", "println-values", "string-index",
)


def test_go_cli_runs_the_same_programs_on_every_host(monkeypatch):
    # Model the actual target selector, not a run on that host.
    for host in ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin", ""):
        monkeypatch.setattr(cli_go_program, "host_go_target", lambda: host)
        model = runpy.run_path(str(PROGRAM))
        assert model["PROGRAMS"]["negative-shift"] == (
            model["SIGNED_SHIFT"], 2, "8\npanic: runtime error: negative shift amount\n",
        )
        for function in ("test_owned_go_program_runs_with_go_output_semantics",
                         "test_owned_go_program_matches_the_go_reference"):
            marker = next(mark for mark in model[function].pytestmark if mark.name == "parametrize")
            assert marker.args == ("name", list(PROGRAM_NAMES))
