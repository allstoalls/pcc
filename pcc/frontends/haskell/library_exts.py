"""Modules about GHC itself: GHC.Exts, GHC.IsList, Data.Type.Equality and the names around them."""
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
infix 4 :~:, :~~:
data a :~: b where Refl :: a :~: a
data a :~~: b where HRefl :: a :~~: a
instance Eq (a :~~: b) where _ == _ = True
instance Show (a :~~: b) where showsPrec _ HRefl = showString "HRefl"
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

EXTS = r'''
{-# LANGUAGE MagicHash, PatternSynonyms, BangPatterns, UnboxedTuples, RankNTypes #-}
module GHC.Exts (module GHC.Exts, module GHC.IsList, module GHC.Prim, module GHC.CString, Int(I#), Word(W#), Char(C#), Double(D#),
  Float(F#), Ptr(..), FunPtr(..), IsString(..), Down(..), coerce, Coercible, Constraint, seq, maxTupleSize) where
import GHC.CString
import GHC.IsList
import GHC.Prim
import GHC.Ptr
import Data.Coerce
import Data.Kind (Constraint)
import Data.List (sortBy, groupBy)
import Data.Ord (Down(..), comparing)
import Data.String (IsString(..))
import Data.Word (Word)

data SPEC = SPEC | SPEC2
maxTupleSize :: Int
maxTupleSize = 64
isTrue# :: Int -> Bool
isTrue# n = n == 1
unsafePtrEquality# :: a -> a -> Int
unsafePtrEquality# = reallyUnsafePtrEquality#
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
import Data.Word (Word8)
newtype Name = Name# String deriving (Eq, Ord, Show)
data Exp = VarE Name | ConE Name | LitE Lit | AppE Exp Exp | ListE [Exp]
data Lit = CharL Char | StringL String | IntegerL Integer | IntPrimL Integer | WordPrimL Integer | StringPrimL [Word8]
  | BytesPrimL Bytes
data Bytes = forall p. Bytes p Word Word  -- A `ForeignPtr Word8`, the offset and the size.
newtype Code m a = Code# (m Exp)
class Monad m => Quote m where newName :: String -> m Name
unsafeCodeCoerce :: Quote m => m Exp -> Code m a
unsafeCodeCoerce = Code#
unTypeCode :: Quote m => Code m a -> m Exp
unTypeCode (Code# m) = m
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
TEMPLATE_PARTS = r'''
module Language.Haskell.TH.Lib where
import Data.Word (Word8)
import Foreign.ForeignPtr (ForeignPtr)
import Language.Haskell.TH.Syntax
varE, conE :: Quote m => Name -> m Exp
varE = pure . VarE
conE = pure . ConE
litE :: Quote m => Lit -> m Exp
litE = pure . LitE
stringE :: Quote m => String -> m Exp
stringE = litE . StringL
appE :: Quote m => m Exp -> m Exp -> m Exp
appE f x = AppE <$> f <*> x
listE :: Quote m => [m Exp] -> m Exp
listE = fmap ListE . sequence
integerL, intPrimL, wordPrimL :: Integer -> Lit
integerL = IntegerL
intPrimL = IntPrimL
wordPrimL = WordPrimL
charL :: Char -> Lit
charL = CharL
stringL :: String -> Lit
stringL = StringL
stringPrimL :: [Word8] -> Lit
stringPrimL = StringPrimL
bytesPrimL :: Bytes -> Lit
bytesPrimL = BytesPrimL
mkBytes :: ForeignPtr Word8 -> Word -> Word -> Bytes
mkBytes = Bytes
'''
TEMPLATE_LIFT = r'''
module Language.Haskell.TH.Lift (Lift(..), Code, Quote, Exp, defaultLiftTyped, liftAddrCompat, liftIntCompat) where
import Data.Word (Word8)
import Foreign.ForeignPtr (ForeignPtr)
import Language.Haskell.TH.Lib
import Language.Haskell.TH.Syntax
defaultLiftTyped :: (Lift a, Quote m) => a -> Code m a
defaultLiftTyped = unsafeCodeCoerce . lift
liftAddrCompat :: Quote m => ForeignPtr Word8 -> Word -> Word -> m Exp
liftAddrCompat p offset size = litE (bytesPrimL (mkBytes p offset size))
liftIntCompat :: Quote m => Integer -> m Exp
liftIntCompat = litE . IntPrimL
'''
