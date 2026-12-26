"""Compare one architecture round with a trusted ancestor without switching trees."""

from pathlib import Path
import runpy
import subprocess
import sys
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]


def _git(*args, stdout=subprocess.PIPE):
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, stdout=stdout, timeout=30,
    ).stdout


def _replay(directory, *args):
    # Ignore editable installs, site packages and PYTHONPATH. A broken import
    # or an interrupted process is never evidence of a failing contract.
    result = subprocess.run(
        [sys.executable, "-B", "-E", "-S", "-m", "tests.ir_evolution", *args],
        cwd=directory, capture_output=True, text=True, timeout=30,
    )
    rows = {}
    for line in result.stdout.splitlines():
        status, _, detail = line.partition(" ")
        if status in ("READY", "FAIL", "PASS"):
            name, _, message = detail.partition(" ")
            if not name or name in rows:
                raise ValueError(f"ambiguous baseline result {line!r}")
            rows[name] = (status, message)
    failed = any(status == "FAIL" for status, _ in rows.values())
    if not rows or result.returncode != int(failed):
        raise ValueError("baseline replay failed\n" + result.stderr + result.stdout)
    return rows


def check_round(base, name, cases):
    """The caller has already executed every current binding successfully."""
    revision = _git("rev-parse", "--verify", "--end-of-options", base + "^{commit}").decode().strip()
    _git("merge-base", "--is-ancestor", revision, "HEAD")
    bound = {case.name: case for case in cases if case.adapter is not None}
    with tempfile.TemporaryDirectory(prefix="pcc-ir-round-") as directory:
        root = Path(directory)
        with tempfile.TemporaryFile() as stream:
            _git("archive", revision, "--", "pcc", "tests/__init__.py",
                 "tests/ir_evolution.py", "tests/owned_ir_validation.py", stdout=stream)
            stream.seek(0)
            with tarfile.open(fileobj=stream) as archive:
                archive.extractall(root, filter="data")
        before = _replay(root, "--next")
        broken = [key for key, (state, _) in before.items() if state == "FAIL"]
        if broken and broken[0] != name:
            raise ValueError(f"repair {broken[0]} first")
        for key, (state, _) in before.items():
            if state != "READY" and key not in bound:
                raise ValueError(f"lost baseline binding {key}")
        if name not in before:
            raise ValueError(f"{name} was not eligible at {revision}")
        state, detail = before[name]
        owner = detail if state == "READY" else "pcc"
        changed = _git("diff", "--name-only", "-z", revision, "--", owner)
        if not any(path.endswith(b".py") for path in changed.split(b"\0")):
            raise ValueError(f"no implementation change under {owner} (stage new files first)")
        # The prewritten witness must still accept the candidate even if the
        # current tests changed. An adapter cannot replace its own contract.
        runner = root / "tests/ir_evolution.py"
        original = runpy.run_path(str(runner))["CASES"]
        current = {case.name for case in cases}
        for previous in original:
            if previous.name not in current:
                raise ValueError(f"lost baseline case {previous.name}")
            if previous.name == name or before.get(previous.name, ("", ""))[0] == "PASS":
                previous.check(bound[previous.name].adapter)
        if state == "PASS":
            # A newly discovered regression must fail on the old compiler
            # under the same strengthened check that passes in this tree.
            runner.write_bytes((ROOT / "tests/ir_evolution.py").read_bytes())
            state, detail = _replay(root, name)[name]
            if state != "FAIL":
                raise ValueError(f"{name} already passed at {revision}")
        if state == "FAIL":
            print("REPRODUCED", name, detail)
        print("ROUND", name, state, "-> PASS", revision)
