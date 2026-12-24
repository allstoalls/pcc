{-# LANGUAGE DeriveDataTypeable, ScopedTypeVariables, RankNTypes #-}
module Main where
import Data.Data
import Data.Maybe
import Text.Read
import Control.Exception
import qualified Control.Category as C
import Control.Category ((>>>))
import Data.Foldable

data Tree a = Leaf | Node { left :: Tree a, value :: a, right :: Tree a } | a :+ Int deriving (Show, Eq, Data, Typeable)
data Color = Red | Green deriving (Show, Read, Eq, Data)

newtype Point = Point (Int, Int) deriving (Eq, Show)
instance Read Point where
  readPrec = parens $ prec 10 $ do
    Ident "Point" <- lexP
    p <- step readPrec
    return (Point p)
  readListPrec = readListPrecDefault

data Odd a = Odd a deriving Show
instance (Show a, Typeable a) => Exception (Odd a)

increase :: Data a => a -> a
increase = everywhere (\x -> case cast x of { Just (n :: Int) -> fromJust (cast (n + 1)); Nothing -> x })
everywhere :: (forall a. Data a => a -> a) -> (forall a. Data a => a -> a)
everywhere f x = f (gmapT (everywhere f) x)
size :: Data a => a -> Int
size x = 1 + sum (gmapQ size x)

main :: IO ()
main = do
  print (typeOf (Just [1 :: Int]), typeOf 'c', typeOf (1 :: Int, "x"), typeOf (maybe 'c' :: (Int -> Char) -> Maybe Int -> Char))
  print (typeRep (Proxy :: Proxy Either), typeOf (Leaf :: Tree Color), typeOf (Just (Left () :: Either () (IO Int))))
  print (cast 'x' :: Maybe Char, cast 'x' :: Maybe Int, eqT :: Maybe (Int :~: Int), isJust (gcast (Just 'c') :: Maybe (Maybe Int)))
  let t = Node (Node Leaf 1 Leaf) 2 (7 :+ 3) :: Tree Int
  print (increase t, size t, toConstr t, map toConstr [Leaf, 1 :+ 2 :: Tree Int])
  print (dataTypeOf t, constrFields (toConstr t), constrIndex (toConstr t), constrFixity (toConstr (1 :+ 2 :: Tree Int)))
  print (fromConstr (indexConstr (dataTypeOf Red) 2) :: Color, toConstr (3 :: Int), toConstr "ab", toConstr (Just 'c'))
  print (read " ( Point (3, 4))" :: Point, readMaybe "[Point (1,2),(Point (3,-4))]" :: Maybe [Point], readMaybe "Point" :: Maybe Point)
  r <- try (throwIO (Odd 'c')) :: IO (Either (Odd Int) ())
  print r `catch` \e -> print (e :: SomeException)
  r <- try (throwIO (Odd 'c')) :: IO (Either (Odd Char) ())
  print r
  print (((+ 1) >>> (* 2)) 5, (C.id C.. show) 3, foldr' (-) 0 [5, 3, 1], fold ["a", "b"])
