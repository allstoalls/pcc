# Native optional-field AST rebuild correctness incident

Status: **open compiler correctness defect; production source workaround merged.**
Do not count the workaround as a compiler root-cause correction.

On December 6, CI #699 reported native failures in `c_codegen`,
`type_infer`, and `cli_bootstrap`. The preceding source narrowing change
rebuilt nested statement nodes using `dataclasses.replace`. The failure was
observed with the compiler from f67cc992, independently of the opt-in host
preload process pool. The earlier d851e717 compiler successfully processed
the same c_codegen worker input.

Commit a25f2505b avoids rebuilding nested blocks: it scans original AST
bindings, skips only the candidate assignment target, and conservatively
rejects non-parameter receivers and nonlocal bindings. The fixed-source Stage1
compiled all three affected native manifests. The c_codegen indexed output
was byte-identical to the old successful native output; type_infer and
cli_bootstrap matched the host. The c_codegen host output differed by one
NaN-sign byte from both native outputs; do not claim full host parity.

The native compiler's underlying correctness defect remains open. The source
rewrite is intentionally not evidence that native dataclass reconstruction,
field access, or ownership is generally correct. Acceptance requires an
independently established compiler-level cause, a compiler-level correction,
and a regression that establishes semantic parity without relying on the
source workaround. No complete Stage2 or Stage3 qualification is implied.
