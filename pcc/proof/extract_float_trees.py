"""Keep float_trees.py about the code that it speaks of.

``python -m pcc.proof.extract_float_trees`` compares digests of the functions
of ``float_tree_lowering.py`` that the definitions of ``float_trees.py`` stand
for: ``kind`` for ``_tree_kind`` and ``_float_only``, ``loaded`` for
``_emit_number`` and ``_emit_object_float``, ``machine`` for ``_emit_tree``,
and the order of ``_emit_result``, which reads all places first and has all
ways without a number go to one block. After a change there, review
it with the definitions and run this module with ``--locks``. A test compares
``kind`` with ``_tree_kind`` for many expressions.
"""
from __future__ import annotations

import os
import sys

from pcc.proof.extract_keyword_words import digest
from pcc.proof.ways import RUNTIME, Unsupported, functions_of

FILE = "float_tree_lowering.py"
CODEGEN = os.path.join(os.path.dirname(os.path.dirname(RUNTIME)), "frontends", "python", "codegen")
LOCKS = {
    "_float_only": "2752f2f9fe8aab57210d0330275cbddb5cadb221d14b856b06ca7ec2bcd963c4",
    "_tree_kind": "7f8c0de2a4e7624e9488a307e755cf5bcc2b92da3ad8145ce17f1ca3465b0ad1",
    "_emit_number": "2b526b5217ef147becb1fdc3f56f12d2488528934784c6a4d9f843e20ed06cf2",
    "_emit_object_float": "35ddefc30117fe8e9859497e165aa19ded98c830059b2d7f3b6fa4bf40481e94",
    "_emit_tree": "9a390fd384681cb3a5c9653d61ac304d83bd2acd7ac86c06099162420d80916e",
    "_emit_values": "665a53fc7903d2cc892c718897ccb6df7e2894d5e78ab67a0e2a822339852609",
    "_emit_result": "25563b0efc1638abb3d78e721b1ab3de7eb5f297e52760b9dff28d98d71c1c9c",
    "_emit_attempt": "7438ea113b8d287278004b36d1aab952101e1fc8a91b8885f0d17686d01dfc28",
}


def locks(codegen=CODEGEN):
    functions = functions_of(codegen, FILE)
    return {name: digest(functions[name]) for name in LOCKS}


def validate(codegen=CODEGEN) -> None:
    for name, found in locks(codegen).items():
        if found != LOCKS[name]:
            raise Unsupported(f"{name}: review it with float_trees.py, then run this module with --locks")


if __name__ == "__main__":
    if "--locks" in sys.argv[1:]:
        for name, value in locks().items():
            print(f'    "{name}": "{value}",')
    else:
        validate()
