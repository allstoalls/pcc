"""A Python edition of the church-turing development.

Each module here is ordinary Python and is also checked by ``pcc.proof``:

    python -m pcc.proof check tests/proof/editions/church_turing

The modules follow the Agda edition one for one and keep its names where
Python allows.  The directory above this package is the import root, so the
package can be moved as it is.

==========================  =========================  ====================================
module                      Agda module                contents
==========================  =========================  ====================================
``lambda_de_bruijn``        ``LambdaDeBruijn``         terms, lifting, substitution
``lambda_substitution``     ``LambdaSubstitution``     algebra of renaming and substitution
``lambda_untyped``          ``LambdaUntyped``          beta reduction and its closure
``lambda_parallel``         ``LambdaParallel``         parallel reduction, confluence
``lambda_weak_head``        ``LambdaWeakHead``         weak head steps and bounds
``lambda_standardization``  ``LambdaStandardization``  standard reductions
``lambda_size``             ``LambdaSize``             size measures, Church numeral size
``lambda_normalization``    ``LambdaNormalization``    normal forms by repeated development
``weak_head_examples``      ``WeakHeadExamples``       a loop, and a loop thrown away
``abstract_lob``            ``AbstractLob``            Loeb's theorem for a provability system
``demo``                    ``Demo`` (part)            closed examples and their values
==========================  =========================  ====================================

``PROOF_MAP.md`` lists the Agda symbol behind each declaration.

The Agda modules ``LambdaWeakHead``, ``LambdaStandardization``,
``LambdaSize``, ``LambdaNormalization`` and ``AbstractLob`` adapt the
lambda-computability development, which is licensed under Apache-2.0; see
``LICENSE-Apache-2.0.txt``.
"""
