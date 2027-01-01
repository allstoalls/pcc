"""The marks after a call that tell the unwinder where to go (self_backend_unwind)."""
import re

import pytest

from pcc.backend import BackendUnavailable
from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_asm
from pcc.backend.self_backend_x86_64_linux import emit_x86_64_linux_asm

DECLARATIONS = '''
declare i64 @callee(i64)
declare void @use(i64, ptr)
declare void @llvm.pcc.unwind.site(i32)
declare ptr @llvm.pcc.unwind.landing(i32)
declare void @llvm.pcc.unwind.enter(ptr, ptr, ptr)
declare void @llvm.pcc.unwind.line(i32)
'''


def arm64(body, optimize=True):
    return emit_aarch64_darwin_asm('target triple = "arm64-apple-darwin23.6.0"\n' + DECLARATIONS + body, optimize=optimize)


def x86_64(body):
    return emit_x86_64_linux_asm('target triple = "x86_64-unknown-linux-gnu"\n' + DECLARATIONS + body)


def after_call(assembly, count):
    """The instructions that follow the first call of `callee`."""
    lines = [line.strip() for line in assembly.split('\n') if not line.endswith(':')]
    at = next(index for index, line in enumerate(lines) if re.fullmatch(r'(bl|call) _?callee', line))
    return lines[at + 1:at + 1 + count]


def calling(site):
    mark = '  call void @llvm.pcc.unwind.site(i32 %s)\n' % site if site else ''
    return ('define i64 @f(i64 %x) {\nentry:\n' + mark
            + '  %r = call i64 @callee(i64 %x)\n  %s = add i64 %r, 1\n  ret i64 %s\n}\n')


@pytest.mark.parametrize('optimize', (False, True))
def test_exception_passes_through_a_site_without_a_landing(optimize):
    assert after_call(arm64(calling('0'), optimize), 1) == ['nop']
    assert after_call(x86_64(calling('0')), 2) == ['test esp, esp', 'nop']


@pytest.mark.parametrize('site', (None, '-1'))
def test_call_that_must_not_throw_has_no_mark(site):
    for optimize in (False, True):
        assert after_call(arm64(calling(site), optimize), 1)[0].split()[0] not in ('nop', 'cbnz')
    assert after_call(x86_64(calling(site)), 1) != ['test esp, esp']


@pytest.mark.parametrize('line,written', (('1', 1), ('814', 814), ('70000', 65535)))
def test_line_of_a_call_follows_it(line, written):
    mark = '  call void @llvm.pcc.unwind.line(i32 %s)\n' % line
    for optimize in (False, True):
        alone = arm64(calling(None).replace('  %r = ', mark + '  %r = '), optimize)
        assert after_call(alone, 1) == ['movz xzr, #%d' % written]
        both = arm64(calling('0').replace('  %r = ', mark + '  %r = '), optimize)
        assert after_call(both, 2) == ['nop', 'movz xzr, #%d' % written]
    plain, marked = x86_64(calling('0')), x86_64(calling('0').replace('  %r = ', mark + '  %r = '))
    assert after_call(marked, 3) == after_call(plain, 3)


def test_line_must_be_a_constant():
    for emit in (arm64, x86_64):
        with pytest.raises(BackendUnavailable, match='one constant line number'):
            emit(calling(None).replace('  %r = ', '  call void @llvm.pcc.unwind.line(i32 -2)\n  %r = '))


@pytest.mark.parametrize('site,jumps', ((None, True), ('0', False), ('-1', False)))
def test_call_with_a_site_keeps_its_frame(site, jumps):
    # A tail call would remove the frame that ends the unwinding.
    mark = '  call void @llvm.pcc.unwind.site(i32 %s)\n' % site if site else ''
    text = arm64('define i64 @f(i64 %x) {\nentry:\n' + mark + '  %r = call i64 @callee(i64 %x)\n  ret i64 %r\n}\n')
    assert ('  b _callee' in text) == jumps


LANDING = '''
define i64 @f(i64 %x) {
entry:
  %kept = mul i64 %x, 3
  call void @llvm.pcc.unwind.site(i32 1)
  %r = call i64 @callee(i64 %x)
  %e = call ptr @llvm.pcc.unwind.landing(i32 1)
  %caught = icmp ne ptr %e, null
  br i1 %caught, label %handler, label %done
handler:
  call void @use(i64 %kept, ptr %e)
  ret i64 %kept
done:
  %s = add i64 %r, %kept
  ret i64 %s
}
'''


@pytest.mark.parametrize('optimize', (False, True))
def test_landing_is_the_target_of_a_branch_that_is_never_taken(optimize):
    text = arm64(LANDING, optimize)
    branch, = after_call(text, 1)
    label = re.fullmatch(r'cbnz xzr, (\S+)', branch)[1]
    entry = text[text.index('\n' + label + ':\n'):]
    # The entry point recomputes sp from the frame pointer.
    assert re.match(r'\n\S+:\n  sub sp, x29, ', entry) or re.match(r'\n\S+:\n(  \S[^\n]*\n)?  (sub|add) sp, ', entry)


def test_landing_on_x86_64():
    text = x86_64(LANDING)
    test, branch = after_call(text, 2)
    assert test == 'test esp, esp'
    label = re.fullmatch(r'je (\S+)', branch)[1]
    assert re.search(re.escape(label) + r':\n  lea rsp, \[rbp - \d+\]\n', text)


def test_function_with_a_landing_saves_every_preserved_register_and_uses_none():
    # The unwinder restores only the frame pointer.
    text = arm64(LANDING)
    prologue = text[:text.index('bl _callee')]
    for number in range(19, 29):
        assert len(re.findall(r'\bx%d\b' % number, prologue)) == 1, number
    text = x86_64(LANDING)
    for register in ('r12', 'r13', 'r14', 'r15'):
        moves = [line for line in text.split('\n') if re.search(r'\b%s\b' % register, line)]
        assert moves and all(re.search(r'\[rsp \+ \d+\]', move) for move in moves), moves


def test_weak_and_ordinary_functions_carry_their_own_marks():
    text = arm64(LANDING.replace('define i64 @f', 'define weak i64 @f') + LANDING.replace('@f(', '@g('))
    labels = re.findall(r'cbnz xzr, (\S+)', text)
    assert len(set(labels)) == 2


def test_enter_jumps_with_the_frame_and_the_exception():
    body = ('define void @f(ptr %frame, ptr %entry, ptr %e) {\nentry:\n'
            '  call void @llvm.pcc.unwind.enter(ptr %frame, ptr %entry, ptr %e)\n  unreachable\n}\n')
    text = arm64(body)
    assert re.search(r'mov x29, x11\n  mov x30, x10\n  ret\n', text)
    assert re.search(r'mov rbp, rdx\n  jmp rax\n', x86_64(body))


def test_unsupported_uses_are_errors():
    with pytest.raises(BackendUnavailable, match='allocates stack storage'):
        arm64(LANDING.replace('entry:\n', 'entry:\n  %p = alloca i8, i64 %x\n  call void @use(i64 1, ptr %p)\n'))
    with pytest.raises(BackendUnavailable, match='constant site number'):
        x86_64(calling('%n').replace('@f(i64 %x)', '@f(i64 %x, i32 %n)'))
