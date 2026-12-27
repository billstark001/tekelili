"""Prepare and test a release from the checkout, never the user's working graph."""

import argparse
import contextlib
import datetime
import gzip
import hashlib
import http.client
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "target/dist"
SKILL = ROOT / ".agents/skills/tekelili/SKILL.md"
SKILL_FILES = (
    "SKILL.md",
    "agents/openai.yaml",
    "scripts/setup.sh",
    "references/investigate.md",
    "references/review.md",
    "references/maintain.md",
    "references/collaborate.md",
    "references/column.md",
    "references/decision.md",
    "references/display.md",
    "references/repair.md",
    "references/session.md",
)
SEED = ROOT / "map/tekelili.json"
VERSION = tomllib.loads((ROOT / "Cargo.toml").read_text(encoding="utf-8"))["package"]["version"]
TAG = f"v{VERSION}"
EXAMPLE = f"tekelili-{TAG}-example.tar.gz"
WINDOWS = os.name == "nt"
BIN = "tkll.exe" if WINDOWS else "tkll"
INSTALLER = "install-cli.ps1" if WINDOWS else "install-cli.sh"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def metadata(sync=False):
    require(re.fullmatch(r"\d+\.\d+\.\d+", VERSION), f"Invalid version: {VERSION}")
    text = SKILL.read_text(encoding="utf-8")
    updated, count = re.subn(
        r'(?m)^  version: "[^"]+"$', f'  version: "{VERSION}"', text
    )
    require(count == 1, "Expected one Skill metadata.version")
    if sync:
        SKILL.write_text(updated, encoding="utf-8", newline="\n")
    else:
        require(updated == text, "Run python3 scripts/release.py sync")
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    require(changelog.count("## [Unreleased]") == 1, "Keep one Unreleased section")
    return changelog


def notes(tag, changelog):
    require(tag == TAG, f"Expected tag {TAG}")
    sections = re.split(r"(?m)^## ", changelog)
    require(
        sections[1].strip() == "[Unreleased]", "Move Unreleased notes into the release"
    )
    require(len(sections) > 2, f"Missing release notes for {TAG}")
    heading, _, body = sections[2].partition("\n")
    prefix = f"[{VERSION}] - "
    require(heading.startswith(prefix), f"Expected ## {prefix}YYYY-MM-DD")
    datetime.date.fromisoformat(heading.removeprefix(prefix))
    require(changelog.count(f"## [{VERSION}]") == 1, "Duplicate release version")
    require("### " in body and "\n- " in body, "Empty release notes")
    return body.strip()


def platform_archive():
    system = (platform.system(), platform.machine())
    if system in (("Windows", "AMD64"), ("Windows", "x86_64")):
        return f"tkll-{TAG}-windows-x64.zip"
    name = {("Darwin", "arm64"): "macos-arm64", ("Linux", "x86_64"): "linux-x64"}.get(
        system
    )
    require(name, f"Unsupported platform: {system}")
    return f"tkll-{TAG}-{name}.tar.gz"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def archive_files(destination, files):
    """Package only the selected files, without the build user's name or timestamps."""
    if destination.suffix == ".zip":
        with zipfile.ZipFile(destination, "w") as archive:
            for path, name in files:
                archive.writestr(zipfile.ZipInfo(name), path.read_bytes(), zipfile.ZIP_DEFLATED)
        return
    with (
        destination.open("wb") as output,
        gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0) as compressed,
        tarfile.open(fileobj=compressed, mode="w") as tar,
    ):
        for path, name in files:
            info = tarfile.TarInfo(name)
            info.size = path.stat().st_size
            info.mode = 0o755 if name == "tkll" else 0o644
            with path.open("rb") as source:
                tar.addfile(info, source)


def check_graph(binary):
    items = json.loads(SEED.read_bytes())["current"]["items"]
    sources = [source for item in items.values() for source in item.get("sources", [])]
    checked = subprocess.check_output(
        [binary, "--graph", SEED, "--json", "status", "--candidates"], cwd=ROOT
    )
    checks = json.loads(checked)["checks"]
    require(sources and len(sources) == len(checks), "Missing example source checks")
    for check in checks:
        require(check["matches"], f"Broken source: {check['at']}")
        require(
            check.get("fileMatches") is not False and not check.get("warning"),
            f"Review file version or context: {check['at']}",
        )
    paths = {source["path"] for source in sources}
    print(f"Checked {len(sources)} references in {len(paths)} files")
    # The graph cites SKILL.md. An extracted project must not expose a
    # discoverable but incomplete skill. Only ship its known support files.
    paths.update((SKILL.parent.relative_to(ROOT) / name).as_posix() for name in SKILL_FILES)
    paths.update(
        [
            "README.md",
            "README.zh-CN.md",
            "assets/logo.svg",
            "map/README.md",
            "CHANGELOG.md",
            "scripts/install-cli.sh",
            "scripts/install-cli.ps1",
        ]
    )
    for relative in sorted(paths):
        path = ROOT / relative
        require(
            not Path(relative).is_absolute()
            and ".." not in Path(relative).parts
            and path.resolve() == path
            and path.is_file(),
            f"Unsafe example source: {relative}",
        )
    return sorted(paths)


def package():
    binary = ROOT / "target/release" / BIN
    require(
        subprocess.check_output([binary, "--version"], text=True).strip()
        == f"tkll {VERSION}",
        "Rebuild the binary for this version",
    )
    paths = check_graph(binary)
    DIST.mkdir(parents=True, exist_ok=True)
    archive = platform_archive()
    archive_files(DIST / archive, [(binary, BIN)])
    example = [(SEED, "tekelili-example/.tekelili/graph.json")]
    example.extend((ROOT / path, f"tekelili-example/{path}") for path in paths)
    archive_files(DIST / EXAMPLE, example)
    shutil.copyfile(ROOT / "scripts" / INSTALLER, DIST / INSTALLER)
    names = [archive, EXAMPLE, INSTALLER]
    (DIST / "SHA256SUMS").write_text(
        "".join(f"{digest(DIST / name)}  {name}\n" for name in names),
        encoding="ascii", newline="\n",
    )
    print(DIST, *names, sep="\n")


@contextlib.contextmanager
def serve(binary, project):
    # Only the installed binary and its environment are available to the server.
    # select() on pipes is unavailable on Windows. Terminate the process
    # before joining a reader that may still be waiting for its first line.
    with ThreadPoolExecutor(max_workers=1) as pool, subprocess.Popen(
        [binary, "serve", "--no-open"],
        cwd=project,
        text=True,
        env={**os.environ, "PATH": ""},
        stdout=subprocess.PIPE,
    ) as proc:
        try:
            url = pool.submit(proc.stdout.readline).result(timeout=15).strip()
            require(
                re.fullmatch(r"http://127\.0\.0\.1:\d+/", url), "Expected loopback URL"
            )
            conn = http.client.HTTPConnection(url.split("/")[2], timeout=15)
            with contextlib.closing(conn):
                for path in ("/", "/map.js", "/map.css", "/icon.svg"):
                    conn.request("GET", path)
                    response = conn.getresponse()
                    require(
                        response.status == 200 and response.read(),
                        f"Missing embedded asset: {path}",
                    )
                headers = {"Content-Type": "application/json", "Origin": url[:-1]}

                def post(action, **body):
                    conn.request("POST", f"/api/{action}", json.dumps(body), headers)
                    response = conn.getresponse()
                    data = json.load(response)
                    require(response.status == 200, f"{action} failed: {data}")
                    return data

                state = post("state")
                require(state["version"] == VERSION, "Unexpected server version")
                if commit := os.environ.get("TKLL_BUILD_COMMIT"):
                    require(state["commit"] == commit, "Unexpected build identifier")
                headers["X-Tkll-Generation"] = str(state["generation"])
                headers["X-Tkll-Instance"] = state["instance"]
                yield state, post
        finally:
            proc.terminate()


def exercise(binary, project):
    with serve(binary, project) as (state, post):
        revision = state["revision"]
        count = sum(len(item.get("sources", [])) for item in state["items"].values())
        require(
            count and count == len(state["checks"]),
            "Missing sources in example package",
        )
        for check in state["checks"]:
            source = post(
                "source", id=check["id"], index=check["sourceIndex"], revision=revision
            )
            require(
                source["at"] == check["at"]
                and source["lines"]
                and not source.get("excerptOnly"),
                f"Incomplete source: {check['at']}",
            )
        operation = {
            "op": "create",
            "id": "smoke",
            "item": {"type": "abstraction", "name": "试用"},
        }
        batch = {
            "baseRevision": revision,
            "author": "release-test",
            "operations": [operation],
        }
        post("preview", **batch)
        require(post("state")["revision"] == revision, "Preview modified the example")
        require(post("apply", **batch)["revision"] == revision + 1, "Apply failed")
    with serve(binary, project) as (saved, post):
        require("smoke" in saved["items"], "Edit did not survive restart")
        post("undo", baseRevision=revision + 1)
        undone = post("state")
        require(
            undone["revision"] == revision + 2 and undone["items"] == state["items"],
            "Undo did not restore the example",
        )
    print(
        f"tkll {VERSION}: {count} sources, preview / save / restart / undo r{revision} → r{revision + 2}"
    )


def smoke(installed):
    with tempfile.TemporaryDirectory(prefix="tkll 试用 ") as directory:
        root = Path(directory)
        manifest = (DIST / "SHA256SUMS").read_text().splitlines()

        def verify(name):
            require(
                f"{digest(DIST / name)}  {name}" in manifest,
                f"Checksum mismatch: {name}",
            )

        def extract(name):
            verify(name)
            with tarfile.open(DIST / name) as tar:
                tar.extractall(root, filter="data")

        verify(INSTALLER)
        extract(EXAMPLE)
        if installed:
            binary = installed.resolve()
        else:
            archive = platform_archive()
            if WINDOWS:
                verify(archive)
                with zipfile.ZipFile(DIST / archive) as package:
                    require(package.namelist() == [BIN], "Unexpected Windows package")
                    package.extract(BIN, root)
                install = [
                    "powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", DIST / INSTALLER, "-BinDir", root / "bin", "-Local", root / BIN,
                ]
            else:
                extract(archive)
                install = ["bash", DIST / INSTALLER, "--bin-dir", root / "bin", "--local", root / BIN]
            subprocess.run(install, check=True)
            binary = root / "bin" / BIN
        example = root / "tekelili-example"
        skill = example / SKILL.parent.relative_to(ROOT)
        for relative in SKILL_FILES:
            require((skill / relative).is_file(), f"Missing skill file: {relative}")
        exercise(binary, example)
        empty = root / "new"
        empty.mkdir()
        subprocess.run([binary, "init"], cwd=empty, check=True)
        with serve(binary, empty) as (state, _):
            require(
                state["revision"] == 0 and state["items"] == {},
                "Expected a new empty project",
            )


def main():
    if WINDOWS:
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sync")
    commands.add_parser("check").add_argument("--graph", type=Path, metavar="TKLL")
    commands.add_parser("notes").add_argument("tag")
    commands.add_parser("package")
    commands.add_parser("smoke").add_argument("--installed", type=Path)
    args = parser.parse_args()
    changelog = metadata(args.command == "sync")
    match args.command:
        case "check":
            if args.graph:
                check_graph(args.graph.resolve())
            print(TAG)
        case "notes":
            print(notes(args.tag, changelog))
        case "package":
            package()
        case "smoke":
            smoke(args.installed)


if __name__ == "__main__":
    main()
