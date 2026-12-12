# Exact runtime entry instruction attribution

Use the original **already admitted** worker CPU-PC report and raw sample
issued by the existing worker sample tool, plus the matching Stage1 bundle's
manifest and runtime archive. This is a diagnostic reader, not a new sample
admission mechanism. It uses host GNU `ar` and `objdump` only to read actual
object bytes; it never compiles or runs a target.

```sh
python scripts/research/attribute_worker_pc_entry.py \
  --report /path/to/report.json --sample /path/to/worker.samples \
  --stage1-manifest /path/to/bundle/manifest.json \
  --runtime-archive /path/to/bundle/libpy_runtime_pcc_py.a
```

The script checks the original sample digest, source/compiler/worker identity,
exact admitted unique function ranges and counts, Stage1 archive digest, each
runtime member's original object hash, and every sampled instruction boundary.
It rejects mismatched members, overlapping/unknown/censored samples and
ambiguous symbols. The entry-linear count stops before the first branch,
call or return; the zero-store subset counts immediate zero stores to stack
addresses in that prefix. Neither is a measurement of removable prologue work,
exact cycles, instruction counts, IPC, or whole-program savings.

Reproduction evidence: run #671 (`46310801540`, source `bfc7fea2`), admitted
worker sample artifact `15331563644`, Stage1 native bundle `15330727184`.
The exact 4,110 stored PCs yield 3,953 runtime PCs across 310 functions;
1,112 entry-linear and 409 entry zero-store PCs. `pcc_gc_store_root` accounts
for 493 samples, 223 entry-linear and 128 zero stores. These counts are not
an authorization to remove conservative root initialization. The root store
and other hot runtime functions must preserve precise and conservative GC,
ABI, and debug invariants before any optimization is qualified.
