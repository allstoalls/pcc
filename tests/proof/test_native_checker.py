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
    "eqsat", "eqsat_call", "eqsat_map", "eqsat_tagged",
    "handover", "heap_safety", "induction", "integer", "linear", "lists", "numbers", "reachability",
    "ring", "root_slots", "sorting", "strings", "vectors",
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


#: The path theory: files to check, what they compute, and one that is wrong.
PATHS_SHOWN = ("none", "twice", "back_three", "there_and_back")
PATHS_WRONG = "from pcc.proof.paths.basics import Nat, Suc, Zero\n\n\ndef f(n: Nat) -> Nat:\n    return f(Suc(n))\n"


def build(tmp_path, name, module, archive):
    """The program ``python -m module`` compiled by pcc."""
    source = tmp_path / f"{name}.py"
    source.write_text(f"import sys\n\nfrom {module} import main\n\nsys.exit(main())\n", encoding="utf-8")
    binary = tmp_path / name
    done = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "-o", str(binary), str(source)],
        cwd=ROOT, capture_output=True, text=True, timeout=3600,
        env=dict(os.environ, PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(archive)),
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return str(binary)


def run(command, paths):
    done = subprocess.run(
        [*command, "check", *map(str, paths)], cwd=ROOT, capture_output=True, text=True, timeout=3600
    )
    return done.returncode, done.stdout, done.stderr


def test_compiled_checker(tmp_path, pcc_runtime_archive):
    binary = build(tmp_path, "checker", "pcc.proof.__main__", pcc_runtime_archive)
    host = [sys.executable, "-m", "pcc.proof"]
    accepted = [ROOT / "pcc" / "proof" / f"{name}.py" for name in LIBRARIES]
    native = run([binary], accepted)
    assert native[0] == 0, native[2]
    assert native == run(host, accepted)
    # Both write the same certificate, and the second checker accepts it.
    written = []
    for command, name in ((host, "host"), ([binary], "native")):
        certificate = tmp_path / f"{name}.proof"
        exported = subprocess.run(
            [*command, "export", str(certificate), *map(str, accepted)],
            cwd=ROOT, capture_output=True, text=True, timeout=3600,
        )
        assert exported.returncode == 0, exported.stderr
        written.append(certificate.read_text("utf-8"))
    assert written[0] == written[1]
    recheck(written[1].splitlines())
    for name, (text, words) in REJECTED.items():
        path = write_module(tmp_path, text, name)
        expected = run(host, [path])
        actual = run([binary], [path])
        assert expected[0] == 1 and words in expected[2], (name, expected)
        if name == "syntax":
            # The words of a SyntaxError belong to each Python implementation.
            assert actual[0] == 1 and actual[2].startswith(f"{path}:"), (name, actual)
        else:
            assert actual == expected, name


def test_compiled_optimizer_predicates(tmp_path, pcc_runtime_archive, monkeypatch):
    """Execute the checked definitions as a program, including rejection cases."""
    from tests.integration.pcc_native_e2e import compile_run_assert_no_libpython

    source = """\
from pcc.proof.eqsat import accepts, normal
from pcc.proof.eqsat_call import accepts as accepts_call, accepts_first
from pcc.proof.eqsat_map import lanes, threads
from pcc.proof.eqsat_tagged import accepts as accepts_mask
from pcc.proof.ring import At, Num, Plus, Times

def verify():
    k = (1 << 64) - 1
    x, y, z = At(0), At(1), At(2)
    before = Plus(Times(x, Plus(y, z)), Times(Num(k), Times(x, y)))
    after = Times(x, z)
    witness = normal(before, k)
    print(witness, accepts(before, after, witness, k), accepts(before, x, witness, k))
    print(accepts_call([0], [1], [2], [0, 1, 2], 257), accepts_call([0], [1], [2], [0, 2, 1], 257))
    print(accepts_first([], [0, 1], [2, 0, 1]), accepts_first([9], [0, 1], [2, 0, 1]))
    print(accepts_mask(5, 10), accepts_mask(5, 11), accepts_mask(1 << 62, 1 << 63))
    print(threads(33), lanes(Plus(x, Num(1)), [4294967295, 6]))

verify()
"""
    reference = subprocess.run(
        [sys.executable, "-c", source], cwd=ROOT, capture_output=True, text=True, timeout=30, check=True,
    )
    assert reference.stdout == "[(1, [0, 2])] True False\nTrue False\nTrue False\nTrue False False\n64 [0, 7]\n"
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    compile_run_assert_no_libpython(
        "pcc0", tmp_path, driver_src=source, expected_stdout=reference.stdout.rstrip("\n"),
        compile_site="", label="checked optimizer predicates",
    )


def test_compiled_path_checker(tmp_path, pcc_runtime_archive):
    native = [build(tmp_path, "paths", "pcc.proof.paths.__main__", pcc_runtime_archive)]
    host = [sys.executable, "-m", "pcc.proof.paths"]
    library = ROOT / "pcc" / "proof" / "paths"
    wrong = tmp_path / "wrong.py"
    wrong.write_text(PATHS_WRONG, encoding="utf-8")
    for code, arguments in (
        (0, ["check", str(library / "univalence.py"), str(library / "quotients.py")]),
        (0, ["show", str(library / "circle.py"), *PATHS_SHOWN]),
        (1, ["check", str(wrong)]),
    ):
        expected, actual = (
            subprocess.run([*command, *arguments], cwd=ROOT, capture_output=True, text=True, timeout=3600)
            for command in (host, native)
        )
        assert expected.returncode == code, expected.stderr
        assert (actual.returncode, actual.stdout, actual.stderr) == (code, expected.stdout, expected.stderr)
