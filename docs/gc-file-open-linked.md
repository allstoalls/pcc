# The direct linked text open fallback and GC retirement

The previous [linked native parent proof](gc-file-linked-active-io.md)
covers a native parent whose reconfigure operation publishes a private
TextIOWrapper. There is another route: native open/fdopen can construct a
binary native FILE and return a linked TextIOWrapper directly for a codec
or error handler implemented by the linked library. That wrapper, not a
native text parent, owns the close.

An exact-source dispatch model executed the original _open_text maker
and TextIOWrapper and _IOBase destructor bodies. With a busy lower,
the old model dispatched ordinary close, not the reservation. The
physical close hook was intercepted. The idle control also dispatched
ordinary close. The public ordinary wrapper and recode-owner controls
already behaved as expected.

The direct private maker marks its successfully initialized wrapper,
separately from the native-parent custody marker. Public reinitialization
can replace the old buffer; the constructor preserves the marker only for
the same buffer identity, dropping it before replacing that identity.
The private maker grants the marker only for its actual native open result. The shared base
finalization helper preserves the closed-property check, finalization flag,
and unraisable exception reporting. A direct native-open wrapper routes
retirement through the existing native reservation at its actual native
buffer. A native-parent-owned wrapper still does not close from its
own destructor; ordinary independently constructed wrappers keep
ordinary close. This changes no native runtime layout, admission count,
or callback reservation protocol, and no new scanning class.

The source-bound projection distinguishes invalid/closed, native-parent
owned, ordinary and direct native-open routes. The direct route composes
with the existing pending/closing state, one logical retirement right,
counted wrapper slot and collector mark/reclamation implications. The
source extractor now binds the exact native fallback, the private maker,
constructor, marker defaults, destructor/helper, and the previous
reservation source. As before, a legitimate owned native layer chain,
actual roots/counts, and graph synchronization remain explicit premises.
No assertion is made about competing independently constructed wrappers,
arbitrary user mutations of private markers or buffers, or all GC.

## Verification

Original Linux x86-64, atomic threaded archive, exact parent
`108adcf9b4c36edbe1ea23f3de6ef3e93568f25c`. The official runtime
builder verified copied step outputs against the new codegen identity.
The archive remained byte-identical to the parent:
`b7635c8656362601cf4f21a2a4ad2074d718cff5cb8cfcc815871719c14f254d`.
The test harness admitted the fresh receipt; it had rejected the stale
parent receipt for the updated linked standard library.

The expanded actual pcc0 fixture opens/fdopens cp1252 directly or
reconfigures a native UTF-8 parent to cp1252. Every blocked-pipe case
checks the real exited worker frame and GC return before supplying the
bytes. The idle scenarios verify exact encoded bytes after retirement.
The independently constructed BytesIO-wrapper controls still close
their lower through ordinary finalization.
The final fixture also relinquishes the last noncyclic upper reference
while the raw reader is blocked, with automatic GC disabled and no
explicit collection before the close result is observed. The collector
thread can still supply the bytes; the pending close completes after the
admitted reader leaves.

The first eager-and-cyclic candidate ELF SHA-256 (before the
public-reinitialization marker refinement) was
`34e5977851235a6dbc5d75205ec15bcb7176de5d5511673894ecc4296e9f16e5`.
Three processes at each of provenance probes 0 and 2 completed ten of
each blocked cyclic, blocked last-reference, and idle-write case for
each route (direct and recode): 360 native cases total, plus 120 ordinary
wrapper controls. The pcc0 test completed in 203.93 seconds; pcc1 did
not run. The earlier cyclic-only fixture also passed in 158.38 seconds.

The host source model rejected the old direct dispatch in the busy and
idle cases, retained the ordinary/recode controls, and accepts the new
dispatch and closed/failing-close controls (four tests). The combined
source/model regression run passed 28 selected cases; the additional
closed/failure control passed in the final four-case source model run.
Before the identity refinement, the project checker accepted 1,328
declarations in 38 modules; the combined kernel and independent
checkers accepted 1,555 and 1,660 declarations, respectively.

The identity-refined final fixture additionally checks same-buffer public
reinitialization retains the private native reservation marker, and
replacement with an ordinary BytesIO drops it. It collects the resulting
wrapper and observes the new buffer closed via ordinary finalization,
while retaining the original native buffer separately until explicit close.
The final candidate passed the entire expanded pcc0 fixture (240.10 s):
the previous 480 scenarios plus 60 reinitialization controls. Exact final
ELF SHA-256:
`dae0d9eca442b2840e762917fa79a03e436ba918cacfcf8303f70346ae301315`.
The final source/model run passed all 31 selected regressions, including
the source controls rejecting a stale marker after buffer identity change;
two standalone independent-certificate pytest cases were deselected in
that run.
The final combined project checker accepted 1,559 declarations in
46 modules, and the independent certificate checker accepted 1,664.
Certificate SHA-256:
`a1f8e9360baa2ac2de437b4666fea1471132d664eed280d6a5f9c0bc6134f27d`.
This includes linked and native I/O lease, FILE retirement, recode custody,
stream custody, and their imported collector proof modules.
