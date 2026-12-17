"""Local HTTP integration tests. Run after cargo build --locked."""

import hashlib
import json
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

if __package__:
    from . import server
else:
    import server


@patch.object(server.Handler, "log_message", lambda *_: None)
class MapTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.graph = self.root / "my graph.json"
        self.http = server.MapServer(self.root, self.graph)
        self.addCleanup(self.http.server_close)
        self.http.run("init")
        thread = Thread(target=self.http.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.http.shutdown)
        self.headers = {"Origin": self.http.origin, "Content-Type": "application/json"}
        self.file = self.root / "source.md"
        self.lines = ["标题", "", "a", "b", "列😀甲乙", "c", "d", "e", "f"]
        self.file.write_bytes(("\r\n".join(self.lines) + "\r\n").encode())
        anchor = self.http.run("anchor", "source.md", "5", "--columns", "2", "3")
        item = {"type": "abstraction", "name": "概念", "sources": [anchor]}
        self.batch = {
            "baseRevision": 0,
            "author": "map test",
            "operations": [{"op": "create", "id": "--root", "item": item}],
        }
        self.ref = {"id": "--root", "index": 0, "revision": 1}

    def request(self, path, data=None, status=200, headers=None, method="POST"):
        if method == "POST" and not isinstance(data, bytes):
            data = json.dumps({} if data is None else data).encode()
        conn = HTTPConnection(self.http.host, timeout=5)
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
            result = json.loads(raw)
            if status != 200:
                self.assertEqual(set(result), {"error"})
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
        self.assertEqual(state["items"], self.http.run("find")["items"])
        self.assertEqual(
            state["checks"], self.http.run("status", "--candidates")["checks"]
        )
        self.assertEqual(state["history"], self.http.run("history"))
        self.assertEqual(state["history"], preview["preview"])
        self.request("/api/apply", self.batch, 409)
        self.request("/api/undo", {"baseRevision": 0}, 409)
        self.assertEqual(self.graph.read_bytes(), saved)
        self.assertEqual(self.request("/api/undo", {"baseRevision": 1})["revision"], 2)
        self.assertEqual(self.http.run("find")["items"], {})
        self.assertFalse((self.root / ".tekelili").exists())

    def test_read_during_edit(self):
        run = self.http.run

        def edit_after_find(*args):
            result = run(*args)
            if args == ("find",):
                run("apply", data=json.dumps(self.batch).encode())
            return result

        with patch.object(self.http, "run", edit_after_find):
            self.request("/api/state", status=409)
        self.assertEqual(self.request("/api/state")["revision"], 1)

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
            ({"id": "missing"}, 409),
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
        sources.append(self.http.run("anchor", "long"))
        self.request("/api/apply", self.batch)
        excerpt = self.request("/api/source", self.ref | {"index": 1})
        self.assertTrue(excerpt["truncated"])
        self.assertEqual(excerpt["lines"], ["x"] * server.MAX_LINES)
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
        self.assertTrue(self.request("/api/state")["checks"][0]["matches"])
        self.assertEqual(self.request("/api/source", self.ref), self.selected_columns())
        # The CLI still sees the original. Never serve different bytes from our read.
        changed = self.file.read_bytes().replace("甲".encode(), b"x")
        with patch.object(server, "read_source", return_value=changed):
            self.request("/api/source", self.ref, 409)

    def test_legacy_multiline_excerpt_keeps_only_registered_crlf_lines(self):
        self.batch["operations"][0]["item"]["sources"] = [
            self.http.run("anchor", "source.md", "4", "6")
        ]
        self.request("/api/apply", self.batch)
        data = json.loads(self.graph.read_bytes())
        source = data["current"]["items"]["--root"]["sources"][0]
        del source["file_sha256"], source["context_sha256"]
        self.graph.write_text(json.dumps(data))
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
        (self.root / "large").write_bytes(b"x" * (server.MAX_FILE + 1))
        (self.root / ".tekelili").mkdir()
        (self.root / ".tekelili/secret").write_text("private")
        for path, status in [
            ("../outside", 409),
            (str(self.file), 409),
            (".tekelili/secret", 409),
            ("link", 400),
            ("dir/raw", 400),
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
                self.request("/api/source", self.ref, status)

    def test_static_assets(self):
        for route in ("/", "/map.css", "/icon.svg"):
            file, _ = server.STATIC[route]
            self.assertEqual(self.request(route, method="GET"), file.read_bytes())
        for name in ("map.js", "layout.js", "icons.js", "dialogs.js"):
            route = f"/{name}"
            file, mime = server.STATIC[route]
            self.assertEqual(file, server.HERE.parent / "target/map" / name)
            self.assertEqual(mime, "text/javascript")
            stub = self.root / name
            stub.write_text("export {}")
            with patch.dict(server.STATIC, {route: (stub, mime)}):
                self.assertEqual(self.request(route, method="GET"), b"export {}")
        for route in ("/api/state", "/../README.md", "/server.py", "/source.md"):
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
        self.request("/api/apply", b"{", 400)
        self.request("/api/undo", {"baseRevision": False}, 400)
        self.request("/api/apply", method="OPTIONS", status=501)
        self.assertEqual(self.graph.read_bytes(), initial)


if __name__ == "__main__":
    unittest.main()
