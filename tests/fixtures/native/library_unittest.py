# unittest as a program uses it: discovery in the module, fixtures, subtests, skips, results and the text runner.
import io, re, sys, unittest, warnings, logging

events = []


class Fixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        events.append("class up")

    @classmethod
    def tearDownClass(cls):
        events.append("class down")

    def setUp(self):
        events.append("up"); self.addCleanup(events.append, "cleanup")

    def tearDown(self):
        events.append("down")

    def test_order(self):
        """The first line describes it."""
        events.append("order")

    def test_fails(self):
        self.assertEqual({"a": [1, 2]}, {"a": [1, 3]}, "extra text")

    def test_error(self):
        {}["missing"]

    def test_subtests(self):
        for value in range(4):
            with self.subTest("numbers", value=value):
                self.assertEqual(value % 2, 0)

    @unittest.skip("not today")
    def test_skipped(self):
        events.append("never")

    @unittest.expectedFailure
    def test_expected(self):
        self.fail("as expected")

    @unittest.expectedFailure
    def test_unexpected(self):
        pass

    def test_skip_inside(self):
        self.skipTest("inside")


class Assertions(unittest.TestCase):
    maxDiff = None

    def failure(self, call, *arguments, **keywords):
        try:
            call(*arguments, **keywords)
        except AssertionError as error:
            return str(error)
        return "no failure"

    def test_messages(self):
        for call, arguments in (
            (self.assertEqual, (1, 2)), (self.assertEqual, ("one\ntwo\n", "one\n2\n")), (self.assertEqual, ([1, 2], [1, 3, 4])),
            (self.assertEqual, ((1,), (2,))), (self.assertEqual, ({1, 2}, {2, 3})), (self.assertNotEqual, (1, 1)),
            (self.assertTrue, (0,)), (self.assertFalse, ([1],)), (self.assertIs, ("a", None)), (self.assertIsNot, (None, None)),
            (self.assertIn, (3, [1, 2])), (self.assertNotIn, (1, [1, 2])), (self.assertIsInstance, (1, str)),
            (self.assertNotIsInstance, (1, int)), (self.assertAlmostEqual, (1.0, 1.1)), (self.assertNotAlmostEqual, (1.0, 1.0)),
            (self.assertGreater, (1, 2)), (self.assertLessEqual, (3, 2)), (self.assertRegex, ("text", "x$")),
            (self.assertNotRegex, ("text", "t")), (self.assertCountEqual, ([1, 1, 2], [1, 2, 2])), (self.assertIsNone, (1,)),
            (self.assertStartsWith, ("text", "x")), (self.assertHasAttr, (1, "nope")), (self.assertIsSubclass, (int, str)),
        ):
            print(self.failure(call, *arguments))
        print(self.failure(self.assertDictEqual, {"a": 1, "b": 2}, {"a": 1, "b": 3}))

    def test_contexts(self):
        with self.assertRaises(ValueError) as caught:
            int("x")
        print(caught.exception)
        with self.assertRaisesRegex(ValueError, "invalid literal"):
            int("x")
        with self.assertWarns(DeprecationWarning) as caught:
            warnings.warn("old", DeprecationWarning)
        print(caught.warning, caught.filename == __file__)
        with self.assertLogs("some.name", level="INFO") as logs:
            logging.getLogger("some.name").info("hello %s", "log")
        print(logs.output, len(logs.records))
        with self.assertNoLogs("other", level="ERROR"):
            pass
        for call in (lambda: self.assertRaises(ValueError, int, "1"), lambda: self.assertRaisesRegex(ValueError, "no match", int, "x")):
            print(self.failure(call))
        with self.assertRaises(self.failureException) as caught:
            with self.assertRaises(KeyError, msg="wanted"):
                pass
        print(caught.exception)


def clean(text):
    text = re.sub(r"in \d+\.\d+s", "in TIME", text)
    text = re.sub(r'File "[^"]*[/\\]', 'File "', text)
    return re.sub(r"0x[0-9a-f]+", "ADDRESS", text)


if __name__ == "__main__":
    loader = unittest.TestLoader()
    names = loader.getTestCaseNames(Fixtures); print(names)
    suite = loader.loadTestsFromTestCase(Fixtures); print(suite.countTestCases(), suite)
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    print(clean(stream.getvalue())); print(result, result.wasSuccessful(), len(result.failures), len(result.errors), len(result.skipped))
    print(events)
    suite = unittest.TestSuite([loader.loadTestsFromName("Assertions.test_messages", sys.modules["__main__"]), Assertions("test_contexts")])
    result = unittest.TestResult(); suite.run(result); print(result)
    for test, text in result.failures + result.errors:
        print(test, clean(text))
    stream = io.StringIO()
    try:
        unittest.main(argv=["program", "-k", "order", "Fixtures"], testRunner=unittest.TextTestRunner(stream=stream), verbosity=1)
    except SystemExit as error:
        print("exit", error.code)
    print(clean(stream.getvalue()))
    program = unittest.main(argv=["program", "Fixtures.test_order"], exit=False, testRunner=unittest.TextTestRunner(stream=io.StringIO()))
    print(program.result.testsRun, unittest.case.TestCase is unittest.TestCase)
