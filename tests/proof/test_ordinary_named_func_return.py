"""Exact source composition controls for the selected named FUNC return."""
from __future__ import annotations

import ast
from pathlib import Path

from pcc.proof import (
    extract_full_func_lexical_prefix as full,
    extract_func_lexical_return as lexical,
    extract_ordinary_func_tracking as tracking,
)


def test_named_return_only_substitutes_proved_prefix_and_tracking():
    proof = Path(lexical.__file__).parent
    lexical_source = (proof / "func_lexical_return_source.py").read_text()
    assert lexical_source == lexical.translate()
    assert (proof / "full_func_lexical_prefix_source.py").read_text() == full.translate()
    assert (proof / "ordinary_func_tracking_source.py").read_text() == tracking.translate()
    prior = tracking.one(ast.parse(lexical_source), "ordinary_named_return_with")
    actual = tracking.one(ast.parse((proof / "ordinary_named_func_return.py").read_text()),
                          "ordinary_full_named_return")

    # Mechanical substitution of the already checked full-header prefix
    # and actual tracking action. Every suffix guard, argument, and return
    # remains exactly the source-extracted named wrapper.
    prior.name = actual.name
    prior.args.args = [arg for arg in prior.args.args if arg.arg != "tracking"]

    class Substitute(ast.NodeTransformer):
        def visit_Name(self, node):
            if node.id == "actual_lexical_prefix":
                return ast.Name(id="actual_full_lexical_prefix", ctx=ast.Load())
            if node.id == "tracking":
                return ast.parse(
                    "lambda before:lambda obj:ordinary_positive_func_track(w,before,obj)",
                    mode="eval",
                ).body
            return node

    assert ast.dump(Substitute().visit(prior)) == ast.dump(actual)


def test_named_return_kernel_and_independent_certificate(tmp_path):
    import subprocess
    import sys

    proof = Path(lexical.__file__).parent
    path = proof / "ordinary_named_func_return.py"
    certificate = tmp_path / "named-return.certificate"
    checked = subprocess.run(
        [sys.executable, "-m", "pcc.proof", "export", str(certificate), str(path)],
        cwd=proof.parents[1], capture_output=True, text=True, timeout=600,
    )
    assert checked.returncode == 0, (checked.stdout, checked.stderr)
    assert certificate.is_file() and certificate.stat().st_size > 0
    rechecked = subprocess.run(
        [sys.executable, "-m", "pcc.proof.recheck", str(certificate)],
        cwd=proof.parents[1], capture_output=True, text=True, timeout=600,
    )
    assert rechecked.returncode == 0, (rechecked.stdout, rechecked.stderr)
