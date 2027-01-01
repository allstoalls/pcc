"""PCC Tune proposals for bounded, straight-line, fixed-width arithmetic.

Only the explicitly supplied workload runs as Python when profiling. Model
responses are data. Neither a response nor a replay file can name code to run.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import re
import runpy
import sys

from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.structured_projection import ProjectionError, project_module_function
from pcc.frontends.python.type_infer import infer_module
from pcc.ir.eqsat.certificate import admitted, certificate, check
from pcc.ir.eqsat.cost import arithmetic_cost, cost
from pcc.ir.structured.model import Builder
from scripts import pcc_optimization_feedback as feedback, pcc_optimization_plan as plan
from scripts.pcc_optimization_opportunities import require


EXAMPLE = plan.ROOT / "benchmarks/python/strided_offsets.py"
RULES = EXAMPLE.with_suffix(".rules.json")


def project(text, name):
    module = infer_module(parse_and_lift(text, "workload.py", "workload"))
    fn = project_module_function(module, name)
    require(admitted(fn), "outside the fixed-width arithmetic proof domain")
    return fn


def observe(path, entry):
    """Count calls to projected functions in a trusted Python run."""
    path = path.resolve()
    functions = runpy.run_path(str(path))
    module = infer_module(parse_and_lift(path.read_text(), "workload.py", "workload"))
    counts = {}
    codes = {value.__code__: key for key, value in functions.items()
             if hasattr(value, "__code__") and value.__code__.co_filename == str(path)}

    def count(frame, event, arg):
        if event == "call" and frame.f_code in codes:
            key = codes[frame.f_code]
            counts[key] = counts.get(key, 0) + 1

    old = sys.getprofile()
    try:
        sys.setprofile(count)
        answer = functions[entry]()
    finally:
        sys.setprofile(old)
    text = path.read_text()
    rows = []
    for name, calls in counts.items():
        try:
            fn = project_module_function(module, name)
        except ProjectionError:
            continue
        if not admitted(fn):
            continue
        rows.append(dict(function=name, calls=calls, ir=asdict(fn),
                         estimated_operations=calls * cost(fn, plan.TARGET)))
    rows.sort(key=lambda row: (-row["estimated_operations"], row["function"]))
    return dict(source_sha256=plan._sha(text.encode()), answer=answer, functions=rows)


def _variables(tree, depth=0):
    require(depth <= 8, "rule too deep")
    if isinstance(tree, str):
        require(re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]{0,31}", tree), "invalid name")
        return {tree}
    require(isinstance(tree, list) and len(tree) == 3 and tree[0] in ("add", "sub", "mul"),
            "expected a binary arithmetic pattern")
    return _variables(tree[1], depth + 1) | _variables(tree[2], depth + 1)


def _build(builder, tree, bindings):
    if isinstance(tree, str):
        return bindings[tree]
    op, left, right = tree
    return builder.binary(op, _build(builder, left, bindings), _build(builder, right, bindings))


def _match(fn, ref, tree, bindings):
    if isinstance(tree, str):
        return bindings.setdefault(tree, ref) == ref
    op = fn.operations[ref]
    return (op.opcode == tree[0] and
            _match(fn, op.operands[0], tree[1], bindings) and
            _match(fn, op.operands[1], tree[2], bindings))


def substitute(fn, rule):
    """Prove the law with independent variables, then check its instantiation.

    Match definitions, not text. A repeated name must bind the very same SSA
    value. Preserve all arguments and rebuild only reachable definitions.
    """
    require(admitted(fn), "outside certificate domain")
    require(isinstance(rule, dict) and set(rule) == {"match", "replace"}, "invalid rule fields")
    left, right = rule["match"], rule["replace"]
    variables = sorted(_variables(left))
    used = sorted(_variables(right))
    require(set(used) <= set(variables), "unbound replacement name")
    dtype = fn.operations[fn.result].dtype

    def symbolic(tree):
        b = Builder()
        args = {key: b.argument(dtype) for key in variables}
        return b.finish(_build(b, tree, args))

    original, replacement = symbolic(left), symbolic(right)
    require(check(original, replacement, certificate(original)), "rule proof rejected")
    b = Builder()
    mapped = {i: b.argument(dtype) for i, op in enumerate(fn.operations) if op.opcode == "arg"}

    def visit(i):
        if i not in mapped:
            op = fn.operations[i]
            bindings = {}
            if _match(fn, i, left, bindings):
                refs = {key: visit(bindings[key]) for key in used}
                mapped[i] = _build(b, right, refs)
            elif op.opcode == "const":
                mapped[i] = b.literal(dtype, op.value)
            else:
                mapped[i] = b.binary(op.opcode, *(visit(index) for index in op.operands))
        return mapped[i]

    require(isinstance(left, list), "expected an operation at pattern root")
    result = b.finish(visit(fn.result))
    require(check(fn, result, certificate(fn)), "substitution proof rejected")
    return result


def search(fn, rules, target=plan.TARGET, *, replay=None):
    require(isinstance(rules, list) and 1 <= len(rules) <= feedback.MAX_TRIALS_PER_ROUND,
            "need one to eight candidate rules")
    witness = certificate(fn)
    identity = dict(input=asdict(fn), target=target, rules=rules, proof=asdict(witness),
                    driver=feedback.sources(__file__), compiler=plan._compiler_digest())

    def evaluate(index):
        # Isolate the proposed change. A later default optimizer can learn the
        # rule without silently changing the baseline of this experiment.
        result = fn if index is None else substitute(fn, rules[index])
        require(check(fn, result, witness), "final expression proof rejected")
        operations = sum(map(arithmetic_cost, result.operations))
        return feedback.Trial(cost(result, target), dict(ir=asdict(result), operations=operations),
                              result)

    def propose(index, evidence):
        return range(len(rules)) if index is None else ()

    return feedback.search(identity, None, evaluate, propose, rounds=1, replay=replay)


def read_rules(path):
    require(path.stat().st_size <= 16384, "proposal exceeds 16 KiB")
    return json.loads(path.read_bytes())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("observe", "check", "measure", "replay"))
    parser.add_argument("--source", type=Path, default=EXAMPLE)
    parser.add_argument("--entry", default="sweep", help="trusted Python entry point for observe")
    parser.add_argument("--function", default="delta")
    parser.add_argument("--rules", type=Path, default=RULES)
    parser.add_argument("--output", type=Path, help="new measurement directory")
    parser.add_argument("--report", type=Path, help="recorded report for replay")
    parser.add_argument("--rounds", type=int, default=1 << 24)
    parser.add_argument("--pairs", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)
    if args.action == "observe":
        print(json.dumps(observe(args.source, args.entry), indent=2))
        return 0
    text = args.source.read_text()
    fn = project(text, args.function)
    rules = read_rules(args.rules)
    if args.action == "check":
        print(json.dumps(search(fn, rules)[0], indent=2))
        return 0
    from scripts import pcc_expression_trials as timing
    if args.action == "replay":
        if not args.report:
            parser.error("replay requires --report")
        result = timing.replay(args, text, fn, rules, json.loads(args.report.read_bytes()))
    else:
        if not args.output:
            parser.error("measure requires --output")
        result = timing.measure(args, text, fn, rules)
    print(json.dumps(result, indent=2))
    return 0 if "selected" in result else 2


if __name__ == "__main__":
    raise SystemExit(main())
