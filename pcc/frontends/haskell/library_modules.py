"""Which names of the base library each module shows. `T(..)` stands for a type with its parts."""

EXPORTS = {
    "Prelude": """Eq(..) Ord(..) Enum(..) Bounded(..) Num(..) Real(..) Integral(..) Fractional(..) Floating(..) RealFrac(..)
        RealFloat(..) Show(..) Read(..) Functor(fmap,<$) Applicative(..) Monad(..) MonadFail(..) Semigroup(<>)
        Monoid(..) Foldable(foldMap,foldr,foldl,foldl',foldr1,foldl1,null,length,elem,sum,product,maximum,minimum)
        Traversable(..) Bool(..) Ordering(..) Maybe(..) Either(..) Int Integer Double Float Char String FilePath ShowS ReadS
        Rational IO IOError
        id const . flip $ $! seq asTypeOf until otherwise && || not maybe either fst snd curry uncurry error
        errorWithoutStackTrace undefined subtract even odd gcd lcm ^ ^^ fromIntegral realToFrac shows showString showChar
        showParen <$> =<< mapM_ sequence_ and or any all concat concatMap notElem map ++ filter head last tail init !!
        reverse scanl scanr scanl1 scanr1 iterate repeat replicate cycle take drop splitAt takeWhile dropWhile span break
        lookup zip zip3 zipWith zipWith3 unzip unzip3 lines words unlines unwords putStr putStrLn putChar print ioError
        userError reads read lex readParen getChar getLine getContents interact readLn readIO readFile writeFile appendFile""",
    "Data.List": """map ++ filter head last tail init uncons unsnoc singleton null length !! !? reverse foldl foldl' foldl1 foldr foldr1
        and or any all sum product concat concatMap maximum minimum scanl scanl' scanl1 scanr scanr1 mapAccumL mapAccumR
        iterate repeat replicate cycle unfoldr take drop splitAt takeWhile dropWhile dropWhileEnd span break stripPrefix
        group inits tails isPrefixOf isSuffixOf isInfixOf isSubsequenceOf elem notElem lookup find partition elemIndex
        elemIndices findIndex findIndices zip zip3 zip4 zipWith zipWith3 unzip unzip3 lines words unlines unwords nub delete
        \\\\ union intersect sort sortOn sortBy insert insertBy nubBy deleteBy groupBy intersperse intercalate transpose
        subsequences permutations maximumBy minimumBy genericLength genericTake genericDrop genericReplicate""",
    "Data.Char": """Char ord chr isDigit isLower isUpper isAlpha isLetter isAlphaNum isSpace isPunctuation isHexDigit isOctDigit
        isControl isPrint isAscii isAsciiUpper isAsciiLower isSymbol toUpper toLower digitToInt intToDigit showLitChar lexLitChar readLitChar""",
    "Data.Maybe": "Maybe(..) maybe fromMaybe fromJust isJust isNothing catMaybes mapMaybe listToMaybe maybeToList",
    "Data.Either": "Either(..) either lefts rights partitionEithers isLeft isRight fromLeft fromRight",
    "Data.Function": "id const . flip $ & on fix",
    "Data.Functor": "Functor(..) <$> <&> $> void",
    "Data.Ord": "Ord(..) Ordering(..) comparing Down(..)",
    "Data.Tuple": "fst snd curry uncurry swap",
    "Data.Bool": "Bool(..) && || not otherwise bool",
    "Data.Foldable": """Foldable(..) for_ traverse_ forM_ mapM_ sequenceA_ sequence_ foldM and or any all concat concatMap
        maximumBy minimumBy notElem find fold asum msum""",
    "Data.Traversable": "Traversable(..) for forM mapAccumL mapAccumR",
    "Data.Semigroup": "Semigroup(..) Min(..) Max(..) Sum(..) Product(..) All(..) Any(..) Dual(..) Endo(..)",
    "Data.Monoid": "Monoid(..) <> Sum(..) Product(..) First(..) Last(..) All(..) Any(..) Dual(..) Endo(..)",
    "Data.Functor.Identity": "Identity(..)",
    "Data.Functor.Const": "Const(..)",
    "Data.Bifunctor": "Bifunctor(..)",
    "Control.Arrow": "first second &&& ***",
    "Data.Bits": "Bits(..) FiniteBits(..) unsafeShiftL unsafeShiftR",
    "Data.String": "String IsString(..) lines words unlines unwords",
    "Data.Proxy": "Proxy(..)",
    "Data.Ratio": "Ratio Rational % numerator denominator",
    "Data.Kind": "Type Constraint",
    "Data.IORef": """IORef newIORef readIORef writeIORef modifyIORef modifyIORef' atomicModifyIORef atomicModifyIORef'
        atomicWriteIORef""",
    "Data.STRef": "STRef newSTRef readSTRef writeSTRef modifySTRef modifySTRef'",
    "Control.Monad.ST": "ST runST stToIO",
    "Control.Monad.ST.Unsafe": "unsafeInterleaveST",
    "Control.Monad": """Functor(..) Monad(..) MonadFail(..) MonadPlus(..) mapM mapM_ forM forM_ sequence sequence_ =<< >=> <=< forever void
        join msum mplus mfilter filterM zipWithM zipWithM_ foldM foldM_ replicateM replicateM_ guard when unless liftM liftM2
        ap <$> liftA2""",
    "Control.Monad.Fail": "MonadFail(..)",
    "Control.Applicative": "Applicative(..) Alternative(..) <$> <$ liftA liftA3 optional Const(..) asum <**> ZipList(..)",
    "Control.Exception": """Exception(..) SomeException(..) ErrorCall(..) ArithException(..) ArrayException(..)
        PatternMatchFail(..) IOException throw throwIO ioError catch handle try evaluate bracket bracket_ finally onException
        assert""",
    "System.IO": """IO Handle IOMode(..) BufferMode(..) FilePath stdin stdout stderr hPutStr hPutStrLn hPrint hFlush
        hSetBuffering hSetBinaryMode hSetEcho openFile hClose withFile hGetContents hGetContents' hGetLine hGetChar hIsEOF putStr putStrLn
        putChar print getChar getLine getContents interact readLn readIO isEOF readFile writeFile appendFile""",
    "System.IO.Error": "IOError ioError userError ioeGetErrorString isEOFError isUserError isDoesNotExistError catchIOError",
    "System.IO.Unsafe": "unsafePerformIO unsafeInterleaveIO",
    "System.Environment": "getArgs getProgName",
    "System.Exit": "ExitCode(..) exitWith exitFailure exitSuccess die",
    "Debug.Trace": "trace",
    "GHC.Stack": "HasCallStack",
    "Text.Read": "Read(..) ReadS reads read readParen lex readMaybe readEither",
    "Text.Show": "Show(..) ShowS shows showString showChar showParen showListWith",
}
