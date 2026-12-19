import unittest

from app.handlers import split_text


class SplitTextTests(unittest.TestCase):
    def test_short_text_is_not_split(self):
        self.assertEqual(split_text("hello", 10), ["hello"])

    def test_long_text_is_split_within_limit(self):
        parts = split_text("alpha beta gamma delta", 10)
        self.assertEqual("".join(parts).replace(" ", ""), "alphabetagammadelta".replace(" ", ""))
        self.assertTrue(all(len(part) <= 10 for part in parts))

    def test_empty_text_has_fallback(self):
        self.assertEqual(split_text("   ", 10), ["…"])


if __name__ == "__main__":
    unittest.main()
