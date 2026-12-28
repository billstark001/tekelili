"""Black-box tests for the compiled CLI, mounted API and SSE stream."""

import hashlib
import json
import os
import signal
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
ASSETS = Path(os.environ.get("TKLL_TEST_ASSETS", REPO / "target/map"))
WINDOWS = os.name == "nt"
BIN = "tkll.exe" if WINDOWS else "tkll"
TKLL = Path(os.environ.get("TKLL_BIN", REPO / "target/debug" / BIN)).resolve()


class MapTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="tkll 地图 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        home = self.root / "isolated-home"
        self.server_env = {
            **os.environ,
            "HOME": str(home),
            "XDG_CONFIG_HOME": "" if WINDOWS else str(home / ".config"),
            "APPDATA": str(home / "AppData"),
        }
        self.config = home / (
            "Library/Application Support/Tekelili/config.json5"
            if sys.platform == "darwin"
            else "AppData/Tekelili/config.json5" if WINDOWS else ".config/tekelili/config.json5"
        )
        self.graph = self.root / "my graph.json"
        self.cli("init")
        self.start_server()
        self.addCleanup(self.stop)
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

    def start_server(self, port=0):
        self.server = subprocess.Popen(
            [
                TKLL,
                "serve",
                "--root",
                self.root,
                "--graph",
                self.graph,
                "--port",
                str(port),
                "--no-open",
            ],
            cwd=self.root,
            env=self.server_env,
            stdout=subprocess.PIPE,
            text=True,
        )
        origin = self.server.stdout.readline().strip().removesuffix("/")
        self.assertRegex(origin, r"^http://127\.0\.0\.1:\d+$")
        self.host = origin.removeprefix("http://")
        self.headers = {"Origin": origin, "Content-Type": "application/json"}
        self.accept_graph()

    def accept_graph(self):
        state = self.request("/api/state")
        self.assertEqual(state["version"], self.cli_version())
        self.headers["X-Tkll-Instance"] = state["instance"]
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
            if WINDOWS:
                self.server.terminate()
                self.server.wait(timeout=5)
            else:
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
                self.assertEqual(
                    set(result) - {"params"}, {"error", "code", "rejected"}
                )
                self.assertIs(
                    result["rejected"], status < 500 or result["code"] == "storage"
                )
                self.assertIsInstance(result["error"], str)
                self.assertRegex(result["code"], r"^[a-z][a-z0-9_]+$")
            return result
        finally:
            conn.close()

    def assert_compact_checks(self, state):
        restored = []
        for check in state["checks"]:
            self.assertNotIn("source", check)
            original = state["items"][check["id"]]["sources"][check["sourceIndex"]]
            full = check | {"source": original}
            full.pop("status")
            restored.append(full)
        self.assertEqual(restored, self.cli("status", "--candidates")["checks"])

    def test_preview_apply_conflict_and_undo(self):
        initial = self.graph.read_bytes()
        self.assertEqual(self.request("/api/state")["items"], {})
        preview = self.request("/api/preview", self.batch)
        self.assertEqual(self.graph.read_bytes(), initial)
        self.assertEqual(self.request("/api/apply", self.batch)["revision"], 1)
        saved = self.graph.read_bytes()
        state = self.request("/api/state")
        self.assertEqual(state["workspace"], self.root.name)
        self.assertEqual(state["items"], self.cli("--full-digests", "find")["items"])
        self.assert_compact_checks(state)
        self.assertEqual(state["checks"][0]["status"], "matched")
        self.assertEqual(state["history"], self.cli("--full-digests", "history"))
        self.assertEqual(state["history"], preview["preview"])
        conflict = self.request("/api/apply", self.batch, 409)
        self.assertEqual(conflict["code"], "revision_conflict")
        self.assertEqual(conflict["params"], {"expected": 0, "current": 1})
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
        initial = event()
        self.assertEqual(initial["revision"], 0)
        self.assertEqual(initial["instance"], self.headers["X-Tkll-Instance"])
        self.cli("apply", data=json.dumps(self.batch).encode())
        self.assertEqual(event()["revision"], 1)
        self.request("/api/undo", {"baseRevision": 1})
        self.assertEqual(event()["revision"], 2)
        self.assertEqual(self.subscribe()()["revision"], 2)
        self.stop()
        self.assertEqual(self.cli("undo", "--base-revision", "2")["revision"], 3)

    def test_catch_up_and_reverse_one_edit_among_other_writers(self):
        self.cli("apply", "--history-limit", "4", data=json.dumps(self.batch).encode())
        self.assertEqual(self.request("/api/state")["historyLimit"], 4)

        def append(revision, name):
            op = {"op": "create", "id": name, "item": {"type": "abstraction", "name": name}}
            return {"baseRevision": revision, "author": name, "operations": [op]}

        self.request("/api/apply", append(1, "browser"))
        self.cli("apply", data=json.dumps(append(2, "agent")).encode())
        body = {"revision": 3, "since": 0}
        edits = self.request("/api/history", body)
        expected = self.cli("--full-digests", "history", "--since", "0")
        self.assertEqual(edits | {"baseToken": expected["baseToken"]}, expected)
        self.assertTrue(edits["complete"])
        self.assertEqual([e["author"] for e in edits["entries"]], ["map test", "browser", "agent"])
        undo = {"baseRevision": 3, "revision": 1, "author": "reviewer"}
        original = self.graph.read_bytes()
        first = self.request("/api/undo/preview", undo)
        self.assertEqual([c["id"] for c in first["preview"]["changes"]], ["--root"])
        self.assertEqual(self.graph.read_bytes(), original)
        self.cli("apply", data=json.dumps(append(3, "peer")).encode())
        for route, payload in [("history", body), ("undo/preview", undo), ("undo", undo)]:
            error = self.request("/api/" + route, payload, 409)
            self.assertEqual(error["code"], "revision_conflict")
        undo["baseRevision"] = 4
        diff = self.request("/api/undo/preview", undo)["preview"]
        self.assertEqual(self.request("/api/undo", undo)["revision"], 5)
        state = self.request("/api/state")
        self.assertEqual(state["history"], diff)
        self.assertEqual(diff["reverts"], 1)
        self.assertEqual(set(state["items"]), {"browser", "agent", "peer"})
        tail = self.request("/api/history", {"revision": 5, "since": 0})
        self.assertFalse(tail["complete"])
        self.assertEqual([e["revision"] for e in tail["entries"]], [2, 3, 4, 5])

    def test_history_conflicts_are_read_only(self):
        self.cli("apply", "--history-limit", "4", data=json.dumps(self.batch).encode())
        change = {"op": "update", "id": "--root", "item": {"type": "abstraction", "name": "new"}}
        self.request("/api/apply", {"baseRevision": 1, "author": "peer", "operations": [change]})
        before = self.graph.read_bytes()
        undo = {"baseRevision": 2, "revision": 1}
        for route in ("/api/undo/preview", "/api/undo"):
            failure = self.request(route, undo, 409)
            self.assertEqual(failure["code"], "undo_conflict")
            self.assertEqual(failure["params"], {"id": "--root", "revision": 2})
        for route, payload in [("/api/history", {"revision": 2, "since": 0}), ("/api/undo/preview", undo)]:
            self.request(route, payload | {"unknown": True}, 400)
            self.request(route, payload, 409, self.headers | {"X-Tkll-Instance": "another"})
            self.request(route, payload, 409, self.headers | {"X-Tkll-Generation": "1"})
        self.assertEqual(self.graph.read_bytes(), before)

    def test_restart_same_port_rejects_the_old_instance(self):
        old = self.headers
        port = self.host.split(":")[1]
        occupied = subprocess.run(
            [TKLL, "serve", "--graph", self.graph, "--port", port, "--no-open"],
            check=False,
            cwd=self.root,
            env=self.server_env,
            capture_output=True,
            timeout=5,
        )
        self.assertNotEqual(occupied.returncode, 0)
        self.assertIn(b"bind", occupied.stderr)
        self.stop()
        self.start_server(port)
        self.assertNotEqual(self.headers["X-Tkll-Instance"], old["X-Tkll-Instance"])
        self.assertEqual(self.headers["X-Tkll-Generation"], old["X-Tkll-Generation"])
        for route, body in [
            ("preview", self.batch),
            ("apply", self.batch),
            ("undo", {"baseRevision": 0}),
            ("source", self.ref),
            ("preferences", {"key": "ui.language", "expected": None, "value": "ja"}),
        ]:
            self.assertEqual(
                self.request("/api/" + route, body, 409, old)["code"],
                "instance_changed",
            )
        self.assertFalse(self.config.exists())
        self.assertEqual(self.request("/api/apply", self.batch)["revision"], 1)

    def pref(self, key, expected, value, status=200):
        return self.request(
            "/api/preferences",
            {"key": "ui." + key, "expected": expected, "value": value},
            status,
        )

    def test_preferences_persist_separately_and_reject_stale_writers(self):
        self.request("/api/apply", self.batch)
        saved = self.graph.read_bytes()
        initial = self.request("/api/preferences")
        self.assertEqual(initial, {"language": None, "theme": None})
        self.assertFalse(self.config.exists())
        with ThreadPoolExecutor() as executor:
            language = executor.submit(self.pref, "language", None, "auto")
            theme = executor.submit(self.pref, "theme", None, "dark")
            self.assertEqual(language.result()["language"], "auto")
            self.assertEqual(theme.result()["theme"], "dark")
        prefs = {"language": "auto", "theme": "dark"}
        self.assertEqual(self.request("/api/preferences"), prefs)
        self.assertEqual(
            self.pref("language", None, "en", 409)["code"], "preferences_conflict"
        )
        self.assertEqual(self.graph.read_bytes(), saved)
        self.assertEqual(self.request("/api/undo", {"baseRevision": 1})["revision"], 2)
        self.stop()
        self.root = self.root / "other"
        self.root.mkdir()
        self.graph = self.root / "other.json"
        self.cli("init")
        self.start_server()
        self.assertEqual(self.request("/api/preferences"), prefs)
        self.pref("language", "auto", None)
        self.pref("theme", "dark", None)
        self.assertEqual(self.request("/api/preferences"), initial)
        self.assertNotIn("theme", self.config.read_text())
        self.assertNotIn("language", self.config.read_text())

    def test_preferences_are_local_token_edits(self):
        self.config.parent.mkdir(parents=True)
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline):
                source = newline.join(
                    [
                        "// unchanged",
                        "{ 选择: ['////', {ui: 'other'}, 0x2a,],",
                        "  u\\u0069: {",
                        "    /* before */ 'theme'/*keep*/: 'light', // after",
                        "    'unknown': 'comma, colon: brace} and \\'quotes\\'',",
                        "  },",
                        "}",
                        "",
                    ]
                ).encode()
                self.config.write_bytes(source)
                self.pref("theme", "light", "dark")
                changed = source.replace(b"'light'", b"'dark'")
                self.assertEqual(self.config.read_bytes(), changed)
                self.pref("language", None, "zh-CN")
                added = changed.replace(
                    b"/* before */",
                    b'"language": "zh-CN",' + newline.encode() + b"    /* before */",
                )
                self.assertEqual(self.config.read_bytes(), added)
                self.pref("theme", "dark", None)
                self.assertEqual(
                    self.config.read_bytes(),
                    added.replace(b"'theme'/*keep*/: 'dark',", b"/*keep*/ "),
                )

    def test_invalid_preferences_never_clobber_the_file(self):
        self.config.parent.mkdir(parents=True)
        for data in (
            "{",
            "[]",
            "{ui: 1}",
            "{ui:{theme:'midnight'}}",
            "{ui:{theme: null}}",
            "{ui: {}, 'ui': {}}",
            r"{ui:{theme:'dark',th\u0065me:'light'}}",
            "{unknown: [1,,2]}",
        ):
            with self.subTest(data=data):
                self.config.write_text(data)
                self.assertEqual(
                    self.request("/api/preferences", status=422)["code"],
                    "preferences_invalid",
                )
                self.assertEqual(
                    self.pref("theme", None, "light", 422)["code"],
                    "preferences_invalid",
                )
                self.assertEqual(self.config.read_text(), data)
        self.config.write_text("{}")
        self.config.chmod(0o444)
        self.assertEqual(
            self.pref("theme", None, "light", 500)["code"], "preferences_unavailable"
        )
        self.assertEqual(self.config.read_text(), "{}")
        self.config.chmod(0o600)
        self.config.unlink()
        try:
            self.config.symlink_to(self.file)
        except OSError as error:
            if getattr(error, "winerror", None) == 1314:
                return  # Creating a symlink requires Developer Mode or a privilege.
            raise
        before = self.file.read_bytes()
        self.pref("theme", None, "light", 500)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertTrue(self.config.is_symlink())

    def test_preference_permissions_and_schema(self):
        change = {"key": "ui.language", "expected": None, "value": "ja"}
        self.request(
            "/api/preferences",
            change,
            403,
            self.headers | {"Origin": "https://example.org"},
        )
        self.request(
            "/api/preferences",
            change,
            400,
            {k: v for k, v in self.headers.items() if k != "X-Tkll-Instance"},
        )
        for data in (
            {"path": "config.json5"},
            change | {"path": "../x"},
            change | {"key": "ui.unknown"},
            change | {"value": 12},
            {"key": "ui.theme", "expected": None},
            {"key": "ui.theme", "value": None},
            b'{"key":"ui.language","expected":null,"value":"en","value":"ja"}',
        ):
            self.request("/api/preferences", data, 400)
        self.pref("language", None, "fr", 422)
        self.pref("theme", "unknown", None, 422)
        self.assertFalse(self.config.exists())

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
        failure = self.request("/api/apply", self.batch, 409)
        self.assertEqual(failure["code"], "input_changed")
        self.assertEqual(failure["params"]["at"], "source.md:5:2-3")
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
        snapshot = self.request("/api/state")
        self.assert_compact_checks(snapshot)
        self.assertEqual(snapshot["checks"][0]["status"], "excerpt")
        self.assertEqual(snapshot["checks"][0]["warningCode"], "file_changed")
        self.assertEqual(self.request("/api/source", self.ref), self.selected_columns())
        self.file.write_bytes(
            original.replace("列😀甲乙".encode(), "密😀甲秘".encode())
        )
        self.assertEqual(self.request("/api/source", self.ref), self.selected_columns())
        self.file.write_bytes(b"new line\n" + original)
        snapshot = self.request("/api/state")
        self.assert_compact_checks(snapshot)
        check = snapshot["checks"][0]
        self.assertEqual(check["status"], "mismatch")
        self.assertEqual(check["reasonCode"], "unique_candidate")
        self.assertEqual(check["candidateAt"], "source.md:6:2-3")
        self.file.write_bytes(original.replace("甲".encode(), b"x"))
        self.assertEqual(
            self.request("/api/source", self.ref, 409)["code"], "source_changed"
        )
        self.file.write_text("too short")
        self.assertEqual(
            self.request("/api/source", self.ref, 409)["code"], "source_out_of_range"
        )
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

    def test_hex_case_is_immaterial_to_capture_and_relocation(self):
        source = self.batch["operations"][0]["item"]["sources"][0]
        for key in ("sha256", "file_sha256", "context_sha256"):
            source[key] = source[key].upper()
        self.batch["inputs"] = [source]
        self.request("/api/preview", self.batch)
        self.request("/api/apply", self.batch)
        self.assertEqual(self.request("/api/state")["checks"][0]["status"], "matched")
        self.assertEqual(
            self.request("/api/source", self.ref)["lines"], self.lines[1:8]
        )
        self.file.write_bytes(b"inserted\n" + self.file.read_bytes())
        check = self.request("/api/state")["checks"][0]
        self.assertEqual(check["candidateAt"], "source.md:6:2-3")

    def test_whole_file_and_multiple_sources(self):
        long_file = self.root / "long"
        long_file.write_text("x\n" * 500)
        sources = self.batch["operations"][0]["item"]["sources"]
        sources.append(self.cli("anchor", "long"))
        self.request("/api/apply", self.batch)
        self.assert_compact_checks(self.request("/api/state"))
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
        links = [("dir/raw", 403)]
        if WINDOWS:
            # Junctions also redirect directory lookups and need no symlink privilege.
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command",
                 "New-Item -ItemType Junction -Path dir -Target $PWD.Path | Out-Null"],
                cwd=self.root, check=True,
            )
            links += [
                (r"dir\raw", 403),
                (".TEKELILI/secret", 409),
                ("MY GRAPH.JSON", 403),
                ("raw:stream", 409),
            ]
        else:
            (self.root / "link").symlink_to(self.file)
            (self.root / "dir").symlink_to(self.root)
            links.append(("link", 403))
        (self.root / "hard").hardlink_to(self.file)
        (self.root / "raw").write_bytes(b"\xff")
        (self.root / "large").write_bytes(b"x" * (2 * 1024 * 1024 + 1))
        (self.root / ".tekelili").mkdir()
        (self.root / ".tekelili/secret").write_text("private")
        for path, status in [
            ("../outside", 409),
            (str(self.file), 409),
            (".tekelili/secret", 409),
            *links,
            ("hard", 403),
            ("my graph.json", 403),
            (".my graph.json.lock", 403),
            ("raw", 415),
            ("large", 413),
        ]:
            with self.subTest(path=path):
                content = (
                    (self.root / path).read_bytes() if status != 409 else b""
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
        for name in ("index.html", "map.css", "icon.svg", "map.js"):
            (self.root / name).write_text("untrusted")
            route = "/" if name == "index.html" else "/" + name
            self.assertEqual(
                self.request(route, method="GET"),
                (ASSETS / name).read_bytes(),
            )
        for route in (
            "/../README.md",
            "/server.py",
            "/source.md",
            "/map.ts",
            "/sync.js",
        ):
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
