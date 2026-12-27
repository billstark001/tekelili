"""Cross-check the actual trials with synthetic perfect and stale responses."""

import re
import unittest

import paired
import verify
from paired import materials, scenario, study


class PairedTrials(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = scenario.cases()
        cls.first = materials.writers(cls.cases)

    def test_equal_exposures(self):
        paired.design(self.cases, self.first)
        for case in self.cases:

            def read(arm, case=case):
                return materials.material(case, arm)

            full = re.findall(
                r"^\| (\w+) \| (\w+) \| (\w+) \|$", read("D"), re.MULTILINE
            )[1:]
            sub = re.findall(
                r"^\| (\w+) \| (\w+) \| (\w+) \|$", read("X"), re.MULTILINE
            )[1:]
            edges = re.findall(r"^- (\w+) --(\w+)--> (\w+)\.$", read("C"), re.MULTILINE)
            self.assertEqual(edges, sub)
            self.assertEqual([v for v in full if v in sub], sub)
            self.assertTrue(set(sub) < set(full))
            self.assertTrue(set(materials.facts(case, case["before"])) <= set(edges))
            a = materials.prompt(case, "A")
            self.assertTrue(all(code not in a for code in case["codes"].values()))
            for arm in materials.WRITERS:
                self.assertIn(case["source_code"], materials.prompt(case, arm))
            # Even the scoped v0 registry suffices after applying the one announced change.
            deps = [(a, b, p) for a, p, b in sub if p in ("live", "both")]
            self.assertEqual(
                scenario.compute(
                    scenario.current(deps, case["patch"]),
                    case["source"],
                    case["before"],
                ),
                case["after"],
            )

    def test_handoff(self):
        responses = {}

        def simulate(label, jobs):
            for j in jobs:
                key = j["id"]
                c = next(c for c in self.cases if key.startswith(c["id"] + "-"))
                if label == "writers":
                    responses[key] = c["before" if key.endswith("-D") else "after"]
                else:
                    reply = {}
                    for i, pair in enumerate(c["queries"], 1):
                        k = scenario.winner(c["after"], pair)
                        reply[f"q{i}"] = k
                        reply[f"p{i}"] = (
                            "UNKNOWN" if key.endswith("-A") else c["tickets"][k]
                        )
                    responses[key] = reply
            return responses

        manifest, scores = paired.replay(self.cases, self.first, simulate)
        extra = verify.extras(self.cases, responses, manifest, scores)
        self.assertEqual(extra["old_value_on_change"]["D"], 45)
        self.assertEqual(extra["reader"]["both_unequal"]["A"], {"hits": 28, "n": 28})
        self.assertEqual(extra["reader"]["all"]["reachable_left"]["hits"], 80)
        summary = scores["overall"]["reader"]
        self.assertEqual(summary["A"]["unknown"]["hits"], 96)
        self.assertEqual(summary["D"]["both_stored_joint"]["hits"], 96)
        self.assertLess(summary["F"]["both_stored_joint"]["hits"], 96)
        self.assertEqual(len(manifest["reader_mapping"]), 72)

    def test_reuse_identical_exports(self):
        states = materials.maintain(self.cases, {j["id"]: None for j in self.first})
        jobs, lookup = paired.deduplicate(materials.readers(self.cases, states))
        self.assertEqual(len(jobs), 60)
        self.assertEqual(len(lookup), 72)
        self.assertEqual(len({study.session.digest(j["prompt"]) for j in jobs}), 60)
