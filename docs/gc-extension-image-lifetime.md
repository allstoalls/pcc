# Native extension image ownership before import visibility

Static extension type initialization publishes its image address before
the module necessarily becomes importable. A constructor can call
`PyType_Ready` during `dlopen`. The original import path closed the
successfully opened image when symbol lookup or later code-owner allocation
failed. The Linux loader's last close calls the destructors and physically
discards the image; type registry identity does not thereby retire.

The image record and copied path are reserved before opening. The
successful handle is published into a lifetime list using CAS; no
post-open symbol or code-owner error drops that owned reference. An
already retained exact path reuses that handle. Image retention is
separate from importable code owners, so a rejected extension cannot
add its directory to module search. Only a successful symbol lookup
and code-owner allocation authorize that separate publication.
Concurrent first opens can each own a handle reference; the CAS
preserves all such references and does not allow repeated sequential
failed imports to reopen the same path. This intentionally retains
successfully opened images, even rejected extensions, until process exit.
It does not add a new module visibility or successful initialization
claim. Replacing an already retained file at the same path is not
a supported way to unload the earlier image during that process.

The proof binds the actual retained handle and import paths, the
separate module-search list, static type admission, and Linux
open/close reference guards. A successful open supplies one live loader
reference before constructors; other balanced closes cannot retire that
owned reference. The theorem assumes valid non-overflowing loader
reference counts, successful CAS progress when publication returns, and
that other callers release only the references they own. It does not
prove arbitrary foreign code or host dynamic-loader implementations.

The native regression checks ordinary C type initialization, failed
import/retry, one stable scalar type registration count and the
destructor at exit, without inspecting retired storage. The fixed-base
Linux witness uses the same loader retention helper on the older
verified runtime archive and is not a full latest-main runtime rebuild.
