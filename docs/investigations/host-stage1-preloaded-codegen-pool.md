# Opt-in Linux host Stage1 preloaded codegen pool

This experiment amortizes CPython worker imports, not compiler work. It is
disabled by default. Set `PCC_HOST_PRELOAD_CODEGEN_POOL=1` for a guarded Linux
CPython Stage1 using ordinary singleton indexed-direct-object manifests.
The owner runs the same resource admission loop and forks a fresh child per
module, rather than reusing a mutated compiler or forking the live
coordinator. It charges the coordinator, owner and all child RSS to the
existing process-tree watchdog; direct-parent identity, completion/peak
reports, retry, cancellation and the original time/RSS limits are preserved.
Native Stage2, other hosts, unguarded compilation and unsupported worker
routes continue using the existing implementation.

## Measured full Stage1

Linux x86-64, CPython 3.15.2, six requested worker slots, hard tree RSS
limit 6 GiB, 766 identical module tasks, IR optimization disabled, owned
runtime and self backend. Source code commit 44168ff42f77ed7fe9f7020941e9f06f299da035,
based on f67cc992. Runtime archive SHA256
1356174b1a6334e5194c403404acbd43cef9b53310f56d11270bea4f9a23fb0c.

| CPython bytecode cache | Disabled wall | Enabled wall | Difference | Disabled peak RSS | Enabled peak RSS |
| --- | ---: | ---: | ---: | ---: | ---: |
| Empty before and after both runs | 917.960 s | 774.451 s | -15.63% | 2,493,284,352 B | 2,630,049,792 B |
| Pre-existing host cache (warm control) | 745.714 s | 733.979 s | -1.57% | 2,600,873,984 B | 2,633,932,800 B |

Both arms in both pairs completed all 766 objects and emitted the same
pcc1 SHA256 b48fad7c14c8a965f2c8e6d7bb32c4c3fc8afbeeb7ebcf1c729df18237e52bf0.
The empty-cache sequence was disabled then enabled; the warm control was
enabled then disabled. No cache write was left in the source during either
cold arm. These are measured complete process-tree wall clocks, not summed
module/CPU times. They are two cache regimes, not a five-pair statistical
claim. A separately frozen d851e717 experiment also measured 926.335 to
768.503 s with byte-identical pcc1 and the same 6 GiB cap.

The cold wall gate is met; aggregate peak RSS increased 5.49%. Warm benefit
was only 1.57%. Do not enable by default on the basis of these measurements,
and do not claim Stage2 parity, four-platform validation or improved RSS.
