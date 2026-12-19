"""No assertion of the plugin's unit tests takes the process environment as an operand.

`python3 -m unittest discover -s tdd-workflow/scripts/tests` imports every test module before
it runs a test, so this module's import guards every test of the run, one added later
included: each `assert*` method refuses `os.environ`, a copy or a view of it, naming no value.
Left as they are: those that take a callable or open a context, and `assertIsNotNone` and
`assertTrue`, which fail only on None or an empty operand and so print no variable.
"""
import functools
import os
import unittest
from collections.abc import Mapping, MappingView
from unittest import mock

# A failure message formats its operands: the environment there prints every variable, a token among them.
REFUSAL = ("{name} was given the process environment (os.environ, a copy or a view of it), which a "
           "failure message would print whole: assert on the one variable, as in "
           "assertIsNone(os.environ.get(NAME))")

PRINT_NO_VARIABLE = {"assertRaises", "assertRaisesRegex", "assertWarns", "assertWarnsRegex", "assertLogs",
                     "assertNoLogs", "assertIsNotNone", "assertTrue"}


def _is_environment(value) -> bool:
    if isinstance(value, MappingView):
        value = getattr(value, "_mapping", None)
    if value is os.environ:
        return True
    return (bool(os.environ) and isinstance(value, Mapping) and len(value) == len(os.environ)
            and dict(value) == dict(os.environ))


def _refusing(name, method):
    @functools.wraps(method)
    def checked(self, *args, **kwargs):
        if any(_is_environment(value) for value in (*args, *kwargs.values())):
            raise self.failureException(REFUSAL.format(name=name))
        return method(self, *args, **kwargs)

    checked.refuses_environment = True
    return checked


for _name in dir(unittest.TestCase):
    _method = getattr(unittest.TestCase, _name)
    if (_name.startswith("assert") and _name not in PRINT_NO_VARIABLE and callable(_method)
            and not getattr(_method, "refuses_environment", False)):
        setattr(unittest.TestCase, _name, _refusing(_name, _method))


class AssertionsRefuseTheEnvironmentTest(unittest.TestCase):
    def test_an_assertion_given_the_environment_is_refused_naming_no_value(self):
        canary = "canary-" + os.urandom(12).hex()
        with mock.patch.dict(os.environ, {"TDD_WORKFLOW_CANARY": canary}):
            for given in (os.environ, dict(os.environ), os.environ.copy(), os.environ.keys(), os.environ.items()):
                for name, assertion in (
                    ("assertNotIn", lambda: self.assertNotIn("TDD_WORKFLOW_CANARY", given)),
                    ("assertIn", lambda: self.assertIn("TDD_WORKFLOW_ABSENT", given)),
                    ("assertEqual", lambda: self.assertEqual(given, {})),
                    ("assertDictEqual", lambda: self.assertDictEqual({}, second=given)),
                    ("assertCountEqual", lambda: self.assertCountEqual(given, [])),
                ):
                    with self.assertRaises(self.failureException) as caught:
                        assertion()
                    message = str(caught.exception)
                    self.assertFalse(canary in message, f"{name}'s failure printed an environment value")
                    self.assertTrue(message == REFUSAL.format(name=name), f"{name} was not refused")

    def test_one_variable_and_other_mappings_are_asserted_as_before(self):
        self.assertIsNone(os.environ.get("TDD_WORKFLOW_ABSENT"))
        self.assertIsNotNone(dict(os.environ))
        self.assertEqual({"a": 1}, {"a": 1})
        with self.assertRaises(self.failureException):
            self.assertIn("b", {"a": 1})


if __name__ == "__main__":
    unittest.main()
