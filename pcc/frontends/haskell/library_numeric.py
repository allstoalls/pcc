"""Modules about numbers: Data.Complex, Numeric, Numeric.Natural, Text.Printf and the integers of a fixed size."""
COMPLEX = r'''
module Data.Complex where
import Prelude
infix 6 :+
data Complex a = !a :+ !a deriving (Eq, Show, Read, Functor, Foldable, Traversable)
realPart, imagPart :: Complex a -> a
realPart (x :+ _) = x
imagPart (_ :+ y) = y
conjugate :: Num a => Complex a -> Complex a
conjugate (x :+ y) = x :+ negate y
mkPolar :: Floating a => a -> a -> Complex a
mkPolar r theta = (r * cos theta) :+ (r * sin theta)
cis :: Floating a => a -> Complex a
cis theta = cos theta :+ sin theta
polar :: RealFloat a => Complex a -> (a, a)
polar z = (magnitude z, phase z)
magnitude, phase :: RealFloat a => Complex a -> a
magnitude (x :+ y) = scaleFloat k (sqrt (sqr (scaleFloat mk x) + sqr (scaleFloat mk y))) where
  k = max (exponent x) (exponent y)
  mk = negate k
  sqr z = z * z
phase (x :+ y) = if x == 0 && y == 0 then 0 else atan2 y x
instance RealFloat a => Num (Complex a) where
  (x :+ y) + (x' :+ y') = (x + x') :+ (y + y')
  (x :+ y) - (x' :+ y') = (x - x') :+ (y - y')
  (x :+ y) * (x' :+ y') = (x * x' - y * y') :+ (x * y' + y * x')
  negate (x :+ y) = negate x :+ negate y
  abs z = magnitude z :+ 0
  signum z@(x :+ y) = if x == 0 && y == 0 then 0 else let r = magnitude z in (x / r) :+ (y / r)
  fromInteger n = fromInteger n :+ 0
instance RealFloat a => Fractional (Complex a) where
  (x :+ y) / (x' :+ y') = ((x * x'' + y * y'') / d) :+ ((y * x'' - x * y'') / d) where
    x'' = scaleFloat k x'
    y'' = scaleFloat k y'
    k = negate (max (exponent x') (exponent y'))
    d = x' * x'' + y' * y''
  fromRational a = fromRational a :+ 0
instance RealFloat a => Floating (Complex a) where
  pi = pi :+ 0
  exp (x :+ y) = let expx = exp x in (expx * cos y) :+ (expx * sin y)
  log z = log (magnitude z) :+ phase z
  sqrt z@(x :+ y) | x == 0 && y == 0 = 0
                  | otherwise = u :+ (if y < 0 then negate v else v) where
    (u, v) = if x < 0 then (v', u') else (u', v')
    v' = abs y / (u' * 2)
    u' = sqrt ((magnitude z + abs x) / 2)
  sin (x :+ y) = (sin x * cosh y) :+ (cos x * sinh y)
  cos (x :+ y) = (cos x * cosh y) :+ negate (sin x * sinh y)
  tan z = sin z / cos z
  sinh (x :+ y) = (cos y * sinh x) :+ (sin y * cosh x)
  cosh (x :+ y) = (cos y * cosh x) :+ (sin y * sinh x)
  tanh z = sinh z / cosh z
  asin z@(x :+ y) = y' :+ negate x' where (x' :+ y') = log ((negate y :+ x) + sqrt (1 - z * z))
  acos z = y'' :+ negate x'' where
    (x'' :+ y'') = log (z + (negate y' :+ x'))
    (x' :+ y') = sqrt (1 - z * z)
  atan z@(x :+ y) = y' :+ negate x' where (x' :+ y') = log (((1 - y) :+ x) / sqrt (1 + z * z))
  asinh z = log (z + sqrt (z * z + 1))
  acosh z = log (z + sqrt (z + 1) * sqrt (z - 1))
  atanh z = 0.5 * log ((1.0 + z) / (1.0 - z))
'''

NUMERIC_NAMES = """showHex, showOct, showBin, showIntAtBase, showInt, showSigned, showFloat, showFFloat, showEFloat, showGFloat,
  showFFloatAlt, showGFloatAlt,  floatToDigits, readHex, readOct, readDec, readBin, readInt, readSigned, readFloat, lexDigits, fromRat"""
NUMERIC = r'''
module Pcc.Numeric where
import Pcc.Base hiding (floatToDigits)
import qualified Pcc.Base as P
fromRat :: RealFloat a => Rational -> a
fromRat = fromRational
floatToDigits :: RealFloat a => Integer -> a -> ([Int], Int)
floatToDigits base x | base /= 10 = error "Numeric.floatToDigits: only base 10 is supported yet"
                     | x == 0 = ([0], 0)
                     | otherwise = P.floatToDigits x
showHex, showOct, showBin :: Integral a => a -> ShowS
showHex = showIntAtBase 16 intToDigit
showOct = showIntAtBase 8 intToDigit
showBin = showIntAtBase 2 intToDigit
showIntAtBase :: Integral a => a -> (Int -> Char) -> a -> ShowS
showIntAtBase base digit n r | n < 0 = error "Numeric.showIntAtBase: applied to negative number"
                             | otherwise = go (quotRem n base) r where
  go (q, d) s = let s' = digit (fromIntegral d) : s in if q == 0 then s' else go (quotRem q base) s'
showInt :: Integral a => a -> ShowS
showInt n = shows (toInteger n)
showSigned :: Real a => (a -> ShowS) -> Int -> a -> ShowS
showSigned pos p x = if x < 0 then showParen (p > 6) (showChar '-' . pos (negate x)) else pos x
showFloat :: RealFloat a => a -> ShowS
showFloat x = showString (showFloating x)
showFFloat, showEFloat, showGFloat :: RealFloat a => Maybe Int -> a -> ShowS
showFFloat d x = showString (signed (fixed d) x)
showEFloat d x = showString (signed (scientific d) x)
showFFloatAlt, showGFloatAlt :: RealFloat a => Maybe Int -> a -> ShowS
showFFloatAlt d x = showFFloat d x . showString (if maybe False (<= 0) d && not (isNaN x || isInfinite x) then "." else "")
showGFloatAlt d x = if x /= 0 && (abs x < 0.1 || abs x >= 10000000) then showEFloat d x else showFFloatAlt d x
showGFloat d x = if x /= 0 && (abs x < 0.1 || abs x >= 10000000) then showEFloat d x else showFFloat d x
signed :: RealFloat a => (a -> String) -> a -> String
signed f x | isNaN x = "NaN"
           | isInfinite x = if x < 0 then "-Infinity" else "Infinity"
           | x < 0 || isNegativeZero x = '-' : f (negate x)
           | otherwise = f x
digitsAt :: RealFloat a => a -> ([Int], Int)
digitsAt = floatToDigits 10
fixed, scientific :: RealFloat a => Maybe Int -> a -> String
fixed Nothing x = case digitsAt x of
  (ds, e) | e <= 0 -> "0." ++ replicate (negate e) '0' ++ map intToDigit ds
          | otherwise -> let (a, b) = splitAt e (map intToDigit ds ++ replicate (e - length ds) '0') in a ++ "." ++ (if null b then "0" else b)
fixed (Just d) x = let n = max d 0 in case digitsAt x of
  (ds, e) | e >= 0 -> let (c, is) = roundTo 10 (n + e) ds
                          (a, b) = splitAt (e + c) (map intToDigit is)
                      in (if null a then "0" else a) ++ (if null b then "" else '.' : b)
          | otherwise -> let (c, is) = roundTo 10 n (replicate (negate e) 0 ++ ds)
                             (a : b) = map intToDigit (if c > 0 then is else 0 : is)
                         in a : (if null b then "" else '.' : b)
scientific Nothing x = case digitsAt x of
  ([0], _) -> "0.0e0"
  ([a], e) -> intToDigit a : ".0e" ++ show (e - 1)
  (a : r, e) -> intToDigit a : '.' : map intToDigit r ++ "e" ++ show (e - 1)
scientific (Just d) x | d <= 0 = case digitsAt x of
  ([0], _) -> "0e0"
  (ds, e) -> let (c, is) = roundTo 10 1 ds in intToDigit (head is) : 'e' : show (e - 1 + c)
scientific (Just d) x = case digitsAt x of
  ([0], _) -> '0' : '.' : replicate d '0' ++ "e0"
  (ds, e) -> let (c, is) = roundTo 10 (d + 1) ds
                 (a : r) = map intToDigit (if c > 0 then init is else is)
             in a : '.' : r ++ 'e' : show (e - 1 + c)
-- The digits rounded to a number of places, half to even as far as the digits show, and what is carried out of them.
roundTo :: Int -> Int -> [Int] -> (Int, [Int])
roundTo base d is = case go d True is of { (0, x) -> (0, x); (_, x) -> (1, 1 : x) } where
  half = quot base 2
  go n _ [] = (0, replicate n 0)
  go 0 e (x:xs) = (if x == half && e && all (== 0) xs then 0 else if x >= half then 1 else 0, [])
  go n _ (i:xs) = let (c, ds) = go (n - 1) (even i) xs
                      i' = c + i
                  in if i' == base then (1, 0 : ds) else (0, i' : ds)
readHex, readOct, readDec, readBin :: (Eq a, Num a) => ReadS a
readHex = readInt 16 isHexDigit digitToInt
readOct = readInt 8 isOctDigit digitToInt
readDec = readInt 10 isDigit digitToInt
readBin = readInt 2 (`elem` "01") digitToInt
readInt :: Num a => a -> (Char -> Bool) -> (Char -> Int) -> ReadS a
readInt b ok value r = case span ok r of
  ([], _) -> []
  (ds, t) -> [(foldl (\n d -> n * b + fromInteger (toInteger (value d))) 0 ds, t)]
readSigned :: Real a => ReadS a -> ReadS a
readSigned pos = readParen False (\r -> pos r ++ [(negate x, t) | ("-", s) <- lex r, (x, t) <- pos s])
readFloat :: RealFrac a => ReadS a
readFloat r = [(x, t) | (s, t) <- lex r, x <- realNumber s]
lexDigits :: ReadS String
lexDigits s = case span isDigit s of { ([], _) -> []; p -> [p] }
'''

NATURAL = r'''
{-# LANGUAGE MagicHash #-}
module Numeric.Natural (Natural, minusNaturalMaybe) where
import Pcc.Base
newtype Natural = Natural# Integer
checked# :: Integer -> Natural
checked# n = if n < 0 then throw Underflow else Natural# n
minusNaturalMaybe :: Natural -> Natural -> Maybe Natural
minusNaturalMaybe (Natural# a) (Natural# b) = if a < b then Nothing else Just (Natural# (a - b))
instance Eq Natural where Natural# a == Natural# b = a == b
instance Ord Natural where compare (Natural# a) (Natural# b) = compare a b
instance Show Natural where showsPrec d (Natural# n) = showsPrec d n
instance Read Natural where readsPrec d s = [(Natural# n, t) | (n, t) <- readsPrec d s, n >= 0]
instance Num Natural where
  Natural# a + Natural# b = Natural# (a + b)
  Natural# a - Natural# b = checked# (a - b)
  Natural# a * Natural# b = Natural# (a * b)
  negate (Natural# a) = checked# (negate a)
  abs n = n
  signum (Natural# a) = Natural# (signum a)
  fromInteger = checked#
instance Real Natural where toRational (Natural# n) = n :% 1
instance Enum Natural where
  succ n = n + 1
  pred n = if n == 0 then errorWithoutStackTrace "Enum.pred{Natural}: tried to take `pred' of 0" else n - 1
  toEnum = fromIntegral
  fromEnum (Natural# n) = fromEnum n
  enumFrom (Natural# a) = map Natural# (enumFrom a)
  enumFromTo (Natural# a) (Natural# b) = map Natural# (enumFromTo a b)
  enumFromThen (Natural# a) (Natural# b) = map Natural# (if b >= a then enumFromThen a b else enumFromThenTo a b 0)
  enumFromThenTo (Natural# a) (Natural# b) (Natural# c) = map Natural# (enumFromThenTo a b c)
instance Integral Natural where
  quotRem (Natural# a) (Natural# b) = case quotRem a b of (q, r) -> (Natural# q, Natural# r)
  divMod = quotRem
  toInteger (Natural# n) = n
instance Bits Natural where
  Natural# a .&. Natural# b = Natural# (a .&. b)
  Natural# a .|. Natural# b = Natural# (a .|. b)
  xor (Natural# a) (Natural# b) = Natural# (xor a b)
  complement _ = errorWithoutStackTrace "Bits.complement: Natural complement undefined"
  shiftL (Natural# a) n = Natural# (shiftL a n)
  shiftR (Natural# a) n = Natural# (shiftR a n)
  testBit (Natural# a) n = testBit a n
  bit n = Natural# (bit n)
  popCount (Natural# a) = popCount a
  clearBit a n = xor a (bit n .&. a)
  zeroBits = Natural# 0
'''

def _whole(name, signed, bits):
    """A type of whole numbers of a fixed size, kept as an Int. Of 64 bits only the type with a sign comes here."""
    size, high = 1 << bits, (1 << bits - signed) - 1
    low = -(size >> 1) if signed else 0
    narrow = "n" if bits == 64 else f"n .&. {size - 1}"
    if signed and bits < 64:
        narrow = f"case {narrow} of !m -> if m > {high} then m - {size} else m"
    each = lambda text, names: "".join("  " + text.replace("@", item) + "\n" for item in names.split())
    return f"""
newtype {name} = {name}# Int
narrow{name}# :: Int -> {name}
narrow{name}# n = {name}# ({narrow})
instance Eq {name} where {{ {name}# a == {name}# b = a == b; {name}# a /= {name}# b = a /= b }}
instance Ord {name} where
  compare ({name}# a) ({name}# b) = compare a b
{each(f"{name}# a @ {name}# b = a @ b", "< <= > >=")}instance Bounded {name} where {{ minBound = {name}# ({low}); maxBound = {name}# {high} }}
instance Show {name} where showsPrec d ({name}# n) = showsPrec d n
instance Read {name} where readsPrec d s = [(fromInteger n, t) | (n, t) <- readsPrec d s]
instance Num {name} where
{each(f"{name}# a @ {name}# b = narrow{name}# (a @ b)", "+ - *")}  negate ({name}# a) = narrow{name}# (negate a)
  abs ({name}# a) = narrow{name}# (abs a)
  signum ({name}# a) = {name}# (signum a)
  fromInteger n = narrow{name}# (fromInteger n)
  fromIntegral# n = narrow{name}# (modular# n)
instance Real {name} where toRational ({name}# n) = toInteger n :% 1
instance Enum {name} where
  succ n = if n == maxBound then badSucc else n + 1
  pred n = if n == minBound then badPred else n - 1
  toEnum n = narrow{name}# n
  fromEnum ({name}# n) = n
  enumFrom a = enumFromTo a maxBound
  enumFromTo ({name}# a) ({name}# b) = map {name}# (enumFromTo a b)
  enumFromThen a b = enumFromThenTo a b (if b >= a then maxBound else minBound)
  enumFromThenTo ({name}# a) ({name}# b) ({name}# c) = map {name}# (enumFromThenTo a b c)
instance Integral {name} where
{each(f"@ ({name}# a) ({name}# b) = narrow{name}# (@ a b)", "quot rem div mod")}  quotRem a b = (quot a b, rem a b)
  divMod a b = (div a b, mod a b)
  toInteger ({name}# n) = toInteger n
  modular# ({name}# n) = n
instance Bits {name} where
  {name}# a .&. {name}# b = {name}# (a .&. b)
  {name}# a .|. {name}# b = {name}# (a .|. b)
  xor ({name}# a) ({name}# b) = {name}# (xor a b)
  complement ({name}# a) = narrow{name}# (complement a)
  shiftL ({name}# a) k = if k >= {bits} then {name}# 0 else narrow{name}# (shiftL a k)
  shiftR ({name}# a) k = {name}# (shiftR a k)
  testBit ({name}# a) k = k < {bits} && testBit a k
  bit k = shiftL ({name}# 1) k
  popCount ({name}# n) = ones# ({"n" if bits == 64 else f"n .&. {size - 1}"})
  zeroBits = {name}# 0
  isSigned _ = {bool(signed)}
  bitSizeMaybe _ = Just {bits}
  rotateL x k = case k .&. {bits - 1} of !j -> if j == 0 then x else shiftL x j .|. {_logical(name, bits, "x", f"({bits} - j)")}
  rotateR x k = rotateL x ({bits} - (k .&. {bits - 1}))
instance FiniteBits {name} where
  finiteBitSize _ = {bits}
  countLeadingZeros ({name}# n) = leadingZeros# ({"n" if bits == 64 else f"n .&. {size - 1}"}) - {64 - bits}
  countTrailingZeros ({name}# n) = {"trailingZeros# n" if bits == 64 else f"trailingZeros# (n .|. {size})"}
{_index(name)}"""


def _logical(name, bits, value, count):
    """A shift to the right that brings in zeros."""
    pattern = f"case {value} of {name}# n -> "
    return f"({pattern}narrow{name}# (shiftRightLogical# ({'n' if bits == 64 else f'n .&. {(1 << bits) - 1}'}) {count}))"


def _index(name):
    return f"""instance Ix {name} where
  range (a, b) = [a .. b]
  index (a, b) c = if a <= c && c <= b then fromIntegral (toInteger c - toInteger a) else error "Ix.index: out of range"
  inRange (a, b) c = a <= c && c <= b
"""


def _word(name):
    """Whole numbers from 0 to 2^64 - 1, kept as the Int with the same bits."""
    each = lambda text, names: "".join("  " + text.replace("@", item) + "\n" for item in names.split())
    return f"""
newtype {name} = {name}# Int
instance Eq {name} where {{ {name}# a == {name}# b = a == b; {name}# a /= {name}# b = a /= b }}
instance Ord {name} where
  compare ({name}# a) ({name}# b) = if below# a b then LT else if a == b then EQ else GT
  {name}# a < {name}# b = below# a b
  {name}# a <= {name}# b = belowEqual# a b
  {name}# a > {name}# b = below# b a
  {name}# a >= {name}# b = belowEqual# b a
instance Bounded {name} where {{ minBound = {name}# 0; maxBound = {name}# (-1) }}
instance Show {name} where showsPrec d n = showsPrec d (toInteger n)
instance Read {name} where readsPrec d s = [(fromInteger n, t) | (n, t) <- readsPrec d s]
instance Num {name} where
{each(f"{name}# a @ {name}# b = {name}# (a @ b)", "+ - *")}  negate ({name}# a) = {name}# (negate a)
  abs n = n
  signum ({name}# a) = {name}# (if a == 0 then 0 else 1)
  fromInteger n = {name}# (fromInteger n)
  fromIntegral# n = {name}# (modular# n)
instance Real {name} where toRational n = toInteger n :% 1
instance Enum {name} where
  succ n = if n == maxBound then badSucc else n + 1
  pred n = if n == minBound then badPred else n - 1
  toEnum = {name}#
  fromEnum ({name}# n) = if n < 0 then errorWithoutStackTrace "Enum.fromEnum{{{name}}}: value is outside of Int's bounds" else n
  enumFrom a = enumFromTo a maxBound
  enumFromTo a b = if a > b then [] else go a where go n = n : if n == b then [] else go (n + 1)
  enumFromThen a b = enumFromThenTo a b (if b >= a then maxBound else minBound)
  enumFromThenTo a b c = map fromInteger (enumFromThenTo (toInteger a) (toInteger b) (toInteger c))
instance Integral {name} where
  quot ({name}# a) ({name}# b) = if b == 0 then divZero else {name}# (quotWord# a b)
  rem ({name}# a) ({name}# b) = if b == 0 then divZero else {name}# (remWord# a b)
  div a b = quot a b
  mod a b = rem a b
  quotRem a b = (quot a b, rem a b)
  divMod a b = (quot a b, rem a b)
  toInteger ({name}# n) = if n < 0 then toInteger n + 18446744073709551616 else toInteger n
  modular# ({name}# n) = n
instance Bits {name} where
  {name}# a .&. {name}# b = {name}# (a .&. b)
  {name}# a .|. {name}# b = {name}# (a .|. b)
  xor ({name}# a) ({name}# b) = {name}# (xor a b)
  complement ({name}# a) = {name}# (complement a)
  shiftL ({name}# a) k = {name}# (shiftL a k)
  shiftR ({name}# a) k = if k >= 64 then {name}# 0 else {name}# (shiftRightLogical# a k)
  testBit ({name}# a) k = testBit a k
  bit k = {name}# (bit k)
  popCount ({name}# n) = ones# n
  zeroBits = {name}# 0
  bitSizeMaybe _ = Just 64
  rotateL ({name}# n) k = {name}# (rotateL n k)
  rotateR ({name}# n) k = {name}# (rotateR n k)
instance FiniteBits {name} where
  finiteBitSize _ = 64
  countLeadingZeros ({name}# n) = leadingZeros# n
  countTrailingZeros ({name}# n) = trailingZeros# n
{_index(name)}"""


SWAPPED_BYTES = """
byteSwap16 :: Word16 -> Word16
byteSwap16 x = shiftR x 8 .|. shiftL x 8
byteSwap32 :: Word32 -> Word32
byteSwap32 x = fromIntegral (shiftR (byteSwap64 (fromIntegral x)) 32)
byteSwap64 :: Word64 -> Word64
byteSwap64 x = case step 8 0x00FF00FF00FF00FF x of !y -> case step 16 0x0000FFFF0000FFFF y of !z -> step 32 0xFFFFFFFF z
  where step :: Int -> Word64 -> Word64 -> Word64
        step n mask v = shiftR v n .&. mask .|. shiftL (v .&. mask) n
"""


def wholes(module, signed, names):
    return ("{-# LANGUAGE MagicHash, BangPatterns #-}\nmodule " + module + " where\nimport Prelude hiding (Word)\nimport Pcc.Base\n"
            + "".join(_word(name) if bits == 64 and not signed else _whole(name, signed, bits) for name, bits in names))

FIXED = r'''
module Data.Fixed where
import Data.Data (Data, Typeable)
import Numeric (readFloat, readSigned)
div' :: (Real a, Integral b) => a -> a -> b
div' n d = floor (toRational n / toRational d)
divMod' :: (Real a, Integral b) => a -> a -> (b, a)
divMod' n d = (f, n - fromIntegral f * d) where f = div' n d
mod' :: Real a => a -> a -> a
mod' n d = n - fromInteger f * d where f = div' n d
newtype Fixed a = MkFixed Integer deriving (Eq, Ord, Data)
class HasResolution a where resolution :: p a -> Integer
instance Enum (Fixed a) where
  succ (MkFixed a) = MkFixed (succ a)
  pred (MkFixed a) = MkFixed (pred a)
  toEnum = MkFixed . toEnum
  fromEnum (MkFixed a) = fromEnum a
  enumFrom (MkFixed a) = fmap MkFixed (enumFrom a)
  enumFromThen (MkFixed a) (MkFixed b) = fmap MkFixed (enumFromThen a b)
  enumFromTo (MkFixed a) (MkFixed b) = fmap MkFixed (enumFromTo a b)
  enumFromThenTo (MkFixed a) (MkFixed b) (MkFixed c) = fmap MkFixed (enumFromThenTo a b c)
instance HasResolution a => Num (Fixed a) where
  MkFixed a + MkFixed b = MkFixed (a + b)
  MkFixed a - MkFixed b = MkFixed (a - b)
  fa@(MkFixed a) * MkFixed b = MkFixed (div (a * b) (resolution fa))
  negate (MkFixed a) = MkFixed (negate a)
  abs (MkFixed a) = MkFixed (abs a)
  signum (MkFixed a) = fromInteger (signum a)
  fromInteger i = withResolution (\r -> MkFixed (i * r))
instance HasResolution a => Real (Fixed a) where toRational fa@(MkFixed a) = toRational a / toRational (resolution fa)
instance HasResolution a => Fractional (Fixed a) where
  fa@(MkFixed a) / MkFixed b = MkFixed (div (a * resolution fa) b)
  recip fa@(MkFixed a) = MkFixed (div (r * r) a) where r = resolution fa
  fromRational r = withResolution (\n -> MkFixed (floor (r * toRational n)))
instance HasResolution a => RealFrac (Fixed a) where
  properFraction a = (i, a - fromIntegral i) where i = truncate a
  truncate f = truncate (toRational f)
  round f = round (toRational f)
  ceiling f = ceiling (toRational f)
  floor f = floor (toRational f)
withResolution :: HasResolution a => (Integer -> Fixed a) -> Fixed a
withResolution f = r where r = f (resolution r)
instance HasResolution a => Show (Fixed a) where showsPrec p n = showParen (p > 6 && n < 0) (showString (showFixed False n))
instance HasResolution a => Read (Fixed a) where readsPrec _ = readSigned readFloat
showFixed :: HasResolution a => Bool -> Fixed a -> String
showFixed chop fa@(MkFixed a)
  | a < 0 = "-" ++ showFixed chop (asTypeOf (MkFixed (negate a)) fa)
  | otherwise = show i ++ dotted (digits (div (d * 10 ^ count) res)) where
      res = resolution fa
      (i, d) = divMod a res
      count = length (takeWhile (< res) (iterate (* 10) 1))
      digits n = let s = show n in chopped (replicate (count - length s) '0' ++ s)
      chopped s = if chop then reverse (dropWhile (== '0') (reverse s)) else s
      dotted s = if null s then "" else '.' : s
data E0
instance HasResolution E0 where resolution _ = 1
type Uni = Fixed E0
data E1
instance HasResolution E1 where resolution _ = 10
type Deci = Fixed E1
data E2
instance HasResolution E2 where resolution _ = 100
type Centi = Fixed E2
data E3
instance HasResolution E3 where resolution _ = 1000
type Milli = Fixed E3
data E6
instance HasResolution E6 where resolution _ = 1000000
type Micro = Fixed E6
data E9
instance HasResolution E9 where resolution _ = 1000000000
type Nano = Fixed E9
data E12
instance HasResolution E12 where resolution _ = 1000000000000
type Pico = Fixed E12
'''
