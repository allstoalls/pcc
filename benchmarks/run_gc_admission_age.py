"""Observe post-start age promotion and admission on an exact Linux runtime."""
from __future__ import annotations
import argparse
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from pcc.tools.runtime_archive_provenance import verify_runtime_archive_manifest,manifest_codegen_staleness_reason
from tests.owned_runtime_c_fixture import link_c_harness_bounded


def digest(path:Path)->str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main()->None:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--repetitions",type=int,default=5)
    args=parser.parse_args()
    if platform.system()!="Linux" or platform.machine()!="x86_64":
        raise SystemExit("This witness is pinned to Linux x86-64")
    if args.repetitions<1:
        raise SystemExit("Repetitions must be positive")
    archive=args.archive.resolve()
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    manifest=verify_runtime_archive_manifest(archive,runtime_root=ROOT/"pcc/runtime")
    mismatch=manifest_codegen_staleness_reason(manifest)
    if mismatch:
        raise SystemExit(f"Runtime codegen provenance mismatch: {mismatch}")
    source=ROOT/"benchmarks/c/gc_full_admission_age.c"
    binary=out/"admission"
    built=link_c_harness_bounded(source,binary,runtime_archive=archive)
    if built.returncode:
        raise RuntimeError((built.stdout,built.stderr))
    evidence={"runtime_sha256":digest(archive),"source_sha256":digest(source),"binary_sha256":digest(binary),"rows":[]}
    for i in range(args.repetitions):
        run=subprocess.run([str(binary)],capture_output=True,text=True,timeout=120)
        if run.returncode:
            raise RuntimeError((run.returncode,run.stdout,run.stderr))
        row={k:int(v) for k,v in (part.split("=") for part in run.stdout.split())}
        evidence["rows"].append(dict(row,repetition=i+1))
    (out/"evidence.json").write_text(json.dumps(evidence,indent=2,sort_keys=True)+"\n")
    print(json.dumps(evidence,indent=2,sort_keys=True))


if __name__=="__main__":
    main()
