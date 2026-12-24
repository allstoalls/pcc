module Main where

import qualified Data.List as L
import Data.Char (toUpper, isDigit)

data Shape = Circle Int | Rectangle { width, height :: Int } | Empty
  deriving (Eq, Ord, Show)

class HasArea a where
  area :: a -> Int
  area _ = 0
  describe :: a -> String
  describe x = "area " ++ show (area x)

instance HasArea Shape where
  area (Circle r) = 3 * r * r
  area r@Rectangle{} = width r * height r
  area Empty = 0

instance HasArea Int
instance HasArea a => HasArea [a] where
  area = sum . map area
instance (HasArea a, HasArea b) => HasArea (a, b) where
  area (a, b) = area a + area b
  describe p = "pair of " ++ describe (fst p) ++ " and " ++ describe (snd p)

data Color = Red | Green | Blue deriving (Eq, Ord, Show, Enum, Bounded)

data Tree a = Leaf | Node (Tree a) a (Tree a)

instance Functor Tree where
  fmap _ Leaf = Leaf
  fmap f (Node l x r) = Node (fmap f l) (f x) (fmap f r)
instance Foldable Tree where
  foldr _ z Leaf = z
  foldr f z (Node l x r) = foldr f (f x (foldr f z r)) l

insert :: Ord a => a -> Tree a -> Tree a
insert x Leaf = Node Leaf x Leaf
insert x t@(Node l y r)
  | x < y = Node (insert x l) y r
  | x > y = Node l y (insert x r)
  | otherwise = t

newtype Parser a = Parser { runParser :: String -> Maybe (a, String) }
instance Functor Parser where fmap f (Parser p) = Parser $ \s -> case p s of
                                Nothing -> Nothing
                                Just (a, r) -> Just (f a, r)
instance Applicative Parser where
  pure x = Parser $ \s -> Just (x, s)
  Parser f <*> Parser p = Parser $ \s -> case f s of
    Nothing -> Nothing
    Just (g, r) -> case p r of
      Nothing -> Nothing
      Just (a, r') -> Just (g a, r')
instance Monad Parser where
  Parser p >>= f = Parser $ \s -> case p s of
    Nothing -> Nothing
    Just (a, r) -> runParser (f a) r

satisfy :: (Char -> Bool) -> Parser Char
satisfy ok = Parser go where
  go (c:cs) | ok c = Just (c, cs)
  go _ = Nothing
orElse :: Parser a -> Parser a -> Parser a
orElse (Parser a) (Parser b) = Parser $ \s -> maybe (b s) Just (a s)
many1 :: Parser a -> Parser [a]
many1 p = do { x <- p; xs <- many1 p `orElse` pure []; return (x : xs) }
number :: Parser Int
number = read' <$> many1 (satisfy isDigit) where read' = foldl (\n c -> n * 10 + fromEnum c - 48) 0
expr, term, factor :: Parser Int
expr = do
  t <- term
  let loop acc = (do _ <- satisfy (== '+')
                     u <- term
                     loop (acc + u)) `orElse` (do { _ <- satisfy (== '-'); u <- term; loop (acc - u) }) `orElse` pure acc
  loop t
term = factor >>= loop where
  loop acc = (satisfy (== '*') >> factor >>= loop . (acc *)) `orElse` pure acc
factor = number `orElse` (satisfy (== '(') *> expr <* satisfy (== ')'))

main :: IO ()
main = do
  print [Circle 2, Rectangle 3 4, Empty]
  print (Rectangle { width = -1, height = 2 })
  putStrLn (describe (Circle 2, [Rectangle 3 4, Empty]))
  putStrLn (describe (5 :: Int))
  print [minBound .. maxBound :: Color]
  print (succ Red, fromEnum Blue, [Red ..], compare Red Blue, maximum [Green, Red])
  print (Circle 1 < Rectangle 0 0, L.sort [Empty, Circle 3, Rectangle 1 2, Circle 1])
  let t = foldr insert Leaf [5, 2, 8, 1, 9, 3 :: Int]
  print (sum t, product t, length t, maximum t, elem 8 t, foldr (:) [] (fmap (* 2) t))
  print (runParser expr "2*(3+4)-5*2rest")
  putStrLn (map toUpper "done")
  mapM_ print (zip3 [1 :: Int ..] "abc" [True, False, True])
