#!/usr/bin/env python3
"""CI-only original NumPy C/C++ source frontier, never wheel/import acceptance.

The independent input check proves stock public config, API and template
outputs without a private runtime. The same-run Linux Stage1 check uses its
admitted runtime for private configuration, both unchanged host-PCC source
objects, and native pcc1's alloc.c. Meson, linking and import are separate.
The original host development command remains available for raw diagnostics.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MANIFEST = ROOT / "tests/fixtures/numpy_source_frontier.json"
STAGES = (
    "native_pcc1", "build_scripts_meson", "generated_sources",
    "c_target_compile", "cxx_target_compile", "owned_link",
    "runtime_capi_load", "numpy_import", "numpy_tests", "managed_lifecycle",
)
TIMEOUT = 600
RSS_LIMIT = 1024 ** 3


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory_digest(files):
    """Bind canonical relative file names to their content hashes."""
    data = json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def source_path(root, name):
    if (not isinstance(name, str) or "\\" in name or ":" in name
            or "\0" in name or any(part in ("", ".", "..") for part in name.split("/"))):
        raise ValueError("source inputs require canonical relative paths")
    path = root / name
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("source input escapes pinned tree")
    return path


CHECKOUT_ATTRIBUTES = ("text", "eol", "filter", "working-tree-encoding", "ident", "crlf")


def git_source(root, arguments, **kwargs):
    """Read objects/attributes only; never run a clean/smudge conversion filter."""
    env = dict(os.environ)
    env["GIT_ATTR_NOSYSTEM"] = "1"
    return subprocess.check_output(
        ["git", "--no-replace-objects", "-c", "core.attributesFile=" + os.devnull,
         *arguments], cwd=root, env=env, timeout=30, **kwargs,
    )


def require_no_attribute_override(root):
    info = Path(git_source(root, ["rev-parse", "--path-format=absolute", "--git-path",
                                  "info/attributes"], text=True).strip())
    # --source selects committed .gitattributes, but info/attributes still has
    # higher precedence. Global/system attributes are disabled by git_source.
    if info.exists() or info.is_symlink():
        raise ValueError("untracked Git info/attributes cannot authorize source conversion")


def checkout_attributes(root, commit, names):
    """Let Git resolve pinned patterns/macros; require --source, with no fallback."""
    require_no_attribute_override(root)
    try:
        output = git_source(
            root, ["check-attr", "--source=" + commit, "-z", "--stdin", "--all"],
            input=b"".join(os.fsencode(name) + b"\0" for name in names), stderr=subprocess.PIPE,
        )
    except subprocess.CalledProcessError as error:
        raise ValueError("pinned Git attributes unavailable; git check-attr --source is required") from error
    fields = output.split(b"\0")
    if not fields or fields.pop() != b"" or len(fields) % 3:
        raise ValueError("malformed pinned Git attribute response")
    attributes = {name: {} for name in names}
    for index in range(0, len(fields), 3):
        name, attribute, value = (os.fsdecode(field) for field in fields[index:index + 3])
        if name not in attributes or attribute in attributes[name]:
            raise ValueError("unexpected or duplicate pinned Git attribute")
        attributes[name][attribute] = value
    for name, present in attributes.items():
        # --all distinguishes absence from a literal value like
        # filter=unspecified. Even explicit -filter/-ident remain outside this
        # bounded owner; never mistake a named driver for an unset attribute.
        if any(key in present for key in ("filter", "working-tree-encoding", "ident")):
            raise ValueError("unsupported Git checkout filter/encoding/ident: " + name)
        values = {key: present.get(key, "unspecified") for key in CHECKOUT_ATTRIBUTES}
        if ("crlf" in present
                or values["text"] not in ("unspecified", "unset", "set", "auto")
                or values["eol"] not in ("unspecified", "unset", "lf", "crlf")):
            raise ValueError("unsupported Git text/eol attributes: " + name)
        attributes[name] = values
    require_no_attribute_override(root)
    return attributes


def blob_identity(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def canonical_source_bytes(root, name, mode, expected, data, attributes):
    if blob_identity(data) == expected:
        return data
    # Only an explicit pinned text/eol rule can explain different checkout
    # bytes. Never normalize an arbitrary working file and then call it intact.
    if (mode not in (b"100644", b"100755") or attributes["eol"] != "crlf"
            or attributes["text"] not in ("set", "unspecified")):
        raise ValueError("unchanged source check failed: " + name)
    canonical = git_source(root, ["cat-file", "blob", expected])
    if blob_identity(canonical) != expected:
        raise ValueError("canonical Git blob identity mismatch: " + name)
    # This is the bounded explicit-text LF -> CRLF checkout representation.
    # Auto/binary detection, mixed canonical endings and other transformations
    # stay unsupported rather than accepting a lossy reverse normalization.
    if (b"\r" in canonical or b"\0" in canonical
            or data != canonical.replace(b"\n", b"\r\n")):
        raise ValueError("unchanged source check failed: " + name)
    return canonical


def verify_source(root, manifest):
    """Verify every canonical blob and its explicit, unchanged checkout form."""
    directory = manifest["directory"]
    source = source_path(root, directory)
    commit = git_source(root, ["rev-parse", "--verify", "HEAD^{commit}"], text=True).strip()
    tree = git_source(root, ["rev-parse", commit + ":" + directory], text=True).strip()
    if tree != manifest["git_tree"]:
        raise ValueError("NumPy repository source tree drift")
    entries = git_source(root, ["ls-tree", "-r", "-z", tree])
    records = []
    for entry in entries.split(b"\0"):
        if entry:
            metadata, raw_name = entry.split(b"\t", 1)
            mode, kind, expected = metadata.split()
            records.append((mode, kind, expected.decode(), raw_name, os.fsdecode(raw_name)))
    attributes = checkout_attributes(root, commit, [directory + "/" + row[4] for row in records])
    closure = hashlib.sha256()
    checkout_closure = hashlib.sha256()
    canonical_digests = {}
    transformations = []
    count = 0
    expected_names = set()
    for mode, kind, expected, raw_name, name in records:
        expected_names.add(name)
        path = source_path(source, name)
        if kind != b"blob":
            raise ValueError("unmaterialized source dependency: " + name)
        if mode == b"120000":
            if not path.is_symlink():
                raise ValueError("source symlink changed: " + name)
            data = os.fsencode(os.readlink(path))
        else:
            if path.is_symlink():
                raise ValueError("source file replaced by symlink: " + name)
            data = path.read_bytes()
        canonical = canonical_source_bytes(root, name, mode, expected, data,
                                           attributes[directory + "/" + name])
        canonical_digests[name] = hashlib.sha256(canonical).hexdigest()
        for digest_state, payload in ((closure, canonical), (checkout_closure, data)):
            digest_state.update(len(raw_name).to_bytes(8, "big"))
            digest_state.update(raw_name)
            digest_state.update(hashlib.sha256(payload).digest())
        if canonical != data:
            transformations.append({"path": name, "kind": "git-text-eol-crlf", "git_blob": expected,
                                    "canonical_sha256": canonical_digests[name],
                                    "checkout_sha256": hashlib.sha256(data).hexdigest()})
        count += 1
    actual_names = {
        path.relative_to(source).as_posix()
        for path in source.rglob("*") if path.is_file() or path.is_symlink()
    }
    extras = actual_names - expected_names
    if extras:
        raise ValueError("unlocked source/generated inputs: " + repr(sorted(extras)[:5]))
    for name, expected in manifest["sha256"].items():
        if canonical_digests.get(name) != expected:
            raise ValueError("source SHA256 mismatch: " + name)
    require_no_attribute_override(root)
    return {"status": "PASS", "git_tree": tree, "file_count": count,
            "content_sha256": closure.hexdigest(), "manifest_sha256": digest(MANIFEST),
            "attribute_source_commit": commit, "checkout_content_sha256": checkout_closure.hexdigest(),
            "checkout_transformations": transformations,
            "upstream_archive_sha256": manifest["upstream_archive_sha256"],
            "scope": manifest["source_scope"]}


def initial_report(manifest):
    return {
        "schema": "pcc.numpy-source-frontier.v1", "status": "UNRUN",
        "project": {"name": manifest["name"], "version": manifest["version"],
                    "license_expression": manifest["license_expression"]},
        "claim": "bounded original-TU development evidence; no NumPy build/import acceptance",
        "production_qualified": False,
        "limits": {"per_process_tree_seconds": TIMEOUT, "tree_rss_bytes": RSS_LIMIT},
        "stages": {stage: {"status": "UNRUN", "reason": "prerequisite not established"}
                   for stage in STAGES},
        "host_pcc_development": [],
    }


def environment(root, out):
    env = dict(os.environ)
    empty = out / "empty-path"
    empty.mkdir(exist_ok=True)
    forbidden = str(out / "forbidden-external-tool")
    env.update({
        "PATH": str(empty), "PYTHONPATH": str(root), "PYTHONDONTWRITEBYTECODE": "1",
        "PCC_SOURCE_ROOT": str(root), "PCC_REPO_ROOT": str(root),
        "CC": forbidden, "CXX": forbidden, "PCC_HOST_PYTHON": forbidden,
        "PCC_HOST_PCC": forbidden, "PCC_RUNTIME_CC": "pcc",
        "PCC_RUNTIME_HIGH": "py", "PCC_SELF_LINK": "pcc", "PCC_SELF_OBJ": "pcc",
        "PCC_IR_TO_OBJ_EMITTER": "pcc", "PCC_NO_AUTO_PCC1": "1",
        "PCC_DEFER_FRONTEND_CODEGEN": "0", "PCC_SELF_BACKEND_OBJECT_CACHE": "0",
        "PCC_PY_FRONTEND_IR_CACHE": "0", "PCC_DISABLE_PARALLEL": "1",
        "PCC_DISABLE_COMPILE_CACHE": "1",
    })
    # Do not clear LC_ALL or select a compatibility/native artifact from a peer.
    return env


def stock_tu_cpp_args(source, manifest, language, relative):
    """Authenticate the original Linux Meson target-specific macro arguments.

    alloc.c is built by _multiarray_umath with c_args_common. The npymath
    static library's halffloat.cpp uses staticlib_cppflags instead; do not
    accidentally apply the internal extension macro to that different TU.
    These are the stock preprocessor macros, not a complete Meson build.
    """
    from scripts.numpy_source_config import _input, host_supported
    if not host_supported():
        raise ValueError("stock NumPy source macro proof requires Linux x86-64")
    core = _input(source, manifest, "numpy/_core/meson.build").decode()
    build = _input(source, manifest, "numpy/meson.build").decode()
    if language == "c" and relative == "numpy/_core/src/multiarray/alloc.c":
        common = "c_args_common = [\n  '-DNPY_INTERNAL_BUILD',\n  '-DHAVE_NPY_CONFIG_H',\n  cflags_large_file_support,\n]"
        large = ("cflags_large_file_support = []\nif host_machine.system() == 'aix'\n"
                 "  cflags_large_file_support += '-D_LARGE_FILES'\nelse\n"
                 "  cflags_large_file_support += [\n    '-D_FILE_OFFSET_BITS=64',\n"
                 "    '-D_LARGEFILE_SOURCE=1',\n    '-D_LARGEFILE64_SOURCE=1',\n  ]\nendif")
        if (core.count(common) != 1 or build.count(large) != 1
                or "src_multiarray = multiarray_gen_headers + [" not in core
                or "'src/multiarray/alloc.c'," not in core.split("src_multiarray = multiarray_gen_headers + [", 1)[1].split("\n]", 1)[0]
                or "py.extension_module('_multiarray_umath'," not in core):
            raise ValueError("stock multiarray macro route changed")
        target = core.split("py.extension_module('_multiarray_umath',", 1)[1].split("\n)", 1)[0]
        if "src_multiarray," not in target or "c_args: c_args_common," not in target:
            raise ValueError("stock alloc.c extension target changed")
        return ("-DNPY_INTERNAL_BUILD", "-DHAVE_NPY_CONFIG_H", "-D_FILE_OFFSET_BITS=64",
                "-D_LARGEFILE_SOURCE=1", "-D_LARGEFILE64_SOURCE=1")
    if language == "cxx" and relative == "numpy/_core/src/npymath/halffloat.cpp":
        if ("staticlib_cppflags = []" not in core
                or "npymath_sources = [" not in core
                or "'src/npymath/halffloat.cpp'," not in core.split("npymath_sources = [", 1)[1].split("\n]", 1)[0]
                or "npymath_lib = static_library('npymath'," not in core):
            raise ValueError("stock npymath macro route changed")
        target = core.split("npymath_lib = static_library('npymath',", 1)[1].split("\n)", 1)[0]
        if "npymath_sources," not in target or "cpp_args: staticlib_cppflags," not in target:
            raise ValueError("stock halffloat.cpp static-library target changed")
        return ()
    raise ValueError("unrecognized original NumPy translation unit macro route")


def object_arguments(source, output, includes, cpp_args):
    return ["--backend=self", "--no-cache", "--emit-obj", str(output),
            *("--cpp-arg=-I" + str(path) for path in includes),
            *("--cpp-arg=" + flag for flag in cpp_args), str(source)]


def compile_command(source, output, includes, *, interpreter, cpp_args=()):
    return [str(interpreter), "-m", "pcc", *object_arguments(source, output, includes, cpp_args)]


def verify_headers(header_hashes):
    for path, expected in header_hashes.items():
        if digest(path) != expected:
            raise ValueError("compiler changed generated NumPy header: " + str(path))


def host_input_facts(out, output_hashes):
    """Bind only the independent job's own, complete runtime-free artifacts."""
    from scripts.numpy_source_api import OUTPUTS

    expected = {out / "public-config/_numpyconfig.h", out / "stock-templates/templ_common.h",
                *(out / "multiarray-api" / name for name in OUTPUTS)}
    if (set(output_hashes) != expected or any(
            path.resolve() != path or not path.is_file() or not 0 < path.stat().st_size <= 32 * 1024**2
            for path in expected)):
        raise ValueError("independent NumPy generated input inventory differs")
    verify_headers(output_hashes)
    return {"status": "PASS", "scope": "STOCK_PUBLIC_CONFIG_API_TEMPLATE_AND_TU_INPUTS",
            "production_qualified": False,
            "outputs_sha256": {path.relative_to(out).as_posix(): sha for path, sha in output_hashes.items()}}


def attempt_host_units(root, manifest, out, report, *, runtime_archive=None, languages=None, inputs_only=False):
    from pcc.package.build_exec import (
        _materialize_pcc_capi_include,
        _pcc_runtime_include_dir,
    )
    from scripts.platform_process_watchdog import run
    from scripts import (numpy_source_config, numpy_source_api, numpy_source_private_config,
                         numpy_source_templates)

    source = source_path(root, manifest["directory"])
    capi = _materialize_pcc_capi_include(out / "headers", execute=True)
    runtime = _pcc_runtime_include_dir()
    if capi is None or runtime is None:
        raise ValueError("owned PCC C-API headers unavailable")
    includes = [capi, runtime, source / "numpy/_core/include",
                source / "numpy/_core/src/common", source / "numpy/_core/src/multiarray",
                source / "numpy/_core/src/npymath", source / "numpy/_core"]
    env = environment(root, out)
    config_report = {}
    report["host_pcc_generated_inputs"] = config_report
    generated = numpy_source_config.produce(
        source, manifest, out, includes, run=run, compile_command=compile_command,
        env=env, cwd=root, timeout=TIMEOUT, rss_limit=RSS_LIMIT,
        report=config_report, interpreter=sys.executable,
    )
    api = None
    api_report = {}
    if generated is not None:
        includes.insert(2, generated)
        report["host_pcc_generated_api"] = api_report
        api = numpy_source_api.produce(
            source, manifest, report["source"], out, run=run, env=env,
            cwd=root, timeout=TIMEOUT, rss_limit=RSS_LIMIT,
            report=api_report, interpreter=sys.executable,
        )
        if api is not None:
            includes.insert(3, api)
    private = templates = None
    private_report, template_report = {}, {}
    report["host_pcc_generated_private_config"] = private_report
    report["host_pcc_generated_templates"] = template_report
    if generated is not None:
        # Optional explicit archive is independently admitted by the private
        # config producer. The ordinary five-minute source lane has none.
        private = numpy_source_private_config.produce(
            source, manifest, out, includes, runtime_archive=runtime_archive,
            run=run, env=env, cwd=root, timeout=TIMEOUT, rss_limit=RSS_LIMIT,
            report=private_report, interpreter=sys.executable,
        )
        if private is not None:
            includes.insert(3, private)
        templates = numpy_source_templates.produce(
            source, manifest, out, run=run, env=env, cwd=root, timeout=TIMEOUT,
            rss_limit=RSS_LIMIT, report=template_report, interpreter=sys.executable,
        )
        if templates is not None:
            includes.insert(3, templates)
    else:
        for generated_report in (private_report, template_report):
            generated_report.update(status="BLOCKED", production_qualified=False,
                                    reason="proved public config prerequisite absent")
    generated_names = []
    if generated is not None:
        generated_names.append("proved public _numpyconfig.h")
    if api is not None:
        generated_names.append("original stock multiarray API")
    if private is not None:
        generated_names.append("proved stock private and scalar CPU config")
    if templates is not None:
        generated_names.append("original stock templ_common.h")
    header_hashes = {}
    if generated is not None:
        header_hashes[generated / "_numpyconfig.h"] = config_report["header_sha256"]
    for directory, proof in ((api, api_report), (private, private_report), (templates, template_report)):
        if directory is not None:
            header_hashes.update((directory / name, sha) for name, sha in proof["generated_sha256"].items())
    if inputs_only:
        # Each producer returns a directory only after its own original-source
        # and artifact checks. Do not turn a failed generator into a green job.
        for directory, proof, label in ((generated, config_report, "public config"),
                                        (api, api_report, "stock API"), (templates, template_report, "stock template")):
            if directory is None:
                raise ValueError(f"{label} prerequisite failed: {proof.get('reason', 'not generated')}")
    for language, relative in manifest["translation_units"].items():
        if languages is not None and language not in languages:
            continue
        unit = source_path(source, relative)
        output = out / (language + ".o")
        row = {"language": language, "source": relative, "sha256": digest(unit),
               "mode": "host-pcc/self/object-only/development", "status": "UNRUN",
               "generated_inputs": ", ".join(generated_names) if generated_names else
                   "none; clean original source and owned PCC C-API headers",
               "target_build_qualified": False, "object_emitted": False}
        if generated is not None:
            row["public_config_sha256"] = config_report["header_sha256"]
        if api is not None:
            row["multiarray_api_sha256"] = api_report["generated_sha256"]["__multiarray_api.h"]
        if private is not None:
            row["private_config_sha256"] = private_report["generated_sha256"]
        if templates is not None:
            row["stock_template_sha256"] = template_report["generated_sha256"]
        row["stock_compile_flags"] = list(stock_tu_cpp_args(source, manifest, language, relative))
        report["host_pcc_development"].append(row)
        if inputs_only:
            if row["sha256"] != manifest["sha256"][relative]:
                raise ValueError("original NumPy TU differs: " + relative)
            row["reason"] = "object compilation belongs to the same-run private-config job"
            continue
        row["command"] = compile_command(unit, output, includes, interpreter=sys.executable,
                                         cpp_args=row["stock_compile_flags"])
        row["log"] = str(out / (language + ".log"))
        try:
            row["process"] = run(
                row["command"], cwd=root, env=env, log_path=Path(row["log"]),
                timeout=TIMEOUT, rss_limit=RSS_LIMIT, native=False,
            )
            if not output.is_file() or output.stat().st_size == 0:
                raise RuntimeError("PCC returned success without an object")
            row.update(status="OBJECT_EMITTED", object_emitted=True,
                       object_sha256=digest(output))
        except subprocess.CalledProcessError as exc:
            row.update(status="COMPILE_FAILED", returncode=exc.returncode, error=str(exc))
        except TimeoutError as exc:
            row.update(status="TIMEOUT", error=str(exc))
        except (OSError, RuntimeError) as exc:
            row.update(status="ERROR", error=str(exc))
        finally:
            row["source_unchanged"] = digest(unit) == row["sha256"]
            if not row["source_unchanged"]:
                raise ValueError("compiler changed original NumPy source")
            verify_headers(header_hashes)
    return includes, header_hashes


def object_facts(data, language="c"):
    from pcc.backend.elf_x86_64 import EM_X86_64, STT_FUNC, parse_relocatable

    obj = parse_relocatable(data)
    functions = [symbol for symbol in obj.symbols if symbol.type == STT_FUNC and
                 0 < symbol.section_index <= len(obj.sections) and symbol.size > 0]
    required = {"c": {"PyDataMem_NEW", "PyDataMem_FREE"},
                "cxx": {"npy_half_to_float", "npy_half_to_double"}}[language]
    if obj.machine != EM_X86_64 or not required.issubset(symbol.name for symbol in functions):
        raise ValueError(f"private config prerequisite {language} ELF definitions differ")
    return {"object_sha256": hashlib.sha256(data).hexdigest(), "object_bytes": len(data),
            "elf_machine": obj.machine, "defined_functions": len(functions),
            "relocations": sum(len(section.relocations) for section in obj.sections)}


def private_config_prerequisite(out, manifest, report, state, *, language="c"):
    """Bound success to emitted stock private headers and one original object.

    The private producer already validates its Meson probes, stock renderers,
    and source/runtime identities. Independently bind its published bytes and
    the ELF object to those results, without executing anything from the object.
    """
    def require(ok, message):
        if not ok:
            raise ValueError(message)

    def bound_file(path, expected, *, max_bytes):
        require(path.is_file() and not path.is_symlink() and
                path.resolve() == path and path.is_relative_to(out) and
                0 < path.stat().st_size <= max_bytes,
                "private config prerequisite requires a bounded regular file: " + str(path))
        data = path.read_bytes()
        require(isinstance(expected, str) and len(expected) == 64 and
                0 < len(data) <= max_bytes and hashlib.sha256(data).hexdigest() == expected,
                "private config prerequisite hash differs: " + str(path))
        return data

    private = report.get("host_pcc_generated_private_config", {})
    require(private.get("status") == "PRIVATE_HEADERS_EMITTED" and
            private.get("production_qualified") is False and
            private.get("admission", {}).get("archive") == state["runtime"],
            "private config prerequisite not proved with admitted runtime")
    hashes = private.get("generated_sha256", {})
    require(set(hashes) == {"config.h", "npy_cpu_dispatch_config.h"},
            "private config prerequisite header inventory differs")
    for name, expected in hashes.items():
        bound_file(out / "private-config" / name, expected, max_bytes=1024 * 1024)
    bound_file(out / "private-config-proofs/probes/receipt.json", private.get("receipt_sha256"),
               max_bytes=1024 * 1024)
    rows = [row for row in report["host_pcc_development"] if row.get("language") == language]
    require(len(rows) == 1, f"private config requires exactly one original {language} TU")
    row = rows[0]
    relative = manifest["translation_units"][language]
    require(row.get("source") == relative and row.get("sha256") == manifest["sha256"][relative] and
            row.get("source_unchanged") is True and row.get("status") == "OBJECT_EMITTED" and
            row.get("object_emitted") is True and row.get("target_build_qualified") is False and
            row.get("private_config_sha256") == hashes,
            f"private config prerequisite original {language} object not established")
    output = out / (language + ".o")
    object_bytes = bound_file(output, row.get("object_sha256"), max_bytes=32 * 1024 * 1024)
    scope = {"c": "HOST_DEVELOPMENT_PRIVATE_CONFIG_AND_STOCK_ALLOC_C_ONLY",
             "cxx": "HOST_DEVELOPMENT_PRIVATE_CONFIG_AND_STOCK_HALFFLOAT_CPP_ONLY"}[language]
    return {"status": "PASS", "scope": scope,
            "production_qualified": False, "header_sha256": hashes,
            "proof_receipt_sha256": private["receipt_sha256"],
            **object_facts(object_bytes, language)}


def compile_native_alloc(root, manifest, out, state, includes, header_hashes):
    from pcc.backend.elf_x86_64 import ElfError
    from scripts.platform_process_watchdog import run

    source = source_path(root, manifest["directory"])
    relative = manifest["translation_units"]["c"]
    unit = source_path(source, relative)
    output = out / "native-alloc.o"
    flags = stock_tu_cpp_args(source, manifest, "c", relative)
    command = [state["compiler"], *object_arguments(unit, output, includes, flags)]
    log = out / "native-alloc.log"
    env = environment(root, out)
    env["PCC_RUNTIME_ARCHIVE"] = state["runtime"]
    row = {"source": relative, "sha256": manifest["sha256"][relative], "command": command,
           "log": str(log), "production_qualified": False}
    if output.exists() or output.is_symlink():
        raise ValueError("native alloc.c requires a fresh output")
    if digest(unit) != row["sha256"]:
        raise ValueError("native alloc.c source differs from manifest")
    try:
        row["process"] = run(command, cwd=root, env=env, log_path=log, timeout=TIMEOUT,
                             rss_limit=RSS_LIMIT, native=True)
        if (output.is_symlink() or not output.is_file() or
                not 0 < output.stat().st_size <= 32 * 1024 * 1024):
            raise ValueError("native alloc.c did not produce a bounded regular object")
        row.update(object_facts(output.read_bytes()), status="PASS")
    except subprocess.CalledProcessError as exc:
        row.update(status="COMPILE_FAILED", returncode=exc.returncode)
    except TimeoutError as exc:
        row.update(status="TIMEOUT", error=str(exc))
    except (ElfError, ValueError, OSError, RuntimeError) as exc:
        row.update(status="ERROR", error=str(exc))
    finally:
        verify_headers(header_hashes)
    return row


def check_native(compiler, receipt_path, report):
    """Reject standalone compiler and receipt paths outside strict bundle admission.

    A caller-authored source/hash JSON and a static executable header do not
    establish compiler ownership or a current-source build. The existing
    ci_stage1_bundle owner requires the complete bundle and producer workflow
    lease. Standalone paths do not establish either.
    """
    stage = report["stages"]["native_pcc1"]
    stage.update(
        status="BLOCKED",
        compiler_supplied=compiler is not None,
        receipt_supplied=receipt_path is not None,
        reason="native compilation requires an admitted same-run Stage1 bundle; standalone compiler and receipt are not admitted or executed",
    )
    report["stages"]["build_scripts_meson"].update(
        status="BLOCKED", reason="native compiler admission and owned Meson/generated-source execution are not established")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--host-pcc-development", action="store_true")
    parser.add_argument("--host-inputs-only", action="store_true",
                        help="check only runtime-independent stock inputs; do not attempt NumPy target objects")
    parser.add_argument("--runtime-archive", type=Path,
                        help="optional strictly admitted archive for bounded host private config probes")
    parser.add_argument("--stage1-private-config-bundle", type=Path,
                        help="same-run verified Linux Stage1 bundle for the private config prerequisite")
    parser.add_argument("--native-alloc-object", action="store_true",
                        help="compile the original alloc.c with the admitted Stage1 after host header proofs")
    parser.add_argument("--host-cxx-object", action="store_true",
                        help="also require the original host-PCC halffloat.cpp object using the admitted private config")
    parser.add_argument("--pcc1", type=Path)
    parser.add_argument("--bootstrap-receipt", type=Path)
    args = parser.parse_args(argv)
    if args.host_inputs_only and (args.host_pcc_development or args.runtime_archive or args.stage1_private_config_bundle
                                 or args.native_alloc_object or args.host_cxx_object or args.pcc1 or args.bootstrap_receipt):
        parser.error("--host-inputs-only is an independent input check; it cannot accept compiler/bundle options")
    if args.host_cxx_object and args.stage1_private_config_bundle is None:
        parser.error("--host-cxx-object requires --stage1-private-config-bundle")
    if args.runtime_archive is not None and not args.host_pcc_development:
        parser.error("--runtime-archive requires --host-pcc-development")
    if args.native_alloc_object and args.stage1_private_config_bundle is None:
        parser.error("--native-alloc-object requires --stage1-private-config-bundle")
    if args.stage1_private_config_bundle is not None and (
            not args.host_pcc_development or args.runtime_archive is not None or
            args.pcc1 is not None or args.bootstrap_receipt is not None):
        parser.error("--stage1-private-config-bundle requires the exclusive host development route")
    out = args.output_dir.resolve()
    # Fresh output prevents stale .o/receipt reuse and keeps original sources intact.
    if out.exists():
        parser.error("--output-dir must be fresh")
    manifest = json.loads(MANIFEST.read_text())
    source = source_path(ROOT, manifest["directory"])
    if out.is_relative_to(source.resolve()):
        parser.error("outputs must be outside original NumPy source")
    out.mkdir(parents=True)
    report = initial_report(manifest)
    if args.host_inputs_only:
        report["host_input_check"] = {"status": "UNRUN", "production_qualified": False}
    if args.host_cxx_object:
        report["host_cxx_object"] = {"status": "UNRUN", "production_qualified": False}
    if args.native_alloc_object:
        report["native_alloc_object"] = {"status": "UNRUN", "production_qualified": False}
    try:
        report["source"] = verify_source(ROOT, manifest)
        from scripts.bootstrap_platform import source_identity
        report["compiler_source"] = source_identity(allow_dirty=True)
        check_native(args.pcc1, args.bootstrap_receipt, report)
        runtime_archive = args.runtime_archive
        native_state = None
        if args.stage1_private_config_bundle is not None:
            from scripts import ci_validation_native_inputs as native_inputs
            native_state = native_inputs.admit_numpy_private_config(ROOT, args.stage1_private_config_bundle)
            if native_state["source"] != report["compiler_source"]:
                raise ValueError("NumPy private config input source differs")
            report["stage1_private_config_inputs"] = native_state
            report["host_private_config_prerequisite"] = {"status": "UNRUN", "production_qualified": False}
            runtime_archive = Path(native_state["runtime"])
        try:
            if args.host_inputs_only:
                _, output_hashes = attempt_host_units(ROOT, manifest, out, report, inputs_only=True)
            elif args.host_pcc_development:
                if native_state is None:
                    attempt_host_units(ROOT, manifest, out, report, runtime_archive=runtime_archive)
                else:
                    host_inputs = attempt_host_units(ROOT, manifest, out, report,
                                                     runtime_archive=runtime_archive,
                                                     languages=("c", "cxx") if args.host_cxx_object else ("c",))
                    if args.native_alloc_object:
                        private_config_prerequisite(out, manifest, report, native_state)
                        native_inputs.verify_after(ROOT, native_state)
                        includes, header_hashes = host_inputs
                        report["native_alloc_object"]["status"] = "RUNNING"
                        report["native_alloc_object"] = compile_native_alloc(
                            ROOT, manifest, out, native_state, includes, header_hashes)
        finally:
            if native_state is not None:
                native_inputs.verify_after(ROOT, native_state)
        after = verify_source(ROOT, manifest)
        if after != report["source"]:
            raise ValueError("NumPy source changed during frontier")
        if source_identity(allow_dirty=True) != report["compiler_source"]:
            raise ValueError("compiler source changed during frontier")
        report["source_unchanged"] = True
        report["status"] = "BLOCKED"  # Production stages deliberately remain unsatisfied.
        if args.host_inputs_only:
            report["host_input_check"] = host_input_facts(out, output_hashes)
        if native_state is not None:
            report["host_private_config_prerequisite"] = private_config_prerequisite(out, manifest, report, native_state)
        if args.native_alloc_object:
            report["stages"]["native_pcc1"] = {
                "status": "PASS",
                "scope": "same-run Linux Stage1 compiler admission",
                "manifest_sha256": native_state["manifest_sha256"],
            }
            report["stages"]["build_scripts_meson"]["reason"] = "owned Meson configuration remains unrun"
        if args.host_cxx_object:
            # A C++ failure must neither hide the native alloc.c result nor pass
            # the companion job. The original compiler log is retained.
            try:
                report["host_cxx_object"] = private_config_prerequisite(out, manifest, report, native_state, language="cxx")
            except Exception as exc:
                report["host_cxx_object"].update(status="FAIL", reason=str(exc))
    except Exception as exc:
        report.update(status="ERROR", error=str(exc))
        if args.host_inputs_only:
            report["host_input_check"].update(status="FAIL", reason=str(exc))
        if args.native_alloc_object and report["native_alloc_object"]["status"] != "UNRUN":
            report["native_alloc_object"].update(status="INVALID", reason=str(exc))
        if args.stage1_private_config_bundle is not None:
            report["host_private_config_prerequisite"] = {
                "status": "BLOCKED", "production_qualified": False, "reason": str(exc)}
    finally:
        (out / "result.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.host_inputs_only and report["status"] == "BLOCKED" and report["host_input_check"]["status"] == "PASS":
        return 0  # Only the explicitly requested runtime-independent inputs passed.
    if (args.stage1_private_config_bundle is not None and report["status"] == "BLOCKED" and
            report.get("host_private_config_prerequisite", {}).get("status") == "PASS" and
            (not args.host_cxx_object or report["host_cxx_object"]["status"] == "PASS") and
            (not args.native_alloc_object or report["native_alloc_object"]["status"] == "PASS")):
        return 0  # The requested object prerequisites passed.
    return 2  # Recording an unsupported frontier is not a green NumPy production gate.


if __name__ == "__main__":
    raise SystemExit(main())
