"""Run wasm64 modules in a JavaScript engine that has 64-bit memories.

The engine is the host the target is for, not part of the compiler. Node 24 and
Deno 2.2 have the 64-bit memories and tables of WebAssembly 3.0.
"""

import functools
import glob
import json
import os
import shutil
import subprocess
from pathlib import Path

HOST = Path(__file__).resolve().parents[1] / "pcc" / "runtime" / "wasm64" / "host.mjs"

# A module that holds one table and one memory, both with 64-bit addresses.
_PROBE = ("process.exit(WebAssembly.validate(new Uint8Array("
          "[0,97,115,109,1,0,0,0,4,5,1,112,5,1,1,5,3,1,4,1])) ? 0 : 1)")


@functools.lru_cache(maxsize=1)
def engine() -> tuple[str, ...]:
    """The command that runs a script, or () when no engine here will do."""
    candidates = []
    if shutil.which("node"):
        candidates.append((shutil.which("node"),))
    # GitHub's runner images keep further Node versions here.
    cache = os.environ.get("RUNNER_TOOL_CACHE", "")
    if cache:
        candidates.extend((path,) for path in sorted(glob.glob(cache + "/node/*/*/bin/node"), reverse=True))
    for command in candidates:
        if subprocess.run([*command, "-e", _PROBE], capture_output=True, timeout=30).returncode == 0:
            return command
    if shutil.which("deno"):
        return (shutil.which("deno"), "run", "--allow-all")
    return ()


UNAVAILABLE = "" if engine() else "a JavaScript engine with memory64 (Node 24 or Deno) is required"


def run_script(path, *arguments, timeout=60, **options):
    return subprocess.run([*engine(), str(path), *map(str, arguments)], capture_output=True, text=True,
                          timeout=timeout, **options)


def call_exports(module: bytes, calls, directory) -> list:
    """Call exported functions; integers go in and come out as strings.

    ``calls`` lists ``(export, arguments)``. An answer is a number, 0 for a
    function without a result, or the text of the trap that ended the call.
    """
    (directory / "module.wasm").write_bytes(module)
    (directory / "calls.json").write_text(json.dumps([[name, list(map(str, values))] for name, values in calls]))
    script = directory / "calls.mjs"
    script.write_text("""
import fs from 'node:fs';
const directory = new URL('.', import.meta.url);
const imports = { env: { pcc_host_syscall: () => -38n } };
const { instance } = await WebAssembly.instantiate(fs.readFileSync(new URL('module.wasm', directory)), imports);
const answers = JSON.parse(fs.readFileSync(new URL('calls.json', directory), 'utf8')).map(([name, values]) => {
  try { return String(instance.exports[name](...values.map((value) => BigInt(value))) ?? 0); }
  catch (error) { return 'trap: ' + error.message; }
});
console.log(JSON.stringify(answers));
""")
    done = run_script(script)
    assert done.returncode == 0, done.stderr[-2000:]
    return [answer if answer.startswith("trap") else int(answer) for answer in json.loads(done.stdout)]
