"""Resolve measured frontend cohorts to the original Stage2 singleton manifests."""
import argparse
import json
from pathlib import Path

from pcc.frontends.python.pipeline_frontend_workers import read_worker_manifest
from scripts import pcc_optimization_trials as trials
from scripts.pcc_optimization_opportunities import require
from scripts.research import compare_codegen_routes as routes, rank_bootstrap_frontend as frontend


def _local(path):
    require(path.is_file() and path.resolve() == path and path.stat().st_size > 0,
            f"missing or indirect worker input {path.name}")
    return path


def index(run):
    run = run.resolve(strict=True)
    images = run / "images"
    receipt = json.loads(_local(run / "pair.json").read_bytes())
    n = receipt["stage2"]["modules"]
    require(receipt["schema"] == "pcc.self_compile_pair.v1"
            and n == receipt["stage1"]["modules"] == receipt["workers"]["matching_ir_counts"]
            and type(n) is int and n > 0, "incomplete baseline")
    plan = _local(images / "pcc2.pcc-codegen-plan")
    lines = plan.read_text().splitlines()
    require(len(lines) == n + 12 and lines[0] == "pcc.frontend-codegen-plan.v2"
            and lines[1:3] == [str(images / name) for name in ("pcc1", "pcc2")]
            and lines[7] == lines[10] == str(n) and lines[11] == "pidx-pco-v1",
            "wrong native plan or worker count")
    pid = lines[6].rsplit(".", 1)[-1]
    objects = images / f"pcc2.pcc-pco.{pid}"
    root = images / f"pcc2.pcc-codegen-plan.state.{pid}"
    require(pid.isdecimal() and str(objects) == lines[6], "wrong native object root")
    names, reference, by_name = [], None, {}
    for task, name in enumerate(lines[12:]):
        manifest = root / "manifests" / f"worker_{task}.manifest"
        require(name == str(manifest), "manifest order or owner changed")
        rows = _local(manifest).read_text().splitlines()
        result = root / "results" / f"worker_{task}.tsv"
        require(len(rows) >= 14 and rows[1:4] == [str(result), str(objects), str(root / "native_exports.json")]
                and rows[5] == str(root / "ast"), "wrong result or artifact root")
        if reference is None:
            names = read_worker_manifest(str(manifest))["module_names"]
            require(len(names) == n, "wrong module inventory")
            reference = rows[2:-1]
        require(rows[2:-1] == reference, "worker context changed")
        _local(result)
        item = routes.inputs(manifest)
        i = int(item["index"])
        require(i < n and names[i] == item["name"] and names[i] not in by_name,
                "duplicate or incorrectly assigned module")
        _local(item["ast"])
        by_name[names[i]] = [i, manifest.name, _local(item["pidx"]).stat().st_size,
                             _local(item["pco"]).stat().st_size]
    logs = [_local(images / f"stage{i}.compile-process" / "target.stderr") for i in (1, 2)]
    rank = frontend.rank(*logs, n)
    require(all(rank[k]["log_sha256"] == receipt["workers"][k]["log_sha256"]
                for k in ("stage1", "stage2")), "worker logs do not match the pair")
    groups = {key: rank[key] for key in ("generation", "export_views")}
    for group in groups.values():
        selected = group["train"] + group["holdout"] + group["other"]
        require(len(selected) == len(set(selected)) and set(selected) <= set(by_name),
                "duplicate or missing ranked module")
    return dict(schema="pcc.worker_inventory.v1", revision=receipt["inputs"]["revision"],
                root=str(root), by_name=by_name, groups=groups, named=n, plan=trials.sha(plan),
                exports=trials.sha(_local(root / "native_exports.json")), choices=trials.digest(rank))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--replay", type=Path)
    args = parser.parse_args()
    report = index(args.run)
    if args.replay:
        require(trials.canonical(report) == trials.canonical(json.loads(args.replay.read_bytes())),
                "worker inventory changed")
    with args.output.open("x") as stream:
        json.dump(report, stream, sort_keys=True, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
