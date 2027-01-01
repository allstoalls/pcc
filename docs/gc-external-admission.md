# External storage admission and static image publication

The external allocation owner is distinct from the managed-pointer index.
For both `PyObject_Init` and `PyObject_InitVar`, the failure cut is after
the initial header writes. A negative registration result returns NULL
without freeing caller-owned storage; failure to allocate or grow the
exact index leaves the key and its membership count unchanged. This is
not a claim that the caller's original pre-initialization header is unchanged.

Static C header publication, static literal recording and ASCII ready bits
must follow an accepted registration. Duplicate exact membership is an
accepted result, not an additional membership. The ASCII table contains
129 six-word (48-byte) objects; the geometry proof bounds each selected
cell within its array and separates different cells. Image lifetime and
valid storage supplied by callers are premises, not conclusions. Dynamic
loader retention, full public C API initialization and the whole collector
heap theorem remain separate obligations.

Source projections bind the actual initialization and publication bodies,
including the existing exact-index insertion projection and ASCII table
layout. Tests model the actual bodies with positive, duplicate and
negative registration results. Independent certificate rechecking covers
the external admission and image geometry lemmas. These checks alone do
not constitute a native C API end-to-end run.
