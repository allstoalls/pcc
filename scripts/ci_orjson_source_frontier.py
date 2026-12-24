"""CI-only original orjson Rust/C source frontier, not an extension build/import.

No Cargo, build.rs, procedural macro, external compiler, Python extension or
upstream test is executed here. The complete locked C dependency can produce
one owned ELF relocatable; later extension/runtime stages remain UNRUN.
"""
from __future__ import annotations

from pathlib import Path
import platform
import re
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.ci_source_frontier_support import (
    bounded_bytes,
    diagnostic_status,
    input_path,
    load_source_lock,
    materialize_snapshot,
    run_ci,
    save,
    sha256,
    source_identity,
    verify_snapshot,
)

FIXTURE = ROOT / "projects/orjson-3.13.0"
PACKAGE_STORE = ROOT / "projects/orjson-3.13.0-build-sources"
# The trusted commit -> tree association comes from the immutable Git commit
# object. Recomputing the tree verifies all archive contents and file modes.
UPSTREAM_TREE = "48b5e5df86fbfddd828ced45d309069ce985ea46"
UPSTREAM_TAR_SHA256 = "00145316d1931ddfe41d22512c90a96a4533722bf0effc562259af0aa75d0568"
LOCK_SHA256 = "d6497472fb5d57c557a6a96235fe9da9b5b7f9f53dbe60cc2d5ae9aba3355153"
UPSTREAM_REVISION = "bd00937c5c46ab20eb5d7fe1cfc034b906c4578f"
RUST_ROOTS = ("src/lib.rs", "build.rs")
C_UNIT = "include/yyjson/yyjson.c"
TARGET = "x86_64-unknown-linux-gnu"
DRIVERS = (
    "scripts/ci_orjson_source_frontier.py",
    "scripts/ci_orjson_c_object.py",
    "scripts/ci_source_frontier_support.py",
    "scripts/ci_validation_run.py",
    "scripts/run_process_tree_sample.py",
    "scripts/platform_process_watchdog.py",
)
DEFINES = (
    ("YYJSON_DISABLE_INCR_READER", "1"),
    ("YYJSON_DISABLE_NON_STANDARD", "1"),
    ("YYJSON_DISABLE_UTF8_VALIDATION", "1"),
    ("YYJSON_DISABLE_UTILS", "1"),
    ("YYJSON_DISABLE_WRITER", "1"),
    ("YYJSON_READER_DEPTH_LIMIT", "1024"),
)


def load_inputs(directory=FIXTURE):
    lock, files = load_source_lock(directory, LOCK_SHA256)
    if (lock["project"] != "orjson" or lock["version"] != "3.13.0"
            or lock["revision"] != UPSTREAM_REVISION or lock["edition"] != 2024
            or lock["rust_version"] != "1.95" or len(files) != 15
            or tuple(lock["rust_roots"]) != RUST_ROOTS or lock["c_unit"] != C_UNIT
            or tuple(map(tuple, lock["c_configuration"]["defines"])) != DEFINES):
        raise ValueError("orjson identity or bounded frontier selection differs")
    cargo = tomllib.loads(files["Cargo.toml"].decode())
    python = tomllib.loads(files["pyproject.toml"].decode())
    packages = tomllib.loads(files["Cargo.lock"].decode())["package"]
    versions = {item["name"]: item["version"] for item in packages}
    if (cargo["package"]["name"] != "orjson" or cargo["package"]["version"] != "3.13.0"
            or cargo["package"]["edition"] != "2024" or cargo["package"]["rust-version"] != "1.95"
            or cargo["package"]["license"] != lock["license"]
            or cargo["lib"]["crate-type"] != ["cdylib"]
            or cargo["features"]["default"] != []
            or python["project"]["version"] != "3.13.0"
            or python["project"]["license"] != lock["license"]
            or python["build-system"] != {"build-backend": "maturin", "requires": ["maturin>=1,<2"]}
            or versions["orjson"] != "3.13.0"
            or versions["pyo3-ffi"] != "0.29.3" or versions["pyo3-build-config"] != "0.29.3"
            or "pyo3" in cargo["dependencies"]):
        raise ValueError("original manifest/lock disagrees with extension identity")
    # These are unexecuted source declarations, not a fabricated Cargo result.
    build = files["build.rs"].decode()
    if (tuple(re.findall(r'\.define\("([^"]+)", "([^"]+)"\)', build)) != DEFINES
            or '.file("include/yyjson/yyjson.c")' not in build
            or '.include("include/yyjson")' not in build
            or "pyo3_build_config::get()" not in build
            or 'pyo3_build_config::PythonImplementation::CPython' not in build):
        raise ValueError("original build.rs C configuration/ABI provenance differs")
    return lock, files


def authenticated_package_sources(files, store=PACKAGE_STORE):
    from pcc.frontends.rust.cargo_package_sources import RootArchivePin, load_cargo_source_closure

    pin = RootArchivePin(UPSTREAM_REVISION, UPSTREAM_TREE, UPSTREAM_TAR_SHA256,
                         "orjson-" + UPSTREAM_REVISION)
    return load_cargo_source_closure(store, pin, original_files=files)


def default_library_plan(closure):
    from pcc.frontends.rust.cargo_build_plan import CargoPlatform, plan_locked_library

    # This is a declared hermetic plan, not a measured host/libc/CPython ABI.
    # No ambient cfg/rustflags, PyO3 config, build-script stdout or OUT_DIR data.
    platform = CargoPlatform(TARGET)
    return plan_locked_library(closure, host=platform, target=platform)


def unrun(reason):
    return {"status": "UNRUN", "blocked_by": reason}


def build_script_platform_record(system, machine, byteorder):
    """Report only three observed ABI facts, not an authenticated host triple.

    For example a musl and a glibc worker can have exactly the same inputs.
    TARGET is the gate's selected Rust source target, not a libc observation.
    """
    machine = machine.lower()
    matches = system == "linux" and machine in {"x86_64", "amd64"} and byteorder == "little"
    return {
        "declared_source_target": TARGET,
        "observed_host": {"sys_platform": system, "machine": machine, "byteorder": byteorder},
        "three_platform_facts_match": matches, "full_host_triple": None,
        "cfg": {"target_arch": "x86_64", "target_os": "linux", "target_endian": "little"}
               if matches else {},
    }


def initial_report():
    return {
        "schema_version": 2,
        "project": "orjson",
        "version": "3.13.0",
        "upstream_revision": UPSTREAM_REVISION,
        "source_lock_sha256": LOCK_SHA256,
        "owner": "host-pcc0/owned-source-frontier; NOT native pcc1 or extension execution",
        "project_accepted": False,
        "bounded_source_frontier": {"status": "UNRUN"},
        "complete_build_closure": False,
        "source_rewritten": False,
        "build_script_executed": False,
        "external_compiler_used": False,
        "borrow_certified": False,
        "high_level_pyo3_qualified": False,
        "options": {
            "rust_parser_edition": 2024,
            "public_rust_api_edition": 2024,
            "rust_edition_scope": "explicit source option only; NOT complete edition semantics or Cargo crate context",
            "target": TARGET,
            "rust_overflow_checks": False,
            "rust_option_scope": "public admission diagnostic only, NOT Cargo release/dev profile acceptance",
            "c_defines": [list(item) for item in DEFINES],
            "c_configuration_owner": "unchanged build.rs declarations; build.rs was NOT executed",
            "c_header_owner": "same pinned yyjson.h plus PCC-owned utils/fake_libc_include",
        },
        "source_integrity": {"status": "UNRUN"},
        "rust": {name: {
            "source_parse": {"status": "UNRUN"},
            "public_frontend_admission": {"status": "UNRUN"},
            "frontend_object": unrun("explicit edition does not establish Cargo crate context or genuine checked-source admission"),
        } for name in RUST_ROOTS},
        "c_dependency": {
            "path": C_UNIT,
            "preprocess": {"status": "UNRUN"},
            "source_parse": {"status": "UNRUN"},
            "frontend_object": {"status": "UNRUN"},
        },
        "package_source_store": {"status": "UNRUN"},
        "locked_library_unit_plan": {"status": "UNRUN"},
        "owned_cargo_graph": unrun("no compiled/executed dependent units; a source store and prerequisite plan are not build orchestration"),
        "build_rs_execution": unrun("owned Cargo/build dependencies and real interpreter ABI configuration missing"),
        "procedural_macros": unrun(
            "feature reachability unresolved; lock includes no-panic/proc-macro2/syn, not proof they run by default"
        ),
        "core_alloc_std": unrun("original standard-library/intrinsics/platform closure not qualified"),
        "rust_c_dependency_objects": unrun("Rust and C object closures have not been built"),
        "complete_build": unrun("owned Cargo/build.rs/core/alloc/std/dependency chain incomplete"),
        "shared_extension_link": unrun("complete owned Rust/C object/archive closure missing"),
        "python_capi_load": unrun("shared extension absent; CPython ABI cfg must not be fabricated for PCC"),
        "pcc_native_import": unrun("no PCC-native extension/load/C-API ownership evidence"),
        "dumps": unrun("PCC-native import missing"),
        "loads": unrun("PCC-native import missing"),
        "upstream_tests": unrun(
            "complete original suite/dependencies/data and PCC-native extension missing; selected files not run"
        ),
        "five_gc": {
            "status": "UNRUN",
            "backends": {str(index): unrun("PCC-native extension lifecycle/roots/ownership evidence missing")
                         for index in range(5)},
        },
        "external_reference": {
            "status": "UNRUN",
            "required_rust_version": "1.95",
            "prior_pcc_reference_version": "1.91.1",
            "prior_reference_compatibility": "BELOW_UPSTREAM_MSRV",
            "toolchain_observed_in_this_run": False,
            "reason": "retained prior reference is too old; no downgrade, provisioning or compiler invocation",
        },
    }


def require_bounded_source_frontier(report, directory):
    """Verify the exact implemented witness, not an incomplete package build.

    A successful diagnostic run admits only the pinned, known Rust boundaries
    below, or a genuinely advancing PASS. New diagnostics remain red. The C
    object and authenticated package plan are required, not optional probes.
    """
    def require(condition, message):
        if not condition:
            raise ValueError(message)

    require(report.get("terminal") is True and report.get("schema_version") == 2,
            "incomplete source frontier receipt")
    baseline = initial_report()
    for key, value in baseline.items():
        if value is False:
            require(report.get(key) is False, "unexpected qualification claim: " + key)
        if isinstance(value, dict) and value.get("status") == "UNRUN" and key not in {
                "bounded_source_frontier", "source_integrity", "package_source_store", "locked_library_unit_plan"}:
            require(report[key]["status"] == "UNRUN", "unexpected qualification stage: " + key)
    require(set(report["five_gc"]["backends"]) == set(baseline["five_gc"]["backends"])
            and all(row["status"] == "UNRUN" for row in report["five_gc"]["backends"].values()),
            "unexpected extension lifecycle claim")
    require(set(report["rust"]) == set(RUST_ROOTS)
            and all(row["frontend_object"]["status"] == "UNRUN" for row in report["rust"].values()),
            "unexpected Rust object claim")
    lock, files = load_inputs()
    integrity = report["source_integrity"]
    require(report["project"] == lock["project"] and report["version"] == lock["version"]
            and report["source_lock_sha256"] == LOCK_SHA256 and report["upstream_revision"] == UPSTREAM_REVISION
            and report["inputs"] == lock["files"] and integrity == {
                "status": "PASS", "scope": "identical before and after all attempted source stages",
                "files": len(files), "bytes": sum(map(len, files.values())),
            }, "pinned source integrity not established")
    store, plan = report["package_source_store"], report["locked_library_unit_plan"]
    require(store["status"] == "PASS" and store["scope"] == "all consumed archives identical before/after source stages"
            and store["root_revision"] == UPSTREAM_REVISION and store["root_git_tree"] == UPSTREAM_TREE
            and store["root"]["archive_sha256"] == UPSTREAM_TAR_SHA256
            and len(store["registry"]) == 22
            and store["cargo_lock_sha256"] == sha256(files["Cargo.lock"]), "authenticated package sources missing")
    require(plan["status"] == "PASS" and plan["selection"] == {
                "declared_build_host": TARGET, "explicit_target": TARGET, "profile": "release",
                "command_kind": "library build", "dev_dependencies": False,
            } and len(plan["units"]) == 26
            and all(unit["status"] == "UNRUN" for unit in plan["units"])
            and len(plan["direct_links_metadata_routes"]) == 1
            and all(route["status"] == "UNRUN" and route["metadata_observed"] is False
                    for route in plan["direct_links_metadata_routes"]), "locked library plan missing or falsely qualified")

    known = {
        ("src/lib.rs", "source_parse"): "src/lib.rs: 4:4: cfg_attr requires an actual source/options-bound CheckedRustSource configuration",
        ("src/lib.rs", "public_frontend_admission"): "4:4: cfg_attr requires an actual source/options-bound CheckedRustSource configuration",
        ("build.rs", "public_frontend_admission"): "5:25: unsupported Rust type 'pyo3_build_config'",
    }
    for source in RUST_ROOTS:
        for phase in ("source_parse", "public_frontend_admission"):
            row = report["rust"][source][phase]
            require(row["status"] == "PASS" or (
                (source, phase) in known and row["status"] == "UNSUPPORTED"
                and row.get("exception") == "RustError" and row.get("diagnostic") == known[source, phase]
            ), "unverified or new Rust diagnostic: " + source + " " + phase + ": " + str(row))

    c_inputs = {name: files[name] for name in (C_UNIT, "include/yyjson/yyjson.h")}
    verify_snapshot(directory / "source", c_inputs)
    require(report["materialized_c_inputs"] == {name: sha256(data) for name, data in c_inputs.items()},
            "materialized C source hash mismatch")
    c = report["c_dependency"]
    require(c["path"] == C_UNIT and all(c[phase]["status"] == "PASS" for phase in (
        "preprocess", "source_parse", "frontend_object")), "required original C source witness not established")
    pre = c["preprocess"]
    require(pre["artifact"] == "yyjson.preprocessed.c"
            and sha256(bounded_bytes(input_path(directory, pre["artifact"]), 8 * 1024 * 1024))
            == pre["output_sha256"], "preprocessed C artifact hash mismatch")
    from scripts.ci_orjson_c_object import MAX_OBJECT_BYTES, require_dependency_object
    obj = c["frontend_object"]
    require(obj["artifact"] == "yyjson.o" and obj["linked"] is False and obj["executed"] is False
            and obj["owner"] == "host pcc0 public C evaluator, owned preprocessor/backend/direct object writer",
            "invalid C object ownership claim")
    witness = require_dependency_object(bounded_bytes(input_path(directory, obj["artifact"]), MAX_OBJECT_BYTES))
    require(all(obj[key] == value for key, value in witness.items()), "C dependency ELF witness mismatch")


def attempt(report, receipt, row, phase, operation, diagnostic_types):
    row[phase] = {"status": "RUNNING"}
    save(receipt, report)
    try:
        value = operation()
    except diagnostic_types as error:
        row[phase] = {"status": diagnostic_status(error), "exception": type(error).__name__,
                      "diagnostic": str(error)}
        save(receipt, report)
        return False, None
    except Exception as error:
        row[phase] = {"status": "FAIL", "exception": type(error).__name__, "diagnostic": str(error)}
        save(receipt, report)
        raise
    row[phase] = {"status": "PASS", "claim": "this bounded source stage only; NOT complete extension acceptance"}
    save(receipt, report)
    return True, value


def run_worker(directory):
    receipt = directory / "frontier.json"
    report = initial_report()
    report["source_integrity"] = {"status": "RUNNING"}
    save(receipt, report)
    try:
        lock, files = load_inputs()
    except Exception as error:
        report["source_integrity"] = {"status": "FAIL", "exception": type(error).__name__, "diagnostic": str(error)}
        save(receipt, report)
        raise
    before = source_identity(ROOT, DRIVERS)
    report["pcc_source_sha256"] = before
    report["pcc_revision"] = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True, text=True, timeout=10,
    ).stdout.strip()
    report["host"] = {"python": sys.version, "executable": sys.executable, "platform": sys.platform}
    report["inputs"] = lock["files"]
    report["source_integrity"] = {
        "status": "PASS", "scope": "preflight only", "files": len(files),
        "bytes": sum(map(len, files.values())),
    }
    save(receipt, report)
    # The old 15-file gate above is not widened. Hash the independently bounded
    # complete upstream tree / Cargo.lock registry packages, plan their actual
    # reachable units, then drop their contents BEFORE the original C/Rust work.
    from pcc.frontends.rust.cargo_package_sources import CargoSourceError, archive_identities, verify_cargo_source_archives
    package_ids = None
    valid, closure = attempt(report, receipt, report, "package_source_store",
                             lambda: authenticated_package_sources(files), (CargoSourceError,))
    if valid:
        package_ids = archive_identities(closure)
        report["package_source_store"].update(closure.record(), scope="before source stages")
        planned, graph = attempt(report, receipt, report, "locked_library_unit_plan",
                                 lambda: default_library_plan(closure), (CargoSourceError,))
        if planned:
            report["locked_library_unit_plan"].update(graph.record())
            report["owned_cargo_graph"]["blocked_by"] = "locked prerequisite plan exists; no actual build-unit execution"
            report["build_rs_execution"]["blocked_by"] = (
                "required host build-script executable/standard library and actual direct links output "
                "from the dependency are absent; no generated files, interpreter ABI or feature cfg inferred"
            )
            report["procedural_macros"]["blocked_by"] = (
                "default selected plan does not activate the optional no-panic macro; "
                "other feature selections and general macro execution are not qualified"
            )
            report["upstream_tests"]["blocked_by"] = (
                "complete upstream source/test/data file set available in pinned archive; "
                "upstream test environment, dependencies and PCC-native extension missing"
            )
        del graph
        del closure
    else:
        report["locked_library_unit_plan"] = unrun("package source input authentication failed")
    save(receipt, report)
    # Imports are intentionally confined to the guarded CI worker.
    from pcc.frontends.rust import CompileEnvironment, RustError, TargetPlatformFacts, compile_rust
    from pcc.frontends.rust.configuration import OwnedRustConfiguration
    from pcc.frontends.rust.syntax import Parser
    from pcc.frontends.c.parse import make_c_parser
    from pcc.frontends.c.parse.plyparser import ParseError
    from pcc.frontends.c.preprocessor import Preprocessor

    # Do not expose a live fixture directory to include search: an unpinned
    # math.h/stdio.h beside yyjson.h could otherwise shadow owned headers.
    c_files = {name: files[name] for name in (C_UNIT, "include/yyjson/yyjson.h")}
    c_snapshot = directory / "source"
    materialize_snapshot(c_snapshot, c_files)
    report["materialized_c_inputs"] = {name: sha256(value) for name, value in c_files.items()}
    save(receipt, report)

    # Cargo compiles build.rs *for the host*. Bind only facts that this job
    # observes independently of the build script and dependency/feature graph.
    # The library crate's cfg may be emitted by the absent script: do not
    # apply these inputs there, or infer absence from an empty feature list.
    host_inputs = build_script_platform_record(sys.platform, platform.machine(), sys.byteorder)
    version = tomllib.loads(files["Cargo.toml"].decode("utf-8"))["package"]["version"]
    known_env = {"CARGO_PKG_VERSION": version}
    report["options"]["build_script_source_inputs"] = {
        **host_inputs,
        "manifest_environment": known_env, "manifest_sha256": sha256(files["Cargo.toml"]),
        "other_cfg_and_environment": "UNKNOWN", "applies_to": "build.rs only",
    }

    def bound_cfg(name):
        if name != "build.rs":
            return None
        if not host_inputs["three_platform_facts_match"]:
            raise RustError("unsupported build-script host: observed arch/OS/byte order do not match the declared target facts")
        return TargetPlatformFacts()

    for name in RUST_ROOTS:
        source = files[name].decode("utf-8")
        environment = CompileEnvironment.partial(known_env) if name == "build.rs" else None
        row = report["rust"][name]
        attempt(report, receipt, row, "source_parse",
                lambda: Parser(source, source_path=name, edition=2024,
                               configuration=OwnedRustConfiguration(TARGET, 2024, bound_cfg(name))
                               if name == "build.rs" else None, environment=environment).parse(), (RustError,))
        # Bind the locked edition at the real public gate, without a checking
        # flag/token. Edition identity does not grant Cargo/borrow admission.
        attempt(report, receipt, row, "public_frontend_admission",
                lambda: compile_rust(source, module_name="original_extension_root",
                                     target_triple=TARGET, overflow_checks=False,
                                     edition=2024, cfg=bound_cfg(name), env=environment), (RustError,))

    def preprocess_original_c():
        verify_snapshot(c_snapshot, c_files)
        include = c_snapshot / "include/yyjson"
        preprocessor = Preprocessor(
            base_dir=str(include), include_dirs=[str(include)],
            defines=dict(DEFINES), target_triple=TARGET, language="c",
        )
        expected = (ROOT / "utils/fake_libc_include").resolve()
        if [Path(path).resolve() for path in preprocessor.system_include_dirs] != [expected]:
            raise ValueError("C preprocessor selected headers outside the frozen owned source tree")
        return preprocessor.preprocess(files[C_UNIT].decode("utf-8"))

    c_row = report["c_dependency"]
    success, preprocessed = attempt(report, receipt, c_row, "preprocess",
                                   preprocess_original_c, (RuntimeError, ValueError))
    if success:
        artifact = directory / "yyjson.preprocessed.c"
        artifact.write_bytes(preprocessed.encode("utf-8"))
        c_row["preprocess"].update(output_sha256=sha256(artifact.read_bytes()), artifact=artifact.name)
        parsed, ast = attempt(report, receipt, c_row, "source_parse",
                              lambda: make_c_parser().parse(preprocessed, filename=C_UNIT), (ParseError,))
        del ast, preprocessed  # The public C evaluator compiles the original, not this AST or a rewritten source.
        if parsed:
            from scripts.ci_orjson_c_object import emit_dependency
            emitted, evidence = attempt(
                report, receipt, c_row, "frontend_object",
                lambda: emit_dependency(directory, c_snapshot, c_files,
                                        unit_name=C_UNIT, target=TARGET, defines=DEFINES), (ValueError,))
            if emitted:
                c_row["frontend_object"].update(evidence)
                report["rust_c_dependency_objects"]["blocked_by"] = (
                    "one original C object is verified; no Rust object/build-script/compiler dependency closure"
                )
        else:
            c_row["frontend_object"] = unrun("owned C parsing failed")
    else:
        c_row["source_parse"] = unrun("owned C preprocessing failed")
        c_row["frontend_object"] = unrun("owned C preprocessing failed")
    save(receipt, report)
    try:
        verify_snapshot(c_snapshot, c_files)
        if source_identity(ROOT, DRIVERS) != before or load_inputs()[1] != files:
            raise ValueError("source/compiler/header inputs changed")
    except Exception as error:
        report["source_integrity"] = {
            "status": "FAIL", "exception": type(error).__name__, "diagnostic": str(error),
        }
        save(receipt, report)
        return 2
    report["source_integrity"]["scope"] = "identical before and after all attempted source stages"
    if package_ids is not None:
        try:
            verify_cargo_source_archives(PACKAGE_STORE, package_ids)
        except CargoSourceError as error:
            report["package_source_store"].update(status="FAIL", diagnostic=str(error))
            save(receipt, report)
            return 2
        report["package_source_store"]["scope"] = "all consumed archives identical before/after source stages"
    report["terminal"] = True
    try:
        require_bounded_source_frontier(report, directory)
    except Exception as error:
        report["bounded_source_frontier"] = {"status": "FAIL", "diagnostic": str(error)}
        save(receipt, report)
        return 1
    report["bounded_source_frontier"] = {
        "status": "PASS", "claim": "bounded source diagnostic acceptance only; NOT project acceptance",
    }
    save(receipt, report)
    return 0


def main(argv=None):
    return run_ci(ROOT, FIXTURE, Path(__file__).resolve(), initial_report, run_worker, argv,
                  bounded_acceptance=require_bounded_source_frontier)


if __name__ == "__main__":
    raise SystemExit(main())

