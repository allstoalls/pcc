"""Same-input native comparisons for consecutive Tune policy generations."""

from __future__ import annotations

import os
from statistics import median

from benchmarks import bench_pcc_tune_policy as compiler
from benchmarks import bench_pcc_user as user
from scripts import pcc_optimization_plan as plan
from scripts import pcc_optimization_trials as trials, worthwhile
from scripts.pcc_optimization_opportunities import require
from . import campaign, corpus, native

PAIRS = 5
ITERATIONS = 65536
SCALES = dict(zip(trials.METRICS["expression"], (16, 4, 1), strict=True))
LARGEST = next(iter(SCALES))
METRICS = ("instructions", "elapsed_ns", "max_rss_bytes")
CPU_PERCENT = 130
RSS_PERCENT = 120


def build(cases, outputs):
    """Build the independent control from IR, including assembly and link."""
    records, binaries = {}, {}
    for arm in trials.ARMS:
        expressions = outputs["learned" if arm == "trial" else "fixed"]
        records[arm], binaries[arm] = {}, {}
        for key, scale in SCALES.items():
            text = native.program(cases, expressions, ITERATIONS * scale)
            size, image = plan._emit(text)
            records[arm][key] = dict(text_bytes=size, sha256=plan._sha(image),
                                     ir_sha256=plan._sha(text.encode()))
            binaries[arm][key] = image
    require(records["base"] == records["control"], "independent control mismatch")
    return records, binaries


def _collect(root, images, binaries):
    root.mkdir()
    samples = {}
    for key in SCALES:
        directory = root / key
        directory.mkdir()
        for arm in trials.ARMS:
            path = directory / arm
            path.write_bytes(binaries[arm][key])
            path.chmod(0o500)
        samples[key] = []
        for i in range(-1, PAIRS):
            order = trials.order("expression", i)
            rows = {}
            start = trials.host.sample()
            for arm in order:
                path = directory / arm
                require(trials.sha(path) == images[arm][key]["sha256"], "image changed")
                data, output = user.measure([str(path)], {"PATH": os.defpath},
                                            directory, f"pair-{i}-{arm}", 30)
                require(not any(output), "unexpected output")
                rows[arm] = {name: data[name] for name in METRICS}
            load = trials.host.window(start, trials.host.sample(), os.cpu_count())
            samples[key].append(dict(order=order, rows=rows, load=load))
    return samples


def _profile(folder, cases, codes, number):
    """Include two cold compiler processes, outside the learning and oracle time."""
    iterations = ITERATIONS * SCALES[LARGEST]
    totals = [sum(c.answers[:len(corpus.VECTORS)]) * (iterations // len(corpus.VECTORS))
              for c in cases]
    samples = {}
    for arm in (("base", "trial") if number % 2 else ("trial", "base")):
        job = folder / f"{arm}.json"
        campaign.save(job, dict(rank=codes[arm], sources=[c.source for c in cases],
                                totals=totals, iterations=iterations))
        samples[arm] = compiler._sample(job, "learned", folder / ("compile-" + arm))
    return samples


def summarize(samples):
    """Only the instruction series participates in the controlled count test."""
    require(set(samples) == set(SCALES), "incomplete scale set")
    summary = {}
    for key, group in samples.items():
        require(len(group) == PAIRS + 1, "expected a warmup and five pairs")
        for i, entry in enumerate(group, -1):
            rows = entry["rows"]
            require(entry["order"] == trials.order("expression", i)
                    and set(rows) == set(trials.ARMS), "bad launch order")
            for row in rows.values():
                require(set(row) == set(METRICS)
                        and all(type(v) is int and v > 0 for v in row.values()), "invalid sample")
        accepted = [e["rows"] for e in group[1:]]
        score = trials._score(accepted, "instructions")
        diagnostics = {arm: dict(elapsed_ns=median(r[arm]["elapsed_ns"] for r in accepted),
                                 max_rss_bytes=max(r[arm]["max_rss_bytes"] for r in accepted))
                       for arm in trials.ARMS}
        summary[key] = dict(instructions=score, diagnostic=diagnostics)
    return summary


def decide(cost_delta, images, profiles, summary):
    """Resolve every veto independently. Never let identical code win from noise."""
    for arm in ("base", "trial"):
        sample = profiles[arm]
        require(sample["image"] == images[arm][LARGEST], "compiled another executable")
        for field in ("cpu_ns", "elapsed_ns", "tree_rss_bytes"):
            require(type(sample[field]) is int and sample[field] > 0, "invalid compiler cost")
    base, trial = profiles["base"], profiles["trial"]
    failed = []
    if images["base"] == images["trial"]:
        failed.append("same_images")
    if cost_delta >= 0:
        failed.append("no_loop_gain")
    count = summary[LARGEST]["instructions"]
    if count["verdict"] != "gain":
        failed.append("no_resolved_count_gain")
    elif not worthwhile.reaches(count["base"], count["trial"], worthwhile.COUNT_PCT):
        failed.append("count_gain_below_minimum")
    if any(s["instructions"]["verdict"] == "loss" for s in summary.values()):
        failed.append("count_regression")
    if any(images["trial"][k]["text_bytes"] > images["base"][k]["text_bytes"] for k in SCALES):
        failed.append("larger_code")
    if 100 * trial["cpu_ns"] > CPU_PERCENT * base["cpu_ns"]:
        failed.append("compile_cpu_budget")
    if 100 * trial["tree_rss_bytes"] > RSS_PERCENT * base["tree_rss_bytes"]:
        failed.append("compile_memory_budget")
    return failed


def assess(folder, number, cases, outputs, codes, scorers, cost_delta, prior=None):
    """Rebuild every image on replay. Never trust the stored choice or launch a saved binary."""
    images, binaries = build(cases, outputs)
    ranks = {}
    for arm in ("base", "trial"):
        ranks[arm], image = native.scorer_image({"blind": (cases, outputs)}, scorers[arm])
        if prior is None:
            plan._execute(image)
    if prior is None:
        profiles = _profile(folder, cases, codes, number)
        samples = _collect(folder / "native", images, binaries)
    else:
        profiles, samples = prior["profiles"], prior["samples"]
    summary = summarize(samples)
    veto = decide(cost_delta, images, profiles, summary)
    return dict(images=images, ranks=ranks, profiles=profiles, samples=samples,
                summary=summary, veto=veto)
