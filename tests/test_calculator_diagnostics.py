from unittest import TestCase
from native_calculator import diagnostic
class Diagnostics(TestCase):
    def test_stages(self):
        self.assertIn("Standard mode",diagnostic("STARK_CALC:mode"))
        self.assertIn("expression format",diagnostic("STARK_CALC:expression-format"))
        self.assertIn("Header",diagnostic("STARK_CALC:control-Header"))
        self.assertIn("num2Button",diagnostic("STARK_CALC:button-num2Button"))
    def test_no_raw_error_data(self):
        self.assertEqual(diagnostic("STARK_CALC:control-private"),
                         "Calculator state unverified. Inspect before retrying.")
        self.assertNotIn("secret data",diagnostic("secret data"))
