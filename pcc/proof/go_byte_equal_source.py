"""Exact source Equal projection; generated, do not edit.

Existing registered initialized full-byte owners and Compare's unchanged
guarded loop are premises. These finite byte-sequence value functions model
the Compare outcome and ordinary immediate string equality; no general
slice/string alias, raw pointer or GC claim.
"""
from dataclasses import dataclass
from pcc.proof.prelude import Cons, List, Nil
from pcc.proof.runtime import Bool, Nat, Data

# checked_byte_equal 95a9c1eba97c21dcdc0ad7eefe294eec014a000c1e8188ae44043efea4251b7f
# type_byte_equal 225c06aa9837e1b57fa8ab18c07be86a721811ec0d968b0b9e4b7146d070dd61
# lower_byte_equal 5136d8531992a0b1110623a2732887ec14ad869a9c603122e4250d7228528050
# byte_equal_group.lower dfb63f4b061c0bf56f08af518d4b4cf4bdde81c2c2257e8c5e9baecfeb17c132
# byte_equal_group.lower_equal_source b71e35ac946403b8c395603f8b4b8b81f9e7dc7fee94ea3e131f154ee60372ff
# byte_equal_group.statement 2a206d2aa3d248b68e5b9136662cab50a18b5a983185be89c39c69041552dab5
# byte_equal_group.expression 0c0ec6f241cb18679dc642315142aa654982508ee6f7382457c8b933e9a170cb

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
