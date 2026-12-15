#!/usr/bin/env python3
"""Search and replay a bounded mem2reg plan on a trusted, executable Darwin arm64 IR program.

This command executes the supplied program. Use a deterministic self-checking
main that exits zero on success. A replay file never supplies executable code,
compiler paths, shell commands, environment overrides or expected exit status.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))

from pcc.backend.macho_exec import link_executable
from pcc.backend.native_object import NativeObject
from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_transport
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_verify import verify_parsed_module
from pcc.ir.optimization import mem2reg

SCHEMA = "pcc.mem2reg_size_plan.v1"
TARGET = "arm64-apple-darwin"
BUDGETS = (0, 64, 128)


def _require(value, message):
    if not value:
        raise ValueError(message)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _compiler_digest():
    h = hashlib.sha256()
    for path in [Path(__file__).resolve(), *sorted((ROOT / "pcc").rglob("*.py"))]:
        h.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        h.update(hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def _policy(slack):
    _require(type(slack) is int and slack in BUDGETS, "unsupported PHI operand slack")
    # Load the same owned pass into a private namespace. Never change a
    # concurrent compilation's policy or accept a pass implementation from a plan.
    spec = importlib.util.spec_from_file_location(mem2reg.__name__, mem2reg.__file__)
    private = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(private)
    private._PHI_OPERAND_SLACK = slack
    return private


def transform(text, slack):
    decisions = []
    ir, changed = _policy(slack).mem2reg_with_decisions(text, decisions)
    _require(changed or ir == text, "rejected pass changed its input")
    return ir, decisions


def _emit(text):
    module = parse_self_backend_module(text)
    _require(module.triple == TARGET, "expected explicit Darwin arm64 target")
    verify_parsed_module(module)
    transport = emit_aarch64_darwin_indexed_transport(module, optimize=True, structured_instructions=True)
    sections, undefined = transport.assemble_sections()
    _require(not undefined, "expected a self-contained program")
    size = sum(len(s.data) for s in sections if (s.segname, s.sectname) == ("__TEXT", "__text"))
    _require(size > 0, "empty text section")
    obj = NativeObject.from_sections(sections, undefined=undefined).to_macho()
    return size, link_executable([obj], entry="_main")


def _execute(image):
    with tempfile.TemporaryDirectory(prefix="pcc-size-check-") as name:
        binary = Path(name) / "program"
        binary.write_bytes(image)
        binary.chmod(0o700)
        run = subprocess.run([str(binary)], cwd=name, capture_output=True,
                             stdin=subprocess.DEVNULL, timeout=10)
        _require(run.returncode == 0, f"self-check exited {run.returncode}")
        return {"returncode": run.returncode, "stdout_sha256": _sha(run.stdout),
                "stderr_sha256": _sha(run.stderr)}


def _measure(ir, slack, decisions):
    size, image = _emit(ir)
    observation = _execute(image)
    return ({"phi_operand_slack": slack, "decisions": decisions, "text_bytes": size,
             "ir_sha256": _sha(ir.encode()), "image_sha256": _sha(image),
             "execution": observation}, image)


def _identity(text):
    _require(sys.platform == "darwin" and platform.machine() == "arm64", "requires a Darwin arm64 host")
    _require(mem2reg._PHI_OPERAND_SLACK == 64, "unexpected compiler default")
    _require(Path(mem2reg.__file__).resolve().is_relative_to(ROOT / "pcc"), "unexpected compiler import")
    return {"schema": SCHEMA, "target": TARGET, "input_sha256": _sha(text.encode()),
            "compiler_sha256": _compiler_digest(), "objective": "minimum_text_bytes",
            "python": sys.version, "machine": platform.machine()}


def _canonical(report):
    return json.dumps(report, sort_keys=True, allow_nan=False, separators=(",", ":"))


def optimize(text, *, slack=None, replay=None):
    """Recompute legal candidates and check behavior before returning a winner."""
    identity = _identity(text)
    if replay is not None:
        _require(slack is None and isinstance(replay, dict), "expected only a recorded plan")
        _require(replay.get("identity") == identity, "plan identity mismatch")
        slack = replay["requested_slack"]
    if slack is not None:
        _require(type(slack) is int and slack in BUDGETS, "unsupported PHI operand slack")
    original, _ = _measure(text, None, [])
    default, default_decisions = transform(text, 64)
    reference, best_image = _measure(default, 64, default_decisions)
    _require(reference["execution"] == original["execution"], "default behavior mismatch")
    best, best_ir = reference, default
    trials = [reference]
    for option in BUDGETS if slack is None else (slack,):
        if option == 64:
            continue
        ir, decisions = transform(text, option)
        row, image = _measure(ir, option, decisions)
        _require(row["execution"] == original["execution"], "candidate behavior mismatch")
        trials.append(row)
        # An explicitly requested trial is measured even when it loses.
        # Only a strictly smaller, verified image can displace the default.
        if row["text_bytes"] < best["text_bytes"]:
            best, best_ir, best_image = row, ir, image
    result = {"identity": identity, "requested_slack": slack, "original": original,
              "candidates": trials, "selected_slack": best["phi_operand_slack"],
              "saved_text_bytes": reference["text_bytes"] - best["text_bytes"],
              "selected_image_sha256": best["image_sha256"]}
    if replay is not None:
        _require(_canonical(result) == _canonical(replay), "replay evidence mismatch")
    return result, best_ir, best_image


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trusted_ir", type=Path)
    parser.add_argument("--output", type=Path, required=True, help="new directory for the verified result")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--slack", type=int, choices=BUDGETS, help="test only this alternative against default")
    mode.add_argument("--replay", type=Path, help="check every decision and byte against a previous plan")
    args = parser.parse_args(argv)
    try:
        text = args.trusted_ir.read_bytes().decode()
        prior = None if args.replay is None else json.loads(args.replay.read_bytes())
        _require(args.replay is None or isinstance(prior, dict), "invalid plan")
        result, ir, image = optimize(text, slack=args.slack, replay=prior)
        args.output.mkdir(parents=True, exist_ok=False)
        (args.output / "program.ll").write_bytes(ir.encode())
        program = args.output / "program"
        program.write_bytes(image)
        program.chmod(0o700)
        (args.output / "plan.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
        print(json.dumps({k: result[k] for k in ("selected_slack", "saved_text_bytes", "selected_image_sha256")}))
    except (ValueError, KeyError, TypeError, OSError, subprocess.TimeoutExpired) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
