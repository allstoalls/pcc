#!/usr/bin/env python3
"""Rank frozen LLVM-text or indexed PCO inputs by fresh native worker cost."""

from __future__ import annotations

import argparse
import concurrent.futures
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

import run_pcc_compile_ab as compile_ab


REPO_ROOT = Path(__file__).resolve().parents[1]
INPUT_SCHEMA = "pcc.stage2-object-inputs.v1"
OUTPUT_SCHEMA = "pcc.self-backend-emit-rank.v1"
_ACTIVE_PROCESSES: set[subprocess.Popen[str]] = set()
_ACTIVE_LOCK = threading.Lock()


class EmitRankError(RuntimeError):
    pass


def capture_indexed_input_guarded(args, **owner):
    """Input preparation only; requires an existing live guard/lock owner.

    No standalone capture CLI or performance/CI qualification is implied.
    Keep the ordinary ranking route and its defaults unchanged.
    """
    import pcc_indexed_capture

    if Path(pcc_indexed_capture.__file__).resolve() != REPO_ROOT / "scripts/pcc_indexed_capture.py":
        raise EmitRankError("indexed capture helper comes from another tool tree")
    return pcc_indexed_capture.capture_guarded(args, **owner)


def verify_guarded_indexed_input_capture(result, **owner):
    import pcc_indexed_capture

    if Path(pcc_indexed_capture.__file__).resolve() != REPO_ROOT / "scripts/pcc_indexed_capture.py":
        raise EmitRankError("indexed capture helper comes from another tool tree")
    return pcc_indexed_capture.verify_guarded_capture(result, **owner)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _persist(path: Path, payload: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    os.replace(temporary, path)


def _parse_darwin_time(path: Path) -> dict[str, float | int]:
    metrics: dict[str, float | int] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        fields = raw_line.strip().split()
        if len(fields) == 2 and fields[0] in ("real", "user", "sys"):
            name = {
                "real": "wall_s",
                "user": "user_s",
                "sys": "system_s",
            }[fields[0]]
            metrics[name] = float(fields[1])
            continue
        if not fields or not fields[0].isdigit():
            continue
        value = int(fields[0])
        label = " ".join(fields[1:])
        name = {
            "maximum resident set size": "max_rss_bytes",
            "instructions retired": "instructions",
            "cycles elapsed": "cycles",
            "peak memory footprint": "peak_footprint_bytes",
        }.get(label)
        if name is not None:
            metrics[name] = value
    required = {
        "wall_s",
        "user_s",
        "system_s",
        "max_rss_bytes",
        "instructions",
        "cycles",
        "peak_footprint_bytes",
    }
    missing = required.difference(metrics)
    if missing:
        raise EmitRankError(
            f"Darwin time report {path} is missing {sorted(missing)}"
        )
    metrics["cpu_s"] = float(metrics["user_s"]) + float(metrics["system_s"])
    return metrics


def _matches_lane(size_bytes: int, lane: str) -> bool:
    if lane == "all":
        return True
    if lane == "oversized":
        return size_bytes >= 2_000_000
    if lane == "medium":
        return 1_000_000 <= size_bytes < 2_000_000
    if lane == "small":
        return size_bytes < 1_000_000
    raise EmitRankError(f"unknown lane: {lane}")


def _load_items(
    path: Path,
    lane: str,
    max_items: int,
    item_indices: set[int] | None = None,
) -> tuple[dict, list[dict]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if "capture_qualification" in payload or "requires_live_guarded_verification" in payload:
        raise EmitRankError("guarded capture inputs require their live owner; standalone ranking cannot admit them")
    if payload.get("schema") != INPUT_SCHEMA:
        raise EmitRankError(f"input manifest must use {INPUT_SCHEMA}")
    raw_items = payload.get("items")
    if not isinstance(raw_items, list):
        raise EmitRankError("input manifest items must be a list")
    items = []
    for raw_item in raw_items:
        item = dict(raw_item)
        item_path = path.parent / str(item.get("path", ""))
        size_bytes = int(item.get("size_bytes", -1))
        if not item_path.is_file() or item_path.stat().st_size != size_bytes:
            raise EmitRankError(f"input receipt mismatch: {item_path}")
        if _sha256(item_path) != item.get("sha256"):
            raise EmitRankError(f"input hash mismatch: {item_path}")
        item_index = int(item.get("index", -1))
        if (
            _matches_lane(size_bytes, lane)
            and (item_indices is None or item_index in item_indices)
        ):
            item["absolute_path"] = str(item_path.resolve())
            items.append(item)
    if max_items > 0:
        items = items[:max_items]
    if not items:
        raise EmitRankError(f"no {lane} inputs selected")
    return payload, items


def _register_process(process: subprocess.Popen[str]) -> None:
    with _ACTIVE_LOCK:
        _ACTIVE_PROCESSES.add(process)


def _unregister_process(process: subprocess.Popen[str]) -> None:
    with _ACTIVE_LOCK:
        _ACTIVE_PROCESSES.discard(process)


def _terminate_process(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
    except (ProcessLookupError, subprocess.TimeoutExpired):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _interrupt(signum, _frame) -> None:
    with _ACTIVE_LOCK:
        active = tuple(_ACTIVE_PROCESSES)
    for process in active:
        _terminate_process(process)
    raise KeyboardInterrupt(f"interrupted by signal {signum}")


def _run_item(
    compiler: Path,
    output_dir: Path,
    item: dict,
    timeout_seconds: float,
    input_format: str = "llvm-ir",
    gc_backend: int = 0,
    verify_only: bool = False,
) -> dict:
    if gc_backend != 0:
        raise EmitRankError("only the reference-counting collector (0) is supported")
    item_index = int(item["index"])
    prefix = output_dir / f"item_{item_index:03d}"
    result_path = prefix.with_suffix(".result")
    assembly_path = prefix.with_suffix(".pco" if input_format == "indexed-pco" else ".s")
    time_path = prefix.with_suffix(".time")
    stdout_path = prefix.with_suffix(".stdout")
    stderr_path = prefix.with_suffix(".stderr")
    worker_arguments = [
        "--pcc-self-backend-emit-worker", str(item["absolute_path"]),
        str(result_path), str(assembly_path), "",
    ]
    if input_format == "indexed-pco":
        with open(item["absolute_path"], "rb") as stream:
            if stream.read(11) != b"PCCIDXMOD1\n":
                raise EmitRankError(f"item {item_index} is not an indexed module")
        worker_arguments = [
            "--pcc-self-backend-indexed-emit-worker", str(item["absolute_path"]),
            str(assembly_path), "PCO",
        ]
    command = [str(compiler), *worker_arguments]
    if not verify_only:
        command = ["/usr/bin/time", "-lp", "-o", str(time_path), *command]
    environment = os.environ.copy()
    environment.pop("PCC_GC_BACKEND", None)
    environment.update(
        {
            "PCC_PYTHON_IR_PASSES": "off",
            "PYTHONHASHSEED": "0",
        }
    )
    if input_format == "indexed-pco":
        environment.update(
            PATH="/nonexistent", PCC_HOST_PYTHON="/usr/bin/false",
            PCC_HOST_PCC="/usr/bin/false", PCC_RUNTIME_CC="/usr/bin/false",
            PCC_DIRECT_INDEXED_KERNEL_CAPTURE="1", PCC_DIRECT_INDEXED_KERNEL_EMIT="1",
            PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK="1",
            PCC_DIRECT_INDEXED_KERNEL_FUSE_USES="1",
            PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND="1",
        )
    process = subprocess.Popen(
        command,
        cwd=REPO_ROOT,
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    _register_process(process)
    try:
        try:
            stdout, stderr = process.communicate(timeout=timeout_seconds)
        except subprocess.TimeoutExpired as exc:
            _terminate_process(process)
            raise EmitRankError(
                f"item {item_index} timed out after {timeout_seconds:.1f}s"
            ) from exc
    finally:
        _unregister_process(process)
    stdout_path.write_text(stdout, encoding="utf-8")
    stderr_path.write_text(stderr, encoding="utf-8")
    if process.returncode != 0:
        raise EmitRankError(
            f"item {item_index} failed with rc={process.returncode}: {stderr.strip()}"
        )
    if input_format == "indexed-pco":
        with assembly_path.open("rb") as stream:
            if stream.read(8) != b"PCCNOBJ\x01":
                raise EmitRankError(f"item {item_index} produced invalid PCO framing")
    else:
        result_lines = result_path.read_text(encoding="utf-8").splitlines()
        if (
            len(result_lines) < 2
            or result_lines[0] != "self-aarch64-darwin-v0"
            or Path(result_lines[1]).resolve() != assembly_path.resolve()
        ):
            raise EmitRankError(f"item {item_index} produced an invalid worker receipt")
    artifact_sha256 = _sha256(assembly_path)
    expected = item.get("expected_artifact_sha256")
    if expected is not None and artifact_sha256 != expected:
        raise EmitRankError(f"item {item_index} output hash differs from the reference")
    if _sha256(Path(item["absolute_path"])) != item["sha256"]:
        raise EmitRankError(f"item {item_index} input changed during emission")
    if verify_only:
        return {
            "index": item_index, "module_name": item["module_name"], "sha256": item["sha256"],
            "artifact_kind": "PCO", "artifact_path": assembly_path.name,
            "artifact_sha256": artifact_sha256,
        }
    metrics = _parse_darwin_time(time_path)
    return {
        **{key: value for key, value in item.items() if key != "absolute_path"},
        "assembly_path": assembly_path.name,
        "assembly_sha256": artifact_sha256,
        "artifact_kind": "PCO" if input_format == "indexed-pco" else "ASM",
        "artifact_path": assembly_path.name,
        "artifact_sha256": artifact_sha256,
        "command": command,
        "metrics": metrics,
    }


def run(args: argparse.Namespace) -> dict:
    if sys.platform != "darwin":
        raise EmitRankError("pcc_emit_rank currently requires Darwin /usr/bin/time -lp")
    compiler = Path(args.compiler).expanduser().resolve()
    input_manifest = Path(args.input_manifest).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    if not compiler.is_file() or not os.access(compiler, os.X_OK):
        raise EmitRankError(f"compiler is not executable: {compiler}")
    if output_dir.exists():
        raise EmitRankError(f"output directory already exists: {output_dir}")
    if args.jobs <= 0 or args.timeout <= 0 or args.max_items < 0:
        raise EmitRankError("jobs/timeout must be positive and max-items nonnegative")
    source_manifest, items = _load_items(
        input_manifest,
        args.lane,
        args.max_items,
        set(args.item_index) if args.item_index else None,
    )
    verify_only = getattr(args, "verify_only", False)
    if verify_only:
        if args.input_format != "indexed-pco" or args.lane != "all" or args.max_items or args.item_index:
            raise EmitRankError("verification requires the full indexed-pco manifest and --lane all")
        seen = set()
        for item in items:
            index = item.get("index")
            expected = item.get("expected_artifact_sha256")
            if (type(index) is not int or index < 0 or index in seen or not item.get("module_name")
                    or not isinstance(expected, str) or len(expected) != 64
                    or any(c not in "0123456789abcdef" for c in expected)):
                raise EmitRankError("verification needs unique module indices and an expected PCO digest per item")
            seen.add(index)
    output_dir.mkdir(parents=True)
    manifest_path = output_dir / "manifest.json"
    manifest = {
        "schema": "pcc.indexed-pco-verification.v1" if verify_only else OUTPUT_SCHEMA,
        "status": "RUNNING",
        "compiler": str(compiler),
        "compiler_sha256": _sha256(compiler),
        "input_manifest": str(input_manifest),
        "input_manifest_sha256": _sha256(input_manifest),
        "source_bundle_sha256": source_manifest.get("source_bundle_sha256"),
        "lane": args.lane,
        "requested_item_indices": sorted(set(args.item_index)),
        "jobs": args.jobs,
        "input_format": args.input_format,
        "gc_backend": args.gc_backend,
        "timeout_s": args.timeout,
        "selected_count": len(items),
        "completed_count": 0,
        "items": [],
    }
    _persist(manifest_path, manifest)
    started = time.monotonic()
    try:
        with compile_ab._performance_lock() if args.performance_lock else nullcontext():
            with concurrent.futures.ThreadPoolExecutor(
                max_workers=min(args.jobs, len(items))
            ) as executor:
                futures = {
                    executor.submit(
                        _run_item,
                        compiler,
                        output_dir,
                        item,
                        args.timeout,
                        args.input_format,
                        args.gc_backend,
                        verify_only,
                    ): item
                    for item in items
                }
                for future in concurrent.futures.as_completed(futures):
                    result = future.result()
                    manifest["items"].append(result)
                    manifest["completed_count"] = len(manifest["items"])
                    _persist(manifest_path, manifest)
                    if verify_only:
                        print(f"verified item={result['index']} module={result['module_name']}", flush=True)
                        continue
                    print(
                        f"item={result['index']} module={result['module_name']} "
                        f"bytes={result['size_bytes']} "
                        f"wall={result['metrics']['wall_s']:.2f}s",
                        flush=True,
                    )
        if _sha256(compiler) != manifest["compiler_sha256"] or _sha256(input_manifest) != manifest["input_manifest_sha256"]:
            raise EmitRankError("compiler or input manifest changed during execution")
    except BaseException as exc:
        manifest["status"] = "ERROR"
        manifest["error"] = str(exc)
        if not verify_only:
            manifest["elapsed_s"] = time.monotonic() - started
        _persist(manifest_path, manifest)
        raise
    manifest["items"] = sorted(manifest["items"], key=lambda item: item["index"])
    if verify_only:
        manifest["status"] = "COMPLETE"
        _persist(manifest_path, manifest)
        return manifest
    ranked = sorted(
        manifest["items"],
        key=lambda item: (-float(item["metrics"]["wall_s"]), int(item["index"])),
    )
    manifest["ranking"] = [
        {
            "rank": rank,
            "index": item["index"],
            "module_name": item["module_name"],
            "size_bytes": item["size_bytes"],
            "wall_s": item["metrics"]["wall_s"],
            "cpu_s": item["metrics"]["cpu_s"],
            "instructions": item["metrics"]["instructions"],
            "peak_footprint_bytes": item["metrics"]["peak_footprint_bytes"],
            "assembly_sha256": item["assembly_sha256"],
        }
        for rank, item in enumerate(ranked, 1)
    ]
    manifest["elapsed_s"] = time.monotonic() - started
    manifest["status"] = "COMPLETE"
    _persist(manifest_path, manifest)
    return manifest


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True)
    parser.add_argument("--input-manifest", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--input-format", choices=("llvm-ir", "indexed-pco"), default="llvm-ir")
    parser.add_argument("--verify-only", action="store_true",
                        help="check every expected PCO without timing or ranking workers")
    parser.add_argument("--gc-backend", type=int, choices=(0,), default=0)
    parser.add_argument("--performance-lock", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument(
        "--lane",
        choices=("oversized", "medium", "small", "all"),
        default="medium",
    )
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--max-items", type=int, default=0)
    parser.add_argument(
        "--item-index",
        action="append",
        type=int,
        default=[],
        help="select one exact manifest item index; repeat for several",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    signal.signal(signal.SIGINT, _interrupt)
    signal.signal(signal.SIGTERM, _interrupt)
    try:
        manifest = run(_parser().parse_args(argv))
    except (EmitRankError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"pcc emit rank error: {exc}", file=sys.stderr)
        return 1
    if manifest["schema"] != OUTPUT_SCHEMA:
        print(json.dumps({k: manifest[k] for k in ("schema", "status", "completed_count")}))
        return 0
    print(
        json.dumps(
            {
                "status": manifest["status"],
                "selected_count": manifest["selected_count"],
                "elapsed_s": manifest["elapsed_s"],
                "top": manifest["ranking"][:10],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
