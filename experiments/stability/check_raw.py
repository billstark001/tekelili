"""Audit a wave or full panel against its local CLI traces, without model calls."""

import json

from study import session


def verify(path, jobs, rows):
    """Check each archived row against the sealed copy and reconstructed CLI output."""
    if not __debug__:
        raise RuntimeError("Use Python with assertions enabled")
    session.verify_rows(jobs, rows)
    assert len({job["id"] for job in jobs}) == len(jobs)

    for job, row in zip(jobs, rows, strict=True):
        folder = path / job["id"]
        prompt = session.INSTRUCTION + job["prompt"]
        assert (folder / "prompt.txt").read_bytes() == prompt.encode(), folder
        assert session.read(folder / "sealed.json") == row, folder

        events = [
            json.loads(line)
            for line in (folder / "events.jsonl").read_text().splitlines()
        ]
        kinds = [event["type"] for event in events]
        assert kinds[:2] == ["thread.started", "turn.started"], folder
        assert kinds[-1] == "turn.completed", folder
        assert session.digest(events[0]["thread_id"]) == row["thread"], folder
        assert events[-1]["usage"] == row["usage"], folder

        messages = []
        for event in events[2:-1]:
            assert event["type"] in {
                "item.started",
                "item.updated",
                "item.completed",
            }, folder
            item = event["item"]
            assert item["type"] in {"agent_message", "reasoning"}, folder
            if event["type"] == "item.completed" and item["type"] == "agent_message":
                messages.append(item["text"])
        assert row["tools"] == [] and len(messages) == row["messages"] == 1, folder
        assert session.digest(messages[0]) == row["response"], folder
        assert session.parse(messages[0]) == row["answer"], folder
    return True
