"""The proof checker compiled by pcc reaches CPython's verdicts.

The compiled program is the same source: ``pcc.proof`` with pcc's own
``ast``. To give it the whole corpus, build it once and name it in
``PCC_PROOF_NATIVE_CHECKER``; every accept and reject case then runs in both.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from pcc.proof.recheck import recheck
from tests.proof.support import write_module

ROOT = Path(__file__).resolve().parents[2]
LIBRARIES = (
    "arithmetic", "bounded_loop", "candidate_revalidation", "collection", "collector_verdict",
    "handover", "heap_safety", "integer", "linear", "reachability", "root_slots", "vectors",
)
# name -> (source, words of the expected error)
REJECTED = {
    "false_equation": ("def wrong(n: Nat) -> Eq[n, n + 1]:\n    return Refl()\n", "is required"),
    "endless": (
        "def f(n: Nat) -> Empty:\n    return g(n)\n\n\ndef g(n: Nat) -> Empty:\n    return f(n)\n",
        "not structurally decreasing",
    ),
    "captured": (
        "def late(p: Nat) -> Nat:\n"
        "    match p:\n"
        "        case n:\n"
        "            get: Fn[Nat, Nat] = lambda _: n\n"
        "            match 5 + p:\n"
        "                case n:\n"
        "                    return get(0)\n",
        "a lambda above refers to n",
    ),
    "unknown_name": ("def f(n: Nat) -> Nat:\n    return m\n", "m is not defined"),
    "syntax": ("def f(n: Nat) -> Nat\n    return n\n", "not valid Python"),
}


def run(command, paths):
    done = subprocess.run(
        [*command, "check", *map(str, paths)], cwd=ROOT, capture_output=True, text=True, timeout=300
    )
    return done.returncode, done.stdout, done.stderr


def test_compiled_checker(tmp_path, pcc_runtime_archive):
    source = tmp_path / "checker.py"
    source.write_text("import sys\n\nfrom pcc.proof.__main__ import main\n\nsys.exit(main())\n", encoding="utf-8")
    binary = tmp_path / "checker"
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "-o", str(binary), str(source)],
        cwd=ROOT, capture_output=True, text=True, timeout=600,
        env=dict(os.environ, PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive)),
    )
    assert build.returncode == 0, build.stdout + build.stderr
    host = [sys.executable, "-m", "pcc.proof"]
    accepted = [ROOT / "pcc" / "proof" / f"{name}.py" for name in LIBRARIES]
    native = run([str(binary)], accepted)
    assert native[0] == 0, native[2]
    assert native == run(host, accepted)
    # Both write the same certificate, and the second checker accepts it.
    written = []
    for command, name in ((host, "host"), ([str(binary)], "native")):
        certificate = tmp_path / f"{name}.proof"
        exported = subprocess.run(
            [*command, "export", str(certificate), *map(str, accepted)],
            cwd=ROOT, capture_output=True, text=True, timeout=300,
        )
        assert exported.returncode == 0, exported.stderr
        written.append(certificate.read_text("utf-8"))
    assert written[0] == written[1]
    recheck(written[1].splitlines())
    for name, (text, words) in REJECTED.items():
        path = write_module(tmp_path, text, name)
        expected = run(host, [path])
        actual = run([str(binary)], [path])
        assert expected[0] == 1 and words in expected[2], (name, expected)
        if name == "syntax":
            # The words of a SyntaxError belong to each Python implementation.
            assert actual[0] == 1 and actual[2].startswith(f"{path}:"), (name, actual)
        else:
            assert actual == expected, name
