# Build from source

With an installed `ftlc` on x86-64 Linux, from the `ts` directory:

```
mkdir -p build
ftlc -w -O3 -Isrc src/cli/main.cpp -o build/bare
ftlc -O3 src/tools/layout.cpp -o build/layout
build/layout apply build/bare src/tools/order.bin build/moved
build/moved --embed-libs build/ftl-ts
```

The first `ftlc` makes a complete program. The second makes a small tool that moves the code that runs often together, which saves about 10% of the time. The last line stores TypeScript's lib files in the program, already parsed, so that each run starts sooner. With `-march=x86-64` in the first one, you get the portable build. On ARM64 there is no tool to run: `build/bare --embed-libs build/ftl-ts` follows directly, and on macOS `build/bare` is the program.

The binaries are built this way in each release of FTLC, by the FTLC of that release, and listed in its `checksums.txt`.
