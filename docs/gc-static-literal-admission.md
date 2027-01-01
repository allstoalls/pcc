# Static literal admission before module-ready publication

The generated literal initializer registers the static string, bytes,
float, untagged integer and constant tuple image objects. The prior initializer stored its
done flag before these calls and ignored the signed registration results.
In particular, an allocation failure in the managed-pointer index could
return normally without all literal keys, and a second entrant could observe
the early flag while the first registration was still in progress.

The initializer now acquires the ready flag, accumulates every negative
registration result, and publishes the ready flag with a release store only
on the all-admitted branch. A rejected result traps: this void initializer
has no error return that module lifecycle callers could propagate, so a
normal continuation with missing provenance is not admitted. Concurrent
first entrants can repeat the registration of the same immutable image
objects; the exact-index register transaction admits duplicate keys without
duplicating membership. The guard does not make unloadable image storage
immortal; its lifetime and unloading/lease protocol remain separate proof
obligations.

The proof extracts the actual generator's five result-folding loops,
failure branch and ready-store ordering. It proves that any actual negative
result prevents normal ready publication, and that a normal ready
publication implies no rejected result. Emitted IR is checked for program
and C-ABI library initializers on the supported target shapes. In the Linux
isolated native test, PCC emits the actual initializer body as machine code;
a controlled registrar returns an error or suspends the first entrant. An
error cannot return normally, and a second entrant cannot return before
all registrations in one invocation have completed. This test controls
registrar outcomes and is not a claim that an operating system allocation
failure occurred in the full native application.
