"""A second kernel, in which an equality is a path.

``pcc.proof`` proves things about programs with an inductive equality. This
package is a separate and much smaller theory for mathematics that needs more:
types that are equivalent are equal and the equality computes (univalence),
and a type can be divided by a relation (quotients). The two share no trusted
code and no theorem passes from one to the other.

``formula``   directions of a cube: 0, 1, ``~i``, ``i & j``, ``i | j``
``terms``     what the kernel reads
``values``    computation, and with it the comparison of terms
``kernel``    the typing rules
``source``    Python syntax to terms; not trusted
"""
