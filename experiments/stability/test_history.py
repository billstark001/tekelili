"""Exercise both sides of a handoff using the rendered prompts alone."""

import re
import unittest

import diagnostics
import history
import history_stats
import releases
import study


def solve(prompt, reading):
    prompt = prompt.replace(" -> ", " reads ")
    memos = re.findall(
        r"^(M\d+) \| (C\d+) reads A\d+ \| handler (K\d+)$", prompt, re.MULTILINE
    )
    if reading:
        cache = {c: k for _, c, k in memos}
        rules = {
            tag: dict(re.findall(r"(K\d+) sends to (D\d+)", line))
            for tag, line in re.findall(r"^(fast|bulk): (.*)$", prompt, re.MULTILINE)
        }
        return {
            q: rules[t][cache[c]]
            for q, c, t in re.findall(
                r"^(q\d+): (C\d+) (fast|bulk)$", prompt, re.MULTILINE
            )
        }
    edges = dict(re.findall(r"([CAR]\d+) reads ([ARS]\d+)", prompt))
    patch = dict(re.findall(r"(S\d+) now reads (K\d+)", prompt))
    result = {}
    for m, c, _ in memos:
        slot = edges[edges[edges[c]]]
        if slot in patch:
            result[m] = patch[slot]
    return result


class Tests(unittest.TestCase):
    def simulate(self, model, skip=False):
        answers = {}

        def wave(label, jobs):
            for j in jobs:
                a = solve(j["prompt"], label == "read")
                self.assertEqual(len(a), 32 if label == "read" else 8)
                answers[j["id"]] = {} if skip and label != "read" else a
            return answers

        replay = history.histories(model, wave)
        records, controls = history.observations(replay, answers)
        metrics = history_stats.score(records, controls)
        diagnostics.history_slices(records, replay, answers)
        return metrics, answers

    def test_all_correct(self):
        for model in study.MODELS:
            scores, answers = self.simulate(model)
            self.assertEqual(len(answers), 30 * len(history.views(model)))
            for s in scores["overall"]["writers"].values():
                self.assertEqual(s["joint"]["hits"], 576)
                self.assertEqual(s["fixed"]["hits"], 216)
                self.assertEqual(s["damaged"]["hits"], 0)

    def test_copy_forward(self):
        scores, _ = self.simulate(study.LUNA, skip=True)
        for h, n in zip("135", (72, 36, 12), strict=True):
            for s in scores["by_history"][h]["writers"].values():
                self.assertEqual(s["stored"]["hits"], n)
                self.assertEqual(s["joint"]["hits"], 2 * n)
                self.assertEqual(s["wrong_inherited"]["hits"], 2 * (96 - n))
                self.assertEqual(s["fixed"]["hits"], 0)

    def test_validation_keeps_wrong_but_valid_edits(self):
        state = {"M11": "K1", "M12": "K2"}
        edited, valid = releases.apply(state, {"M12": ["K3"], "M11": "K4", "M13": "K1"})
        self.assertEqual(valid, {"M11": "K4"})
        self.assertEqual(edited, {"M11": "K4", "M12": "K2"})
        self.assertEqual(state["M11"], "K1")
