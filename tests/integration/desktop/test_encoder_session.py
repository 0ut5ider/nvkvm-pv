# ABOUTME: Exercise NVML session identity and idle bracket checks offline.
# ABOUTME: Accept valid zero-FPS observations without treating them as failures.
import unittest

from encoder_session import session


class SessionTest(unittest.TestCase):
    def setUp(self):
        self.rows = [[i, i + .25, active, 12, 34, 0, 0, 1280, 720, 0, 0]
                     for i, active in enumerate([0, 1, 1, 1, 0])]

    def test_zero_fps(self):
        self.assertEqual(session(self.rows), ((12, 34), ((1280, 720),), False, 1.75, 1))
        self.rows[2][9] = 60
        self.assertTrue(session(self.rows)[2])

    def test_invalid_series(self):
        for row, field, value in [(0, 2, 1), (4, 2, 1), (2, 2, 0), (2, 2, 2),
                                  (2, 3, 15), (2, 4, 35), (1, 1, 3), (1, 1, .9)]:
            rows = [r.copy() for r in self.rows]
            rows[row][field] = value
            with self.subTest(change=(row, field, value)), self.assertRaises(ValueError):
                session(rows)
