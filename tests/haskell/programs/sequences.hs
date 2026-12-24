{-# LANGUAGE PatternSynonyms, ViewPatterns #-}
module Main where
import qualified Data.Sequence as Seq
import Data.Sequence (Seq, pattern Empty, pattern (:<|), pattern (:|>), (<|), (|>), (><), viewl, ViewL(..))
import Data.Tree
import Data.Graph
import Data.Foldable

rotate :: Int -> Seq a -> Seq a
rotate n s = let (a, b) = Seq.splitAt n s in b >< a

palindrome :: Eq a => Seq a -> Bool
palindrome Empty = True
palindrome (_ :<| Empty) = True
palindrome (x :<| (m :|> y)) = x == y && palindrome m

josephus :: Int -> Int -> Int
josephus n k = go (Seq.fromList [1 .. n]) where
  go s = case viewl (rotate ((k - 1) `mod` Seq.length s) s) of
    x :< r | Seq.null r -> x
           | otherwise -> go r
    EmptyL -> 0

main :: IO ()
main = do
  let s = Seq.fromList [1 .. 10 :: Int]
  print (s, rotate 3 s, Seq.reverse s)
  print (Seq.index s 4, Seq.lookup 20 s, Seq.update 2 99 s, Seq.adjust (* 2) 0 s, sum s, length s)
  print (map (palindrome . Seq.fromList) ["racecar", "abca", "", "aa"], josephus 41 3)
  print (Seq.sort (Seq.fromList "sequence"), Seq.zip s (Seq.fromList "abc"), Seq.chunksOf 4 s, Seq.spanl (< 4) s)
  print ((,) <$> Seq.fromList [1, 2 :: Int] <*> Seq.fromList "xy", Seq.fromList [1, 2] >>= Seq.replicate 2 :: Seq Int)
  print (foldl' (|>) Seq.empty [1 .. 100 :: Int] == Seq.fromList [1 .. 100], Seq.foldlWithIndex (\a i x -> a + i * x) 0 s)
  print (Seq.elemIndexL 5 s, Seq.findIndexL (> 5) s, Seq.insertAt 2 0 s, Seq.deleteAt 0 s, Seq.tails (Seq.take 2 s))
  let t = unfoldTree (\n -> (n, [m | m <- [2 * n, 2 * n + 1], m < 12])) (1 :: Int)
  putStr (drawTree (fmap show t))
  print (levels t, flatten t, foldTree (\x xs -> x + sum xs) t, maximum t, length t)
  let (g, node, vertex) = graphFromEdges [("a", 'a', "bc"), ("b", 'b', "d"), ("c", 'c', "d"), ("d", 'd', ""), ("e", 'e', "ef"), ("f", 'f', "e")]
  print (map ((\(n, _, _) -> n) . node) (topSort (buildG (0, 3) [(0, 1), (0, 2), (1, 3), (2, 3)])), fmap (path g 0) (vertex 'd'), g)
  print (map flattenSCC (stronglyConnComp [(i, i, [i * 2 `mod` 7]) | i <- [0 .. 6 :: Int]]), map toList (components g), reachable g 1)
  print (dfs g [1], Data.Graph.edges (transposeG g), map toList (bcc (buildG (0, 4) [(0, 1), (1, 0), (1, 2), (2, 1), (2, 0), (0, 2), (3, 4), (4, 3)])))
