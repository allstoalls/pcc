"""Source-bound projection of the exact ordinary full-byte Equal fusion."""
import ast
from pathlib import Path
from pcc.proof import extract_go_byte_owner as owner
from pcc.proof import extract_go_byte_compare as compare

ROOT = Path(__file__).resolve().parents[2]
FUSION = ROOT / "pcc/frontends/go/byte_equal.py"
LOWERER = ROOT / "pcc/frontends/go/byte_equal_group.py"
OUTPUT = Path(__file__).with_name("go_byte_equal_source.py")


def translate(fusion=FUSION, lowerer=LOWERER):
    if compare.OUTPUT.read_text() != compare.translate():
        raise ValueError("Equal requires the unchanged exact Compare read and owner projection")
    fns = owner.functions(fusion)
    owner.require_exact(fns["lower_byte_equal"], '''from pcc.ir.compat import ir
proof = lowerer.source_function.managed_byte_equal
if (proof is None or expr is not proof.equality or len(lowerer.function.args) != 2
        or expr.kind != "managed_byte_equal"):
    raise GoSourcePlanError("Equal requires its exact typed source equality")
compare = lowerer.functions[proof.compare.symbol]
result = lowerer.builder.call(compare, list(lowerer.function.args))
return lowerer.builder.icmp_signed("==", result, ir.Constant(ir.IntType(64), 0))''')
    owner.require_exact(fns["type_byte_equal"], '''if (analyzer.function is not proof.function or expr is not proof.equality
        or analyzer.lexical_binding("string") is not None or "string" in analyzer.functions
        or "string" in analyzer.globals or "string" in analyzer.types or len(expr.args) != 2):
    raise GoSourcePlanError("Equal source conversion no longer resolves to built-in string")
for index, conversion in enumerate(expr.args):
    operand = conversion.args[0]
    analyzer.expression(operand)
    if (operand.type != SliceType("uint8") or operand.symbol is not analyzer.function.parameters[index]):
        raise GoSourcePlanError("Equal source operand is not its exact full-byte formal")
    conversion.type = "string"
    conversion.kind = "managed_equal_conversion"
expr.kind, expr.type = "managed_byte_equal", "bool"''')
    owner.require_run(fns["checked_byte_equal"].body, text='''stmt = fn.body[0]
if stmt.kind != "return" or stmt.label is not None or len(stmt.exprs) != 1:
    raise GoSourcePlanError("Equal original return differs")
equality = stmt.exprs[0]
if equality.kind != "binary" or equality.value != "==" or len(equality.args) != 2:
    raise GoSourcePlanError("Equal original immediate string equality differs")
for operand, name in zip(equality.args, ("a", "b")):
    if (operand.kind != "call" or operand.spread is not None or operand.callee is None
            or operand.callee.kind != "name" or operand.callee.value != "string"
            or len(operand.args) != 1 or operand.args[0].kind != "name" or operand.args[0].value != name):
        raise GoSourcePlanError("Equal original full-byte conversion operands differ")
return ByteEqualProof(fn, equality, compare, original, compare_source, assembly, target)''')
    methods = owner.functions(lowerer, "_ByteEqualLowerer")
    if set(methods) != {"lower", "lower_equal_source", "statement", "expression"}:
        raise ValueError("Equal must inherit the actual source-bound acquisition/bounds/retirement methods")
    classes = [n for n in ast.parse(Path(lowerer).read_text()).body if isinstance(n, ast.ClassDef)
               and n.name == "_ByteEqualLowerer"]
    if len(classes) != 1 or [ast.unparse(v) for v in classes[0].bases] != ["_ByteCompareLowerer"]:
        raise ValueError("Equal owner protocol differs")
    owner.require_run(methods["lower"].body, text='''for source in self.program.functions:
    if source.managed_byte_equal is not None:
        self.lower_equal_source(source)
self.lower_body(self.entry)
return self.module''')
    owner.require_exact(methods["expression"], '''if self.source_function.managed_byte_equal is not None:
    return lower_byte_equal(self, expr)
return super().expression(expr)''')
    terminal = [n for n in methods["statement"].body if isinstance(n, ast.If)
                and ast.unparse(n.test) == "statement.kind == 'return' and len(statement.exprs) == 1"]
    if len(terminal) != 1:
        raise ValueError("Equal managed caller terminal differs")
    owner.require_run(terminal[0].body, text='''args = [self.owner_operand(arg) for arg in expr.args]
result = self.builder.call(self.functions[expr.symbol.abi_symbol], args)
self.retire()
self.builder.ret(result)
return''')
    selected = [(name, fns[name]) for name in ("checked_byte_equal", "type_byte_equal", "lower_byte_equal")]
    selected += [("byte_equal_group." + name, methods[name]) for name in
                 ("lower", "lower_equal_source", "statement", "expression")]
    header = '''"""Exact source Equal projection; generated, do not edit.

Existing registered initialized full-byte owners and Compare's unchanged
guarded loop are premises. These finite byte-sequence value functions model
the Compare outcome and ordinary immediate string equality; no general
slice/string alias, raw pointer or GC claim.
"""
from dataclasses import dataclass
from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Bool, Nat, Data

'''
    for name,node in selected:
        header += "# " + name + " " + owner.digest(node) + "\n"
    return header + '''
class Order(Data):
    pass

@dataclass(frozen=True)
class Less(Order):
    pass

@dataclass(frozen=True)
class Same(Order):
    pass

@dataclass(frozen=True)
class More(Order):
    pass

def compare_value(a: List[Nat], b: List[Nat]) -> Order:
    match a, b:
        case Nil(), Nil():
            return Same()
        case Nil(), Cons(_, _):
            return Less()
        case Cons(_, _), Nil():
            return More()
        case Cons(x, xs), Cons(y, ys):
            return compare_value(xs, ys) if x == y else Less() if x < y else More()

def compare_returns_zero(order: Order) -> Bool:
    match order:
        case Same():
            return True
        case Less():
            return False
        case More():
            return False

def string_bytes_equal(a: List[Nat], b: List[Nat]) -> Bool:
    match a, b:
        case Nil(), Nil():
            return True
        case Nil(), Cons(_, _):
            return False
        case Cons(_, _), Nil():
            return False
        case Cons(x, xs), Cons(y, ys):
            return x == y and string_bytes_equal(xs, ys)
'''


if __name__ == "__main__":
    OUTPUT.write_text(translate())
