"""Offline tests of the same asset layout and installer arguments used by Release."""

import os
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

import release


class Archives(unittest.TestCase):
    def test_package_uses_portable_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "test"
            source.write_bytes(b"example")
            files = [(source, "tkll"), (source, "tekelili-example/README.md")]
            release.archive_files(root / "first.tar.gz", files)
            os.utime(source, (100, 100))
            source.chmod(0o700)
            release.archive_files(root / "again.tar.gz", files)
            self.assertEqual(
                release.digest(root / "first.tar.gz"),
                release.digest(root / "again.tar.gz"),
            )
            with tarfile.open(root / "first.tar.gz") as archive:
                self.assertEqual(archive.getnames(), [name for _, name in files])
                for entry, mode in zip(archive, (0o755, 0o644), strict=True):
                    self.assertEqual((entry.uid, entry.gid, entry.mtime), (0, 0, 0))
                    self.assertEqual((entry.uname, entry.gname), ("", ""))
                    self.assertEqual(entry.mode, mode)
                    self.assertEqual(archive.extractfile(entry).read(), b"example")


    def test_windows_archive_has_one_reproducible_executable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "sample"
            source.write_bytes(b"windows")
            for name in ("first.zip", "again.zip"):
                release.archive_files(root / name, [(source, "tkll.exe")])
                os.utime(source, (100, 100))
            self.assertEqual(release.digest(root / "first.zip"), release.digest(root / "again.zip"))
            with zipfile.ZipFile(root / "first.zip") as archive:
                self.assertEqual(archive.namelist(), ["tkll.exe"])
                self.assertEqual(archive.read("tkll.exe"), b"windows")


@unittest.skipIf(release.WINDOWS, "Bash installer")
class Installer(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="tkll 安装 ")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.binary = self.home / ".local/bin/tkll"
        self.cli = self.home / "local"
        self.cli.write_text(f"#!/bin/sh\necho 'tkll {release.VERSION}'\n")
        self.cli.chmod(0o755)
        self.asset = self.home / release.platform_archive()
        with tarfile.open(self.asset, "w:gz") as tar:
            tar.add(self.cli, arcname="tkll")
        self.checksum = f"{release.digest(self.asset)}  {self.asset.name}\n"
        self.manifest = self.home / "SHA256SUMS"
        self.manifest.write_text(self.checksum)
        gh = self.home / "gh"
        gh.write_text("""#!/bin/bash
set -eu
if [[ "$*" == "release view -R billstark001/tekelili --json tagName --jq .tagName" ]]; then
  echo "$TAG"
  exit
fi
[[ "$1 $2 $3 $4 $5 $6" == "release download $TAG -R billstark001/tekelili -D" ]]
[[ "$8 $9 ${10} ${11}" == "-p SHA256SUMS -p $ASSET" ]]
cp "$HOME/$ASSET" "$HOME/SHA256SUMS" "$7/"
""")
        gh.chmod(0o755)

    def install(self, *args, success=True):
        result = subprocess.run(
            ["bash", release.ROOT / "scripts/install-cli.sh", *args],
            cwd=self.home,
            env={
                **os.environ,
                "PATH": f"{self.home}:/usr/bin:/bin",
                "HOME": str(self.home),
                "TAG": release.TAG,
                "ASSET": self.asset.name,
            },
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)

    def test_latest_pinned_and_uninstall(self):
        self.install()
        self.install("--release", release.TAG)
        self.assertEqual(self.binary.read_bytes(), self.cli.read_bytes())
        self.assertTrue(os.access(self.binary, os.X_OK))
        self.install("--uninstall")
        self.assertFalse(self.binary.exists())
        self.install("--uninstall")

    def test_local_and_custom_directory(self):
        directory = self.home / "custom dir"
        self.install("--local", self.cli, "--bin-dir", directory)
        self.assertEqual((directory / "tkll").read_bytes(), self.cli.read_bytes())
        self.assertFalse(self.binary.exists())
        self.install("--uninstall", "--bin-dir", directory)
        self.assertEqual(list(directory.iterdir()), [])

    def test_rejected_updates_keep_existing_cli(self):
        self.install("--local", self.cli)
        self.binary.write_text("previous installation")
        previous = self.binary.read_bytes()
        for bad in ("", self.checksum * 2, "0" * 64 + "  " + self.asset.name):
            self.manifest.write_text(bad)
            self.install("--release", release.TAG, success=False)
            self.assertEqual(self.binary.read_bytes(), previous)
        self.install("--release", "--no-tag", success=False)
        self.install("--release", release.TAG, "--local", self.cli, success=False)
        self.assertEqual(list(self.binary.parent.iterdir()), [self.binary])
        self.assertEqual(self.binary.read_bytes(), previous)


@unittest.skipUnless(release.WINDOWS, "PowerShell installer")
class WindowsInstaller(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="tkll 安装 ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bin = self.root / "custom dir" / "tkll.exe"
        self.cli = release.ROOT / "target/debug/tkll.exe"
        self.asset = self.root / release.platform_archive()
        release.archive_files(self.asset, [(self.cli, "tkll.exe")])
        self.checksum = f"{release.digest(self.asset)}  {self.asset.name}\n"
        self.manifest = self.root / "SHA256SUMS"
        self.manifest.write_text(self.checksum)
        (self.root / "gh.ps1").write_text("""$ErrorActionPreference = 'Stop'
if ("$args" -eq 'release view -R billstark001/tekelili --json tagName --jq .tagName') {
    Write-Output $env:TAG
    exit 0
}
if ("$args" -ne "release download $env:TAG -R billstark001/tekelili -D $($args[6]) -p SHA256SUMS -p $env:ASSET") {
    throw "Unexpected gh arguments: $args"
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot $env:ASSET), (Join-Path $PSScriptRoot 'SHA256SUMS') -Destination $args[6]
exit 0
""", encoding="ascii")

    def install(self, *args, success=True):
        env = {**os.environ, "PATH": str(self.root), "TAG": release.TAG, "ASSET": self.asset.name}
        # Windows PowerShell must discover its own modules even under pwsh 7.
        env.pop("PSMODULEPATH", None)
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
             release.ROOT / "scripts/install-cli.ps1", "-BinDir", self.bin.parent, *args],
            cwd=self.root,
            env=env,
            capture_output=True, timeout=30,
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)

    def test_latest_pinned_local_and_uninstall(self):
        self.install()
        self.assertEqual(release.digest(self.bin), release.digest(self.cli))
        self.install("-Release", release.TAG)
        self.install("-Local", self.cli)
        self.assertEqual(release.digest(self.bin), release.digest(self.cli))
        self.install("-Uninstall")
        self.install("-Uninstall")
        self.assertEqual(list(self.bin.parent.iterdir()), [])

    def test_rejected_updates_keep_existing_cli(self):
        self.bin.parent.mkdir()
        self.bin.write_bytes(b"previous")
        for bad in ("", self.checksum * 2, "0" * 64 + "  " + self.asset.name):
            self.manifest.write_text(bad)
            self.install("-Release", release.TAG, success=False)
        self.install("-Release", "bad", success=False)
        self.install("-Release", release.TAG, "-Local", self.cli, success=False)
        release.archive_files(self.asset, [(self.cli, "../tkll.exe")])
        self.manifest.write_text(f"{release.digest(self.asset)}  {self.asset.name}\n")
        self.install(success=False)
        self.assertEqual(list(self.bin.parent.iterdir()), [self.bin])
        self.assertEqual(self.bin.read_bytes(), b"previous")


class Changelog(unittest.TestCase):
    def test_tag_needs_matching_dated_notes(self):
        body = "### Added\n\n- A map."
        heading = f"## [{release.VERSION}] - 2026-12-01"
        changelog = f"## [Unreleased]\n\n{heading}\n\n{body}\n\n## [older]"
        self.assertEqual(release.notes(release.TAG, changelog), body)
        with self.assertRaises(SystemExit):
            release.notes("v1.2.3-other", changelog)
        for invalid in (
            "## [Unreleased]",
            changelog + "\n" + heading,
            changelog.replace(body, ""),
        ):
            with self.assertRaises(SystemExit):
                release.notes(release.TAG, invalid)
