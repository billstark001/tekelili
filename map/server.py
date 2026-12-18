"""Serve the local map. All graph reads, edits and validation go through tkll."""

import argparse
import hashlib
import json
import os
import stat
import subprocess
import webbrowser
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
TKLL = HERE.parent / "target/debug/tkll"
BUILD = HERE.parent / "target/map"
SCRIPTS = ("map.js", "icons.js", "layout.js", "dialogs.js", "labels.js", "routing.js")
STATIC = {
    "/": (HERE / "index.html", "text/html"),
    "/map.css": (HERE / "map.css", "text/css"),
    **{f"/{name}": (BUILD / name, "text/javascript") for name in SCRIPTS},
    "/icon.svg": (HERE.parent / "assets/icon.svg", "image/svg+xml"),
}
MAX_BODY = 1024 * 1024
MAX_FILE = 2 * 1024 * 1024
MAX_LINES = 120
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "connect-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)


class Error(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def unsigned(value):
    return type(value) is int and 0 <= value < 2**64


def read_source(root, graph, name):
    # Pin every directory while descending. Never follow even an in-tree link.
    parts = name.split("/")
    if any(p.casefold() in ("", ".", "..", ".tekelili") for p in parts):
        raise Error(403, "引用必须是工作区内的普通文件")
    if os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
        raise Error(403, "当前系统无法安全打开引用")
    flags = os.O_RDONLY | os.O_NOFOLLOW
    with ExitStack() as stack:
        parent = None
        for part in [root, *parts[:-1]]:
            parent = os.open(part, flags | os.O_DIRECTORY, dir_fd=parent)
            stack.callback(os.close, parent)
        fd = os.open(parts[-1], flags | os.O_NONBLOCK, dir_fd=parent)
        stack.callback(os.close, fd)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise Error(403, "仅可打开没有其他链接的普通文件")
        for blocked in (graph, graph.with_name(f".{graph.name}.lock")):
            if blocked.exists() and os.path.samestat(blocked.stat(), info):
                raise Error(403, "无法打开图文件或锁文件")
        with os.fdopen(fd, "rb", closefd=False) as file:
            data = file.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise Error(413, "引用文件超过 2 MiB")
    if b"\0" in data:
        raise Error(415, "无法展示二进制文件")
    return data


class MapServer(ThreadingHTTPServer):
    def __init__(self, root, graph=None, tkll=TKLL, port=0):
        self.root = root.resolve()
        self.graph = (graph or self.root / ".tekelili/graph.json").resolve()
        self.command = [
            tkll.resolve(),
            "--root",
            self.root,
            "--graph",
            self.graph,
            "--json",
        ]
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"127.0.0.1:{self.server_port}"
        self.origin = f"http://{self.host}"

    def run(self, *args, data=None):
        result = subprocess.run(
            [*self.command, *args],
            input=data,
            capture_output=True,
            timeout=30,
            check=False,
        )
        if result.returncode:
            message = result.stderr.decode(errors="replace").strip()
            raise Error(409, message or "tkll 执行失败")
        return json.loads(result.stdout)

    def state(self):
        found = self.run("find")
        status = self.run("status", "--candidates")
        history = self.run("history")
        if not found["revision"] == status["revision"] == history["revision"]:
            raise Error(409, "读取期间图已更新，请刷新")
        return {
            "workspace": self.root.name,
            "revision": found["revision"],
            "items": found["items"],
            "checks": status["checks"],
            "history": history,
        }

    def source(self, key, index, revision):
        view = self.run("show", "--", key)
        if view["revision"] != revision:
            raise Error(409, "图已更新，请刷新")
        sources = view["items"][key].get("sources", [])
        if index >= len(sources):
            raise Error(404, "找不到登记的引用")
        source = sources[index]
        data = read_source(self.root, self.graph, source["path"])
        status = self.run("status", "--candidates", "--", key)
        if status["revision"] != revision or index >= len(status["checks"]):
            raise Error(409, "图已更新，请刷新")
        check = status["checks"][index]
        if check["source"] != source or not check["matches"]:
            raise Error(409, check.get("problem") or "引用已变化")
        # Match Rust str::lines(), including CRLF and no phantom final line.
        try:
            text = data.decode().replace("\r\n", "\n")
        except UnicodeDecodeError:
            raise Error(415, "仅支持 UTF-8 文本") from None
        lines = text.removesuffix("\n").split("\n") if text else []
        start = source.get("start", 1)
        end = source.get("end", start) if "start" in source else len(lines)
        first = max(1, start - 3)
        excerpt = lines[first - 1 : min(end + 3, first - 1 + MAX_LINES)]
        # The CLI reads the file independently. Verify our own selection before
        # displaying it, and include context only for the recorded file version.
        digest = hashlib.sha256(data).hexdigest()
        excerpt_only = False
        if "start" in source:
            if end > len(lines):
                raise Error(409, "引用超出文件范围")
            selected = lines[start - 1 : end]
            if "columns" in source:
                left, right = source["columns"]
                if right > len(selected[0]):
                    raise Error(409, "引用超出行范围")
                selected = [selected[0][left - 1 : right]]
            if (
                hashlib.sha256("\n".join(selected).encode()).hexdigest()
                != source["sha256"]
            ):
                raise Error(409, "引用片段已变化")
            if digest != source.get("file_sha256") or check.get("warning"):
                first, excerpt = start, selected[:MAX_LINES]
                excerpt_only = True
        elif digest != source["sha256"]:
            raise Error(409, "文件版本已变化，无法展示登记时的原文")
        if len("\n".join(excerpt).encode()) > 64 * 1024:
            raise Error(413, "引用片段超过 64 KiB")
        result = {
            "at": check["at"],
            "first": first,
            "lines": excerpt,
            "start": start,
            "end": end,
            "truncated": first + len(excerpt) <= end,
        }
        if excerpt_only:
            result["excerptOnly"] = True
        elif "columns" in source:
            result["columns"] = source["columns"]
        return result

    def api(self, path, raw):
        body = json.loads(raw.decode())
        if not isinstance(body, dict):
            raise Error(400, "请求需要 JSON 对象")
        if path == "/api/state" and not body:
            return self.state()
        if path == "/api/preview":
            return self.run("apply", "--preview", data=raw)
        if path == "/api/apply":
            return self.run("apply", data=raw)
        if (
            path == "/api/undo"
            and body.keys() == {"baseRevision"}
            and unsigned(body["baseRevision"])
        ):
            return self.run("undo", "--base-revision", str(body["baseRevision"]))
        if (
            path == "/api/source"
            and body.keys() == {"id", "index", "revision"}
            and isinstance(body["id"], str)
            and unsigned(body["index"])
            and unsigned(body["revision"])
        ):
            return self.source(body["id"], body["index"], body["revision"])
        raise Error(400, "未知接口或参数无效")


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def reply(self, status, data, mime="application/json"):
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_error(self, code, message=None, explain=None):
        self.reply(code, json.dumps({"error": message or "请求失败"}).encode())

    def parse_request(self):
        if not super().parse_request():
            return False
        if not self.headers or self.headers.get_all("Host") != [self.server.host]:
            self.send_error(403, "Host 无效")
            return False
        return True

    def do_GET(self):
        if self.path not in STATIC:
            return self.send_error(404, "找不到资源")
        file, mime = STATIC[self.path]
        try:
            data = file.read_bytes()
        except OSError:
            return self.send_error(404, "找不到资源")
        self.reply(200, data, mime)

    def do_POST(self):
        if self.headers.get_all("Origin") != [self.server.origin]:
            return self.send_error(403, "只接受来自本地图页面的请求")
        if (
            len(self.headers.get_all("Content-Type", [])) != 1
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send_error(415, "请求需要 application/json")
        lengths = self.headers.get_all("Content-Length", [])
        if (
            "Transfer-Encoding" in self.headers
            or len(lengths) != 1
            or not lengths[0].isascii()
            or not lengths[0].isdigit()
        ):
            return self.send_error(400, "需要有效的 Content-Length")
        if len(lengths[0]) > 8 or int(lengths[0]) > MAX_BODY:
            return self.send_error(413, "请求超过 1 MiB")
        try:
            raw = self.rfile.read(int(lengths[0]))
            if len(raw) != int(lengths[0]):
                raise Error(400, "请求不完整")
            result = self.server.api(self.path, raw)
        except Error as error:
            return self.send_error(error.status, str(error))
        except (ValueError, RecursionError):
            return self.send_error(400, "无效 JSON 或参数")
        except OSError as error:
            return self.send_error(400, f"无法访问文件，{error.strerror}")
        except subprocess.TimeoutExpired:
            return self.send_error(504, "tkll 超时，请刷新确认当前修订")
        self.reply(200, json.dumps(result, ensure_ascii=False).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--graph", type=Path)
    parser.add_argument("--tkll", type=Path, default=TKLL)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args()
    if not args.root.is_dir() or not 0 <= args.port <= 65535:
        parser.error("expected a workspace directory and port 0–65535")
    if not args.tkll.is_file() or not os.access(args.tkll, os.X_OK):
        parser.error("build tkll with cargo build --locked or specify --tkll")
    if not all((BUILD / name).is_file() for name in SCRIPTS):
        parser.error(
            "请先在仓库根目录执行 pnpm --dir map install --frozen-lockfile && pnpm --dir map build"
        )
    with MapServer(args.root, args.graph, args.tkll, args.port) as server:
        url = server.origin + "/"
        print(url, flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
