module Main where
import Data.List
import qualified Data.Maybe as M

primes :: [Int]
primes = sieve [2 ..] where sieve (p:xs) = p : sieve [x | x <- xs, x `mod` p /= 0]

fibs :: [Integer]
fibs = 0 : 1 : zipWith (+) fibs (tail fibs)

collatz :: Int -> Int
collatz n = go n 0 where
  go 1 acc = acc
  go m acc | even m = go (m `div` 2) (acc + 1)
           | otherwise = go (3 * m + 1) (acc + 1)

hanoi :: Int -> a -> a -> a -> [(a, a)]
hanoi 0 _ _ _ = []
hanoi n a b c = hanoi (n - 1) a c b ++ [(a, b)] ++ hanoi (n - 1) c b a

queens :: Int -> [[Int]]
queens n = go n where
  go 0 = [[]]
  go k = [q : qs | qs <- go (k - 1), q <- [1 .. n], safe q qs]
  safe q qs = and [q /= c && abs (q - c) /= d | (d, c) <- zip [1 ..] qs]

knot :: [(Int, Int)]
knot = let xs = [(i, if i == 0 then 1 else i * snd (xs !! (i - 1))) | i <- [0 .. 10]] in xs

main :: IO ()
main = do
  print (take 15 primes)
  print (takeWhile (< 100) fibs)
  print (fibs !! 200)
  print (maximumBy (\a b -> compare (snd a) (snd b)) [(n, collatz n) | n <- [1 .. 3000]])
  print (length (hanoi 10 'a' 'b' 'c'), take 5 (hanoi 4 'a' 'b' 'c'))
  print (length (queens 6), head (queens 8))
  print (last knot)
  print (fst (1 :: Int, undefined :: Int), length [undefined, undefined :: Int])
  print (let (a, b) = span (< 3) [1 .. 6 :: Int] in (b, a))
  print (words "  the quick  brown fox ", unwords ["a", "b"], lines "x\ny\n\nz", unlines ["p", "q"])
  print (sort "hello world", nub [3, 1, 3, 2, 1 :: Int], group (sort "mississippi"))
  print (foldl' (flip (:)) [] "abc", scanl (+) 0 [1, 2, 3 :: Int], iterate (* 2) 1 !! 40 :: Int)
  print (2 ^ 100 :: Integer, product [1 .. 25 :: Integer], (-7) `div` 2 :: Int, (-7) `mod` 2 :: Int, (-7) `quot` 2 :: Int, (-7) `rem` 2 :: Int)
  print (isPrefixOf "ab" "abc", isInfixOf "ss" "mississippi", intercalate ", " ["x", "y"], transpose ["abc", "de"])
  print (M.mapMaybe (\x -> if x > 2 then Just (x * x) else Nothing) [1 .. 5 :: Int], lookup 2 [(1, "a"), (2, "b")])
  print (partition even [1 .. 10 :: Int], splitAt 2 "hello", zipWith3 (\a b c -> a + b + c) [1] [2] [3 :: Int])
  print (subsequences [1, 2, 3 :: Int], take 4 (permutations [1, 2, 3 :: Int]))
  print (show (Just (-3 :: Int)), [Left 1, Right 'x' :: Either Int Char], (), "tab\t\"q\" \1234 \SOH")
