{-# LANGUAGE TypeFamilies, DataKinds, GADTs, KindSignatures, FlexibleContexts, FlexibleInstances, ScopedTypeVariables, RankNTypes, UndecidableInstances, StandaloneDeriving, MultiParamTypeClasses #-}
module Main where
import Data.Kind (Type)
import Data.List (sort)
import qualified Data.Char as C

-- A class with an associated type and a default.
class Container f where
  type Elem f
  type Elem f = Int
  empty :: f
  insert :: Elem f -> f -> f
  toL :: f -> [Elem f]

instance Container [a] where
  type Elem [a] = a
  empty = []
  insert = (:)
  toL = id

newtype Bag = Bag [Int] deriving Show
instance Container Bag where
  empty = Bag []
  insert x (Bag xs) = Bag (sort (x : xs))
  toL (Bag xs) = xs

newtype Text' = Text' String
instance Container Text' where
  type Elem Text' = Char
  empty = Text' ""
  insert c (Text' s) = Text' (C.toUpper c : s)
  toL (Text' s) = s

fill :: Container f => [Elem f] -> f
fill = foldr insert empty

total :: (Container f, Elem f ~ Int) => f -> Int
total = sum . toL

showAll :: (Container f, Show (Elem f)) => f -> String
showAll c = concatMap show (toL c)

convert :: (Container f, Container g, Elem f ~ Elem g) => f -> g
convert = fill . toL

-- Open and closed families.
type family Key a
type instance Key Int = Int
type instance Key (a, b) = (Key a, Key b)
type instance Key String = Char

class HasKey a where key :: a -> Key a
instance HasKey Int where key = (`mod` 10)
instance HasKey [Char] where key = head
instance (HasKey a, HasKey b) => HasKey (a, b) where key (a, b) = (key a, key b)

type family Result a where
  Result Int = Integer
  Result Bool = String
  Result a = [a]

class Widen a where widen :: a -> Result a
instance Widen Int where widen n = fromIntegral n * 10 ^ 20
instance Widen Bool where widen = show
instance Widen Char where widen c = [c, c]

-- Numbers as types.
data Nat = Z | S Nat
data Vec (n :: Nat) a where
  Nil :: Vec 'Z a
  (:>) :: a -> Vec n a -> Vec ('S n) a
infixr 5 :>

type family (m :: Nat) + (n :: Nat) :: Nat where
  'Z + n = n
  'S m + n = 'S (m + n)

append :: Vec m a -> Vec n a -> Vec (m + n) a
append Nil ys = ys
append (x :> xs) ys = x :> append xs ys

headV :: Vec ('S n) a -> a
headV (x :> _) = x

list :: Vec n a -> [a]
list Nil = []
list (x :> xs) = x : list xs

zipV :: (a -> b -> c) -> Vec n a -> Vec n b -> Vec n c
zipV _ Nil Nil = Nil
zipV f (a :> as) (b :> bs) = f a b :> zipV f as bs

-- A field whose type is a family, and an equality as evidence.
data Entry f = Entry { owner :: f, first' :: Elem f }

data Equal a b where Refl :: Equal a a
castWith :: Equal a b -> a -> b
castWith Refl x = x

same :: (a ~ b) => a -> b -> [a]
same x y = [x, y]

class Collection c where
  type Item c :: Type
  type Wrap c :: Type -> Type
  wrap :: c -> Wrap c (Item c)
instance Collection (Maybe a) where
  type Item (Maybe a) = a
  type Wrap (Maybe a) = Either String
  wrap = maybe (Left "none") Right

main :: IO ()
main = do
  print (fill [3, 1, 2 :: Int] :: Bag, total (fill [3, 1, 2] :: Bag), total [4, 5 :: Int])
  putStrLn (toL (fill "abc" :: Text') ++ showAll (fill [7, 8] :: Bag) ++ showAll "xy")
  print (convert (Bag [1, 2]) :: [Int], toL (convert "hello" :: Text'))
  print (key (123 :: Int, "word"), key ((5 :: Int, 17 :: Int), "x"))
  print (widen (3 :: Int), widen True, widen 'q')
  let v = 1 :> 2 :> Nil
      w = append v (3 :> Nil)
  print (list w, headV w, list (zipV (,) w (append (10 :> Nil) v)))
  print (first' (Entry (Bag [1]) 9) + 1, toL (owner (Entry "ab" 'c')))
  print (castWith Refl 'x', same 'a' 'b', wrap (Just 'j'), wrap (Nothing :: Maybe Int))
