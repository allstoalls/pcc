# Using ftl-ts

```
ftl-ts                           # check and write the project of the nearest tsconfig.json
ftl-ts -p <path>                 # that config file, or the tsconfig.json in that folder
ftl-ts [options] a.ts            # files, with options from the command line only
ftl-ts --noEmit                  # only check
ftl-ts --build                   # projects that refer to each other, up to 4 at once
ftl-ts --noEmit --watch          # and again after each change
ftl-ts --init                    # writes a tsconfig.json
ftl-ts --help                    # the other options
```

With `--incremental` (or `incremental` or `composite` in the config), the results are saved next to the config, in `tsconfig.ftl.tsbuildinfo`. When nothing has changed, the next run prints the same again after a few milliseconds. After a change, it checks that file, and those that import it only if its declarations are different now: what its `.d.ts` file would say. The errors of all others are repeated. The file is not the `.tsbuildinfo` of `tsc`, which is neither read nor written, and `tsBuildInfoFile` is ignored. `*.tsbuildinfo` in `.gitignore` covers it. Delete it at any time.

`--watch` looks at what the last check read, looked for or listed, so that installing a package or changing a config counts too. While it waits, it needs about 10 MB. Outside Linux it looks twice a second; in WebAssembly there is no `--watch`.

`--locale de` gives the messages in another language, as far as TypeScript has translated them. The help is in English.

| exit code | |
| --- | --- |
| 0 | no errors |
| 1 | a mistake on the command line, something that is not supported, or files that were not written, also because of errors |
| 2 | there are errors |
| 70 | `ftl-ts` could not finish: out of memory, code nested too deeply, or a bug. It says which on stderr |

Errors go to stdout, in color when that is a terminal; `--pretty`, `NO_COLOR` and `FORCE_COLOR` work as in `tsc`.

It uses one thread for each CPU, or as many as the container may use; `--threads <n>` sets another number. In programs with more than 20,000 syntax nodes to check, timing decides which checker takes which file, and checkers that run out of files help with the files of others. A few errors in TypeScript depend on what was checked first; `--checkers <n>` keeps the split the same in every run.

## What works, and what does not

It follows TypeScript `7.2.0-dev.20261208.1`, which is 7.1.1-rc and 17 more changes. Other versions of TypeScript report other errors in places, so compare with that one.

**What works:** everything that `tsc --noEmit` reports, including the errors of `--declaration` and `--isolatedDeclarations`, project references whose output exists, `--watch`, `--build`, `--init`, `--locale`, `--showConfig`, `--listFiles`, `--explainFiles` and `--traceResolution`. Also what `tsc` writes: JavaScript as ES modules or CommonJS for ES2015 or newer, JSX in every mode, decorators with `--experimentalDecorators`, declarations, and source maps for both.

The files that it writes do the same as those of `tsc`, and do not look the same: they are the source with changes, so that your line breaks, spaces and comments stay as they were.

**What does not work**, and says so with exit code 1. The other files of the project are written:

- some new syntax for older targets: decorators without `--experimentalDecorators` before `esnext`, `using` outside of functions before `esnext`, `accessor` fields before `es2022`, `super` in static fields before `es2022`, async generators and `for await` before `es2018`, `**=` before `es2016`, and a few rare forms;
- declarations of JavaScript files that are CommonJS, or have a method with `@overload`;
- ES5, AMD, UMD and SystemJS, which TypeScript 7 has dropped too;
- `--build --watch`, `--runExternalCode`, profiles and traces, also when a config asks for them.

There is no language server and no API.

**Known differences:** a file that exists but cannot be read is left out without a message, as by tsc-rs. A circular alias error (TS2303) can be missing or extra, as it depends on the order of checking. When a file has `export * as f` and another file adds an interface `f` to that module, an assignment to the type of the module can lack an error. These end the run with a message: code nested more than about 10,000 levels deep, a file larger than 512 MB, and a program that needs more than 12 GB, or nearly all the memory that the machine or container has.

## Platforms

| binary | |
| --- | --- |
| `ftl-ts-x64-linux` | Linux on x64, any distribution, also in a container or WSL 2 |
| `ftl-ts-x64-windows` | Windows on x64, experimental |
| `ftl-ts-a64-linux` | Linux on ARM64, experimental |
| `ftl-ts-a64-macos` | macOS on Apple silicon, experimental |
| `ftl-ts-wasm32-wasi.wasm` | WebAssembly with WASI, for hosts that give it a large stack |

Most x64 processors have AVX2 and BMI2 since 2013. For x64 Linux machines without AVX2 or BMI2, [build the portable version from source](build.md) on a machine that can run FTLC. The build for ARM64 Linux was tested in emulation only so far. For x86-64 Windows, follow the [manual installation steps](../readme.md#install) for the experimental `ftl-ts-x64-windows` binary. File names count as case-sensitive, also on macOS.
