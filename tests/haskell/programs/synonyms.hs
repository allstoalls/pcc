{-# LANGUAGE PatternSynonyms, ViewPatterns, ScopedTypeVariables #-}
module Main where

-- A queue whose two ends can be seen as patterns.
data Queue a = Queue [a] [a]

emptyQueue :: Queue a
emptyQueue = Queue [] []

push :: a -> Queue a -> Queue a
push x (Queue f b) = Queue (x : f) b

snoc :: Queue a -> a -> Queue a
snoc (Queue f b) x = Queue f (x : b)

front :: Queue a -> Maybe (a, Queue a)
front (Queue [] []) = Nothing
front (Queue [] b) = front (Queue (reverse b) [])
front (Queue (x : f) b) = Just (x, Queue f b)

back :: Queue a -> Maybe (Queue a, a)
back (Queue [] []) = Nothing
back (Queue f []) = back (Queue [] (reverse f))
back (Queue f (x : b)) = Just (Queue f b, x)

infixr 5 :<|
infixl 5 :|>

pattern Empty :: Queue a
pattern Empty <- (front -> Nothing) where Empty = emptyQueue

pattern (:<|) :: a -> Queue a -> Queue a
pattern x :<| q <- (front -> Just (x, q)) where x :<| q = push x q

pattern (:|>) :: Queue a -> a -> Queue a
pattern q :|> x <- (back -> Just (q, x)) where
  q :|> x = snoc q x
{-# COMPLETE (:<|), Empty #-}
{-# COMPLETE (:|>), Empty #-}

toList :: Queue a -> [a]
toList Empty = []
toList (x :<| q) = x : toList q

ends (x :<| (_ :|> y)) = Just (x, y)
ends _ = Nothing

palindrome :: Eq a => Queue a -> Bool
palindrome (x :<| (q :|> y)) = x == y && palindrome q
palindrome _ = True

-- Without a signature, with literals and classes.
pattern Pair x y = (x, y)
pattern Zero = 0
pattern One = 1
pattern Head x <- x : _
pattern Two a b = [a, b]

fib Zero = Zero
fib One = One
fib n = fib (n - 1) + fib (n - 2)

pattern Even :: (Integral a) => a -> a
pattern Even h <- (half -> Just h) where Even h = 2 * h
half n = if even n then Just (n `div` 2) else Nothing

steps :: Integer -> Int
steps One = 0
steps (Even n) = 1 + steps n
steps n = 1 + steps (3 * n + 1)

lazily (Pair a _) = a

main :: IO ()
main = do
  let q = foldr (:<|) Empty [1 .. 5 :: Int] :|> 6 :|> 7
  print (toList q, ends q, ends (1 :<| Empty))
  print (map (palindrome . foldr (:<|) Empty) ["", "a", "abcba", "abca"])
  print (fib (10 :: Int), fib (20 :: Integer), Pair 'a' True)
  print ([x | Head x <- ["ab", "", "c"]], [a * b | Two a b <- [[2, 3], [1], [4, 5]]])
  print (map steps [1, 7, 27], Even (21 :: Int))
  print (lazily (Pair 'k' undefined))
  let Two p r = Two "l" "r" in putStrLn (p ++ r)
  let (half -> Just h) = 42 :: Int in print h
  print ((\ ~(half -> Just _) -> 'n') (error "not needed" :: Int))
  mapM_ (\v -> case v of { Pair One s -> putStrLn s; Pair n Empty' -> print n; _ -> pure () }) [(1, "one"), (2, ""), (3, "x")]

pattern Empty' = ""
