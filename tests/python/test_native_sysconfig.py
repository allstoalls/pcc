"""``sysconfig`` routes through the pcc-owned recursive stdlib provider."""
from __future__ import annotations

import mmap
import os
import re
import subprocess
import textwrap
from pathlib import Path


_REPO_ROOT = Path(__file__).absolute().parents[2]


def _compile_to_ll(source: str, name: str, tmp_path: Path, *, mode: str) -> str:
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / f"{name}.py"
    out = tmp_path / f"{name}.ll"
    src.write_text(source, encoding="utf-8")
    compile_python(
        str(src),
        str(out),
        emit_llvm_only=True,
        ir_scaffold_mode=mode,
        recursive_stdlib=True,
    )
    return out.read_text(encoding="utf-8")


def _function_body(ir_text: str, fn_name_suffix: str) -> str | None:
    pattern = re.compile(
        r"define\s+[^\n]*?@[A-Za-z0-9_]*"
        + re.escape(fn_name_suffix)
        + r"\s*\([^)]*\)[^{]*\{(.+?)\n\}",
        re.DOTALL,
    )
    m = pattern.search(ir_text)
    return m.group(1) if m else None


def test_sysconfig_has_no_host_query_abi():
    from pcc.frontends.python.codegen.runtime_abi import RUNTIME_SIGNATURES

    header = _REPO_ROOT / "pcc" / "runtime" / "include" / "py_runtime.h"
    assert "py_sysconfig_get_config_var" not in RUNTIME_SIGNATURES
    assert "py_sysconfig_get_config_var" not in header.read_text(encoding="utf-8")


def test_sysconfig_get_config_var_dispatches_to_compiled_stdlib_provider(tmp_path):
    program = textwrap.dedent(
        """
        import sysconfig

        def f():
            return sysconfig.get_config_var("VERSION")
        """
    )

    ir_text = _compile_to_ll(program, "native_sysconfig_ir", tmp_path, mode="on")
    body = _function_body(ir_text, "f")

    assert body is not None
    assert "@user_sysconfig_get_config_var" in body, body
    assert "@py_sysconfig_get_config_var" not in body, body
    assert "cpy.import.sysconfig" not in body, body
    assert "cpy.fn.get_config_var" not in body, body


def test_native_sysconfig_runtime_returns_version_without_host_python(
    tmp_path, pcc_runtime_archive, python_program_compiler,
):
    from scripts.verify_nolibpython import check_native_linkage

    with pcc_runtime_archive.open("rb") as stream:
        with mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as image:
            assert image.find(b"py_sysconfig_get_config_var") == -1
            assert image.find(b"v=sysconfig.get_config_var(sys.argv[1])") == -1

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(
        textwrap.dedent(
            """
            import sysconfig as cfg
            from sysconfig import get_config_var as query

            def main() -> None:
                v = cfg.get_config_var("VERSION")
                print(v is not None, query("VERSION") == v)
                print(cfg.get_config_var("PCC_NATIVE_ABI_VERSION"), query("Py_ENABLE_SHARED"))
                print(cfg.get_config_var("LIBPYTHON") == "", query("NO_SUCH_PCC_CONFIG_KEY") is None)

            if __name__ == "__main__":
                main()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    python_program_compiler(
        str(src), str(exe), backend="self", runtime_archive=str(pcc_runtime_archive),
    )
    check_native_linkage(exe)
    run_env = os.environ.copy()
    run_env["PCC_NATIVE_ABI_VERSION"] = "pcc-config-test"
    run_env["PCC_HOST_PYTHON"] = "/usr/bin/false"
    run_env["PATH"] = str(tmp_path / "no-host-python")
    run = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=run_env,
    )
    assert run.returncode == 0, run.stderr
    assert run.stdout == "True True\npcc-config-test 0\nTrue True\n"
    assert run.stderr == ""
