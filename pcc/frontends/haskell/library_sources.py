"""Modules of the library that are compiled only for programs that import them.

`Pcc.Base` is the whole base library, with the names that end in `#`.
"""
from .library_arrays import ARRAY, GENERAL_ARRAY, IX
from .generics import GENERICS
from .library_exts import EQUALITY, EXTS, IS_LIST, TEMPLATE_LIFT, TEMPLATE_PARTS, TEMPLATES
from .library_functors import (
    BIFOLDABLE, CLASSES, CLASSES2, COMPOSE, CONTRAVARIANT, DEEPSEQ, FOLDABLE1, MONADS, MONOIDS, NONEMPTY, SEMIGROUP, VOID,
)
from .library_reflection import CATEGORY, DATA, REFLECTION, READ, READ_PREC, TYPEABLE
from .library_io import IO_MODULES
from .library_lists import BITS, LISTS
from .library_memory import (
    ALLOC_NAMES, ARRAY_BYTE, ARRAY_NAMES, BYTE_ORDER, C_STRING, C_TYPES, CONCURRENT, CSTRING, FILL_BYTES,
    FOREIGN_FOREIGN_PTR_NAMES, FOREIGN_PTR, GHC_BASE, GHC_CHAR, GHC_FLOAT, GHC_FOREIGN_PTR, GHC_IO, GHC_SHOW, GHC_ST, GHC_TYPES,
    MARSHAL, POSIX_TYPES, PTR, STABLE_PTR, STORABLE, VERSION,
)
from .library_printf import PRINTF
from .library_prim import BOXES, PRIM
from .library_numeric import COMPLEX, FIXED, NATURAL, NUMERIC, NUMERIC_NAMES, SWAPPED_BYTES, wholes


_PLAIN = "Array, array, listArray, accumArray, (!), bounds, indices, elems, assocs, (//), accum, ixmap"
_MUTABLE = """MArray, newArray, newArray_, newListArray, newGenArray, readArray, writeArray, modifyArray, modifyArray', getBounds,
  getElems, getAssocs, mapArray, freeze, thaw"""
_GENERAL = """IArray, UArray, Array, array, listArray, genArray, accumArray, (!), (!?), bounds, indices, elems, assocs, (//), accum,
  amap, ixmap"""

_HIDING = """Pcc.Array hiding (array, listArray, accumArray, (!), bounds, numElements, indices, elems, assocs, (//), accum,
  ixmap)"""


_MARSHAL = ("Alloc", "Array", "Utils")
_FOREIGN = ("Data.Bits", "Data.Int", "Data.Word", "Foreign.Ptr", "Foreign.ForeignPtr", "Foreign.StablePtr", "Foreign.Storable",
            "Foreign.Marshal")


FINGERPRINT = """
module GHC.Fingerprint where
import Data.Word
data Fingerprint = Fingerprint !Word64 !Word64 deriving (Eq, Ord)
fingerprint0 :: Fingerprint
fingerprint0 = Fingerprint 0 0
"""


def _shows(name, exports, *imports):
    return f"module {name} ({exports}) where\n" + "".join(f"import {item}\n" for item in imports)


SOURCES = {
    "Pcc.Monads": MONADS, "Data.Functor.Classes": CLASSES + CLASSES2, "Data.Foldable1": FOLDABLE1,
    "Pcc.Bifoldable": BIFOLDABLE, "Data.Functor.Contravariant": CONTRAVARIANT, "Data.Functor.Compose": COMPOSE,
    "Data.Void": VOID, "Data.Semigroup": SEMIGROUP, "Pcc.Monoids": MONOIDS, "Control.DeepSeq": DEEPSEQ, "Numeric.Natural": NATURAL,
    "Data.Bifoldable": _shows("Data.Bifoldable", "Bifoldable(..), bitraverse_, biList, biany, biall", "Pcc.Bifoldable"),
    "Data.Bitraversable": _shows("Data.Bitraversable", "Bitraversable(..), Bifunctor(..), Bifoldable(..), bisequenceA, "
                                 "bimapDefault, bifoldMapDefault", "Pcc.Bifoldable", "Data.Bifunctor"),
    "Control.Monad.IO.Class": _shows("Control.Monad.IO.Class", "MonadIO(..)", "Pcc.Monads"),
    "Control.Monad.Fix": _shows("Control.Monad.Fix", "MonadFix(..), fix", "Pcc.Monads", "Data.Function"),
    "Control.Monad.Zip": _shows("Control.Monad.Zip", "MonadZip(..)", "Pcc.Monads"),
    "Data.Typeable": TYPEABLE, "Data.Data": DATA, "Text.Read": READ, "Text.ParserCombinators.ReadPrec": READ_PREC,
    "Control.Category": CATEGORY,
    # Classes that a program can name and derive. What they are for in GHC is not there.
    "GHC.Generics": GENERICS,
    "GHC.IsList": IS_LIST, "GHC.Exts": EXTS, "Data.Type.Equality": EQUALITY,
    "Language.Haskell.TH.Syntax": TEMPLATES, "Language.Haskell.TH": _shows(
        "Language.Haskell.TH", "Name, Exp, Code, Quote(..)", "Language.Haskell.TH.Syntax"),
    "Language.Haskell.TH.Lib": TEMPLATE_PARTS,
    "Language.Haskell.TH.Lift": TEMPLATE_LIFT,
    "GHC.Arr": "{-# LANGUAGE MagicHash #-}\n" + _shows(
        "GHC.Arr", "module Data.Ix, numElements, unsafeAt, " + _PLAIN, "Data.Ix", "Pcc.Array")
    + "unsafeAt :: Array i e -> Int -> e\nunsafeAt (Array _ _ _ a) i = arrayElement# a i\n",
    **{f"GHC.{name}": "{-# LANGUAGE MagicHash #-}\n" + _shows(
        f"GHC.{name}", ", ".join(f"{type_}({box})" for box, type_ in BOXES if type_.startswith(name))
        + (", byteSwap16, byteSwap32, byteSwap64" if name == "Word" else ""), f"Data.{name}", "GHC.Prim")
       for name in ("Word", "Int")},
    "Pcc.Reflection": REFLECTION,
    "Type.Reflection": "{-# LANGUAGE PatternSynonyms, TypeOperators #-}\n" + _shows("Type.Reflection", """TypeRep, SomeTypeRep,
  pattern SomeTypeRep, pattern App, pattern Con, pattern Con', pattern Fun, Typeable, typeRep, typeOf, someTypeRep, eqTypeRep,
  typeRepTyCon, typeRepKind, TyCon, tyConPackage, tyConModule, tyConName, (:~:)(..), (:~~:)(..), Module""", "Pcc.Reflection",
        "Data.Typeable (Typeable, TyCon, tyConModule, tyConName)", "Data.Type.Equality"),
    "Type.Reflection.Unsafe": _shows("Type.Reflection.Unsafe", """TypeRep, mkTrApp, mkTyCon, mkTrCon, KindRep(..), TypeLitSort(..),
  KindBndr, tyConKindRep, tyConKindArgs""", "Pcc.Reflection"),
    "GHC.Fingerprint": FINGERPRINT,
    "Data.Fixed": FIXED, "Pcc.Lists": LISTS, "Pcc.Bits": BITS, **IO_MODULES, "GHC.Prim": PRIM, "GHC.CString": CSTRING, "GHC.Ptr": PTR, "Foreign.Storable": STORABLE, "Foreign.Ptr": FOREIGN_PTR,
    "Pcc.Marshal": MARSHAL, "Foreign.Marshal.Utils": FILL_BYTES,
    "Foreign.Marshal.Alloc": _shows("Foreign.Marshal.Alloc", ALLOC_NAMES, "Pcc.Marshal"),
    "Foreign.Marshal.Array": _shows("Foreign.Marshal.Array", ARRAY_NAMES, "Pcc.Marshal"),
    "Foreign.Marshal.Unsafe": _shows("Foreign.Marshal.Unsafe", "unsafeLocalState", "Pcc.Base (unsafePerformIO)")
    + "unsafeLocalState :: IO a -> a\nunsafeLocalState = unsafePerformIO\n",
    "GHC.ForeignPtr": GHC_FOREIGN_PTR, "Foreign.Concurrent": CONCURRENT,
    "Foreign.ForeignPtr": _shows("Foreign.ForeignPtr", FOREIGN_FOREIGN_PTR_NAMES, "GHC.ForeignPtr", "Pcc.Marshal"),
    "Foreign.ForeignPtr.Unsafe": _shows("Foreign.ForeignPtr.Unsafe", "unsafeForeignPtrToPtr", "GHC.ForeignPtr"),
    "Foreign.C.Types": C_TYPES, "Foreign.C.String": C_STRING, "System.Posix.Types": POSIX_TYPES,
    "Foreign.C": _shows("Foreign.C", "module Foreign.C.Types, module Foreign.C.String", "Foreign.C.Types", "Foreign.C.String"),
    "Foreign.StablePtr": STABLE_PTR,
    "Foreign.Marshal": _shows("Foreign.Marshal", ", ".join("module Foreign.Marshal." + item for item in _MARSHAL),
                              *("Foreign.Marshal." + item for item in _MARSHAL)),
    "Foreign": _shows("Foreign", ", ".join("module " + item for item in _FOREIGN), *_FOREIGN),
    "Control.Monad.ST.Unsafe": _shows(
        "Control.Monad.ST.Unsafe", "unsafeInterleaveST, unsafeIOToST, unsafeSTToIO", "GHC.ST"),
    "System.IO.Unsafe": _shows("System.IO.Unsafe", "unsafePerformIO, unsafeDupablePerformIO, unsafeInterleaveIO", "GHC.IO"),
    "GHC.Float": GHC_FLOAT, "GHC.ST": GHC_ST, "GHC.IO": GHC_IO, "GHC.Base": GHC_BASE, "GHC.Types": GHC_TYPES,
    "GHC.Show": GHC_SHOW, "GHC.Char": GHC_CHAR, "GHC.ByteOrder": BYTE_ORDER, "Data.Version": VERSION,
    "Data.Array.Byte": ARRAY_BYTE, "GHC.Stack.Types": _shows("GHC.Stack.Types", "HasCallStack", "GHC.Stack"),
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
    "Data.Complex": COMPLEX, "Pcc.Numeric": NUMERIC,
    "Numeric": _shows("Numeric", NUMERIC_NAMES, "Pcc.Numeric"), "Text.Printf": PRINTF, "Data.List.NonEmpty": NONEMPTY,
    "Data.Word": wholes(
        "Data.Word", False, (("Word", 64), ("Word8", 8), ("Word16", 16), ("Word32", 32), ("Word64", 64))) + SWAPPED_BYTES,
    "Data.Int": wholes(
        "Data.Int (module Data.Int, Int)", True, (("Int8", 8), ("Int16", 16), ("Int32", 32), ("Int64", 64))),
}
