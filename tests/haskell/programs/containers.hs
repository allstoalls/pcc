{-# LANGUAGE TupleSections #-}
module Main where
import qualified Data.Map as M
import qualified Data.Map.Strict as MS
import qualified Data.Set as S
import qualified Data.IntMap as IM
import qualified Data.IntSet as IS
import Data.Foldable (toList, foldl')
import Data.Char (toLower, isAlpha)

frequency :: String -> M.Map Char Int
frequency = foldl' (\m c -> MS.insertWith (+) (toLower c) 1 m) M.empty . filter isAlpha

primes :: Int -> S.Set Int
primes n = go 2 (S.fromDistinctAscList (enumFromTo 2 n)) where
  go p s | p * p > n = s
         | p `S.member` s = go (p + 1) (s S.\\ S.fromDistinctAscList (enumFromThenTo (p * p) (p * p + p) n))
         | otherwise = go (p + 1) s

main :: IO ()
main = do
  let m = frequency "The quick brown fox jumps over the lazy dog, then the end."
  print m
  print (M.toDescList (M.filter (> 2) m), M.lookupMin m, M.lookupMax m, M.size m)
  print (M.foldrWithKey (\k v a -> (k, v) : take 3 a) (toList Nothing) m)
  let a = M.fromList (map (\i -> (i, show i)) (enumFromThenTo 1 3 (19 :: Int))) ; b = M.fromList (map (\i -> (i, i * i)) (enumFromTo 5 12))
  print (M.unionWith (++) a (M.map show b))
  print (M.intersectionWith (,) a b, a M.\\ b, M.partition (> 60) b)
  print (M.alter (fmap ('x' :)) 5 a M.! 5, M.findWithDefault "none" 4 a, M.lookupLE 8 a, M.lookupGT 19 a)
  print (M.elemAt 2 a, M.findIndex 7 a, M.splitLookup 9 b, M.valid (M.union a (M.map show b)))
  print (M.mapAccum (\s v -> (s + v, s)) 0 b, M.mapKeysWith (+) (`div` 3) b, fmap negate b)
  print (sum (primes 1000), S.size (primes 1000), S.toList (S.map (`mod` 7) (primes 50)))
  print (S.powerSet (S.fromList [1, 2, 3 :: Int]), S.partition even (S.fromList [1, 2, 3, 4 :: Int]), S.isSubsetOf (S.fromList [1]) (S.fromList [1, 2 :: Int]))
  print (read "fromList [(1,\"a\"),(2,\"b\")]" :: M.Map Int String, showsPrec 11 (S.fromList [1, 2 :: Int]) "")
  let im = IM.fromListWith (++) (map (\i -> (i * 7919 `mod` 1009 - 500, [i])) (enumFromTo 1 (40 :: Int)))
  print im
  print (IM.lookupMin im, IM.lookupMax im, IM.size im, IM.foldr ((+) . length) 0 im, IM.split 0 (IM.map length im))
  print (IM.unionWith (+) (IM.fromList [(-5, 1), (3, 2), (1000000, 3)]) (IM.fromList [(3, 10), (-6, 4)]), IM.lookupLT 3 (IM.fromList [(-5, 'a'), (3, 'b')]))
  let is = IS.fromList [5, -3, 64, 63, 62, 127, 128, -64, -65, 1000, 0, 1]
  print (is, IS.member 63 is, IS.member 65 is, IS.toList (IS.map (`div` 2) is), IS.size is)
  print (IS.split 63 is, IS.findMin is, IS.findMax is, IS.foldr (:) [] is, IS.unions [is, IS.fromList (enumFromTo 60 70)])
  print (IS.difference is (IS.fromList [62, 63, 64]), IS.intersection is (IS.fromList (enumFromTo (-64) 64)), IS.lookupGE 65 is, IS.lookupLT (-64) is)
  let big = foldl' (\s i -> MS.insertWith (+) (i * i `mod` 997) i s) M.empty (enumFromTo 1 (5000 :: Int))
  print (M.size big, M.foldl' (+) 0 big, M.valid big)
  print (M.foldMapWithKey (\k v -> [k + v]) (M.take 3 big), traverse (\v -> if v > 0 then Just v else Nothing) (M.take 2 big))
