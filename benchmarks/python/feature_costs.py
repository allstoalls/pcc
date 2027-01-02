"""Compare individual Python operations on CPython and self-backed PCC.

Run inside scripts/run_process_tree_sample.py --performance-lock. Each group
compiles once per engine. The same script then measures only its Python work,
at three sizes. This identifies candidates for a controlled A/B experiment.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import platform
import shutil
import statistics
import sys
import time

from benchmarks import bench_pcc_user as user
from scripts.run_pcc_compile_ab import _run_process, sha256_path
from scripts.verify_nolibpython import check_native_linkage

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FEATURES = HERE / "features"
SCALES = (1, 4, 16)


def groups():
    """Read the registry without importing or executing the workload."""
    result = {}
    seen = set()
    for path in sorted(FEATURES.glob("*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            if not isinstance(node, ast.Assign) or not any(
                isinstance(t, ast.Name) and t.id == "CASES" for t in node.targets
            ):
                continue
            names = [ast.literal_eval(key) for key in node.value.keys]
            if not names or path.stem in result:
                raise ValueError(f"expected one nonempty CASES in {path}")
            for name in names:
                if name in seen or not name.startswith(("python.", "core.")):
                    raise ValueError(f"duplicate or invalid feature: {name}")
                seen.add(name)
            result[path.stem] = names
    return result


def builtin_inventory():
    """Index dedicated calls, separate from incidental uses in the harness."""
    result = {}
    for group, names in groups().items():
        for name in names:
            if name.startswith("core.builtin."):
                builtin = name.removeprefix("core.builtin.")
                result[builtin] = dict(feature=name, group=group, site=group == "builtin_site")
    return dict(sorted(result.items()))


def reference_command(group, program):
    # Only help() comes from site. Keep user site packages disabled for
    # every reference, including this one.
    flags = ["-B", "-s"]
    if group != "builtin_site":
        flags.append("-S")
    return [sys.executable, *flags, str(program)]


def syntax_inventory():
    """Index syntax in workload source, excluding the runner and CASES.

    Source presence and native behavior are separate questions. A declaration
    can run before the clock starts, and the AST has no node for many binding
    rules, standard library calls or instance protocols.
    """
    families = (ast.stmt, ast.expr, ast.operator, ast.unaryop, ast.boolop, ast.cmpop,
                ast.pattern, ast.type_param)
    result = {
        child.__name__: dict(family=family.__name__, examples={})
        for family in families for child in family.__subclasses__()
        if getattr(ast, child.__name__, None) is child
    }
    for group in groups():
        path = FEATURES / (group + ".py")
        if group == "primitives":
            path = HERE.parent / "handler/primitive_ops.py"
        for item in ast.parse(path.read_bytes(), str(path)).body:
            if isinstance(item, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "CASES" for t in item.targets
            ):
                continue
            if isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant):
                continue
            for node in ast.walk(item):
                row = result.get(type(node).__name__)
                if row is not None:
                    row["examples"].setdefault(group, str(path.relative_to(ROOT)))
    return result


def inventory():
    """A case exercises a slice. It does not confer implementation status."""
    ledger = json.loads((ROOT / "specs/features/python.json").read_bytes())
    owners = {name: group for group, names in groups().items() for name in names}
    entries = {}
    for row in ledger["features"]:
        name = row["id"]
        status = row.get("implementation", row)["status"]
        if name in owners:
            route = "runtime"
        elif name.startswith("python.capi-"):
            route = "extension"
        elif status != "supported":
            route = "diagnostic"
        elif name in ("python.sys.script-executable", "python.pcc.observed-fd-wait",
                      "python.darwin-framework-imports") or name.startswith("python.asyncio."):
            route = "integration"
        else:
            route = "missing"
        entries[name] = dict(route=route, status=status, group=owners.pop(name, None))
    for name, group in owners.items():
        if not name.startswith("core."):
            raise ValueError(f"unknown ledger feature: {name}")
        entries[name] = dict(route="runtime", status="supplemental", group=group)
    return entries


def prepare(group, directory):
    """Keep the worker, group and its sibling imports away from the checkout."""
    directory.mkdir()
    for source, filename in [(FEATURES / "_run.py", "run.py"),
                             (FEATURES / (group + ".py"), "subject.py")]:
        shutil.copyfile(source, directory / filename)
    # Only copy helpers referenced by the selected group. A group name need
    # not match the helper name (classes imports class_support).
    imports = ast.walk(ast.parse((directory / "subject.py").read_bytes()))
    local = set()
    for node in imports:
        if isinstance(node, ast.Import):
            local.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            local.add(node.module)
    for support in FEATURES.glob("*_support.py"):
        if support.stem in local:
            shutil.copyfile(support, directory / support.name)
    for package in FEATURES.glob("*_support"):
        if package.is_dir() and any(name and name.split(".", 1)[0] == package.name for name in local):
            target = directory / package.name
            target.mkdir()
            for child in package.glob("*.py"):
                shutil.copyfile(child, target / child.name)
    if group == "primitives":
        for name in ("primitive_ops.py", "primitive_receiver.py"):
            shutil.copyfile(HERE.parent / "handler" / name, directory / name)
    return directory / "run.py"


def parse_output(text, names, size):
    expected = {(name, scale * size) for name in names for scale in SCALES}
    rows = {}
    for line in text.splitlines():
        name, count, answer, elapsed = line.split()
        key = name, int(count)
        if key not in expected or key in rows or int(elapsed) <= 0:
            raise ValueError(f"invalid measurement: {line}")
        rows[key] = int(answer), int(elapsed)
    if rows.keys() != expected:
        raise ValueError(f"missing measurements: {sorted(expected - rows.keys())}")
    return rows


def summarize(samples, batches):
    """Never give a timing to an operation whose answer differs."""
    reference = samples[0]["cpython"]
    results = []
    for (name, count), (answer, _) in reference.items():
        key = name, count
        for sample in samples:
            for engine, values in sample.items():
                if values[key][0] != answer:
                    raise ValueError(f"{name}({count}) {engine} returned {values[key][0]}, expected {answer}")
        times = {engine: [row[engine][key][1] for row in samples[1:]]
                 for engine in samples[0]}
        ns = {engine: statistics.median(values) / (count * batches)
              for engine, values in times.items()}
        checksums = {engine: [row[engine][key][0] for row in samples] for engine in samples[0]}
        results.append(dict(feature=name, count=count, checksum=answer, checksums=checksums, samples_ns=times,
                            ns_per_iteration=ns, relative_time={engine: value / ns["cpython"]
                            for engine, value in ns.items() if engine != "cpython"}))
    return results


def invoke(command, env, directory, timeout):
    start = time.perf_counter_ns()
    run = _run_process(command, env=env, cwd=directory, timeout=timeout)
    wall = time.perf_counter_ns() - start
    if run.returncode or run.stderr:
        raise RuntimeError(f"{command[0]} exited {run.returncode}: {run.stderr[-1500:]}")
    return run.stdout, wall


def compile_program(directory, root, archive, driver, program, timeout, *, host, libraries=(), timed=False,
                    symbols=False):
    """Compile the same input without borrowing a module or executable cache."""
    env = user.environment(directory, root, archive, host=host)
    env.update(PCC_MODULE_OBJECT_CACHE_DIR="off", PCC_LIBRARY_LINK_CACHE_DIR="off",
               PCC_RUNTIME_LINK_CACHE_DIR="off", PCC_HOST_PYTHON="/nonexistent",
               PCC_HOST_PCC="/nonexistent")
    if libraries:
        env["PCC_PACKAGE_SITE"] = str(libraries[1].parent)
    image = directory / "program"
    if symbols and sys.platform == "linux" and platform.machine() == "x86_64":
        # Same image, but its function names come in a file beside it. A
        # Mach-O image carries its own.
        env["PCC_OWNED_ELF_FUNCTION_MAP_FOR"] = str(image)
    command = [*driver, "--backend=self", "--no-cache", str(program), "-o", str(image)]
    if timed:
        metrics, (_, diagnostics) = user.measure(command, env, directory, "build", timeout)
        if diagnostics:
            raise RuntimeError(f"{command[0]} wrote compiler diagnostics: {diagnostics[-1500:]}")
    else:
        _, elapsed = invoke(command, env, directory.parent, timeout)
        metrics = dict(elapsed_ns=elapsed)
    return image, dict(command=command, libraries=check_native_linkage(image), **metrics)


def compare(group, names, out, root, archive, drivers, *, size, batches, repeats, timeout,
            extension_dirs=None, symbols=False):
    out.mkdir()
    if extension_dirs:
        from benchmarks.python.capi_features import measured_sources

        source = out / "src"
        source.mkdir()
        program = source / "run.py"
        shutil.copyfile(FEATURES / "_run.py", program)
        libraries = measured_sources(group, source, *extension_dirs)
    else:
        program = prepare(group, out / "src")
        libraries = ()
    paths = [*program.parent.rglob("*.py"), *libraries, archive, Path(sys.executable), Path(__file__)]
    commands = {"cpython": reference_command(group, program)}
    build = {}
    paths.extend(Path(driver[0]) for driver in drivers.values())
    inputs = {str(p): sha256_path(p) for p in paths}
    for label, driver in drivers.items():
        image, build[label] = compile_program(
            out / label, root, archive, driver, program, timeout,
            host=label == "pcc0", libraries=libraries, symbols=symbols,
        )
        inputs[str(image)] = sha256_path(image)
        commands[label] = [str(image)]
    order = list(commands)
    samples, launches = [], []
    env = user._program_environment(out)
    for _ in range(repeats + 1):
        row, launch = {}, {}
        for engine in order:
            cmd = [*commands[engine], str(size), str(batches)]
            run_env = env.copy()
            if libraries:
                host = engine == "cpython"
                library = libraries[0 if host else 1]
                run_env["PYTHONPATH" if host else "PCC_PACKAGE_SITE"] = str(library.parent)
                cmd.append(str(library))
            stdout, launch[engine] = invoke(cmd, run_env, out, timeout)
            row[engine] = parse_output(stdout, names, size)
        samples.append(row)
        launches.append(launch)
        order = order[1:] + order[:1]
    if any(sha256_path(Path(p)) != digest for p, digest in inputs.items()):
        raise ValueError("feature benchmark input changed during execution")
    return dict(inputs=inputs, compile=build, launches_ns=launches, commands=commands,
                results=summarize(samples, batches))


def measurement_inputs(root, archive, drivers):
    """Identify source trees independently of the location of the snapshot."""
    def tree_hash(parent, paths):
        entries = {p.relative_to(parent).as_posix(): sha256_path(p) for p in paths}
        data = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
        return hashlib.sha256(data).hexdigest()

    if not (root / "pcc/__main__.py").is_file():
        raise ValueError("missing compiler source")
    suite = [Path(__file__).resolve(), HERE.parent / "bench_pcc_user.py",
             *FEATURES.rglob("*.py"), HERE.parent / "handler/primitive_ops.py",
             HERE.parent / "handler/primitive_receiver.py"]
    return dict(
        machine=platform.machine(), cpython=sha256_path(Path(sys.executable)),
        runtime=sha256_path(archive), source=tree_hash(root, (root / "pcc").rglob("*.py")),
        suite=tree_hash(ROOT, suite), drivers={k: sha256_path(Path(v[0])) for k, v in drivers.items()},
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    listing = parser.add_mutually_exclusive_group()
    listing.add_argument("--inventory", action="store_true")
    listing.add_argument("--builtins", action="store_true", help="index individual Python builtin calls")
    listing.add_argument("--syntax", action="store_true", help="index grammar nodes in workload source")
    parser.add_argument("--pcc1", type=Path)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--out", type=Path)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--group", action="append", choices=groups())
    selection.add_argument("--extension", help="one counted C API feature or capsule-lifetime")
    parser.add_argument("--reference", type=Path, help="verified CPython reference directory")
    parser.add_argument("--owned", type=Path, help="verified PCC extension directory")
    parser.add_argument("--driver", choices=("both", "pcc0", "pcc1"), default="both")
    parser.add_argument("--size", type=int, default=64)
    parser.add_argument("--batches", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--timeout", type=int, default=420)
    args = parser.parse_args(argv)
    if args.inventory or args.syntax or args.builtins:
        rows = builtin_inventory() if args.builtins else syntax_inventory() if args.syntax else inventory()
        print(json.dumps(rows, indent=2))
        return
    if not (args.source_root and args.archive and args.out):
        parser.error("supply --source-root, --archive and a fresh --out")
    if min(args.size, args.batches, args.repeats, args.timeout) < 1 or args.size % 16:
        parser.error("use positive limits and a multiple of 16 for --size")
    drivers = {}
    if args.driver != "pcc1":
        drivers["pcc0"] = [sys.executable, "-B", "-m", "pcc"]
    if args.driver != "pcc0":
        if not args.pcc1:
            parser.error("supply the native --pcc1 image")
        check_native_linkage(args.pcc1.resolve(strict=True))
        drivers["pcc1"] = [str(args.pcc1.resolve(strict=True))]
    root = args.source_root.resolve(strict=True)
    archive = args.archive.resolve(strict=True)
    options = dict(size=args.size, batches=args.batches, repeats=args.repeats, timeout=args.timeout)
    selected = groups()
    extension_dirs = None
    if args.extension:
        if not (args.reference and args.owned):
            parser.error("--extension requires --reference and --owned")
        from benchmarks.python import capi_features

        if args.extension != "capsule-lifetime" and args.extension not in capi_features.cases():
            parser.error("unknown C API feature")
        extension_dirs = (args.reference, args.owned)
        selected = {args.extension: [args.extension]}
    elif args.reference or args.owned:
        parser.error("--reference and --owned require --extension")
    out = args.out.resolve()
    out.mkdir(parents=True)
    inputs = measurement_inputs(root, archive, drivers)
    report = dict(inputs=inputs, schema="pcc.python-feature-costs.v1", python=sys.version, platform=sys.platform,
                  source_root=str(root), groups={}, settings=options)
    manifest = out / "report.json"
    if manifest.exists():
        parser.error("use a fresh output directory")
    requested = args.group or selected
    if len(set(requested)) != len(requested):
        parser.error("specify each group once")
    for name in requested:
        print("Checking", name, flush=True)
        try:
            result = compare(name, selected[name], out / name, root, archive, drivers,
                             extension_dirs=extension_dirs, **options)
            if inputs != measurement_inputs(root, archive, drivers):
                raise ValueError("feature suite, compiler or runtime changed")
        except Exception as exc:
            report["failure"] = dict(group=name, error=str(exc))
            manifest.write_text(json.dumps(report, indent=2) + "\n")
            raise
        report["groups"][name] = result
        manifest.write_text(json.dumps(report, indent=2) + "\n")
        for item in result["results"]:
            if item["count"] == args.size * SCALES[-1]:
                ratios = " ".join(f"{k}={v:.2f}x" for k, v in item["relative_time"].items())
                print(item["feature"], ratios, flush=True)


if __name__ == "__main__":
    main()
