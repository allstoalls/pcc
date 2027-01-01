"""Use the exact i64 witness from the strided offset trial at arbitrary inputs."""

from tests.proof.support import check


def test_strided_offset_certificate(tmp_path):
    check(tmp_path, """
from pcc.proof.eqsat import evaluate, sound
from pcc.proof.prelude import Eq, Refl
from pcc.proof.ring import At, Num, Plus, Times
from pcc.proof.runtime import Nat

def delta(env: list[Nat]) -> Eq[
    evaluate(Plus(Plus(At(0), Times(At(1), At(3))),
                  Times(Num(18446744073709551615), Plus(At(0), Times(At(2), At(3))))),
             env, 18446744073709551615),
    evaluate(Times(Plus(At(1), Times(Num(18446744073709551615), At(2))), At(3)),
             env, 18446744073709551615)
]:
    return sound(Plus(Plus(At(0), Times(At(1), At(3))),
                      Times(Num(18446744073709551615), Plus(At(0), Times(At(2), At(3))))),
                 Times(Plus(At(1), Times(Num(18446744073709551615), At(2))), At(3)),
                 env, [(1, [1, 3]), (18446744073709551615, [2, 3])],
                 18446744073709551615, Refl())
""", name="strided", header=False)
