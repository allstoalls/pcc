"""Text.Printf, with the parts that let another module format its own types."""
PRINTF = r'''
{-# LANGUAGE FlexibleInstances #-}
module Text.Printf (printf, hPrintf, PrintfType, HPrintfType, PrintfArg(..), FieldFormatter, FieldFormat(..), FormatAdjustment(..),
  FormatSign(..), vFmt, ModifierParser, FormatParse(..), formatString, formatChar, formatInt, formatInteger, formatRealFloat,
  errorBadFormat, errorShortFormat, errorMissingArgument, errorBadArgument, perror, IsChar(..)) where
import Pcc.Base
import Data.Int
import Data.Word
import Numeric (showEFloat, showFFloat, showFFloatAlt, showGFloat, showGFloatAlt, showIntAtBase)
import Numeric.Natural
data FormatAdjustment = LeftAdjust | ZeroPad
data FormatSign = SignPlus | SignSpace
data FieldFormat = FieldFormat { fmtWidth :: Maybe Int, fmtPrecision :: Maybe Int, fmtAdjust :: Maybe FormatAdjustment
  , fmtSign :: Maybe FormatSign, fmtAlternate :: Bool, fmtModifiers :: String, fmtChar :: Char }
data FormatParse = FormatParse { fpModifiers :: String, fpChar :: Char, fpRest :: String }
type FieldFormatter = FieldFormat -> ShowS
type ModifierParser = String -> FormatParse
type Argument = (ModifierParser, FieldFormatter)
class IsChar c where { toChar :: c -> Char; fromChar :: Char -> c }
instance IsChar Char where { toChar c = c; fromChar c = c }
class PrintfArg a where
  formatArg :: a -> FieldFormatter
  parseFormat :: a -> ModifierParser
  parseFormat _ (c:cs) = FormatParse "" c cs
  parseFormat _ "" = errorShortFormat
whole :: a -> ModifierParser
whole _ s = case s of
  'h':'h':r -> modified "hh" r
  'h':r -> modified "h" r
  'l':'l':r -> modified "ll" r
  'l':r -> modified "l" r
  'L':r -> modified "L" r
  _ -> parseFormat () s
  where modified name (c:r) = FormatParse name c r
        modified _ "" = errorShortFormat
minBound8, minBound16, minBound64 :: Integer
minBound8 = -128
minBound16 = -32768
minBound64 = -9223372036854775808
instance PrintfArg () where formatArg _ = errorBadArgument
instance PrintfArg Char where { formatArg = formatChar; parseFormat _ = whole (0 :: Int) }
instance IsChar c => PrintfArg [c] where formatArg = formatString
instance PrintfArg Int where { formatArg = formatInt; parseFormat = whole }
instance PrintfArg Int8 where { formatArg = formatInt; parseFormat = whole }
instance PrintfArg Int16 where { formatArg = formatInt; parseFormat = whole }
instance PrintfArg Int32 where { formatArg = formatInt; parseFormat = whole }
instance PrintfArg Int64 where { formatArg = formatInt; parseFormat = whole }
instance PrintfArg Word where { formatArg = formatInt; parseFormat = whole }
instance PrintfArg Word8 where { formatArg = formatInt; parseFormat = whole }
instance PrintfArg Word16 where { formatArg = formatInt; parseFormat = whole }
instance PrintfArg Word32 where { formatArg = formatInt; parseFormat = whole }
instance PrintfArg Word64 where { formatArg = formatInt; parseFormat = whole }
instance PrintfArg Integer where { formatArg = formatInteger; parseFormat _ = whole (0 :: Int) }
instance PrintfArg Natural where { formatArg = formatInteger . toInteger; parseFormat _ = whole (0 :: Int) }
instance PrintfArg Double where formatArg = formatRealFloat
instance PrintfArg Float where formatArg = formatRealFloat
class PrintfType r where collect :: String -> [Argument] -> r
instance IsChar c => PrintfType [c] where collect f as = map fromChar (format f (reverse as) "")
instance a ~ () => PrintfType (IO a) where collect f as = putStr (format f (reverse as) "")
instance (PrintfArg a, PrintfType r) => PrintfType (a -> r) where
  collect f as = \a -> collect f ((parseFormat a, formatArg a) : as)
class HPrintfType r where collectTo :: Handle -> String -> [Argument] -> r
instance a ~ () => HPrintfType (IO a) where collectTo h f as = hPutStr h (format f (reverse as) "")
instance (PrintfArg a, HPrintfType r) => HPrintfType (a -> r) where
  collectTo h f as = \a -> collectTo h f ((parseFormat a, formatArg a) : as)
printf :: PrintfType r => String -> r
printf f = collect f []
hPrintf :: HPrintfType r => Handle -> String -> r
hPrintf h f = collectTo h f []
-- The character that `v` stands for.
vFmt :: Char -> FieldFormat -> FieldFormat
vFmt c f = if fmtChar f == 'v' then f { fmtChar = c } else f
format :: String -> [Argument] -> ShowS
format "" [] = id
format "" _ = errorShortFormat
format ('%':'%':r) as = showChar '%' . format r as
format ('%':_) [] = errorMissingArgument
format ('%':r) as = field (flags r) as where
  flags s = case span (`elem` "-+ 0#") s of (fs, t) -> (fs, t)
  field (fs, s) as0 = case number s as0 of
    (width, s1, as1) -> case (case s1 of { '.':t -> case number t as1 of { (p, u, bs) -> (Just (maybe 0 id p), u, bs) }
                                         ; _ -> (Nothing, s1, as1) }) of
      (_, "", _) -> errorShortFormat
      (_, _, []) -> errorMissingArgument
      (precision, s2, (parse, make) : as2) -> case parse s2 of
        FormatParse mods c rest -> make (FieldFormat (fmap abs width) precision (adjustment fs width) (sign fs) ('#' `elem` fs) mods c)
          . format rest as2
  adjustment fs width | '-' `elem` fs || maybe False (< 0) width = Just LeftAdjust
                      | '0' `elem` fs = Just ZeroPad
                      | otherwise = Nothing
  sign fs | '+' `elem` fs = Just SignPlus
          | ' ' `elem` fs = Just SignSpace
          | otherwise = Nothing
format (c:r) as = showChar c . format r as
number :: String -> [Argument] -> (Maybe Int, String, [Argument])
number ('*':r) as = case as of
  [] -> errorMissingArgument
  (_, make) : rest -> (Just (read (make (FieldFormat Nothing Nothing Nothing Nothing False "" 'd') "")), r, rest)
number r as = case span isDigit r of { ("", _) -> (Nothing, r, as); (ds, t) -> (Just (read ds), t, as) }
adjusted :: FieldFormat -> (String, String) -> ShowS
adjusted f (before, body) = showString (case fmtAdjust f of
  Just LeftAdjust -> before ++ body ++ replicate fill ' '
  Just ZeroPad -> before ++ replicate fill '0' ++ body
  Nothing -> replicate fill ' ' ++ before ++ body)
  where fill = maybe 0 id (fmtWidth f) - length before - length body
signed :: FieldFormat -> (String, String) -> ShowS
signed f ("", body) = adjusted f (case fmtSign f of { Just SignPlus -> "+"; Just SignSpace -> " "; Nothing -> "" }, body)
signed f parts = adjusted f parts
formatChar :: Char -> FieldFormatter
formatChar x f = integral (Just 0) (toInteger (fromEnum x)) (vFmt 'c' f)
formatString :: IsChar c => [c] -> FieldFormatter
formatString x f = case fmtChar (vFmt 's' f) of
  's' -> adjusted f ("", map toChar (maybe x (`take` x) (fmtPrecision f)))
  c -> errorBadFormat c
-- A number below 0 shown without a sign is that of its type with the same bits.
limit :: FieldFormat -> Maybe Integer -> Maybe Integer
limit f m = case fmtModifiers f of
  "" -> m
  "hh" -> Just minBound8
  "h" -> Just minBound16
  mods | mods `elem` ["l", "ll", "L"] -> Just minBound64
  _ -> perror "unknown format modifier"
formatInt :: (Integral a, Bounded a) => a -> FieldFormatter
formatInt x f = integral (limit f (Just low)) (toInteger x) (if low == 0 then vFmt 'u' f else f)
  where low = toInteger (minBound `asTypeOf` x)
formatInteger :: Integer -> FieldFormatter
formatInteger x f = integral (limit f Nothing) x f
integral :: Maybe Integer -> Integer -> FieldFormatter
integral low x f0 = case fmtChar f of
  c | c `elem` "di" -> signed f (if x < 0 then "-" else "", atLeast (show (abs x)))
  'x' -> based 16 "0x" id
  'X' -> based 16 "0X" (map toUpper)
  'b' -> based 2 "0b" id
  'o' -> let s = digits 8 in adjusted f (if fmtAlternate f && x /= 0 && take 1 s /= "0" then "0" else "", s)
  'u' -> adjusted f ("", digits 10)
  'c' | x >= 0 && x <= 1114111 && null (fmtModifiers f) -> case fmtPrecision f of
          Nothing -> formatString [toEnum (fromInteger x) :: Char] f { fmtChar = 's' }
          _ -> perror "illegal char conversion"
      | otherwise -> perror "illegal char conversion"
  c -> errorBadFormat c
  where
    f = vFmt 'd' (case (fmtPrecision f0, fmtAdjust f0) of { (Just _, Just ZeroPad) -> f0 { fmtAdjust = Nothing }; _ -> f0 })
    based b before change = adjusted f (if fmtAlternate f && x /= 0 then before else "", change (digits b))
    digits :: Integer -> String
    digits b = atLeast (showIntAtBase b (\d -> "0123456789abcdef" !! d) unsigned "")
    unsigned = if x >= 0 then x else maybe errorBadArgument (\m -> if x < m * 2 then errorBadArgument else x - 2 * m) low
    atLeast s = case fmtPrecision f of
      Nothing -> s
      Just 0 | s == "0" -> ""
      Just p -> replicate (p - length s) '0' ++ s
formatRealFloat :: RealFloat a => a -> FieldFormatter
formatRealFloat x f = signed f (case shown of { '-':s -> ("-", s); s -> ("", s) }) where
  c = fmtChar (vFmt 'g' f)
  alternate = fmtAlternate f
  shown = case c of
    'e' -> showEFloat (fmtPrecision f) x ""
    'E' -> map toUpper (showEFloat (fmtPrecision f) x "")
    'f' -> fixed
    'F' -> map toUpper fixed
    'g' -> general
    'G' -> map toUpper general
    _ -> errorBadFormat c
  fixed = (if alternate then showFFloatAlt else showFFloat) (fmtPrecision f) x ""
  general = (if alternate then showGFloatAlt else showGFloat) (fmtPrecision f) x ""
perror :: String -> a
perror s = errorWithoutStackTrace ("printf: " ++ s)
errorBadFormat :: Char -> a
errorBadFormat c = perror ("bad formatting char " ++ show c)
errorShortFormat, errorMissingArgument, errorBadArgument :: a
errorShortFormat = perror "formatting string ended prematurely"
errorMissingArgument = perror "argument list ended prematurely"
errorBadArgument = perror "bad argument"
'''
