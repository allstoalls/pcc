"""Real Rust is accepted, or stops at a gap that names what is missing.

The pinned upstream crates compile with rustc, so a diagnostic that calls one
of their files a source error is a parser defect. Two other outcomes say what
the caller has to supply: compile-time configuration, or the crate that defines
a macro.
"""
from pathlib import Path
import re

import pytest

from pcc.frontends.rust import RustError
from pcc.frontends.rust.syntax import Parser
from scripts.ci_source_frontier_support import diagnostic_status

ROOT = Path(__file__).resolve().parents[2]
CRATES = ("projects/datasketches-rust-0.6.0", "projects/fallible-streaming-iterator-0.1.9", "projects/uv-0.13.7")
CONFIGURATION = ("needs cfg(debug_assertions)", "requires an explicit compile-time environment")
MACRO = re.compile(r"cannot find macro `(\w+)` in this scope")


def outcome(path):
    source = path.read_text(encoding="utf-8")
    try:
        Parser(source, source_path=str(path), edition=2021).parse()
    except RustError as error:
        message = str(error)
        macro = MACRO.search(message)
        if diagnostic_status(error) == "UNSUPPORTED" or any(text in message for text in CONFIGURATION):
            return "gap", message
        # A macro of another crate arrives through a glob or named import.
        if macro is not None and re.search(r"^use \w+(::\w+)*::(\*|" + macro[1] + ");", source, re.M):
            return "external macro", message
        return "source error", message
    return "accepted", ""


@pytest.mark.parametrize("crate", CRATES)
def test_upstream_crate_has_no_syntax_errors(crate):
    paths = sorted((ROOT / crate).rglob("*.rs"))
    assert paths
    results = [outcome(path) for path in paths]
    assert [message for kind, message in results if kind == "source error"] == []
