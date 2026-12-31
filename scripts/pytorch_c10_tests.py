#!/usr/bin/env python3
"""Compile PyTorch's c10 with pcc, then build and run c10's own tests.

    python scripts/pytorch_c10_tests.py --source SRC --config CFG --out OUT [--reference clang++] [NAME ...]

SRC is an unmodified PyTorch tree and CFG holds its configured headers. The
compiler is host pcc, or the native one that --compiler names. Each source of
c10's CPU core becomes one object. Each test program is one test file with all
of these objects and pcc's runtime, which has the C library. pcc's own linker
makes it, on macOS arm64. PCC_RUNTIME_ARCHIVE names a runtime that is built
already. With --reference
another compiler builds the same programs, and the printed text must be equal.
For another --target the script counts the sources that compile, also of the tests.

GoogleTest, fmt and cpuinfo are submodules, which a source archive does not
hold. tests/cpp/fixtures/pytorch_c10 has small stand-ins for the parts that c10
uses. --no-stand-ins leaves them out and only counts the sources that compile.

c10 has branches for Clang, GCC and MSVC only, so IDENTITY selects Clang's.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
STAND_INS = ROOT / 'tests/cpp/fixtures/pytorch_c10'
TARGET = 'arm64-apple-darwin'
IDENTITY = ('__clang__=1', '__clang_major__=16', '__clang_minor__=0', '__clang_patchlevel__=0',
            '__GNUC__=4', '__GNUC_MINOR__=2', '__GNUC_PATCHLEVEL__=1')


def sources(tree, library):
    """The sources of the CPU core, or those of its tests."""
    if library:
        return sorted(path for part in ('core', 'mobile', 'util') for pattern in ('*.cpp', '*/*.cpp')
                      for path in (tree / 'c10' / part).glob(pattern))
    return sorted((tree / 'c10/test').rglob('*.cpp'))


def name_of(tree, path):
    relative = path.relative_to(tree) if path.is_relative_to(tree) else Path(path.name)
    return '_'.join(relative.with_suffix('').parts)


def compile_unit(options, path, out, reference=False):
    """Emit one object. The first line that names an error, or None."""
    item = out / (name_of(options.source, path) + '.o')
    item.unlink(missing_ok=True)
    includes = [options.config, options.config / 'aten/src', options.source]
    if not options.no_stand_ins:
        includes.append(STAND_INS)
    defines = [] if '/c10/test/' in str(path) else ['C10_BUILD_MAIN_LIB']
    if reference:
        command = [options.reference, '-std=c++20', '-O1', '-w', '-c', str(path), '-o', str(item)]
        command += ['-I%s' % i for i in includes] + ['-D' + d for d in defines]
    else:
        includes[2:2] = [ROOT / 'pcc/include/cpp', ROOT / 'pcc/include/common']
        command = [options.compiler] if options.compiler else [sys.executable, '-m', 'pcc']
        command += [str(path), '--backend', 'self', '--no-cache', '--target', options.target,
                    '--cpp-arg=-std=c++20']
        command += ['--cpp-arg=-I%s' % i for i in includes] + ['--cpp-arg=-D' + d for d in (*IDENTITY, *defines)]
        command.append('--emit-obj=%s' % item)
    done = subprocess.run(command, capture_output=True, text=True, errors='replace', timeout=options.timeout,
                          env=dict(os.environ, PYTHONPATH=str(ROOT)))
    if done.returncode == 0 and item.exists():
        return None
    lines = (done.stderr + done.stdout).splitlines() or ['status %d' % done.returncode]
    return next((line for line in lines if re.search('rror|unsupported', line)), lines[-1])


def compile_all(options, paths, out, reference=False):
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(options.jobs) as pool:
        errors = list(pool.map(lambda path: compile_unit(options, path, out, reference), paths))
    for path, error in zip(paths, errors):
        if error is not None:
            print('FAIL', name_of(options.source, path), error[:300], flush=True)
    return {name_of(options.source, path) for path, error in zip(paths, errors) if error is None}


def link(options, objects, program, reference):
    if reference:
        subprocess.run([options.reference, *map(str, objects), '-o', str(program)], check=True)
        return
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.driver.cli_program_link import link_with_runtime, runtime_archive
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    support = CEvaluator(target_triple=TARGET)._cxx_allocation_support_units([('unit.cpp', '', None, [])])
    program.write_bytes(link_with_runtime(
        [*(path.read_bytes() for path in objects), *(emit_owned_object(unit[1], TARGET) for unit in support)],
        runtime_archive(TARGET), TARGET))
    program.chmod(0o700)


def run(program):
    """The status of a test program and its text without the times that it took."""
    try:
        done = subprocess.run([str(program)], capture_output=True, text=True, errors='replace', timeout=300, cwd=program.parent)
    except subprocess.TimeoutExpired:
        return 'timeout', ''
    return done.returncode, re.sub(r'\(\d+ ms[^)]*\)', '', done.stdout)


def build(options, tests, reference=False):
    """Status and text of each test program that this compiler builds."""
    out = options.out / ('reference' if reference else 'pcc')
    library = sources(options.source, library=True)
    made = compile_all(options, library, out / 'lib', reference)
    print('%s: %d of %d c10 sources' % (out.name, len(made), len(library)), flush=True)
    if options.no_stand_ins:
        return None
    units = [*tests, STAND_INS / 'runner.cpp']
    ready = compile_all(options, units, out / 'test', reference)
    print('%s: %d of %d test sources' % (out.name, len(ready - {'runner'}), len(tests)), flush=True)
    if options.target != TARGET:
        return None
    results = {}
    for path in tests:
        name = name_of(options.source, path)
        if name not in ready:
            continue
        program = out / name
        try:
            link(options, [out / 'test' / (name + '.o'), out / 'test/runner.o', *sorted((out / 'lib').glob('*.o'))],
                 program, reference)
        except Exception as error:  # Report it and go on with the other programs.
            print('LINK', name, str(error)[:300], flush=True)
            continue
        results[name] = run(program)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--compiler', help='a native pcc instead of host pcc')
    parser.add_argument('--reference', help='another C++ compiler to compare with')
    parser.add_argument('--target', default=TARGET, help='compile for this target; only the default one is linked and run')
    parser.add_argument('--no-stand-ins', action='store_true', help='count the sources that compile without them')
    parser.add_argument('--jobs', type=int, default=2)
    parser.add_argument('--timeout', type=int, default=600, help='seconds for one source')
    parser.add_argument('names', nargs='*', help='run only the tests whose name has one of these parts')
    options = parser.parse_args()
    for name in ('source', 'config', 'out'):
        setattr(options, name, getattr(options, name).resolve())
    sys.path.insert(0, str(ROOT))
    tests = [path for path in sources(options.source, library=False)
             if not options.names or any(part in path.name for part in options.names)]
    results = build(options, tests)
    if results is None:
        return 0
    expected = build(options, tests, reference=True) if options.reference else None
    good = 0
    for name, (status, text) in results.items():
        same = expected is None or expected.get(name) == (status, text)
        good += status == 0 and same
        print('ok  ' if status == 0 and same else 'DIFF' if status == 0 else 'FAIL', name,
              (text.splitlines() or [''])[-1], flush=True)
    print('%d of %d test programs pass%s' % (good, len(tests), ' and print the same text' if expected is not None else ''))
    return 0 if good == len(tests) else 1


if __name__ == '__main__':
    raise SystemExit(main())
