"""Reproduce the controlled GC0 cost ledger on Linux x86-64.

Run against a source-current owned runtime archive. No CI or compiler build
is started here; the PCC C harness is linked against that exact archive.
Each fresh process runs one workload; five alternating forward/reverse
rounds report CPU, cycle wall, internal STW and independent safepoint
observer durations. These are synthetic graphs, not application QPS.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time


ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
FULL={
    "nodes":[(n,2,100,0,0) for n in (2000,4000,8000,16000)],
    "slots":[(2000,d,100,0,0) for d in (2,16,128,256)],
    "budget":[(16000,2,s,1,0) for s in (0,50,100,500,1000)],
    "giant":[(n,1,100,1,1) for n in (2000,4000,8000,16000)],
    "concurrent":[(16000,2,s,1,0,c) for s in (100,1000) for c in (0,1)],
}
YOUNG={
    "old_size":[(n,2000,0) for n in (2000,16000,64000)],
    "young_size":[(16000,n,0) for n in (1000,4000,16000)],
    "middle_size":[(16000,n,1) for n in (1000,4000,16000)],
    "lost_log":[(n,70000,0) for n in (2000,64000)],
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_matrix(binary: Path,groups: dict[str,list[tuple]],output: Path,repetitions: int) -> None:
    with output.open("x") as handle:
        for group,cases in groups.items():
            for repetition in range(repetitions):
                for case in cases if repetition%2==0 else reversed(cases):
                    begin=time.perf_counter_ns()
                    result=subprocess.run([str(binary),*map(str,case)],capture_output=True,text=True,timeout=90,
                                          env=dict(os.environ,PCC_GC_BACKEND="0"))
                    if result.returncode:
                        raise RuntimeError((group,repetition+1,case,result.returncode,result.stdout,result.stderr))
                    row=json.loads(result.stdout)
                    row.update(group=group,repetition=repetition+1,external_process_wall_us=(time.perf_counter_ns()-begin)//1000)
                    handle.write(json.dumps(row,sort_keys=True)+"\n")
                    handle.flush()


def main() -> None:
    from pcc.tools.runtime_archive_provenance import verify_runtime_archive_manifest,manifest_codegen_staleness_reason
    from tests.owned_runtime_c_fixture import link_c_harness_bounded
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--repetitions",type=int,default=5)
    args=parser.parse_args()
    if platform.system()!="Linux" or platform.machine()!="x86_64":
        raise SystemExit("The evidence harness is pinned to Linux x86-64")
    if args.repetitions<1:
        raise SystemExit("Repetitions must be positive")
    archive=args.archive.resolve()
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=True)
    if any((out/name).exists() for name in ("full.jsonl","young.jsonl","metadata.json")):
        raise SystemExit("Choose a new output directory")
    manifest=verify_runtime_archive_manifest(archive,runtime_root=(ROOT/"pcc/runtime").resolve())
    stale=manifest_codegen_staleness_reason(manifest)
    if stale:
        raise SystemExit(f"Runtime codegen manifest mismatch: {stale}")
    sources=[ROOT/"benchmarks/c/gc_incremental_cost.c",ROOT/"benchmarks/c/gc_generational_cost.c"]
    binaries=[out/"full_cost",out/"young_cost"]
    for source,binary in zip(sources,binaries):
        build=link_c_harness_bounded(source,binary,runtime_archive=archive)
        if build.returncode:
            raise RuntimeError((build.stdout,build.stderr))
    metadata={
        "git_commit":subprocess.check_output(["git","-C",str(ROOT),"rev-parse","HEAD"],text=True).strip(),
        "runtime_sha256":digest(archive),"source_sha256":{s.name:digest(s) for s in sources},
        "binary_sha256":{b.name:digest(b) for b in binaries},
        "host":{"system":platform.system(),"release":platform.release(),"machine":platform.machine(),
                "logical_cpus":os.cpu_count(),"affinity_cpus":len(os.sched_getaffinity(0))},
        "repetitions":args.repetitions,
    }
    (out/"metadata.json").write_text(json.dumps(metadata,indent=2)+"\n")
    run_matrix(binaries[0],FULL,out/"full.jsonl",args.repetitions)
    run_matrix(binaries[1],YOUNG,out/"young.jsonl",args.repetitions)


if __name__=="__main__":
    main()
