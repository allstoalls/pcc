"""Private native request boundary for ``compile_python_multi``.

The ordered inputs are explicit API inputs, not single-entry CLI discovery.
The output is combined IR or a linked executable. A caller's profile dict is
mutable API state and cannot be transported. The real compiler owns validation,
emission and linking.
"""

from __future__ import annotations

import hashlib
import json
import os

REQUEST_SCHEMA = "pcc.python-multi-request.v2"
RESPONSE_SCHEMA = "pcc.python-multi-response.v2"
REQUEST_FIELDS = (
    "schema", "src_paths", "out_path", "module_names", "entry_module",
    "emit_llvm_only", "verbose", "ir_scaffold_mode", "backend", "target_triple",
    "recursive_stdlib", "runtime_archive", "link_args", "object_inputs",
)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_request(request):
    _require(isinstance(request, dict) and set(request) == set(REQUEST_FIELDS),
             "Python multi request fields differ")
    _require(request["schema"] == REQUEST_SCHEMA,
             "Python multi request schema differs")
    _require(request["backend"] == "self",
             "Python multi worker supports only the self backend")
    for key in ("verbose", "recursive_stdlib", "emit_llvm_only"):
        _require(type(request[key]) is bool, "invalid Python multi boolean: " + key)
    for key in ("src_paths", "link_args", "object_inputs"):
        _require(isinstance(request[key], list)
                 and all(isinstance(item, str) for item in request[key]),
                 "invalid Python multi sequence: " + key)
    modules = request["module_names"]
    _require(modules is None or (isinstance(modules, list)
             and all(isinstance(m, str) for m in modules)),
             "invalid Python multi module names")
    _require(isinstance(request["out_path"], str), "invalid Python multi output path")
    for key in ("entry_module", "ir_scaffold_mode", "target_triple", "runtime_archive"):
        value = request[key]
        _require(value is None or isinstance(value, str),
                 "invalid Python multi field: " + key)
    return request


def compile_request(request):
    from pcc.frontends.python.pipeline import compile_python_multi

    validate_request(request)
    compile_python_multi(
        request["src_paths"], request["out_path"],
        verbose=request["verbose"], emit_llvm_only=request["emit_llvm_only"],
        entry_module=request["entry_module"], module_names=request["module_names"],
        ir_scaffold_mode=request["ir_scaffold_mode"], backend="self",
        target_triple=request["target_triple"], recursive_stdlib=request["recursive_stdlib"],
        runtime_archive=request["runtime_archive"],
        link_args=tuple(request["link_args"]),
        object_inputs=tuple(request["object_inputs"]),
    )


def _output_identity(path):
    try:
        state = os.stat(path)
    except OSError:
        return None
    return (state.st_dev, state.st_ino, state.st_size, state.st_mtime_ns)


def run_native_multi(request_path, response_path):
    """Write a success receipt only after the compiler published the output."""
    _require(os.path.abspath(request_path) != os.path.abspath(response_path),
             "Python multi request aliases response")
    _require(not os.path.lexists(response_path), "Python multi response already exists")
    with open(request_path, "rb") as stream:
        raw = stream.read()
    request = validate_request(json.loads(raw.decode("utf-8")))
    output = os.path.abspath(request["out_path"])
    _require(output != os.path.abspath(request_path) and output != os.path.abspath(response_path),
             "Python multi output aliases transport")
    before = _output_identity(output)
    compile_request(request)
    after = _output_identity(output)
    _require(after is not None and after != before,
             "Python multi compiler published no output")
    with open(response_path, "x", encoding="utf-8") as stream:
        json.dump({"schema": RESPONSE_SCHEMA, "request_sha256": hashlib.sha256(raw).hexdigest(),
                   "outcome": "passed"}, stream)
        stream.write("\n")
    return 0
