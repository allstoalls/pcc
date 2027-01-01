# Compiler cache retention

## Every persistent cache

"Checkout" says whether checkouts with equal inputs find each other's entries.
"Limit" says what removes entries without being asked. `sweep` is
`python -m pcc.tools.compiler_cache_retention sweep`, which nothing calls by
itself. Directories without another root are below `~/.cache/pcc`.

| Cache | Directory | Checkout | Limit |
|---|---|---|---|
| Finished steps of runtime modules ([`runtime_step_store.py`](../pcc/frontends/python/runtime_step_store.py)) | `runtime-steps` | shared | 6 GiB, least recently used |
| The checkout's own runtime build: IR, objects, step records, archive ([`runtime_step_records.py`](../pcc/frontends/python/runtime_step_records.py)) | `pcc/runtime/build_owned` | own | none, goes with the worktree |
| Module objects, exports, import answers ([`module_object_cache.py`](../pcc/frontends/python/module_object_cache.py)) | `module-objects` | shared for library modules, a program's own modules by path | 512 MiB, 8 per module |
| Library images ([`pipeline_library_link.py`](../pcc/frontends/python/pipeline_library_link.py)) | `library-link` | own, the archive is named by path and times | 512 MiB |
| Index of the runtime archive ([`pipeline_runtime_prelink.py`](../pcc/frontends/python/pipeline_runtime_prelink.py)) | `runtime-link` | own | 12 files |
| Worker objects ([`direct_object_cache.py`](../pcc/frontends/python/direct_object_cache.py)), objects of the text route, frontend IR and module graphs | `self-backend-object-cache`, or the directory a bootstrap or Tune names | objects shared, frontend IR by path | 10 GiB and 30 days, only for compiles that name a cache identity |
| IR of C and C++ units ([`c_evaluator.py`](../pcc/frontends/c/evaluator/c_evaluator.py)) | `compile-cache` | own for the host compiler, shared for one `pcc1` | 10 GiB and 30 days |
| Executables of scripts ([`cli_shared_paths.py`](../pcc/driver/cli_shared_paths.py)) | `py-run-cache` | own | 1 GiB and 30 days |
| Incremental Mach-O links, `scripts/pcc_link_macho.py` only | `macho-incremental-link` | shared | 1 GiB and 30 days |
| Parser tables of the C frontend | `$TMPDIR/pcc-ply-cache` | shared, by a version that an edit of the grammar must raise | the system's |
| Downloaded packages | `package-cache` | shared | none |
| Test runtimes and self-host stages ([`runtime_build_cache.py`](../tests/runtime_build_cache.py)) | `test-artifacts` | own | none, `sweep` |
| Measurement arms | `perf` or `PCC_PERF_HOME` | shared | none |
| Gate programs | `vthread-1m`, `gc-longrun` | shared | none |

A checkpoint of Stage1 or Stage2 and the compiled library of a wheel
(`pcc/runtime/library/TARGET.pcl`) are inputs that a caller names or an
installation carries. pcc does not write them on its own.

## Temporary directories

Workers, links and programs without a cache entry use directories in the
system's temporary directory. Each goes when its step ends, also after an
error. Only a killed process leaves one, and one of a large build holds
hundreds of megabytes. The name therefore carries the process id, as in
`pcc_py_self_pid38425_ab12cd34`
([`work_directory.py`](../pcc/tools/work_directory.py)).

The first such directory that a process makes looks for those whose process is
gone and removes them once nothing has been added to them for an hour. It starts
no further one after a second, so that a compile does not wait for a large
backlog. Directories of an earlier pcc, without a process id, go after a day. So
do all of them on Windows, where pcc does not ask about a process.
`PCC_COMPILER_CACHE_RETENTION=off` keeps them, for example to look at what a
killed build was doing.

`pcc.build` without `out_dir` makes a directory for its result. The caller owns
it, and pcc does not remove it.

## C and C++ units, scripts and incremental links

These three caches hold themselves to the limits in the table
(`limit_cache` in
[`compiler_cache_retention.py`](../pcc/tools/compiler_cache_retention.py)).
The process that has added an entry lists the cache, at most once in five
minutes, and removes what nothing used for 30 days. While the rest is above the
size, it goes on with the entries unused for longest, down to four fifths of
the size. A hit renews a file's time, and a script's at most once an hour.

Only names that the cache makes are looked at, so other files in a directory
given with `--cache-dir` stay, and so do the dumps in `llvm-dumps`. A file that
goes while another compile wants it is a miss. A script's directory goes only
under its lock. One that an earlier pcc named with 16 digits goes after 30 days,
since no driver reads it.

The limit does not apply to `PCC_PY_RUN_CACHE_DIR`, whose owner cleans it, nor
to incremental links below an object cache, which the next section covers. One
build of gRPC's C++ sources keeps about 7 GiB in `compile-cache`.

`PCC_COMPILER_CACHE_RETENTION`, `PCC_COMPILER_CACHE_MAX_UNUSED_DAYS` and
`PCC_COMPILER_CACHE_AUTO_INTERVAL_SECONDS` from the table below apply here too.

## Objects and IR behind a cache identity

The Python frontend IR cache and self-backend object cache share one bounded
lifecycle. So do the objects that codegen workers keep in the `direct`
directory of the object cache, and the graphs of modules in
`frontend-ir/module-actions`, each of which is one entry. Repository bootstraps normally use
`build/bootstrap-pytest-object-cache`; installed compilers default to
`~/.cache/pcc/self-backend-object-cache`. The cache remains content-addressed;
retention metadata never participates in compiler output keys.

Default policy:

- prune when completed entries exceed 10 GiB;
- continue toward an 8 GiB low-water mark;
- expire entries unused for more than 30 days;
- scan at most 2048 entries per automatic maintenance pass;
- run automatic maintenance at most once every five minutes per cache root.

A compile asks for automatic maintenance when its codegen workers have
finished, whether they made objects or found them.

Successful cache use writes an explicit `.pcc-last-used` marker. Filesystem
atime is not used. Readers hold adjacent leases owned by the calling compiler
process, active frontend publishers are protected by their PID-bearing lock
directory, and temporary publications are not cache entries. Pruning first
publishes an adjacent `.pcc-evict` marker and rechecks leases/locks; readers and
publishers use the inverse check-create-recheck handshake. A victim is then
renamed into a transaction directory under
`.pcc-cache-retention/quarantine` before deletion. A later pass removes both an
interrupted transaction and its eviction marker. Maintenance failure never
fails compilation—it leaves the cache intact or causes a normal cache miss and
at most one bounded diagnostic.

Automatic inventory walks are persisted by content-key cursor. They generate
the 256 possible shard names directly, list only the current shard, and stop at
the configured entry limit; they do not enumerate the complete cache on every
lookup. A limit-sized final batch uses one subsequent empty pass to certify the
end of its cycle. Before deletion, likely LRU victims re-read their access
markers and lease/lock state, so a recently used entry is not evicted merely
because its persisted inventory row predates that access.

Use the host Python associated with pcc for the manual interface:

```bash
uv run python -m pcc.tools.compiler_cache_retention status \
  --root build/bootstrap-pytest-object-cache

uv run python -m pcc.tools.compiler_cache_retention prune \
  --root build/bootstrap-pytest-object-cache --dry-run

uv run python -m pcc.tools.compiler_cache_retention prune \
  --root build/bootstrap-pytest-object-cache
```

The JSON report includes the root, selected policy, complete/protected entry
counts, bytes before/after, scan progress, deterministic victim list, reclaimed
bytes, and quarantine recovery counts.

Configuration is shared by repository and per-user roots:

| Variable | Default | Meaning |
|---|---:|---|
| `PCC_COMPILER_CACHE_RETENTION` | `on` | Set to `off` to disable automatic pruning only, of temporary directories as well. Manual status/prune remains available. |
| `PCC_COMPILER_CACHE_HIGH_BYTES` | `10737418240` | Combined high-water mark. |
| `PCC_COMPILER_CACHE_LOW_BYTES` | `8589934592` | Target after a size-triggered prune. |
| `PCC_COMPILER_CACHE_MAX_UNUSED_DAYS` | `30` | Explicit unused-age limit. |
| `PCC_COMPILER_CACHE_SCAN_LIMIT` | `2048` | Maximum entries inspected by one automatic pass. |
| `PCC_COMPILER_CACHE_AUTO_INTERVAL_SECONDS` | `300` | Minimum interval between automatic passes. |

CLI policy flags override these values for one status/prune invocation. A sole
recent entry larger than the high-water mark is retained to avoid an immediate
publish/prune loop; expired entries remain eligible. The current publisher's
entry is always explicitly protected during automatic maintenance.

## Compiled Python scripts

On POSIX the two drivers lock the directory for one script key and check
the image after taking the lock. Simultaneous cold launches share the
published executable. The lock closes on exec. A failed publication runs
its private file as a child and cleans it up on return.

A default cache hit requires a regular executable and a publication receipt.
The recorded device, inode, size, modification and status change times must
match. The driver reads at most 1025 bytes from the receipt. If either file
was replaced, edited or left incomplete, it preserves the files and runs a
fresh private compilation. Custom roots keep their one-file contract. Their
owner is responsible for the contents, and the driver rejects indirect or
empty images.

A publication holds `~/.cache/pcc/py-run-cache` to its limits, and the user
cache sweep includes it. Both check the
publication receipt and image identity, then tries the same lock without
waiting and rechecks the entry. A cache hit refreshes the directory time
at most once an hour. They skip active entries, images without receipts under
a current name, extra files, symlinks and custom `PCC_PY_RUN_CACHE_DIR` roots.
Windows keeps atomic publication without POSIX directory locks or eviction.

## What makes a worker's object stale

An object in `direct` is used again when the module's indexed IR, the target,
the `PCC_` settings that can change it and the sources of its emitter are the
same. On Darwin arm64 those sources are what that emitter can load, read from
the import statements, so an edit of the x86-64, ELF or PE backend costs no
object. An edit of a Python frontend file costs only the objects of modules
whose IR it changes. Settings for linking, tests and cache limits are not in
the key.

A caller names the emitter in `PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY`. The key
has no other name for it, so the value has to change with the emitter's
sources: use `bootstrap_object_cache_identity()`.

## Module objects

The host compiler and an installed `pcc1` also keep the object of every
compiled Python module, in `~/.cache/pcc/module-objects`. An edit to a program
then compiles the edited module, and a new program takes the library modules
it imports from programs compiled before it. This cache is separate from the
two above: their policy and their status and prune commands do not cover it.

An object is used again when the compiler, the target, the `PCC_` settings,
the module's source and the exports of the modules it depends on are the same.
What code generation asked about the rest of the program and the file system
is stored with the object and asked again. The entry module's object belongs to
one list of modules.

The lifted syntax tree, the exports and the import edges that an export worker
makes from a module are kept there too, so a compile parses only the modules
whose source changed. They are used again while the compiler, the settings and
the module's path and source are the same, and while each name in the module
stands for a module of the program exactly where it did before. A module with
star imports also needs the sources they read to be the same. One whose
definitions another module assigns has results of its own for those names.

After an edit of the compiler no object is found that way, and every module
goes through the frontend again. On arm64 macOS a worker of the host compiler
then looks for the object that the same backend made of the same IR, and runs
the backend only when there is none. The key has the backend's sources, the
module as the backend receives it, the target and the settings. What is stored
for this is a reference of about 200 bytes to the kept object, not a second
copy. The counter `multi_frontend_kept_kernel_hits` of `--profile-json` says
how many modules a compile took this way.

One file there holds what the texts of all sources say about their imports,
at most 12288 answers for each compiler and its settings. The passes that find
a program's modules scan and parse only the sources that are not in it.

| Limit | Value |
|---|---:|
| Objects, and sets of exports, kept for one module and settings | 8 |
| Total size, checked at most once every five minutes | 512 MiB |

The least recently used objects are deleted first. `PCC_MODULE_OBJECT_CACHE_DIR`
names another directory, and `off` turns the cache off. Under a memory guard
(`PCC_WORKER_TREE_STATE_PATH`) only a directory that is named there is used, so
stage builds and measurements compile everything. Builds that choose
their own object cache or checkpoints, such as Stage1, do not use it.
Deleting the directory is safe and only costs a compile.
`PCC_MODULE_OBJECT_CACHE_BYTES` sets another total size and lifts the limit
of 8 for each module.

## The compiled standard library

A wheel carries the objects and exports of the modules of `pcc/stdlib`,
compiled for its target, in one file: `pcc/runtime/library/TARGET.pcl`. A
compile looks there for what `~/.cache/pcc/module-objects` does not have, so a
program's first compile makes only the objects of its own modules. pcc never
writes the file. `PCC_LIBRARY_OBJECTS` names another one, and `off` ignores it.

An entry is used under the same rules as a kept object. The file also names
the compiler it was made with: the SHA-256 of the sources of the compiler, or
of a `pcc1` of the same release. Another compiler ignores the file, and so
does a source checkout after any edit of the compiler. A damaged entry costs a
compile.

`scripts/build_library_objects.py` makes the file. It compiles a program for
every public module and for some combinations, with a cache of its own. The
wheel build runs it after Stage1.

One object of a library module has to serve every program. A library module is
therefore compiled without facts about the program:

- Its files are named by symbols that the program defines, so that
  `__file__` and tracebacks show the installation at hand.
- Its classes count as classes that any source may subclass. A direct call of
  a method checks the receiver first.
- What library modules do to each other is in tables
  (`pcc/frontends/python/library_facts.py`), which hold whether or not a
  program has the module that does it. `scripts/gen_library_facts.py` writes
  them, and `--check` fails when they are stale.
- Its enums are always classes of `enum`.

A module that asks something about the program after all has an object for each
answer the script met. The questions and answers are in the header of every
`.pcm` file.

## Library images

On Darwin arm64 a link keeps the library part of a program, already linked, in
`~/.cache/pcc/library-link`. The library part is every module compiled from
pcc's or CPython's standard library or from `site-packages`, with the runtime
members they use. A later link with the same library modules, in any order,
places the program's own objects behind that image. So an edit of a program's
own module, or another program with the same imports, does not link the
library again.

A program with less than 1 MiB of library objects is placed behind an image of
the runtime alone, with those objects. That image holds the runtime members
that every Python program selects, and all such programs share it. A program
that does not select them, such as one written in C, takes the ordinary link.

An image is used again when the contents of its objects, the runtime archive
and the linker are the same. The archive and the linker's files are compared
by path, size, inode and times. A file carries a digest of its contents; a
damaged one is removed and made again. When no image can hold a set of
modules, a short file records that, and the ordinary link runs. The ordinary
link also makes any program that the image cannot carry: one that replaces a
library or runtime symbol, exports symbols, links other objects, has thread
locals of its own, or has more than 64 MiB of its own objects.

The executable has the segments of an ordinary link with the program's parts
in sections of their own, such as `__text_program`, and 64 MiB of unused
address space between code and data. That space takes no room in the file.

| Limit | Value |
|---|---:|
| Library objects from which they have an image of their own | 1 MiB |
| Total size of the images | 512 MiB |

An image takes about 40% of its objects' size, 105 MB for a program that
imports `asyncio`. The least recently used images are deleted first.
`PCC_LIBRARY_LINK_CACHE_DIR` names another directory, and `off` turns this
off. Deleting the directory is safe and only costs a link.
