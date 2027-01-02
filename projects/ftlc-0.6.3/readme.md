# FTLC

FTLC is a fast C23 and C++23 compiler with its own runtime and library.

- Tested against GCC and Clang on tens of millions of programs and real-world projects.
- Zero dependencies; static executables for x86-64 Linux (best support), arm64 Linux, macOS,
  Windows and WebAssembly (WASI).
- Optimizes by default and compiles on all cores, direct to machine code.
- Clear diagnostics with auto-fixes, built-in lints, and JSON form for tools.
- Make it your own: [plugins](docs/plugins.md) run your code inside the compiler, at native speed. A query, a
  grammar, a schema or a script becomes checked C++ before the optimizer sees it, so it costs nothing at run time.

## Install

```sh
curl -fsSL https://ftlc.sh | bash
```

This release has binaries for x86-64 (2013+) Linux and, experimental, arm64 Linux, macOS on Apple silicon and x86-64 Windows. On other machines, [build from source](docs/build.md).

## More

- Docs: [start here](docs/start-here.md)
- Tools: [FTL TS](ts/readme.md), a fast TypeScript compiler built with FTLC: `ftlc install ts`
- News: [rysana.com/ftlc/news](https://rysana.com/ftlc/news)
- Issues: [rysana.com/ftlc/issues](https://rysana.com/ftlc/issues)

## License

[MIT](LICENSE), with a runtime exception: programs you compile with FTLC are yours. [FTL TS](ts/readme.md), a separate
tool, has [notices of its own](ts/NOTICE.md).

FTLC and its logo are trademarks of Rysana, Inc.; please give a modified version a different name.
