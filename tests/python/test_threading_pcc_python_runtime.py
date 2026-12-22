from __future__ import annotations

import re
import subprocess
import textwrap
from pathlib import Path

from tests.runtime_build_cache import cached_pcc_python_runtime


def test_threaded_pcc_python_runtime_selects_owned_pthread_kernel_source() -> None:
    runtime = Path(__file__).absolute().parents[2] / "pcc" / "runtime"
    makefile = (runtime / "Makefile").read_text(encoding="utf-8")

    # Every runtime is threaded, so no condition guards the module.
    assert "\nPY_MODULES += freestanding_thread_kernel_pthread\n" in makefile
    assert "ifeq ($(PCC_WITH_THREADS),1)" not in makefile
    kernels = set(re.findall(r"\bfreestanding_thread_kernel\w*", makefile))
    assert kernels == {"freestanding_thread_kernel_pthread"}


def test_default_pcc_python_thread_object_runs_its_target(tmp_path) -> None:
    from pcc.frontends.python.pipeline import compile_python

    runtime = cached_pcc_python_runtime()
    archive = runtime / "libpy_runtime_pcc_py.a"
    source = tmp_path / "pcc_python_thread_sync.py"
    executable = tmp_path / "pcc_python_thread_sync"
    source.write_text(
        textwrap.dedent(
            """
            from threading import Thread

            values = []

            def worker() -> None:
                values.append(7)

            def main() -> None:
                thread = Thread(target=worker)
                print(len(values))
                thread.start()
                thread.join()
                print(len(values))

            if __name__ == "__main__":
                main()
            """
        ).lstrip(),
        encoding="utf-8",
    )
    compile_python(
        str(source),
        str(executable),
        backend="self",
        ir_scaffold_mode="on",
        runtime_archive=str(archive),
    )

    completed = subprocess.run(
        [str(executable)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip().splitlines() == ["0", "1"]
