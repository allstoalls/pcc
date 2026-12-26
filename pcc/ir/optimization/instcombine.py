"""InstructionCombining (subset) — local peephole rewrites.

Upstream reference:

- ``/private/tmp/llvm-src/llvm-project-20.1.8.src/llvm/lib/Transforms/InstCombine/InstructionCombining.cpp``
- ``/private/tmp/llvm-src/llvm-project-20.1.8.src/llvm/lib/Transforms/InstCombine/InstCombineAddSub.cpp``
- ``/private/tmp/llvm-src/llvm-project-20.1.8.src/llvm/lib/Transforms/InstCombine/InstCombineMulDivRem.cpp``

The subset here focuses on purely local arithmetic/extension
canonicalizations that can be expressed textually:

- ``add x, x`` → ``shl x, 1``
- ``add x, (sub 0, x)`` / ``add (sub 0, x), x`` → ``0``
- ``add x, (sub C, x)`` / ``add (sub C, x), x`` → ``C``
- ``sub x, -c`` → ``add x, c``
- ``sub 0, (sub 0, x)`` → ``x``
- ``sub (shl x, 1), x`` → ``x``
- ``mul x, 2^k`` / ``mul 2^k, x`` → ``shl x, k``
- ``mul x, -1`` / ``mul -1, x`` → ``sub 0, x``
- ``add (shl x, 1), x`` → ``mul x, 3``
- ``add (shl x, N), 1`` / ``add 1, (shl x, N)`` → ``or disjoint (shl x, N), 1`` for ``N > 0``
- ``add (sub x, C1), C2`` / ``add C2, (sub x, C1)`` → ``add x, (C2-C1)``
- ``add (sub C1, x), C2`` / ``add C2, (sub C1, x)`` → ``sub (C1+C2), x``
- ``sub (add x, C1), C2`` → ``add x, (C1-C2)``
- ``zext i1 true/false`` → ``1/0``
- ``sext i1 true/false`` → ``-1/0``
- ``and (sext iN x to iM), 2^N-1`` → ``zext iN x to iM``
  (InstCombineAndOrXor.cpp)
- ``icmp eq/ne (sext iN x to iM), C`` → ``icmp eq/ne iN x, C`` for a signed
  N-bit ``C``, and ``(zext iN x)`` for ``0 <= C < 2^N`` (InstCombineCompares.cpp)
- ``trunc/zext/sext`` of an integer constant → the constant (ConstantFolding.cpp)
- ``trunc (sext/zext iN x to iW) to iM`` → ``x`` (M == N), ``trunc iN x to iM``
  (M < N) or the same extension of x to iM (N < M) (InstCombineCasts.cpp)
- ``trunc (and x, C) to iM`` → ``trunc x to iM`` when C keeps all M low bits
- ``br (xor X, true), T, F`` → ``br X, F, T`` and ``xor (icmp P a, b), true``
  → ``icmp !P a, b`` for a single-use negation or compare (visitBranchInst,
  InstCombineCompares)
- ``add/mul/and/or/xor C, x`` → ``op x, C``: constants are the right operand
  of a commutative operation (InstructionCombining.cpp,
  SimplifyAssociativeOrCommutative); later rewrites see the swapped line

As in upstream, this pass runs after a simplifier phase and then
cleans up dead now-unused local instructions. It is still a subset;
the real InstCombine is far larger and fixed-point driven.
"""

from __future__ import annotations

import re


from pcc.analysis.ownership.effects import function_effects

from .dce import dce_module_text
from .instsimplify import simplify_module_text
from .integer_fold_contract import (
    FOLD_CONSTANT,
    FOLD_POISON,
    fold_llvm_integer_binary,
    signed_value,
    unsigned_value,
    power_of_two,
)
from .simplifycfg import (
    _function_chunk_module,
    _module_context_for_function,
    _split_functions,
)
from .text_tokens import replace_local_names


_BINOP_RE = re.compile(
    r"""
    ^(?P<indent>\s*)
    %(?P<result>[\w.$-]+)\s*=\s*
    (?P<op>add|sub|mul|shl|xor|and|or)
    (?P<flags>(?:\s+(?:nsw|nuw|exact|disjoint))*)
    \s+(?P<ty>i\d+)\s+
    (?P<lhs>[^,]+?)\s*,\s*(?P<rhs>.+?)\s*$
    """,
    re.VERBOSE,
)
_ZEXT_CONST_RE = re.compile(
    r"^(?P<indent>\s*)%(?P<result>[\w.$-]+)\s*=\s*zext\s+i1\s+(?P<cond>true|false)\s+to\s+(?P<ty>i\d+)\s*$"
)
_SEXT_CONST_RE = re.compile(
    r"^(?P<indent>\s*)%(?P<result>[\w.$-]+)\s*=\s*sext\s+i1\s+(?P<cond>true|false)\s+to\s+(?P<ty>i\d+)\s*$"
)
_SSA_NAME_RE = re.compile(r"%([\w.$-]+)")
_INT_LITERAL_RE = re.compile(r"-?\d+")
_LOCAL_VALUE_RE = re.compile(r"%[\w.$-]+")
_COMMUTATIVE_OPS = ("add", "mul", "and", "or", "xor")
_CAST_CONST_RE = re.compile(
    r"^(?P<indent>\s*)%(?P<result>[\w.$-]+)\s*=\s*(?P<op>trunc|zext|sext)\s+"
    r"i(?P<source>\d+)\s+(?P<value>-?\d+)\s+to\s+i(?P<target>\d+)\s*$"
)
_EXTEND_RE = re.compile(
    r"^(?P<indent>\s*)%(?P<result>[\w.$-]+)\s*=\s*(?P<op>sext|zext)\s+"
    r"(?P<narrow>i\d+)\s+(?P<source>%[\w.$-]+)\s+to\s+(?P<wide>i\d+)\s*$"
)
_COND_BR_RE = re.compile(
    r"^(?P<indent>\s*)br\s+i1\s+%(?P<cond>[\w.$-]+)\s*,\s*label\s+%(?P<true>[\w.$-]+)\s*,"
    r"\s*label\s+%(?P<false>[\w.$-]+)\s*$"
)
_ICMP_RE = re.compile(
    r"^(?P<indent>\s*)%(?P<result>[\w.$-]+)\s*=\s*icmp\s+(?P<pred>\w+)\s+"
    r"(?P<ty>\S+)\s+(?P<lhs>[^,]+?)\s*,\s*(?P<rhs>.+?)\s*$"
)
_INVERSE_PREDICATES = {
    "eq": "ne", "ne": "eq", "slt": "sge", "sge": "slt", "sgt": "sle", "sle": "sgt",
    "ult": "uge", "uge": "ult", "ugt": "ule", "ule": "ugt",
}
_TRUE_SPELLINGS = ("true", "1", "-1")
_TRUNC_RE = re.compile(
    r"^(?P<indent>\s*)%(?P<result>[\w.$-]+)\s*=\s*trunc\s+(?P<wide>i\d+)\s+"
    r"(?P<source>%[\w.$-]+)\s+to\s+(?P<target>i\d+)\s*$"
)
_ICMP_EQ_RE = re.compile(
    r"^(?P<indent>\s*)%(?P<result>[\w.$-]+)\s*=\s*icmp\s+(?P<pred>eq|ne)\s+"
    r"(?P<ty>i\d+)\s+(?P<lhs>[^,]+?)\s*,\s*(?P<rhs>.+?)\s*$"
)


def _try_int(token: str) -> object:
    token = token.strip()
    try:
        return int(token)
    except ValueError:
        return None


def _int_width(ty: str) -> int | None:
    if not ty.startswith("i"):
        return None
    try:
        width = int(ty[1:])
    except ValueError:
        return None
    return width if width > 0 else None


def _fold_const_binop(op: str, ty: str, lhs: str, rhs: str, flags=""):
    lhs_i = _try_int(lhs)
    rhs_i = _try_int(rhs)
    width = _int_width(ty)
    if lhs_i is None or rhs_i is None or width is None:
        return None
    status, value = fold_llvm_integer_binary(op, width, lhs_i, rhs_i, flags)
    if status == FOLD_POISON:
        return "poison"
    if status == FOLD_CONSTANT:
        return signed_value(value, width)
    return None


def _is_pow2(n: object) -> int | None:
    if n <= 0 or (n & (n - 1)) != 0:
        return None
    shift = 0
    while n > 1:
        n >>= 1
        shift += 1
    return shift


def _is_neg_one(token: str, ty: str) -> bool:
    token = token.strip()
    if token == "-1":
        return True
    if token == "true" and ty == "i1":
        return True
    if not ty.startswith("i"):
        return False
    try:
        width = int(ty[1:])
    except ValueError:
        return False
    if width <= 0:
        return False
    try:
        value = _try_int(token)
    except ValueError:
        return False
    return value == -1 or value == unsigned_value(-1, width)


def _in_range(token: str, ty: str) -> str:
    """Spell an integer literal inside ``ty``; return other operands unchanged.

    Combining two constants can leave the type, as in ``255 - -1`` for i8.
    An i1 of -1 is ``true``, the only spelling a branch accepts.
    """
    value, width = _try_int(token), _int_width(ty)
    if value is None or width is None:
        return token
    if width == 1 and value == -1:
        return "true"
    if -power_of_two(width - 1) <= value < power_of_two(width):
        return token
    return str(signed_value(value, width))


def _format_line(
    *,
    indent: str,
    result: str,
    op: str,
    flags: str,
    ty: str,
    lhs: str,
    rhs: str,
) -> str:
    lhs, rhs = _in_range(lhs, ty), _in_range(rhs, ty)
    return f"{indent}%{result} = {op}{flags} {ty} {lhs}, {rhs}\n"


def _format_scaled_value(
    *,
    indent: str,
    result: str,
    flags: str,
    ty: str,
    base: str,
    scale: object,
) -> str:
    # Two in-range factors can combine to one outside the type: x + x * -1
    # spelled as 2**N - 1 has the factor 2**N, which is 0, not a shift by N.
    width = int(ty[1:])
    if scale >= power_of_two(width) or scale < -power_of_two(width - 1):
        scale = signed_value(scale, width)
    if scale == 0:
        return f"{indent}%{result} = add{flags} {ty} 0, 0\n"
    if scale == -1:
        return _format_line(
            indent=indent,
            result=result,
            op="sub",
            flags=flags,
            ty=ty,
            lhs="0",
            rhs=base,
        )
    if scale == 1:
        return f"{indent}%{result} = add{flags} {ty} 0, {base}\n"
    shift = _is_pow2(scale)
    if shift is not None and shift > 0:
        return _format_line(
            indent=indent,
            result=result,
            op="shl",
            flags=flags,
            ty=ty,
            lhs=base,
            rhs=str(shift),
        )
    return _format_line(
        indent=indent,
        result=result,
        op="mul",
        flags=flags,
        ty=ty,
        lhs=base,
        rhs=str(scale),
    )


def _scaled_operand(
    token: str,
    ty: str,
    binops: dict[str, dict[str, str]],
) -> tuple[str, object] | None:
    token = token.strip()
    if _try_int(token) is not None:
        return None
    if not token.startswith("%"):
        return (token, 1)

    info = binops.get(token[1:])
    if info is None or info["ty"] != ty:
        return (token, 1)

    if info["op"] == "mul":
        lhs_c = _try_int(info["lhs"])
        rhs_c = _try_int(info["rhs"])
        if lhs_c is not None and rhs_c is None:
            return (info["rhs"], lhs_c)
        if rhs_c is not None and lhs_c is None:
            return (info["lhs"], rhs_c)
        return None

    if info["op"] == "shl":
        sh_amt = _try_int(info["rhs"])
        if sh_amt is None or sh_amt < 0:
            return None
        inner = _scaled_operand(info["lhs"], ty, binops)
        if inner is None:
            return None
        return (inner[0], inner[1] * power_of_two(sh_amt))

    if info["op"] == "sub" and info["lhs"] == "0":
        inner = _scaled_operand(info["rhs"], ty, binops)
        if inner is None:
            return None
        return (inner[0], -inner[1])

    return (token, 1)


def _base_plus_const(
    token: str,
    ty: str,
    binops: dict[str, dict[str, str]],
) -> tuple[str, object] | None:
    token = token.strip()
    if _try_int(token) is not None or not token.startswith("%"):
        return None

    info = binops.get(token[1:])
    if info is None or info["ty"] != ty:
        return (token, 0)

    if info["op"] == "add":
        lhs_c = _try_int(info["lhs"])
        rhs_c = _try_int(info["rhs"])
        if lhs_c is not None and rhs_c is None:
            return (info["rhs"], lhs_c)
        if rhs_c is not None and lhs_c is None:
            return (info["lhs"], rhs_c)
    if info["op"] == "sub":
        rhs_c = _try_int(info["rhs"])
        if rhs_c is not None and _try_int(info["lhs"]) is None:
            return (info["lhs"], -rhs_c)

    return (token, 0)


def _bitnot_base(
    token: str,
    ty: str,
    binops: dict[str, dict[str, str]],
) -> str | None:
    token = token.strip()
    if not token.startswith("%"):
        return None
    info = binops.get(token[1:])
    if info is None or info["ty"] != ty or info["op"] != "xor":
        return None
    if _is_neg_one(info["lhs"], ty) and not _is_neg_one(info["rhs"], ty):
        return info["rhs"]
    if _is_neg_one(info["rhs"], ty) and not _is_neg_one(info["lhs"], ty):
        return info["lhs"]
    return None


def _unique_ssa_name(base: str, existing: set[str]) -> str:
    """Return a name absent from ``existing`` and reserve it there.

    One rewrite round can mint several names before its text is rebuilt, so
    the function's name set, not its original text, must record each one.
    """
    if not base:
        base = "tmp"
    if not base.isdigit() and base[0].isdigit():
        base = re.sub(r"^\d+", "", base) or "tmp"
    name = base
    counter = 0
    while name in existing:
        counter += 1
        name = f"{base}.{counter}"
    existing.add(name)
    return name




class _CombineState:
    """What one ``_rewrite_function`` pass shares with its per-opcode helpers.

    ``lines`` are the function's instructions (an emptied entry is a deleted
    instruction), ``replacements`` maps a deleted result to the value that
    stands in for it, ``ssa_names`` are the names already taken, ``binops``
    indexes the binary operators by result name, and ``changed`` records that
    some instruction was rewritten.
    """

    def __init__(
        self,
        lines: list[str],
        replacements: dict[str, str],
        ssa_names: set[str],
        binops: dict[str, dict[str, str]],
        extends: dict[str, dict[str, str]] | None = None,
    ) -> None:
        self.lines = lines
        self.replacements = replacements
        self.ssa_names = ssa_names
        self.binops = binops
        # ``sext``/``zext`` of an SSA value, by result name.
        self.extends = extends if extends is not None else {}
        # ``icmp`` by result name, and every local name's occurrence count.
        self.compares: dict[str, dict[str, str]] = {}
        self.occurrences: dict[str, int] | None = None
        self.changed = False

    def use_count(self, name: str) -> int:
        """Uses of ``%name`` in the function as it was read (its definition
        is not one)."""
        if self.occurrences is None:
            counts: dict[str, int] = {}
            for line in self.lines:
                for found in _SSA_NAME_RE.findall(line):
                    counts[found] = counts.get(found, 0) + 1
            self.occurrences = counts
        return self.occurrences.get(name, 0) - 1


def _combine_add_same_base(state: _CombineState, idx: int, info: dict[str, str]) -> bool:
    """``add`` whose operands are built from one base value.

    ``~x + (x + c)`` becomes ``c - 1``, ``1 + (x << k)`` becomes a disjoint
    ``or``, and ``(x + a) + (x + b)`` or ``(x * a) + (x * b)`` fold into one
    shifted or scaled value.
    """
    lines = state.lines
    replacements = state.replacements
    ssa_names = state.ssa_names
    binops = state.binops
    lhs = info["lhs"]
    rhs = info["rhs"]
    flags = info["flags"]
    ty = info["ty"]
    result = info["result"]
    lhs_not_base = _bitnot_base(lhs, ty, binops)
    rhs_not_base = _bitnot_base(rhs, ty, binops)
    lhs_affine = _base_plus_const(lhs, ty, binops)
    rhs_affine = _base_plus_const(rhs, ty, binops)
    if (
        lhs_not_base is not None
        and rhs_affine is not None
        and rhs_affine[0] == lhs_not_base
    ):
        replacements[result] = str(rhs_affine[1] - 1)
        lines[idx] = ""
        state.changed = True
        return True
    if (
        rhs_not_base is not None
        and lhs_affine is not None
        and lhs_affine[0] == rhs_not_base
    ):
        replacements[result] = str(lhs_affine[1] - 1)
        lines[idx] = ""
        state.changed = True
        return True
    shl_name = None
    if lhs == "1" and rhs.startswith("%"):
        shl_name = rhs[1:]
    elif rhs == "1" and lhs.startswith("%"):
        shl_name = lhs[1:]
    if shl_name is not None:
        shl = binops.get(shl_name)
        if (
            shl is not None
            and shl["op"] == "shl"
            and shl["ty"] == ty
        ):
            sh_amt = _try_int(shl["rhs"])
            if sh_amt is not None and sh_amt > 0:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="or",
                    flags=" disjoint",
                    ty=ty,
                    lhs=f"%{shl_name}",
                    rhs="1",
                )
                state.changed = True
                return True
    if (
        lhs_affine is not None
        and rhs_affine is not None
        and lhs_affine[0] == rhs_affine[0]
        and (lhs_affine[1] != 0 or rhs_affine[1] != 0)
    ):
        combined_const = lhs_affine[1] + rhs_affine[1]
        if combined_const == 0:
            lines[idx] = _format_line(
                indent=info["indent"],
                result=result,
                op="shl",
                flags=flags,
                ty=ty,
                lhs=lhs_affine[0],
                rhs="1",
            )
        else:
            # Other users may still need the operands' own definitions.
            tmp_name = _unique_ssa_name("reass.add", ssa_names)
            lines[idx] = _format_line(
                indent=info["indent"],
                result=tmp_name,
                op="shl",
                flags=flags,
                ty=ty,
                lhs=lhs_affine[0],
                rhs="1",
            ) + _format_line(
                indent=info["indent"],
                result=result,
                op="add",
                flags=flags,
                ty=ty,
                lhs=f"%{tmp_name}",
                rhs=str(combined_const),
            )
        state.changed = True
        return True
    lhs_scaled = _scaled_operand(lhs, ty, binops)
    rhs_scaled = _scaled_operand(rhs, ty, binops)
    if (
        lhs_scaled is not None
        and rhs_scaled is not None
        and lhs_scaled[0] == rhs_scaled[0]
        and (lhs_scaled[1] != 1 or rhs_scaled[1] != 1)
    ):
        combined_scale = lhs_scaled[1] + rhs_scaled[1]
        if combined_scale == 0:
            replacements[result] = "0"
            lines[idx] = ""
            state.changed = True
            return True
        if combined_scale == 1:
            replacements[result] = lhs_scaled[0]
            lines[idx] = ""
            state.changed = True
            return True
        lines[idx] = _format_scaled_value(
            indent=info["indent"],
            result=result,
            flags=flags,
            ty=ty,
            base=lhs_scaled[0],
            scale=combined_scale,
        )
        state.changed = True
        return True
    return False

def _combine_add_cancelling_pair(state: _CombineState, idx: int, info: dict[str, str]) -> bool:
    """``x + ~x`` becomes ``-1`` and ``x + (y - x)`` becomes ``y``."""
    lines = state.lines
    replacements = state.replacements
    binops = state.binops
    lhs = info["lhs"]
    rhs = info["rhs"]
    ty = info["ty"]
    result = info["result"]
    lhs_not = binops.get(lhs[1:])
    if (
        lhs_not is not None
        and lhs_not["op"] == "xor"
        and lhs_not["ty"] == ty
        and (
            _is_neg_one(lhs_not["lhs"], ty)
            or _is_neg_one(lhs_not["rhs"], ty)
        )
    ):
        non_all_ones = (
            lhs_not["lhs"]
            if not _is_neg_one(lhs_not["lhs"], ty)
            else lhs_not["rhs"]
        )
        if non_all_ones == rhs:
            replacements[result] = "-1"
            lines[idx] = ""
            state.changed = True
            return True
    rhs_not = binops.get(rhs[1:])
    if (
        rhs_not is not None
        and rhs_not["op"] == "xor"
        and rhs_not["ty"] == ty
        and (
            _is_neg_one(rhs_not["lhs"], ty)
            or _is_neg_one(rhs_not["rhs"], ty)
        )
    ):
        non_all_ones = (
            rhs_not["lhs"]
            if not _is_neg_one(rhs_not["lhs"], ty)
            else rhs_not["rhs"]
        )
        if non_all_ones == lhs:
            replacements[result] = "-1"
            lines[idx] = ""
            state.changed = True
            return True
    lhs_sub = binops.get(lhs[1:])
    rhs_sub = binops.get(rhs[1:])
    if (
        rhs_sub is not None
        and rhs_sub["op"] == "sub"
        and rhs_sub["ty"] == ty
        and rhs_sub["rhs"] == lhs
    ):
        replacements[result] = rhs_sub["lhs"]
        lines[idx] = ""
        state.changed = True
        return True
    if (
        lhs_sub is not None
        and lhs_sub["op"] == "sub"
        and lhs_sub["ty"] == ty
        and lhs_sub["rhs"] == rhs
    ):
        replacements[result] = lhs_sub["lhs"]
        lines[idx] = ""
        state.changed = True
        return True
    return False

def _combine_add_not_and_constant(state: _CombineState, idx: int, info: dict[str, str]) -> bool:
    """``~x + c`` becomes a ``sub`` from the adjusted constant."""
    lines = state.lines
    binops = state.binops
    lhs = info["lhs"]
    rhs = info["rhs"]
    flags = info["flags"]
    ty = info["ty"]
    result = info["result"]
    const_val = None
    neg_name = None
    if lhs.startswith("%") and _try_int(rhs) is not None:
        neg_name = lhs[1:]
        const_val = rhs
    elif rhs.startswith("%") and _try_int(lhs) is not None:
        neg_name = rhs[1:]
        const_val = lhs
    if neg_name is not None and const_val is not None:
        neg = binops.get(neg_name)
        if (
            neg is not None
            and neg["op"] == "xor"
            and neg["ty"] == ty
            and (
                _is_neg_one(neg["rhs"], ty)
                or _is_neg_one(neg["lhs"], ty)
            )
        ):
            non_all_ones = (
                neg["lhs"]
                if not _is_neg_one(neg["lhs"], ty)
                else neg["rhs"]
            )
            const_int = _try_int(const_val)
            if const_int is None or const_int == 0:
                return True
            lines[idx] = _format_line(
                indent=info["indent"],
                result=result,
                op="sub",
                flags=flags,
                ty=ty,
                lhs=str(const_int - 1),
                rhs=non_all_ones,
            )
            state.changed = True
            return True
    return False

def _combine_sub(state: _CombineState, idx: int, info: dict[str, str]) -> bool:
    """``sub`` peepholes.

    ``x - x``, ``x - 0``, differences of values built from one base,
    negations (``0 - x``, ``-1 - x``) and reassociation with constants.
    """
    lines = state.lines
    replacements = state.replacements
    ssa_names = state.ssa_names
    binops = state.binops
    lhs = info["lhs"]
    rhs = info["rhs"]
    flags = info["flags"]
    ty = info["ty"]
    result = info["result"]
    if lhs == rhs:
        replacements[result] = "0"
        lines[idx] = ""
        state.changed = True
        return True
    if rhs == "0":
        replacements[result] = lhs
        lines[idx] = ""
        state.changed = True
        return True
    lhs_affine = _base_plus_const(lhs, ty, binops)
    rhs_affine = _base_plus_const(rhs, ty, binops)
    lhs_not_base = _bitnot_base(lhs, ty, binops)
    rhs_not_base = _bitnot_base(rhs, ty, binops)
    if (
        lhs_affine is not None
        and rhs_affine is not None
        and lhs_affine[0] == rhs_affine[0]
    ):
        replacements[result] = str(lhs_affine[1] - rhs_affine[1])
        lines[idx] = ""
        state.changed = True
        return True
    if (
        lhs_not_base is not None
        and rhs_affine is not None
        and rhs_affine[0] == lhs_not_base
        and rhs_affine[1] != 0
    ):
        tmp_name = _unique_ssa_name("0", ssa_names)
        sub_flags = " nuw nsw" if rhs_affine[1] == 1 else flags
        lines[idx] = (
            _format_line(
                indent=info["indent"],
                result=tmp_name,
                op="shl",
                flags=flags,
                ty=ty,
                lhs=lhs_not_base,
                rhs="1",
            )
            + _format_line(
                indent=info["indent"],
                result=result,
                op="sub",
                flags=sub_flags,
                ty=ty,
                lhs=str(-(rhs_affine[1] + 1)),
                rhs=f"%{tmp_name}",
            )
        )
        state.changed = True
        return True
    if (
        rhs_not_base is not None
        and lhs_affine is not None
        and lhs_affine[0] == rhs_not_base
        and lhs_affine[1] != 0
    ):
        tmp_name = _unique_ssa_name("reass.add", ssa_names)
        lines[idx] = (
            _format_line(
                indent=info["indent"],
                result=tmp_name,
                op="shl",
                flags=flags,
                ty=ty,
                lhs=rhs_not_base,
                rhs="1",
            )
            + _format_line(
                indent=info["indent"],
                result=result,
                op="add",
                flags=flags,
                ty=ty,
                lhs=f"%{tmp_name}",
                rhs=str(lhs_affine[1] + 1),
            )
        )
        state.changed = True
        return True
    if lhs.startswith("%") and rhs.startswith("%"):
        lhs_sub = binops.get(lhs[1:])
        if (
            lhs_sub is not None
            and lhs_sub["op"] == "sub"
            and lhs_sub["ty"] == ty
        ):
            lhs_sub_const = _try_int(lhs_sub["lhs"])
            if lhs_sub_const is not None and lhs_sub["rhs"] == rhs:
                tmp_name = _unique_ssa_name("0", ssa_names)
                lines[idx] = (
                    _format_line(
                        indent=info["indent"],
                        result=tmp_name,
                        op="shl",
                        flags=flags,
                        ty=ty,
                        lhs=rhs,
                        rhs="1",
                    )
                    + _format_line(
                        indent=info["indent"],
                        result=result,
                        op="sub",
                        flags=flags,
                        ty=ty,
                        lhs=str(lhs_sub_const),
                        rhs=f"%{tmp_name}",
                    )
                )
                state.changed = True
                return True
        rhs_sub = binops.get(rhs[1:])
        if (
            rhs_sub is not None
            and rhs_sub["op"] == "sub"
            and rhs_sub["ty"] == ty
        ):
            rhs_sub_const = _try_int(rhs_sub["lhs"])
            if rhs_sub_const is not None and rhs_sub["rhs"] == lhs:
                tmp_name = _unique_ssa_name("reass.add", ssa_names)
                if rhs_sub_const == -1:
                    lines[idx] = (
                        _format_line(
                            indent=info["indent"],
                            result=tmp_name,
                            op="shl",
                            flags=flags,
                            ty=ty,
                            lhs=lhs,
                            rhs="1",
                        )
                        + _format_line(
                            indent=info["indent"],
                            result=result,
                            op="or",
                            flags=" disjoint",
                            ty=ty,
                            lhs=f"%{tmp_name}",
                            rhs="1",
                        )
                    )
                else:
                    lines[idx] = (
                        _format_line(
                            indent=info["indent"],
                            result=tmp_name,
                            op="shl",
                            flags=flags,
                            ty=ty,
                            lhs=lhs,
                            rhs="1",
                        )
                        + _format_line(
                            indent=info["indent"],
                            result=result,
                            op="add",
                            flags=flags,
                            ty=ty,
                            lhs=f"%{tmp_name}",
                            rhs=str(-rhs_sub_const),
                        )
                    )
                state.changed = True
                return True
    if _is_neg_one(lhs, ty) and rhs.startswith("%"):
        rhs_not = binops.get(rhs[1:])
        if (
            rhs_not is not None
            and rhs_not["op"] == "xor"
            and rhs_not["ty"] == ty
            and (
                _is_neg_one(rhs_not["lhs"], ty)
                or _is_neg_one(rhs_not["rhs"], ty)
            )
        ):
            replacements[result] = (
                rhs_not["lhs"]
                if not _is_neg_one(rhs_not["lhs"], ty)
                else rhs_not["rhs"]
            )
            lines[idx] = ""
            state.changed = True
            return True
    const_val = None
    neg_name = None
    if lhs.startswith("%") and _try_int(rhs) is not None:
        neg_name = lhs[1:]
        const_val = rhs
    elif rhs.startswith("%") and _try_int(lhs) is not None:
        neg_name = rhs[1:]
        const_val = lhs
    if neg_name is not None and const_val is not None:
        neg = binops.get(neg_name)
        if (
            neg is not None
            and neg["op"] == "xor"
            and neg["ty"] == ty
            and (
                _is_neg_one(neg["rhs"], ty)
                or _is_neg_one(neg["lhs"], ty)
            )
        ):
            non_all_ones = (
                neg["lhs"]
                if not _is_neg_one(neg["lhs"], ty)
                else neg["rhs"]
            )
            const_int = _try_int(const_val)
            if const_int is not None:
                if lhs.startswith("%"):
                    if const_int == 0:
                        replacements[result] = lhs
                        lines[idx] = ""
                    else:
                        lines[idx] = _format_line(
                            indent=info["indent"],
                            result=result,
                            op="sub",
                            flags=flags,
                            ty=ty,
                            lhs=str(-(const_int + 1)),
                            rhs=non_all_ones,
                        )
                else:
                    if const_int == 0:
                        new_name = _unique_ssa_name(f"{neg_name}.neg", ssa_names)
                        replacements[result] = f"%{new_name}"
                        lines[idx] = _format_line(
                            indent=info["indent"],
                            result=new_name,
                            op="add",
                            flags=flags,
                            ty=ty,
                            lhs=non_all_ones,
                            rhs="1",
                        )
                    else:
                        lines[idx] = _format_line(
                            indent=info["indent"],
                            result=result,
                            op="add",
                            flags=flags,
                            ty=ty,
                            lhs=non_all_ones,
                            rhs=str(const_int + 1),
                        )
                state.changed = True
                return True
    if lhs.startswith("%") and rhs.startswith("%"):
        rhs_not = binops.get(rhs[1:])
        if (
            rhs_not is not None
            and rhs_not["op"] == "xor"
            and rhs_not["ty"] == ty
            and (
                _is_neg_one(rhs_not["lhs"], ty)
                or _is_neg_one(rhs_not["rhs"], ty)
            )
        ):
            non_all_ones = (
                rhs_not["lhs"]
                if not _is_neg_one(rhs_not["lhs"], ty)
                else rhs_not["rhs"]
            )
            if non_all_ones == lhs:
                tmp_name = _unique_ssa_name("reass.add", ssa_names)
                lines[idx] = (
                    _format_line(
                        indent=info["indent"],
                        result=tmp_name,
                        op="shl",
                        flags=flags,
                        ty=ty,
                        lhs=lhs,
                        rhs="1",
                    )
                    + _format_line(
                        indent=info["indent"],
                        result=result,
                        op="or",
                        flags=" disjoint",
                        ty=ty,
                        lhs=f"%{tmp_name}",
                        rhs="1",
                    )
                )
                state.changed = True
                return True
    lhs_scaled = _scaled_operand(lhs, ty, binops)
    rhs_scaled = _scaled_operand(rhs, ty, binops)
    if (
        lhs_scaled is not None
        and rhs_scaled is not None
        and lhs_scaled[0] == rhs_scaled[0]
        and (lhs_scaled[1] != 1 or rhs_scaled[1] != 1)
    ):
        combined_scale = lhs_scaled[1] - rhs_scaled[1]
        if combined_scale == 0:
            replacements[result] = "0"
            lines[idx] = ""
            state.changed = True
            return True
        if combined_scale == 1:
            replacements[result] = lhs_scaled[0]
            lines[idx] = ""
            state.changed = True
            return True
        lines[idx] = _format_scaled_value(
            indent=info["indent"],
            result=result,
            flags=flags,
            ty=ty,
            base=lhs_scaled[0],
            scale=combined_scale,
        )
        state.changed = True
        return True
    if lhs == "0" and rhs.startswith("%"):
        inner = binops.get(rhs[1:])
        if inner is not None and inner["ty"] == ty:
            if inner["op"] == "mul":
                lhs_c = _try_int(inner["lhs"])
                rhs_c = _try_int(inner["rhs"])
                factor = rhs_c if lhs_c is None else lhs_c
                base = inner["lhs"] if lhs_c is None else inner["rhs"]
                if factor is not None and _try_int(base) is None:
                    new_result = _unique_ssa_name(f"{rhs[1:]}.neg", ssa_names)
                    replacements[result] = f"%{new_result}"
                    lines[idx] = _format_scaled_value(
                        indent=info["indent"],
                        result=new_result,
                        flags=flags,
                        ty=ty,
                        base=base,
                        scale=-factor,
                    )
                    state.changed = True
                    return True
            if inner["op"] == "shl":
                sh_amt = _try_int(inner["rhs"])
                if sh_amt is not None and sh_amt > 0 and _try_int(inner["lhs"]) is None:
                    new_result = _unique_ssa_name(f"{rhs[1:]}.neg", ssa_names)
                    replacements[result] = f"%{new_result}"
                    lines[idx] = _format_scaled_value(
                        indent=info["indent"],
                        result=new_result,
                        flags=flags,
                        ty=ty,
                        base=inner["lhs"],
                        scale=-power_of_two(sh_amt),
                    )
                    state.changed = True
                    return True
        inner_sub = binops.get(rhs[1:])
        if (
            inner_sub is not None
            and inner_sub["op"] == "sub"
            and inner_sub["ty"] == ty
            and inner_sub["lhs"] != "0"
        ):
            inner_lhs_int = _try_int(inner_sub["lhs"])
            new_result = _unique_ssa_name(f"{rhs[1:]}.neg", ssa_names)
            replacements[result] = f"%{new_result}"
            if inner_lhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=new_result,
                    op="add",
                    flags=flags,
                    ty=ty,
                    lhs=inner_sub["rhs"],
                    rhs=str(-inner_lhs_int),
                )
            else:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=new_result,
                    op="sub",
                    flags=flags,
                    ty=ty,
                    lhs=inner_sub["rhs"],
                    rhs=inner_sub["lhs"],
                )
            state.changed = True
            return True
    lhs_int = _try_int(lhs)
    if lhs.startswith("%"):
        add = binops.get(lhs[1:])
        rhs_int = _try_int(rhs)
        if (
            add is not None
            and add["op"] == "add"
            and add["ty"] == ty
            and rhs_int is not None
        ):
            add_rhs_int = _try_int(add["rhs"])
            add_lhs_int = _try_int(add["lhs"])
            if add_rhs_int == rhs_int:
                replacements[result] = add["lhs"]
                lines[idx] = ""
                state.changed = True
                return True
            if add_lhs_int == rhs_int:
                replacements[result] = add["rhs"]
                lines[idx] = ""
                state.changed = True
                return True
            if add_rhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="add",
                    flags=flags,
                    ty=ty,
                    lhs=add["lhs"],
                    rhs=str(add_rhs_int - rhs_int),
                )
                state.changed = True
                return True
            if add_lhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="add",
                    flags=flags,
                    ty=ty,
                    lhs=add["rhs"],
                    rhs=str(add_lhs_int - rhs_int),
                )
                state.changed = True
                return True
        if add is not None and add["op"] == "add" and add["ty"] == ty:
            if add["rhs"] == rhs:
                replacements[result] = add["lhs"]
                lines[idx] = ""
                state.changed = True
                return True
            if add["lhs"] == rhs:
                replacements[result] = add["rhs"]
                lines[idx] = ""
                state.changed = True
                return True
    if lhs.startswith("%") and rhs.startswith("%"):
        rhs_add = binops.get(rhs[1:])
        if rhs_add is not None and rhs_add["op"] == "add" and rhs_add["ty"] == ty:
            if rhs_add["lhs"] == lhs:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="sub",
                    flags=flags,
                    ty=ty,
                    lhs="0",
                    rhs=rhs_add["rhs"],
                )
                state.changed = True
                return True
            if rhs_add["rhs"] == lhs:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="sub",
                    flags=flags,
                    ty=ty,
                    lhs="0",
                    rhs=rhs_add["lhs"],
                )
                state.changed = True
                return True
    if lhs_int is not None and rhs.startswith("%"):
        folded = binops.get(rhs[1:])
        if folded is not None and folded["ty"] == ty:
            if folded["op"] == "add":
                folded_rhs_int = _try_int(folded["rhs"])
                folded_lhs_int = _try_int(folded["lhs"])
                if folded_rhs_int is not None:
                    lines[idx] = _format_line(
                        indent=info["indent"],
                        result=result,
                        op="sub",
                        flags=flags,
                        ty=ty,
                        lhs=str(lhs_int - folded_rhs_int),
                        rhs=folded["lhs"],
                    )
                    state.changed = True
                    return True
                if folded_lhs_int is not None:
                    lines[idx] = _format_line(
                        indent=info["indent"],
                        result=result,
                        op="sub",
                        flags=flags,
                        ty=ty,
                        lhs=str(lhs_int - folded_lhs_int),
                        rhs=folded["rhs"],
                    )
                    state.changed = True
                    return True
            if folded["op"] == "sub":
                folded_lhs_int = _try_int(folded["lhs"])
                folded_rhs_int = _try_int(folded["rhs"])
                if folded_lhs_int is not None:
                    lines[idx] = _format_line(
                        indent=info["indent"],
                        result=result,
                        op="add",
                        flags=flags,
                        ty=ty,
                        lhs=folded["rhs"],
                        rhs=str(lhs_int - folded_lhs_int),
                    )
                    state.changed = True
                    return True
                if folded_rhs_int is not None:
                    lines[idx] = _format_line(
                        indent=info["indent"],
                        result=result,
                        op="sub",
                        flags=flags,
                        ty=ty,
                        lhs=str(lhs_int + folded_rhs_int),
                        rhs=folded["lhs"],
                    )
                    state.changed = True
                    return True
    rhs_int = _try_int(rhs)
    if lhs.startswith("%") and rhs_int is not None:
        folded = binops.get(lhs[1:])
        if (
            folded is not None
            and folded["op"] == "sub"
            and folded["ty"] == ty
        ):
            folded_rhs_int = _try_int(folded["rhs"])
            if folded_rhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="add",
                    flags=flags,
                    ty=ty,
                    lhs=folded["lhs"],
                    rhs=str(-(folded_rhs_int + rhs_int)),
                )
                state.changed = True
                return True
    if rhs_int is not None and rhs_int < 0:
        lines[idx] = _format_line(
            indent=info["indent"],
            result=result,
            op="add",
            flags=flags,
            ty=ty,
            lhs=lhs,
            rhs=str(-rhs_int),
        )
        state.changed = True
        return True
    if lhs == "0" and rhs.startswith("%"):
        neg = binops.get(rhs[1:])
        if (
            neg is not None
            and neg["op"] == "sub"
            and neg["ty"] == ty
            and neg["lhs"] == "0"
        ):
            replacements[result] = neg["rhs"]
            lines[idx] = ""
            state.changed = True
            return True
        if (
            neg is not None
            and neg["op"] == "xor"
            and neg["ty"] == ty
            and (
                _is_neg_one(neg["rhs"], ty)
                or _is_neg_one(neg["lhs"], ty)
            )
        ):
            non_all_ones = (
                neg["lhs"]
                if not _is_neg_one(neg["lhs"], ty)
                else neg["rhs"]
            )
            new_name = _unique_ssa_name(f"{rhs[1:]}.neg", ssa_names)
            replacements[result] = f"%{new_name}"
            lines[idx] = _format_line(
                indent=info["indent"],
                result=new_name,
                op="add",
                flags=flags,
                ty=ty,
                lhs=non_all_ones,
                rhs="1",
            )
            state.changed = True
            return True
    if lhs.startswith("%") and rhs.startswith("%"):
        neg = binops.get(rhs[1:])
        if (
            neg is not None
            and neg["op"] == "sub"
            and neg["ty"] == ty
            and neg["lhs"] == "0"
        ):
            lines[idx] = _format_line(
                indent=info["indent"],
                result=result,
                op="add",
                flags=flags,
                ty=ty,
                lhs=lhs,
                rhs=neg["rhs"],
            )
            state.changed = True
            return True

        shl = binops.get(lhs[1:])
        if (
            shl is not None
            and shl["op"] == "shl"
            and shl["ty"] == ty
            and shl["rhs"] == "1"
            and shl["lhs"] == rhs
        ):
            replacements[result] = rhs
            lines[idx] = ""
            state.changed = True
            return True

    if lhs.startswith("%") and rhs.startswith("%"):
        scaled = binops.get(lhs[1:])
        if scaled is not None and scaled["ty"] == ty and scaled["lhs"] == rhs:
            if scaled["op"] == "shl":
                sh_amt = _try_int(scaled["rhs"])
                if sh_amt is not None and sh_amt > 0:
                    lines[idx] = _format_scaled_value(
                        indent=info["indent"],
                        result=result,
                        flags=flags,
                        ty=ty,
                        base=rhs,
                        scale=power_of_two(sh_amt) - 1,
                    )
                    state.changed = True
                    return True
            if scaled["op"] == "mul":
                mul_c = _try_int(scaled["rhs"])
                if mul_c is not None and mul_c > 1:
                    lines[idx] = _format_scaled_value(
                        indent=info["indent"],
                        result=result,
                        flags=flags,
                        ty=ty,
                        base=rhs,
                        scale=mul_c - 1,
                    )
                    state.changed = True
                    return True

        scaled_rhs = binops.get(rhs[1:])
        if scaled_rhs is not None and scaled_rhs["ty"] == ty and scaled_rhs["lhs"] == lhs:
            if scaled_rhs["op"] == "shl":
                sh_amt = _try_int(scaled_rhs["rhs"])
                if sh_amt is not None and sh_amt > 0:
                    lines[idx] = _format_scaled_value(
                        indent=info["indent"],
                        result=result,
                        flags=flags,
                        ty=ty,
                        base=lhs,
                        scale=1 - power_of_two(sh_amt),
                    )
                    state.changed = True
                    return True
            if scaled_rhs["op"] == "mul":
                mul_c = _try_int(scaled_rhs["rhs"])
                if mul_c is not None:
                    lines[idx] = _format_scaled_value(
                        indent=info["indent"],
                        result=result,
                        flags=flags,
                        ty=ty,
                        base=lhs,
                        scale=1 - mul_c,
                    )
                    state.changed = True
                    return True
    return False

def _combine_mul(state: _CombineState, idx: int, info: dict[str, str]) -> bool:
    """``mul`` by ``1``, ``0`` and ``-1``, and by a power of two (a ``shl``)."""
    lines = state.lines
    replacements = state.replacements
    lhs = info["lhs"]
    rhs = info["rhs"]
    flags = info["flags"]
    ty = info["ty"]
    result = info["result"]
    lhs_int = _try_int(lhs)
    rhs_int = _try_int(rhs)
    if lhs_int == 1 and rhs_int is None:
        replacements[result] = rhs
        lines[idx] = ""
        state.changed = True
        return True
    if rhs_int == 1 and lhs_int is None:
        replacements[result] = lhs
        lines[idx] = ""
        state.changed = True
        return True
    if lhs_int == 0 or rhs_int == 0:
        replacements[result] = "0"
        lines[idx] = ""
        state.changed = True
        return True
    if lhs_int == -1 and rhs_int is None:
        lines[idx] = _format_line(
            indent=info["indent"],
            result=result,
            op="sub",
            flags=flags,
            ty=ty,
            lhs="0",
            rhs=rhs,
        )
        state.changed = True
        return True
    if rhs_int == -1 and lhs_int is None:
        lines[idx] = _format_line(
            indent=info["indent"],
            result=result,
            op="sub",
            flags=flags,
            ty=ty,
            lhs="0",
            rhs=lhs,
        )
        state.changed = True
        return True

    const_val = rhs_int if rhs_int is not None else lhs_int
    other = lhs if rhs_int is not None else rhs
    if const_val is not None:
        shift = _is_pow2(const_val)
        if shift is not None and shift > 0 and _try_int(other) is None:
            lines[idx] = _format_line(
                indent=info["indent"],
                result=result,
                op="shl",
                flags=flags,
                ty=ty,
                lhs=other,
                rhs=str(shift),
            )
            state.changed = True
            return True
    return False

def _combine_add_constants_and_reassociation(state: _CombineState, idx: int, info: dict[str, str], line: str) -> bool:
    """``add`` with a zero or constant operand, and the forms next to it.

    Reassociation through a neighbouring ``add``/``sub``, negated operands,
    and ``x + (x << k)`` / ``x + x * c`` scaled values. ``line`` is the
    instruction as it was before this pass touched it.
    """
    lines = state.lines
    replacements = state.replacements
    ssa_names = state.ssa_names
    binops = state.binops
    lhs = info["lhs"]
    rhs = info["rhs"]
    flags = info["flags"]
    ty = info["ty"]
    result = info["result"]
    const_lhs = _try_int(lhs)
    const_rhs = _try_int(rhs)
    if const_lhs == 0:
        replacements[result] = rhs
        lines[idx] = ""
        state.changed = True
        return True
    if const_rhs == 0:
        replacements[result] = lhs
        lines[idx] = ""
        state.changed = True
        return True
    if const_lhs is not None and rhs.startswith("%"):
        add_rhs = binops.get(rhs[1:])
        if (
            add_rhs is not None
            and add_rhs["op"] == "add"
            and add_rhs["ty"] == ty
        ):
            add_rhs_rhs_int = _try_int(add_rhs["rhs"])
            add_rhs_lhs_int = _try_int(add_rhs["lhs"])
            if add_rhs_rhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="add",
                    flags=flags,
                    ty=ty,
                    lhs=add_rhs["lhs"],
                    rhs=str(add_rhs_rhs_int + const_lhs),
                )
                state.changed = True
                return True
            if add_rhs_lhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="add",
                    flags=flags,
                    ty=ty,
                    lhs=add_rhs["rhs"],
                    rhs=str(add_rhs_lhs_int + const_lhs),
                )
                state.changed = True
                return True
        sub_rhs = binops.get(rhs[1:])
        if (
            sub_rhs is not None
            and sub_rhs["op"] == "sub"
            and sub_rhs["ty"] == ty
        ):
            sub_rhs_rhs_int = _try_int(sub_rhs["rhs"])
            sub_rhs_lhs_int = _try_int(sub_rhs["lhs"])
            if sub_rhs_rhs_int == const_lhs:
                replacements[result] = sub_rhs["lhs"]
                lines[idx] = ""
                state.changed = True
                return True
            if sub_rhs_rhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="add",
                    flags=flags,
                    ty=ty,
                    lhs=sub_rhs["lhs"],
                    rhs=str(const_lhs - sub_rhs_rhs_int),
                )
                state.changed = True
                return True
            if sub_rhs_lhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="sub",
                    flags=flags,
                    ty=ty,
                    lhs=str(const_lhs + sub_rhs_lhs_int),
                    rhs=sub_rhs["rhs"],
                )
                state.changed = True
                return True
    if const_rhs is not None and lhs.startswith("%"):
        add_lhs = binops.get(lhs[1:])
        if (
            add_lhs is not None
            and add_lhs["op"] == "add"
            and add_lhs["ty"] == ty
        ):
            add_lhs_rhs_int = _try_int(add_lhs["rhs"])
            add_lhs_lhs_int = _try_int(add_lhs["lhs"])
            if add_lhs_rhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="add",
                    flags=flags,
                    ty=ty,
                    lhs=add_lhs["lhs"],
                    rhs=str(add_lhs_rhs_int + const_rhs),
                )
                state.changed = True
                return True
            if add_lhs_lhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="add",
                    flags=flags,
                    ty=ty,
                    lhs=add_lhs["rhs"],
                    rhs=str(add_lhs_lhs_int + const_rhs),
                )
                state.changed = True
                return True
        sub_lhs = binops.get(lhs[1:])
        if (
            sub_lhs is not None
            and sub_lhs["op"] == "sub"
            and sub_lhs["ty"] == ty
        ):
            sub_rhs_int = _try_int(sub_lhs["rhs"])
            sub_lhs_int = _try_int(sub_lhs["lhs"])
            if sub_rhs_int == const_rhs:
                replacements[result] = sub_lhs["lhs"]
                lines[idx] = ""
                state.changed = True
                return True
            if sub_rhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="add",
                    flags=flags,
                    ty=ty,
                    lhs=sub_lhs["lhs"],
                    rhs=str(const_rhs - sub_rhs_int),
                )
                state.changed = True
                return True
            if sub_lhs_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="sub",
                    flags=flags,
                    ty=ty,
                    lhs=str(sub_lhs_int + const_rhs),
                    rhs=sub_lhs["rhs"],
                )
                state.changed = True
                return True
    if lhs.startswith("%") and rhs.startswith("%"):
        lhs_sub = binops.get(lhs[1:])
        rhs_sub = binops.get(rhs[1:])
        if (
            lhs_sub is not None
            and lhs_sub["op"] == "sub"
            and lhs_sub["ty"] == ty
            and lhs_sub["lhs"] == "0"
        ):
            lines[idx] = _format_line(
                indent=info["indent"],
                result=result,
                op="sub",
                flags=flags,
                ty=ty,
                lhs=rhs,
                rhs=lhs_sub["rhs"],
            )
            state.changed = True
            return True
        lhs_sub_const = _try_int(lhs_sub["lhs"]) if lhs_sub is not None else None
        if (
            lhs_sub is not None
            and lhs_sub["op"] == "sub"
            and lhs_sub["ty"] == ty
            and lhs_sub_const is not None
            and lhs_sub["rhs"] == rhs
        ):
            tmp_name = _unique_ssa_name("reass.sub", ssa_names)
            lines[idx] = (
                _format_line(
                    indent=info["indent"],
                    result=tmp_name,
                    op="shl",
                    flags=flags,
                    ty=ty,
                    lhs=rhs,
                    rhs="1",
                )
                + _format_line(
                    indent=info["indent"],
                    result=result,
                    op="sub",
                    flags=flags,
                    ty=ty,
                    lhs=str(lhs_sub_const),
                    rhs=f"%{tmp_name}",
                )
            )
            state.changed = True
            return True
        if (
            rhs_sub is not None
            and rhs_sub["op"] == "sub"
            and rhs_sub["ty"] == ty
            and rhs_sub["lhs"] == "0"
        ):
            lines[idx] = _format_line(
                indent=info["indent"],
                result=result,
                op="sub",
                flags=flags,
                ty=ty,
                lhs=lhs,
                rhs=rhs_sub["rhs"],
            )
            state.changed = True
            return True
        rhs_sub_const = _try_int(rhs_sub["lhs"]) if rhs_sub is not None else None
        if (
            rhs_sub is not None
            and rhs_sub["op"] == "sub"
            and rhs_sub["ty"] == ty
            and rhs_sub_const is not None
            and rhs_sub["rhs"] == lhs
        ):
            tmp_name = _unique_ssa_name("reass.add", ssa_names)
            lines[idx] = (
                _format_line(
                    indent=info["indent"],
                    result=tmp_name,
                    op="shl",
                    flags=flags,
                    ty=ty,
                    lhs=lhs,
                    rhs="1",
                )
                + _format_line(
                    indent=info["indent"],
                    result=result,
                    op="add",
                    flags=flags,
                    ty=ty,
                    lhs=f"%{tmp_name}",
                    rhs=str(-rhs_sub_const),
                )
            )
            state.changed = True
            return True
    const_val = None
    neg_name = None
    if lhs.startswith("%") and _try_int(rhs) is not None:
        neg_name = lhs[1:]
        const_val = rhs
    elif rhs.startswith("%") and _try_int(lhs) is not None:
        neg_name = rhs[1:]
        const_val = lhs
    if neg_name is not None and const_val is not None:
        neg = binops.get(neg_name)
        if (
            neg is not None
            and neg["op"] == "sub"
            and neg["ty"] == ty
            and neg["lhs"] == "0"
        ):
            lines[idx] = _format_line(
                indent=info["indent"],
                result=result,
                op="sub",
                flags=flags,
                ty=ty,
                lhs=const_val,
                rhs=neg["rhs"],
            )
            state.changed = True
            return True
        if (
            neg is not None
            and neg["op"] == "xor"
            and neg["ty"] == ty
            and _try_int(const_val) == 1
            and (
                _is_neg_one(neg["rhs"], ty)
                or _is_neg_one(neg["lhs"], ty)
            )
        ):
            non_all_ones = (
                neg["lhs"]
                if not _is_neg_one(neg["lhs"], ty)
                else neg["rhs"]
            )
            const_int = _try_int(const_val)
            if const_int is not None:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="sub",
                    flags=flags,
                    ty=ty,
                    lhs="0",
                    rhs=non_all_ones,
                )
                state.changed = True
                return True
    for shl_name, shl in binops.items():
        if shl["op"] != "shl" or shl["ty"] != ty:
            continue
        sh_amt = _try_int(shl["rhs"])
        if sh_amt is None or sh_amt <= 0:
            continue
        shl_val = f"%{shl_name}"
        base = shl["lhs"]
        if (lhs == shl_val and rhs == base) or (rhs == shl_val and lhs == base):
            lines[idx] = _format_scaled_value(
                indent=info["indent"],
                result=result,
                flags=flags,
                ty=ty,
                base=base,
                scale=power_of_two(sh_amt) + 1,
            )
            state.changed = True
            break
        if base.startswith("%"):
            neg_base = binops.get(base[1:])
            if (
                neg_base is not None
                and neg_base["op"] == "sub"
                and neg_base["ty"] == ty
                and neg_base["lhs"] == "0"
            ):
                actual_base = neg_base["rhs"]
                if (lhs == shl_val and rhs == actual_base) or (
                    rhs == shl_val and lhs == actual_base
                ):
                    lines[idx] = _format_scaled_value(
                        indent=info["indent"],
                        result=result,
                        flags=flags,
                        ty=ty,
                        base=actual_base,
                        scale=1 - power_of_two(sh_amt),
                    )
                    state.changed = True
                    break
    if state.changed and lines[idx] != line:
        return True

    for mul_name, mul in binops.items():
        if mul["op"] != "mul" or mul["ty"] != ty:
            continue
        mul_val = f"%{mul_name}"
        mul_c = _try_int(mul["rhs"])
        base = mul["lhs"]
        if mul_c is None or _try_int(base) is not None:
            mul_c = _try_int(mul["lhs"])
            base = mul["rhs"]
        if mul_c is None or _try_int(base) is not None:
            continue
        if (lhs == mul_val and rhs == base) or (rhs == mul_val and lhs == base):
            lines[idx] = _format_scaled_value(
                indent=info["indent"],
                result=result,
                flags=flags,
                ty=ty,
                base=base,
                scale=mul_c + 1,
            )
            state.changed = True
            break
        if base.startswith("%"):
            neg_base = binops.get(base[1:])
            if (
                neg_base is not None
                and neg_base["op"] == "sub"
                and neg_base["ty"] == ty
                and neg_base["lhs"] == "0"
            ):
                actual_base = neg_base["rhs"]
                if (lhs == mul_val and rhs == actual_base) or (
                    rhs == mul_val and lhs == actual_base
                ):
                    lines[idx] = _format_scaled_value(
                        indent=info["indent"],
                        result=result,
                        flags=flags,
                        ty=ty,
                        base=actual_base,
                        scale=1 - mul_c,
                    )
                    state.changed = True
                    break
    if state.changed and lines[idx] != line:
        return True
    return False

def _negated_i1(binops: dict[str, dict[str, str]], name: str) -> str | None:
    """The operand ``%name = xor i1 X, true`` negates, or None."""
    info = binops.get(name)
    if info is None or info["op"] != "xor" or info["ty"] != "i1":
        return None
    if info["rhs"] in _TRUE_SPELLINGS and info["lhs"].startswith("%"):
        return info["lhs"]
    if info["lhs"] in _TRUE_SPELLINGS and info["rhs"].startswith("%"):
        return info["rhs"]
    return None


def _combine_negated_compare(state: _CombineState, idx: int, info: dict[str, str]) -> bool:
    """``xor i1 (icmp P a, b), true`` is ``icmp !P a, b`` when the compare
    has no other use (InstCombineCompares: an inverted predicate)."""
    source = _negated_i1(state.binops, info["result"])
    if source is None:
        return False
    compare = state.compares.get(source[1:])
    if compare is None or state.use_count(source[1:]) != 1:
        return False
    inverse = _INVERSE_PREDICATES.get(compare["pred"])
    if inverse is None:
        return False
    state.lines[idx] = (
        f"{info['indent']}%{info['result']} = icmp {inverse} {compare['ty']} "
        f"{compare['lhs']}, {compare['rhs']}\n"
    )
    state.changed = True
    return True


def _combine_xor(state: _CombineState, idx: int, info: dict[str, str]) -> bool:
    """``xor`` peepholes: ``x ^ x``, ``x ^ 0``, a double complement and ``x ^ ~x``."""
    if info["ty"] == "i1" and _combine_negated_compare(state, idx, info):
        return True
    lines = state.lines
    replacements = state.replacements
    binops = state.binops
    lhs = info["lhs"]
    rhs = info["rhs"]
    ty = info["ty"]
    result = info["result"]
    if lhs == rhs:
        replacements[result] = "0"
        lines[idx] = ""
        state.changed = True
        return True
    if lhs == "0":
        replacements[result] = rhs
        lines[idx] = ""
        state.changed = True
        return True
    if rhs == "0":
        replacements[result] = lhs
        lines[idx] = ""
        state.changed = True
        return True
    const_lhs = _is_neg_one(lhs, ty)
    const_rhs = _is_neg_one(rhs, ty)
    if lhs.startswith("%") and const_rhs:
        prev = binops.get(lhs[1:])
        if (
            prev is not None
            and prev["op"] == "xor"
            and prev["ty"] == ty
            and (
                _is_neg_one(prev["rhs"], ty)
                or _is_neg_one(prev["lhs"], ty)
            )
        ):
            replacements[result] = (
                prev["lhs"]
                if not _is_neg_one(prev["lhs"], ty)
                else prev["rhs"]
            )
            lines[idx] = ""
            state.changed = True
            return True
    if rhs.startswith("%") and const_lhs:
        prev = binops.get(rhs[1:])
        if (
            prev is not None
            and prev["op"] == "xor"
            and prev["ty"] == ty
            and (
                _is_neg_one(prev["rhs"], ty)
                or _is_neg_one(prev["lhs"], ty)
            )
        ):
            replacements[result] = (
                prev["lhs"]
                if not _is_neg_one(prev["lhs"], ty)
                else prev["rhs"]
            )
            lines[idx] = ""
            state.changed = True
            return True
    if lhs.startswith("%") and rhs.startswith("%"):
        lhs_prev = binops.get(lhs[1:])
        if (
            lhs_prev is not None
            and lhs_prev["op"] == "xor"
            and lhs_prev["ty"] == ty
            and (
                _is_neg_one(lhs_prev["rhs"], ty)
                or _is_neg_one(lhs_prev["lhs"], ty)
            )
        ):
            non_all_ones = (
                lhs_prev["lhs"]
                if not _is_neg_one(lhs_prev["lhs"], ty)
                else lhs_prev["rhs"]
            )
            if non_all_ones == rhs:
                replacements[result] = "-1"
                lines[idx] = ""
                state.changed = True
                return True
        rhs_prev = binops.get(rhs[1:])
        if (
            rhs_prev is not None
            and rhs_prev["op"] == "xor"
            and rhs_prev["ty"] == ty
            and (
                _is_neg_one(rhs_prev["rhs"], ty)
                or _is_neg_one(rhs_prev["lhs"], ty)
            )
        ):
            non_all_ones = (
                rhs_prev["lhs"]
                if not _is_neg_one(rhs_prev["lhs"], ty)
                else rhs_prev["rhs"]
            )
            if non_all_ones == lhs:
                replacements[result] = "-1"
                lines[idx] = ""
                state.changed = True
                return True
    return False

def _combine_or(state: _CombineState, idx: int, info: dict[str, str]) -> bool:
    """``or`` peepholes: ``x | x``, ``x | -1``, ``x | 0`` and ``x | ~x``."""
    lines = state.lines
    replacements = state.replacements
    binops = state.binops
    lhs = info["lhs"]
    rhs = info["rhs"]
    ty = info["ty"]
    result = info["result"]
    if lhs == rhs:
        replacements[result] = lhs
        lines[idx] = ""
        state.changed = True
        return True
    if _is_neg_one(lhs, ty) or _is_neg_one(rhs, ty):
        replacements[result] = "-1"
        lines[idx] = ""
        state.changed = True
        return True
    if lhs == "0":
        replacements[result] = rhs
        lines[idx] = ""
        state.changed = True
        return True
    if rhs == "0":
        replacements[result] = lhs
        lines[idx] = ""
        state.changed = True
        return True
    if lhs.startswith("%"):
        prev = binops.get(lhs[1:])
        if (
            prev is not None
            and prev["op"] == "xor"
            and prev["ty"] == ty
            and (
                _is_neg_one(prev["rhs"], ty)
                or _is_neg_one(prev["lhs"], ty)
            )
        ):
            non_all_ones = (
                prev["lhs"]
                if not _is_neg_one(prev["lhs"], ty)
                else prev["rhs"]
            )
            if non_all_ones == rhs:
                replacements[result] = "-1"
                lines[idx] = ""
                state.changed = True
                return True
    if rhs.startswith("%"):
        prev = binops.get(rhs[1:])
        if (
            prev is not None
            and prev["op"] == "xor"
            and prev["ty"] == ty
            and (
                _is_neg_one(prev["rhs"], ty)
                or _is_neg_one(prev["lhs"], ty)
            )
        ):
            non_all_ones = (
                prev["lhs"]
                if not _is_neg_one(prev["lhs"], ty)
                else prev["rhs"]
            )
            if non_all_ones == lhs:
                replacements[result] = "-1"
                lines[idx] = ""
                state.changed = True
                return True
    return False

def _fold_cast_constant(op: str, source: int, value: int, target: int) -> int | None:
    """The constant a ``trunc``/``zext``/``sext`` of ``value`` yields, in the
    signed spelling of the target width (``zext`` results are non-negative
    and fit it); None for i1 results, which are spelled true/false."""
    if target <= 1 or source < 1:
        return None
    if op == "trunc":
        width = target
    else:
        width = source
    bits = value % (1 << width)
    if op == "zext":
        return bits
    if bits >= 1 << (width - 1):
        bits -= 1 << width
    return bits


def _narrow_width(ty: str) -> int | None:
    width = _int_width(ty)
    return width if width is not None and width > 1 else None


def _combine_and_masked_sext(state: _CombineState, idx: int, info: dict[str, str]) -> bool:
    """``and (sext iN x to iM), 2^N-1`` keeps exactly x's bits: ``zext``."""
    ty = info["ty"]
    for value, mask in ((info["lhs"], info["rhs"]), (info["rhs"], info["lhs"])):
        if not value.startswith("%"):
            continue
        extend = state.extends.get(value[1:])
        if extend is None or extend["op"] != "sext" or extend["wide"] != ty:
            continue
        width = _narrow_width(extend["narrow"])
        constant = _try_int(mask)
        if width is None or not isinstance(constant, int):
            continue
        if unsigned_value(constant, _int_width(ty)) != (1 << width) - 1:
            continue
        state.lines[idx] = (
            f"{info['indent']}%{info['result']} = zext {extend['narrow']} "
            f"{extend['source']} to {ty}\n"
        )
        state.changed = True
        return True
    return False


def _combine_trunc_of_extend(state: _CombineState, idx: int, match: re.Match) -> bool:
    """``trunc (sext/zext iN x to iW) to iM`` keeps only x's bits.

    M == N is x itself, M < N truncates x, and N < M extends x the same way
    (InstCombineCasts.cpp, visitTrunc). pcc-Python reads a byte as
    ``sext i8`` and writes one as ``trunc ... to i8``.
    """
    extend = state.extends.get(match.group("source")[1:])
    if extend is None or extend["wide"] != match.group("wide"):
        return _combine_trunc_of_mask(state, idx, match)
    narrow = _narrow_width(extend["narrow"])
    target = _narrow_width(match.group("target"))
    if narrow is None or target is None:
        return False
    indent = match.group("indent")
    result = match.group("result")
    if target == narrow:
        state.replacements[result] = extend["source"]
        state.lines[idx] = ""
    elif target < narrow:
        state.lines[idx] = (
            f"{indent}%{result} = trunc {extend['narrow']} {extend['source']} "
            f"to {match.group('target')}\n"
        )
    else:
        state.lines[idx] = (
            f"{indent}%{result} = {extend['op']} {extend['narrow']} {extend['source']} "
            f"to {match.group('target')}\n"
        )
    state.changed = True
    return True


def _combine_trunc_of_mask(state: _CombineState, idx: int, match: re.Match) -> bool:
    """``trunc (and x, C) to iM`` is ``trunc x to iM`` when C keeps all M low
    bits (InstCombineCasts.cpp: a demanded-bits simplification). pcc-Python
    stores a byte it masked with 255."""
    binop = state.binops.get(match.group("source")[1:])
    wide = _int_width(match.group("wide"))
    target = _narrow_width(match.group("target"))
    if binop is None or binop["op"] != "and" or binop["ty"] != match.group("wide"):
        return False
    if wide is None or target is None or target >= wide:
        return False
    low = (1 << target) - 1
    for value, mask in ((binop["lhs"], binop["rhs"]), (binop["rhs"], binop["lhs"])):
        constant = _try_int(mask)
        if not value.startswith("%") or not isinstance(constant, int):
            continue
        if unsigned_value(constant, wide) & low != low:
            continue
        state.lines[idx] = (
            f"{match.group('indent')}%{match.group('result')} = trunc "
            f"{match.group('wide')} {value} to {match.group('target')}\n"
        )
        state.changed = True
        return True
    return False


def _combine_icmp_extended(state: _CombineState, idx: int, match: re.Match) -> bool:
    """``icmp eq/ne (ext iN x), C`` compares x itself when C is an N-bit value."""
    ty = match.group("ty")
    lhs, rhs = match.group("lhs").strip(), match.group("rhs").strip()
    for value, constant_text in ((lhs, rhs), (rhs, lhs)):
        if not value.startswith("%"):
            continue
        extend = state.extends.get(value[1:])
        if extend is None or extend["wide"] != ty:
            continue
        width = _narrow_width(extend["narrow"])
        constant = _try_int(constant_text)
        if width is None or not isinstance(constant, int):
            continue
        if extend["op"] == "sext":
            if not -(1 << (width - 1)) <= constant < (1 << (width - 1)):
                continue
            narrow_constant = constant
        else:
            if not 0 <= constant < (1 << width):
                continue
            narrow_constant = constant - (1 << width) if constant >= 1 << (width - 1) else constant
        state.lines[idx] = (
            f"{match.group('indent')}%{match.group('result')} = icmp {match.group('pred')} "
            f"{extend['narrow']} {extend['source']}, {narrow_constant}\n"
        )
        state.changed = True
        return True
    return False


def _combine_and(state: _CombineState, idx: int, info: dict[str, str]) -> bool:
    """``and`` peepholes: ``x & x``, ``x & 0``, ``x & -1``, ``x & ~x`` and a
    sign extension masked to its source width."""
    lines = state.lines
    replacements = state.replacements
    binops = state.binops
    lhs = info["lhs"]
    rhs = info["rhs"]
    ty = info["ty"]
    result = info["result"]
    if _combine_and_masked_sext(state, idx, info):
        return True
    if lhs == rhs:
        replacements[result] = lhs
        lines[idx] = ""
        state.changed = True
        return True
    if lhs == "0" or rhs == "0":
        replacements[result] = "0"
        lines[idx] = ""
        state.changed = True
        return True
    if _is_neg_one(lhs, ty):
        replacements[result] = rhs
        lines[idx] = ""
        state.changed = True
        return True
    if _is_neg_one(rhs, ty):
        replacements[result] = lhs
        lines[idx] = ""
        state.changed = True
        return True
    if lhs.startswith("%"):
        prev = binops.get(lhs[1:])
        if (
            prev is not None
            and prev["op"] == "xor"
            and prev["ty"] == ty
            and (
                _is_neg_one(prev["rhs"], ty)
                or _is_neg_one(prev["lhs"], ty)
            )
        ):
            non_all_ones = (
                prev["lhs"]
                if not _is_neg_one(prev["lhs"], ty)
                else prev["rhs"]
            )
            if non_all_ones == rhs:
                replacements[result] = "0"
                lines[idx] = ""
                state.changed = True
                return True
    if rhs.startswith("%"):
        prev = binops.get(rhs[1:])
        if (
            prev is not None
            and prev["op"] == "xor"
            and prev["ty"] == ty
            and (
                _is_neg_one(prev["rhs"], ty)
                or _is_neg_one(prev["lhs"], ty)
            )
        ):
            non_all_ones = (
                prev["lhs"]
                if not _is_neg_one(prev["lhs"], ty)
                else prev["rhs"]
            )
            if non_all_ones == lhs:
                replacements[result] = "0"
                lines[idx] = ""
                state.changed = True
                return True
    return False


def _rewrite_function(
    fn_text: str,
    module_context: str = "",
    function_attrs: dict[str, set[str]] | None = None,
) -> tuple[str, bool]:
    lines = fn_text.splitlines(keepends=True)
    replacements: dict[str, str] = {}
    ssa_names = set(_SSA_NAME_RE.findall(fn_text))

    binops: dict[str, dict[str, str]] = {}
    extends: dict[str, dict[str, str]] = {}
    state = _CombineState(lines, replacements, ssa_names, binops, extends)
    for idx, line in enumerate(lines):
        stripped = line.rstrip("\n")
        extend = _EXTEND_RE.match(stripped)
        if extend is not None:
            extends[extend.group("result")] = {
                "op": extend.group("op"), "narrow": extend.group("narrow"),
                "source": extend.group("source"), "wide": extend.group("wide"),
            }
            continue
        compare = _ICMP_RE.match(stripped) if "icmp" in stripped else None
        if compare is not None:
            state.compares[compare.group("result")] = {
                "pred": compare.group("pred"), "ty": compare.group("ty"),
                "lhs": compare.group("lhs").strip(), "rhs": compare.group("rhs").strip(),
            }
            continue
        match = _BINOP_RE.match(stripped)
        if match is None:
            continue
        binop_lhs = match.group("lhs").strip()
        binop_rhs = match.group("rhs").strip()
        if (match.group("op") in _COMMUTATIVE_OPS and _INT_LITERAL_RE.fullmatch(binop_lhs)
                and _LOCAL_VALUE_RE.fullmatch(binop_rhs)):
            # Constants are the right operand of a commutative operation;
            # every rewrite below sees the canonical line.
            binop_lhs, binop_rhs = binop_rhs, binop_lhs
            lines[idx] = _format_line(
                indent=match.group("indent"), result=match.group("result"),
                op=match.group("op"), flags=match.group("flags"), ty=match.group("ty"),
                lhs=binop_lhs, rhs=binop_rhs,
            )
            state.changed = True
        binops[match.group("result")] = {
            "indent": match.group("indent"),
            "result": match.group("result"),
            "op": match.group("op"),
            "flags": match.group("flags"),
            "ty": match.group("ty"),
            "lhs": binop_lhs,
            "rhs": binop_rhs,
        }

    for idx, line in enumerate(list(lines)):
        stripped = line.rstrip("\n")

        match = _BINOP_RE.match(stripped)
        if match is not None:
            info = {
                "indent": match.group("indent"),
                "result": match.group("result"),
                "op": match.group("op"),
                "flags": match.group("flags"),
                "ty": match.group("ty"),
                "lhs": match.group("lhs").strip(),
                "rhs": match.group("rhs").strip(),
            }
            op = info["op"]
            lhs = info["lhs"]
            rhs = info["rhs"]
            flags = info["flags"]
            ty = info["ty"]
            result = info["result"]

            folded_const = _fold_const_binop(op, ty, lhs, rhs, flags)
            if folded_const is not None:
                replacements[result] = str(folded_const)
                lines[idx] = ""
                state.changed = True
                continue


            if ty == "i1" and op in ("add", "sub", "mul"):
                # One bit adds and subtracts as xor and multiplies as and.
                # The integer rewrites below would shift it by its width.
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="and" if op == "mul" else "xor",
                    flags="",
                    ty=ty,
                    lhs=lhs,
                    rhs=rhs,
                )
                state.changed = True
                continue

            if op == "add" and lhs == rhs:
                lines[idx] = _format_line(
                    indent=info["indent"],
                    result=result,
                    op="shl",
                    flags=flags,
                    ty=ty,
                    lhs=lhs,
                    rhs="1",
                )
                state.changed = True
                continue

            # The flags promise that this operation does not wrap. A rewrite
            # has other operands, so keeping them could introduce poison.
            info["flags"] = ""

            if op == "add":
                if _combine_add_same_base(state, idx, info):
                    continue

            if op == "add" and lhs.startswith("%") and rhs.startswith("%"):
                if _combine_add_cancelling_pair(state, idx, info):
                    continue

            if op == "add":
                if _combine_add_not_and_constant(state, idx, info):
                    continue

            if op == "sub":
                if _combine_sub(state, idx, info):
                    continue

            if op == "mul":
                if _combine_mul(state, idx, info):
                    continue

            if op == "add":
                if _combine_add_constants_and_reassociation(state, idx, info, line):
                    continue

            if op == "xor":
                if _combine_xor(state, idx, info):
                    continue

            if op == "or":
                if _combine_or(state, idx, info):
                    continue

            if op == "and":
                if _combine_and(state, idx, info):
                    continue

        match = _ICMP_EQ_RE.match(stripped)
        if match is not None:
            if _combine_icmp_extended(state, idx, match):
                continue

        match = _TRUNC_RE.match(stripped)
        if match is not None:
            if _combine_trunc_of_extend(state, idx, match):
                continue

        match = _COND_BR_RE.match(stripped) if stripped.lstrip().startswith("br ") else None
        if match is not None:
            # ``br (xor X, true), T, F`` is ``br X, F, T`` (visitBranchInst).
            source = _negated_i1(binops, match.group("cond"))
            if source is not None and state.use_count(match.group("cond")) == 1:
                lines[idx] = (
                    f"{match.group('indent')}br i1 {source}, label %{match.group('false')}, "
                    f"label %{match.group('true')}\n"
                )
                state.changed = True
                continue

        match = _CAST_CONST_RE.match(stripped)
        if match is not None:
            folded = _fold_cast_constant(
                match.group("op"), int(match.group("source")),
                int(match.group("value")), int(match.group("target")),
            )
            if folded is not None:
                replacements[match.group("result")] = _in_range(
                    str(folded), "i" + match.group("target")
                )
                lines[idx] = ""
                state.changed = True
                continue

        match = _ZEXT_CONST_RE.match(stripped)
        if match is not None:
            replacements[match.group("result")] = (
                "1" if match.group("cond") == "true" else "0"
            )
            lines[idx] = ""
            state.changed = True
            continue

        match = _SEXT_CONST_RE.match(stripped)
        if match is not None:
            replacements[match.group("result")] = (
                "-1" if match.group("cond") == "true" else "0"
            )
            lines[idx] = ""
            state.changed = True
            continue

    if replacements:
        for name in replacements:
            if name in binops:
                replacements[name] = _in_range(replacements[name], binops[name]["ty"])
        for name in replacements:
            value = replacements[name]
            while value.startswith("%") and value[1:] in replacements:
                value = replacements[value[1:]]
            replacements[name] = value
        lines = replace_local_names("".join(lines), replacements).splitlines(keepends=True)

    if not state.changed:
        return fn_text, False

    rewritten = "".join(lines)
    cleaned, _ = dce_module_text(
        _function_chunk_module(module_context, rewritten), function_attrs,
    )
    for is_function, chunk in _split_functions(cleaned):
        if is_function:
            return chunk, True
    return rewritten, True


def instcombine_text(ir_text: str) -> tuple[str, bool]:
    """Apply local InstCombine-style peepholes; return (new_ir, changed)."""
    out: list[str] = []
    changed = False
    function_attrs = function_effects(ir_text)
    for is_function, chunk in _split_functions(ir_text):
        if not is_function:
            out.append(chunk)
            continue
        current = chunk
        fn_changed = False
        for _ in range(8):
            current, local_changed = _rewrite_function(current, function_attrs=function_attrs)
            if not local_changed:
                break
            fn_changed = True
        out.append(current)
        changed = changed or fn_changed
    if not changed:
        return ir_text, False
    return "".join(out), True
