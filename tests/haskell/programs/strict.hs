{-# LANGUAGE Strict #-}
module Main where
import Control.Exception
import Data.Maybe (isJust)

data Pair = Pair Int ~Int
data Row = Row { left :: Int, right :: ~Int }
newtype Wrapped = Wrapped Int

first x _ = x
lazily x ~_ = x
second (_, y) = y
wrapped (Wrapped _) = "wrapped"

nested :: Maybe Int -> Bool
nested (Just _) = True
nested ~other = isJust other

outside = undefined :: Int
(up, down) = (undefined, 2) :: (Int, Int)

average :: [Double] -> Double
average = go 0 0 where
  go total count [] = total / count
  go total count (x : xs) = go (total + x) (count + 1) xs

attempt :: String -> a -> IO ()
attempt name ~value = do
  r <- try (evaluate value)
  putStrLn (name ++ either (\e -> ": " ++ takeWhile (/= '\n') (show (e :: ErrorCall))) (const ": done") r)

main :: IO ()
main = do
  attempt "argument" (first 1 (error "used"))
  attempt "lazy argument" (lazily 1 (error "used"))
  attempt "inside of a pair" (second (error "used", 1))
  attempt "inside of Just" (nested (Just (error "used")))
  attempt "field" (Pair (error "used") 1)
  attempt "lazy field" (Pair 1 (error "used"))
  attempt "record" (left (Row 1 (error "used")))
  attempt "newtype" (wrapped (error "used"))
  attempt "local" (let x = error "used" in 1)
  attempt "lazy local" (let ~x = error "used" in 1)
  attempt "overloaded local" (let { x :: Num a => a; x = error "used" } in 1)
  attempt "local pair" (let (a, b) = error "used" in 1)
  attempt "part of a local pair" (let (a, b) = (error "used", 2) in b)
  attempt "local function" (let f y = error "used" in 1)
  attempt "where" (let g y = y where { z = error "used" } in g 1)
  attempt "case" (case error "used" of { x -> 1 })
  attempt "lazy case" (case error "used" of { ~x -> 1 })
  attempt "lambda" ((\x -> 1) (error "used"))
  attempt "comprehension" (length [1 | x <- [error "used", 2]])
  attempt "lazy comprehension" (length [1 | ~x <- [error "used", 2]])
  attempt "guard" (case 1 of { n | x <- error "used" -> n })
  attempt "module" down
  attempt "conditional" (if True then 1 else error "used")
  r <- try (do { x <- pure (error "used"); putStrLn "after"; pure () })
  putStrLn (either (\e -> "statement: " ++ takeWhile (/= '\n') (show (e :: ErrorCall))) (const "done") r)
  print (average [1 .. 1000], let { q = g 1; g u = if u > 3 then u else q0 + u; q0 = 5 } in q)
