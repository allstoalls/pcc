"""Host-only diagnostic of one real Stage1 x64 link, not a compiler pass.

No PCC import or monkeypatch occurs in the startup hook. The observer attaches
to the two naturally imported owner functions, and retains only
scalar input identities after the linker's normal validation. The coordinator
anchor is after successful executable/map publication and before temporary
input cleanup. Only the selected class_gen PCO and its original manifest are
copied. A separate CI validator must bind them to the successful image.

The observer is not tied to one version of the owner sources. It records their
hashes and requires them to stay the same through one job. A moved anchor, a
renamed local or an input the manifest does not list leaves no capture.
"""
from __future__ import annotations

import ast
import atexit
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import platform
import stat
import struct
import sys

FLAG = "PCC_BOOTSTRAP_STAGE1_PCO_INPUTS"
CONFIG = "PCC_HOST_STAGE1_PCO_CAPTURE_CONFIG"
TARGET = "x86_64-unknown-linux-gnu"
MODULE = "pcc.frontends.python.codegen.class_gen"
DIRECTORY = "stage1-pco-input-capture"
SCHEMA = "pcc.host-stage1-pco-capture.v1"
SETUP_SCHEMA = "pcc.host-stage1-pco-setup.v1"
MAP_SCHEMA = "pcc.owned-elf-function-map.v1"
CAP = 4 * 1024 * 1024
CHUNK = 1024 * 1024
PCO_CAP = 32 * CHUNK
MANIFEST_CAP = 512 * 1024
MAP_CAP = 128 * CHUNK
MAP_ROW_CAP = 64 * 1024
MAP_FUNCTION_CAP = 500_000
INPUT_CAP = 2048
IMAGE_CAP = 2**31
ANCHOR = "        if input_receipt_link is not None:"
SOURCES = (
    "pcc/frontends/python/pipeline.py",
    "pcc/backend/owned_elf_link.py",
    "pcc/backend/owned_elf_inputs.py",
    "pcc/frontends/python/pipeline_self_backend_link.py",
)
OWNERS = {
    "pcc/frontends/python/pipeline.py": ("pcc.frontends.python.pipeline",
                                       "_link_with_self_backend_direct_artifacts", ANCHOR),
    "pcc/backend/owned_elf_link.py": ("pcc.backend.owned_elf_link", "link_inputs", ""),
}
REQUIRED_ENV = {
    "PCC_SELF_LINK": "pcc", "PCC_SELF_OBJ": "pcc", "PCC_IR_TO_OBJ_EMITTER": "pcc",
    "PCC_DIRECT_INDEXED_KERNEL_CAPTURE": "1", "PCC_DIRECT_INDEXED_KERNEL_EMIT": "1",
    "PCC_DEFER_FRONTEND_CODEGEN": "0", "PCC_DEFER_FRONTEND_CODEGEN_PLAN": "",
    "PCC_DEFER_FRONTEND_OUTPUT": "", "PCC_DEFER_SELF_LINK_PLAN": "",
}
CONFLICT_FLAGS = (
    "PCC_HOST_ASSEMBLY_PROFILE", "PCC_HOST_ELF_STAGE_PROFILE", "PCC_HOST_ARM_BACKEND_PROFILE",
    "PCC_HOST_ASSEMBLY_PROFILE_CONFIG", "PCC_BOOTSTRAP_STAGE2_WORKER_CPU_PC",
    "PCC_DEBUG_SELF_IR_DUMP_DIR", "PCC_DEBUG_SELF_IR_INVOCATION",
)


def need(condition, message):
    if not condition:
        raise ValueError(message)


def digest(value, size=64):
    return (type(value) is str and len(value) == size
            and all(ch in "0123456789abcdef" for ch in value))


def _snapshot(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def checked_open(path, limit):
    path = Path(path)
    info = path.lstat()
    need(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit, "capture input type/size")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    stream = os.fdopen(fd, "rb")
    try:
        need(_snapshot(info) == _snapshot(os.fstat(stream.fileno())), "capture input changed before read")
    except BaseException:
        stream.close()
        raise
    return stream, info


def unchanged(path, stream, info):
    need(_snapshot(info) == _snapshot(os.fstat(stream.fileno())) == _snapshot(Path(path).lstat()),
         "capture input changed during read")


def checked_bytes(path, limit):
    stream, info = checked_open(path, limit)
    with stream:
        raw = stream.read(info.st_size + 1)
        need(len(raw) == info.st_size, "capture input extent changed")
        unchanged(path, stream, info)
    return raw


def file_sha(path, limit=IMAGE_CAP):
    stream, info = checked_open(path, limit)
    h = hashlib.sha256()
    total = 0
    with stream:
        while chunk := stream.read(CHUNK):
            total += len(chunk)
            need(total <= limit, "capture hash exceeds extent")
            h.update(chunk)
        need(total == info.st_size, "capture hash extent changed")
        unchanged(path, stream, info)
    return h.hexdigest()


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        need(key not in result, "duplicate JSON object key")
        result[key] = value
    return result


def _nonfinite(value):
    raise ValueError("nonfinite JSON: " + value)


def decode_json(raw):
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_nonfinite)
    need(type(value) is dict, "capture JSON must be object")
    return value


def read_json(path):
    raw = checked_bytes(path, CAP)
    return decode_json(raw), hashlib.sha256(raw).hexdigest()


def write_json(path, value):
    raw = (json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False) + "\n").encode("ascii")
    need(len(raw) <= CAP, "capture JSON exceeds cap")
    with Path(path).open("xb") as stream:
        stream.write(raw)


def source_rows(root):
    source = {}
    owners = {}
    for relative in SOURCES:
        path = Path(root) / relative
        raw = checked_bytes(path, CAP)
        git_blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        sha = hashlib.sha256(raw).hexdigest()
        source[relative] = {"git_blob": git_blob, "sha256": sha}
        if relative not in OWNERS:
            continue
        mod, fn, anchor = OWNERS[relative]
        text = raw.decode("utf-8")
        defs = [item for item in ast.parse(text).body if isinstance(item, ast.FunctionDef) and item.name == fn]
        need(len(defs) == 1 and not defs[0].decorator_list, "capture owner definition drift")
        node = defs[0]
        line = 0
        if anchor:
            matches = [i for i, raw_line in enumerate(text.splitlines(), 1) if raw_line == anchor]
            need(len(matches) == 1 and node.lineno < matches[0] <= node.end_lineno, "capture anchor drift")
            line = matches[0]
        owners[str(path)] = {"module": mod, "fn": fn, "firstline": node.lineno, "line": line, "sha256": sha}
    return source, owners


def _host():
    return (sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 15)
            and sys.platform == "linux" and platform.machine().lower() in ("x86_64", "amd64"))


def _conflict():
    return (sys.gettrace() is not None or sys.getprofile() is not None
            or any(sys.monitoring.get_tool(i) is not None for i in range(6)))


def _route(environment, output):
    return (all(environment.get(name) == value for name, value in REQUIRED_ENV.items())
            and not any(environment.get(name, "") not in ("", "0") for name in CONFLICT_FLAGS)
            and environment.get("PCC_OWNED_ELF_FUNCTION_MAP_FOR") == output)


def _command(command, root):
    need(type(command) in (tuple, list) and len(command) == 9
         and all(type(item) is str for item in command), "capture command shape")
    need(list(command[:6]) == [sys.executable, "-m", "pcc", "--backend", "self", "--ir-scaffold=on"]
         and command[6] == str(Path(root) / "pcc/__main__.py") and command[7] == "-o",
         "capture is not the actual Stage1 command")
    output = command[8]
    need(os.path.isabs(output) and os.path.abspath(output) == output and Path(output).name == "pcc1",
         "capture requires exact Stage1 output")
    return output


def prepare_environment(root, directory, environment, source, runtime, compiler_sha256, target, *, command, retain_relink_inputs=False):
    """Advisory parent setup; never invoke a compiler or change its command."""
    try:
        root = Path(root).resolve(strict=True)
        directory = Path(directory)
        need(_host() and target == TARGET and source.get("clean_commit") is True
             and digest(source.get("commit"), 40) and digest(source.get("source_sha256")),
             "capture host or source is unqualified")
        output = _command(command, root)
        need(directory == Path(output).parent / DIRECTORY and _route(environment, output), "capture route conflict")
        need(environment.get("PCC_RUNTIME_ARCHIVE") == runtime.get("path") and digest(runtime.get("sha256"))
             and digest(compiler_sha256), "capture runtime/host identity")
        need(CONFIG not in environment and CONFIG not in os.environ and not _conflict(), "capture observer conflict")
        need(environment.get("PYTHONPATH", "") == os.environ.get("PYTHONPATH", "")
             and "sitecustomize" not in sys.modules
             and importlib.util.find_spec("sitecustomize") is None
             and importlib.machinery.PathFinder.find_spec("sitecustomize", [str(root)]) is None,
             "capture startup path conflict")
        source_files, owners = source_rows(root)
        adapter = checked_bytes(Path(__file__).resolve(), CAP)
        directory.mkdir(exist_ok=False)
        with (directory / "_pcc_host_stage1_pco_capture.py").open("xb") as stream:
            stream.write(adapter)
        with (directory / "sitecustomize.py").open("x", encoding="ascii") as stream:
            # Descendant workers do not even import the observer module.
            stream.write("import sys\nif sys.orig_argv == " + repr(list(command)) +
                         ":\n    from _pcc_host_stage1_pco_capture import install\n    install()\n")
        config = {
            "schema": SETUP_SCHEMA, "root": str(root), "argv": list(command), "out": output,
            "target": target, "source": source, "runtime": runtime,
            "python_sha256": compiler_sha256, "python_version": list(sys.version_info),
            "adapter_sha256": hashlib.sha256(adapter).hexdigest(),
            "source_files": source_files, "owners": owners,
        }
        write_json(directory / "setup.json", config)
        need(type(retain_relink_inputs) is bool, "capture relink request type")
        if retain_relink_inputs:
            write_json(directory / "relink-request.json", {"schema": "pcc.stage1-relink-request.v1", "setup_sha256": file_sha(directory / "setup.json", CAP)})
        result = environment.copy()
        result[CONFIG] = str(directory / "setup.json")
        inherited = environment.get("PYTHONPATH", "")
        result["PYTHONPATH"] = str(directory) + (os.pathsep + inherited if inherited else "")
        return result
    except Exception:
        # Incomplete setup remains private and can never qualify for export.
        return environment


def manifest_bytes(rows):
    data = ["pcc.macho-internal-inputs.v1\n", str(len(rows)) + "\n"]
    data.extend(row["kind"] + "\t" + row["path"] + "\n" for row in rows)
    raw = "".join(data).encode("utf-8")
    need(len(raw) <= MANIFEST_CAP, "capture manifest extent")
    return raw


def check_rows(rows, selected_index=None):
    need(type(rows) is list and 0 < len(rows) <= INPUT_CAP, "capture input count")
    seen = set()
    modules = set()
    total = 0
    for row in rows:
        need(type(row) is dict and set(row) == {"module", "kind", "path", "bytes", "sha256"}, "capture row shape")
        path, mod, kind, size = row["path"], row["module"], row["kind"], row["bytes"]
        need(type(path) is str and os.path.isabs(path) and os.path.abspath(path) == path
             and not any(ch in path for ch in ("\n", "\r", "\t", "\0"))
             and path not in seen and kind in ("PCO", "ASM"), "capture row path/kind")
        need(type(mod) is str and bool(mod) and len(mod) <= 1024 and "\0" not in mod
             and mod not in modules, "capture module identity")
        need(type(size) is int and 0 < size <= IMAGE_CAP and digest(row["sha256"]), "capture row size/hash")
        seen.add(path)
        modules.add(mod)
        total += size
        need(total <= IMAGE_CAP, "capture direct input total")
    if selected_index is not None:
        need(type(selected_index) is int and 0 <= selected_index < len(rows), "capture selected index")
        chosen = rows[selected_index]
        need(chosen["module"] == MODULE and chosen["kind"] == "PCO"
             and chosen["bytes"] <= PCO_CAP, "capture selected PCO")
    return total


def staged(loc, cfg):
    """Normal link return only: copy verified identities, not the store/frame."""
    need(loc["output"] == cfg["out"] + ".tmp" and loc["target"] == TARGET
         and loc["entry"] == "_start" and not loc["export_symbols"] and not loc["map_path"]
         and loc["function_map_path"] == cfg["out"] + ".tmp.functions.jsonl", "capture link identity")
    need(loc["manifest"] and not loc["assembly"] and not loc["objects"], "capture manifest-only input route")
    store = loc["store"]
    runtime = cfg["runtime"]
    need(loc["archives"] == [runtime["path"]] and store.archive_hashes == [runtime["sha256"]],
         "capture runtime archive identity")
    ordered = loc["ordered"]
    need(0 < len(ordered) <= INPUT_CAP and len(store.sources) >= len(ordered), "capture staged source count")
    # The linker must not have read a file that the manifest does not list.
    need([source.path for source in store.sources if source.whole_file] == [path for _, path in ordered],
         "capture link inputs differ from the manifest")
    rows = []
    total = 0
    seen = set()
    for (kind, path), source in zip(ordered, store.sources[:len(ordered)]):
        need(type(kind) is str and kind in ("ASM", "PCO") and type(path) is str
             and os.path.isabs(path) and path not in seen
             and source.path == path == source.label and source.kind == kind
             and source.whole_file is True and source.offset == 0
             and type(source.size) is int and source.size > 0 and digest(source.sha256),
             "capture actual direct source identity")
        seen.add(path)
        total += source.size
        need(total <= IMAGE_CAP, "capture direct input total")
        rows.append({"kind": kind, "path": path, "bytes": source.size, "sha256": source.sha256})
    need(digest(loc["manifest_hash"]), "capture consumed manifest hash")
    return {"rows": rows, "manifest_path": loc["manifest"], "manifest_sha256": loc["manifest_hash"],
            "archive_sha256": store.archive_hashes[0]}


def map_selected_identity(path, selected, selected_index):
    """Bounded scan of the selected object's actual physical function rows."""
    stream, info = checked_open(path, MAP_CAP)
    h = hashlib.sha256()
    total = count = hits = 0
    with stream:
        first = stream.readline(MAP_ROW_CAP + 1)
        need(0 < len(first) <= MAP_ROW_CAP and first.endswith(b"\n"), "capture map header extent")
        header = decode_json(first)
        need(header.get("schema") == MAP_SCHEMA and header.get("target") == TARGET
             and digest(header.get("image_sha256"))
             and type(header.get("image_bytes")) is int and 0 < header["image_bytes"] <= IMAGE_CAP
             and type(header.get("function_count")) is int and 0 < header["function_count"] <= MAP_FUNCTION_CAP,
             "capture map header")
        h.update(first)
        total += len(first)
        while raw := stream.readline(MAP_ROW_CAP + 1):
            need(len(raw) <= MAP_ROW_CAP and raw.endswith(b"\n"), "capture map row extent")
            row = decode_json(raw)
            count += 1
            total += len(raw)
            need(count <= header["function_count"] and total <= MAP_CAP, "capture map count")
            h.update(raw)
            if row.get("origin_label") == selected["path"] or row.get("object_index") == selected_index:
                need(row.get("origin_label") == selected["path"] and row.get("object_index") == selected_index
                     and row.get("origin_sha256") == selected["sha256"] and row.get("origin_offset") == 0,
                     "capture selected map provenance differs")
                hits += 1
        need(count == header["function_count"] and total == info.st_size and hits > 0, "capture map terminal count")
        unchanged(path, stream, info)
    return {"image_sha256": header["image_sha256"], "image_bytes": header["image_bytes"],
            "map_sha256": h.hexdigest(), "map_bytes": total, "selected_map_functions": hits}


def copy_pco(source, dest, selected):
    stream, info = checked_open(source, PCO_CAP)
    h = hashlib.sha256()
    total = 0
    with stream, Path(dest).open("xb") as output:
        header = stream.read(20)
        need(len(header) == 20 and header[:7] == b"\x7fELF\x02\x01\x01"
             and struct.unpack_from("<HH", header, 16) == (1, 62), "capture selected is not x64 ELF64 ET_REL")
        output.write(header)
        h.update(header)
        total += len(header)
        while chunk := stream.read(CHUNK):
            total += len(chunk)
            need(total <= PCO_CAP, "capture PCO copy cap")
            h.update(chunk)
            output.write(chunk)
        need(total == info.st_size == selected["bytes"] and h.hexdigest() == selected["sha256"],
             "capture selected PCO changed")
        unchanged(source, stream, info)


def retain_relink_inputs(directory, rows, setup_sha, capture_sha):
    """Retain same-filesystem immutable link inputs privately, never copy bytes."""
    directory = Path(directory)
    request, _ = read_json(directory / "relink-request.json")
    need(request == {"schema": "pcc.stage1-relink-request.v1", "setup_sha256": setup_sha},
         "relink request identity")
    check_rows(rows)
    dest = directory / "relink-private"
    dest.mkdir(exist_ok=False)
    retained = []
    for index, row in enumerate(rows):
        source = Path(row["path"])
        stream, info = checked_open(source, row["bytes"])
        with stream:
            need(info.st_size == row["bytes"], "relink source extent")
            target = dest / (str(index).zfill(5) + (".pco" if row["kind"] == "PCO" else ".s"))
            os.link(source, target, follow_symlinks=False)
            # Creating a hardlink changes ctime. Device/inode/extent/mtime
            # remain authoritative; private consumer rehashes every input.
            left = source.lstat()
            right = target.lstat()
            live = os.fstat(stream.fileno())
            identity = lambda st: (st.st_dev, st.st_ino, st.st_mode, st.st_size, st.st_mtime_ns)
            need(identity(left) == identity(right) == identity(live) == identity(info),
                 "relink hardlink identity differs")
        retained.append(dict(row, retained_path=str(target)))
    manifest = dest / "ordered-inputs.txt"
    raw = manifest_bytes([dict(row, path=row["retained_path"]) for row in retained])
    with manifest.open("xb") as stream:
        stream.write(raw)
    write_json(dest / "receipt.json", {"schema": "pcc.stage1-relink-private.v1", "setup_sha256": setup_sha,
               "capture_sha256": capture_sha, "manifest_sha256": hashlib.sha256(raw).hexdigest(),
               "inputs": retained})


def publish(loc, cfg, staging, directory, setup_sha):
    output = cfg["out"]
    need(str(loc["out_path"]) == output and loc["tmp_out_path"] == output + ".tmp"
         and loc["input_manifest"] == staging["manifest_path"] and loc["runtime_archive"] == cfg["runtime"]["path"]
         and not loc["extra_link_inputs"] and not loc["extra_link_args"] and not loc["needs_native_extension_exports"]
         and loc["input_receipt_link"] is None, "capture coordinator identity")
    rows = staging["rows"]
    need(len(loc["artifacts"]) == len(loc["ordered"]) == len(rows), "capture artifact count")
    for row, (mod, raw_kind, raw_path), (kind, path) in zip(rows, loc["artifacts"], loc["ordered"]):
        need(row["kind"] == kind == str(raw_kind) and row["path"] == path == os.path.abspath(str(raw_path)),
             "capture artifact source/order differs")
        row["module"] = mod
    check_rows(rows)
    indices = [i for i, row in enumerate(rows) if row["module"] == MODULE]
    need(len(indices) == 1, "capture selected module identity")
    index = indices[0]
    check_rows(rows, index)
    selected = rows[index]
    raw = checked_bytes(staging["manifest_path"], MANIFEST_CAP)
    need(raw == manifest_bytes(rows) and hashlib.sha256(raw).hexdigest() == staging["manifest_sha256"],
         "capture consumed manifest bytes differ")
    map_identity = map_selected_identity(output + ".functions.jsonl", selected, index)
    # The ordinary coordinator already validated the map against the published
    # image. Independently hash it once here, streaming without retaining it.
    need(Path(output).stat().st_size == map_identity["image_bytes"]
         and file_sha(output) == map_identity["image_sha256"], "capture published image identity")
    copy_pco(selected["path"], directory / "class-gen.pco", selected)
    with (directory / "ordered-inputs.txt").open("xb") as stream:
        stream.write(raw)
    write_json(directory / "capture.json", {
        "schema": SCHEMA, "scope": "FULL_INPUTS_VALIDATED_IN_JOB_ONLY",
        "source": cfg["source"], "runtime": cfg["runtime"], "source_files": cfg["source_files"],
        "owners": cfg["owners"], "target": TARGET, "output": output,
        "setup_sha256": setup_sha, "pid": os.getpid(),
        "manifest_sha256": staging["manifest_sha256"], "archive_sha256": staging["archive_sha256"],
        "inputs": rows, "selected_index": index, "selected": selected, **map_identity,
    })
    # Optional retention is independent of the normal Stage1/map/selected PCO
    # receipt. A cross-device or incomplete hardlink set stays unavailable.
    if (directory / "relink-request.json").is_file():
        try:
            retain_relink_inputs(directory, rows, setup_sha, file_sha(directory / "capture.json", CAP))
        except Exception:
            pass


class Observer:
    def __init__(self, cfg, directory, setup_sha):
        self.cfg, self.directory, self.setup_sha = cfg, directory, setup_sha
        self.m = sys.monitoring
        self.tool = next(i for i in range(6) if self.m.get_tool(i) is None)
        self.name = "pcc-stage1-pco-" + str(os.getpid())
        self.modules, self.codes, self.completed = {}, {}, set()
        self.staging = None
        self.done = self.failed = False

    def arm(self):
        self.m.use_tool_id(self.tool, self.name)
        try:
            self.m.register_callback(self.tool, self.m.events.PY_START, self.start)
            self.m.register_callback(self.tool, self.m.events.PY_RETURN, self.ret)
            self.m.register_callback(self.tool, self.m.events.LINE, self.line)
            self.m.set_events(self.tool, self.m.events.PY_START)
        except Exception:
            self.failed = True
            self.close()
            raise
        atexit.register(self.close)

    def start(self, code, offset):
        if self.failed:
            return self.m.DISABLE
        row = self.cfg["owners"].get(code.co_filename)
        if code.co_name != "<module>" or row is None:
            return self.m.DISABLE
        try:
            frame = sys._getframe(1)
            need(frame.f_code is code and frame.f_globals.get("__name__") == row["module"]
                 and file_sha(code.co_filename, CAP) == row["sha256"], "capture actual module import")
            need(code not in self.modules and row["module"] not in self.completed, "capture unique owner")
            self.modules[code] = row
            self.m.set_local_events(self.tool, code, self.m.events.PY_RETURN)
        except Exception:
            self.failed = True
        return self.m.DISABLE

    def ret(self, code, offset, value):
        if self.failed:
            return self.m.DISABLE
        try:
            frame = sys._getframe(1)
            need(frame.f_code is code, "capture actual return frame")
            if code in self.modules:
                row = self.modules.pop(code)
                fn = frame.f_globals[row["fn"]]
                c = fn.__code__
                need(c.co_filename == code.co_filename and c.co_name == row["fn"]
                     and c.co_firstlineno == row["firstline"], "capture exact owner code")
                self.codes[c] = row
                self.completed.add(row["module"])
                self.m.set_local_events(self.tool, code, 0)
                self.m.set_local_events(self.tool, c, self.m.events.LINE if row["line"] else self.m.events.PY_RETURN)
                if len(self.completed) == len(self.cfg["owners"]):
                    self.m.set_events(self.tool, 0)
                return self.m.DISABLE
            row = self.codes.get(code)
            need(row is not None and row["fn"] == "link_inputs", "capture actual link return")
            loc = frame.f_locals
            if loc.get("output") != self.cfg["out"] + ".tmp":
                return None
            need(value is None and self.staging is None, "capture unique normal link return")
            self.staging = staged(loc, self.cfg)
        except Exception:
            self.failed = True
        return self.m.DISABLE

    def line(self, code, lineno):
        if self.failed:
            return self.m.DISABLE
        row = self.codes.get(code)
        if row is None or lineno != row["line"]:
            return self.m.DISABLE
        try:
            frame = sys._getframe(1)
            need(frame.f_code is code, "capture actual precleanup frame")
            loc = frame.f_locals
            if str(loc.get("out_path")) != self.cfg["out"]:
                return None
            need(self.staging is not None and not self.done, "capture matching verified link")
            publish(loc, self.cfg, self.staging, self.directory, self.setup_sha)
            self.done = True
            self.staging = None
        except Exception:
            self.failed = True
        return self.m.DISABLE

    def close(self):
        ok = False
        try:
            if self.m.get_tool(self.tool) == self.name:
                self.m.set_events(self.tool, 0)
                for code in (*self.modules, *self.codes):
                    self.m.set_local_events(self.tool, code, 0)
                for event in (self.m.events.PY_START, self.m.events.PY_RETURN, self.m.events.LINE):
                    self.m.register_callback(self.tool, event, None)
                self.m.free_tool_id(self.tool)
                ok = True
        except Exception:
            pass
        try:
            if self.done and not self.failed and ok and len(self.completed) == len(self.cfg["owners"]):
                write_json(self.directory / "observer-complete.json", {
                    "status": "COMPLETE", "pid": os.getpid(),
                    "capture_sha256": file_sha(self.directory / "capture.json", CAP),
                })
        except Exception:
            pass


def install():
    """Child startup hook. Descendants refuse before importing any PCC code."""
    location = os.environ.get(CONFIG)
    if not location:
        return
    try:
        path = Path(location)
        cfg, setup_sha = read_json(path)
        if sys.orig_argv != cfg.get("argv"):  # exact original process only
            return
        need(cfg["schema"] == SETUP_SCHEMA and _host() and cfg["target"] == TARGET
             and cfg["python_version"] == list(sys.version_info), "capture child identity")
        root = Path(cfg["root"])
        need(Path.cwd().resolve() == root and _command(sys.orig_argv, root) == cfg["out"]
             and _route(os.environ, cfg["out"]) and not _conflict()
             and path.parent == Path(cfg["out"]).parent / DIRECTORY, "capture child route")
        need(file_sha(Path(sys.executable).resolve()) == cfg["python_sha256"]
             and file_sha(Path(__file__).resolve(), CAP) == cfg["adapter_sha256"],
             "capture child executable/adapter identity")
        sources, owners = source_rows(root)
        need(sources == cfg["source_files"] and owners == cfg["owners"]
             and not any(row["module"] in sys.modules for row in owners.values()),
             "capture child source owner drift")
        Observer(cfg, path.parent, setup_sha).arm()
    except Exception:
        # The ordinary compiler remains exactly the command the caller chose.
        return
