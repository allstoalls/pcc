{-# LANGUAGE DerivingStrategies, DeriveAnyClass, DerivingVia, GeneralizedNewtypeDeriving, DeriveTraversable, StandaloneDeriving #-}
module Main where
import Text.Read (readMaybe)
import Data.Monoid (Sum(..))
import Data.Char (isSpace)

data Shape = Circle Int | Rect { w :: Int, h :: Double } | Shape :+ Shape | Dot deriving (Show, Read, Eq)
infixl 6 :+

newtype Age = Age Int deriving newtype (Show, Num, Eq, Ord)
newtype Total = Total Int deriving (Semigroup, Monoid) via (Sum Int)
deriving stock instance Show Total

newtype State s a = State { run :: s -> (a, s) } deriving Functor
instance Applicative (State s) where
  pure a = State (\s -> (a, s))
  State f <*> State g = State (\s -> let { (h, t) = f s; (a, u) = g t } in (h a, u))
instance Monad (State s) where State m >>= k = State (\s -> let (a, t) = m s in run (k a) t)
class Monad m => MonadCounter m where next :: m Int
instance MonadCounter (State Int) where next = State (\n -> (n, n + 1))
newtype App a = App (State Int a) deriving newtype (Functor, Applicative, Monad, MonadCounter)
runApp :: App a -> a
runApp (App m) = fst (run m 10)

class Pretty a where
  pretty :: a -> String
  pretty _ = "default"
data Thing = Thing deriving anyclass Pretty

newtype Cont r a = Cont ((a -> r) -> r) deriving Functor
data Pair a = Pair a (Int, a) [Maybe a] deriving (Show, Functor, Foldable, Traversable)

main :: IO ()
main = do
  print (read "[1, 2,3]" :: [Int], read " ( -5 ) " :: Int, read "(3,\"a\\nb\")" :: (Int, String))
  print (readMaybe "12x" :: Maybe Int, readMaybe "2.5e3" :: Maybe Double, readMaybe "'q'" :: Maybe Char)
  print (read "[Circle 3,Rect {w = 4, h = 1.5},Dot :+ Circle (-2)]" :: [Shape])
  print (Rect { w = -1, h = 2 } :+ Dot, [Just (Age 3 + 4)])
  print (mconcat [Total 3, Total 4], runApp (do { a <- next; b <- next; return (a, b) }), pretty Thing)
  let p = Pair 1 (7, 2) [Just 3, Nothing]
  print (fmap (+ 1) p, sum p, traverse (\x -> if x > 0 then Just (show x) else Nothing) p)
  let Cont c = fmap (* 2) (Cont ($ 21)) in print (c show)
  print (map (read :: String -> Double) ["1", "0.1", "1e-3"], lex " hello world", (reads "7 rest" :: [(Int, String)]))
  print (3.14 :: Float, 0.1 + 0.2 :: Float, realToFrac (0.1 :: Float) :: Double, truncate (1e10 :: Float) :: Int, sqrt 2 :: Float)
  print (exp 1 :: Double, log 10 :: Double, sin 1 :: Double, atan2 1 2 :: Double, 2 ** 0.5 :: Double, logBase 2 1024 :: Double)
  print (floatDigits (1 :: Double), decodeFloat (1.5 :: Double), exponent (8 :: Double), significand (8 :: Double), scaleFloat 3 (1.5 :: Double))
  print (minBound :: Char, round (-2.5 :: Double) :: Integer, properFraction (-3.75 :: Double) :: (Int, Double))
