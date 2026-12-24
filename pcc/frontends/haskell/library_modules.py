"""Which names of the base library each module shows. `T(..)` stands for a type with its parts."""

EXPORTS = {
    "Prelude": """Eq(..) Ord(..) Enum(..) Bounded(..) Num(..) Real(..) Integral(..) Fractional(..) Floating(..) RealFrac(..)
        RealFloat(..) Show(..) Read(readsPrec,readList) Functor(fmap,<$) Applicative(..) Monad(..) MonadFail(..) Semigroup(<>)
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
        maximumBy minimumBy notElem find asum msum""",
    "Data.Traversable": "Traversable(..) for forM mapAccumL mapAccumR fmapDefault foldMapDefault",
    "Data.Monoid": "Monoid(..) <> Sum(..) Product(..) First(..) Last(..) All(..) Any(..) Dual(..) Endo(..)",
    "Data.Functor.Identity": "Identity(..)",
    "Data.Functor.Const": "Const(..)",
    "Data.Bifunctor": "Bifunctor(..)",
    "Control.Arrow": "first second &&& ***",
    "Data.Bits": "Bits(..) FiniteBits(..)",
    "Data.String": "String IsString(..) lines words unlines unwords",
    "Data.Proxy": "Proxy(..)",
    "Data.Ratio": "Ratio Rational % numerator denominator",
    "Data.Kind": "Type Constraint",
    "Data.Coerce": "Coercible coerce",
    "Data.IORef": """IORef newIORef readIORef writeIORef modifyIORef modifyIORef' atomicModifyIORef atomicModifyIORef'
        atomicWriteIORef""",
    "Data.STRef": "STRef newSTRef readSTRef writeSTRef modifySTRef modifySTRef'",
    "Control.Monad.ST": "ST runST stToIO",
    "Control.Monad": """Functor(..) Monad(..) MonadFail(..) MonadPlus(..) mapM mapM_ forM forM_ sequence sequence_ =<< >=> <=< forever void
        join msum mplus mfilter filterM zipWithM zipWithM_ foldM foldM_ replicateM replicateM_ guard when unless liftM liftM2
        ap <$> liftA2""",
    "Control.Monad.Fail": "MonadFail(..)",
    "Control.Applicative": "Applicative(..) Alternative(..) <$> <$ liftA liftA3 optional Const(..) asum <**> ZipList(..)",
    "Control.Exception": """Exception(..) SomeException(..) ErrorCall(..) ArithException(..) ArrayException(..)
        PatternMatchFail(..) IOException throw throwIO ioError catch handle try evaluate bracket bracket_ finally onException
        assert mask mask_ uninterruptibleMask uninterruptibleMask_""",
    "System.IO": """IO Handle IOMode(..) BufferMode(..) FilePath stdin stdout stderr hPutStr hPutStrLn hPutChar hPrint hFlush
        hSetBuffering hGetBuffering hSetBinaryMode hSetEcho openFile openBinaryFile hClose withFile withBinaryFile hGetContents
        hGetContents' hGetLine hGetChar hLookAhead hIsEOF putStr putStrLn putChar print getChar getLine getContents getContents'
        interact readLn readIO isEOF readFile readFile' writeFile appendFile fixIO""",
    "System.Environment": "getArgs getProgName",
    "System.Exit": "ExitCode(..) exitWith exitFailure exitSuccess die",
    "Debug.Trace": "trace",
    "GHC.Stack": "HasCallStack",
    "Text.Show": "Show(..) ShowS shows showString showChar showParen showListWith",
}
# Further names of such a module, which another module defines.
MORE = {
    "Data.Bits": ("Pcc.Bits", """toIntegralSized bitDefault testBitDefault popCountDefault oneBits .^. .>>. .<<. !>>. !<<.
        And(And,getAnd) Ior(Ior,getIor) Xor(Xor,getXor) Iff(Iff,getIff)"""),
    "Control.Monad": ("Pcc.Lists", "liftM3 liftM4 liftM5 mapAndUnzipM"),
    "Data.Monoid": ("Pcc.Monoids", "Alt(Alt,getAlt) Ap(Ap,getAp)"),
    "GHC.Exts": ("Pcc.Reflection", "Levity(Lifted,Unlifted) VecCount VecElem RuntimeRep(VecRep,TupleRep,SumRep,BoxedRep,IntRep,"
                 "Int8Rep,Int16Rep,Int32Rep,Int64Rep,WordRep,Word8Rep,Word16Rep,Word32Rep,Word64Rep,AddrRep,FloatRep,DoubleRep)"),
    "Data.List": ("Pcc.Lists", """foldl1' iterate' genericSplitAt genericIndex zip5 zip6 zip7 zipWith4 zipWith5 zipWith6 zipWith7
        unzip4 unzip5 unzip6 unzip7"""),
    "System.IO": ("GHC.IO.Handle", """hGetBuf hGetBufSome hGetBufNonBlocking hPutBuf hPutBufNonBlocking hSeek hTell hFileSize
        SeekMode(AbsoluteSeek,RelativeSeek,SeekFromEnd) hIsOpen hIsClosed hIsReadable hIsWritable hIsSeekable hIsTerminalDevice hGetEcho hReady hWaitForInput hShow
        Newline(LF,CRLF) NewlineMode(NewlineMode,inputNL,outputNL) hSetNewlineMode nativeNewline noNewlineTranslation
        universalNewlineMode nativeNewlineMode
        TextEncoding hSetEncoding hGetEncoding utf8 latin1 char8 localeEncoding mkTextEncoding"""),
}
for _name in ("Control.Monad.ST", "Data.STRef"):
    EXPORTS[_name + ".Strict"] = EXPORTS[_name]
