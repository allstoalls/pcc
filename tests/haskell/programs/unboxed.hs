{-# LANGUAGE MagicHash, UnboxedTuples, TypeOperators, GADTs, OverloadedLists, TypeFamilies #-}
module Main where
import GHC.Exts
import Data.Coerce
import Data.Monoid
import Data.Type.Equality
import qualified Data.List.NonEmpty as N

sumTo :: Int -> Int
sumTo (I# n) = I# (go 0# n) where
  go acc 0# = acc
  go acc k = go (acc +# k) (k -# 1#)

divide :: Int -> Int -> (# Int, Int #)
divide (I# a) (I# b) = case quotRemInt# a b of (# q, r #) -> (# I# q, I# r #)

newtype Age = Age Int deriving Show
newtype Wrap f a = Wrap (f a)

data Bits' = Bits' [Int] deriving Show
instance IsList Bits' where
  type Item Bits' = Int
  fromList = Bits' . reverse
  toList (Bits' xs) = xs

size :: Bits' -> String
size [] = "none"
size [x] = "one " ++ show x
size _ = "many"

main :: IO ()
main = do
  print (sumTo 1000, case divide 17 5 of (# q, r #) -> (q, r))
  print (C# (chr# (ord# 'a'# +# 2#)), isTrue# (3# ># 2#), D# (2.5## *## 2.0##), F# (plusFloat# 1.5# 2.0#))
  print (coerce (N.toList (Age 1 N.:| [Age 2])) :: [Int], coerce (3 :: Int) :: Age, getSum (foldMap coerce (Just (3 :: Int))) :: Int)
  print ((coerce (+ (1 :: Int)) :: Age -> Age) (Age 4), coerce (Wrap (Just (Age 7))) :: Maybe Int)
  print (castWith Refl 'c', sym Refl `castWith` 'd', (Refl :: Int :~: Int))
  print ([1, 2, 3] :: Bits', size [], size [5], size [5, 6], [1, 2] :: N.NonEmpty Int)
  print (sortWith negate (3 : 1 : 2 : [] :: [Int]), the "aaa", groupWith even (enumFromTo 1 (6 :: Int)))
