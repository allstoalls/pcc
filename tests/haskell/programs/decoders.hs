-- Constructors whose functions mention them keep nothing.
data Decoder a = Done a | Partial (Maybe Int -> Decoder a)
wait :: (Int -> Decoder a) -> Decoder a -> Decoder a
wait k end = let loop = Partial (\m -> case m of { Just 0 -> loop; Just n -> k n; Nothing -> end }) in loop
feed :: Decoder a -> [Maybe Int] -> Maybe a
feed (Done a) _ = Just a
feed (Partial k) (x : xs) = feed (k x) xs
feed _ [] = Nothing
data Counter = Counter { value :: Int, next :: Counter, add :: Int -> Counter }
counter :: Int -> Counter
counter n = c where c = Counter { value = n * n, next = counter (n + 1), add = \k -> if k == 0 then c else counter (n + k) }
main :: IO ()
main = do
  print (feed (wait (\a -> wait (\b -> Done (a + b)) (Done a)) (Done (-1))) (map Just [0, 0, 3, 0, 4]))
  print (feed (wait Done (Done 9)) [Just 0, Nothing], feed (wait Done (Done 9)) [Just 0])
  let c = counter 3
  print (value c, value (next c), value (add c 0), value (add (add c 0) 4), value (add (next c) 0))
