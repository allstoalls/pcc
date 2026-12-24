"""Modules of the library that are compiled only for programs that import them.

`Pcc.Base` is the whole base library, with the names that end in `#`.
"""
from .library_arrays import ARRAY, GENERAL_ARRAY, IX
from .library_exts import EQUALITY, EXTS, IS_LIST, TEMPLATES
from .library_functors import (
    BIFOLDABLE, CLASSES, CLASSES2, COMPOSE, CONTRAVARIANT, DEEPSEQ, FOLDABLE1, MONADS, NONEMPTY, SEMIGROUP, VOID,
)
from .library_reflection import CATEGORY, DATA, READ, READ_PREC, TYPEABLE
from .library_numeric import COMPLEX, NATURAL, NUMERIC, PRINTF, wholes


_PLAIN = "Array, array, listArray, accumArray, (!), bounds, indices, elems, assocs, (//), accum, ixmap"
_MUTABLE = """MArray, newArray, newArray_, newListArray, newGenArray, readArray, writeArray, modifyArray, modifyArray', getBounds,
  getElems, getAssocs, mapArray, freeze, thaw"""
_GENERAL = """IArray, UArray, Array, array, listArray, genArray, accumArray, (!), (!?), bounds, indices, elems, assocs, (//), accum,
  amap, ixmap"""

_HIDING = """Pcc.Array hiding (array, listArray, accumArray, (!), bounds, numElements, indices, elems, assocs, (//), accum,
  ixmap)"""


def _shows(name, exports, *imports):
    return f"module {name} ({exports}) where\n" + "".join(f"import {item}\n" for item in imports)


SOURCES = {
    "Pcc.Monads": MONADS, "Data.Functor.Classes": CLASSES + CLASSES2, "Data.Foldable1": FOLDABLE1,
    "Pcc.Bifoldable": BIFOLDABLE, "Data.Functor.Contravariant": CONTRAVARIANT, "Data.Functor.Compose": COMPOSE,
    "Data.Void": VOID, "Data.Semigroup": SEMIGROUP, "Control.DeepSeq": DEEPSEQ, "Numeric.Natural": NATURAL,
    "Data.Bifoldable": _shows("Data.Bifoldable", "Bifoldable(..), bitraverse_, biList, biany, biall", "Pcc.Bifoldable"),
    "Data.Bitraversable": _shows("Data.Bitraversable", "Bitraversable(..), Bifunctor(..), Bifoldable(..), bisequenceA, "
                                 "bimapDefault, bifoldMapDefault", "Pcc.Bifoldable", "Data.Bifunctor"),
    "Control.Monad.IO.Class": _shows("Control.Monad.IO.Class", "MonadIO(..)", "Pcc.Monads"),
    "Control.Monad.Fix": _shows("Control.Monad.Fix", "MonadFix(..), fix", "Pcc.Monads", "Data.Function"),
    "Control.Monad.Zip": _shows("Control.Monad.Zip", "MonadZip(..)", "Pcc.Monads"),
    "Data.Typeable": TYPEABLE, "Data.Data": DATA, "Text.Read": READ, "Text.ParserCombinators.ReadPrec": READ_PREC,
    "Control.Category": CATEGORY,
    # Classes that a program can name and derive. What they are for in GHC is not there.
    "GHC.Generics": "module GHC.Generics where\nclass Generic a\nclass Generic1 f\n",
    "GHC.IsList": IS_LIST, "GHC.Exts": EXTS, "Data.Type.Equality": EQUALITY,
    "Language.Haskell.TH.Syntax": TEMPLATES, "Language.Haskell.TH": _shows(
        "Language.Haskell.TH", "Name, Exp, Code, Quote(..)", "Language.Haskell.TH.Syntax"),
    "Language.Haskell.TH.Lift": _shows("Language.Haskell.TH.Lift", "Lift(..)", "Language.Haskell.TH.Syntax"),
    "GHC.Arr": "{-# LANGUAGE MagicHash #-}\n" + _shows(
        "GHC.Arr", "module Data.Ix, numElements, unsafeAt, " + _PLAIN, "Data.Ix", "Pcc.Array")
    + "unsafeAt :: Array i e -> Int -> e\nunsafeAt (Array _ _ _ a) i = arrayElement# a i\n",
    "GHC.Word": _shows("GHC.Word", "module Data.Word", "Data.Word"),
    "GHC.Int": _shows("GHC.Int", "module Data.Int", "Data.Int"),
    "Data.Ix": IX, "Pcc.Array": ARRAY, "Pcc.IArray": GENERAL_ARRAY,
    "Data.Array": _shows("Data.Array", "module Data.Ix, " + _PLAIN, "Data.Ix", "Pcc.Array"),
    "Data.Array.ST": _shows("Data.Array.ST", "module Data.Ix, STArray, STUArray, runSTArray, runSTUArray, " + _MUTABLE,
                            "Data.Ix", "Pcc.Array"),
    "Data.Array.IO": _shows("Data.Array.IO", "module Data.Ix, IOArray, IOUArray, " + _MUTABLE, "Data.Ix", "Pcc.Array"),
    "Data.Array.MArray": _shows("Data.Array.MArray", "module Data.Ix, " + _MUTABLE, "Data.Ix", "Pcc.Array"),
    "Data.Array.Unboxed": _shows("Data.Array.Unboxed", "module Data.Ix, " + _GENERAL, "Data.Ix", _HIDING, "Pcc.IArray"),
    "Data.Array.IArray": _shows("Data.Array.IArray", "module Data.Ix, " + _GENERAL, "Data.Ix", _HIDING, "Pcc.IArray"),
    "Data.Array.Unsafe": _shows("Data.Array.Unsafe", "unsafeFreeze, unsafeThaw", "Pcc.Array"),
    "Data.Array.Base": _shows(
        "Data.Array.Base", "module Data.Ix, STUArray, unsafeNewArray_, unsafeRead, unsafeWrite, unsafeAt, unsafeFreeze, "
        "unsafeThaw, getNumElements, numElements, " + _MUTABLE + ", " + _GENERAL, "Data.Ix", _HIDING, "Pcc.IArray"),
    "Data.Complex": COMPLEX, "Numeric": NUMERIC, "Text.Printf": PRINTF, "Data.List.NonEmpty": NONEMPTY,
    "Data.Word": wholes(
        "Data.Word", False, (("Word", 64), ("Word8", 8), ("Word16", 16), ("Word32", 32), ("Word64", 64))),
    "Data.Int": wholes(
        "Data.Int (module Data.Int, Int)", True, (("Int8", 8), ("Int16", 16), ("Int32", 32), ("Int64", 64))),
}
