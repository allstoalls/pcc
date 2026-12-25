"""Native and host command entry, with an owned metadata-only worker route."""

import sys


def _try_metadata_worker():
    # This owner also belongs to the ordinary worker facade. Keep the
    # metadata import lazy so non-worker commands use the normal CLI owner.
    from pcc.frontends.python.pipeline_frontend_metadata_worker import try_run_owned_metadata_worker

    # A process runs one worker for each manifest, until one fails.
    handled, status = False, 0
    for manifest_path in sys.argv[2:]:
        handled, status = try_run_owned_metadata_worker(manifest_path)
        if not handled or status != 0:
            break
    return handled, status


def _start_compiler_workers():
    """Keep the host compatibility entry outside native dependency discovery."""
    import sys as execution_runtime
    if execution_runtime.implementation.name != "pcc":
        from pcc.driver.cli_launcher import start_compiler_workers

        start_compiler_workers(sys.argv[1:])


_handled_metadata_worker = False
if (
    __name__ == "__main__"
    and len(sys.argv) >= 3
    and sys.argv[1] == "--pcc-python-multi-codegen-worker"
):
    _handled_metadata_worker, _worker_status = _try_metadata_worker()
    if _handled_metadata_worker and _worker_status != 0:
        sys.exit(_worker_status)

if not _handled_metadata_worker:
    if __name__ == "__main__":
        _start_compiler_workers()
    # Keep the direct module-scope import: the closed-world dependency
    # scanner uses this entry to discover the entire ordinary CLI closure.
    from pcc.driver.cli_bootstrap import bootstrap_cli_sys_argv_exit

    if __name__ == "__main__":
        bootstrap_cli_sys_argv_exit()
