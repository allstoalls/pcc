"""InstructionSimplify (subset) — IR-level pass.

Upstream reference:

- ``/tmp/llvm-src/llvm-20.1.8.src/lib/Analysis/InstructionSimplify.cpp``
  implements the full simplifier. The entry point
  :cpp:func:`llvm::simplifyInstruction` dispatches on opcode and
  calls per-op helpers (``SimplifyAddInst``, ``SimplifyAndInst``, ...),
  each returning a replacement ``Value *`` or nullptr. The pass
  wrapper :cpp:class:`llvm::InstSimplifyPass`
  (``.../Transforms/Scalar/InstSimplifyPass.cpp``) walks each block
  in postorder and replaces every instruction that simplifies.

The subset implemented here mirrors the pure-arithmetic identity
short-circuits upstream returns *early*, without requiring the
full recursive simplifier:

    Arithmetic: x+0, x-0, x-x, x*0, x*1, x*-1 (→ neg)
                constant/constant integer folding for the covered binops
    Bitwise:    x&x, x|x, x^x, x&-1, x&0, x|0, x|-1, x^-1 (→ ~x placeholder);
                an i1 operand spelled false/true counts as 0/1
    Shifts:     x<<0, x>>0, 0<<x, 0>>x, and constant/constant shifts
                with W ≥ bit-width → poison
    Compares:   eq/ne on equal constants, eq on same SSA value, etc.
    Selects:    select true,x,y → x; select false,x,y → y;
                select c,x,x → x.
    Addresses:  getelementptr T, ptr X, 0... → X (``SimplifyGEPInst``) for
                a local X except a conditionally used dynamic memory address,
                and for a global X when the GEP's one use is a load or store
                address; a thread-local X keeps its GEP, whose one TLV call
                each direct use would repeat. Preserve explicit address SSA
                across later inlining of a nullable argument.
    Null tests: the address of a stack slot, and one a constant number of
                bytes behind a pointer, is not null: no object lies in the
                last bytes of the address space (pcc/proof/field_address.py).
                LLVM knows it of an ``inbounds`` address. The one collector
                reads a slot through such a test for each field.

Unsupported transformations leave their input unchanged. Upstream
``opt -passes=instsimplify`` is an external reference only, never an
execution fallback for this owned kernel.
"""

from __future__ import annotations

import re

from .text_tokens import replace_local_names

from .integer_fold_contract import (
    FOLD_CONSTANT,
    FOLD_POISON,
    fold_llvm_integer_binary,
    fold_llvm_integer_compare,
    signed_value,
    unsigned_value,
)


# ---------------------------------------------------------------------------
# Instruction line patterns
# ---------------------------------------------------------------------------


_BINOP_RE = re.compile(
    r"""
    ^(?P<indent>\s*)
    %(?P<result>[\w.$-]+)\s*=\s*
    (?P<op>add|sub|mul|and|or|xor|shl|lshr|ashr|udiv|sdiv|urem|srem)
    (?P<flags>(?:\s+(?:nsw|nuw|exact))*)
    \s+(?P<ty>i\d+)\s+
    (?P<lhs>[^,\s][^,]*?)\s*,\s*
    (?P<rhs>.+?)\s*$
    """,
    re.VERBOSE,
)


_ICMP_RE = re.compile(
    r"""
    ^(?P<indent>\s*)
    %(?P<result>[\w.$-]+)\s*=\s*icmp\s+
    (?P<pred>eq|ne|ugt|uge|ult|ule|sgt|sge|slt|sle)
    \s+(?P<ty>i\d+)\s+
    (?P<lhs>[^,\s][^,]*?)\s*,\s*
    (?P<rhs>.+?)\s*$
    """,
    re.VERBOSE,
)


_NULL_TEST_RE = re.compile(
    r"^\s*%(?P<result>[\w.$-]+)\s*=\s*icmp\s+(?P<pred>eq|ne)\s+ptr\s+%(?P<address>[\w.$-]+)\s*,\s*null\s*$"
)
_STACK_SLOT_RE = re.compile(r"^\s*%(?P<result>[\w.$-]+)\s*=\s*alloca\s")
_FIELD_ADDRESS_RE = re.compile(
    r"^\s*%(?P<result>[\w.$-]+)\s*=\s*getelementptr\s+(?:inbounds\s+)?i8\s*,\s*ptr\s+%[\w.$-]+\s*,\s*i64\s+(?P<offset>\d+)\s*$"
)
#: Offsets below this are those of a field.
_FIELDS = 1 << 32


_SELECT_RE = re.compile(
    r"""
    ^(?P<indent>\s*)
    %(?P<result>[\w.$-]+)\s*=\s*select\s+
    i1\s+(?P<cond>[^,]+?)\s*,\s*
    (?P<ty1>[\w\*]+)\s+(?P<tval>[^,]+?)\s*,\s*
    (?P<ty2>[\w\*]+)\s+(?P<fval>.+?)\s*$
    """,
    re.VERBOSE,
)

_NULL_ADDRESS_RE = re.compile(r"^\s*%(?P<result>[-\w.$]+) = ptrtoint ptr null to i\d+(?:, ![^\n]*)?$")
_IDENTITY_BITCAST_RE = re.compile(
    r"^\s*%(?P<result>[\w.$-]+)\s*=\s*bitcast\s+"
    r"(?P<source_type>ptr|i\d+)\s+(?P<value>[^\s,]+)\s+to\s+"
    r"(?P<target_type>ptr|i\d+)\s*$"
)
_BOOL_EXTENSION_RE = re.compile(
    r"^\s*%(?P<result>[\w.$-]+)\s*=\s*zext\s+i1\s+"
    r"(?P<value>[^\s,]+)\s+to\s+(?P<type>i\d+)\s*$"
)
_ZERO_GEP_RE = re.compile(
    r"^\s*%(?P<result>[\w.$-]+)\s*=\s*getelementptr\s+(?:inbounds\s+)?"
    r"(?P<ty>[^,]+?),\s*ptr\s+(?P<base>[%@][\w.$-]+)"
    r"(?:\s*,\s*i(?:8|16|32|64)\s+0)+\s*$"
)
_LOAD_ADDRESS_RE = re.compile(
    r"^\s*%[\w.$-]+\s*=\s*load\s+(?:atomic\s+)?(?:volatile\s+)?[^,]+,"
    r"\s*ptr\s+%(?P<address>[\w.$-]+)(?:\s|,|$)"
)
_STORE_ADDRESS_RE = re.compile(
    r"^\s*store\s+(?:atomic\s+)?(?:volatile\s+)?\S+\s+(?P<value>[^,]+),"
    r"\s*ptr\s+%(?P<address>[\w.$-]+)(?:\s|,|$)"
)
_ATOMIC_ADDRESS_RE = re.compile(
    r"^\s*%[\w.$-]+\s*=\s*(?:atomicrmw\s+(?:volatile\s+)?\w+|"
    r"cmpxchg\s+(?:weak\s+)?(?:volatile\s+)?)\s*ptr\s+%(?P<address>[\w.$-]+)(?:\s|,|$)"
)
_LOCAL_NAME_RE = re.compile(r"%([\w.$-]+)")
_THREAD_LOCAL_RE = re.compile(r"^@(?P<name>[\w.$-]+)\s*=\s*[^=]*\bthread_local\b", re.M)


def _single_address_uses(fn_text: str, candidates: set[str]) -> set[str]:
    """The candidate names used exactly once, as a load or store address."""
    counts: dict[str, int] = {}
    address: dict[str, bool] = {}
    for line in fn_text.splitlines():
        names = _LOCAL_NAME_RE.findall(line)
        if not names:
            continue
        stripped = line.strip()
        defined = ""
        if stripped.startswith("%") and "=" in stripped:
            defined = stripped[1:].split("=", 1)[0].strip()
        for name in names:
            if name not in candidates or name == defined:
                continue
            counts[name] = counts.get(name, 0) + 1
            load = _LOAD_ADDRESS_RE.match(line)
            store = _STORE_ADDRESS_RE.match(line)
            address[name] = bool(
                (load is not None and load.group("address") == name)
                or (store is not None and store.group("address") == name
                    and store.group("value").strip() != "%" + name)
            )
    return {name for name in candidates if counts.get(name) == 1 and address.get(name)}


def _local_address_fold_constraints(lines: list[str], aliases: dict[str, str]) -> tuple[set[str], set[str]]:
    """Conditional memory uses and local address-producing SSA definitions.

    A nullable parameter may become a literal only after a later inline, not
    during this pass. Keep its GEP when dereference is conditional. A direct
    entry access before a call/branch is required by any defined invocation;
    an alloca or a distinct GEP also retains an explicit local address owner.
    """
    used: set[str] = set()
    unconditional: set[str] = set()
    addresses: set[str] = set()
    in_entry = True
    seen_label = False
    seen_instruction = False
    for line in lines:
        text = line.strip()
        if not text or text.startswith(("define ", ";")):
            continue
        if text.endswith(":"):
            if seen_label or seen_instruction:
                in_entry = False
            seen_label = True
            continue
        seen_instruction = True
        opcode = text
        if text.startswith("%") and "=" in text:
            parts = text.split("=", 1)
            name = parts[0][1:].strip()
            opcode = parts[1].strip()
            if opcode.startswith("alloca ") or (opcode.startswith("getelementptr ") and _ZERO_GEP_RE.match(line) is None):
                addresses.add(name)
        if opcode.startswith(("load ", "store ", "atomicrmw ", "cmpxchg ")):
            match = _LOAD_ADDRESS_RE.match(line)
            if match is None:
                match = _STORE_ADDRESS_RE.match(line)
            if match is None:
                match = _ATOMIC_ADDRESS_RE.match(line)
            if match is not None:
                address = match.group("address")
                value = aliases.get(address, "%" + address)
                if value.startswith("%"):
                    used.add(value[1:])
                    if in_entry:
                        unconditional.add(value[1:])
            else:
                # An unrecognized memory form is not evidence for an
                # unconditional access; keep any potential address aliases.
                for address in _LOCAL_NAME_RE.findall(opcode):
                    value = aliases.get(address, "%" + address)
                    if value.startswith("%"):
                        used.add(value[1:])
        if opcode.startswith(("call ", "tail call ", "musttail call ", "notail call ",
                              "invoke ", "callbr ", "br ", "switch ", "indirectbr ",
                              "ret ", "resume ", "unreachable", "catch", "cleanup")):
            in_entry = False
    return used - unconditional, addresses


_INVERSE_INTEGER_PREDICATES = {
    "eq": "ne", "ne": "eq", "slt": "sge", "sle": "sgt",
    "sgt": "sle", "sge": "slt", "ult": "uge", "ule": "ugt",
    "ugt": "ule", "uge": "ult",
}


def _bit_width(ty: str) -> int:
    m = re.match(r"i(\d+)", ty)
    return int(m.group(1)) if m else 0


def _is(token: str, val: int | str) -> bool:
    return token.strip() == str(val)


def _try_int(token: str) -> object:
    token = token.strip()
    try:
        return int(token)
    except ValueError:
        return None


def _normalize_unsigned(value: object, ty: str) -> object:
    width = _bit_width(ty)
    if width <= 0:
        return value
    return unsigned_value(value, width)


def _normalize_signed(value: object, ty: str) -> object:
    width = _bit_width(ty)
    if width <= 0:
        return value
    return signed_value(value, width)


def _is_neg_one(token: str, ty: str) -> bool:
    t = token.strip()
    if t == "-1":
        return True
    if t == "true" and ty == "i1":
        return True
    w = _bit_width(ty)
    if w > 0 and t.lstrip("-").isdigit():
        try:
            val = _try_int(t)
            if val == unsigned_value(-1, w) or val == -1:
                return True
        except ValueError:
            pass
    return False


# ---------------------------------------------------------------------------
# Per-opcode simplification
# ---------------------------------------------------------------------------


def _fold_constant_binop(
    op: str,
    ty: str,
    lhs: str,
    rhs: str,
    flags="",
) -> str | None:
    li = _try_int(lhs)
    ri = _try_int(rhs)
    if li is None or ri is None:
        return None

    width = _bit_width(ty)
    if width <= 0:
        return None

    status, value = fold_llvm_integer_binary(op, width, li, ri, flags)
    if status == FOLD_POISON:
        return "poison"
    if status == FOLD_CONSTANT:
        return str(signed_value(value, width))
    return None


_I1_LITERALS = {"false": "0", "true": "1"}
_I1_SPELLINGS = {"0": "false", "1": "true", "-1": "true"}


def _simplify_binop(
    op: str,
    ty: str,
    lhs: str,
    rhs: str,
    flags="",
) -> str | None:
    if ty == "i1":
        # An i1 constant is spelled false/true as often as 0/1; the
        # identities below compare against the digits. A constant result
        # goes back to the literal spelling.
        folded = _simplify_binop_digits(op, ty, _I1_LITERALS.get(lhs.strip(), lhs),
                                        _I1_LITERALS.get(rhs.strip(), rhs), flags)
        if folded is None:
            return None
        return _I1_SPELLINGS.get(folded.strip(), folded)
    return _simplify_binop_digits(op, ty, lhs, rhs, flags)


def _simplify_binop_digits(
    op: str,
    ty: str,
    lhs: str,
    rhs: str,
    flags="",
) -> str | None:
    l, r = lhs.strip(), rhs.strip()
    const_folded = _fold_constant_binop(op, ty, l, r, flags)
    if const_folded is not None:
        return const_folded

    if op == "add":
        if _is(r, 0): return l
        if _is(l, 0): return r
    elif op == "sub":
        if _is(r, 0): return l
        if l == r and not l.isdigit() and not l.startswith("-"):
            return "0"
    elif op == "mul":
        if _is(r, 0) or _is(l, 0): return "0"
        if _is(r, 1): return l
        if _is(l, 1): return r
    elif op == "and":
        if _is(r, 0) or _is(l, 0): return "0"
        if _is_neg_one(r, ty): return l
        if _is_neg_one(l, ty): return r
        if l == r: return l
    elif op == "or":
        if _is(r, 0): return l
        if _is(l, 0): return r
        if _is_neg_one(r, ty): return r
        if _is_neg_one(l, ty): return l
        if l == r: return l
    elif op == "xor":
        if _is(r, 0): return l
        if _is(l, 0): return r
        if l == r: return "0"
    elif op in ("shl", "lshr", "ashr"):
        if _is(l, 0): return "0"
        if _is(r, 0): return l
        if op in ("lshr", "ashr") and l == r:
            return "0"
        if op == "ashr" and _is_neg_one(l, ty):
            return "-1"
        width = _bit_width(ty)
        shift = _try_int(r)
        if shift is not None and (shift < 0 or shift >= width):
            return "poison"
    elif op == "udiv":
        if _is(r, 0): return "poison"
        if _is(l, 0): return "0"
        if _is(r, 1): return l
        if l == r: return "1"
    elif op == "sdiv":
        if _is(r, 0): return "poison"
        if _is(l, 0): return "0"
        if _is(r, 1): return l
        if l == r: return "1"
    elif op == "urem":
        if _is(r, 0): return "poison"
        if _is(l, 0): return "0"
        if _is(r, 1): return "0"
        if l == r: return "0"
    elif op == "srem":
        if _is(r, 0): return "poison"
        if _is(l, 0): return "0"
        if _is(r, 1): return "0"
        if l == r: return "0"
    return None


def _simplify_icmp(pred: str, ty: str, lhs: str, rhs: str) -> str | None:
    """Return the 1-bit simplified result, or None."""
    l, r = lhs.strip(), rhs.strip()
    # Both sides identical → pred determines result.
    if l == r:
        if pred in ("eq", "sle", "sge", "ule", "uge"):
            return "true"
        if pred in ("ne", "slt", "sgt", "ult", "ugt"):
            return "false"
    # Both constants → fold via Python.
    li = _try_int(l)
    ri = _try_int(r)
    if li is None or ri is None:
        return None
    w = _bit_width(ty) or 32
    status, value = fold_llvm_integer_compare(pred, w, li, ri)
    if status != FOLD_CONSTANT:
        return None
    return "true" if value else "false"


def _simplify_select(cond: str, tval: str, fval: str) -> str | None:
    c = cond.strip()
    if c == "true":
        return tval.strip()
    if c == "false":
        return fval.strip()
    if tval.strip() == fval.strip():
        return tval.strip()
    return None


# ---------------------------------------------------------------------------
# Pass wrapper — textual rewrite with fixed-point substitution
# ---------------------------------------------------------------------------




def simplify_module_text(ir_text: str) -> tuple[str, bool]:
    """Run the simplifier until fixed point; return (new_ir, changed)."""
    current = ir_text
    any_change = False
    for _ in range(16):
        next_text, changed = _one_pass(current)
        if not changed:
            break
        any_change = True
        current = next_text
    return current, any_change


def _addresses_in_objects(fn_text: str) -> set[str]:
    """The names of addresses that are not null whatever they are computed from."""
    names: set[str] = set()
    for line in fn_text.splitlines():
        if "alloca " in line:
            slot = _STACK_SLOT_RE.match(line)
            if slot is not None:
                names.add(slot.group("result"))
        elif "getelementptr " in line:
            field = _FIELD_ADDRESS_RE.match(line)
            if field is not None and 0 < int(field.group("offset")) < _FIELDS:
                names.add(field.group("result"))
    return names


def _rewrite_function_text(fn_text: str, thread_locals: frozenset = frozenset()) -> tuple[str, bool]:
    replacements: dict[str, str] = {}
    kept: list[str] = []
    changed = False
    global_geps: set[str] = set()
    if "getelementptr" in fn_text:
        for line in fn_text.splitlines():
            if "getelementptr" not in line:
                continue
            gep = _ZERO_GEP_RE.match(line)
            if gep is not None and gep.group("base").startswith("@") \
                    and gep.group("base")[1:] not in thread_locals:
                global_geps.add(gep.group("result"))
    foldable_global_geps = _single_address_uses(fn_text, global_geps) if global_geps else set()
    # A zero GEP is decided after the other replacements resolve: its base
    # may itself fold, to a value or to a constant (a null base would turn
    # a load's address into a constant operand). Its line stays in place
    # until then.
    gep_candidates: list[tuple[str, int, str]] = []
    # Collect definitions independently of textual block order. LLVM SSA
    # dominance does not require a defining block to appear earlier in text.
    not_null = _addresses_in_objects(fn_text) if ", null" in fn_text else set()
    boolean_extensions: dict[str, tuple[str, str]] = {}
    integer_comparisons: dict[str, tuple[str, str, str, str]] = {}
    for line in fn_text.splitlines():
        if "zext i1 " in line:
            extension = _BOOL_EXTENSION_RE.match(line)
            if extension is not None:
                boolean_extensions["%" + extension.group("result")] = (
                    extension.group("type"), extension.group("value"),
                )
        if "icmp " in line:
            comparison = _ICMP_RE.match(line)
            if comparison is not None:
                integer_comparisons["%" + comparison.group("result")] = (
                    comparison.group("pred"), comparison.group("ty"),
                    comparison.group("lhs"), comparison.group("rhs"),
                )

    for line in fn_text.splitlines(keepends=True):
        stripped = line.rstrip("\n")
        if "getelementptr" in stripped:
            gep = _ZERO_GEP_RE.match(stripped)
            if gep is not None and (gep.group("base").startswith("%")
                                    or gep.group("result") in foldable_global_geps):
                gep_candidates.append((gep.group("result"), len(kept), gep.group("base")))
                kept.append(line)
                continue
        if not_null and "icmp " in stripped:
            test = _NULL_TEST_RE.match(stripped)
            if test is not None and test.group("address") in not_null:
                replacements[test.group("result")] = "false" if test.group("pred") == "eq" else "true"
                changed = True
                continue
        if "ptrtoint ptr null to " in stripped:
            zero = _NULL_ADDRESS_RE.match(stripped)
            if zero is not None:
                replacements[zero.group("result")] = "0"
                changed = True
                continue
        if "bitcast " in stripped:
            identity = _IDENTITY_BITCAST_RE.match(stripped)
            if identity is not None and identity.group("source_type") == identity.group("target_type"):
                replacements[identity.group("result")] = identity.group("value")
                changed = True
                continue
        m = _BINOP_RE.match(stripped)
        if m:
            if m.group("op") == "xor" and m.group("ty") == "i1" and not m.group("flags"):
                left, right = m.group("lhs").strip(), m.group("rhs").strip()
                compared = ""
                if left in ("true", "1"):
                    compared = right
                elif right in ("true", "1"):
                    compared = left
                operands = integer_comparisons.get(compared)
                if operands is not None:
                    kept.append(m.group("indent") + "%" + m.group("result") + " = icmp "
                                + _INVERSE_INTEGER_PREDICATES[operands[0]] + " "
                                + operands[1] + " " + operands[2] + ", " + operands[3] + "\n")
                    changed = True
                    continue
            rep = _simplify_binop(
                m.group("op"), m.group("ty"),
                m.group("lhs"), m.group("rhs"), m.group("flags"),
            )
            if rep is not None:
                replacements[m.group("result")] = rep
                changed = True
                continue
            kept.append(line)
            continue

        m = _ICMP_RE.match(stripped)
        if m:
            predicate = m.group("pred")
            lhs, rhs = m.group("lhs").strip(), m.group("rhs").strip()
            if predicate in ("eq", "ne"):
                extension = boolean_extensions.get(lhs)
                constant = rhs
                if extension is None:
                    extension = boolean_extensions.get(rhs)
                    constant = lhs
                if extension is not None and extension[0] == m.group("ty") and constant in ("0", "1"):
                    inverted = (predicate == "eq") == (constant == "0")
                    if inverted:
                        kept.append(m.group("indent") + "%" + m.group("result")
                                    + " = xor i1 " + extension[1] + ", true\n")
                    else:
                        replacements[m.group("result")] = extension[1]
                    changed = True
                    continue
            rep = _simplify_icmp(
                m.group("pred"), m.group("ty"),
                m.group("lhs"), m.group("rhs"),
            )
            if rep is not None:
                replacements[m.group("result")] = rep
                changed = True
                continue
            kept.append(line)
            continue

        m = _SELECT_RE.match(stripped)
        if m:
            rep = _simplify_select(
                m.group("cond"), m.group("tval"), m.group("fval"),
            )
            if rep is not None:
                replacements[m.group("result")] = rep
                changed = True
                continue
            kept.append(line)
            continue

        kept.append(line)

    resolved = _resolve_aliases(replacements)
    if resolved is None:
        return fn_text, False
    guarded_addresses: set[str] = set()
    stable_addresses: set[str] = set()
    if gep_candidates:
        guarded_addresses, stable_addresses = _local_address_fold_constraints(kept, resolved)
    folded_geps = True
    while folded_geps:
        folded_geps = False
        for name, index, base in gep_candidates:
            if name in replacements:
                continue
            final = base
            if base.startswith("%") and base[1:] in resolved:
                final = resolved[base[1:]]
            elif base.startswith("%") and base[1:] in replacements:
                final = replacements[base[1:]]
            if final.startswith("%") and name in guarded_addresses and final[1:] not in stable_addresses:
                # Don't delete the address-producing SSA before a later
                # inliner substitutes a nullable argument (e.g. a key-only
                # sort call). A direct literal address is not the original
                # operand representation the owned backends support.
                continue
            if final.startswith("%") or (final == base and base.startswith("@")):
                replacements[name] = final
                resolved[name] = final
                kept[index] = ""
                changed = True
                folded_geps = True
    if not changed:
        return fn_text, False
    resolved = _resolve_aliases(replacements)
    if resolved is None:
        return fn_text, False
    return replace_local_names("".join(kept), resolved), True


def _resolve_aliases(replacements: dict[str, str]) -> dict[str, str] | None:
    """Each replaced name's final value, or None for a cyclic alias."""
    # Resolve alias chains before one lexical replacement. A fixed number of
    # text sweeps can leave dangling names after deleting a long cast chain;
    # regex word boundaries can also corrupt %name.suffix or inline assembly.
    resolved: dict[str, str] = {}
    for name in replacements:
        if name in resolved:
            continue
        chain = [name]
        rep = replacements[name]
        while rep.startswith("%") and rep[1:] in replacements:
            next_name = rep[1:]
            if next_name in resolved:
                rep = resolved[next_name]
                break
            if len(chain) > len(replacements):
                # Invalid cyclic aliases must not make this optimizer loop or
                # erase their definitions before the verifier diagnoses them.
                return None
            chain.append(next_name)
            rep = replacements[next_name]
        for alias in chain:
            resolved[alias] = rep
    return resolved


def _one_pass(ir_text: str) -> tuple[str, bool]:
    out: list[str] = []
    changed = False
    in_function = False
    fn_lines: list[str] = []
    thread_locals = frozenset(_THREAD_LOCAL_RE.findall(ir_text)) if "thread_local" in ir_text else frozenset()

    for line in ir_text.splitlines(keepends=True):
        stripped = line.lstrip()
        if not in_function and stripped.startswith("define "):
            in_function = True
            fn_lines = [line]
            continue
        if in_function:
            fn_lines.append(line)
            if stripped.startswith("}"):
                rewritten, fn_changed = _rewrite_function_text("".join(fn_lines), thread_locals)
                out.append(rewritten)
                changed = changed or fn_changed
                in_function = False
                fn_lines = []
            continue
        out.append(line)

    if in_function and fn_lines:
        rewritten, fn_changed = _rewrite_function_text("".join(fn_lines), thread_locals)
        out.append(rewritten)
        changed = changed or fn_changed

    if not changed:
        return ir_text, False
    return "".join(out), True
