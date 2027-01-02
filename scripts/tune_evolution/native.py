"""Measure standalone native batches with PCC's assembler and linker on Darwin arm64."""

from __future__ import annotations

import json
import os
import platform
import sys

from benchmarks import bench_pcc_user as user
from pcc.backend.target_objects import emit_indexed_assembly
from pcc.ir import ir
from pcc.ir.structured.cpu import emit_expression
from scripts import paired_verdict
from scripts import pcc_optimization_plan as plan
from scripts import pcc_optimization_trials as trials, worthwhile
from scripts.pcc_optimization_opportunities import require
from .corpus import MASK, VECTORS
from .engine import FEATURES, plan as factor, score


def scorer_image(cohorts, scorer):
    """Execute rank on every distinct feature vector reached during inference."""
    vectors = set()
    for programs, _ in cohorts.values():
        for case in programs:
            _, decisions = factor(case.state, scorer)
            for step in decisions["trace"]:
                vectors.update(features for _, features, _ in step["options"])
    require(vectors, "no live decisions to exercise")
    module = ir.Module("decision")
    module.triple = plan.TARGET
    i64, i32 = ir.IntType(64), ir.IntType(32)
    rank = ir.Function(module, ir.FunctionType(i64, [i64] * len(FEATURES)), name="rank")
    b = ir.IRBuilder(rank.append_basic_block("entry"))
    b.ret(emit_expression(scorer, b, rank.args))
    main = ir.Function(module, ir.FunctionType(i32, []), name="main")
    b = ir.IRBuilder(main.append_basic_block("entry"))
    errors = ir.Constant(i32, 0)
    for vector in sorted(vectors):
        value = b.call(rank, [ir.Constant(i64, n) for n in vector])
        failed = b.icmp_unsigned("!=", value, ir.Constant(i64, score(scorer, vector)))
        errors = b.or_(errors, b.zext(failed, i32))
    b.ret(errors)
    size, image = plan._emit(str(module))
    return dict(vectors=len(vectors), sha256=plan._sha(image), text_bytes=size), image


ARMS = ("stock", "fixed", "learned", "stock_control", "fixed_control")
SCALES = (1, 4, 16)


def program(cases, expressions, count):
    """Each function runs independently and compares its own sum to CPython."""
    require(count > 0 and count % len(VECTORS) == 0, "need whole periods")
    totals = (sum(case.answers[:len(VECTORS)]) * (count // len(VECTORS)) for case in cases)
    return _module(totals, expressions, count)


def _module(totals, expressions, count):
    mod = ir.Module("cohort")
    mod.triple = plan.TARGET
    i64, i32 = ir.IntType(64), ir.IntType(32)

    def c(value):
        value &= MASK
        return ir.Constant(i64, value if value < 1 << 63 else value - (1 << 64))

    kernels = []
    for n, (expected, expr) in enumerate(zip(totals, expressions, strict=True)):
        fn = ir.Function(mod, ir.FunctionType(i32, []), name=f"work_{n}")
        kernels.append(fn)
        entry, loop, done = [fn.append_basic_block(s) for s in ("entry", "loop", "done")]
        b = ir.IRBuilder(entry)
        b.branch(loop)
        b.position_at_end(loop)
        idx, total = b.phi(i64), b.phi(i64)
        idx.add_incoming(c(0), entry)
        total.add_incoming(c(0), entry)
        values = (b.sub(b.and_(idx, c(255)), c(128)),
                  b.sub(b.and_(b.mul(idx, c(3)), c(127)), c(63)),
                  b.sub(b.and_(b.lshr(idx, c(2)), c(15)), c(8)),
                  b.sub(b.and_(b.mul(idx, c(7)), c(31)), c(15)))
        answer = b.add(total, emit_expression(expr, b, values))
        step = b.add(idx, c(1))
        idx.add_incoming(step, loop)
        total.add_incoming(answer, loop)
        b.cbranch(b.icmp_unsigned("==", step, c(count)), done, loop)
        b.position_at_end(done)
        b.ret(b.zext(b.icmp_unsigned("!=", answer, c(expected)), i32))
    main = ir.Function(mod, ir.FunctionType(i32, []), name="main")
    b = ir.IRBuilder(main.append_basic_block("entry"))
    errors = ir.Constant(i32, 0)
    for fn in kernels:
        errors = b.or_(errors, b.call(fn, ()))
    b.ret(errors)
    return str(mod)


def _hot_length(assembly):
    """Count the straight-line path up to and including one taken backedge."""
    lines = [line.strip() for line in assembly.splitlines() if line.strip()]
    start, end = "L_work_0_loop:", "L_work_0_done:"
    require(lines.count(start) == lines.count(end) == 1, "missing or ambiguous loop")
    body = lines[lines.index(start) + 1:lines.index(end)]
    require(len(body) > 2 and body[-2:] == ["b.eq L_work_0_done", "b L_work_0_loop"],
            "unexpected loop exit")
    for line in body[:-2]:
        op = line.split()[0]
        require(":" not in line and not op.startswith((".", "b.", "cb", "tb"))
                and op not in {"b", "br", "blr", "bl", "ret", "brk", "svc", "hlt"},
                "unexpected loop control flow")
    return len(body)


def loop_work(fn):
    """Score the emitted code without executing it or consulting expected answers."""
    module = plan.parse_self_backend_module(_module([0], [fn], 32768))
    plan.verify_parsed_module(module)
    return _hot_length(emit_indexed_assembly(module, optimize=True))


def build(cohorts, iterations):
    require(sys.platform == "darwin" and platform.machine() == "arm64", "requires Darwin arm64")
    require(type(iterations) is int and 256 <= iterations <= 1 << 23, "invalid batch size")
    records, binaries = {}, {}
    for label, (cases, outputs) in cohorts.items():
        require(cases and all(case.state.target == plan.TARGET for case in cases),
                "missing inputs or wrong target")
        for size in SCALES:
            key = f"{label}-{size}"
            records[key], binaries[key] = {}, {}
            for arm in ARMS:
                # Independent lowering and linking, even for each control.
                expressions = outputs[arm.removesuffix("_control")]
                source = program(cases, expressions, iterations * size)
                text_bytes, image = plan._emit(source)
                records[key][arm] = dict(text_bytes=text_bytes, sha256=plan._sha(image),
                                         ir_sha256=plan._sha(source.encode()))
                binaries[key][arm] = image
            for base in ("stock", "fixed"):
                require(records[key][base] == records[key][base + "_control"], "control mismatch")
    return records, binaries


def order(pair):
    # Reverse each pair and rotate each baseline's position.
    arms = list(ARMS)
    k = (pair // 2) % len(arms)
    arms = arms[k:] + arms[:k]
    return arms if pair % 2 == 0 else arms[::-1]


def collect(directory, binaries, pairs):
    directory.mkdir()
    samples = {}
    for key, images in binaries.items():
        root = (directory / key).resolve()
        root.mkdir()
        for arm, image in images.items():
            (root / arm).write_bytes(image)
            (root / arm).chmod(0o500)
        samples[key] = []
        for pair in range(-1, pairs):
            row = {}
            for arm in order(pair):
                path = root / arm
                require(trials.sha(path) == plan._sha(images[arm]), "measured image changed")
                metrics, output = user.measure([str(path)], {"PATH": os.defpath}, root,
                                               f"pair-{pair}-{arm}", 30)
                require(not any(output), "unexpected native output")
                row[arm] = metrics["instructions"]
            samples[key].append(dict(order=order(pair), counts=row))
    return samples


def verdict(samples, pairs, policy=paired_verdict.POLICY):
    expected = {f"{label}-{k}" for label in ("training", "holdout") for k in SCALES}
    require(type(pairs) is int and pairs >= 5 and set(samples) == expected, "missing experiment")
    comparisons = {}
    for key, rows in samples.items():
        require(len(rows) == pairs + 1, "incomplete pairs")
        for pair, sample in enumerate(rows, -1):
            numbers = sample["counts"]
            require(sample["order"] == order(pair) and set(numbers) == set(ARMS)
                    and all(type(v) is int and v > 0 for v in numbers.values()),
                    "bad order or instruction count")
        comparisons[key] = {}
        for base in ("stock", "fixed"):
            values = [dict(base=dict(n=s[base]), trial=dict(n=s["learned"]),
                           control=dict(n=s[base + "_control"])) for s in
                      (row["counts"] for row in rows[1:])]
            comparisons[key][base] = trials._score(values, "n", policy)
    # Count improvements alone never qualify wall time or update the compiler.
    minimum = worthwhile.COUNT_PCT if policy != paired_verdict.WORST_PAIR else 0
    largest = [comparisons[f"{label}-16"][base]
               for label in ("training", "holdout") for base in ("stock", "fixed")]
    passed = all(score["verdict"] == "gain" and worthwhile.reaches(score["base"], score["trial"], minimum)
                 for score in largest)
    passed = passed and not any(v["verdict"] == "loss"
                                for checks in comparisons.values() for v in checks.values())
    return dict(instruction_transfer=passed, comparisons=comparisons)


def run(args, cohorts):
    from .campaign import frozen

    require(5 <= args.pairs <= 31, "expected five to 31 pairs")
    _, scorer = frozen(args.folder, args.seal)
    policy, executable = scorer_image(cohorts, scorer)
    records, binaries = build(cohorts, args.iterations)
    folder = args.folder
    path = folder / "counts.json"
    prior = json.loads(path.read_bytes()) if args.action_name == "audit" else None
    if prior is None:
        plan._execute(executable)
    samples = prior["samples"] if prior is not None else collect(folder / "native", binaries, args.pairs)
    rules = paired_verdict.POLICY if prior is None else paired_verdict.policy_of(prior)
    result = verdict(samples, args.pairs, rules)
    evidence = dict(schema="pcc.optimizer.counts.v2", seal=args.seal, pairs=args.pairs,
                    holdout=trials.sha(folder / "holdout.json"), images=records,
                    iterations=args.iterations, samples=samples, scorer=policy, driver=trials.sha(user.__file__),
                    host=platform.platform())
    if rules != paired_verdict.WORST_PAIR:
        evidence["verdict_policy"] = rules
    report = dict(**evidence, result=result, evidence_sha256=trials.digest(evidence))
    if prior is not None:
        require(trials.canonical(report) == trials.canonical(prior), "native receipt differs")
    else:
        trials._save(path, report)
    return result
