"""Go's cross-platform raw collection identities are part of source CI."""
import runpy
from pathlib import Path
from types import SimpleNamespace

from pcc.driver import cli_go_program
from tests.conftest import _pcc_gate_blocked_reason


ROOT = Path(__file__).resolve().parents[1]
PROGRAM = ROOT / "tests/go/test_go_cli_program.py"
PROGRAM_NAMES = (
    "divide-by-zero", "empty-main", "integer-extremes", "negative-shift", "println-values", "string-index",
)


def test_go_cli_collects_same_program_ids_and_gates_only_unsupported_panic(monkeypatch):
    # Model the actual target selector, not a Darwin execution. Raw IDs
    # must remain equal when an unsupported program case is deselected.
    for host, negative_available in (("x86_64-unknown-linux-gnu", True), ("arm64-apple-darwin", False), ("", False)):
        monkeypatch.setattr(cli_go_program, "host_go_target", lambda: host)
        model = runpy.run_path(str(PROGRAM))
        assert model["PROGRAMS"]["negative-shift"] == (
            model["SIGNED_SHIFT"], 2, "8\npanic: runtime error: negative shift amount\n",
        )
        for function in ("test_owned_go_program_runs_with_go_output_semantics",
                         "test_owned_go_program_matches_the_go_reference"):
            marker = next(mark for mark in model[function].pytestmark if mark.name == "parametrize")
            assert marker.args[0] == "name"
            names, selected = [], []
            for case in marker.args[1]:
                if isinstance(case, str):
                    name, marks = case, ()
                else:
                    name, marks = case.id, tuple(mark.mark for mark in case.marks)
                    assert case.values == (name,)
                names.append(name)
                if name == "negative-shift":
                    assert [mark.name for mark in marks] == ["pcc_gate"]
                else:
                    assert not marks
                item = SimpleNamespace(iter_markers=lambda name: (mark for mark in marks if mark.name == name))
                if _pcc_gate_blocked_reason(item) is None:
                    selected.append(name)
            assert tuple(names) == PROGRAM_NAMES
            assert tuple(selected) == tuple(name for name in PROGRAM_NAMES if name != "negative-shift" or negative_available)
        # Darwin's explicit negative frontier is still independently owned.
        diagnostic = model["test_dynamic_signed_shift_panic_stays_explicit_on_apple_arm64"]
        assert [mark.name for mark in diagnostic.pytestmark] == ["pcc_gate"]
        item = SimpleNamespace(iter_markers=lambda name: (
            mark for mark in diagnostic.pytestmark if mark.name == name
        ))
        assert (_pcc_gate_blocked_reason(item) is None) == host.endswith("apple-darwin")
