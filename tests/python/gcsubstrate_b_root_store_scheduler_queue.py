"""Root store transactions, scheduler queue transfer/pop finalizers, refcount debug boundaries.

Split from ``test_gc_threading_substrate.py``; collected only through
that facade so pytest node ids stay stable.
"""
import pytest

from _gc_substrate_common import *  # noqa: F401,F403
from pcc.frontends.c.parse.c_lex import CLexer


def _c_header_identifiers(source):
    """Inspect C code, not documentation or diagnostic-string mentions."""
    def invalid_header(message, line, column):
        raise AssertionError(f"invalid C header at {line}:{column}: {message}")

    lexer = CLexer(invalid_header, lambda: None, lambda: None, lambda name: False)
    lexer.input(source)
    identifiers = set()
    while True:
        token = lexer.token()
        if token is None:
            return identifiers
        if token.type == "ID":
            identifiers.add(token.value)


def _assert_no_public_plan_identifiers(source, symbols):
    identifiers = _c_header_identifiers(source)
    for symbol in symbols:
        assert symbol not in identifiers, f"private root-plan identifier exposed: {symbol}"


@pytest.mark.parametrize("source", [
    "/* Finish with pcc_gc_store_root_plan_finish after unlock. */",
    "// Finish with pcc_gc_store_root_plan_finish after unlock.\n",
    'const char *message = "pcc_gc_store_root_plan_finish /* documentation */";',
    "void pcc_gc_store_root_plan_finish_other(void);",
])
def test_private_root_plan_header_check_ignores_non_identifier_mentions(source):
    _assert_no_public_plan_identifiers(source, ["pcc_gc_store_root_plan_finish"])


@pytest.mark.parametrize(("symbol", "declaration"), [
    ("pcc_gc_store_root_plan_init",
     "void pcc_gc_store_root_plan_init(PccGcStoreRootPlan *plan, int64_t backend);"),
    ("pcc_gc_store_root_plan_commit_locked",
     "int64_t\npcc_gc_store_root_plan_commit_locked(\nPccGcStoreRootPlan *plan,\nPyObject **slot, PyObject *value\n);"),
    ("pcc_gc_store_root_plan_finish",
     "void /* private declaration is still code */ pcc_gc_store_root_plan_finish(PccGcStoreRootPlan *plan);"),
])
def test_private_root_plan_header_check_rejects_injected_public_declaration(symbol, declaration):
    public_header = RUNTIME_HEADER.read_text(encoding="utf-8")
    with pytest.raises(AssertionError, match=f"private root-plan identifier exposed: {symbol}"):
        _assert_no_public_plan_identifiers(public_header + "\n" + declaration, [symbol])


def test_private_root_plan_header_check_fails_on_invalid_c():
    with pytest.raises(AssertionError, match="invalid C header.*unterminated block comment"):
        _assert_no_public_plan_identifiers("/* unterminated", ["pcc_gc_store_root_plan_finish"])


@pytest.mark.parametrize("kind", ["pcc_python"])
def test_root_store_zero_refcount_underflow_fails_stop_in_finish(
    tmp_path: Path,
    kind: str,
) -> None:
    executable = _compile_runtime_probe(
        tmp_path,
        kind=kind,
        threaded=True,
        stem="root_store_zero_refcount_underflow",
        source_text=r'''
            #include "py_internal.h"

            int main(void) {
                if (
                    pcc_refcount_strategy()
                    != PCC_REFCOUNT_STRATEGY_ATOMIC
                ) return 1;
                PyObject *obj = pcc_gc_alloc(64, PY_TYPE_LIST, 0);
                if (obj == 0) return 3;
                ((PyObjectHeader *)obj)->refcount = 0;
                PyObject *root = obj;
                pcc_gc_store_root(&root, 0);
                return 4;
            }
        ''',
    )
    run_env = dict(os.environ)
    run_env.pop("PCC_REFCOUNT_STRATEGY", None)
    run = subprocess.run(
        [str(executable)],
        capture_output=True,
        text=True,
        timeout=20,
        env=run_env,
    )
    assert run.returncode in {-int(signal.SIGABRT), 134}, (
        f"{kind} zero-refcount root underflow did not fail-stop: "
        f"{run.returncode}: "
        + run.stdout
        + run.stderr
    )


def test_c_public_refcount_debug_on_accepts_legitimate_cpy_handle(
    tmp_path: Path,
) -> None:
    executable = _compile_runtime_probe(
        tmp_path,
        kind="pcc_python",
        threaded=True,
        stem="public_refcount_debug_on_cpy_handle",
        source_text=r'''
            #include "py_internal.h"
            #include <stdint.h>

            static int64_t releases;

            static void release_foreign(void *value) {
                if (value == (void *)(uintptr_t)0x12340) releases++;
            }

            int main(void) {
                py_cpy_handle_set_release_fn(release_foreign);
                PyObject *handle = py_cpy_handle_new(
                    (void *)(uintptr_t)0x12340
                );
                if (handle == 0) return 2;
                if (py_type_of(handle) != PY_TYPE_CPY_HANDLE) return 3;
                py_incref(handle);
                if (
                    pcc_refcount_load(
                        &((PyObjectHeader *)handle)->refcount
                    ) != 2
                ) return 4;
                py_decref(handle);
                if (
                    pcc_refcount_load(
                        &((PyObjectHeader *)handle)->refcount
                    ) != 1
                ) return 5;
                py_decref(handle);
                return releases == 1 ? 0 : 6;
            }
        ''',
    )
    run_env = dict(os.environ)
    run_env["PCC_DEBUG_RUNTIME"] = "1"
    run_env.pop("PCC_REFCOUNT_STRATEGY", None)
    run = subprocess.run(
        [str(executable)],
        capture_output=True,
        text=True,
        timeout=20,
        env=run_env,
    )
    assert run.returncode == 0, run.stdout + run.stderr


@pytest.mark.parametrize(
    "mode", ["invalid_new", "invalid_old", "invalid_tag_int32_min"]
)
def test_c_root_store_debug_on_invalid_value_traps_after_expected_boundary(
    tmp_path: Path,
    mode: str,
) -> None:
    executable = _compile_runtime_probe(
        tmp_path,
        kind="pcc_python",
        threaded=True,
        stem="root_store_debug_on_invalid_boundary",
        source_text=r'''
            #include "py_internal.h"
            #include <signal.h>
            #include <stdint.h>
            #include <unistd.h>

            static PyObject *volatile observed_root = 0;
            static PyObject *volatile expected_root = 0;
            static PyObject *volatile count_object = 0;
            static volatile sig_atomic_t expected_refcount = 0;

            static void on_fatal(int signo) {
                if (
                    signo != SIGTRAP
                    && signo != SIGILL
                    && signo != SIGABRT
                ) _exit(30);
                if (observed_root != expected_root) _exit(31);
                if (count_object == 0) _exit(32);
                if (
                    ((PyObjectHeader *)count_object)->refcount
                    != expected_refcount
                ) _exit(33);
                _exit(0);
            }

            int main(int argc, char **argv) {
                if (argc != 2) return 1;
                if (signal(SIGTRAP, on_fatal) == SIG_ERR) return 2;
                if (signal(SIGILL, on_fatal) == SIG_ERR) return 3;
                if (signal(SIGABRT, on_fatal) == SIG_ERR) return 4;
                PyObject *invalid = (PyObject *)(uintptr_t)0x12340;

                if (argv[1][0] == 'n' || argv[1][0] == 't') {
                    PyObject *old = py_list_new(0);
                    if (old == 0) return 6;
                    pcc_gc_store_root(
                        (PyObject **)&observed_root,
                        old
                    );
                    if (
                        observed_root != old
                        || ((PyObjectHeader *)old)->refcount != 2
                    ) return 7;
                    expected_root = old;
                    count_object = old;
                    expected_refcount = 2;
                    if (argv[1][0] == 't') {
                        invalid = py_list_new(0);
                        if (invalid == 0) return 8;
                        ((PyObjectHeader *)invalid)->type_tag = INT32_MIN;
                    }
                    pcc_gc_store_root(
                        (PyObject **)&observed_root,
                        invalid
                    );
                    return 11;
                }

                PyObject *value = py_list_new(0);
                if (value == 0) return 9;
                observed_root = invalid;
                expected_root = value;
                count_object = value;
                expected_refcount = 2;
                pcc_gc_store_root(
                    (PyObject **)&observed_root,
                    value
                );
                return 10;
            }
        ''',
    )
    run_env = dict(os.environ)
    run_env["PCC_DEBUG_RUNTIME"] = "1"
    run_env.pop("PCC_REFCOUNT_STRATEGY", None)
    if mode == "invalid_new":
        argument = "new"
    elif mode == "invalid_old":
        argument = "old"
    else:
        argument = "tag"
    run = subprocess.run(
        [str(executable), argument],
        capture_output=True,
        text=True,
        timeout=20,
        env=run_env,
    )
    assert run.returncode == 0, (
        f"debug-on {mode} boundary returned {run.returncode}: "
        + run.stdout
        + run.stderr
    )
