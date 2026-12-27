"""Offline paired-design checks using synthetic submissions only."""

import unittest
from collections import Counter
from itertools import product

import systems
import transfer


def flag(value):
    return value.partition("@")[0]


class TransferTests(unittest.TestCase):
    def test_balanced_changes_and_stable_controls(self):
        for d, s in transfer.BLOCKS:
            old, new = (systems.actual(d, i) for i in (s - 1, s))
            transitions = Counter((flag(old[k]), flag(new[k])) for k in old)
            self.assertEqual(
                transitions, dict.fromkeys(product(("ON", "OFF"), repeat=2), 8)
            )
            flips = {k for k in old if flag(old[k]) != flag(new[k])}
            self.assertEqual(systems.delta(old, new), flips)
            self.assertEqual(sum(old[k] != new[k] for k in old.keys() - flips), 8)
            self.assertEqual(sum(old[k] == new[k] for k in old), 8)

    def test_unrepaired_history_isolated_by_writer(self):
        histories = transfer.initial()
        seed = systems.actual("jobs", 0)
        edits = {job["id"]: {} for job in transfer.updates(1, histories)}
        # Inject an error on a row that really stays unchanged.
        gold = systems.actual("jobs", 1)
        k = next(k for k in seed if seed[k] == gold[k])
        value, route = seed[k].split("@")
        wrong = ("OFF" if value == "ON" else "ON") + "@" + route
        edits["jobs-1-T"] = {k: wrong}
        first = transfer.advance(1, histories, edits)
        self.assertEqual(first["jobs-1-T"]["before"], seed)
        self.assertEqual(histories["jobs", "T"], {**seed, k: wrong})
        self.assertEqual(histories["jobs", "G"], seed)
        packets = {j["id"]: j["prompt"] for j in transfer.updates(2, histories)}
        self.assertIn(
            systems.display("jobs", 2, "T", {**seed, k: wrong}), packets["jobs-2-T"]
        )
        second = transfer.advance(2, histories, {tag: {} for tag in packets})
        self.assertEqual(second["jobs-2-T"]["before"], first["jobs-1-T"]["after"])
        self.assertEqual(second["jobs-2-T"]["after"], {**seed, k: wrong})

    def test_invalid_edits_do_not_overwrite_valid_records(self):
        old = systems.actual("jobs", 0)
        changed = "ON@A" if old["R01"] != "ON@A" else "OFF@A"
        bad = {
            "R02": "OFF@X",
            "R03": True,
            "R04": ["ON@B"],
            "R33": "ON@A",
            "R05": "on@A",
        }
        updated, rejected = systems.apply("jobs", old, {"R01": changed, **bad})
        self.assertCountEqual(rejected, bad)
        self.assertEqual(updated, {**old, "R01": changed})
        self.assertEqual(systems.apply("jobs", old, None), (old, ["schema"]))
        self.assertEqual(old, systems.actual("jobs", 0))

    def test_deduplication_uses_current_packet_only(self):
        history = transfer.initial()
        snapshots = {}
        for s in (1, 2):
            updates = {j["id"]: {} for j in transfer.updates(s, history)}
            # T and E diverge, then converge to the same record contents.
            updates[f"jobs-{s}-E"] = systems.actual("jobs", s)
            if s == 2:
                updates["jobs-2-T"] = systems.actual("jobs", 2)
            snapshots.update(transfer.advance(s, history, updates))
        tasks, labels = transfer.read_plan(snapshots)
        self.assertEqual(len(labels), 64)
        self.assertEqual(set(labels.values()), {t["id"] for t in tasks})
        self.assertEqual(len(tasks), len({t["prompt"] for t in tasks}))
        for v in systems.VIEWS:
            self.assertNotEqual(labels[f"jobs-1-T-{v}"], labels[f"jobs-1-E-{v}"])
            self.assertEqual(labels[f"jobs-1-T-{v}"], labels[f"jobs-1-last-{v}"])
            self.assertEqual(labels[f"jobs-2-T-{v}"], labels[f"jobs-2-E-{v}"])
            self.assertEqual(labels[f"jobs-2-T-{v}"], labels[f"jobs-2-gold-{v}"])
        self.assertNotEqual(labels["jobs-2-T-T"], labels["jobs-2-T-G"])

    def test_reader_sees_only_supplied_records_and_consistent_ids(self):
        for d, s in transfer.BLOCKS:
            book = systems.inventory(d)
            self.assertCountEqual(
                book.values(), product(systems.OUTPUTS[d], systems.MODES[d])
            )
            self.assertEqual(set(book), {f"R{i:02}" for i in range(1, 33)})
            self.assertNotEqual(
                list(book.values()), list(product(systems.OUTPUTS[d], systems.MODES[d]))
            )
            saved = systems.actual(d, s - 1)
            code = transfer.reader(d, s, "code", {})
            self.assertIn(systems.source(d, s), code)
            self.assertNotIn("ON@", code)
            self.assertNotIn("OFF@", code)
            questions = code.split("Comparison requests:\n")[1]
            for v in systems.VIEWS:
                packet = transfer.reader(d, s, v, saved)
                self.assertNotIn(f"def {d}(", packet)
                self.assertNotIn("config =", packet)
                self.assertEqual(packet.split("Comparison requests:\n")[1], questions)
                lines = [line for line in packet.splitlines() if " | " in line]
                self.assertEqual(len(lines), 32)
                self.assertCountEqual([line.split()[0] for line in lines], book)
                for line in lines:
                    key, out, *_, mode, _, flag = line.split()
                    self.assertEqual((out, mode, flag), (*book[key], saved[key]))

    def test_comparisons_cover_each_flip_once_with_ordered_evidence(self):
        for d, s in transfer.BLOCKS:
            old, new = (systems.actual(d, i) for i in (s - 1, s))
            book = systems.inventory(d)
            requests = (
                transfer.reader(d, s, "code", {})
                .split("Comparison requests:\n")[1]
                .splitlines()
            )
            seen = []
            counts = Counter()
            for line, (qid, (x, y)) in zip(
                requests, transfer.probes(d, s).items(), strict=True
            ):
                self.assertEqual(line.split(), [qid, *book[x], "vs", *book[y]])

                before = flag(old[x]) == flag(old[y])
                after = flag(new[x]) == flag(new[y])
                expected = "MATCH" if after else "SPLIT"
                self.assertEqual(transfer.resolve((x, y), new), f"{expected}/{x}/{y}")
                n = sum(flag(old[k]) != flag(new[k]) for k in (x, y))
                self.assertEqual(before != after, n == 1)
                counts[n, expected] += 1
                if n == 1:
                    seen.extend((x, y))
            self.assertCountEqual(seen, book)
            for meaning in ("MATCH", "SPLIT"):
                self.assertEqual([counts[i, meaning] for i in range(3)], [2, 8, 2])


if __name__ == "__main__":
    unittest.main()
