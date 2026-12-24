"""Modules about GHC itself: GHC.Exts, GHC.IsList, Data.Type.Equality and the names around them.

An unboxed type is the ordinary one here, so `Int#` is `Int`, and `I#` only evaluates.
"""
IS_LIST = r'''
{-# LANGUAGE TypeFamilies, FlexibleInstances #-}
module GHC.IsList where
import Data.List.NonEmpty (NonEmpty(..))
class IsList l where
  type Item l
  fromList :: [Item l] -> l
  fromListN :: Int -> [Item l] -> l
  fromListN _ = fromList
  toList :: l -> [Item l]
instance IsList [a] where
  type Item [a] = a
  fromList xs = xs
  toList xs = xs
instance IsList (NonEmpty a) where
  type Item (NonEmpty a) = a
  fromList (x : xs) = x :| xs
  fromList [] = errorWithoutStackTrace "NonEmpty.fromList: empty list"
  toList (x :| xs) = x : xs
'''

EQUALITY = r'''
{-# LANGUAGE GADTs, TypeOperators, KindSignatures, FlexibleInstances #-}
module Data.Type.Equality where
infix 4 :~:
data a :~: b where Refl :: a :~: a
instance Eq (a :~: b) where _ == _ = True
instance Ord (a :~: b) where compare _ _ = EQ
instance Show (a :~: b) where showsPrec _ Refl = showString "Refl"
sym :: (a :~: b) -> (b :~: a)
sym Refl = Refl
trans :: (a :~: b) -> (b :~: c) -> (a :~: c)
trans Refl Refl = Refl
castWith :: (a :~: b) -> a -> b
castWith Refl x = x
gcastWith :: (a :~: b) -> ((a ~ b) => r) -> r
gcastWith Refl x = x
'''

_BOXES = (("I#", "Int"), ("W#", "Word"), ("C#", "Char"), ("D#", "Double"), ("F#", "Float"))
# (operation, its type, its meaning) by the type that it works on.
_COMPARED = {
    "Int": {"==#": "==", "/=#": "/=", "<#": "<", "<=#": "<=", ">#": ">", ">=#": ">="},
    "Double": {"==##": "==", "/=##": "/=", "<##": "<", "<=##": "<=", ">##": ">", ">=##": ">="},
    "Word": {"eqWord#": "==", "neWord#": "/=", "ltWord#": "<", "leWord#": "<=", "gtWord#": ">", "geWord#": ">="},
    "Char": {"eqChar#": "==", "neChar#": "/=", "ltChar#": "<", "leChar#": "<=", "gtChar#": ">", "geChar#": ">="},
    "Float": {"eqFloat#": "==", "neFloat#": "/=", "ltFloat#": "<", "leFloat#": "<=", "gtFloat#": ">", "geFloat#": ">="},
}
_BINARY = {
    "Int": {"+#": "+", "-#": "-", "*#": "*", "quotInt#": "quot", "remInt#": "rem", "andI#": ".&.", "orI#": ".|.",
            "xorI#": "xor"},
    "Double": {"+##": "+", "-##": "-", "*##": "*", "/##": "/", "**##": "**"},
    "Word": {"plusWord#": "+", "minusWord#": "-", "timesWord#": "*", "quotWord#": "quot", "remWord#": "rem",
             "and#": ".&.", "or#": ".|.", "xor#": "xor"},
    "Float": {"plusFloat#": "+", "minusFloat#": "-", "timesFloat#": "*", "divideFloat#": "/", "powerFloat#": "**"},
}
_UNARY = {
    "negateInt#": ("Int", "Int", "negate"), "notI#": ("Int", "Int", "complement"), "not#": ("Word", "Word", "complement"),
    "int2Word#": ("Int", "Word", "fromIntegral"), "word2Int#": ("Word", "Int", "fromIntegral"),
    "int2Double#": ("Int", "Double", "fromIntegral"), "double2Int#": ("Double", "Int", "truncate"),
    "int2Float#": ("Int", "Float", "fromIntegral"), "float2Int#": ("Float", "Int", "truncate"),
    "double2Float#": ("Double", "Float", "realToFrac"), "float2Double#": ("Float", "Double", "realToFrac"),
    "ord#": ("Char", "Int", "fromEnum"), "chr#": ("Int", "Char", "toEnum"),
    "popCnt#": ("Word", "Word", "fromIntegral . popCount"), "clz#": ("Word", "Word", "fromIntegral . countLeadingZeros"),
    "ctz#": ("Word", "Word", "fromIntegral . countTrailingZeros"),
    **{name + kind + "#": (type_, type_, name) for kind, type_ in (("Double", "Double"), ("Float", "Float"))
       for name in ("negate", "exp", "log", "sqrt", "sin", "cos", "tan")},
    "fabsDouble#": ("Double", "Double", "abs"), "fabsFloat#": ("Float", "Float", "abs"),
}
_SHIFTS = {"uncheckedIShiftL#": ("Int", "shiftL"), "uncheckedIShiftRA#": ("Int", "shiftR"),
           "uncheckedShiftL#": ("Word", "shiftL"), "uncheckedShiftRL#": ("Word", "shiftR")}


def _named(name):
    return name if name[0].isalpha() else f"({name})"


def _applied(meaning, *arguments):
    return f"{arguments[0]} {meaning} {arguments[1]}" if not meaning[0].isalpha() else " ".join((meaning, *arguments))


def _operations():
    lines = ["infix 4 " + ", ".join([*_COMPARED["Int"], *_COMPARED["Double"]]), "infixl 6 +#, -#, +##, -##",
             "infixl 7 *#, *##, /##"]
    for box, type_ in _BOXES:
        lines += [f"type {type_}# = {type_}", f"pattern {box} :: {type_}# -> {type_}", f"pattern {box} x <- !x where {box} !x = x"]
    for type_, table in _COMPARED.items():
        for name, meaning in table.items():
            lines += [f"{_named(name)} :: {type_} -> {type_} -> Int",
                      f"{_named(name)} a b = if {_applied(meaning, 'a', 'b')} then 1 else 0"]
    for type_, table in _BINARY.items():
        for name, meaning in table.items():
            lines += [f"{_named(name)} :: {type_} -> {type_} -> {type_}", f"{_named(name)} a b = {_applied(meaning, 'a', 'b')}"]
    for name, (type_, result, meaning) in _UNARY.items():
        lines += [f"{name} :: {type_} -> {result}", f"{name} a = ({meaning}) a"]
    for name, (type_, meaning) in _SHIFTS.items():
        lines += [f"{name} :: {type_} -> Int -> {type_}", f"{name} a b = {meaning} a b"]
    return "\n".join(lines)


EXTS = r'''
{-# LANGUAGE MagicHash, PatternSynonyms, BangPatterns, UnboxedTuples, RankNTypes #-}
module GHC.Exts (module GHC.Exts, module GHC.IsList, Int(I#), Word(W#), Char(C#), Double(D#), Float(F#), Ptr, IsString(..), Down(..), coerce,
  Coercible, Constraint, seq, maxTupleSize) where
import GHC.IsList
import Data.Bits
import Data.Coerce
import Data.Kind (Constraint)
import Data.List (sortBy, groupBy)
import Data.Ord (Down(..), comparing)
import Data.String (IsString(..))
import Data.Word (Word)
import Pcc.Base (shiftRightLogical#)
''' + _operations() + r'''
data Ptr a = Ptr#
data SPEC = SPEC | SPEC2
maxTupleSize :: Int
maxTupleSize = 64
isTrue# :: Int -> Bool
isTrue# n = n == 1
uncheckedIShiftRL# :: Int -> Int -> Int
uncheckedIShiftRL# = shiftRightLogical#
quotRemInt# :: Int -> Int -> (# Int, Int #)
quotRemInt# a b = (# quot a b, rem a b #)
quotRemWord# :: Word -> Word -> (# Word, Word #)
quotRemWord# a b = (# quot a b, rem a b #)
-- "No" only means that nothing is known.
reallyUnsafePtrEquality# :: a -> a -> Int
reallyUnsafePtrEquality# _ _ = 0
build :: (forall b. (a -> b -> b) -> b -> b) -> [a]
build g = g (:) []
augment :: (forall b. (a -> b -> b) -> b -> b) -> [a] -> [a]
augment g xs = g (:) xs
inline, noinline, lazy, considerAccessible# :: a -> a
inline x = x
noinline x = x
lazy x = x
considerAccessible# x = x
considerAccessible :: Bool
considerAccessible = True
oneShot :: (a -> b) -> a -> b
oneShot f = f
unpackCString# :: [Char] -> [Char]
unpackCString# s = s
sortWith :: Ord b => (a -> b) -> [a] -> [a]
sortWith f = sortBy (comparing f)
groupWith :: Ord b => (a -> b) -> [a] -> [[a]]
groupWith f xs = groupBy (\a b -> f a == f b) (sortWith f xs)
the :: Eq a => [a] -> a
the (x : xs) = if all (== x) xs then x else errorWithoutStackTrace "GHC.Exts.the: non-identical list"
the [] = errorWithoutStackTrace "GHC.Exts.the: empty list"
'''

# What a library names when it makes its values available to Template Haskell. A quotation is an error when a program uses it.
TEMPLATES = r'''
{-# LANGUAGE TemplateHaskellQuotes, MagicHash #-}
module Language.Haskell.TH.Syntax where
import Data.List.NonEmpty (NonEmpty)
newtype Name = Name# String deriving (Eq, Ord, Show)
data Exp
newtype Code m a = Code# (m Exp)
class Monad m => Quote m where newName :: String -> m Name
class Lift t where
  lift :: Quote m => t -> m Exp
  lift _ = [| () |]
  liftTyped :: Quote m => t -> Code m t
  liftTyped _ = [|| () ||]
instance Lift Int
instance Lift Integer
instance Lift Word
instance Lift Char
instance Lift Bool
instance Lift Double
instance Lift Float
instance Lift ()
instance Lift a => Lift [a]
instance Lift a => Lift (Maybe a)
instance Lift a => Lift (NonEmpty a)
instance (Lift a, Lift b) => Lift (Either a b)
instance (Lift a, Lift b) => Lift (a, b)
instance (Lift a, Lift b, Lift c) => Lift (a, b, c)
'''
