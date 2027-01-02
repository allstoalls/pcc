# Notices

FTL TS is © 2026 Rysana, Inc. and licensed under the [MIT License](LICENSE). It is a port of other work, and those parts keep their licenses:

- **TypeScript** © Microsoft Corporation, Apache-2.0. The code in `src/` (outside `rt`, `support`, `tools` and `cli`) is a C++ port of the native TypeScript compiler (written in Go; version 7.2.0-dev.20261208.1), and was changed throughout. In the published source, each of these files says so at its top. The declaration files in `src/lib/libs.txt`, the helper functions in `src/lib/helpers.js` that some JavaScript needs, the diagnostic messages and their translations, and the texts of `--all` come from TypeScript too. [License](src/licenses/TypeScript-LICENSE.txt), [third-party notices](src/licenses/TypeScript-NOTICE.txt).
- **tsrs** © 2026 Max Schwenk and the tsrs contributors, Apache-2.0. Itself a port of TypeScript. Several of the checker's optimizations follow its notes. [License](src/licenses/tsrs-LICENSE.txt), [notice](src/licenses/tsrs-NOTICE.txt).
- **tsc-rs** © 2026 T3 Tools Inc., MIT AND Apache-2.0. Also a port of TypeScript. The cache of inferences in `src/checker/members/inference.cpp` closely follows its `infer_memo.rs` (when a walk is worth keeping, what may be kept, and how nested ones are repeated), and so does the caching of contextual types in `src/checker/members/checker.cpp` in part. It is also the reference that FTL TS is tested against. [License](src/licenses/tsc-rs-LICENSE.txt) (MIT); its parts from TypeScript are under TypeScript's license, above.
- **Bun** © Oven, MIT. A reference for the design, and used for comparison; no code is copied.
- **Go**'s standard library © The Go Authors, BSD-3-Clause: `src/rt` follows the behavior of its strings, slices and maps packages. [License](src/licenses/Go-LICENSE.txt).
- **Unicode** data tables in `src/stringutil` and `src/scanner`: [License](src/licenses/Unicode-LICENSE.txt).

The logos of Rysana, Inc. are not covered by any of these licenses. `ftl-ts --licenses` prints this file and the licenses of all that is in the executable.
