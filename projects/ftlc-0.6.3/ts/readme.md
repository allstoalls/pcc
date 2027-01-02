# FTL TS

FTL TS (`ftl-ts`) is a fast TypeScript compiler in C++, built with [FTLC](../readme.md). It takes the place of `tsc`.

- Reads `tsconfig.json`, checks TS, TSX, JS and JSON files, and prints the errors that `tsc` prints.
- Faster than tsc-rs and `bun check` in each of [our benchmarks](docs/benchmarks.md): vscode's 3.5 million lines take 0.66 s on 16 cores.
- Writes `.js`, `.d.ts` and source maps too. That part is in beta: compare what it writes with what you have.
- One static executable, with TypeScript's lib files inside.

```
$ ftl-ts --noEmit -p packages/app
src/main.ts(3,7): error TS2322: Type 'number' is not assignable to type 'string'.
```

## Install

```sh
ftlc install ts
```

On a machine without FTLC, `curl -fsSL https://ftlc.sh | bash -s -- ts` installs both. `ftlc upgrade` keeps it current with the compiler; `ftlc install ts --from-source` builds it here instead. Its binaries are in each release of FTLC, as `ftl-ts-<target>`: x86-64 Linux (2013+) and, experimental, arm64 Linux, macOS on Apple silicon, x86-64 Windows and WebAssembly. On x86-64 Windows, download `ftl-ts-x64-windows` from the [FTLC release](https://rysana.com/ftlc), verify its SHA-256 against that release's `checksums.txt`, and save it as `ftl-ts.exe` beside `ftlc.exe`. Or [build from source](docs/build.md).

## More

- Docs: [using it](docs/usage.md), with what does not work yet; [benchmarks](docs/benchmarks.md); [building it](docs/build.md)
- Issues: [rysana.com/ftlc/issues](https://rysana.com/ftlc/issues)

## License

MIT © Rysana, Inc. Large parts are derived from TypeScript (Apache-2.0) and other work: see [NOTICE.md](NOTICE.md).
