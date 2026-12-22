# M1 real C-extension canary selection

Date: 2026-07-11

Machine-readable pin: [`docs/goal/m1-package-canary.json`](../goal/m1-package-canary.json)

## Claim boundary

This 48-hour-bounded probe selects a real third-party source package for M1. It
does **not** claim that pcc can build, link, import, or execute that package yet.
The selected artifact is `simplejson` 4.1.1 from the pinned PyPI sdist. The
archive SHA-256 was checked locally before extraction.

## Candidate comparison

| Candidate | Generic build surface | Init mechanism | First PCC-header boundary | Decision |
|---|---:|---|---|---|
| `simplejson` 4.1.1 | one planned C action, `simplejson/_speedups.c` | PEP 489 `Py_mod_exec`, per-module state | public Python 3.14 `PyUnicodeWriter` C API is absent | selected |
| `immutables` 0.21 | one planned C action, `immutables/_map.c` | legacy `PyModule_Create` | conflicting `PyFrame_GetCode`, then private `_PyUnicodeWriter` and trashcan APIs | rejected: does not cover PEP 489 or `PyType_FromSpec` |
| `pyahocorasick` 2.3.1 | 19 naively planned C actions; setup declares one aggregator TU | legacy `PyModule_Create` | C alternate token `and` is unavailable; planner also over-collects included `.c` files | rejected: larger generic build gap and no required init mechanism |

The source markers for the selected extension are:

```c
static PyModuleDef_Slot module_slots[] = {
    {Py_mod_exec, module_exec},
    {0, NULL}
};

return PyModuleDef_Init(&moduledef);
```

This is a PEP 489 canary, not an in-tree fixture. Nothing in compiler or runtime
dispatch names the package; the checked source guard scans those trees using the
distribution name read from the machine pin.

## Pinned source identity

```text
distribution: simplejson
version: 4.1.1
URL: https://files.pythonhosted.org/packages/source/s/simplejson/simplejson-4.1.1.tar.gz
SHA-256: c08eb9f7a90f77ae470e19a07472e9a79ebc0d1c2315d86a72767665bd5ba79f
extension: simplejson._speedups
source: simplejson/_speedups.c
source-build requirement: REQUIRE_SPEEDUPS=1
```

`REQUIRE_SPEEDUPS=1` is part of the pin because upstream otherwise permits a
pure-Python fallback when the optional extension fails. Such a fallback would
not satisfy M1.

## First phase boundaries

### Build — observed blocker

The unmodified extension was checked against the PCC C-API headers:

```text
cc -fsyntax-only -ferror-limit=1 -Wno-everything \
  -Iutils/fake_libc_include -Ipcc/py_runtime/include \
  -I/tmp/pcc-m1-canary-probe/simplejson-4.1.1 \
  /tmp/pcc-m1-canary-probe/simplejson-4.1.1/simplejson/_speedups.c

simplejson/_speedups.c:202:5: error: unknown type name 'PyUnicodeWriter'
```

The first implementation task is therefore the generic public Python 3.14
`PyUnicodeWriter` header/shim/runtime surface. It must be regressed by a second
synthetic extension and must not mention `simplejson`.

### Link — not reached

There is no link blocker result yet because the source does not compile. The M1
source-build task must compile the unmodified source first, then inspect the
first unresolved symbol and final linkage. This report deliberately makes no
link-success claim.

### Module init — not reached

The repository already has generic `PyModuleDef_Init`, `Py_mod_exec`, module
state, traverse, and clear surfaces. The package-specific
`PyInit__speedups -> Py_mod_exec` path has not run because build/link are still
blocked. The next import gate must prove it rather than infer it from source.

### Behavior — not reached under pcc

The pinned CPython source-build oracle proves the upstream extension and test
boundary are valid:

```text
simplejson.__version__ == "4.1.1"
simplejson.encoder.c_make_encoder is simplejson._speedups.make_encoder
dumps({"items": [1, "two", None], "ok": True}, sort_keys=True,
      separators=(",", ":"))
  == '{"items":[1,"two",null],"ok":true}'
loads(the_result) == the_input
```

The same nested dict/list/string boundary remains unproven under
`pcc1 --backend self --python-libpython=off` and is owned by the later M1 import
and behavior card.

## Reproduction summary

All three archives were downloaded from their pinned `files.pythonhosted.org`
URLs and checked with `shasum -a 256`. `pcc.package build-exec` was run without
`--execute` to compare generic planner shape. The three unmodified entry TUs
were then syntax-checked against PCC headers with a one-error limit. Finally,
the selected sdist was built in an isolated CPython 3.13 target with
`REQUIRE_SPEEDUPS=1`, and the behavior oracle above passed using the compiled
`_speedups.cpython-313-darwin.so`. That last result is only an upstream/oracle
check, not pcc-native evidence.
