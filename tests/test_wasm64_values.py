"""Aggregates and exceptions of the IR on wasm64.

References: the LLVM Language Reference for ``insertvalue`` and
``extractvalue``; WebAssembly Core 3.0, 3.4.9 and 4.6.10 (try_table, throw) for
exceptions; pcc.backend.self_backend_unwind for the marks around a call.
"""

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.wasm64_link import link_wasm64
from tests.wasm64_host import UNAVAILABLE, call_exports

pytestmark = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)

TARGET = "wasm64-unknown-unknown"


def module(text, exports):
    return link_wasm64([("unit", emit_owned_object(f'target triple = "{TARGET}"\n' + text, TARGET))], exports)


@pytest.mark.parametrize("length", [4, 40])
def test_fields_of_an_aggregate(length, tmp_path):
    # Sixteen scalars travel in locals; a larger value lives in memory, and a
    # record taken from it is again in locals.
    whole = f"{{ i64, {{ i32, i64 }}, [{length} x i64] }}"
    text = f"""
define {whole} @make(i64 %a, i32 %b, i64 %c) {{
  %first = insertvalue {whole} zeroinitializer, i64 %a, 0
  %pair = insertvalue {{ i32, i64 }} undef, i32 %b, 0
  %full = insertvalue {{ i32, i64 }} %pair, i64 %c, 1
  %second = insertvalue {whole} %first, {{ i32, i64 }} %full, 1
  %last = insertvalue {whole} %second, i64 7, 2, {length - 1}
  ret {whole} %last
}}
define i64 @use(i64 %a, i64 %word, i64 %c) {{
  %b = trunc i64 %word to i32
  %value = call {whole} @make(i64 %a, i32 %b, i64 %c)
  %pair = extractvalue {whole} %value, 1
  %small = extractvalue {{ i32, i64 }} %pair, 0
  %large = extractvalue {{ i32, i64 }} %pair, 1
  %row = extractvalue {whole} %value, 2
  %end = extractvalue [{length} x i64] %row, {length - 1}
  %zero = extractvalue [{length} x i64] %row, 0
  %head = extractvalue {whole} %value, 0
  %wide = zext i32 %small to i64
  %s1 = mul i64 %head, 1000
  %s2 = add i64 %s1, %wide
  %s3 = mul i64 %s2, 1000
  %s4 = add i64 %s3, %large
  %s5 = mul i64 %s4, 10
  %s6 = add i64 %s5, %end
  %s7 = add i64 %s6, %zero
  ret i64 %s7
}}
"""
    assert call_exports(module(text, ["use"]), [("use", (3, 45, 678))], tmp_path) == [30456787]


EXCEPTIONS = """
@depth = global i64 0
declare void @llvm.pcc.unwind.site(i32)
declare ptr @llvm.pcc.unwind.landing(i32)
declare void @llvm.pcc.unwind.enter(ptr, ptr, ptr)

define void @thrower(i64 %n) {
  %room = alloca [100 x i64]
  store volatile i64 %n, ptr %room
  %odd = and i64 %n, 1
  %throws = icmp ne i64 %odd, 0
  br i1 %throws, label %throw, label %done
throw:
  %exception = inttoptr i64 %n to ptr
  call void @llvm.pcc.unwind.enter(ptr null, ptr null, ptr %exception)
  unreachable
done:
  ret void
}

define i64 @middle(i64 %n) {
  %room = alloca [50 x i64]
  store volatile i64 1, ptr %room
  call void @llvm.pcc.unwind.site(i32 0)
  call void @thrower(i64 %n)
  ret i64 1000
}

define i64 @caught(i64 %n) {
  %room = alloca i64
  store i64 5, ptr %room
  call void @llvm.pcc.unwind.site(i32 1)
  %value = call i64 @middle(i64 %n)
  %exception = call ptr @llvm.pcc.unwind.landing(i32 1)
  %none = icmp eq ptr %exception, null
  br i1 %none, label %plain, label %landing
plain:
  ret i64 %value
landing:
  %number = ptrtoint ptr %exception to i64
  %kept = load i64, ptr %room
  %sum = add i64 %number, %kept
  ret i64 %sum
}

define i64 @many(i64 %n) {
entry:
  br label %loop
loop:
  %i = phi i64 [ 0, %entry ], [ %next, %join ]
  %total = phi i64 [ 0, %entry ], [ %more, %join ]
  call void @llvm.pcc.unwind.site(i32 1)
  %value = call i64 @middle(i64 %i)
  %exception = call ptr @llvm.pcc.unwind.landing(i32 1)
  %none = icmp eq ptr %exception, null
  br i1 %none, label %join, label %landing
landing:
  %number = ptrtoint ptr %exception to i64
  br label %join
join:
  %got = phi i64 [ %value, %loop ], [ %number, %landing ]
  %more = add i64 %total, %got
  %next = add i64 %i, 1
  %again = icmp ult i64 %next, %n
  br i1 %again, label %loop, label %done
done:
  ret i64 %more
}

define weak void @__pcc_unwind_ended(ptr %exception) {
  store i64 77, ptr @depth
  ret void
}

define void @ends(i64 %n) {
  call void @llvm.pcc.unwind.site(i32 -1)
  call void @thrower(i64 %n)
  ret void
}

define i64 @ended() {
  %value = load i64, ptr @depth
  ret i64 %value
}
"""


def test_exceptions_reach_the_marked_call(tmp_path):
    calls = [("caught", (4,)), ("caught", (9,)), ("caught", (4,)),
             # Every second round leaves two frames of the C stack behind.
             ("many", (100000,)), ("ended", ()), ("ends", (2,)), ("ended", ()), ("ends", (3,)), ("ended", ())]
    total = sum(i if i % 2 else 1000 for i in range(100000))
    answers = call_exports(module(EXCEPTIONS, ["caught", "many", "ends", "ended"]), calls, tmp_path)
    assert answers[:7] == [1000, 14, 1000, total, 0, 0, 0]
    assert "unreachable" in answers[7] and answers[8] == 77
