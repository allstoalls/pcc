"""The full owned mem2reg uses exact conservative raw local-name tokens."""

import re

import pytest

from pcc.ir.optimization import mem2reg as owned
from tests.owned_ir_validation import verify_ir_text


@pytest.mark.parametrize("text", (
    "",
    "%",
    "%%a %a %a.$ %% %a0 %-p\n",
    '  %answer = call i64 @f(ptr c"%literal", i64 %operand) ; %comment',
    '  %"quoted \\22%inside" = add i64 %source, %source ; %comment',
    '  名前 %é.no_asciiname %%ok %oké %ok_after ; %quoted\n',
))
def test_local_names_match_raw_maximal_token_reference(text):
    # The use classifier/final guard deliberately scan quotes and comments,
    # unlike the operand rewriter. Keep first encounter order and no repeats.
    reference = list(dict.fromkeys(re.findall(r"%([A-Za-z0-9_.$-]+)", text)))
    assert owned._local_names(text) == reference


def test_scanner_does_not_index_literal_gaps():
    class CountedText(str):
        def __getitem__(self, index):
            if isinstance(index, int):
                self.character_reads += 1
            return super().__getitem__(index)

    text = CountedText(
        "  %answer = call i64 @ordinary_compiler_operation(i64 %entry_offset, i64 42)\n"
    )
    text.character_reads = 0
    expected = ["answer", "entry_offset"]
    assert owned._local_names(text) == expected
    # At most one subscript per name byte plus its final non-name byte.
    assert text.character_reads <= sum(len(name) + 1 for name in expected)


DIAMOND = """declare void @observe(ptr)
define i64 @merge(i1 %condition, i64 %incoming) {
entry:
  %slot = alloca i64
  %slot.tail = alloca i64
  call void @observe(ptr %slot.tail)
  br i1 %condition, label %left, label %right
left:
  store i64 41, ptr %slot
  br label %join
right:
  store i64 %incoming, ptr %slot
  br label %join
join:
  %read = load i64, ptr %slot
  %read.next = add i64 %read, %incoming
  ret i64 %read.next
}
"""

DIAMOND_OUT = """declare void @observe(ptr)
define i64 @merge(i1 %condition, i64 %incoming) {
entry:
  %slot.tail = alloca i64
  call void @observe(ptr %slot.tail)
  br i1 %condition, label %left, label %right
left:
  br label %join
right:
  br label %join
join:
  %slot.phi = phi i64 [ 41, %left ], [ %incoming, %right ]
  %read.next = add i64 %slot.phi, %incoming
  ret i64 %read.next
}
"""


def test_complete_pass_preserves_prefix_and_escaped_slot():
    verify_ir_text(DIAMOND)
    assert owned.mem2reg_text(DIAMOND) == (DIAMOND_OUT, True)
    verify_ir_text(DIAMOND_OUT)
    decisions = []
    assert owned.mem2reg_with_decisions(DIAMOND, decisions) == (DIAMOND_OUT, True)
    assert len(decisions) == 2
    rows = {row["candidate"]: row for row in decisions}
    assert rows["slot"]["decision"] == "promoted"
    escaped = rows["slot.tail"]
    assert escaped["category"] == "legality"
    assert escaped["reason"] == "address_passed_to_call"
    assert escaped["callee"] == "observe"
    assert (escaped["block"], escaped["opcode"]) == ("entry", "call")
    assert "budget" not in escaped

    # The raw scanner rejects a mention in a comment too, but the report
    # cannot attribute the slot to a call that received a different value.
    commented = DIAMOND.replace("@observe(ptr %slot.tail)", "@observe(ptr null) ; %slot.tail")
    decisions = []
    owned.mem2reg_with_decisions(commented, decisions)
    row, = [row for row in decisions if row["candidate"] == "slot.tail"]
    assert row["reason"] == "unsupported_slot_use"
    assert "callee" not in row


@pytest.mark.parametrize(("extra_operand_name", "comment"), (
    ("%answer", "\n  ; retain literal %read"),
    ('%"answer %read"', ""),
))
def test_complete_pass_keeps_conservative_removed_reference_guard(extra_operand_name, comment):
    source = f"""define i64 @guard(i64 %value) {{
entry:
  %slot = alloca i64
  store i64 %value, ptr %slot
  %read = load i64, ptr %slot
  {extra_operand_name} = add i64 %read, 1{comment}
  ret i64 {extra_operand_name}
}}
"""
    verify_ir_text(source)
    assert owned.mem2reg_text(source) == (source, False)
    # The other function forces module serialization. A rejected rewrite must
    # leave both the original slot and all original operand spellings intact.
    assert owned.mem2reg_text(DIAMOND + source) == (DIAMOND_OUT + source, True)
    decisions = []
    assert owned.mem2reg_with_decisions(DIAMOND + source, decisions) == (DIAMOND_OUT + source, True)
    guard, = [row for row in decisions if row["function"] == "guard"]
    assert (guard["decision"], guard["reason"]) == ("rejected", "removed_reference_remains")
    eligible = source.replace(comment, "") if comment else source.replace(extra_operand_name, "%answer")
    out, changed = owned.mem2reg_text(eligible)
    assert changed and "alloca" not in out
    verify_ir_text(out)
