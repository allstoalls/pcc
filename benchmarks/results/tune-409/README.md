# Ten generations on Darwin arm64

The [protocol](../../../docs/design/pcc-tune-generations.md) and implementation were
frozen at `1fee3966ea2f1a993298abab57d254a882a39f28` before the first draw.
Use CPython 3.15.3 and the host PCC self backend on macOS arm64.
The ordinary compiler and installed toolchain were unchanged.

[Campaign receipt](report.json) with SHA-256
`bd11ea5ab99447f926659ed5bfb3a7802b18b15032a4a22538d67332b440b04d`.

## Direct comparisons

Rows 1 through 10 compare a proposal to the last retained policy on 96 new blind functions each.
The endpoint compares the two retained generations on 128 further functions.
Negative count changes favor the challenger. Noise is the worst paired control deviation.
Instruction comparisons use 16n. Absolute or percentage changes across different inputs do not add.

| Round | Result | Loop wins / ties / losses | Instructions | Noise | Pairs won | Vetoes |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| 1 | promote | 33 / 60 / 3 | -2.0984% | 0.0345% | 5/5 | None |
| 2 | promote | 7 / 84 / 5 | -0.1402% | 0.0589% | 5/5 | None |
| 3 | promote | 10 / 85 / 1 | -0.4423% | 0.0534% | 5/5 | None |
| 4 | retain | 7 / 85 / 4 | -0.0520% | 0.0637% | 5/5 | `no_resolved_count_gain`, `larger_code` |
| 5 | retain | 9 / 83 / 4 | -0.0667% | 0.1420% | 5/5 | `no_resolved_count_gain`, `larger_code` |
| 6 | promote | 9 / 77 / 10 | -0.1079% | 0.0546% | 5/5 | None |
| 7 | retain | 5 / 84 / 7 | +0.0828% | 0.0573% | 0/5 | `no_loop_gain`, `no_resolved_count_gain`, `count_regression`, `larger_code` |
| 8 | retain | 8 / 80 / 8 | -0.1076% | 0.1206% | 5/5 | `no_resolved_count_gain` |
| 9 | retain | 9 / 79 / 8 | +0.0692% | 0.0175% | 0/5 | `no_loop_gain`, `no_resolved_count_gain`, `count_regression`, `larger_code` |
| 10 | retain | 4 / 88 / 4 | +0.1318% | 0.0116% | 0/5 | `no_loop_gain`, `no_resolved_count_gain`, `count_regression`, `larger_code` |
| G10 vs G1 | passed | 14 / 102 / 12 | -0.0529% | 0.0380% | 5/5 | None |

The ten rounds considered 80 challengers, with 4 promotions and 6 retained incumbents.
The learner reused 5,127 of 7,680 complete candidate paths (66.76%). This counts
skipped optimizer traversals, without claiming a corresponding reduction in elapsed compilation time.
All 2,048 new source, syntax and normalized polynomial identities were distinct.
Exclusion also covered 384 earlier experimental programs. Reconstructing the full search
from the archived seeds and native observations reproduced the report byte for byte.

The policy held after round ten was learned in round six. Round ten's own
challenger lost and was discarded. At the endpoint the 14 shorter loops
saved 23 instructions per traversal in total. The 12 longer loops added
20. That left 4,298 instructions against 4,301 for generation one.
The 16n instruction gate passed, while the 4n count comparison remained
inconclusive. A small aggregate improvement does not guarantee an
improvement on a particular program.

## Portable endpoints

Generation 1 [rank](generation-01/rank.py) and [selection](generation-01/frozen.json)

`return (degree - negative)`

Selection SHA-256 `55ff9214f591ea0b1d8dffa23eaa1c32b93ad2d46aa572d51a19b4e76f8ab189`.

Generation 10 [rank](generation-10/rank.py) and [selection](generation-10/frozen.json)

`return ((((degree - negative) - overlap) + partners) - uses)`

Selection SHA-256 `6a0196ae60fe808d4bb4dfabcc2bea544848c68f8c7a428a5ce9ebff0e4e9723`.

## Cost of the endpoint programs

The cold compiler processes matched the measured IR and native images exactly.
CPU and sampled peak tree RSS are single observations. The execution medians below
are diagnostic wall times from count collection. They do not qualify elapsed performance.

| Generation | Retired instructions | Diagnostic ms | Compile CPU ms | Compile wall ms | Compile tree MiB | Execution peak MiB | Text bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 4,523,543,509 | 230.349 | 1760.24 | 1772.93 | 56.73 | 1.59 | 22,520 |
| 10 | 4,521,151,767 | 232.042 | 1799.09 | 1807.87 | 56.09 | 1.59 | 22,448 |

## Admitted timing

The separate [timing trial](stopped.json) reached its 150 second quiet admission limit with zero
complete pairs. No wall-time win or loss is established. The 10% Python feature gate has not passed.

## Reproduction

From the recorded checkout use the campaign receipt above and a new output directory.
The coordinator uses the process-tree guard as described in the protocol.

```sh
uv run --frozen --python 3.15.3 python -m scripts.pcc_tune evolve generations "$COPY" \
  --replay "$RECEIPT" --seal bd11ea5ab99447f926659ed5bfb3a7802b18b15032a4a22538d67332b440b04d
```

To use the final policy on a new supported function, run from the repository root.

```sh
uv run --frozen --python 3.15.3 python -m scripts.pcc_tune evolve apply \
  benchmarks/results/tune-409/generation-10 --seal 6a0196ae60fe808d4bb4dfabcc2bea544848c68f8c7a428a5ce9ebff0e4e9723 \
  "$PROGRAM" --inspect --emit-ir "$IR"
```

This is an offline comparison of synthetic four-input wrapping i64 functions.
It does not qualify dynamic Python, native pcc1, compiler bootstrap or other architectures.
