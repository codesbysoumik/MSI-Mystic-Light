import unittest

from mystic.layout import key_zone, key_pos


class LayoutTests(unittest.TestCase):
    def test_spec_key_mappings(self):
        self.assertEqual(key_zone("esc"), 0)
        self.assertEqual(key_zone("tab"), 0)
        self.assertEqual(key_zone("a"), 12)
        self.assertEqual(key_zone("space"), 16)

    def test_override_and_continuous_position(self):
        self.assertEqual(key_zone("q", overrides={"q": 5}), 5)
        self.assertNotEqual(key_pos("q"), key_pos("w"))


if __name__ == "__main__":
    unittest.main()
