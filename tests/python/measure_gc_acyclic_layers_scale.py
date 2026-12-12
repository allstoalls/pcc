"""Replay a historical issue 9 tracing-sweep binary from its original build.

The fused runtime no longer exports the tracing cohort API. Use the source
revision recorded in the investigation to produce a historical executable.
"""
import argparse
import itertools
import json
import os
from pathlib import Path
import random
import re
import statistics
import sys

from tests.python.process_timeout import run_process_group_timeout

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("out", type=Path)
parser.add_argument("--historical-binary", type=Path,
                    help="prebuilt tracing-sweep executable from the recorded issue 9 revision")
pairing = parser.add_mutually_exclusive_group()
pairing.add_argument("--weak-peer-base-binary", type=Path,
                     help="same probe linked before the parked-peer snapshot")
pairing.add_argument("--target-base-binary", type=Path,
                     help="same probe linked before the target-local directory")
pairing.add_argument("--callback-grid", action="store_true",
                     help="check and separately time sealed and public callback chains")
pairing.add_argument("--ready-base-binary", type=Path,
                     help="same callback probe linked before owner-only readiness notification")
parser.add_argument("--callback-binary", type=Path,
                    help="reuse a verified binary from this exact callback-grid source")
args = parser.parse_args()
if args.callback_binary is not None and (not args.callback_grid or args.historical_binary is not None):
    parser.error("--callback-binary is only valid with --callback-grid and no --historical-binary")
selected = args.historical_binary or args.callback_binary
if selected is None:
    parser.error("a prebuilt --historical-binary is required")
binary = selected.resolve(strict=True)
out = args.out.resolve()
out.mkdir(parents=True, exist_ok=True)
repo = Path.cwd()
if args.ready_base_binary is not None:
    base = args.ready_base_binary.resolve(strict=True)

    def ready_sample(arm, gc, n, peers):
        samples = []
        for _ in range(3):
            result = run_process_group_timeout(
                [str(arm), str(n), "0", "0", "2", "0", str(peers)], timeout=12,
                env=dict(os.environ, PCC_GC_BACKEND=str(gc),
                         PCC_GC_DEBT_THRESHOLD="1099511627776"),
            )
            pattern = (
                rf"weak=0 scans=0 n={n} live=0 del={n} reclaimed={n}"
                rf" full=0 windows={2*n} us=(\d+)\n"
                rf"events={'DW' * n} callbacks={n} public=0 cohort={n}\n"
            )
            match = re.fullmatch(pattern, result.stdout)
            assert result.returncode == 0 and not result.stderr and match is not None, (
                arm, gc, n, peers, result
            )
            samples.append(int(match[1]))
        return statistics.median(samples)

    for gc, n, peers in itertools.product((1, 3), (64, 256), (1, 4)):
        pairs = []
        control = []
        for i in range(5):
            first = ready_sample(base, gc, n, peers)
            if i % 2:
                c = ready_sample(binary, gc, n, peers)
                b = ready_sample(base, gc, n, peers)
            else:
                b = ready_sample(base, gc, n, peers)
                c = ready_sample(binary, gc, n, peers)
            pairs.append((b, c))
            control.append((first, ready_sample(base, gc, n, peers)))
        for label, samples in (("control", control), ("ab", pairs)):
            print(json.dumps({
                "case": [gc, n, peers, label], "pairs_us": samples,
                "wins": sum(b < a for a, b in samples),
                "median_ratio": statistics.median(b / a for a, b in samples),
            }), flush=True)
    raise SystemExit(0)

if args.callback_grid:
    oracle = repo / "tests/fixtures/native/constructor/acyclic_layers_scale_oracle.py"
    sizes = (4, 16, 64)
    expected = {}
    for n in sizes:
        reference = run_process_group_timeout([sys.executable, str(oracle), str(n)], timeout=12)
        assert reference.returncode == 0 and not reference.stderr, reference
        expected[n] = reference.stdout.strip()
    cases = [
        (gc, n, live, weak, public)
        for gc, n, (live, weak), public in itertools.product(
            (1, 3), sizes, ((0, 0), (16384, 0), (0, 16384)), (False, True)
        )
    ]
    times = {key: [] for key in cases}
    rng = random.Random(9070925)
    for _ in range(5):
        rng.shuffle(cases)
        for gc, n, live, weak, public in cases:
            result = run_process_group_timeout(
                [str(binary), str(n), str(live), str(weak), "2", str(int(public))],
                timeout=12, env=dict(os.environ, PCC_GC_BACKEND=str(gc),
                                     PCC_GC_DEBT_THRESHOLD="1099511627776"),
            )
            pattern = (
                rf"weak={weak} scans=0 n={n} live={live} del={n} reclaimed=(\d+)"
                rf" full=0 windows={-1 if public else 2 * n} us=(\d+)\n"
                rf"events={expected[n]} callbacks={n} public={int(public)} cohort=(\d+)\n"
            )
            match = re.fullmatch(pattern, result.stdout)
            assert result.returncode == 0 and not result.stderr and match is not None, (
                gc, n, live, weak, public, result
            )
            reclaimed, us, cohort = map(int, match.groups())
            assert (reclaimed >= n and cohort >= n) if public else (reclaimed == n and cohort == n)
            times[gc, n, live, weak, public].append(us)
    for key, samples in sorted(times.items()):
        gc, n, live, weak, public = key
        print(json.dumps({
            "gc": gc, "n": n, "live": live, "weak": weak, "public": public,
            "us": samples, "median_us": statistics.median(samples),
        }), flush=True)
    raise SystemExit(0)

base_binary = args.target_base_binary or args.weak_peer_base_binary
target_mode = args.target_base_binary is not None
if base_binary is not None:
    base = base_binary.resolve(strict=True)
    sizes = (4, 16, 64) if target_mode else (16, 64)
    cases = list(itertools.product((1, 3), sizes, (0, 4096, 16384)))
    records = {case: [] for case in cases}
    rng = random.Random(9070924)
    controls = []
    for trial in range(5):
        if target_mode:
            control_pair = []
            control_slots = (0, len(cases))
        else:
            control_slots = ()
        rng.shuffle(cases)
        for i in range(len(cases) + 1):
            if i in control_slots:
                # The exact identical parent arm brackets each trial.
                # It exposes host drift without changing collector or input.
                probe = run_process_group_timeout(
                    [str(base), "64", "0", "0", "1"], timeout=12,
                    env=dict(os.environ, PCC_GC_BACKEND="1",
                             PCC_GC_DEBT_THRESHOLD="1099511627776"),
                )
                prefix = "weak=0 scans=1 n=64 live=0 del=64 reclaimed=64 full=0 windows=64 "
                us = re.fullmatch(r"us=(\d+)\n", probe.stdout.removeprefix(prefix))
                assert probe.returncode == 0 and not probe.stderr and us is not None, probe
                control_pair.append(int(us.group(1)))
            if i == len(cases):
                break
            gc, n, weak = cases[i]
            arms = [("base", base), ("candidate", binary)]
            if (trial + i) % 2:
                arms.reverse()
            times = {}
            for arm, executable in arms:
                if target_mode:
                    scans = 1 if arm == "base" else 0
                else:
                    scans = 0 if weak == 0 else n if arm == "base" else 1
                expected = f"weak={weak} scans={scans} n={n} live=0 del={n} reclaimed={n} full=0 windows={n} "
                command = [str(executable), str(n), "0", str(weak)]
                if target_mode:
                    command.append("1")  # one rooted weakref for each dying candidate
                run = run_process_group_timeout(
                    command, timeout=12,
                    env=dict(os.environ, PCC_GC_BACKEND=str(gc),
                             PCC_GC_DEBT_THRESHOLD="1099511627776"),
                )
                us = re.fullmatch(r"us=(\d+)\n", run.stdout.removeprefix(expected))
                assert run.returncode == 0 and not run.stderr and us is not None, (gc, arm, run)
                times[arm] = int(us.group(1))
            records[gc, n, weak].append(times)
        if target_mode:
            controls.append(control_pair)
    if target_mode:
        print(json.dumps({
            "control": "identical parent GC1, n64, no unrelated weakrefs",
            "pairs_us": controls,
            "median_ratio": statistics.median(b / a for a, b in controls),
        }), flush=True)
    for (gc, n, weak), pairs in sorted(records.items()):
        print(json.dumps({
            "gc": gc, "n": n, "weak": weak, "pairs_us": pairs,
            "wins": sum(p["candidate"] < p["base"] for p in pairs),
            "median_ratio": statistics.median(p["candidate"] / p["base"] for p in pairs),
        }), flush=True)
    raise SystemExit(0)

grid = list(itertools.product((1, 3), (4, 16, 64), (0, 4096, 16384)))
cells = {cell: [] for cell in grid}
rng = random.Random(9070922)
for trial in range(5):
    rng.shuffle(grid)
    for backend, count, live in grid:
        run = run_process_group_timeout([str(binary), str(count), str(live)],
            timeout=8, env=dict(os.environ, PCC_GC_BACKEND=str(backend),
                                PCC_GC_DEBT_THRESHOLD="1099511627776"))
        print(f"g={backend} trial={trial} rc={run.returncode} {run.stdout.strip()} {run.stderr.strip()}",
              flush=True)
        expected = f"n={count} live={live} del={count} reclaimed={count} full=0"
        match = re.fullmatch(r"windows=(\d+) us=(\d+)\n", run.stdout[len(expected)+1:])
        assert run.returncode == 0 and run.stdout.startswith(expected) and match is not None, run
        cells[backend, count, live].append(tuple(map(int, match.groups())))
for key, runs in sorted(cells.items()):
    gc, n, live = key
    print(json.dumps({"gc": gc, "n": n, "live": live, "windows": [t[0] for t in runs],
                      "us": [t[1] for t in runs], "median_us": statistics.median(t[1] for t in runs)}))
