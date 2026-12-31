# The end of a file in a reference cycle

A file owns its attributes and the file below it (`f.buffer`, `f.buffer.raw`),
so a program can put it in a cycle: `f.me = f`. Until 2026-12-30 no file was
registered with the collector. Such a file was never freed, what it had
buffered was never written and its descriptor stayed open.

## What happens now

- `open`, `fdopen` and a lower layer register the file when it is complete.
  The files of the standard streams last for the whole run and stay out.
- A file that is neither closed nor detached has a pending finalizer, as an
  instance with `__del__` has. The collector holds the batch, starts the world
  again, runs the finalizers, and judges the batch once more.
- The finalizer marks the header first, then closes the file. The exception on
  its way is put aside meanwhile, and an error of the close goes to
  `sys.unraisablehook`, as in CPython.
- The files of one chain share one C stream. The upper file hands the close
  down, and each closed file gives up the stream, so it is closed once whatever
  file is finalized first. This is better than CPython 3.15, which finalizes the
  three objects one by one: when a lower one comes first, the upper one finds
  itself closed and silently drops what it had buffered.
- After the finalizers the collector empties the slots and frees the files.
  The deallocator closes only a file whose finalizer is still pending, which
  is the ordinary case of a last reference that goes away.
- A concurrent scan of a file asks for a stop: the lower layer is stored,
  replaced and given away after the file is registered.

## What is proved

[`file_retirement.py`](../pcc/proof/file_retirement.py) reads the branches of
the runtime functions through
[`extract_file_retirement.py`](../pcc/proof/extract_file_retirement.py). Another
branch, order or caller changes the translation, and the proof fails.

- For every inactive chain that the constructors can make, and every
  order of finalizers, the stream is closed exactly once if it was open.
- When the collector's question says that nothing is pending, the deallocator
  closes nothing.
- The exception that was on its way is the same after the finalizer, and an
  error of the close is reported once.

The steps themselves are assumed: that `fclose` writes the buffer, that
storing to a slot works, and that the collector's verdict is right. The verdict
has its own proofs. Two threads that close the same file at once are outside
this model, as they were before.

## Tests

- `tests/proof/test_file_retirement.py`: the claims restated, broken runtimes
  and the independent checker.
- `tests/python/test_gc_file_finalizer.py`: the runtime's own bodies over real
  descriptors, every order of three layers.
- `tests/python/test_gc_type_ownership_matrix.py`: registration, visits and
  release of a file, with no type left open.
- `tests/python/test_gc_file_cycle_native.py`: a compiled program next to
  CPython, with the same descriptors and reports, and with every buffer written.
  It needs a runtime archive.

Follow-up: [native stream custody at publication, detach and close](gc-file-stream-custody.md)
extends the sequential result to the synchronized local close-right model.
Concurrent I/O borrowers and linked-library recode remain outside that cut.
The [active native I/O retirement proof](gc-file-active-io.md) extends it
to admitted native borrowers and deferred GC close.
