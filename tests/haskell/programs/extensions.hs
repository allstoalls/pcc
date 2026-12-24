{-# LANGUAGE GADTs, KindSignatures, RankNTypes, MultiParamTypeClasses, FunctionalDependencies, FlexibleInstances, FlexibleContexts, RecordWildCards, NamedFieldPuns, MultiWayIf, ViewPatterns, PatternGuards, GeneralizedNewtypeDeriving, ExistentialQuantification, TypeApplications, ScopedTypeVariables, BangPatterns, DeriveFunctor, DeriveFoldable, DeriveTraversable #-}
module Main where
import Data.Kind (Type)
import Data.Foldable (toList, for_)
import Data.List (sortBy, sortOn)
import Data.Ord (comparing, Down(..))
import Data.Function (on)

data Expr :: Type -> Type where
  IntE  :: Int -> Expr Int
  BoolE :: Bool -> Expr Bool
  Add   :: Expr Int -> Expr Int -> Expr Int
  If    :: Expr Bool -> Expr a -> Expr a -> Expr a
  Less  :: Expr Int -> Expr Int -> Expr Bool

eval :: Expr a -> a
eval (IntE n) = n
eval (BoolE b) = b
eval (Add a b) = eval a + eval b
eval (If c t e) = if eval c then eval t else eval e
eval (Less a b) = eval a < eval b

class Container f a | f -> a where
  empty :: f
  insert :: a -> f -> f
  contents :: f -> [a]
newtype IntBag = IntBag [Int]
instance Container IntBag Int where
  empty = IntBag []
  insert x (IntBag xs) = IntBag (x : xs)
  contents (IntBag xs) = xs

data Showable = forall a. Show a => MkShowable a
instance Show Showable where show (MkShowable a) = show a

data Rose a = Rose { label :: a, kids :: [Rose a] } deriving (Show, Eq, Functor, Foldable, Traversable)

data Config = Config { name :: String, size :: !Int, flags :: [Bool] } deriving (Show, Eq, Ord)

summary :: Config -> String
summary Config{..} = name ++ ":" ++ show size ++ show (length flags)
rename :: String -> Config -> Config
rename new c@Config{name} = c { name = new ++ name }

applyAll :: (forall a. [a] -> [a]) -> ([Int], String) -> ([Int], String)
applyAll f (a, b) = (f a, f b)

classify :: Int -> String
classify n = if | n < 0 -> "negative" | n == 0 -> "zero" | n < 10, even n -> "small even" | otherwise -> "other"

firstWord :: String -> String
firstWord (words -> (w:_)) = w
firstWord _ = "none"

lookupBoth :: [(Int, Int)] -> Int -> Maybe Int
lookupBoth env k | Just a <- lookup k env, Just b <- lookup a env = Just (a * 100 + b)
                 | otherwise = Nothing

newtype Counter a = Counter { runCounter :: Int -> (a, Int) }
instance Functor Counter where fmap f (Counter g) = Counter (\n -> let (a, m) = g n in (f a, m))
instance Applicative Counter where
  pure a = Counter (\n -> (a, n))
  Counter f <*> Counter g = Counter (\n -> let { (h, m) = f n; (a, k) = g m } in (h a, k))
tick :: Counter Int
tick = Counter (\n -> (n, n + 1))

mean :: [Int] -> Int
mean = go 0 0 where
  go !s !n [] = s `div` n
  go s n (x:xs) = go (s + x) (n + 1) xs

infixl 6 |+|
data V2 = V2 Int Int deriving (Eq, Show)
(|+|) :: V2 -> V2 -> V2
V2 a b |+| V2 c d = V2 (a + c) (b + d)
data Op = Int :+: Int | Op :*: Op deriving (Show, Eq)
infixl 6 :+:
infixl 7 :*:

main :: IO ()
main = do
  print (eval (If (Less (IntE 3) (Add (IntE 1) (IntE 4))) (IntE 10) (IntE 20)))
  print (contents (insert 3 (insert 4 (empty :: IntBag))))
  print [MkShowable (1 :: Int), MkShowable "two", MkShowable (Just True)]
  let tree = Rose 1 [Rose 2 [Rose 4 []], Rose 3 []]
  print (fmap (+ 1) tree)
  print (sum tree, toList tree, maximum tree)
  print (runCounter (traverse (\x -> (,) x <$> tick) tree) 100)
  let c = Config { name = "c", size = 3, flags = [True, False] }
  putStrLn (summary c)
  print (rename "new-" c, c < rename "a" c)
  print (applyAll reverse ([1, 2, 3], "abc"))
  mapM_ (putStrLn . classify) [-1, 0, 4, 5]
  print (firstWord " hello world", firstWord "", lookupBoth [(1, 2), (2, 3)] 1, lookupBoth [(1, 2)] 1)
  print (mean [1 .. 9], V2 1 2 |+| V2 3 4 |+| V2 5 6)
  print ((1 :+: 2) :*: (3 :+: (-4)))
  print (sortBy (comparing Down) [3, 1, 2 :: Int], sortOn negate [3, 1, 2 :: Int], ((==) `on` (`mod` 10)) 12 (22 :: Int))
  for_ (zip [1 :: Int ..] "xy") $ \(i, ch) -> putStrLn (show i ++ [ch])
  print (read' @Int "x")
  where read' :: forall a. (Num a) => String -> a
        read' _ = 42
