# Diagnostics, warnings and fixes

## Reading a diagnostic

```
$ ftlc l.cpp
l.cpp:4:33: warning: 'v.push_back' inside a range-for over 'v' [-Witerator-invalidation]
  4 |     for (int x : v) if (x == 2) v.push_back(4);
    |                  -              ^^^^^^^^^^^ may reallocate 'v' while the loop iterates over it
    |                  the range-for holds iterators into 'v' for the whole loop
    help: loop over indices instead ('for (size_t i = 0; i < v.size(); ++i)'), or append after the loop
```

The first line has GCC's form (`file:line:col: error|warning: message [-Wname]`), so editors and build tools read
it. Labels under the source show the parts involved; `help:` says what to do.

```
$ ftlc -c s.cpp
s.cpp:2:49: error: static assertion failed: a pixel is 4 bytes
  2 | template <class T> struct Pixel { static_assert(sizeof(T) == 4, "a pixel is 4 bytes"); T rgba; };
    |                                                 ^^^^^^^^^^^^^^ false
    note: in instantiation of 'Pixel<unsigned short>'
  3 | Pixel<std::uint16_t> p;
    |                      - required from here
```

## Fixes

```
$ ftlc t.c
t.c:4:5: error: use of undeclared identifier 'prinft'
  4 |     prinft("%d\n", count);
    |     ^^^^^^ did you mean 'printf'?

1 error; ftlc --fix fixes 1
```

`ftlc --fix` applies only fixes FTLC is sure of; a suggestion with two reasonable answers (`=` or `==`?) is shown and left to you.

## Warnings

Many warnings are on by default; `-Wall` adds more, `-Wextra` a few more, `-Weverything` all but `-Wperf` and
`-Winclude`. Each prints its name: `-Wno-<name>` turns it off, `-Werror=<name>` makes it an error;
`#pragma GCC diagnostic` works. FTLC also finds common C++ mistakes, on by default:

- `dangling`: a reference, pointer or view that outlives what it points to.
- `use-after-move`: a variable used after it was moved from.
- `iterator-invalidation`: a container changed while iterators into it are in use.
- `resource-copy`: a class that frees a member in its destructor but copies it implicitly.
- `unused-raii`: a lock or guard with no name, gone at the end of its statement.
- `joinable-thread`, `bad-comparator` (`<=` in a sort), `int-division`, `infinite-recursion`, `self-assign`.

`-Wall` adds `unreachable-code`, `duplicated-branches`, `implicit-fallthrough`, `missing-override`,
`range-loop-copy` and more (`ftlc help warnings` lists them). `-Wperf` warns about slow code (a map searched twice,
calls not inlined and why); `-Winclude` finds includes that are not needed or missing.

## JSON

`--diagnostics-format=json` prints one object per line on standard error:

```json
{"kind":"generic","severity":"error","file":"t.c","line":4,"col":5,"message":"use of undeclared identifier 'prinft'","label":"did you mean 'printf'?","notes":[],"fixits":[{"edit":"replace-span","file":"t.c","line":4,"col":5,"len":6,"text":"printf","applies":true}]}
```

Warnings also have `flag` (`"-Wunused-variable"`), some have `help`; `notes` hold `{kind, file, line, col,
message}`; a fix-it replaces `len` bytes at its place with `text`, and `applies` says whether `--fix` makes it.
Columns count bytes from 1. A command-line error (exit 2) and an internal error (exit 4) are plain text.

## Exit codes

- 0: success (warnings allowed).
- 1: errors in the program (with `-Werror`, warnings too).
- 2: a wrong command line; nothing was compiled.
- 4: an internal compiler error: please [report it](https://rysana.com/ftlc/issues).

`ftlc run` returns the program's own exit code.
