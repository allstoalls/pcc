"""Part of the base library: characters, showing and reading."""
TEXT = r'''
-- Characters and strings --------------------------------------------------

ord :: Char -> Int
ord c = c `seq` coerce# c
chr :: Int -> Char
chr n = if leInt 0 n && lessInt n 1114112 then coerce# n else error "Prelude.chr: bad argument"
unpack :: Text -> Int -> String
unpack t i = if leInt (textLength# t) i then [] else case byte# t i of
  !b | less# b 128 -> coerce# b : unpack t (plus# i 1)
     | less# b 224 -> coerce# (plus# (times# (and# b 31) 64) (low 1)) : unpack t (plus# i 2)
     | less# b 240 -> coerce# (plus# (times# (and# b 15) 4096) (plus# (times# (low 1) 64) (low 2))) : unpack t (plus# i 3)
     | otherwise -> coerce# (plus# (times# (and# b 7) 262144) (plus# (times# (low 1) 4096) (plus# (times# (low 2) 64) (low 3)))) : unpack t (plus# i 4)
  where low k = and# (byte# t (plus# i k)) 63
isBetween :: Char -> Char -> Char -> Bool
isBetween a b c = leInt (ord a) (ord c) && leInt (ord c) (ord b)
isDigit, isLower, isUpper, isAlpha, isLetter, isAlphaNum, isSpace, isPunctuation, isHexDigit, isOctDigit, isControl, isPrint, isAscii, isAsciiUpper, isAsciiLower, isSymbol :: Char -> Bool
isDigit = isBetween '0' '9'
isAsciiLower = isBetween 'a' 'z'
isAsciiUpper = isBetween 'A' 'Z'
isLower c = isBetween 'a' 'z' c || isBetween '\223' '\255' c && c /= '\247' || beyond c
isUpper c = isBetween 'A' 'Z' c || isBetween '\192' '\222' c && c /= '\215' || beyond c
isAlpha c = isLower c || isUpper c || c == '\170' || c == '\181' || c == '\186'
isLetter = isAlpha
isAlphaNum c = isDigit c || isAlpha c || c `elem` "\178\179\185\188\189\190"
isSpace c = c == ' ' || isBetween '\t' '\r' c || c == '\160'
isHexDigit c = isDigit c || isBetween 'a' 'f' c || isBetween 'A' 'F' c
isOctDigit = isBetween '0' '7'
isControl c = c < ' ' || isBetween '\DEL' '\159' c
isPrint c = not (isControl c) && c /= '\173' || beyond c
isAscii c = c < '\128'
isPunctuation c = c `elem` "!\"#%&'()*,-./:;?@[\\]_{}\161\167\171\182\183\187\191" || beyond c
isSymbol c = c `elem` "$+<=>^`|~\162\163\164\165\166\168\169\172\174\175\176\177\180\184\215\247" || beyond c
beyond :: Char -> Bool
beyond c = if c > '\255' then unsupported# "the class of a character beyond U+00FF" else False
toUpper, toLower :: Char -> Char
toUpper c = if isBetween 'a' 'z' c || isBetween '\224' '\254' c && c /= '\247' then coerce# (minusInt (ord c) 32) else c
toLower c = if isBetween 'A' 'Z' c || isBetween '\192' '\222' c && c /= '\215' then coerce# (plusInt (ord c) 32) else c
digitToInt :: Char -> Int
digitToInt c | isDigit c = ord c - 48
             | isBetween 'a' 'f' c = ord c - 87
             | isBetween 'A' 'F' c = ord c - 55
             | otherwise = error ("Char.digitToInt: not a digit " ++ show c)
intToDigit :: Int -> Char
intToDigit n | n >= 0 && n < 10 = chr (n + 48)
             | n >= 10 && n < 16 = chr (n + 87)
             | otherwise = error ("Char.intToDigit: not a digit " ++ show n)

class Show a where
  showsPrec :: Int -> a -> ShowS
  show :: a -> String
  showList :: [a] -> ShowS
  showsPrec _ x s = show x ++ s
  show x = showsPrec 0 x ""
  showList xs s = showListWith shows xs s
showListWith :: (a -> ShowS) -> [a] -> ShowS
showListWith _ [] s = "[]" ++ s
showListWith f (x:xs) s = '[' : f x (go xs) where
  go [] = ']' : s
  go (y:ys) = ',' : f y (go ys)
shows :: Show a => a -> ShowS
shows = showsPrec 0
showString :: String -> ShowS
showString = (++)
showChar :: Char -> ShowS
showChar = (:)
showParen :: Bool -> ShowS -> ShowS
showParen b p = if b then showChar '(' . p . showChar ')' else p
compose :: (b -> c) -> (a -> b) -> a -> c
compose = (.)
showInt :: Int -> ShowS
showInt n s = if lessInt n 0 then '-' : go n s else go (minusInt 0 n) s where
  go !m r = case minusInt 48 (remInt# m 10) of
    !d -> if lessInt (-10) m then coerce# d : r else go (quotInt# m 10) (coerce# d : r)
instance Show Int where showsPrec d n = showParen (lessInt n 0 && lessInt 6 d) (showInt n)
instance Show Integer where showsPrec d n = showParen (n < 0 && d > 6) (showString (showInteger n))
instance Show () where showsPrec _ _ = showString "()"
lex :: ReadS String
lex "" = [("", "")]
lex (c:s)
  | isSpace c = lex (dropWhile isSpace s)
  | c == '\'' = [('\'' : ch ++ "'", t) | (ch, '\'':t) <- lexLitChar s, ch /= "'"]
  | c == '"' = [('"' : str, t) | (str, t) <- lexString s]
  | c `elem` ",;()[]{}`" = [([c], s)]
  | isSym c = [(c : sym, t) | (sym, t) <- [span isSym s]]
  | isAlpha c || c == '_' = [(c : nam, t) | (nam, t) <- [span isIdChar s]]
  | c == '0', (x:h:_) <- s, x `elem` "xX", isHexDigit h = [span' isHexDigit [c, x] (drop 1 s)]
  | c == '0', (x:h:_) <- s, x `elem` "oO", isOctDigit h = [span' isOctDigit [c, x] (drop 1 s)]
  | isDigit c = [(c : ds ++ fe, t) | (ds, r) <- [span isDigit s], (fe, t) <- lexFracExp r]
  | otherwise = []
  where
    isSym ch = ch `elem` "!@#$%&*+./<=>?\\^|:-~"
    isIdChar ch = isAlphaNum ch || ch == '_' || ch == '\''
    span' p before r = case span p r of (a, b) -> (before ++ a, b)
    lexFracExp ('.':d:cs) | isDigit d = [('.' : ds ++ e, u) | (ds, t) <- [span isDigit (d : cs)], (e, u) <- lexExp t]
    lexFracExp r = lexExp r
    lexExp (e:r) | e `elem` "eE" = [(e : g : ds, u) | (g:t) <- [r], g `elem` "+-", (ds@(_:_), u) <- [span isDigit t]]
                                  ++ [(e : ds, t) | (ds@(_:_), t) <- [span isDigit r]] ++ [("", e : r) | not (starts r)]
    lexExp r = [("", r)]
    starts (g:d:_) | g `elem` "+-" = isDigit d
    starts (d:_) = isDigit d
    starts _ = False
    lexString ('"':r) = [("\"", r)]
    lexString ('\\':'&':r) = [('\\' : '&' : str, u) | (str, u) <- lexString r]
    lexString ('\\':g:r) | isSpace g = lexString (drop 1 (dropWhile isSpace r))
    lexString r = [(ch ++ str, u) | (ch, t) <- lexLitChar r, (str, u) <- lexString t]
lexLitChar :: ReadS String
lexLitChar s = [(take (length s - length t) s, t) | (_, t) <- readLitChar s]
readLitChar :: ReadS Char
readLitChar "" = []
readLitChar ('\\':s) = esc s where
  esc (c:r) | Just v <- lookup c (zip "abfnrtv\\\"'" "\a\b\f\n\r\t\v\\\"'") = [(v, r)]
            | c == '^', (d:t) <- r, d >= '@' && d <= '_' = [(chr (ord d - 64), t)]
            | c == 'x', (ds@(_:_), t) <- span isHexDigit r = [(chr (number 16 ds), t)]
            | c == 'o', (ds@(_:_), t) <- span isOctDigit r = [(chr (number 8 ds), t)]
  esc r@(c:_) | isDigit c, (ds, t) <- span isDigit r = [(chr (number 10 ds), t)]
              | isUpper c = take 1 [(chr n, drop (length name) r) | (n, name) <- names, isPrefixOf name r]
  esc _ = []
  number b = foldl' (\n d -> n * b + digitToInt d) 0
  names = (14, "SO") `seq` ((127, "DEL") : (32, "SP") : (1, "SOH") : [(i, name) | (i, name) <- zip [0 ..] controlNames, i /= 1])
readLitChar (c:s) = [(c, s)]
controlNames :: [String]
controlNames = ["NUL", "SOH", "STX", "ETX", "EOT", "ENQ", "ACK", "BEL", "BS", "HT", "LF", "VT", "FF", "CR", "SO", "SI",
  "DLE", "DC1", "DC2", "DC3", "DC4", "NAK", "SYN", "ETB", "CAN", "EM", "SUB", "ESC", "FS", "GS", "RS", "US"]
class Read a where
  readsPrec :: Int -> ReadS a
  readList :: ReadS [a]
  readList s = readBrackets s
  readPrec :: ReadPrec a
  readPrec = ReadPrec# readsPrec
  readsPrec = case readPrec of ReadPrec# f -> f
  readListPrec :: ReadPrec [a]
  readListPrec = ReadPrec# (\_ -> readList)
newtype ReadPrec a = ReadPrec# (Int -> ReadS a)
instance Functor ReadPrec where fmap f (ReadPrec# g) = ReadPrec# (\d s -> [(f a, r) | (a, r) <- g d s])
instance Applicative ReadPrec where { pure a = ReadPrec# (\_ s -> [(a, s)]); (<*>) = ap }
instance Monad ReadPrec where
  ReadPrec# g >>= k = ReadPrec# (\d s -> [p | (a, r) <- g d s, p <- case k a of ReadPrec# h -> h d r])
instance MonadFail ReadPrec where fail _ = ReadPrec# (\_ _ -> [])
instance Alternative ReadPrec where { empty = ReadPrec# (\_ _ -> []); ReadPrec# f <|> ReadPrec# g = ReadPrec# (\d s -> f d s ++ g d s) }
instance MonadPlus ReadPrec
prec :: Int -> ReadPrec a -> ReadPrec a
prec n (ReadPrec# f) = ReadPrec# (\d s -> if d <= n then f n s else [])
step, reset :: ReadPrec a -> ReadPrec a
step (ReadPrec# f) = ReadPrec# (\d -> f (d + 1))
reset (ReadPrec# f) = ReadPrec# (\_ -> f 0)
readBrackets :: Read a => ReadS [a]
readBrackets = readParen False (\r -> [pr | ("[", s) <- lex r, pr <- readl s]) where
  readl s = [([], t) | ("]", t) <- lex s] ++ [(x : xs, u) | (x, t) <- reads s, (xs, u) <- readl' t]
  readl' s = [([], t) | ("]", t) <- lex s] ++ [(x : xs, v) | (",", t) <- lex s, (x, u) <- reads t, (xs, v) <- readl' u]
readParen :: Bool -> ReadS a -> ReadS a
readParen b g = if b then mandatory else optional where
  optional r = g r ++ mandatory r
  mandatory r = [(x, u) | ("(", s) <- lex r, (x, t) <- optional s, (")", u) <- lex t]
reads :: Read a => ReadS a
reads = readsPrec 0
readEither :: Read a => String -> Either String a
readEither s = case [x | (x, t) <- reads s, ("", "") <- lex t] of
  [x] -> Right x
  [] -> Left "Prelude.read: no parse"
  _ -> Left "Prelude.read: ambiguous parse"
readMaybe :: Read a => String -> Maybe a
readMaybe s = either (const Nothing) Just (readEither s)
read :: Read a => String -> a
read s = either error id (readEither s)
readNumber :: Num a => (String -> [a]) -> Int -> ReadS a
readNumber convert d r = concat [part token t | (token, t) <- lex r] where
  part "-" t = [(negate n, u) | d <= 6, (s, u) <- lex t, n <- convert s]
  part "(" t = [(n, v) | (n, u) <- readNumber convert 0 t, (")", v) <- lex u]
  part s t = [(n, t) | n <- convert s]
wholeNumber :: Num a => String -> [a]
wholeNumber ('0':x:ds@(_:_)) | x `elem` "xX" = [fromInteger (inBase 16 ds)]
                             | x `elem` "oO" = [fromInteger (inBase 8 ds)]
wholeNumber s@(c:_) | all isDigit s = [fromInteger (integerFromText s)]
                    | isDigit c, [r] <- decimalNumber s, denominator r == 1 = [fromInteger (numerator r)]
wholeNumber _ = []
inBase :: Integer -> String -> Integer
inBase b = foldl' (\n d -> n * b + toInteger (digitToInt d)) 0
decimalNumber :: String -> [Rational]
decimalNumber s@(c:_) | isDigit c = case span isDigit s of
  (a, r) -> let (b, r') = case r of { '.':t -> span isDigit t; _ -> ("", r) }
                e = case r' of { _:'-':t -> negate (integerFromText t); _:'+':t -> integerFromText t; _:t -> integerFromText t; _ -> 0 }
                k = e - toInteger (length b)
                m = integerFromText (a ++ b)
            in [if k >= 0 then (m * 10 ^ k) :% 1 else m % 10 ^ negate k]
decimalNumber _ = []
realNumber :: Fractional a => String -> [a]
realNumber "NaN" = [fromRational 0 / fromRational 0]
realNumber "Infinity" = [fromRational 1 / fromRational 0]
realNumber s = map fromRational (decimalNumber s)
instance Read Int where readsPrec = readNumber wholeNumber
instance Read Integer where readsPrec = readNumber wholeNumber
instance Read Double where readsPrec = readNumber realNumber
instance Read Float where readsPrec = readNumber realNumber
instance Read Char where
  readsPrec _ = readParen False (\r -> [(c, t) | ('\'':s, t) <- lex r, (c, "'") <- readLitChar s])
  readList s = readParen False (\r -> [(l, t) | ('"':q, t) <- lex r, l <- body q]) s ++ readBrackets s where
    body "\"" = [""]
    body ('\\':'&':r) = body r
    body r = [c : cs | (c, t) <- readLitChar r, cs <- body t]
instance Read a => Read [a] where readsPrec _ = readList
instance Read () where readsPrec _ = readParen False (\r -> [((), t) | ("(", s) <- lex r, (")", t) <- lex s])
instance (Read a, Read b) => Read (a, b) where
  readsPrec _ = readParen False (\r -> [((a, b), w) | ("(", s) <- lex r, (a, t) <- reads s, (",", u) <- lex t, (b, v) <- reads u, (")", w) <- lex v])
instance (Read a, Read b, Read c) => Read (a, b, c) where
  readsPrec _ = readParen False (\r -> [((a, b, c), y) | ("(", s) <- lex r, (a, t) <- reads s, (",", u) <- lex t, (b, v) <- reads u,
    (",", w) <- lex v, (c, x) <- reads w, (")", y) <- lex x])
instance (Integral a, Read a) => Read (Ratio a) where
  readsPrec d = readParen (d > 7) (\r -> [(x % y, u) | (x, s) <- readsPrec 8 r, ("%", t) <- lex s, (y, u) <- readsPrec 8 t])
deriving instance Read Bool
deriving instance Read Ordering
deriving instance Read a => Read (Maybe a)
deriving instance (Read a, Read b) => Read (Either a b)
deriving instance Show Bool
deriving instance Show Ordering
deriving instance Show a => Show (Maybe a)
deriving instance (Show a, Show b) => Show (Either a b)
instance Show a => Show [a] where showsPrec _ = showList
showTuple :: [ShowS] -> ShowS
showTuple parts = showChar '(' . foldr1 (\s r -> s . showChar ',' . r) parts . showChar ')'
instance Show Char where
  showsPrec _ '\'' = showString "'\\''"
  showsPrec _ c = showChar '\'' . showLitChar c . showChar '\''
  showList cs = showChar '"' . go cs where
    go [] = showChar '"'
    go ('"':r) = showString "\\\"" . go r
    go ('\SO':'H':r) = showString "\\SO\\&H" . go r
    go (c:d:r) | c >= '\DEL' && isDigit d = showLitChar c . showString "\\&" . go (d:r)
    go (c:r) = showLitChar c . go r
showLitChar :: Char -> ShowS
showLitChar c
  | c > '\DEL' = showChar '\\' . showInt (ord c)
  | c == '\DEL' = showString "\\DEL"
  | c == '\\' = showString "\\\\"
  | c >= ' ' = showChar c
  | c >= '\a' && c <= '\r' = showChar '\\' . showChar ("abtnvfr" !! (ord c - 7))
  | otherwise = showChar '\\' . showString (["NUL", "SOH", "STX", "ETX", "EOT", "ENQ", "ACK", "a", "b", "t", "n", "v", "f", "r", "SO", "SI",
      "DLE", "DC1", "DC2", "DC3", "DC4", "NAK", "SYN", "ETB", "CAN", "EM", "SUB", "ESC", "FS", "GS", "RS", "US"] !! ord c)
instance Show Double where showsPrec d x = showParen (d > 6 && (x < 0 || isNegativeZero x)) (showString (showFloating x))
showFloating :: RealFloat a => a -> String
showFloating x
  | isNaN x = "NaN"
  | isInfinite x = if x < 0 then "-Infinity" else "Infinity"
  | x < 0 || isNegativeZero x = '-' : showFloating (negate x)
  | x == 0 = "0.0"
  | otherwise = case floatToDigits x of
      (ds, e) | e > 0 && e <= 7 -> let (a, b) = splitAt e (ds ++ replicate (e - length ds) 0) in digits a ++ "." ++ orZero (digits b)
              | e == 0 -> "0." ++ digits ds
              | otherwise -> digits (take 1 ds) ++ "." ++ orZero (digits (drop 1 ds)) ++ "e" ++ show (e - 1)
  where digits = map intToDigit
        orZero s = if null s then "0" else s
-- Few digits that read back as the same number. They are those that GHC shows, which are not always the shortest.
floatToDigits :: RealFloat a => a -> ([Int], Int)
floatToDigits x = scaled 0 r0 s0 up0 down0 where
  (m, e) = case decodeFloat x of (n, k) -> if k < least then (n `quot` 2 ^ (least - k), least) else (n, k)
  least = fst (floatRange x) - floatDigits x
  narrow = m == 2 ^ (floatDigits x - 1)
  (r0, s0, up0, down0)
    | e >= 0 = let b = 2 ^ e in if narrow then (m * b * 4, 4, b * 2, b) else (m * b * 2, 2, b, b)
    | narrow = (m * 4, 2 ^ (negate e + 1) * 2, 2, 1)
    | otherwise = (m * 2, 2 ^ negate e * 2, 1, 1)
  over r s up = r + up > s
  scaled :: Int -> Integer -> Integer -> Integer -> Integer -> ([Int], Int)
  scaled k r s up down
    | over r s up = scaled (k + 1) r (s * 10) up down
    | not (over (r * 10) s (up * 10)) = scaled (k - 1) (r * 10) s (up * 10) (down * 10)
    | otherwise = (generate r s up down, k)
  generate r s up down = case quotRem (r * 10) s of
    (d, r') -> let up' = up * 10
                   down' = down * 10
                   low = r' < down'
                   high = over r' s up'
               in case (low, high) of
                    (False, False) -> fromInteger d : generate r' s up' down'
                    (True, False) -> [fromInteger d]
                    (False, True) -> [fromInteger d + 1]
                    _ -> [if r' * 2 < s then fromInteger d else fromInteger d + 1]
'''
