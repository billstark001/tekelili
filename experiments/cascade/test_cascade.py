"""Model-free integration checks with disposable graph workspaces."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

import course as c
import network
import run_cascade as lab
import score_chain as scoring
from network import io, runner


def solution(p, t):
    v = p.versions[t]
    output = {}
    for k, choice in v["answers"].items():
        loc = v["nodes"][v["entry"][k]]["ref"]
        f, lo, hi = loc
        lines = p.files[t][f].splitlines()
        a = next(i for i in range(lo, hi + 1) if lines[i - 1].strip())
        output[k] = f"{choice}|{f}:{a}"
    return output


def reader(p, t, rep):
    return {q: p.versions[t]["reader"][k] for k, q, _ in c.questions(p, t, rep, True)}


class TestReal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ps = lab.projects()
        cls.config = lab.design(cls.ps, "gpt-6-sol")

    def test_detection(self):
        d = scoring.detector(self.config)
        self.assertEqual(d["total"]["all"], {"tp": 18, "fp": 7, "fn": 0, "tn": 23})
        self.assertEqual(d["total"]["direct"]["tp"], 3)
        self.assertEqual(d["total"]["fixed"]["tp"], 6)
        self.assertEqual(d["omit_md"]["all"]["tp"], 12)
        for p in self.ps:
            for t, g in enumerate(p.graphs[:-1]):
                for name, item in g.report["impacts"].items():
                    for path in item["paths"]:
                        self.assertEqual(path[0], p.versions[t]["entry"][name])
                        self.assertTrue(g.report["nodes"][path[-1]]["modified"])
                        for i in range(1, len(path)):
                            self.assertIn(path[i - 1 : i + 1], p.versions[t]["edges"])

    def test_graph_and_export_retrievable(self):
        for p in self.ps:
            job = c.task(p, 1, 1, "G", "write", p.initial)
            with tempfile.TemporaryDirectory() as root:
                runner.prepare(Path(root), job)
                found = network._run(root, "expand", "R1", "--depth", "6")["items"]
                self.assertEqual(found["R1"]["type"], "abstraction")
                src = p.versions[0]
                start = src["entry"]["R1"]
                graph = network._run(root, "find")["items"]
                for key in network.walk(start, src["edges"]):
                    self.assertIn(key, found)
                for a, b in src["edges"]:
                    self.assertIn(f"{a} uses {b}", job["extra"]["handoff.md"].decode())
                for k in p.keys:
                    self.assertIn(
                        graph[k]["description"], job["extra"]["handoff.md"].decode()
                    )
                self.assertNotIn(
                    "previous", json.loads(job["extra"][str(network.GRAPH)])
                )

    def test_no_future_data_or_grading_material(self):
        for p in self.ps:
            q = copy.copy(p)
            q.versions = copy.deepcopy(p.versions)
            for v in q.versions:
                del v["reader"], v["answers"]
            for mode in c.ARMS:
                self.assertEqual(
                    c.task(p, 1, 1, mode, "write", p.initial),
                    c.task(q, 1, 1, mode, "write", p.initial),
                )
                self.assertEqual(
                    c.task(p, 1, 1, mode, "read", p.initial),
                    c.task(q, 1, 1, mode, "read", p.initial),
                )
            for mode in "LG":
                self.assertEqual(
                    p.materials(0, "D", p.initial)["handoff.md"],
                    p.materials(0, mode, p.initial)["handoff.md"],
                )
                self.assertEqual(
                    p.materials(0, "C", p.initial)[str(network.GRAPH)],
                    p.materials(0, mode, p.initial)[str(network.GRAPH)],
                )

    def test_failed_check_unsolved_and_repaired(self):
        p = self.ps[0]
        s = c.course(p, 1, "G")
        j = next(s)
        self.assertIn("write", j["id"])
        bad = solution(p, 1)
        bad["R1"] = "D|?"
        bad["R2"] = "A|?"
        j = s.send(bad)
        self.assertIn("fix", j["id"])
        self.assertIn("Behavior check rejected", j["prompt"])
        fix = solution(p, 1)
        fix["R2"] = "A|?"
        fix["R3"] = "Z|?"
        j = s.send(fix)
        self.assertIn("review", j["id"])
        self.assertNotIn("Behavior check rejected", j["prompt"])
        j = s.send(bad)
        readers = {}
        for _ in range(2):
            phase = j["id"].split("-")[2]
            readers[phase] = j["extra"]["handoff.md"].decode()
            j = s.send(reader(p, 1, 1))
        self.assertEqual(readers["before"].count("Saved choice = UNKNOWN"), 2)
        self.assertEqual(readers["read"].count("Saved choice = UNKNOWN"), 1)
        self.assertEqual(j["extra"]["handoff.md"].decode(), readers["read"])
        self.assertEqual(j["id"], "pe2-1-write-G")

    def test_format_and_location(self):
        p = self.ps[0]
        data = solution(p, 1)
        data["R1"] = "A|changes.diff:1"
        data["R2"] = "C|../fake.ts:1"
        data["R3"] = "C|?"
        data["R4"] = "Z"
        trial = c.decode(p, 1, data)
        stored = c.publish(trial, p.versions[1]["answers"])
        for k in ["R1", "R2", "R3", "R4"]:
            self.assertEqual(stored[k], c.UNKNOWN)
        self.assertEqual(stored["R5"], trial["R5"])

    def test_repeatability_and_scoring(self):
        history = []
        total = 0
        index = {p.name: p for p in self.ps}
        for s in lab.streams(self.ps):
            job = next(s)
            while True:
                key, n, phase, arm = job["id"].split("-")
                t = int(key[-1])
                p = index[key[:-1]]
                answer = solution(p, t) if phase == "write" else reader(p, t, int(n))
                self.assertIn(phase, ("write", "read", "export"))
                total += 1
                try:
                    job = s.send(answer)
                except StopIteration as e:
                    history.extend(e.value)
                    break
        rows = scoring.items(self.config, history)
        self.assertEqual(total, 240)
        self.assertEqual(len(rows), 1008)
        results = scoring.score(rows)
        self.assertEqual(results, io.parse(io.compact(results)))
        for arm, x in results["arms"].items():
            self.assertEqual(x["changed"]["writer"], 54)
            self.assertEqual(x["all"]["writer"], 144)
            self.assertEqual(x["final"]["reader"], 54)
            if arm != "A":
                self.assertEqual(x["final"]["joint"], 54)
        self.assertEqual(results["repair"]["G"]["episodes"], 0)
        self.assertEqual(results["pairs"]["C-export"]["cells"], [0, 9, 0])
