import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from utils import extract_drive_id, human_size, parse_mirror_args, safe_filename


class TestUtils(unittest.TestCase):
    def test_human_size(self):
        self.assertEqual(human_size(0), "0 B")
        self.assertEqual(human_size(1024), "1.00 KB")
        self.assertEqual(human_size(1536 * 1024 * 1024), "1.50 GB")

    def test_safe_filename(self):
        self.assertEqual(safe_filename("../evil/name.mkv"), "name.mkv")
        self.assertEqual(safe_filename("a:b*c?.mkv"), "a_b_c_.mkv")
        self.assertEqual(safe_filename(""), "file")

    def test_extract_drive_id(self):
        self.assertEqual(extract_drive_id("root"), "root")
        self.assertEqual(
            extract_drive_id("https://drive.google.com/drive/folders/ABC_123-x"),
            "ABC_123-x",
        )
        self.assertEqual(extract_drive_id("ABC_123"), "ABC_123")

    def test_parse_mirror_args(self):
        self.assertEqual(parse_mirror_args("/mirror"), ("", ""))
        self.assertEqual(
            parse_mirror_args("/mirror -n My Movie 2026.mkv"),
            ("My Movie 2026.mkv", ""),
        )
        self.assertEqual(
            parse_mirror_args(
                "/m -id https://drive.google.com/drive/folders/XYZ_9 -n A.mkv"
            ),
            ("A.mkv", "XYZ_9"),
        )


if __name__ == "__main__":
    unittest.main()
