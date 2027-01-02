# Benchmarks

Seconds and memory for `--noEmit` on a virtual machine with 16 cores of an AMD EPYC, on a host that others use too: the best of 15 runs for each tool (7 for the last three), taken in turn, 27 December 2026, tsc-rs 0.9.0, `bun check` of Bun 1.5.0. By itself, tsc-rs checks with 4 threads. With `--singleThreaded`, ftl-ts is ahead on all of the first eight, by 2 to 200%.

| | lines | ftl-ts | tsc-rs | tsc-rs --checkers 16 | bun check |
| --- | ---: | ---: | ---: | ---: | ---: |
| commander | 119K | 0.01 s, 92 MB | 0.17 s, 211 MB | 0.16 s, 229 MB | 0.21 s, 127 MB |
| hono | 142K | 0.02 s, 88 MB | 0.05 s, 97 MB | 0.04 s, 124 MB | 0.08 s, 109 MB |
| date-fns | 413K | 0.02 s, 138 MB | 0.06 s, 161 MB | 0.04 s, 182 MB | 0.24 s, 272 MB |
| react-query | 320K | 0.03 s, 164 MB | 0.08 s, 152 MB | 0.05 s, 200 MB | 0.11 s, 169 MB |
| playwright | 587K | 0.06 s, 340 MB | 0.18 s, 332 MB | 0.10 s, 490 MB | 0.18 s, 281 MB |
| drizzle-orm | 282K | 0.05 s, 241 MB | 0.20 s, 390 MB | 0.16 s, 657 MB | 0.27 s, 253 MB |
| zod | 550K | 0.07 s, 449 MB | 0.26 s, 486 MB | 0.13 s, 685 MB | 0.34 s, 347 MB |
| effect | 737K | 0.16 s, 830 MB | 0.50 s, 609 MB | 0.23 s, 876 MB | 0.41 s, 538 MB |
| vscode | 3,512K | 0.66 s, 2,694 MB | 1.96 s, 2,247 MB | 0.94 s, 2,692 MB | 1.32 s, 1,323 MB |
| xstate | 953K | 0.71 s, 2,210 MB | 1.94 s, 1,712 MB | 0.92 s, 1,999 MB | 3.54 s, 1,219 MB |
| type-fest | 165K | 0.66 s, 2,805 MB | 2.90 s, 2,931 MB | 1.20 s, 3,197 MB | 1.60 s, 2,030 MB |
