"""Execute a proved four-argument expression over repeated 256 x 256 grids."""
from __future__ import annotations

import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from pcc.ir import ir
from pcc.ir.structured.cpu import emit_expression
from pcc.ir.structured.interpreter import execute
from scripts import pcc_optimization_feedback as feedback
from scripts import pcc_optimization_plan as plan
from scripts import pcc_optimization_rules as proposals
from scripts import pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import require


SIZES = dict(zip(trials.METRICS["expression"], (16, 4, 1)))
GRID = 256 * 256
MASK = (1 << 64) - 1


def reference(fn, rounds):
    """Compute one period in the structured interpreter, independently of lowering."""
    require(sum(op.opcode == "arg" for op in fn.operations) == 4
            and fn.operations[fn.result].dtype == "i64", "expected four i64 inputs")
    require(type(rounds) is int and GRID <= rounds <= (1 << 31) and rounds % GRID == 0,
            "rounds must be a positive multiple of 65536, up to 2**31")
    period = sum(execute(fn, (4096 + row * 2048, column, 37, 8))
                 for row in range(256) for column in range(256))
    return {key: (period * (rounds // GRID) * scale) & MASK for key, scale in SIZES.items()}


def program(fn, count, answer):
    """Embed the expression in exactly the same loop in each arm."""
    i64, i32 = ir.IntType(64), ir.IntType(32)

    def c(n):
        return ir.Constant(i64, n if n < 1 << 63 else n - (1 << 64))

    module = ir.Module("grid")
    module.triple = plan.TARGET
    main = ir.Function(module, ir.FunctionType(i32, []), name="main")
    entry, loop, done = [main.append_basic_block(name) for name in ("entry", "loop", "done")]
    b = ir.IRBuilder(entry)
    b.branch(loop)
    b.position_at_end(loop)
    index = b.phi(i64)
    total = b.phi(i64)
    index.add_incoming(c(0), entry)
    total.add_incoming(c(0), entry)
    row = b.and_(b.lshr(index, c(8)), c(255))
    base = b.add(c(4096), b.mul(row, c(2048)))
    column = b.and_(index, c(255))
    value = emit_expression(fn, b, (base, column, c(37), c(8)))
    result = b.add(total, value)
    following = b.add(index, c(1))
    index.add_incoming(following, loop)
    total.add_incoming(result, loop)
    b.cbranch(b.icmp_unsigned("==", following, c(count)), done, loop)
    b.position_at_end(done)
    b.ret(b.zext(b.icmp_unsigned("!=", result, c(answer)), i32))
    return str(module)


def prepare(args, text, fn, rules, replay=None):
    require(sys.platform == "darwin" and platform.machine() == "arm64",
            "the checked image runner requires Darwin arm64")
    report, candidate = proposals.search(fn, rules, replay=replay)
    require(report["selected"] != 0, "no cheaper proved expression")
    answers = reference(fn, args.rounds)
    binaries, images, sizes = {}, {}, {}
    for arm in trials.ARMS:
        expression = candidate if arm == "trial" else fn
        images[arm], binaries[arm], sizes[arm] = {}, {}, {}
        for metric, scale in SIZES.items():
            source = program(expression, args.rounds * scale, answers[metric])
            size, image = plan._emit(source)
            sizes[arm][metric] = size
            images[arm][metric] = plan._sha(image)
            binaries[arm][metric] = image
    require(images["control"] == images["base"] and images["trial"] != images["base"],
            "independent control mismatch or unchanged candidate")
    inputs = dict(source_sha256=plan._sha(text.encode()), function=args.function,
                  search=report, arms=images, text_bytes=sizes, answers=answers,
                  runner=feedback.sources(__file__), target=plan.TARGET)
    return inputs, binaries


def replay(args, text, fn, rules, report):
    """Rebuild from the live source and response, never from recorded IR."""
    result = trials.audit(report)
    recorded = report["plan"]
    require(recorded["case"] == "expression" and recorded["rounds"] == args.rounds
            and recorded["pairs"] == args.pairs, "measurement settings changed")
    inputs, _ = prepare(args, text, fn, rules, recorded["search"])
    for key, value in inputs.items():
        feedback.check_replay(value, recorded[key], key)
    return result


def measure(args, text, fn, rules):
    trials.check_outer_lock()
    inputs, binaries = prepare(args, text, fn, rules)
    args.case, args.workers, args.factor, args.replay = "expression", 1, args.function, None
    return measure_images(args, inputs, binaries)


def measure_images(args, inputs, binaries):
    """Run self-checking images with the ordinary paired timing admission."""
    trials.check_outer_lock()
    with tempfile.TemporaryDirectory(prefix="pcc-tune-grid-") as tmp:
        paths = {}
        for arm, group in binaries.items():
            paths[arm] = {}
            for key, binary in group.items():
                path = Path(tmp) / (arm + "-" + key)
                path.write_bytes(binary)
                path.chmod(0o500)
                paths[arm][key] = path

        def identity():
            return dict(inputs, arms={arm: {k: trials.sha(p) for k, p in paths[arm].items()}
                                     for arm in trials.ARMS})

        require(identity() == inputs, "executable changed before measurement")

        def launch(arm, directory):
            row = dict(answers=inputs["answers"], images={}, exit_codes=[])
            start = trials.host.sample()
            for key, path in paths[arm].items():
                row["images"][key] = trials.sha(path)
                require(row["images"][key] == inputs["arms"][arm][key], "image changed")
                before = time.perf_counter_ns()
                completed = subprocess.run([str(path)], cwd=tmp, stdin=subprocess.DEVNULL,
                                           capture_output=True, timeout=15, check=True)
                row[key] = time.perf_counter_ns() - before
                row["exit_codes"].append(completed.returncode)
            return row, trials.host.window(start, trials.host.sample(), os.cpu_count())

        return trials.run(args, identity, launch)["result"]
