# FTLC 0.4.28

PCC uses [FTLC](https://github.com/rysana-os/ftlc/tree/17864652475cad8da4daf2b5b71571fd75eecd27)
as a C++23 source target and a reference for compiler design. Python programs,
their native packages and the self-hosting compiler remain the primary workloads.

The [source lock](pcc-source-lock.json) covers the upstream Git blobs, including
all of `src/`, [LICENSE](LICENSE) and the [third-party terms](docs/apache-2.0.txt).
The pinning tool omits the agent guide because its name also selects
instructions on case-insensitive filesystems. Keep build outputs outside this tree.

Follow the [upstream build](docs/build.md) in dependency order. Compile
`src/tools/mkembed.cpp`, generate the target runtime, compile and run
`src/tools/mkimage.cpp`, then compile `src/unity.cpp` and use the result on
programs from `src/tools/train/`. Track host pcc0 and native pcc1 separately
in [#324](https://github.com/allstoalls/pcc/issues/324). A reference build
with FTLC itself only checks the inputs and expected output.
