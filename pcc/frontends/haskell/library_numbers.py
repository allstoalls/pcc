"""Part of the base library: numbers and their classes. An Int has 64 bits, and an Integer beyond 63 bits is a list of digits."""
TEXT = r'''
-- Numbers -------------------------------------------------------------------

class Num a where
  (+), (-), (*) :: a -> a -> a
  negate, abs, signum :: a -> a
  fromInteger :: Integer -> a
  fromIntegral# :: Integral b => b -> a
  fromIntegral# n = fromInteger (toInteger n)
  x - y = x + negate y
  negate x = fromInteger 0 - x
class (Num a, Ord a) => Real a where toRational :: a -> Rational
class (Real a, Enum a) => Integral a where
  quot, rem, div, mod :: a -> a -> a
  quotRem, divMod :: a -> a -> (a, a)
  toInteger :: a -> Integer
  modular# :: a -> Int  -- The lowest 64 bits.
  modular# n = fromInteger (toInteger n)
  quot a b = fst (quotRem a b)
  rem a b = snd (quotRem a b)
  div a b = fst (divMod a b)
  mod a b = snd (divMod a b)
  quotRem a b = (quot a b, rem a b)
  divMod a b = case quotRem a b of
    (q, r) -> if signum r == negate (signum b) then (q - fromInteger 1, r + b) else (q, r)
class Num a => Fractional a where
  (/) :: a -> a -> a
  recip :: a -> a
  fromRational :: Rational -> a
  recip x = fromInteger 1 / x
  x / y = x * recip y
class Fractional a => Floating a where
  pi :: a
  exp, log, sqrt, sin, cos, tan, asin, acos, atan, sinh, cosh, tanh, asinh, acosh, atanh :: a -> a
  (**), logBase :: a -> a -> a
  x ** y = exp (log x * y)
  logBase x y = log y / log x
  sqrt x = x ** fromRational (1 :% 2)
  tan x = sin x / cos x
  tanh x = sinh x / cosh x
class (Real a, Fractional a) => RealFrac a where
  properFraction :: Integral b => a -> (b, a)
  truncate, round, ceiling, floor :: Integral b => a -> b
  truncate x = fst (properFraction x)
  round x = case properFraction x of
    (n, r) -> let m = if r < 0 then n - 1 else n + 1
                  d = abs r - fromRational (1 :% 2)
              in if d < 0 then n else if d > 0 then m else if even n then n else m
  ceiling x = case properFraction x of (n, r) -> if r > 0 then n + 1 else n
  floor x = case properFraction x of (n, r) -> if r < 0 then n - 1 else n
class (RealFrac a, Floating a) => RealFloat a where
  isNaN, isInfinite, isNegativeZero :: a -> Bool
  decodeFloat :: a -> (Integer, Int)
  encodeFloat :: Integer -> Int -> a
  floatDigits :: a -> Int
  floatRange :: a -> (Int, Int)
  floatRadix :: a -> Integer
  exponent :: a -> Int
  significand :: a -> a
  scaleFloat :: Int -> a -> a
  atan2 :: a -> a -> a
  atan2 y x
    | x > 0 = atan (y / x)
    | x == 0 && y > 0 = pi / 2
    | x < 0 && y > 0 = pi + atan (y / x)
    | (x <= 0 && y < 0) || (x < 0 && isNegativeZero y) || (isNegativeZero x && isNegativeZero y) = negate (atan2 (negate y) x)
    | y == 0 && (x < 0 || isNegativeZero x) = pi
    | x == 0 && y == 0 = y
    | otherwise = x + y
  floatRadix _ = 2
  exponent x = case decodeFloat x of (m, n) -> if m == 0 then 0 else n + floatDigits x
  significand x = case decodeFloat x of (m, _) -> encodeFloat m (negate (floatDigits x))
  scaleFloat k x = case decodeFloat x of (m, n) -> if m == 0 || isNaN x || isInfinite x then x else encodeFloat m (n + k)

instance Num Int where
  (+) = plusInt
  (-) = minusInt
  (*) = timesInt
  negate = minusInt 0
  abs n = if lessInt n 0 then minusInt 0 n else n
  signum n = if lessInt n 0 then -1 else if eqInt n 0 then 0 else 1
  fromInteger n = if isSmall n then coerce# n else intOfBig (coerce# n)
  fromIntegral# n = modular# n
instance Real Int where toRational n = toInteger n :% 1
instance Integral Int where
  quot a b = if eqInt b 0 then divZero else if eqInt b (-1) then opposite# a else quotInt# a b
  rem a b = if eqInt b 0 then divZero else remInt# a b
  div a b = if eqInt b 0 then divZero else if eqInt b (-1) then opposite# a else divInt# a b
  mod a b = if eqInt b 0 then divZero else modInt# a b
  quotRem a b = (quot a b, rem a b)
  divMod a b = (div a b, mod a b)
  toInteger n = if isNarrow# n then coerce# n else if lessInt n 0 then integerOf (-1) (digitsOf n) else integerOf 1 (digitsOf (minusInt 0 n))
  modular# n = n
opposite# :: Int -> Int
opposite# a = if eqInt a minBound then throw Overflow else minusInt 0 a
modInt#, divInt# :: Int -> Int -> Int
modInt# a b = case remInt# a b of !r -> if neInt r 0 && neInt (signum r) (signum b) then plusInt r b else r
divInt# a b = case remInt# a b of
  !r -> case quotInt# a b of !q -> if neInt r 0 && neInt (signum r) (signum b) then minusInt q 1 else q

-- An Integer is a small number, or the sign and the digits of a large one to the base 10^9.
data Big = Big !Int [Int]
base :: Int
base = 1000000000
bigOf :: Integer -> Big
bigOf n = if isSmall n then (if lessInt (coerce# n) 0 then Big (-1) (digitsOf (coerce# n)) else Big 1 (digitsOf (minusInt 0 (coerce# n))))
  else coerce# n
-- The digits of a number that is not positive, as it has the wider range.
digitsOf :: Int -> [Int]
digitsOf n = map negate (go n) where go !m = if eqInt m 0 then [] else remInt# m base : go (quotInt# m base)
integerOf :: Int -> [Int] -> Integer
integerOf s ds = case trim ds of
  [] -> coerce# (0 :: Int)
  [a] -> coerce# (timesInt s a)
  [a, b] -> coerce# (timesInt s (plusInt a (timesInt b base)))
  [a, b, c] | c < 4 || c == 4 && (b < 611686018 || b == 611686018 && a <= 427387903) ->
    coerce# (timesInt s (plusInt a (timesInt base (plusInt b (timesInt base c)))))
  trimmed -> coerce# (Big s trimmed)
trim :: [Int] -> [Int]
trim ds = go ds where
  go [] = []
  go (x:xs) = case go xs of { [] -> if eq# x 0 then [] else [x]; rest -> x : rest }
intOfBig :: Big -> Int
intOfBig (Big s ds) = timesInt s (foldr (\d r -> plusInt d (timesInt base r)) 0 ds)
addDigits :: Int -> [Int] -> [Int] -> [Int]
addDigits !c [] [] = if eq# c 0 then [] else [c]
addDigits !c (x:xs) [] = addDigits c (x:xs) [0]
addDigits !c [] (y:ys) = addDigits c [0] (y:ys)
addDigits !c (x:xs) (y:ys) = case plus# c (plus# x y) of
  !s -> if less# s base then s : addDigits 0 xs ys else minus# s base : addDigits 1 xs ys
subDigits :: Int -> [Int] -> [Int] -> [Int]
subDigits _ [] _ = []
subDigits !c (x:xs) ys = case minus# (minus# x c) (case ys of { [] -> 0; (y:_) -> y }) of
  !s -> if less# s 0 then plus# s base : subDigits 1 xs (drop 1 ys) else s : subDigits 0 xs (drop 1 ys)
cmpDigits :: [Int] -> [Int] -> Ordering
cmpDigits xs ys = go EQ xs ys where
  go r [] [] = r
  go _ [] _ = LT
  go _ _ [] = GT
  go r (a:as) (b:bs) = go (if eq# a b then r else compareInt a b) as bs
mulDigit :: Int -> Int -> [Int] -> [Int]
mulDigit !c _ [] = if eq# c 0 then [] else [c]
mulDigit !c d (x:xs) = case plus# c (times# d x) of !p -> rem# p base : mulDigit (quot# p base) d xs
mulDigits :: [Int] -> [Int] -> [Int]
mulDigits [] _ = []
mulDigits (x:xs) ys = addDigits 0 (mulDigit 0 x ys) (case mulDigits xs ys of { [] -> []; r -> 0 : r })
divDigit :: [Int] -> Int -> ([Int], Int)
divDigit [] _ = ([], 0)
divDigit (x:xs) d = case divDigit xs d of
  (q, r) -> case plus# x (times# r base) of !n -> (quot# n d : q, rem# n d)
divDigits :: [Int] -> [Int] -> ([Int], [Int])
divDigits xs ys = case ys of
  [y] -> case divDigit xs y of (q, r) -> (trim q, trim [r])
  _ -> let f = quot# base (plus# (last ys) 1)
           ys' = trim (mulDigit 0 f ys)
           n = length ys'
           top = last ys'
           next = ys' !! (n - 2)
           go [] = ([], [])
           go (d:ds) = case go ds of (q, r) -> case step (trim (d : r)) of (q', r') -> (q' : q, r')
           step r | length r < n = (0, r)
                  | otherwise = fixUp (guess r) r
           guess r = let k = length r
                         h = if k > n then r !! n else 0
                         m = plus# (times# h base) (r !! (n - 1))
                     in min (minus# base 1) (quot# m top)
           fixUp !g r = let p = trim (mulDigit 0 g ys') in case cmpDigits p r of
             GT -> fixUp (minus# g 1) r
             _ -> (g, trim (subDigits 0 r p))
       in case go (trim (mulDigit 0 f xs)) of (q, r) -> (trim q, trim (fst (divDigit r f)))

addInteger, subInteger, mulInteger :: Integer -> Integer -> Integer
addInteger a b = if isSmall a && isSmall b && not (sumOverflows (coerce# a) (coerce# b))
  then coerce# (plusInt (coerce# a) (coerce# b)) else addBig (bigOf a) (bigOf b)
subInteger a b = if isSmall a && isSmall b && not (differenceOverflows (coerce# a) (coerce# b))
  then coerce# (minusInt (coerce# a) (coerce# b)) else addBig (bigOf a) (negateBig (bigOf b))
mulInteger a b = if isSmall a && isSmall b && not (productOverflows (coerce# a) (coerce# b))
  then coerce# (timesInt (coerce# a) (coerce# b)) else mulBig (bigOf a) (bigOf b)
negateBig :: Big -> Big
negateBig (Big s d) = Big (minusInt 0 s) d
addBig, mulBig :: Big -> Big -> Integer
addBig (Big s xs) (Big t ys)
  | eqInt s t = integerOf s (addDigits 0 xs ys)
  | otherwise = case cmpDigits xs ys of { LT -> integerOf t (subDigits 0 ys xs); _ -> integerOf s (subDigits 0 xs ys) }
mulBig (Big s xs) (Big t ys) = integerOf (timesInt s t) (mulDigits xs ys)
quotRemInteger :: Integer -> Integer -> (Integer, Integer)
quotRemInteger a b
  | isSmall b && eqInt (coerce# b) 0 = divZero
  | isSmall a && isSmall b && not (eqInt (coerce# b) (-1)) =
      (coerce# (quotInt# (coerce# a) (coerce# b)), coerce# (remInt# (coerce# a) (coerce# b)))
  | otherwise = case (bigOf a, bigOf b) of
      (Big s xs, Big t ys) -> case cmpDigits xs ys of
        LT -> (0, a)
        _ -> case divDigits xs ys of (q, r) -> (integerOf (timesInt s t) q, integerOf s r)
compareInteger :: Integer -> Integer -> Ordering
compareInteger a b = if isSmall a && isSmall b then compareInt (coerce# a) (coerce# b) else case (bigOf a, bigOf b) of
  (Big s xs, Big t ys) | neInt s t -> compareInt s t
                       | eqInt s 1 -> cmpDigits xs ys
                       | otherwise -> cmpDigits ys xs
integerFromText :: String -> Integer
integerFromText ('-':s) = negate (integerFromText s)
integerFromText s = foldl' (\n c -> n * 10 + coerce# (minusInt (ord c) 48)) 0 s
showInteger :: Integer -> String
showInteger n = if isSmall n then showInt (coerce# n) "" else case coerce# n of
  Big s ds -> (if lessInt s 0 then "-" else "") ++ (case reverse ds of
    (d:rest) -> showInt d (concatMap (\x -> let t = showInt x "" in replicate (9 - length t) '0' ++ t) rest)
    [] -> "0")

instance Eq Integer where
  a == b = if isSmall a && isSmall b then eqInt (coerce# a) (coerce# b) else case compareInteger a b of { EQ -> True; _ -> False }
instance Ord Integer where
  compare = compareInteger
  a < b = if isSmall a && isSmall b then lessInt (coerce# a) (coerce# b) else case compareInteger a b of { LT -> True; _ -> False }
  a <= b = if isSmall a && isSmall b then leInt (coerce# a) (coerce# b) else case compareInteger a b of { GT -> False; _ -> True }
  a > b = b < a
  a >= b = b <= a
instance Num Integer where
  (+) = addInteger
  (-) = subInteger
  (*) = mulInteger
  negate = subInteger 0
  abs n = if n < 0 then negate n else n
  signum n = if n < 0 then -1 else if n == 0 then 0 else 1
  fromInteger n = n
instance Real Integer where toRational n = n :% 1
instance Integral Integer where
  quotRem = quotRemInteger
  toInteger n = n

instance Num Double where
  (+) = plusDouble
  (-) = minusDouble
  (*) = timesDouble
  negate x = timesDouble (-1.0) x
  abs x = if lessDouble x 0 then negate x else if eqDouble x 0 then 0 else x
  signum x = if lessDouble x 0 then -1 else if lessDouble 0 x then 1 else x
  fromInteger n = if isSmall n then doubleOfInteger (coerce# n) else doubleOfRatio n 1
instance Fractional Double where
  (/) = divideDouble
  recip = divideDouble 1
  fromRational (n :% d) = doubleOfRatio n d
instance Real Double where
  toRational x = case decodeFloat x of (m, e) -> if e >= 0 then (m * 2 ^ e) :% 1 else m % (2 ^ negate e)
instance RealFrac Double where
  properFraction x =
    if lessDouble x 9.2e18 && lessDouble (-9.2e18) x then case intOfDouble x of !n -> (fromIntegral n, x - doubleOfInt n)
    else case decodeFloat x of (m, e) -> (fromInteger (m * 2 ^ e), 0)
  truncate x = if lessDouble x 9.2e18 && lessDouble (-9.2e18) x then fromIntegral (intOfDouble x) else fst (properFraction x)
instance Floating Double where
  pi = 3.141592653589793
  (**) = powDouble
  sqrt = sqrtDouble
  exp = expDouble
  log = logDouble
  sin = sinDouble
  cos = cosDouble
  tan = tanDouble
  asin = asinDouble
  acos = acosDouble
  atan = atanDouble
  sinh = sinhDouble
  cosh = coshDouble
  tanh = tanhDouble
  asinh = asinhDouble
  acosh = acoshDouble
  atanh = atanhDouble
instance RealFloat Double where
  isNaN x = not (eqDouble x x)
  isInfinite x = eqDouble x x && not (eqDouble (x - x) 0)
  isNegativeZero x = eqDouble x 0 && lessDouble (1 / x) 0
  decodeFloat x
    | eqDouble x 0 = (0, 0)
    | lessDouble x 0 = case decodeFloat (negate x) of (m, e) -> (negate m, e)
    | otherwise = scale x 0 where
        scale !y !e | leDouble 9007199254740992 y = scale (y * 0.5) (plusInt e 1)
                    | lessDouble y 4503599627370496 = scale (y * 2) (minusInt e 1)
                    | otherwise = (toInteger (intOfDouble y), e)
  encodeFloat m e = if e >= 0 then doubleOfRatio (m * 2 ^ e) 1 else doubleOfRatio m (2 ^ negate e)
  floatDigits _ = 53
  floatRange _ = (-1021, 1024)
doubleOfInteger :: Int -> Double
doubleOfInteger n = doubleOfInt n
-- The quotient rounded to the nearest double, ties to even.
doubleOfRatio :: Integer -> Integer -> Double
doubleOfRatio n d
  | d == 0 = if n > 0 then 1 / 0 else if n < 0 then -1 / 0 else 0 / 0
  | n < 0 = negate (doubleOfRatio (negate n) d)
  | n == 0 = 0
  | otherwise = go (size n - size d - 53) where
      size :: Integer -> Int
      size m = if m < 2 then 1 else 1 + size (m `quot` 2)
      go e = let e' = max e (-1074)
                 (q, r) = if e' >= 0 then quotRem n (d * 2 ^ e') else quotRem (n * 2 ^ negate e') d
                 den = if e' >= 0 then d * 2 ^ e' else d
                 up = 2 * r > den || 2 * r == den && odd q
             in if q >= 9007199254740992 then go (e + 1) else power e' (doubleOfInt (fromInteger (if up then q + 1 else q)))
      power e x | e > 0 = power (e - 1) (x * 2)
                | e < 0 = if e < -1000 then power (e + 1000) (x * tiny) else power (e + 1) (x * 0.5)
                | otherwise = x
      tiny = half 1000 1
      half :: Int -> Double -> Double
      half k y = if k == 0 then y else half (k - 1) (y * 0.5)
-- A Float is kept as the Double of the same value.
float2Double :: Float -> Double
float2Double x = x `seq` coerce# x
double2Float :: Double -> Float
double2Float x = coerce# (single# x)
instance Num Float where
  a + b = double2Float (float2Double a + float2Double b)
  a - b = double2Float (float2Double a - float2Double b)
  a * b = double2Float (float2Double a * float2Double b)
  negate a = double2Float (negate (float2Double a))
  abs a = double2Float (abs (float2Double a))
  signum a = double2Float (signum (float2Double a))
  fromInteger n = double2Float (fromInteger n)
instance Fractional Float where
  a / b = double2Float (float2Double a / float2Double b)
  fromRational r = double2Float (fromRational r)
instance Real Float where toRational x = toRational (float2Double x)
instance RealFrac Float where
  properFraction x = case properFraction (float2Double x) of (n, r) -> (n, double2Float r)
instance Floating Float where
  pi = double2Float pi
  a ** b = double2Float (float2Double a ** float2Double b)
  sqrt x = double2Float (sqrtDouble (float2Double x))
  exp x = double2Float (expDouble (float2Double x))
  log x = double2Float (logDouble (float2Double x))
  sin x = double2Float (sinDouble (float2Double x))
  cos x = double2Float (cosDouble (float2Double x))
  tan x = double2Float (tanDouble (float2Double x))
  asin x = double2Float (asinDouble (float2Double x))
  acos x = double2Float (acosDouble (float2Double x))
  atan x = double2Float (atanDouble (float2Double x))
  sinh x = double2Float (sinhDouble (float2Double x))
  cosh x = double2Float (coshDouble (float2Double x))
  tanh x = double2Float (tanhDouble (float2Double x))
  asinh x = double2Float (asinhDouble (float2Double x))
  acosh x = double2Float (acoshDouble (float2Double x))
  atanh x = double2Float (atanhDouble (float2Double x))
instance RealFloat Float where
  isNaN x = isNaN (float2Double x)
  isInfinite x = isInfinite (float2Double x)
  isNegativeZero x = isNegativeZero (float2Double x)
  decodeFloat x = case decodeFloat (float2Double x) of (m, e) -> if m == 0 then (0, 0) else (m `quot` 536870912, e + 29)
  encodeFloat m e = double2Float (encodeFloat m e)
  floatDigits _ = 24
  floatRange _ = (-125, 128)
instance Enum Float where
  succ n = n + 1
  pred n = n - 1
  toEnum n = double2Float (doubleOfInt n)
  fromEnum x = truncate (float2Double x)
  enumFrom x = map double2Float (enumFrom (float2Double x))
  enumFromTo a b = map double2Float (enumFromTo (float2Double a) (float2Double b))
  enumFromThen a b = map double2Float (enumFromThen (float2Double a) (float2Double b))
  enumFromThenTo a b c = map double2Float (enumFromThenTo (float2Double a) (float2Double b) (float2Double c))
instance Show Float where showsPrec d x = showParen (d > 6 && (x < 0 || isNegativeZero x)) (showString (showFloating x))

subtract :: Num a => a -> a -> a
subtract x y = y - x
even, odd :: Integral a => a -> Bool
even n = n `rem` 2 == 0
odd n = n `rem` 2 /= 0
gcd, lcm :: Integral a => a -> a -> a
gcd a b = go (abs a) (abs b) where go x y = if y == 0 then x else go y (x `rem` y)
lcm a b = if a == 0 || b == 0 then 0 else abs ((a `quot` gcd a b) * b)
(^) :: (Num a, Integral b) => a -> b -> a
x ^ n | n < 0 = error "Negative exponent"
      | n == 0 = 1
      | otherwise = go x n where
          go b k | even k = go (b * b) (k `quot` 2)
                 | k == 1 = b
                 | otherwise = more (b * b) (k `quot` 2) b
          more b k acc | even k = more (b * b) (k `quot` 2) acc
                       | k == 1 = b * acc
                       | otherwise = more (b * b) (k `quot` 2) (b * acc)
(^^) :: (Fractional a, Integral b) => a -> b -> a
x ^^ n = if n >= 0 then x ^ n else recip (x ^ negate n)
fromIntegral :: (Integral a, Num b) => a -> b
fromIntegral n = fromIntegral# n
realToFrac :: (Real a, Fractional b) => a -> b
realToFrac x = fromRational (toRational x)

data Ratio a = !a :% !a
instance Eq a => Eq (Ratio a) where (a :% b) == (c :% d) = a == c && b == d
instance Integral a => Ord (Ratio a) where
  compare (a :% b) (c :% d) = compare (a * d) (c * b)
  (a :% b) <= (c :% d) = a * d <= c * b
instance Show a => Show (Ratio a) where
  showsPrec d (a :% b) = showParen (d > 7) (showsPrec 8 a . showString " % " . showsPrec 8 b)
(%) :: Integral a => a -> a -> Ratio a
x % y = reduce (x * signum y) (abs y)
reduce :: Integral a => a -> a -> Ratio a
reduce x y = if y == 0 then throw RatioZeroDenominator else let d = gcd x y in (x `quot` d) :% (y `quot` d)
numerator, denominator :: Ratio a -> a
numerator (a :% _) = a
denominator (_ :% b) = b
instance Integral a => Num (Ratio a) where
  (a :% b) + (c :% d) = reduce (a * d + c * b) (b * d)
  (a :% b) - (c :% d) = reduce (a * d - c * b) (b * d)
  (a :% b) * (c :% d) = reduce (a * c) (b * d)
  negate (a :% b) = negate a :% b
  abs (a :% b) = abs a :% b
  signum (a :% _) = signum a :% 1
  fromInteger n = fromInteger n :% 1
instance Integral a => Fractional (Ratio a) where
  (a :% b) / (c :% d) = (a * d) % (b * c)
  recip (a :% b) = if a == 0 then throw RatioZeroDenominator else if a < 0 then negate b :% negate a else b :% a
  fromRational (a :% b) = fromInteger a % fromInteger b
instance Integral a => Real (Ratio a) where toRational (a :% b) = toInteger a :% toInteger b
instance Integral a => RealFrac (Ratio a) where
  properFraction (a :% b) = case quotRem a b of (q, r) -> (fromInteger (toInteger q), r :% b)
instance Integral a => Enum (Ratio a) where
  succ x = x + 1
  pred x = x - 1
  toEnum n = fromIntegral n :% 1
  fromEnum = fromInteger . truncate
  enumFrom x = x : enumFrom (x + 1)
  enumFromTo a b = takeWhile (<= b + 1 % 2) (enumFrom a)

class Eq a => Bits a where
  (.&.), (.|.), xor :: a -> a -> a
  complement :: a -> a
  shiftL, shiftR, shift :: a -> Int -> a
  testBit :: a -> Int -> Bool
  bit :: Int -> a
  popCount :: a -> Int
  setBit, clearBit :: a -> Int -> a
  zeroBits :: a
  unsafeShiftL, unsafeShiftR :: a -> Int -> a
  unsafeShiftL = shiftL
  unsafeShiftR = shiftR
  isSigned :: a -> Bool
  isSigned _ = False
  rotateL, rotateR, rotate :: a -> Int -> a
  rotateL = shiftL
  rotateR = shiftR
  rotate x n = if n >= 0 then rotateL x n else rotateR x (negate n)
  complementBit :: a -> Int -> a
  complementBit x n = xor x (bit n)
  bitSizeMaybe :: a -> Maybe Int
  bitSizeMaybe _ = Nothing
  shift x n = if n >= 0 then shiftL x n else shiftR x (negate n)
  setBit x n = x .|. bit n
  clearBit x n = x .&. complement (bit n)
instance Bits Int where
  (.&.) = andInt
  (.|.) = orInt
  xor = xorInt
  complement n = minusInt (-1) n
  shiftL n k = if leInt 64 k then 0 else shiftLeft# n k
  shiftR n k = if leInt 64 k then (if lessInt n 0 then -1 else 0) else shiftRight# n k
  testBit n k = eqInt (andInt (shiftR n k) 1) 1
  bit k = shiftL 1 k
  popCount = ones#
  isSigned _ = True
  bitSizeMaybe _ = Just 64
  rotateL n k = case andInt k 63 of !j -> if eqInt j 0 then n else orInt (shiftLeft# n j) (shiftRightLogical# n (minusInt 64 j))
  rotateR n k = rotateL n (minusInt 64 (andInt k 63))
  zeroBits = 0
-- By digits of 30 bits, as numbers with endless signs.
digitwise :: (Int -> Int -> Int) -> Integer -> Integer -> Integer
digitwise f = go where
  go a b | isSmall a && isSmall b = coerce# (f (coerce# a) (coerce# b))
         | otherwise = case (divMod a 1073741824, divMod b 1073741824) of
             ((p, i), (q, j)) -> go p q * 1073741824 + go i j
instance Bits Integer where
  (.&.) = digitwise andInt
  (.|.) = digitwise orInt
  xor = digitwise xorInt
  complement n = -1 - n
  shiftL n k = n * 2 ^ k
  shiftR n k = n `div` 2 ^ k
  testBit n k = odd (shiftR n k)
  bit k = 2 ^ k
  popCount n = if n < 0 then unsupported# "popCount of a negative Integer" else go 0 n where
    go !c m = if m == 0 then c else go (if odd m then c + 1 else c) (m `quot` 2)
  zeroBits = 0

class Bits a => FiniteBits a where
  finiteBitSize, countLeadingZeros, countTrailingZeros :: a -> Int
  countLeadingZeros x = length (takeWhile (not . testBit x) [finiteBitSize x - 1, finiteBitSize x - 2 .. 0])
  countTrailingZeros x = length (takeWhile (not . testBit x) [0 .. finiteBitSize x - 1])
instance FiniteBits Int where { finiteBitSize _ = 64; countLeadingZeros = leadingZeros#; countTrailingZeros = trailingZeros# }
class Ord a => Ix a where
  range :: (a, a) -> [a]
  index :: (a, a) -> a -> Int
  inRange :: (a, a) -> a -> Bool
  rangeSize :: (a, a) -> Int
  rangeSize b@(_, h) = if inRange b h then index b h + 1 else 0
badIndex# :: a
badIndex# = error "Ix.index: Index out of range."
instance Ix Int where
  range (a, b) = enumFromTo a b
  index (a, b) c = if leInt a c && leInt c b then minusInt c a else badIndex#
  inRange (a, b) c = leInt a c && leInt c b
instance Ix Integer where
  range (a, b) = enumFromTo a b
  index (a, b) c = if a <= c && c <= b then fromInteger (c - a) else badIndex#
  inRange (a, b) c = a <= c && c <= b
instance Ix Char where
  range (a, b) = enumFromTo a b
  index (a, b) c = if a <= c && c <= b then minusInt (ord c) (ord a) else badIndex#
  inRange (a, b) c = a <= c && c <= b
deriving instance Ix Bool
deriving instance Ix Ordering
instance Ix () where { range _ = [()]; index _ _ = 0; inRange _ _ = True }
instance (Ix a, Ix b) => Ix (a, b) where
  range ((a, b), (c, d)) = [(i, j) | i <- range (a, c), j <- range (b, d)]
  index ((a, b), (c, d)) (i, j) = index (a, c) i * rangeSize (b, d) + index (b, d) j
  inRange ((a, b), (c, d)) (i, j) = inRange (a, c) i && inRange (b, d) j
instance (Ix a, Ix b, Ix c) => Ix (a, b, c) where
  range ((a, b, c), (d, e, f)) = [(i, j, k) | i <- range (a, d), j <- range (b, e), k <- range (c, f)]
  index ((a, b, c), (d, e, f)) (i, j, k) = (index (a, d) i * rangeSize (b, e) + index (b, e) j) * rangeSize (c, f) + index (c, f) k
  inRange ((a, b, c), (d, e, f)) (i, j, k) = inRange (a, d) i && inRange (b, e) j && inRange (c, f) k
instance (Ix a, Ix b, Ix c, Ix d) => Ix (a, b, c, d) where
  range ((a, b, c, d), (e, f, g, h)) = [(i, j, k, l) | (i, j) <- range ((a, b), (e, f)), (k, l) <- range ((c, d), (g, h))]
  index ((a, b, c, d), (e, f, g, h)) (i, j, k, l) =
    index ((a, b), (e, f)) (i, j) * rangeSize ((c, d), (g, h)) + index ((c, d), (g, h)) (k, l)
  inRange ((a, b, c, d), (e, f, g, h)) (i, j, k, l) = inRange ((a, b), (e, f)) (i, j) && inRange ((c, d), (g, h)) (k, l)
'''
