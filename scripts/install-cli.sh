#!/usr/bin/env bash
# Bash 3.2+ on macOS ARM64 and Linux x86-64. No shell startup files are edited.
set -euo pipefail

die() { printf 'tkll installer: %s\n' "$*" >&2; exit 1; }

repo=billstark001/tekelili
bin_dir="$HOME/.local/bin"
mode=latest
while (( $# )); do
  case "$1" in
    --help)
      echo 'Usage: install-cli.sh [--release vX.Y.Z | --local FILE | --uninstall] [--bin-dir DIR]'
      echo 'Downloads the latest release via gh by default. Installs into ~/.local/bin.'
      exit 0 ;;
    --bin-dir) bin_dir=${2:?--bin-dir requires a directory}; shift 2 ;;
    --local|--release|--uninstall)
      [[ $mode == latest ]] || die 'choose just one of --local, --release or --uninstall'
      mode=$1; shift
      if [[ $mode != --uninstall ]]; then
        value=${1:?missing file or tag}; shift
      fi ;;
    *) die "unknown argument: $1" ;;
  esac
done

[[ $bin_dir == /* ]] || bin_dir="$PWD/$bin_dir"
dest="$bin_dir/tkll"
[[ ! -L $dest && ( ! -e $dest || -f $dest ) ]] || die "refusing to replace $dest"
if [[ $mode == --uninstall ]]; then
  rm -f "$dest"
  exit 0
fi

# Stage on the destination filesystem. Even a failed upgrade leaves tkll runnable.
mkdir -p "$bin_dir"
work=$(mktemp -d "$bin_dir/.tkll.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
if [[ $mode == --local ]]; then
  [[ -f $value && -x $value ]] || die "expected an executable: $value"
  cat < "$value" > "$work/tkll"
else
  command -v gh >/dev/null || die 'install GitHub CLI and run gh auth login first'
  if [[ $mode == latest ]]; then
    value=$(gh release view -R "$repo" --json tagName --jq .tagName)
  fi
  [[ $value =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "invalid release tag: $value"
  case "$(uname -s)-$(uname -m)" in
    Darwin-arm64) platform=macos-arm64 ;;
    Linux-x86_64) platform=linux-x64 ;;
    *) die 'supported systems: macOS ARM64 and Linux x86-64' ;;
  esac
  name="tkll-$value-$platform.tar.gz"
  gh release download "$value" -R "$repo" -D "$work" -p SHA256SUMS -p "$name"
  expected=$(awk -v name="$name" '$2 == name { n++; h=$1 } END { if (n != 1) exit 1; print h }' "$work/SHA256SUMS") \
    || die "expected one checksum for $name"
  [[ $expected =~ ^[0-9a-f]{64}$ ]] || die 'invalid checksum'
  if [[ $platform == macos-arm64 ]]; then
    actual=$(shasum -a 256 < "$work/$name")
  else
    actual=$(sha256sum < "$work/$name")
  fi
  [[ ${actual%% *} == "$expected" ]] || die "SHA-256 mismatch for $name"
  # Extract only the named member to the staging file, never paths from the tarball.
  tar -xOzf "$work/$name" tkll > "$work/tkll"
fi

chmod 755 "$work/tkll"
version=$("$work/tkll" --version)
[[ $version =~ ^tkll\ [0-9]+\.[0-9]+\.[0-9]+$ ]] || die 'unexpected CLI version'
[[ $mode == --local || $version == "tkll ${value#v}" ]] || die "expected $value, received $version"
mv -f "$work/tkll" "$dest"
printf 'Installed %s at %s\n' "$version" "$dest"
case ":$PATH:" in
  *:"$bin_dir":*) ;;
  *) printf 'To use tkll, add this directory to PATH: %s\n' "$bin_dir" ;;
esac
