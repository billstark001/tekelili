#!/usr/bin/env bash
# Run on a hosted runner, after setup-node. Keep pnpm out of the global installation.
set -euo pipefail
manager=$(node -p "require('./map/package.json').packageManager")
npm install --prefix "$RUNNER_TEMP/tools" --no-audit --no-fund "$manager"
export PATH="$RUNNER_TEMP/tools/node_modules/.bin:$PATH"
echo "$RUNNER_TEMP/tools/node_modules/.bin" >> "$GITHUB_PATH"
pnpm --dir map install --frozen-lockfile
pnpm --dir map build
if [[ $RUNNER_OS == Linux ]]; then
  # Browser tests explicitly use the Chrome channel shipped on ubuntu-24.04.
  google-chrome --version
  sudo apt-get update -qq
  sudo apt-get install -y --no-install-recommends fonts-noto-cjk ripgrep
fi
