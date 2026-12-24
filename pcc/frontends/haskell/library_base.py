"""Part of the base library: what everything else is made of: types, functions, errors and the classes of values."""
TEXT = r'''
{-# LANGUAGE MagicHash, FunctionalDependencies, FlexibleInstances, StandaloneDeriving, BangPatterns, ExistentialQuantification, ScopedTypeVariables #-}
module Prelude where

infixr 9 .
infixr 8 ^, ^^, **
infixl 7 *, /, `quot`, `rem`, `div`, `mod`, %, .&.
infixl 6 +, -, `xor`
infixr 6 <>
infixl 5 .|.
infixr 5 ++
infix 4 ==, /=, <, <=, >=, >, `elem`, `notElem`
infixl 4 <$>, <$, $>, <*>, <*, *>, <**>, <&>
infixr 3 &&, &&&, ***
infixr 2 ||
infixl 3 <|>
infixl 1 >>, >>=, &
infixr 1 =<<, >=>, <=<
infixr 0 $, $!, `seq`
infixl 0 `on`
infixl 9 !!
infix 5 \\
infixl 8 `shiftL`, `shiftR`

data Int
data Integer
data Double
data Float
data Char
data Text
data World
data Type
data Constraint
data Array# a
class Equal# a b | a -> b, b -> a
instance Equal# a a
class Coercible a b
coerce :: Coercible a b => a -> b
coerce x = coerce# x

data Bool = False | True
data Ordering = LT | EQ | GT
data Maybe a = Nothing | Just a
data Either a b = Left a | Right b
type String = [Char]
type FilePath = String
type ShowS = String -> String
type ReadS a = String -> [(a, String)]
type Rational = Ratio Integer

foreign import prim "seq" seq :: a -> b -> b
foreign import prim "raise" raise# :: SomeException -> a
foreign import prim "catch" catch# :: (World -> Result a) -> (SomeException -> World -> Result a) -> World -> Result a
foreign import prim "coerce" coerce# :: a -> b
foreign import prim "identical" same# :: a -> a -> Bool
foreign import prim "wide_add" plusInt :: Int -> Int -> Int
foreign import prim "wide_subtract" minusInt :: Int -> Int -> Int
foreign import prim "wide_multiply" timesInt :: Int -> Int -> Int
foreign import prim "wide_quotient" quotInt# :: Int -> Int -> Int
foreign import prim "wide_remainder" remInt# :: Int -> Int -> Int
foreign import prim "wide_equal" eqInt :: Int -> Int -> Bool
foreign import prim "wide_not_equal" neInt :: Int -> Int -> Bool
foreign import prim "wide_less" lessInt :: Int -> Int -> Bool
foreign import prim "wide_less_equal" leInt :: Int -> Int -> Bool
foreign import prim "wide_and" andInt :: Int -> Int -> Int
foreign import prim "wide_or" orInt :: Int -> Int -> Int
foreign import prim "wide_xor" xorInt :: Int -> Int -> Int
foreign import prim "wide_shift_left" shiftLeft# :: Int -> Int -> Int
foreign import prim "wide_shift_right" shiftRight# :: Int -> Int -> Int
foreign import prim "wide_shift_right_logical" shiftRightLogical# :: Int -> Int -> Int
foreign import prim "wide_quotient_unsigned" quotWord# :: Int -> Int -> Int
foreign import prim "wide_remainder_unsigned" remWord# :: Int -> Int -> Int
foreign import prim "wide_below" below# :: Int -> Int -> Bool
foreign import prim "wide_below_equal" belowEqual# :: Int -> Int -> Bool
foreign import prim "wide_ones" ones# :: Int -> Int
foreign import prim "wide_leading_zeros" leadingZeros# :: Int -> Int
foreign import prim "wide_trailing_zeros" trailingZeros# :: Int -> Int
foreign import prim "is_integer" isNarrow# :: Int -> Bool
-- For numbers that are known to stay small.
foreign import prim "add" plus# :: Int -> Int -> Int
foreign import prim "subtract" minus# :: Int -> Int -> Int
foreign import prim "multiply" times# :: Int -> Int -> Int
foreign import prim "quotient" quot# :: Int -> Int -> Int
foreign import prim "remainder" rem# :: Int -> Int -> Int
foreign import prim "equal" eq# :: Int -> Int -> Bool
foreign import prim "less" less# :: Int -> Int -> Bool
foreign import prim "bit_and" and# :: Int -> Int -> Int
foreign import prim "shift_right" shr# :: Int -> Int -> Int
foreign import prim "sum_overflows" sumOverflows :: Int -> Int -> Bool
foreign import prim "difference_overflows" differenceOverflows :: Int -> Int -> Bool
foreign import prim "product_overflows" productOverflows :: Int -> Int -> Bool
foreign import prim "is_integer" isSmall :: Integer -> Bool
foreign import prim "float_add" plusDouble :: Double -> Double -> Double
foreign import prim "float_subtract" minusDouble :: Double -> Double -> Double
foreign import prim "float_multiply" timesDouble :: Double -> Double -> Double
foreign import prim "float_divide" divideDouble :: Double -> Double -> Double
foreign import prim "float_equal" eqDouble :: Double -> Double -> Bool
foreign import prim "float_less" lessDouble :: Double -> Double -> Bool
foreign import prim "float_less_equal" leDouble :: Double -> Double -> Bool
foreign import prim "float_of_wide" doubleOfInt :: Int -> Double
foreign import prim "wide_of_float" intOfDouble :: Double -> Int
foreign import prim "float_sqrt" sqrtDouble :: Double -> Double
foreign import prim "float_exp" expDouble :: Double -> Double
foreign import prim "float_log" logDouble :: Double -> Double
foreign import prim "float_sin" sinDouble :: Double -> Double
foreign import prim "float_cos" cosDouble :: Double -> Double
foreign import prim "float_tan" tanDouble :: Double -> Double
foreign import prim "float_asin" asinDouble :: Double -> Double
foreign import prim "float_acos" acosDouble :: Double -> Double
foreign import prim "float_atan" atanDouble :: Double -> Double
foreign import prim "float_sinh" sinhDouble :: Double -> Double
foreign import prim "float_cosh" coshDouble :: Double -> Double
foreign import prim "float_tanh" tanhDouble :: Double -> Double
foreign import prim "float_asinh" asinhDouble :: Double -> Double
foreign import prim "float_acosh" acoshDouble :: Double -> Double
foreign import prim "float_atanh" atanhDouble :: Double -> Double
foreign import prim "float_pow" powDouble :: Double -> Double -> Double
foreign import prim "float_single" single# :: Double -> Double
foreign import prim "read" readBytes# :: Int -> Text -> Int
foreign import prim "open_input" openInput# :: Text -> Int
foreign import prim "open_output" openOutput# :: Text -> Int
foreign import prim "open_append" openAppend# :: Text -> Int
foreign import prim "write_to" writeTo# :: Int -> Text -> Int
foreign import prim "close" close# :: Int -> Int
foreign import prim "arguments" programArguments# :: Text
foreign import prim "new_text" newText# :: Int -> Text
foreign import prim "set_text_byte" setByte# :: Text -> Int -> Int -> Int
foreign import prim "text_byte" byte# :: Text -> Int -> Int
foreign import prim "length" textLength# :: Text -> Int
foreign import prim "write" write# :: Text -> Int
foreign import prim "write_error" writeError# :: Text -> Int
foreign import prim "exit" exit# :: Int -> Int
foreign import prim "new_array" newArray# :: Int -> a -> Array# a
foreign import prim "read_field" readArray# :: Array# a -> Int -> Result a
foreign import prim "assign_field" writeArray# :: Array# a -> Int -> a -> Int

-- Functions and data ------------------------------------------------------

id :: a -> a
id x = x
const :: a -> b -> a
const x _ = x
(.) :: (b -> c) -> (a -> b) -> a -> c
(.) f g x = f (g x)
flip :: (a -> b -> c) -> b -> a -> c
flip f x y = f y x
($) :: (a -> b) -> a -> b
($) f x = f x
($!) :: (a -> b) -> a -> b
($!) f x = x `seq` f x
(&) :: a -> (a -> b) -> b
(&) x f = f x
on :: (b -> b -> c) -> (a -> b) -> a -> a -> c
on op f x y = f x `op` f y
fix :: (a -> a) -> a
fix f = let x = f x in x
asTypeOf :: a -> a -> a
asTypeOf = const
until :: (a -> Bool) -> (a -> a) -> a -> a
until p f x = if p x then x else until p f (f x)
otherwise :: Bool
otherwise = True
true :: Bool
true = True
false :: Bool
false = False
equal :: Ordering
equal = EQ
(&&) :: Bool -> Bool -> Bool
(&&) a b = if a then b else False
(||) :: Bool -> Bool -> Bool
(||) a b = if a then True else b
not :: Bool -> Bool
not a = if a then False else True
bool :: a -> a -> Bool -> a
bool f t b = if b then t else f
maybe :: b -> (a -> b) -> Maybe a -> b
maybe n _ Nothing = n
maybe _ f (Just x) = f x
either :: (a -> c) -> (b -> c) -> Either a b -> c
either f _ (Left x) = f x
either _ g (Right y) = g y
fst :: (a, b) -> a
fst (x, _) = x
snd :: (a, b) -> b
snd (_, y) = y
curry :: ((a, b) -> c) -> a -> b -> c
curry f x y = f (x, y)
uncurry :: (a -> b -> c) -> (a, b) -> c
uncurry f p = f (fst p) (snd p)
swap :: (a, b) -> (b, a)
swap (a, b) = (b, a)

-- Errors ------------------------------------------------------------------

-- The solver makes the instance of every type constructor.
data TypeRep = TypeRep# String String [TypeRep]
data Proxy t = Proxy
class Typeable a where typeRep# :: Proxy a -> TypeRep
typeName# :: String -> String -> Proxy a -> TypeRep
typeName# m n _ = TypeRep# m n []
instance (Typeable f, Typeable a) => Typeable (f a) where
  typeRep# p = case typeRep# (applied# p) of TypeRep# m n ts -> TypeRep# m n (ts ++ [typeRep# (argument# p)])
applied# :: Proxy (f a) -> Proxy f
applied# _ = Proxy
argument# :: Proxy (f a) -> Proxy a
argument# _ = Proxy
proxyOf# :: p a -> Proxy a
proxyOf# _ = Proxy
instance Eq TypeRep where TypeRep# m n ts == TypeRep# m' n' ts' = n == n' && m == m' && ts == ts'
instance Ord TypeRep where compare (TypeRep# m n ts) (TypeRep# m' n' ts') = compare (n, m, ts) (n', m', ts')
instance Show TypeRep where
  showsPrec _ (TypeRep# _ "[]" [t]) = showString "[" . showsPrec 0 t . showString "]"
  showsPrec d (TypeRep# _ "->" [a, b]) = showParen (d > 8) (showsPrec 9 a . showString " -> " . showsPrec 8 b)
  showsPrec _ (TypeRep# _ n@('(':',':r) (t:ts)) | length r == length ts =
    showString "(" . showsPrec 0 t . foldr (\u s -> showString "," . showsPrec 0 u . s) id ts . showString ")"
  showsPrec _ (TypeRep# _ n []) = showString n
  showsPrec d (TypeRep# _ n ts) = showParen (d > 9) (showString n . foldr (\t s -> showString " " . showsPrec 10 t . s) id ts)
cast :: (Typeable a, Typeable b) => a -> Maybe b
cast x = r where r = if typeRep# (proxyOf# (Just x)) == typeRep# (proxyOf# r) then Just (coerce# x) else Nothing

class (Typeable e, Show e) => Exception e where
  toException :: e -> SomeException
  toException = SomeException
  fromException :: SomeException -> Maybe e
  fromException (SomeException e) = cast e
  displayException :: e -> String
  displayException = show

data SomeException = forall e. Exception e => SomeException e
data ErrorCall = ErrorCall String
data ArithException = Overflow | Underflow | LossOfPrecision | DivideByZero | Denormal | RatioZeroDenominator
  deriving (Eq, Ord)
data ArrayException = IndexOutOfBounds String | UndefinedElement String deriving (Eq, Ord)
data PatternMatchFail = PatternMatchFail String
data IOException = IOError String | EndOfFile String | FileError String
data ExitCode = ExitSuccess | ExitFailure Int deriving (Eq, Ord, Show)
type IOError = IOException

instance Show SomeException where showsPrec d (SomeException e) = showsPrec d e
instance Show ErrorCall where showsPrec _ (ErrorCall s) = showString s
instance Eq ErrorCall where ErrorCall a == ErrorCall b = a == b
instance Show PatternMatchFail where showsPrec _ (PatternMatchFail s) = showString s
instance Show IOException where
  showsPrec _ (IOError s) = showString ("user error (" ++ s ++ ")")
  showsPrec _ (EndOfFile s) = showString ("Prelude." ++ s ++ ": end of file")
  showsPrec _ (FileError s) = showString s
isEOFError, isUserError, isDoesNotExistError :: IOError -> Bool
isDoesNotExistError (FileError _) = True
isDoesNotExistError _ = False
isEOFError (EndOfFile _) = True
isEOFError _ = False
isUserError (IOError _) = True
isUserError _ = False
deriving instance Eq IOException
instance Show ArrayException where
  showsPrec _ (IndexOutOfBounds s) = showString "array index out of range" . showString s
  showsPrec _ (UndefinedElement s) = showString "undefined array element" . showString s
instance Show ArithException where
  showsPrec _ DivideByZero = showString "divide by zero"
  showsPrec _ Overflow = showString "arithmetic overflow"
  showsPrec _ Underflow = showString "arithmetic underflow"
  showsPrec _ LossOfPrecision = showString "loss of precision"
  showsPrec _ Denormal = showString "denormal"
  showsPrec _ RatioZeroDenominator = showString "Ratio has zero denominator"
instance Exception SomeException where
  toException e = e
  fromException e = Just e
  displayException (SomeException e) = displayException e

instance Exception ErrorCall
instance Exception ArithException
instance Exception ArrayException
instance Exception PatternMatchFail
instance Exception IOException
instance Exception ExitCode

throw :: Exception e => e -> a
throw e = raise# (toException e)
error :: String -> a
error s = throw (ErrorCall s)
errorWithoutStackTrace :: String -> a
errorWithoutStackTrace = error
undefined :: a
undefined = error "Prelude.undefined"
patternFailed :: String -> a
patternFailed s = throw (PatternMatchFail s)
divZero :: a
divZero = throw DivideByZero
emptyList :: String -> a
emptyList name = error ("Prelude." ++ name ++ ": empty list")
unsupported# :: String -> a
unsupported# what = case writeAll True ("pcc: " ++ what ++ " is not supported yet\n") of !_ -> case exit# 70 of !_ -> undefined

-- Classes of values -------------------------------------------------------

class Eq a where
  (==), (/=) :: a -> a -> Bool
  x == y = not (x /= y)
  x /= y = not (x == y)

class Eq a => Ord a where
  compare :: a -> a -> Ordering
  (<), (<=), (>), (>=) :: a -> a -> Bool
  max, min :: a -> a -> a
  compare x y = if x == y then EQ else if x <= y then LT else GT
  x < y = case compare x y of { LT -> True; _ -> False }
  x <= y = case compare x y of { GT -> False; _ -> True }
  x > y = case compare x y of { GT -> True; _ -> False }
  x >= y = case compare x y of { LT -> False; _ -> True }
  max x y = if x <= y then y else x
  min x y = if x <= y then x else y

eq :: Eq a => a -> a -> Bool
eq = (==)
both :: Bool -> Bool -> Bool
both a b = if a then b else False
compareInt :: Int -> Int -> Ordering
compareInt a b = if lessInt a b then LT else if eqInt a b then EQ else GT
around :: (a -> b) -> (c -> d) -> (b -> c) -> a -> d
around before after f x = after (f (before x))
append :: [a] -> [a] -> [a]
append = (++)
thenCompare :: Ordering -> Ordering -> Ordering
thenCompare EQ b = b
thenCompare a _ = a
notLess :: Int -> Int -> Bool
notLess a b = leInt b a

instance Eq Int where { (==) = eqInt; (/=) = neInt }
instance Ord Int where
  compare = compareInt
  (<) = lessInt
  (<=) = leInt
  a > b = lessInt b a
  a >= b = leInt b a
instance Eq Char where { a == b = eqInt (ord a) (ord b); a /= b = neInt (ord a) (ord b) }
instance Ord Char where
  compare a b = compareInt (ord a) (ord b)
  a < b = lessInt (ord a) (ord b)
  a <= b = leInt (ord a) (ord b)
  a > b = lessInt (ord b) (ord a)
  a >= b = leInt (ord b) (ord a)
instance Eq Double where (==) = eqDouble
instance Ord Double where
  compare a b = if lessDouble a b then LT else if eqDouble a b then EQ else GT
  (<) = lessDouble
  (<=) = leDouble
  a > b = lessDouble b a
  a >= b = leDouble b a
instance Eq Float where a == b = eqDouble (coerce# a) (coerce# b)
instance Ord Float where
  compare a b = compare (float2Double a) (float2Double b)
  a <= b = leDouble (coerce# a) (coerce# b)
deriving instance Eq Bool
deriving instance Ord Bool
deriving instance Eq Ordering
deriving instance Ord Ordering
deriving instance Eq a => Eq (Maybe a)
deriving instance Ord a => Ord (Maybe a)
deriving instance (Eq a, Eq b) => Eq (Either a b)
deriving instance (Ord a, Ord b) => Ord (Either a b)
instance Eq () where _ == _ = True
instance Ord () where compare _ _ = EQ
instance Eq a => Eq [a] where
  [] == [] = True
  (x:xs) == (y:ys) = x == y && xs == ys
  _ == _ = False
instance Ord a => Ord [a] where
  compare [] [] = EQ
  compare [] _ = LT
  compare _ [] = GT
  compare (x:xs) (y:ys) = case compare x y of { EQ -> compare xs ys; other -> other }

comparing :: Ord b => (a -> b) -> a -> a -> Ordering
comparing f x y = compare (f x) (f y)
newtype Down a = Down { getDown :: a } deriving Eq
instance Ord a => Ord (Down a) where compare (Down a) (Down b) = compare b a
instance Show a => Show (Down a) where showsPrec d (Down a) = showParen (d > 10) (showString "Down " . showsPrec 11 a)

class Bounded a where minBound, maxBound :: a
instance Bounded Int where { minBound = -9223372036854775808; maxBound = 9223372036854775807 }
instance Bounded Char where { minBound = '\0'; maxBound = '\1114111' }
deriving instance Bounded Bool
deriving instance Bounded Ordering
instance Bounded () where { minBound = (); maxBound = () }
instance (Bounded a, Bounded b) => Bounded (a, b) where { minBound = (minBound, minBound); maxBound = (maxBound, maxBound) }

class Enum a where
  succ, pred :: a -> a
  toEnum :: Int -> a
  fromEnum :: a -> Int
  enumFrom :: a -> [a]
  enumFromThen, enumFromTo :: a -> a -> [a]
  enumFromThenTo :: a -> a -> a -> [a]
  succ x = toEnum (fromEnum x + 1)
  pred x = toEnum (fromEnum x - 1)
  enumFrom x = map toEnum (enumFrom (fromEnum x))
  enumFromThen x y = map toEnum (enumFromThen (fromEnum x) (fromEnum y))
  enumFromTo x y = map toEnum (enumFromTo (fromEnum x) (fromEnum y))
  enumFromThenTo x y z = map toEnum (enumFromThenTo (fromEnum x) (fromEnum y) (fromEnum z))

constant :: a -> Int
constant = coerce#
fromConstant :: Int -> a
fromConstant n = n `seq` coerce# n
validTag :: Int -> Int -> Bool
validTag n last = leInt 0 n && leInt n last
enumConstants :: Int -> Int -> [a]
enumConstants a b = if lessInt b a then [] else fromConstant a : enumConstants (plusInt a 1) b
enumThen :: Int -> Int -> Int -> [a]
enumThen a b c = map fromConstant (enumFromThenTo a b c)
indexConstants :: Int -> Int -> Int -> Int
indexConstants a b c = if leInt a c && leInt c b then minusInt c a else error "Ix.index: out of range"
badEnum, badSucc, badPred :: a
badEnum = error "toEnum: bad argument"
badSucc = error "succ: bad argument"
badPred = error "pred: bad argument"

instance Enum Int where
  succ n = if eqInt n maxBound then errorWithoutStackTrace "Prelude.Enum.succ{Int}: tried to take `succ' of maxBound" else plusInt n 1
  pred n = if eqInt n minBound then errorWithoutStackTrace "Prelude.Enum.pred{Int}: tried to take `pred' of minBound" else minusInt n 1
  toEnum n = n
  fromEnum n = n
  enumFrom n = enumFromTo n maxBound
  enumFromTo a b = if lessInt b a then [] else go a where go !n = n : (if eqInt n b then [] else go (plusInt n 1))
  enumFromThen a b = enumFromThenTo a b (if leInt a b then maxBound else minBound)
  enumFromThenTo a b c  -- No step may leave the range of Int.
    | leInt a b = if lessInt c b then (if lessInt c a then [] else [a]) else case minusInt b a of
        !step -> case minusInt c step of !last -> let up !n = if lessInt last n then [n] else n : up (plusInt n step) in a : up b
    | otherwise = if lessInt b c then (if lessInt a c then [] else [a]) else case minusInt b a of
        !step -> case minusInt c step of !last -> let down !n = if lessInt n last then [n] else n : down (plusInt n step) in a : down b
instance Enum Integer where
  succ n = n + 1
  pred n = n - 1
  toEnum = toInteger
  fromEnum = fromInteger
  enumFrom n = n `seq` (n : enumFrom (n + 1))
  enumFromTo a b = if a > b then [] else a : enumFromTo (a + 1) b
  enumFromThen a b = a : enumFromThen b (2 * b - a)
  enumFromThenTo a b c = go a where
    step = b - a
    go !n | step >= 0 = if n > c then [] else n : go (n + step)
          | otherwise = if n < c then [] else n : go (n + step)
instance Enum Char where
  toEnum = chr
  fromEnum = ord
  enumFrom c = enumFromTo c maxBound
  enumFromThen a b = enumFromThenTo a b (if b >= a then maxBound else minBound)
instance Enum Double where
  succ n = n + 1
  pred n = n - 1
  toEnum = doubleOfInt
  fromEnum = truncate
  enumFrom n = n : enumFrom (n + 1)
  enumFromTo a b = takeWhile (<= b + 0.5) (enumFrom a)
  enumFromThen a b = go 0 where go k = (a + k * (b - a)) : go (k + 1)
  enumFromThenTo a b c = takeWhile p (enumFromThen a b) where
    p x = if b >= a then x <= c + (b - a) / 2 else x >= c + (b - a) / 2
deriving instance Enum Bool
deriving instance Enum Ordering
instance Enum () where { toEnum _ = (); fromEnum _ = 0; enumFrom _ = [()]; enumFromTo _ _ = [()] }
'''
