# ABOUTME: Check detection of stereo channel changes in timed monitor captures.
# ABOUTME: Reject incomplete captures and inconsistent block timestamps.
import struct
import unittest

from rdp_sync import changes


LEFT = struct.pack("<hh", 4900, 800) * 240
RIGHT = struct.pack("<hh", 800, 4900) * 240


class ChannelChanges(unittest.TestCase):
    def test_ignore_silence_mixed_and_repeated_blocks(self):
        mixed = struct.pack("<hh", 4900, 4900) * 240
        data = bytes(960) + LEFT * 2 + mixed + RIGHT + bytes(960) + RIGHT + LEFT
        log = "".join(f"{i} {10+i} 0\n" for i in range(8))
        self.assertEqual(changes(data, log), [14, 17])

    def test_capture_starts_on_wrong_channel(self):
        with self.assertRaisesRegex(ValueError, "initial left"):
            changes(RIGHT, "0 10")

    def test_missing_or_partial_block(self):
        for data in (LEFT[:-1], LEFT + RIGHT):
            with self.assertRaisesRegex(ValueError, "incomplete"):
                changes(data, "0 10")

    def test_invalid_block_order(self):
        for log in ("0 10\n2 11", "0 10\n1 10", "0 10\n1 9"):
            with self.assertRaisesRegex(ValueError, "timestamps"):
                changes(LEFT + RIGHT, log)
