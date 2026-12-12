"""GNU/Linux signal jump ABI: original glibc symbol and direct caller frame."""
from pathlib import Path
import platform
import shutil
import subprocess
import sys

import pytest

from pcc.backend.elf_x86_64 import parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, _compile_preprocessed_translation_unit_artifact
from pcc.frontends.c.parse import make_c_parser
from pcc.frontends.c.passes.context import PassContext
from pcc.frontends.c.passes.escape_analysis import EscapeAnalysisPass
from pcc.frontends.c.preprocessor import preprocess

GNU_TARGETS = (("x86_64-unknown-linux-gnu", 200), ("aarch64-unknown-linux-gnu", 312))
SOURCE = r"""
#include <setjmp.h>
int jump_caller(sigjmp_buf env) { if (sigsetjmp(env, 1)==0) return 0; return 1; }
void jump_back(sigjmp_buf env) { siglongjmp(env, 0); }
"""


@pytest.mark.parametrize("target,width", GNU_TARGETS)
def test_glibc_sigsetjmp_symbol_layout_and_nonlocal_jump_attributes(target, width, monkeypatch):
    source=SOURCE+f"\n_Static_assert(sizeof(jmp_buf)=={width}, \"jmp_buf\");\n"
    source+=f"_Static_assert(sizeof(sigjmp_buf)=={width}, \"sigjmp_buf\");\n"
    source+="_Static_assert(_Alignof(sigjmp_buf)==8, \"signal alignment\");\n"
    text=preprocess(source,target_triple=target)
    assert "__sigsetjmp" in text
    assert "int sigsetjmp(" not in text
    def forbidden(*args,**kwargs):pytest.fail("owned preprocessing/emission invoked host compiler")
    monkeypatch.setattr(subprocess,"Popen",forbidden)
    artifact=_compile_preprocessed_translation_unit_artifact("signal_jump",text,target_triple=target)
    ir=artifact["ir_text"]
    decl=next(line for line in ir.splitlines() if line.startswith("declare i32 @__sigsetjmp("))
    assert decl.endswith(" returns_twice")
    back=next(line for line in ir.splitlines() if line.startswith("declare void @siglongjmp("))
    assert back.endswith(" noreturn")
    calls = [line for line in ir.splitlines() if "call i32" in line]
    assert any("@__sigsetjmp(" in line for line in calls)
    assert not any("@sigsetjmp(" in line for line in calls)
    obj=parse_relocatable(emit_owned_object(ir,target))
    unresolved={s.name for s in obj.symbols if s.name and not s.section_index}
    assert {"__sigsetjmp","siglongjmp"} <= unresolved
    assert "sigsetjmp" not in unresolved


@pytest.mark.parametrize("target", (
    "x86_64-unknown-linux-musl", "x86_64-unknown-linux", "aarch64-apple-darwin",
    "x86_64-pc-windows-msvc", "x86_64-pc-windows-gnu",
))
def test_non_gnu_targets_keep_preexisting_symbol_spelling(target):
    text=preprocess(SOURCE,target_triple=target)
    assert "__sigsetjmp" not in text
    assert "sigsetjmp" in text


def test_glibc_macro_is_visible_to_existing_escape_and_stack_allocation_analysis():
    text=preprocess(SOURCE,target_triple=GNU_TARGETS[0][0])
    ast=make_c_parser().parse(text)
    ctx=PassContext()
    EscapeAnalysisPass().run(ast,ctx)
    assert ctx.get_func("jump_caller").has_setjmp


# Save/restore actual process mask in a separate test binary. No signal is
# delivered. Test both savemask values, zero->one return and a modified
# volatile local, without a forwarding wrapper or a fake runtime symbol.
EXEC_SOURCE = r"""
#include <setjmp.h>
#include <signal.h>
static int test(int save) {
    sigjmp_buf env;
    sigset_t one, before, actual;
    volatile int changed=0;
    if (sigemptyset(&one) || sigaddset(&one,SIGUSR1)) return 2;
    if (sigprocmask(SIG_BLOCK,&one,&before)) return 3;
    switch (sigsetjmp(env,save)) {
        case 0:
            changed=41;
            if (sigprocmask(SIG_UNBLOCK,&one,0)) return 4;
            siglongjmp(env,0);
            return 5;
        case 1: break;
        default: return 6;
    }
    if (changed!=41) return 7;
    if (sigprocmask(SIG_SETMASK,0,&actual)) return 8;
    if (sigismember(&actual,SIGUSR1)!=save) return 9;
    if (sigprocmask(SIG_SETMASK,&before,0)) return 10;
    return 0;
}
int main(void) { int a=test(1); if(a) return a; return test(0); }
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: sys.platform.startswith("linux") and platform.machine() in ("x86_64","amd64") and platform.libc_ver()[0]=="glibc")
def test_actual_glibc_sigsetjmp_direct_context_matches_system_reference(tmp_path):
    source=tmp_path/"signal_jump.c";source.write_text(EXEC_SOURCE)
    compiler=shutil.which("cc")
    assert compiler,"genuine C11 system reference compiler required"
    reference=tmp_path/"reference"
    result=subprocess.run([compiler,"-std=c11","-D_POSIX_C_SOURCE=200809L","-O2",str(source),"-o",str(reference)],capture_output=True,timeout=20)
    assert result.returncode==0,result.stderr
    oracle=subprocess.run([str(reference)],capture_output=True,timeout=10)
    assert (oracle.returncode,oracle.stdout,oracle.stderr)==(0,b"",b"")
    assert source.read_text()==EXEC_SOURCE
    evaluator=CEvaluator(backend="self",target_triple=GNU_TARGETS[0][0])
    units=evaluator.compile_translation_units([TranslationUnit(source.name,str(source),source.read_text())],
        use_system_cpp=False,use_compile_cache=False)
    actual=evaluator.run_compiled_translation_units_with_system_cc(units,optimize=True,timeout=20)
    assert actual.returncode==0,(actual.stdout,actual.stderr)
    assert not actual.stdout and not actual.stderr
