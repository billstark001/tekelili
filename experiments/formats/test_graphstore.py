"""Check both graph projections and a real delay update in a disposable graph."""

import shutil
import unittest

from graphstore import readback


@unittest.skipUnless(shutil.which("tkll"), "tkll required for the temporary graph")
class GraphStoreTests(unittest.TestCase):
    def test_two_seeds_and_changed_cache(self):
        edges = [
            ("a", "src", "live"),
            ("b", "a", "both"),
            ("z", "src", "replay"),
            ("c", "new", "live"),
            ("outside", "z", "live"),
            ("a", "b", "live"),
        ]
        prev = [
            ("b", "delay", "d2"),
            ("z", "desk", "desk3"),
            ("desk3", "ticket", "T43"),
        ]
        update = [*prev[1:], ("b", "delay", "d5")]
        for facts in (None, update):
            full, subset = readback(edges, "src", "new", prev, facts)
            self.assertEqual(full, [(a, p, b) for a, b, p in edges] + (facts or prev))
            self.assertEqual(subset, [full[i] for i in (0, 1, 3, 5)] + (facts or prev))
            subset.clear()
            self.assertTrue(readback(edges, "src", "new", prev, facts)[1])
