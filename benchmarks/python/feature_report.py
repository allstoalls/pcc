"""Show all ordinary Python workloads from one frozen feature_costs run."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from statistics import median

from benchmarks.python import feature_costs as costs


def observations(data, cases, settings, drivers):
    """Check the recorded medians and require a complete group at every size."""
    size, repeats, batches = (settings[k] for k in ("size", "repeats", "batches"))
    if min(size, repeats, batches) <= 0:
        raise ValueError("invalid settings")
    if set(data["compile"]) != set(drivers):
        raise ValueError("driver mismatch")
    for driver, build in data["compile"].items():
        command = build["command"]
        if ("--backend=self" not in command or "--no-cache" not in command
                or build["elapsed_ns"] <= 0
                or any("libpython" in lib.lower() for lib in build["libraries"])):
            raise ValueError(f"invalid build for {driver}")
    expected = {(name, scale * size) for name in cases for scale in costs.SCALES}
    rows = {}
    for item in data["results"]:
        key = item["feature"], item["count"]
        if key not in expected or key in rows or type(item["checksum"]) is not int:
            raise ValueError(f"invalid measurement for {key}")
        samples = item["samples_ns"]
        if set(samples) != {"cpython", *drivers}:
            raise ValueError(f"missing engine for {key}")
        checksums = item["checksums"]
        if set(checksums) != set(samples) or any(
            answers != [item["checksum"]] * (repeats + 1) for answers in checksums.values()
        ):
            raise ValueError(f"checksum mismatch for {key}")
        for values in samples.values():
            if len(values) != repeats or any(type(v) is not int or v <= 0 for v in values):
                raise ValueError(f"invalid samples for {key}")
        ns = {k: median(v) / (key[1] * batches) for k, v in samples.items()}
        ratios = {d: ns[d] / ns["cpython"] for d in drivers}
        if item["ns_per_iteration"] != ns or item["relative_time"] != ratios:
            raise ValueError(f"invalid summary for {key}")
        rows[key] = ns
    if rows.keys() != expected:
        raise ValueError("missing case or scale")
    return rows


def collect(reports, registry):
    first = reports[0]
    settings = first["settings"]
    inputs = first["inputs"]
    drivers = sorted(inputs["drivers"])
    if not drivers or not set(drivers) <= {"pcc0", "pcc1"}:
        raise ValueError("unknown driver")
    identities = [inputs[k] for k in ("suite", "source", "runtime", "cpython")]
    for digest in [*identities, *inputs["drivers"].values()]:
        if not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError("missing SHA-256 identity")
    rows, builds, failed = {}, {}, set()
    for report in reports:
        if report["schema"] != "pcc.python-feature-costs.v1" or any(
            report[k] != first[k] for k in ("settings", "inputs", "python", "platform")
        ):
            raise ValueError("different engines, settings or inputs")
        groups = report["groups"]
        failure = report.get("failure", {}).get("group")
        if failure:
            if failure in groups or failure in failed or failure in builds or failure not in registry:
                raise ValueError(f"invalid failed group {failure}")
            failed.add(failure)
        for group, data in groups.items():
            if group in builds or group in failed or group not in registry:
                raise ValueError(f"duplicate or unknown group {group}")
            if not {inputs["runtime"], inputs["cpython"]} <= set(data["inputs"].values()):
                raise ValueError("runtime or reference changed")
            for driver, build in data["compile"].items():
                if data["inputs"][build["command"][0]] != inputs["drivers"][driver]:
                    raise ValueError("compiler changed")
            rows.update(observations(data, registry[group], settings, drivers))
            builds[group] = data["compile"]
    return rows, builds, failed


def native_slowdowns(rows, sizes):
    """Rank pcc1 output by the largest size, then list small-only misses.

    Ratios use the unrounded medians. An exact tie is neither a win nor a
    slowdown. A case appears once, even when all three sizes are slower.
    """
    large, small = [], []
    for name, count in rows:
        if count != sizes[-1]:
            continue
        ratios = tuple(rows[name, n]["pcc1"] / rows[name, n]["cpython"] for n in sizes)
        if ratios[-1] > 1:
            large.append((name, ratios))
        elif max(ratios) > 1:
            small.append((name, ratios))
    large.sort(key=lambda item: (-item[1][-1], item[0]))
    small.sort(key=lambda item: (-max(item[1]), item[0]))
    return large, small


def _native_ranking(rows, sizes):
    large, small = native_slowdowns(rows, sizes)
    yield ""
    yield "## Slower pcc1 programs"
    yield ""
    yield (f"Both time columns and the difference are ns per iteration at {sizes[-1]}. "
           "Only the first table is ranked by that size. Small differences may be noise.")
    for label, entries in ((f"Slower at {sizes[-1]}", large),
                           ("Slower only at smaller sizes, ranked by peak ratio", small)):
        yield ""
        yield f"### {label} ({len(entries)})"
        if entries:
            yield ""
            yield " | ".join(["Rank", "Case", *(f"Ratio at {n}" for n in reversed(sizes)),
                              "pcc1 ns", "CPython ns", "Extra ns"])
            yield " | ".join(["---:", "---", *["---:"] * (len(sizes) + 3)])
        for rank, (name, ratios) in enumerate(entries, 1):
            sample = rows[name, sizes[-1]]
            native, reference = sample["pcc1"], sample["cpython"]
            yield " | ".join([str(rank), f"`{name}`", *(f"{r:.4f}" for r in reversed(ratios)),
                              f"{native:.2f}", f"{reference:.2f}", f"{native-reference:+.2f}"])


def render(reports, registry):
    rows, builds, failed = collect(reports, registry)
    report = reports[0]
    inputs, settings = report["inputs"], report["settings"]
    drivers = sorted(inputs["drivers"])
    sizes = [settings["size"] * scale for scale in costs.SCALES]
    checked = len(rows) // len(sizes)
    total = sum(map(len, registry.values()))
    lines = [
        "# Native Python execution compared with CPython",
        "",
        f"{report['platform']} {inputs['machine']}, CPython {report['python'].split()[0]}. "
        f"{settings['repeats']} measured rounds of {settings['batches']} batches after warmup.",
        f"{checked} of {total} cases matched at every size. "
        f"{len(failed)} groups failed. {len(registry) - len(failed) - len(builds)} groups were unmeasured.",
        "",
        "PCC emits self-backed programs. pcc0 runs the compiler on CPython. "
        "pcc1 runs the native compiler. The ratios below divide native loop time by CPython loop time. "
        "Smaller is faster. These medians locate bottlenecks. Use separate controlled trials for changes.",
        "",
    ]
    summary = Counter()
    table = []
    for group, names in registry.items():
        for name in names:
            if group not in builds:
                status = "group failed" if group in failed else "unmeasured"
                cells = [status] + ["—"] * len(drivers)
            else:
                series = [rows[name, size] for size in sizes]
                cells = [f"{series[-1]['cpython']:.2f}"]
                for driver in drivers:
                    ratios = [sample[driver] / sample["cpython"] for sample in series]
                    summary[driver] += int(max(ratios) < 1)
                    cells.append(" / ".join(f"{ratio:.3f}" for ratio in ratios))
            table.append(" | ".join([group, f"`{name}`", *cells]))
    for driver in drivers:
        lines.append(f"- {driver} had a lower median at all three sizes in "
                     f"{summary[driver]} of {checked} measured cases.")
    if "pcc1" in drivers:
        lines.extend(_native_ranking(rows, sizes))
    lines.extend(["", "## Execution", "",
                  " | ".join(["Group", "Case", f"CPython ns at {sizes[-1]}",
                              *(f"{d} at {' / '.join(map(str, sizes))}" for d in drivers)]),
                  " | ".join(["---", "---", "---:", *["---:" for _ in drivers]]), *table,
                  "", "## Compilation", "", "Cold compile wall time in seconds, separate from execution.", "",
                  " | ".join(["Group", *drivers]), " | ".join(["---", *["---:" for _ in drivers]])])
    for group, build in sorted(builds.items()):
        lines.append(" | ".join([group, *(f"{build[d]['elapsed_ns'] / 1e9:.3f}" for d in drivers)]))
    lines.extend(["", "## SHA-256 inputs", ""])
    for key in ("suite", "source", "runtime", "cpython"):
        lines.append(f"- {key} `{inputs[key]}`")
    if "pcc1" in drivers:
        lines.append(f"- pcc1 `{inputs['drivers']['pcc1']}`")
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    print(render([json.loads(path.read_bytes()) for path in args.reports], costs.groups()), end="")


if __name__ == "__main__":
    main()
