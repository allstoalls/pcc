"""Modules that look at types and constructors while a program runs, and the ones that read by precedence."""

TYPEABLE = r'''
{-# LANGUAGE MagicHash, RankNTypes, ScopedTypeVariables, GADTs, TypeOperators #-}
module Data.Typeable (Typeable, TypeRep, TyCon, Proxy(..), (:~:)(..), typeOf, typeRep, cast, eqT, gcast, gcast1, gcast2,
  mkTyCon#, showsTypeRep, typeRepTyCon, typeRepArgs, splitTyConApp, tyConName, tyConModule, typeRepFingerprint#, rnfTypeRep, rnfTyCon,
  mkFunTy, funResultTy) where
import Prelude
import Pcc.Base
import Data.Type.Equality
import Data.Proxy
data TyCon = TyCon# String String deriving (Eq, Ord)
instance Show TyCon where showsPrec _ (TyCon# _ n) = showString n
typeRep :: forall proxy a. Typeable a => proxy a -> TypeRep
typeRep _ = typeRep# (Proxy :: Proxy a)
typeOf :: forall a. Typeable a => a -> TypeRep
typeOf _ = typeRep# (Proxy :: Proxy a)
eqT :: forall a b. (Typeable a, Typeable b) => Maybe (a :~: b)
eqT = if typeRep# (Proxy :: Proxy a) == typeRep# (Proxy :: Proxy b) then Just (coerce# (Refl :: a :~: a)) else Nothing
gcast :: forall a b c. (Typeable a, Typeable b) => c a -> Maybe (c b)
gcast x = if typeRep# (Proxy :: Proxy a) == typeRep# (Proxy :: Proxy b) then Just (coerce# x) else Nothing
gcast1 :: forall c t t' a. (Typeable t, Typeable t') => c (t a) -> Maybe (c (t' a))
gcast1 x = if typeRep# (Proxy :: Proxy t) == typeRep# (Proxy :: Proxy t') then Just (coerce# x) else Nothing
gcast2 :: forall c t t' a b. (Typeable t, Typeable t') => c (t a b) -> Maybe (c (t' a b))
gcast2 x = if typeRep# (Proxy :: Proxy t) == typeRep# (Proxy :: Proxy t') then Just (coerce# x) else Nothing
mkTyCon# :: String -> String -> TyCon
mkTyCon# = TyCon#
showsTypeRep :: TypeRep -> ShowS
showsTypeRep = shows
typeRepTyCon :: TypeRep -> TyCon
typeRepTyCon (TypeRep# m n _) = TyCon# m n
typeRepArgs :: TypeRep -> [TypeRep]
typeRepArgs (TypeRep# _ _ ts) = ts
splitTyConApp :: TypeRep -> (TyCon, [TypeRep])
splitTyConApp t = (typeRepTyCon t, typeRepArgs t)
tyConName, tyConModule :: TyCon -> String
tyConName (TyCon# _ n) = n
tyConModule (TyCon# m _) = m
typeRepFingerprint# :: TypeRep -> TypeRep
typeRepFingerprint# t = t
rnfTypeRep :: TypeRep -> ()
rnfTypeRep t = (t == t) `seq` ()
rnfTyCon :: TyCon -> ()
rnfTyCon t = (t == t) `seq` ()
mkFunTy :: TypeRep -> TypeRep -> TypeRep
mkFunTy a b = TypeRep# "" "->" [a, b]
funResultTy :: TypeRep -> TypeRep -> Maybe TypeRep
funResultTy (TypeRep# _ "->" [a, b]) c | a == c = Just b
funResultTy _ _ = Nothing
'''

# Representations with the type in their own type. A type is its constructor and arguments, without its kind.
REFLECTION = r'''
{-# LANGUAGE MagicHash, PatternSynonyms, ViewPatterns, GADTs, RankNTypes, ScopedTypeVariables, TypeOperators #-}
module Pcc.Reflection where
import Data.Proxy
import qualified Data.Typeable as T
import Data.Type.Equality
import qualified Pcc.Base as P
newtype TypeRep a = Typed# T.TypeRep
instance Eq (TypeRep a) where _ == _ = True
instance Ord (TypeRep a) where compare _ _ = EQ
instance Show (TypeRep a) where showsPrec d (Typed# r) = showsPrec d r
type SomeTypeRep = T.TypeRep
data Some# = forall a. Some# (TypeRep a)
pattern SomeTypeRep :: () => TypeRep a -> SomeTypeRep
pattern SomeTypeRep t <- (some# -> Some# t) where SomeTypeRep (Typed# r) = r
some# :: SomeTypeRep -> Some#
some# r = Some# (Typed# r)
typeRep :: forall a. T.Typeable a => TypeRep a
typeRep = Typed# (P.typeRep# (Proxy :: Proxy a))
typeOf :: T.Typeable a => a -> TypeRep a
typeOf _ = typeRep
someTypeRep :: T.Typeable a => proxy a -> SomeTypeRep
someTypeRep = T.typeRep
eqTypeRep :: forall a b. TypeRep a -> TypeRep b -> Maybe (a :~~: b)
eqTypeRep (Typed# a) (Typed# b) = if a == b then Just (P.coerce# (HRefl :: a :~~: a)) else Nothing
data Applied# t = forall f x. (t ~ f x) => Applied# (TypeRep f) (TypeRep x) | Not#
applied# :: TypeRep t -> Applied# t
applied# (Typed# (P.TypeRep# m n ts)) = case ts of
  [] -> Not#
  _ -> P.coerce# (Applied# (Typed# (P.TypeRep# m n (init ts)) :: TypeRep Maybe) (Typed# (last ts) :: TypeRep Int) :: Applied# (Maybe Int))
pattern App :: () => (t ~ f x) => TypeRep f -> TypeRep x -> TypeRep t
pattern App f x <- (applied# -> Applied# f x) where App f x = mkTrApp f x
constructor# :: TypeRep a -> Maybe T.TyCon
constructor# (Typed# r) = if null (T.typeRepArgs r) then Just (T.typeRepTyCon r) else Nothing
pattern Con :: T.TyCon -> TypeRep a
pattern Con c <- (constructor# -> Just c)
pattern Con' :: T.TyCon -> [SomeTypeRep] -> TypeRep a
pattern Con' c ks <- (fmap (\c -> (c, [])) . constructor# -> Just (c, ks))
data Function# t = forall a b. (t ~ (a -> b)) => Function# (TypeRep a) (TypeRep b) | NoFunction#
function# :: TypeRep t -> Function# t
function# (Typed# (P.TypeRep# _ "->" [a, b])) = P.coerce# (Function# (Typed# a :: TypeRep Int) (Typed# b :: TypeRep Int))
function# _ = NoFunction#
pattern Fun :: () => (t ~ (a -> b)) => TypeRep a -> TypeRep b -> TypeRep t
pattern Fun a b <- (function# -> Function# a b) where Fun (Typed# a) (Typed# b) = Typed# (T.mkFunTy a b)
typeRepTyCon :: TypeRep a -> T.TyCon
typeRepTyCon (Typed# r) = T.typeRepTyCon r
typeRepKind :: TypeRep a -> TypeRep k
typeRepKind _ = P.unsupported# "the kind of a type representation"
mkTrApp :: TypeRep f -> TypeRep x -> TypeRep (f x)
mkTrApp (Typed# (P.TypeRep# m n ts)) (Typed# x) = Typed# (P.TypeRep# m n (ts ++ [x]))
mkTrCon :: T.TyCon -> [SomeTypeRep] -> TypeRep a
mkTrCon c _ = Typed# (P.TypeRep# (T.tyConModule c) (T.tyConName c) [])
data Module = Module# String String deriving (Eq, Ord, Show)
type KindBndr = Int
data RuntimeRep = VecRep VecCount VecElem | TupleRep [RuntimeRep] | SumRep [RuntimeRep] | BoxedRep Levity | IntRep | Int8Rep | Int16Rep
  | Int32Rep | Int64Rep | WordRep | Word8Rep | Word16Rep | Word32Rep | Word64Rep | AddrRep | FloatRep | DoubleRep deriving (Eq, Show)
data Levity = Lifted | Unlifted deriving (Eq, Show)
data VecCount = Vec2 | Vec4 | Vec8 | Vec16 | Vec32 | Vec64 deriving (Eq, Show, Enum, Bounded)
data VecElem = Int8ElemRep | Int16ElemRep | Int32ElemRep | Int64ElemRep | Word8ElemRep | Word16ElemRep | Word32ElemRep | Word64ElemRep
  | FloatElemRep | DoubleElemRep deriving (Eq, Show, Enum, Bounded)
data TypeLitSort = TypeLitSymbol | TypeLitNat | TypeLitChar deriving (Eq, Show)
data KindRep = KindRepTyConApp T.TyCon [KindRep] | KindRepVar KindBndr | KindRepApp KindRep KindRep | KindRepFun KindRep KindRep
  | KindRepTYPE !RuntimeRep | KindRepTypeLit TypeLitSort String
tyConPackage :: T.TyCon -> String
tyConPackage _ = ""
tyConKindArgs :: T.TyCon -> Int
tyConKindArgs _ = 0
tyConKindRep :: T.TyCon -> KindRep
tyConKindRep _ = KindRepTYPE (BoxedRep Lifted)
mkTyCon :: String -> String -> String -> Int -> KindRep -> T.TyCon
mkTyCon _ m n _ _ = T.mkTyCon# m n
'''

DATA = r'''
{-# LANGUAGE MagicHash, RankNTypes, ScopedTypeVariables #-}
module Data.Data (module Data.Typeable, Data(..), Constr, ConstrRep(..), DataType, DataRep(..), Fixity(..), ConIndex, mkConstr,
  mkConstrTag, mkDataType, mkIntType, mkCharType, mkNoRepType, constrIndex, showConstr, readConstr, constrFields, constrFixity, constrType, constrRep, dataTypeName,
  dataTypeConstrs, dataTypeRep, indexConstr, maxConstrIndex, isAlgType, fromConstr, fromConstrB, fromConstrM, tyconUQname) where
import Prelude
import Data.Typeable
import Data.Functor.Identity
import Data.Functor.Const
import Data.Int
import Data.List.NonEmpty (NonEmpty(..))
import Data.Word
data Fixity = Prefix | Infix deriving (Eq, Show)
type ConIndex = Int
data ConstrRep = AlgConstr ConIndex | IntConstr Integer | FloatConstr Rational | CharConstr Char deriving (Eq, Show)
data DataRep = AlgRep [Constr] | IntRep | FloatRep | CharRep | NoRep deriving (Eq, Show)
data Constr = Constr# ConstrRep String [String] Fixity DataType
data DataType = DataType# String DataRep
instance Show Constr where showsPrec _ (Constr# _ n _ _ _) = showString n
instance Eq Constr where Constr# a _ _ _ _ == Constr# b _ _ _ _ = a == b
instance Show DataType where
  showsPrec d (DataType# n r) = showParen (d > 10) (showString "DataType {tycon = " . shows n . showString ", datarep = " . shows r . showString "}")
mkDataType :: String -> [Constr] -> DataType
mkDataType n cs = DataType# n (AlgRep cs)
mkIntType, mkCharType, mkNoRepType :: String -> DataType
mkIntType n = DataType# n IntRep
mkCharType n = DataType# n CharRep
mkNoRepType n = DataType# n NoRep
mkConstr :: DataType -> String -> [String] -> Fixity -> Constr
mkConstr t n fs f = Constr# (AlgConstr (head [i | (c, i) <- zip (dataTypeConstrs t) [1 ..], showConstr c == n])) n fs f t
mkConstrTag :: DataType -> String -> Int -> [String] -> Fixity -> Constr
mkConstrTag t n i fs f = Constr# (AlgConstr i) n fs f t
-- The type of a derived instance, by the names, fields and fixities of its constructors.
derivedType :: String -> [(String, [String], Bool)] -> DataType
derivedType n cs = t where
  t = DataType# n (AlgRep [Constr# (AlgConstr i) c fs (if infixed then Infix else Prefix) t | (i, (c, fs, infixed)) <- zip [1 ..] cs])
constrIndex :: Constr -> ConIndex
constrIndex c = case constrRep c of { AlgConstr i -> i; _ -> errorWithoutStackTrace ("Data.Data.constrIndex: " ++ show c) }
constrRep :: Constr -> ConstrRep
constrRep (Constr# r _ _ _ _) = r
showConstr :: Constr -> String
showConstr (Constr# _ n _ _ _) = n
readConstr :: DataType -> String -> Maybe Constr
readConstr t s = case [c | c <- dataTypeConstrs t, showConstr c == s] of { c:_ -> Just c; [] -> Nothing }
constrFields :: Constr -> [String]
constrFields (Constr# _ _ fs _ _) = fs
constrFixity :: Constr -> Fixity
constrFixity (Constr# _ _ _ f _) = f
constrType :: Constr -> DataType
constrType (Constr# _ _ _ _ t) = t
dataTypeName :: DataType -> String
dataTypeName (DataType# n _) = n
dataTypeRep :: DataType -> DataRep
dataTypeRep (DataType# _ r) = r
isAlgType :: DataType -> Bool
isAlgType t = case dataTypeRep t of { AlgRep _ -> True; _ -> False }
dataTypeConstrs :: DataType -> [Constr]
dataTypeConstrs t = case dataTypeRep t of
  AlgRep cs -> cs
  _ -> errorWithoutStackTrace ("Data.Data.dataTypeConstrs is not supported for " ++ dataTypeName t ++ ", as it is not an algebraic data type.")
indexConstr :: DataType -> ConIndex -> Constr
indexConstr t i = dataTypeConstrs t !! (i - 1)
maxConstrIndex :: DataType -> ConIndex
maxConstrIndex = length . dataTypeConstrs
tyconUQname :: String -> String
tyconUQname x = case dropWhile (/= '.') x of { [] -> x; _:r -> tyconUQname r }
newtype Qi# q a = Qi# { unQi# :: Int -> Maybe q -> Maybe q }
newtype Qr# r a = Qr# { unQr# :: r -> r }
class Typeable a => Data a where
  gfoldl :: (forall d b. Data d => c (d -> b) -> d -> c b) -> (forall g. g -> c g) -> a -> c a
  gfoldl _ z x = z x
  gunfold :: (forall b r. Data b => c (b -> r) -> c r) -> (forall r. r -> c r) -> Constr -> c a
  toConstr :: a -> Constr
  dataTypeOf :: a -> DataType
  dataCast1 :: Typeable t => (forall d. Data d => c (t d)) -> Maybe (c a)
  dataCast1 _ = Nothing
  dataCast2 :: Typeable t => (forall d e. (Data d, Data e) => c (t d e)) -> Maybe (c a)
  dataCast2 _ = Nothing
  gmapT :: (forall b. Data b => b -> b) -> a -> a
  gmapT f x = runIdentity (gfoldl (\(Identity c) y -> Identity (c (f y))) Identity x)
  gmapQl :: (r -> r' -> r) -> r -> (forall d. Data d => d -> r') -> a -> r
  gmapQl o r f x = getConst (gfoldl (\c y -> Const (getConst c `o` f y)) (\_ -> Const r) x)
  gmapQr :: forall r r'. (r' -> r -> r) -> r -> (forall d. Data d => d -> r') -> a -> r
  gmapQr o r0 f x0 = unQr# (gfoldl (\(Qr# c) x -> Qr# (\r -> c (f x `o` r))) (\_ -> Qr# id) x0) r0
  gmapQ :: (forall d. Data d => d -> u) -> a -> [u]
  gmapQ f = gmapQr (:) [] f
  gmapQi :: forall u. Int -> (forall d. Data d => d -> u) -> a -> u
  gmapQi i f x = gmapQ f x !! i
  gmapM :: forall m. Monad m => (forall d. Data d => d -> m d) -> a -> m a
  gmapM f = gfoldl (\c x -> do { c' <- c; x' <- f x; return (c' x') }) return
fromConstr :: Data a => Constr -> a
fromConstr = fromConstrB (errorWithoutStackTrace "Data.Data.fromConstr")
fromConstrB :: Data a => (forall d. Data d => d) -> Constr -> a
fromConstrB f = runIdentity . gunfold (\c -> Identity (runIdentity c f)) Identity
fromConstrM :: forall m a. (Monad m, Data a) => (forall d. Data d => m d) -> Constr -> m a
fromConstrM f = gunfold (\c -> do { c' <- c; b <- f; return (c' b) }) return
intLike# :: Integral a => String -> a -> Constr
intLike# n i = Constr# (IntConstr (toInteger i)) (show (toInteger i)) [] Prefix (mkIntType n)
wrongConstr :: Constr -> a
wrongConstr c = errorWithoutStackTrace ("Data.Data.gunfold: Constructor " ++ show c ++ " is not of the expected type.")
instance Data Char where
  toConstr c = Constr# (CharConstr c) (show c) [] Prefix (mkCharType "Prelude.Char")
  gunfold _ z c = case constrRep c of { CharConstr x -> z x; _ -> wrongConstr c }
  dataTypeOf _ = mkCharType "Prelude.Char"
instance Data Double where
  toConstr x = Constr# (FloatConstr (toRational x)) (show x) [] Prefix (DataType# "Prelude.Double" FloatRep)
  gunfold _ z c = case constrRep c of { FloatConstr x -> z (fromRational x); IntConstr i -> z (fromInteger i); _ -> wrongConstr c }
  dataTypeOf _ = DataType# "Prelude.Double" FloatRep
deriving instance Data a => Data (NonEmpty a)
deriving instance Data ()
deriving instance Data Bool
deriving instance Data Ordering
instance Data a => Data [a] where
  gfoldl _ z [] = z []
  gfoldl k z (x : xs) = (z (:) `k` x) `k` xs
  toConstr xs = indexConstr listType# (if null xs then 1 else 2)
  gunfold k z c = if constrIndex c == 1 then z [] else k (k (z (:)))
  dataTypeOf _ = listType#
  dataCast1 f = gcast1 f
listType# :: DataType
listType# = derivedType "Prelude.[]" [("[]", [], False), ("(:)", [], True)]
instance Data a => Data (Maybe a) where
  gfoldl _ z Nothing = z Nothing
  gfoldl k z (Just x) = z Just `k` x
  toConstr x = indexConstr maybeType# (maybe 1 (const 2) x)
  gunfold k z c = if constrIndex c == 1 then z Nothing else k (z Just)
  dataTypeOf _ = maybeType#
  dataCast1 f = gcast1 f
maybeType# :: DataType
maybeType# = derivedType "Prelude.Maybe" [("Nothing", [], False), ("Just", [], False)]
instance (Data a, Data b) => Data (Either a b) where
  gfoldl k z (Left x) = z Left `k` x
  gfoldl k z (Right x) = z Right `k` x
  toConstr x = indexConstr eitherType# (either (const 1) (const 2) x)
  gunfold k z c = if constrIndex c == 1 then k (z Left) else k (z Right)
  dataTypeOf _ = eitherType#
  dataCast2 f = gcast2 f
eitherType# :: DataType
eitherType# = derivedType "Prelude.Either" [("Left", [], False), ("Right", [], False)]
instance (Data a, Data b) => Data (a, b) where
  gfoldl k z (a, b) = (z (,) `k` a) `k` b
  toConstr _ = indexConstr pairType# 1
  gunfold k z _ = k (k (z (,)))
  dataTypeOf _ = pairType#
  dataCast2 f = gcast2 f
pairType# :: DataType
pairType# = derivedType "GHC.Tuple.(,)" [("(,)", [], False)]
instance (Data a, Data b, Data c) => Data (a, b, c) where
  gfoldl k z (a, b, c) = ((z (,,) `k` a) `k` b) `k` c
  toConstr _ = indexConstr tripleType# 1
  gunfold k z _ = k (k (k (z (,,))))
  dataTypeOf _ = tripleType#
tripleType# :: DataType
tripleType# = derivedType "GHC.Tuple.(,,)" [("(,,)", [], False)]
''' + "".join(f'''instance Data {name.rpartition(".")[2]} where
  toConstr = intLike# "{name}"
  gunfold _ z c = case constrRep c of {{ IntConstr i -> z (fromInteger i); _ -> wrongConstr c }}
  dataTypeOf _ = mkIntType "{name}"
''' for name in ("Prelude.Int", "Prelude.Integer", "Prelude.Word",
                 *(f"{kind}{size}" for kind in ("Int", "Word") for size in (8, 16, 32, 64))))

READ_PREC = r'''
{-# LANGUAGE MagicHash #-}
module Text.ParserCombinators.ReadPrec (ReadPrec, Prec, minPrec, prec, step, reset, get, look, (+++), (<++), pfail, choice,
  readPrec_to_S, readS_to_Prec) where
import Prelude
import Pcc.Base
type Prec = Int
minPrec :: Prec
minPrec = 0
get :: ReadPrec Char
get = ReadPrec# (\_ s -> case s of { c:r -> [(c, r)]; [] -> [] })
look :: ReadPrec String
look = ReadPrec# (\_ s -> [(s, s)])
infixr 5 +++, <++
(+++), (<++) :: ReadPrec a -> ReadPrec a -> ReadPrec a
(+++) = (<|>)
ReadPrec# f <++ ReadPrec# g = ReadPrec# (\d s -> case f d s of { [] -> g d s; r -> r })
pfail :: ReadPrec a
pfail = empty
choice :: [ReadPrec a] -> ReadPrec a
choice = foldr (+++) pfail
readPrec_to_S :: ReadPrec a -> Int -> ReadS a
readPrec_to_S (ReadPrec# f) = f
readS_to_Prec :: (Int -> ReadS a) -> ReadPrec a
readS_to_Prec = ReadPrec#
'''

READ = r'''
{-# LANGUAGE MagicHash #-}
module Text.Read (Read(..), ReadS, reads, read, readParen, lex, readMaybe, readEither, module Text.ParserCombinators.ReadPrec,
  Lexeme(..), Number#, lexP, expectP, parens, readListDefault, readListPrecDefault) where
import Prelude
import Pcc.Base hiding (IOErrorType(..))
import Text.ParserCombinators.ReadPrec
newtype Number# = Number# String deriving (Eq, Show)
data Lexeme = Char Char | String String | Punc String | Ident String | Symbol String | Number Number# | EOF deriving (Eq, Show)
lexP :: ReadPrec Lexeme
lexP = ReadPrec# (\_ s -> [(lexeme t, r) | (t, r) <- lex s]) where
  lexeme "" = EOF
  lexeme t@(c:_)
    | c == '"' = String (read t)
    | c == '\'' = Char (read t)
    | isDigit c = Number (Number# t)
    | isAlpha c || c == '_' = Ident t
    | t `elem` [",", ";", "(", ")", "[", "]", "{", "}", "`", "..", "::", "=", "\\", "|", "<-", "->", "@", "~", "=>"] = Punc t
    | otherwise = Symbol t
expectP :: Lexeme -> ReadPrec ()
expectP l = lexP >>= \t -> if t == l then return () else pfail
parens :: ReadPrec a -> ReadPrec a
parens p = optional where
  optional = p +++ mandatory
  mandatory = do { Punc "(" <- lexP; x <- reset optional; Punc ")" <- lexP; return x }
readListDefault :: Read a => ReadS [a]
readListDefault = readPrec_to_S readListPrec 0
readListPrecDefault :: Read a => ReadPrec [a]
readListPrecDefault = ReadPrec# (\_ s -> readBrackets s)
'''

CATEGORY = r'''
module Control.Category where
import Prelude hiding (id, (.))
import qualified Prelude as P
infixr 9 .
infixr 1 >>>, <<<
class Category cat where
  id :: cat a a
  (.) :: cat b c -> cat a b -> cat a c
instance Category (->) where { id = P.id; (.) = (P..) }
(<<<) :: Category cat => cat b c -> cat a b -> cat a c
(<<<) = (.)
(>>>) :: Category cat => cat a b -> cat b c -> cat a c
f >>> g = g . f
'''
