"""Black-box tests for the compiled CLI, mounted API and SSE stream."""

import hashlib
import json
import os
import signal
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
ASSETS = Path(os.environ.get("TKLL_TEST_ASSETS", REPO / "target/map"))
TKLL = Path(os.environ.get("TKLL_BIN", REPO / "target/debug/tkll")).resolve()


class MapTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.graph = self.root / "my graph.json"
        self.cli("init")
        self.server = subprocess.Popen(
            [
                TKLL,
                "serve",
                "--root",
                self.root,
                "--graph",
                self.graph,
                "--port",
                "0",
                "--no-open",
            ],
            cwd=self.root,
            stdout=subprocess.PIPE,
            text=True,
        )
        self.addCleanup(self.stop)
        origin = self.server.stdout.readline().strip().removesuffix("/")
        self.assertRegex(origin, r"^http://127\.0\.0\.1:\d+$")
        self.host = origin.removeprefix("http://")
        self.headers = {"Origin": origin, "Content-Type": "application/json"}
        self.accept_graph()
        self.file = self.root / "source.md"
        self.lines = ["标题", "", "a", "b", "列😀甲乙", "c", "d", "e", "f"]
        self.file.write_bytes(("\r\n".join(self.lines) + "\r\n").encode())
        anchor = self.cli("anchor", "source.md", "5", "--columns", "2", "3")
        item = {"type": "abstraction", "name": "概念", "sources": [anchor]}
        self.batch = {
            "baseRevision": 0,
            "author": "map test",
            "operations": [{"op": "create", "id": "--root", "item": item}],
        }
        self.ref = {"id": "--root", "index": 0, "revision": 1}

    def accept_graph(self):
        state = self.request("/api/state")
        self.assertEqual(state["version"], self.cli_version())
        self.headers["X-Tkll-Generation"] = str(state["generation"])

    def cli_version(self):
        return (
            subprocess.check_output([TKLL, "--version"], text=True)
            .strip()
            .removeprefix("tkll ")
        )

    def cli(self, *args, data=None):
        return json.loads(
            subprocess.check_output(
                [TKLL, "--root", self.root, "--graph", self.graph, "--json", *args],
                input=data,
                cwd=self.root,
            )
        )

    def stop(self):
        if self.server.poll() is None:
            self.server.send_signal(signal.SIGINT)
            self.assertEqual(self.server.wait(timeout=5), 0)
        self.server.stdout.close()

    def request(self, path, data=None, status=200, headers=None, method="POST"):
        if method == "POST" and not isinstance(data, bytes):
            data = json.dumps({} if data is None else data).encode()
        conn = HTTPConnection(self.host, timeout=5)
        try:
            conn.request(
                method, path, data, self.headers if headers is None else headers
            )
            response = conn.getresponse()
            raw = response.read()
            self.assertEqual(response.status, status, raw[:300])
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            if method == "GET" and status == 200:
                self.assertIn(
                    "script-src 'self';", response.getheader("Content-Security-Policy")
                )
                return raw
            if not raw:
                # hyper can reject malformed framing before the router runs.
                self.assertIn(status, (400, 405))
                return
            result = json.loads(raw)
            if status != 200:
                self.assertEqual(set(result), {"error", "code"})
                self.assertIsInstance(result["error"], str)
            return result
        finally:
            conn.close()

    def test_preview_apply_conflict_and_undo(self):
        initial = self.graph.read_bytes()
        self.assertEqual(self.request("/api/state")["items"], {})
        preview = self.request("/api/preview", self.batch)
        self.assertEqual(self.graph.read_bytes(), initial)
        self.assertEqual(self.request("/api/apply", self.batch)["revision"], 1)
        saved = self.graph.read_bytes()
        state = self.request("/api/state")
        self.assertEqual(state["workspace"], self.root.name)
        self.assertEqual(state["items"], self.cli("find")["items"])
        self.assertEqual(state["checks"], self.cli("status", "--candidates")["checks"])
        self.assertEqual(state["history"], self.cli("history"))
        self.assertEqual(state["history"], preview["preview"])
        self.request("/api/apply", self.batch, 409)
        self.request("/api/undo", {"baseRevision": 0}, 409)
        self.assertEqual(self.graph.read_bytes(), saved)
        self.assertEqual(self.request("/api/undo", {"baseRevision": 1})["revision"], 2)
        self.assertEqual(self.cli("find")["items"], {})
        self.assertFalse((self.root / ".tekelili").exists())

    def subscribe(self):
        conn = HTTPConnection(self.host, timeout=6)
        self.addCleanup(conn.close)
        conn.request("GET", "/api/events", headers=self.headers)
        stream = conn.getresponse()
        self.addCleanup(stream.close)
        self.assertEqual(stream.getheader("Content-Type"), "text/event-stream")

        def receive():
            while line := stream.readline():
                if line.startswith(b"data:"):
                    return json.loads(line.removeprefix(b"data:"))
            self.fail("premature event stream close")

        return receive

    def test_subscription_reconnect_and_shutdown(self):
        event = self.subscribe()
        self.assertEqual(event()["revision"], 0)
        self.cli("apply", data=json.dumps(self.batch).encode())
        self.assertEqual(event()["revision"], 1)
        self.request("/api/undo", {"baseRevision": 1})
        self.assertEqual(event()["revision"], 2)
        self.assertEqual(self.subscribe()()["revision"], 2)
        self.stop()
        self.assertEqual(self.cli("undo", "--base-revision", "2")["revision"], 3)

    def test_replaced_missing_and_rolled_back_graph(self):
        event = self.subscribe()
        gen = event()["generation"]
        previous = self.graph.read_bytes()
        self.request("/api/apply", self.batch)
        self.assertEqual(event()["generation"], gen)
        data = json.loads(self.graph.read_bytes())
        data["current"]["items"]["--root"]["name"] = "替换"
        self.graph.write_text(json.dumps(data))
        self.assertGreater(event()["generation"], gen)
        self.request("/api/undo", {"baseRevision": 1}, 409)
        self.accept_graph()
        self.graph.write_bytes(previous)
        reverted = event()
        self.assertEqual(reverted["revision"], 0)
        self.assertGreater(
            reverted["generation"], int(self.headers["X-Tkll-Generation"])
        )
        self.request("/api/apply", self.batch, 409)
        self.graph.unlink()
        self.assertFalse(event()["available"])
        self.request("/api/state", status=409)
        self.graph.write_bytes(b"{")
        self.request("/api/state", status=409)
        self.graph.write_bytes(previous)
        self.assertTrue(event()["available"])
        self.accept_graph()
        self.request("/api/apply", self.batch)

    def test_consistent_reads_across_external_commits(self):
        self.cli("apply", data=json.dumps(self.batch).encode())

        def write():
            for revision in range(1, 13):
                self.cli("undo", "--base-revision", str(revision))

        with ThreadPoolExecutor() as executor:
            writer = executor.submit(write)
            for _ in range(20):
                state = self.request("/api/state")
                rev = state["revision"]
                self.assertEqual(rev, state["history"]["revision"])
                self.assertEqual(len(state["items"]), rev % 2)
                self.assertEqual(len(state["checks"]), rev % 2)
            writer.result()
        self.assertEqual(self.request("/api/state")["revision"], 13)

    def test_preview_does_not_freeze_source_validation(self):
        original = self.graph.read_bytes()
        self.request("/api/preview", self.batch)
        self.file.write_bytes(self.file.read_bytes() + b"edit\n")
        self.request("/api/apply", self.batch, 409)
        self.assertEqual(self.graph.read_bytes(), original)

    def test_source_needs_registered_id_index_revision_and_matching_range(self):
        self.request("/api/apply", self.batch)
        before = self.graph.read_bytes()
        excerpt = self.request("/api/source", self.ref)
        self.assertEqual(
            excerpt,
            {
                "at": "source.md:5:2-3",
                "first": 2,
                "lines": self.lines[1:8],
                "start": 5,
                "end": 5,
                "columns": [2, 3],
                "truncated": False,
            },
        )
        for extra, status in [
            ({"path": "source.md"}, 400),
            ({"id": "missing"}, 404),
            ({"index": 1}, 404),
            ({"index": -1}, 400),
            ({"index": False}, 400),
            ({"revision": 0}, 409),
        ]:
            self.request("/api/source", self.ref | extra, status)
        original = self.file.read_bytes()
        self.file.write_bytes(original + b"new line")
        self.assertTrue(self.request("/api/state")["checks"][0]["matches"])
        self.assertEqual(self.request("/api/source", self.ref), self.selected_columns())
        self.file.write_bytes(
            original.replace("列😀甲乙".encode(), "密😀甲秘".encode())
        )
        self.assertEqual(self.request("/api/source", self.ref), self.selected_columns())
        self.file.write_bytes(b"new line\n" + original)
        check = self.request("/api/state")["checks"][0]
        self.assertEqual(check["candidateAt"], "source.md:6:2-3")
        self.request("/api/source", self.ref, 409)
        self.assertEqual(self.graph.read_bytes(), before)

    @staticmethod
    def selected_columns():
        return {
            "at": "source.md:5:2-3",
            "first": 5,
            "lines": ["😀甲"],
            "start": 5,
            "end": 5,
            "truncated": False,
            "excerptOnly": True,
        }

    def test_whole_file_and_multiple_sources(self):
        long_file = self.root / "long"
        long_file.write_text("x\n" * 500)
        sources = self.batch["operations"][0]["item"]["sources"]
        sources.append(self.cli("anchor", "long"))
        self.request("/api/apply", self.batch)
        excerpt = self.request("/api/source", self.ref | {"index": 1})
        self.assertTrue(excerpt["truncated"])
        self.assertEqual(excerpt["lines"], ["x"] * 120)
        self.assertEqual(
            (excerpt["first"], excerpt["start"], excerpt["end"]), (1, 1, 500)
        )
        long_file.write_text("x\n" * 501)
        self.request("/api/source", self.ref | {"index": 1}, 409)

    def test_missing_version_or_forged_selection(self):
        self.request("/api/apply", self.batch)
        data = json.loads(self.graph.read_bytes())
        source = data["current"]["items"]["--root"]["sources"][0]
        source["sha256"] = "0" * 64
        self.graph.write_text(json.dumps(data))
        self.request("/api/source", self.ref, 409)
        source["sha256"] = hashlib.sha256("😀甲".encode()).hexdigest()
        del source["file_sha256"], source["context_sha256"]
        self.graph.write_text(json.dumps(data))
        self.accept_graph()
        self.assertTrue(self.request("/api/state")["checks"][0]["matches"])
        self.assertEqual(self.request("/api/source", self.ref), self.selected_columns())
        self.file.write_bytes(self.file.read_bytes().replace("甲".encode(), b"x"))
        self.request("/api/source", self.ref, 409)

    def test_unversioned_multiline_excerpt_keeps_only_registered_crlf_lines(self):
        self.batch["operations"][0]["item"]["sources"] = [
            self.cli("anchor", "source.md", "4", "6")
        ]
        self.request("/api/apply", self.batch)
        data = json.loads(self.graph.read_bytes())
        source = data["current"]["items"]["--root"]["sources"][0]
        del source["file_sha256"], source["context_sha256"]
        self.graph.write_text(json.dumps(data))
        self.accept_graph()
        self.assertEqual(
            self.request("/api/source", self.ref),
            {
                "at": "source.md:4-6",
                "first": 4,
                "lines": self.lines[3:6],
                "start": 4,
                "end": 6,
                "truncated": False,
                "excerptOnly": True,
            },
        )
        self.file.write_bytes(self.file.read_bytes().replace(b"b", b"changed"))
        self.request("/api/source", self.ref, 409)

    def test_untrusted_graph_cannot_expose_storage_links_or_binary(self):
        self.request("/api/apply", self.batch)
        data = json.loads(self.graph.read_bytes())
        item = data["current"]["items"]["--root"]
        (self.root / "link").symlink_to(self.file)
        (self.root / "dir").symlink_to(self.root)
        (self.root / "hard").hardlink_to(self.file)
        (self.root / "raw").write_bytes(b"\xff")
        (self.root / "large").write_bytes(b"x" * (2 * 1024 * 1024 + 1))
        (self.root / ".tekelili").mkdir()
        (self.root / ".tekelili/secret").write_text("private")
        for path, status in [
            ("../outside", 409),
            (str(self.file), 409),
            (".tekelili/secret", 409),
            ("link", 403),
            ("dir/raw", 403),
            ("hard", 403),
            ("my graph.json", 403),
            (".my graph.json.lock", 403),
            ("raw", 415),
            ("large", 413),
        ]:
            with self.subTest(path=path):
                content = (
                    (self.root / path).read_bytes() if path != "../outside" else b""
                )
                item["sources"] = [
                    {"path": path, "sha256": hashlib.sha256(content).hexdigest()}
                ]
                self.graph.write_text(json.dumps(data))
                if status == 409:
                    self.request("/api/state", status=409)
                else:
                    self.accept_graph()
                self.request("/api/source", self.ref, status)

    def test_static_assets(self):
        for name in (
            "index.html",
            "map.css",
            "icon.svg",
            "map.js",
            "layout.js",
            "sync.js",
            "icons.js",
            "dialogs.js",
            "labels.js",
            "routing.js",
        ):
            (self.root / name).write_text("untrusted")
            route = "/" if name == "index.html" else "/" + name
            self.assertEqual(
                self.request(route, method="GET"),
                (ASSETS / name).read_bytes(),
            )
        for route in ("/../README.md", "/server.py", "/source.md", "/map.ts"):
            self.request(route, method="GET", status=404)

    def test_http_boundary(self):
        self.request("/", method="GET", headers={"Host": "example.org"}, status=403)
        initial = self.graph.read_bytes()
        for extra, status in [
            ({"Origin": "null"}, 403),
            ({"Origin": "https://example.org"}, 403),
            ({"Host": "localhost"}, 403),
            ({"Content-Type": "text/plain"}, 415),
            ({"Content-Length": "-1"}, 400),
            ({"Content-Length": "9999999"}, 413),
        ]:
            self.request("/api/apply", self.batch, status, self.headers | extra)
        self.request(
            "/api/apply", self.batch, 403, {"Content-Type": "application/json"}
        )
        self.request(
            "/api/events", method="GET", headers={"Origin": "null"}, status=403
        )
        self.request(
            "/api/apply",
            self.batch,
            400,
            {k: v for k, v in self.headers.items() if k != "X-Tkll-Generation"},
        )
        self.request("/api/apply", b"{", 400)
        self.request("/api/state", b"[]", 400)
        self.request("/api/state", {"path": "source.md"}, 400)
        self.request("/api/undo", b'{"baseRevision":0,"baseRevision":1}', 400)
        self.request("/api/undo", {"baseRevision": False}, 400)
        self.request("/api/apply", method="OPTIONS", status=405)
        self.assertEqual(self.graph.read_bytes(), initial)


if __name__ == "__main__":
    unittest.main()
