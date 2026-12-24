"""The functions of Data.List, Control.Monad and Data.Bits that few programs use, loaded when a program mentions one."""


def _zips(size):
    names = "abcdefg"[:size]
    lists, heads = " -> ".join(f"[{name}]" for name in names), " ".join(f"({name}:{name}s)" for name in names)
    rests, tuple_ = " ".join(name + "s" for name in names), ", ".join(names)
    result = f"""
zipWith{size} :: ({" -> ".join(names)} -> z) -> {lists} -> [z]
zipWith{size} make {heads} = make {" ".join(names)} : zipWith{size} make {rests}
zipWith{size} _{" _" * size} = []
unzip{size} :: [({tuple_})] -> ({", ".join(f"[{name}]" for name in names)})
unzip{size} = foldr (\\({tuple_}) ~({rests.replace(" ", ", ")}) -> ({", ".join(f"{name}:{name}s" for name in names)})) ({", ".join(["[]"] * size)})
"""
    return result if size == 4 else result + f"""
zip{size} :: {lists} -> [({tuple_})]
zip{size} = zipWith{size} ({"," * (size - 1)})
"""


LISTS = r'''
module Pcc.Lists where
liftM3 :: Monad m => (a -> b -> c -> r) -> m a -> m b -> m c -> m r
liftM3 f a b c = do { x <- a; y <- b; z <- c; return (f x y z) }
liftM4 :: Monad m => (a -> b -> c -> d -> r) -> m a -> m b -> m c -> m d -> m r
liftM4 f a b c d = do { x <- a; y <- b; z <- c; u <- d; return (f x y z u) }
liftM5 :: Monad m => (a -> b -> c -> d -> e -> r) -> m a -> m b -> m c -> m d -> m e -> m r
liftM5 f a b c d e = do { x <- a; y <- b; z <- c; u <- d; v <- e; return (f x y z u v) }
mapAndUnzipM :: Applicative m => (a -> m (b, c)) -> [a] -> m ([b], [c])
mapAndUnzipM f xs = unzip <$> traverse f xs
foldl1' :: (a -> a -> a) -> [a] -> a
foldl1' f (x:xs) = foldl' f x xs
foldl1' _ [] = errorWithoutStackTrace "Prelude.foldl1': empty list"
iterate' :: (a -> a) -> a -> [a]
iterate' f x = let x' = f x in x' `seq` (x : iterate' f x')
genericSplitAt :: Integral i => i -> [b] -> ([b], [b])
genericSplitAt n xs | n <= 0 = ([], xs)
genericSplitAt _ [] = ([], [])
genericSplitAt n (x:xs) = (x : a, b) where (a, b) = genericSplitAt (n - 1) xs
genericIndex :: Integral i => [a] -> i -> a
genericIndex (x:_) 0 = x
genericIndex (_:xs) n | n > 0 = genericIndex xs (n - 1)
                      | otherwise = errorWithoutStackTrace "List.genericIndex: negative index."
genericIndex _ _ = errorWithoutStackTrace "List.genericIndex: index too large."
''' + "".join(map(_zips, range(4, 8)))

BITS = r'''
module Pcc.Bits where
import Data.Bits (Bits(..), FiniteBits(..))
infixl 8 .>>., .<<., !>>., !<<.
infixl 6 .^.
(.^.) :: Bits a => a -> a -> a
(.^.) = xor
(.>>.), (.<<.), (!>>.), (!<<.) :: Bits a => a -> Int -> a
(.>>.) = shiftR
(.<<.) = shiftL
(!>>.) = unsafeShiftR
(!<<.) = unsafeShiftL
oneBits :: FiniteBits a => a
oneBits = complement zeroBits
bitDefault :: (Bits a, Num a) => Int -> a
bitDefault n = 1 `shiftL` n
testBitDefault :: (Bits a, Num a) => a -> Int -> Bool
testBitDefault x n = (x .&. bit n) /= 0
popCountDefault :: (Bits a, Num a) => a -> Int
popCountDefault = go 0 where go n w = if w == 0 then n else n `seq` go (n + 1) (w .&. (w - 1))
-- The same number in another type, if that type has it.
toIntegralSized :: (Integral a, Integral b, Bits a, Bits b) => a -> Maybe b
toIntegralSized x = if toInteger y == toInteger x then Just y else Nothing where y = fromIntegral x
newtype And a = And { getAnd :: a } deriving (Eq, Show, Read, Bounded, Enum, Bits, FiniteBits)
newtype Ior a = Ior { getIor :: a } deriving (Eq, Show, Read, Bounded, Enum, Bits, FiniteBits)
newtype Xor a = Xor { getXor :: a } deriving (Eq, Show, Read, Bounded, Enum, Bits, FiniteBits)
newtype Iff a = Iff { getIff :: a } deriving (Eq, Show, Read, Bounded, Enum, Bits, FiniteBits)
instance Bits a => Semigroup (And a) where And a <> And b = And (a .&. b)
instance FiniteBits a => Monoid (And a) where mempty = And oneBits
instance Bits a => Semigroup (Ior a) where Ior a <> Ior b = Ior (a .|. b)
instance Bits a => Monoid (Ior a) where mempty = Ior zeroBits
instance Bits a => Semigroup (Xor a) where Xor a <> Xor b = Xor (a `xor` b)
instance Bits a => Monoid (Xor a) where mempty = Xor zeroBits
instance FiniteBits a => Semigroup (Iff a) where Iff a <> Iff b = Iff (complement (a `xor` b))
instance FiniteBits a => Monoid (Iff a) where mempty = Iff oneBits
'''
